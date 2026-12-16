import { useMutation } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'
import type { UseFormReturn } from 'react-hook-form'

import {
  fileOf,
  FILES,
  fromSlot,
  fromSlots,
  toSlots,
  type CardSource,
  type FileField,
  type FileKind,
  type IntakeSlots,
  type PageDocument,
  type SlotKey,
  type StructuredValues,
} from '@/features/apply/structured'
import { addStep, type ChatStep } from '@/features/chat/steps'
import type { ApplicationFormSpec, SectionKind } from '@/features/posting/applicationForm'
import { api, ApiError, errorMessage, unwrap, type Schemas } from '@/lib/api/client'
import { readEvents } from '@/lib/api/sse'

/** 파일 읽기 상태. DONE이면 채운 칸, 마감 뒤 늦은 제출을 받는 동안이면 그 끝(submitUntil)이 온다 */
export type ReadingStatus = {
  status: 'READING' | 'DONE' | 'FAILED'
  documents: { type: FileKind; pages: number; read: boolean }[]
  slots: IntakeSlots | null
  submitUntil: string | null
}

type SlotCards = { [K in SlotKey]: IntakeSlots[K][number] }

/** 확인 대화가 돌려주는 칸 변경 하나. 화면이 지금 칸 값에 적용한다 */
export type IntakeOp = {
  op:
    | 'set'
    | 'setCurrent'
    | 'addCard'
    | 'removeCard'
    | 'setLine'
    | 'addLine'
    | 'removeLine'
    | 'moveLine'
    | 'addSkill'
    | 'removeSkill'
    | 'setAnswer'
  card?: string | null
  field?: string | null
  value?: string | null
  current?: boolean | null
  line?: string | null
  text?: string | null
  to?: string | null
  skill?: string | null
  questionId?: string | null
  /** addCard, addLine, addSkill, moveLine이 들어갈 자리(0부터). 없거나 길이를 넘으면 맨 뒤다 */
  index?: number | null
  career?: SlotCards['careers'] | null
  project?: SlotCards['projects'] | null
  education?: SlotCards['education'] | null
  activity?: SlotCards['activities'] | null
  award?: SlotCards['awards'] | null
  certificate?: SlotCards['certificates'] | null
  language?: SlotCards['languages'] | null
}

/**
 * 수정안 하나. 지원자가 고르기 전에는 칸에 넣지 않는다.
 * place는 어디인지, before는 지금 글에서 고칠 부분, after는 고친 글, target은 고칠 칸(c1.l3, answers.q1)이다
 */
export type IntakeEdit = {
  id: string
  place: string
  before: string
  after: string
  target: string
}

/**
 * 질문 카드. index와 total이 0이면 대화 중에 생긴 질문(되묻기, 수정안)이라 순서를 보이지 않는다.
 * edits가 있으면 수정안 카드이고, 번호(1부터)는 edits의 순서다
 */
export type IntakeQuestion = {
  id: string
  text: string
  quote: { label: string; text: string } | null
  options: string[]
  free: boolean
  multiple: boolean
  targets: string[]
  index: number
  total: number
  edits: IntakeEdit[]
}

export type IntakeTurnResult = {
  reply: string
  ops: IntakeOp[]
  question: IntakeQuestion | null
  remaining: number
  resolved: string[]
  sessionLost: boolean
}

type TurnInput =
  | { kind: 'START'; resolved?: string[] }
  | { kind: 'MESSAGE'; text: string }
  | { kind: 'PICK'; choices: number[] }
  | { kind: 'DISMISS' }

export type IntakeMessage = {
  role: 'user' | 'ai'
  text: string
  steps?: ChatStep[]
  seconds?: number
}

const POLL_MS = 2000
export const READ_FAILED = '파일을 읽지 못했어요. 대화나 직접 입력으로 채워 주세요.'
/** 대화를 잃어 대화 중에 생긴 질문의 답을 다시 보내지 않았을 때 */
const LOST_ANSWER = '대화가 끊겨서 방금 고른 것은 반영하지 못했어요. 다시 말씀해 주세요.'
/** 한 번에 고를 수 있는 수정안 수. backend가 받는 번호 수와 같다 */
const MAX_PICKS = 10
const PERIOD = /^(19|20)\d{2}\.(0[1-9]|1[0-2])$/
const KEYS = [
  'careers',
  'projects',
  'education',
  'activities',
  'awards',
  'certificates',
  'languages',
] as const
const KINDS: Record<SlotKey, SectionKind> = {
  careers: 'CAREER',
  projects: 'PROJECT',
  education: 'EDUCATION',
  activities: 'ACTIVITY',
  awards: 'AWARD',
  certificates: 'CERTIFICATE',
  languages: 'LANGUAGE',
}
const FIELDS: Record<SlotKey, string[]> = {
  careers: ['company', 'role', 'start', 'end'],
  projects: ['name', 'where', 'start', 'end'],
  education: ['school', 'major', 'degree', 'start', 'end'],
  activities: ['name', 'where', 'start', 'end'],
  awards: ['name', 'where', 'date'],
  certificates: ['name', 'date'],
  languages: ['name', 'score', 'date'],
}
const NAMES: Record<SlotKey, string> = {
  careers: 'company',
  projects: 'name',
  education: 'school',
  activities: 'name',
  awards: 'name',
  certificates: 'name',
  languages: 'name',
}

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

/** list의 index 자리(0부터)에 넣는다. index가 없거나 맞지 않으면(음수, 길이를 넘음) 맨 뒤에 넣는다 */
function insertAt<T>(list: T[], item: T, index: number | null | undefined) {
  const at = index != null && index >= 0 && index <= list.length ? index : list.length
  list.splice(at, 0, item)
}

/**
 * 올린 파일 읽기를 시작하고 끝날 때까지 2초마다 상태를 본다. 새 읽기를 시작하면 앞 읽기는 버린다.
 * 파일이 여럿이면 읽는 중에 다 읽은 파일의 칸을 onProgress로 알린다. cancel은 지금 읽기를 버린다(파일을 모두 뺐을 때)
 */
export function useFileReading(postingId: string, onProgress?: (status: ReadingStatus) => void) {
  const latest = useRef(0)
  const progress = useRef(onProgress)
  useEffect(() => {
    progress.current = onProgress
  })
  const mutation = useMutation({
    mutationFn: async (files: Record<FileField, File | null>) => {
      const token = ++latest.current
      const form = new FormData()
      for (const { field } of FILES) {
        const file = files[field]
        if (file) form.append(field, file)
      }
      const { readingId } = await unwrap(
        api.POST('/api/public/postings/{postingId}/readings', {
          params: { path: { postingId } },
          body: form as unknown as Record<string, never>,
        }),
      )
      for (;;) {
        await sleep(POLL_MS)
        if (token !== latest.current) return null
        const status = (await unwrap(
          api.GET('/api/public/postings/{postingId}/readings/{readingId}', {
            params: { path: { postingId, readingId } },
          }),
        )) as unknown as ReadingStatus
        if (token !== latest.current) return null
        if (status.status !== 'READING') return { readingId, status }
        if (status.slots) progress.current?.(status)
      }
    },
  })
  const cancel = () => {
    latest.current += 1
    mutation.reset()
  }
  return { ...mutation, cancel }
}

/** 확인 대화 한 번. 처리 단계(status)를 onStep으로 넘기고 마지막 done의 결과를 돌려준다 */
export async function postTurn(
  postingId: string,
  request: {
    session: string
    readingId: string | null
    slots: IntakeSlots
    answers: { questionId: string; text: string }[]
    input: TurnInput
  },
  onStep: (step: ChatStep) => void,
): Promise<IntakeTurnResult> {
  const stream = await unwrap(
    api.POST('/api/public/postings/{postingId}/intake/turn', {
      params: { path: { postingId } },
      // 생성 타입은 칸의 빈 값(null)을 받지 않게 나온다. 서버는 null을 받는다
      body: request as unknown as Schemas['IntakeTurnRequest'],
      parseAs: 'stream',
    }),
  )
  if (!stream) throw new ApiError(502, 'AI_UNAVAILABLE', '')
  for await (const { event, data } of readEvents(stream)) {
    if (event === 'status') onStep(JSON.parse(data) as ChatStep)
    else if (event === 'done') return JSON.parse(data) as IntakeTurnResult
    else if (event === 'error') {
      const error = JSON.parse(data) as Schemas['ChatError']
      throw new ApiError(error.status, error.code, '')
    }
  }
  throw new ApiError(502, 'AI_UNAVAILABLE', '')
}

type OpValues = Pick<StructuredValues, SlotKey | 'answers'>
type AnyCard = {
  id: string
  source: CardSource | null
  start?: string
  end?: string
  current?: boolean
  lines?: { id: string; value: string }[]
  skills?: string[]
  [field: string]: unknown
}

/**
 * 칸 변경을 지금 칸 값에 적용한다. 그사이 지원자가 직접 고쳐 대상이 없어졌거나 맞지 않는 변경은 건너뛴다.
 * changed는 바뀐 곳(카드 c1, 칸 c1.company, 기간 c1.period, 줄 c1.l3, 기술 c1.skills, 문항 answers.q1)이다
 */
export function applyOps(
  values: OpValues,
  ops: IntakeOp[],
  form: ApplicationFormSpec,
): { values: OpValues; changed: string[]; touched: Set<SlotKey | 'answers'> } {
  const next = structuredClone(values)
  const changed: string[] = []
  const touched = new Set<SlotKey | 'answers'>()
  const lists = next as unknown as Record<SlotKey, AnyCard[]>
  const enabled = (key: SlotKey) =>
    form.sections.find((section) => section.kind === KINDS[key])?.enabled ?? false
  const skillsOn = form.sections.find((section) => section.kind === 'PROJECT')?.skills ?? false
  const find = (id: string | null | undefined) => {
    for (const key of KEYS) {
      const card = lists[key].find((item) => item.id === id)
      if (card) return { key, card }
    }
    return null
  }
  const ids = () =>
    new Set(
      KEYS.flatMap((key) =>
        lists[key].flatMap((card) => [card.id, ...(card.lines ?? []).map((line) => line.id)]),
      ),
    )

  for (const op of ops) {
    if (op.op === 'setAnswer') {
      // 빈 글이면 답을 비운다 (AI가 쓴 첫 초안을 되돌릴 때). 이미 빈 답은 그대로 둔다
      const answer = next.answers.find((item) => item.questionId === op.questionId)
      const text = (op.text ?? '').trim()
      if (!answer || (!text && !answer.text.trim())) continue
      answer.text = text
      changed.push(`answers.${op.questionId}`)
      touched.add('answers')
      continue
    }
    if (op.op === 'addCard') {
      const added = (
        [
          ['careers', op.career],
          ['projects', op.project],
          ['education', op.education],
          ['activities', op.activity],
          ['awards', op.award],
          ['certificates', op.certificate],
          ['languages', op.language],
        ] as const
      ).find(([, card]) => card)
      const [key, card] = added ?? []
      if (!key || !card) continue
      const used = ids()
      if (!enabled(key) || used.has(card.id)) continue
      const value = fromSlot(key, card as never) as unknown as AnyCard
      if (value.lines?.some((line) => used.has(line.id))) continue
      if (!skillsOn && value.skills) value.skills = []
      insertAt(lists[key], value, op.index)
      changed.push(card.id)
      touched.add(key)
      continue
    }
    const found = find(op.card)
    if (!found) continue
    const { key, card } = found
    touched.add(key)
    if (op.op === 'moveLine') {
      const target = find(op.to)
      if (target) touched.add(target.key)
    }
    switch (op.op) {
      case 'set': {
        const field = op.field ?? ''
        if (!FIELDS[key].includes(field)) break
        const value = (op.value ?? '').trim()
        if (!value && field === NAMES[key]) break
        if (
          value &&
          (field === 'start' || field === 'end' || field === 'date') &&
          !PERIOD.test(value)
        )
          break
        const start = field === 'start' ? value : (card.start ?? '')
        const end = field === 'end' ? value : (card.end ?? '')
        if (start && end && end < start) break
        card[field] = value
        if (field === 'end' && value) card.current = false
        changed.push(
          field === 'start' || field === 'end' ? `${card.id}.period` : `${card.id}.${field}`,
        )
        break
      }
      case 'setCurrent':
        if (card.current === undefined || op.current == null) break
        card.current = op.current
        if (op.current) card.end = ''
        changed.push(`${card.id}.period`)
        break
      case 'removeCard':
        lists[key] = lists[key].filter((item) => item !== card)
        break
      case 'addLine': {
        if (!card.lines || !op.line || !op.text || ids().has(op.line)) break
        insertAt(card.lines, { id: op.line, value: op.text }, op.index)
        changed.push(`${card.id}.${op.line}`)
        break
      }
      case 'setLine': {
        const line = card.lines?.find((item) => item.id === op.line)
        if (!line || !op.text) break
        line.value = op.text
        changed.push(`${card.id}.${line.id}`)
        break
      }
      case 'removeLine':
        if (card.lines) card.lines = card.lines.filter((item) => item.id !== op.line)
        break
      case 'moveLine': {
        const line = card.lines?.find((item) => item.id === op.line)
        const target = find(op.to)
        if (!line || !target?.card.lines || target.card === card) break
        card.lines = card.lines?.filter((item) => item !== line)
        insertAt(target.card.lines, line, op.index)
        changed.push(`${target.card.id}.${line.id}`)
        break
      }
      case 'addSkill': {
        const skill = (op.skill ?? '').trim()
        if (!card.skills || !skillsOn || !skill) break
        if (card.skills.some((item) => item.toLowerCase() === skill.toLowerCase())) break
        insertAt(card.skills, skill, op.index)
        changed.push(`${card.id}.skills`)
        break
      }
      case 'removeSkill':
        if (card.skills) card.skills = card.skills.filter((item) => item !== op.skill)
        break
    }
  }
  return { values: next, changed, touched }
}

/**
 * 지원서 확인 대화. 칸 값은 폼이 들고, 턴마다 지금 칸을 보내고 돌려받은 변경을 폼에 적용한다.
 * AI가 이번 턴에 바꾼 곳(changed)은 다음 AI 턴까지 초록으로 보인다.
 * 대화를 잃으면(ai 서버가 다시 떴을 때) 답한 질문을 빼고 다시 시작한 뒤 보낸 것을 다시 보낸다. 대화 중에 생긴
 * 질문(수정안, 되묻기)에 고른 번호와 닫기는 다시 연 대화의 다른 질문에 답이 될 수 있어 보내지 않고 다시 말해 달라고 한다.
 */
export function useIntake(
  postingId: string,
  spec: ApplicationFormSpec,
  form: UseFormReturn<StructuredValues>,
) {
  const session = useRef<string | null>(null)
  const readingId = useRef<string | null>(null)
  const resolved = useRef<string[]>([])
  const [messages, setMessages] = useState<IntakeMessage[]>([])
  const [question, setQuestion] = useState<IntakeQuestion | null>(null)
  // 보낼 때 묻고 있던 질문. 대화를 잃었을 때 그 답을 다시 보낼지 정한다
  const asking = useRef<IntakeQuestion | null>(null)
  const [remaining, setRemaining] = useState(0)
  const [changed, setChanged] = useState<ReadonlySet<string>>(new Set())
  const [steps, setSteps] = useState<ChatStep[]>([])
  const [pending, setPending] = useState(false)

  const call = useCallback(
    async (input: TurnInput, onStep: (step: ChatStep) => void) => {
      session.current ??= crypto.randomUUID()
      const values = form.getValues()
      return postTurn(
        postingId,
        {
          session: session.current,
          readingId: readingId.current,
          slots: toSlots(values),
          answers: values.answers.filter((answer) => answer.text.trim()),
          input,
        },
        onStep,
      )
    },
    [form, postingId],
  )

  const take = useCallback(
    (result: IntakeTurnResult, extra?: { steps: ChatStep[]; seconds: number }) => {
      const values = form.getValues()
      const applied = applyOps(values, result.ops, spec)
      const options = { shouldDirty: true, shouldValidate: form.formState.isSubmitted }
      for (const key of applied.touched) form.setValue(key, applied.values[key], options)
      setChanged(new Set(applied.changed))
      if (result.reply)
        setMessages((list) => [...list, { role: 'ai', text: result.reply, ...extra }])
      asking.current = result.question
      setQuestion(result.question)
      setRemaining(result.remaining)
      resolved.current = [...resolved.current, ...result.resolved]
    },
    [form, spec],
  )

  const turn = useCallback(
    async (input: TurnInput) => {
      setPending(true)
      setSteps([])
      const started = Date.now()
      let received: ChatStep[] = []
      const onStep = (step: ChatStep) => {
        received = addStep(received, step)
        setSteps(received)
      }
      const answered = asking.current
      const finish = (result: IntakeTurnResult) =>
        take(
          result,
          received.length
            ? { steps: received, seconds: Math.round((Date.now() - started) / 1000) }
            : undefined,
        )
      try {
        let result = await call(input, onStep)
        if (result.sessionLost && input.kind !== 'START') {
          // 답한 질문은 빼고 남은 질문부터 다시 연다. 다시 연 첫 답은 보이지 않는다
          const restarted = await call({ kind: 'START', resolved: resolved.current }, onStep)
          // 대화 중에 생긴 질문(수정안, 되묻기)에 고른 번호와 닫기는 다시 연 대화의 다른 질문에 답이 될 수 있다
          if (input.kind !== 'MESSAGE' && answered?.total === 0) {
            finish({ ...restarted, reply: LOST_ANSWER })
            return
          }
          take({ ...restarted, reply: '' })
          result = await call(input, onStep)
        }
        finish(result)
      } catch (error) {
        setMessages((list) => [...list, { role: 'ai', text: errorMessage(error) }])
      } finally {
        setPending(false)
        setSteps([])
      }
    },
    [call, take],
  )

  /** 대화를 새로 연다. 파일 읽기가 끝났으면 그 읽기 ID로 연다(남은 질문과 읽은 파일이 붙는다) */
  const start = useCallback(
    (reading: string | null, notice?: string) => {
      readingId.current = reading
      session.current = crypto.randomUUID()
      resolved.current = []
      asking.current = null
      setQuestion(null)
      setRemaining(0)
      setMessages(notice ? [{ role: 'ai', text: notice }] : [])
      void turn({ kind: 'START' })
    },
    [turn],
  )

  /** 대화를 바꾸지 않고 패널에 알림 한 줄을 더한다 (파일 읽기 실패) */
  const notify = (text: string) => setMessages((list) => [...list, { role: 'ai', text }])

  const say = (text: string) => {
    setMessages((list) => [...list, { role: 'user', text }])
    void turn({ kind: 'MESSAGE', text })
  }

  const pick = (choice: number) => {
    const label = question?.options[choice - 1]
    setMessages((list) => [
      ...list,
      { role: 'user', text: label ? `${choice}. ${label}` : String(choice) },
    ])
    void turn({ kind: 'PICK', choices: [choice] })
  }

  /** 수정안 카드의 [수정]. 그 번호의 수정안을 넣게 한다 */
  const fix = (choice: number) => {
    setMessages((list) => [...list, { role: 'user', text: `${choice}번 수정` }])
    void turn({ kind: 'PICK', choices: [choice] })
  }

  /** 수정안 카드의 [모두 수정]. 카드의 모든 번호를 고른다 */
  const fixAll = () => {
    const count = Math.min(question?.edits.length ?? 0, MAX_PICKS)
    if (count === 0) return
    setMessages((list) => [...list, { role: 'user', text: '모두 수정' }])
    void turn({ kind: 'PICK', choices: Array.from({ length: count }, (_, index) => index + 1) })
  }

  /** 수정안 카드의 [그만 볼게요] */
  const dismiss = () => {
    setMessages((list) => [...list, { role: 'user', text: '그만 볼게요' }])
    void turn({ kind: 'DISMISS' })
  }

  return {
    messages,
    question,
    remaining,
    changed,
    steps,
    pending,
    start,
    notify,
    say,
    pick,
    fix,
    fixAll,
    dismiss,
  }
}

/** 파일 읽기 결과로 폼의 칸과 쪽 문서를 모두 바꾼다 */
export function replaceSlots(form: UseFormReturn<StructuredValues>, slots: IntakeSlots) {
  const values = fromSlots(slots)
  for (const key of KEYS) form.setValue(key, values[key], { shouldDirty: true })
  form.setValue('documents', slots.documents ?? [], { shouldDirty: true })
}

/** 출처 글. 예: 이력서 1쪽, 포트폴리오 3–5쪽, 대화 */
export function sourceLabel(source: CardSource | null): string {
  if (!source) return ''
  if (source.kind === 'CHAT') return '대화'
  const { label } = fileOf(source.kind)
  const pages = [...source.pages].sort((a, b) => a - b)
  if (pages.length === 0) return label
  const contiguous = pages.every((page, index) => index === 0 || page === pages[index - 1] + 1)
  const text =
    pages.length === 1
      ? String(pages[0])
      : contiguous
        ? `${pages[0]}–${pages.at(-1)}`
        : pages.join(', ')
  return `${label} ${text}쪽`
}

/** 그 파일을 옮긴 쪽 문서를 지운다 */
export function dropDocument(form: UseFormReturn<StructuredValues>, kind: FileKind) {
  const documents = form.getValues('documents')
  if (!documents.some((document) => document.type === kind)) return
  form.setValue(
    'documents',
    documents.filter((document) => document.type !== kind),
    { shouldDirty: true },
  )
}

/** 아직 없는 쪽 문서만 더한다. 이미 있는 문서는 지원자가 고쳤을 수 있어 그대로 둔다 */
export function addDocuments(form: UseFormReturn<StructuredValues>, added: PageDocument[]) {
  const documents = form.getValues('documents')
  const missing = added.filter((item) => !documents.some(({ type }) => type === item.type))
  if (missing.length > 0) {
    form.setValue('documents', [...documents, ...missing], { shouldDirty: true })
  }
}

/** 그 파일에서 온 카드를 지운다. 대화나 직접 입력으로 만든 카드는 둔다 */
export function dropFileCards(form: UseFormReturn<StructuredValues>, kind: FileKind) {
  for (const key of KEYS) {
    const cards = form.getValues(key) as { source: CardSource | null }[]
    if (!cards.some((card) => card.source?.kind === kind)) continue
    form.setValue(key, cards.filter((card) => card.source?.kind !== kind) as never, {
      shouldDirty: true,
    })
  }
}
