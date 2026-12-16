import { z } from 'zod'

import type { ApplicationFormSpec, SectionKind } from '@/features/posting/applicationForm'

/** 카드 하나의 출처. 파일이면 그 파일의 쪽(1부터), 대화면 CHAT이다. 직접 추가한 카드는 출처가 없다(null) */
export type FileKind = 'RESUME' | 'PORTFOLIO' | 'EXPERIENCE'
export type FileField = 'resume' | 'portfolio' | 'experience'
/** 지원자가 올리는 파일. 경험기술서는 늘 선택이라 파일 필수 공고에서도 이력서나 포트폴리오가 있어야 한다 */
export const FILES: { field: FileField; kind: FileKind; label: string }[] = [
  { field: 'resume', kind: 'RESUME', label: '이력서' },
  { field: 'portfolio', kind: 'PORTFOLIO', label: '포트폴리오' },
  { field: 'experience', kind: 'EXPERIENCE', label: '경험기술서' },
]
/** 종류가 kind인 파일. kind는 FILES에 늘 있다 */
export const fileOf = (kind: string) => FILES.find((file) => file.kind === kind) ?? FILES[0]

export type CardSource = { kind: FileKind | 'CHAT'; pages: number[] }

/** 쪽마다 문서로 옮긴 파일. 글은 마크다운이고(PageMarkdownView) 지원자가 원본과 견줘 고친다 */
export type PageDocument = {
  type: 'PORTFOLIO' | 'EXPERIENCE'
  pages: { number: number; text: string }[]
}

/** 글이 있는 쪽이 하나라도 있는지. 이런 문서가 있으면 필수인 프로젝트 칸을 비워도 된다 */
export const hasPages = (documents: { pages?: { text?: string }[] }[]) =>
  documents.some((document) => document.pages?.some((page) => page.text?.trim()))

/** 공통 칸 지원서(backend ApplicationContent) 요청 JSON. 문항 글은 서버가 공고 구성에서 채운다 */
export type ApplicationContent = {
  careers: {
    company: string
    role: string | null
    start: string | null
    end: string | null
    lines: string[]
    source: CardSource | null
  }[]
  projects: {
    name: string
    where: string | null
    start: string | null
    end: string | null
    team: string | null
    lines: string[]
    skills: string[]
    source: CardSource | null
  }[]
  education: {
    school: string
    major: string | null
    degree: string | null
    start: string | null
    end: string | null
    source: CardSource | null
  }[]
  /** 교육 과정, 부트캠프, 동아리, 대외활동. 예전에 낸 지원서에는 없을 수 있다 */
  activities?: {
    name: string
    where: string | null
    start: string | null
    end: string | null
    lines: string[]
    source: CardSource | null
  }[]
  /** 수상. 예전에 낸 지원서에는 없을 수 있다 */
  awards?: {
    name: string
    where: string | null
    date: string | null
    lines: string[]
    source: CardSource | null
  }[]
  certificates: { name: string; date: string | null; source: CardSource | null }[]
  /** 어학 시험. 예전에 낸 지원서에는 없을 수 있다 */
  languages?: {
    name: string
    score: string | null
    date: string | null
    source: CardSource | null
  }[]
  answers: { questionId: string; text: string }[]
  /** 쪽마다 문서로 옮긴 포트폴리오, 경험기술서. 예전에 낸 지원서에는 없을 수 있다 */
  documents?: PageDocument[]
}

/**
 * 지원서를 쓰는 동안 칸 값(확인 대화가 주고받는 모양). 카드와 한 일 줄마다 짧은 ID가 붙고,
 * 빈 값은 null, 재직 중이면 끝이 null이다. 제출할 때는 ID를 빼고 ApplicationContent로 보낸다
 */
export type IntakeSlots = {
  careers: {
    id: string
    company: string
    role: string | null
    start: string | null
    end: string | null
    current: boolean
    lines: { id: string; text: string }[]
    source: CardSource | null
  }[]
  projects: {
    id: string
    name: string
    where: string | null
    team: string | null
    start: string | null
    end: string | null
    current: boolean
    lines: { id: string; text: string }[]
    skills: string[]
    source: CardSource | null
  }[]
  education: {
    id: string
    school: string
    major: string | null
    degree: string | null
    start: string | null
    end: string | null
    current: boolean
    source: CardSource | null
  }[]
  activities: {
    id: string
    name: string
    where: string | null
    start: string | null
    end: string | null
    current: boolean
    lines: { id: string; text: string }[]
    source: CardSource | null
  }[]
  awards: {
    id: string
    name: string
    where: string | null
    date: string | null
    lines: { id: string; text: string }[]
    source: CardSource | null
  }[]
  certificates: { id: string; name: string; date: string | null; source: CardSource | null }[]
  languages: {
    id: string
    name: string
    score: string | null
    date: string | null
    source: CardSource | null
  }[]
  /** 파일 읽기 결과에만 있다. 확인 대화에는 보내지 않는다 */
  documents?: PageDocument[]
}

/** 칸 종류마다 폼 값의 이름. backend ApplicationContent의 필드 이름과 같다 */
export const SLOT_KEYS = {
  CAREER: 'careers',
  PROJECT: 'projects',
  EDUCATION: 'education',
  ACTIVITY: 'activities',
  AWARD: 'awards',
  CERTIFICATE: 'certificates',
  LANGUAGE: 'languages',
} as const satisfies Record<SectionKind, string>

/** AI가 쓴 그림 설명 줄의 표시 (ai 서버 intake.reading.figure_label) */
export const FIGURE_MARK = '쪽 그림 설명]'

/** 길이 상한. backend ApplicationContent와 같다 */
export const LIMITS = {
  name: 100,
  label: 50,
  lines: 20,
  line: 300,
  skills: 20,
  skill: 50,
  page: 10_000,
}

export const REQUIRED = '필수 항목이에요.'
/** 지원서를 조회하고 고칠 때 쓸 비밀번호 길이. backend ApplicationService와 같다 */
export const PASSWORD = { min: 8, max: 64 }
export const FILE_REQUIRED = '이력서나 포트폴리오 파일을 하나 이상 올려 주세요.'
const PERIOD = /^(19|20)\d{2}\.(0[1-9]|1[0-2])$/
const PERIOD_FORMAT = 'YYYY.MM 형식으로 적어 주세요.'

export function tooLong(max: number) {
  return `${max}자까지 쓸 수 있어요.`
}

const line = z.object({ id: z.string(), value: z.string() })
const period = { start: z.string(), end: z.string(), current: z.boolean() }
const file = z.instanceof(File).nullable()
const card = {
  id: z.string(),
  source: z
    .object({
      kind: z.enum(['RESUME', 'PORTFOLIO', 'EXPERIENCE', 'CHAT']),
      pages: z.array(z.number()),
    })
    .nullable(),
}

const shape = z.object({
  name: z.string().trim().min(1).max(100),
  email: z.email(),
  phone: z.string().regex(/^[0-9+\-() ]{9,20}$/),
  password: z.string(),
  passwordConfirm: z.string(),
  careers: z.array(
    z.object({ ...card, company: z.string(), role: z.string(), ...period, lines: z.array(line) }),
  ),
  projects: z.array(
    z.object({
      ...card,
      name: z.string(),
      where: z.string(),
      ...period,
      lines: z.array(line),
      skills: z.array(z.string()),
    }),
  ),
  education: z.array(
    z.object({ ...card, school: z.string(), major: z.string(), degree: z.string(), ...period }),
  ),
  activities: z.array(
    z.object({ ...card, name: z.string(), where: z.string(), ...period, lines: z.array(line) }),
  ),
  awards: z.array(
    z.object({
      ...card,
      name: z.string(),
      where: z.string(),
      date: z.string(),
      lines: z.array(line),
    }),
  ),
  certificates: z.array(z.object({ ...card, name: z.string(), date: z.string() })),
  languages: z.array(z.object({ ...card, name: z.string(), score: z.string(), date: z.string() })),
  answers: z.array(z.object({ questionId: z.string(), text: z.string() })),
  documents: z.array(
    z.object({
      type: z.enum(['PORTFOLIO', 'EXPERIENCE']),
      pages: z.array(z.object({ number: z.number(), text: z.string() })),
    }),
  ),
  resume: file,
  portfolio: file,
  experience: file,
  consentPrivacy: z.boolean(),
  consentAi: z.boolean(),
})

export type StructuredValues = z.infer<typeof shape>
type Period = { start: string; end: string; current: boolean }
type Path = (string | number)[]

/**
 * 제출한 지원서를 고칠 때 먼저 올린 원본 파일. 새로 고르지 않으면 이 원본이 그대로 남아,
 * 파일 필수 검사와 카드 출처가 이 파일을 함께 본다
 */
export type Originals = Record<FileField, boolean>

/**
 * 공고 구성에 맞춘 검사. 칸 전체의 오류는 `<칸>.root`에 둔다.
 * originals가 있으면 제출한 지원서를 고치는 중이라 비밀번호와 동의는 다시 받지 않는다
 */
export function structuredSchema(form: ApplicationFormSpec, originals?: Originals) {
  const maxLength = new Map(form.questions.map((question) => [question.id, question.maxLength]))
  return shape.superRefine((values, context) => {
    const issue = (path: Path, message: string) =>
      context.addIssue({ code: 'custom', path, message })
    const text = (path: Path, value: string, max: number, required = false) => {
      const trimmed = value.trim()
      if (required && !trimmed) issue(path, REQUIRED)
      else if (trimmed.length > max) issue(path, tooLong(max))
    }
    const lines = (path: Path, values: { value: string }[]) =>
      values.forEach((entry, i) => text([...path, i, 'value'], entry.value, LIMITS.line))
    // current가 null이면 진행 중을 고르는 칸이 없다. 끝을 비우면 아직 진행 중으로 본다
    const dates = (path: Path, entry: Period, current: string | null, startRequired: boolean) => {
      const start = entry.start.trim()
      const end = entry.current ? '' : entry.end.trim()
      if (!start) {
        if (startRequired) issue([...path, 'start'], REQUIRED)
        else if (end) issue([...path, 'start'], '시작을 먼저 적어 주세요.')
        return
      }
      if (!PERIOD.test(start)) issue([...path, 'start'], PERIOD_FORMAT)
      if (entry.current) return
      if (!end) {
        if (current) issue([...path, 'end'], `끝을 적거나 ${current}을 골라 주세요.`)
      } else if (!PERIOD.test(end)) issue([...path, 'end'], PERIOD_FORMAT)
      else if (PERIOD.test(start) && end < start) issue([...path, 'end'], '끝이 시작보다 앞서요.')
    }

    for (const section of form.sections) {
      const key = SLOT_KEYS[section.kind]
      const written = section.kind === 'PROJECT' && hasPages(values.documents)
      if (section.enabled && section.required && values[key].length === 0 && !written) {
        issue([key, 'root'], REQUIRED)
      }
    }
    values.careers.forEach((career, i) => {
      text(['careers', i, 'company'], career.company, LIMITS.name, true)
      text(['careers', i, 'role'], career.role, LIMITS.label)
      dates(['careers', i], career, '재직 중', true)
      lines(['careers', i, 'lines'], career.lines)
    })
    values.projects.forEach((project, i) => {
      text(['projects', i, 'name'], project.name, LIMITS.name, true)
      text(['projects', i, 'where'], project.where, LIMITS.label)
      dates(['projects', i], project, null, false)
      lines(['projects', i, 'lines'], project.lines)
    })
    values.education.forEach((entry, i) => {
      text(['education', i, 'school'], entry.school, LIMITS.name, true)
      text(['education', i, 'major'], entry.major, LIMITS.name)
      text(['education', i, 'degree'], entry.degree, LIMITS.label)
      dates(['education', i], entry, '재학 중', false)
    })
    values.activities.forEach((activity, i) => {
      text(['activities', i, 'name'], activity.name, LIMITS.name, true)
      text(['activities', i, 'where'], activity.where, LIMITS.label)
      dates(['activities', i], activity, null, false)
      lines(['activities', i, 'lines'], activity.lines)
    })
    values.awards.forEach((award, i) => {
      text(['awards', i, 'name'], award.name, LIMITS.name, true)
      text(['awards', i, 'where'], award.where, LIMITS.label)
      const date = award.date.trim()
      if (date && !PERIOD.test(date)) issue(['awards', i, 'date'], PERIOD_FORMAT)
      lines(['awards', i, 'lines'], award.lines)
    })
    values.certificates.forEach((certificate, i) => {
      text(['certificates', i, 'name'], certificate.name, LIMITS.name, true)
      const date = certificate.date.trim()
      if (date && !PERIOD.test(date)) issue(['certificates', i, 'date'], PERIOD_FORMAT)
    })
    values.languages.forEach((language, i) => {
      text(['languages', i, 'name'], language.name, LIMITS.name, true)
      text(['languages', i, 'score'], language.score, LIMITS.label)
      const date = language.date.trim()
      if (date && !PERIOD.test(date)) issue(['languages', i, 'date'], PERIOD_FORMAT)
    })
    values.answers.forEach((answer, i) =>
      text(['answers', i, 'text'], answer.text, maxLength.get(answer.questionId) ?? 0, true),
    )
    values.documents.forEach((document, i) =>
      document.pages.forEach((page, j) =>
        text(['documents', i, 'pages', j, 'text'], page.text, LIMITS.page),
      ),
    )
    const hasFile = values.resume || values.portfolio || originals?.resume || originals?.portfolio
    if (form.files === 'REQUIRED' && !hasFile) issue(['resume'], FILE_REQUIRED)
    if (originals) return
    if (!values.consentPrivacy || !values.consentAi) issue(['consentPrivacy'], REQUIRED)
    if (values.password.length < PASSWORD.min || values.password.length > PASSWORD.max) {
      issue(['password'], `${PASSWORD.min}~${PASSWORD.max}자로 적어 주세요.`)
    } else if (!values.password.trim()) issue(['password'], '공백만으로는 쓸 수 없어요.')
    else if (values.password !== values.passwordConfirm) {
      issue(['passwordConfirm'], '비밀번호가 서로 달라요.')
    }
  })
}

export function emptyValues(form: ApplicationFormSpec): StructuredValues {
  return {
    name: '',
    email: '',
    phone: '',
    password: '',
    passwordConfirm: '',
    careers: [],
    projects: [],
    education: [],
    activities: [],
    awards: [],
    certificates: [],
    languages: [],
    documents: [],
    answers: form.questions.map((question) => ({ questionId: question.id, text: '' })),
    resume: null,
    portfolio: null,
    experience: null,
    consentPrivacy: false,
    consentAi: false,
  }
}

let sequence = 0

/**
 * 화면에서 만든 카드(c)와 한 일 줄(l)의 ID. 파일 읽기와 대화가 만든 ID(c1, l3)와 겹치지 않게 u를 붙인다
 */
export function localId(prefix: 'c' | 'l') {
  sequence += 1
  return `${prefix}u${sequence}`
}

type Slots = Pick<StructuredValues, SlotKey>
export type SlotKey =
  'careers' | 'projects' | 'education' | 'activities' | 'awards' | 'certificates' | 'languages'

/** 직접 추가하는 빈 카드. 출처가 없다 */
export function newCard<K extends SlotKey>(key: K): Slots[K][number] {
  const period = { start: '', end: '', current: false }
  const cards = {
    careers: {
      id: localId('c'),
      source: null,
      company: '',
      role: '',
      ...period,
      lines: [{ id: localId('l'), value: '' }],
    },
    projects: {
      id: localId('c'),
      source: null,
      name: '',
      where: '',
      ...period,
      lines: [{ id: localId('l'), value: '' }],
      skills: [],
    },
    education: { id: localId('c'), source: null, school: '', major: '', degree: '', ...period },
    activities: {
      id: localId('c'),
      source: null,
      name: '',
      where: '',
      ...period,
      lines: [{ id: localId('l'), value: '' }],
    },
    awards: {
      id: localId('c'),
      source: null,
      name: '',
      where: '',
      date: '',
      lines: [{ id: localId('l'), value: '' }],
    },
    certificates: { id: localId('c'), source: null, name: '', date: '' },
    languages: { id: localId('c'), source: null, name: '', score: '', date: '' },
  } satisfies { [Key in SlotKey]: Slots[Key][number] }
  return cards[key]
}

/**
 * 검사를 마친 값을 보낼 JSON으로 옮긴다. 꺼진 칸은 비우고, 빈 값은 null, 빈 줄은 뺀다.
 * originals는 고치는 지원서에 먼저 올린 원본이다
 */
export function toContent(
  values: StructuredValues,
  form: ApplicationFormSpec,
  originals?: Originals,
): ApplicationContent {
  const enabled = (kind: SectionKind) =>
    form.sections.find((section) => section.kind === kind)?.enabled ?? false
  const skills = form.sections.find((section) => section.kind === 'PROJECT')?.skills ?? false
  const optional = (value: string) => value.trim() || null
  // 함께 올리지 않은 파일을 가리키는 출처는 보내지 않는다 (파일을 뺀 뒤 남은 출처)
  const source = (value: CardSource | null) => {
    if (!value) return null
    if (value.kind === 'CHAT') return value
    const { field } = fileOf(value.kind)
    return values[field] || originals?.[field] ? value : null
  }
  const end = (entry: Period) => (entry.current ? null : optional(entry.end))
  const kept = (lines: { value: string }[]) =>
    lines.map((entry) => entry.value.trim()).filter(Boolean)
  return {
    careers: !enabled('CAREER')
      ? []
      : values.careers.map((career) => ({
          company: career.company.trim(),
          role: optional(career.role),
          start: optional(career.start),
          end: end(career),
          lines: kept(career.lines),
          source: source(career.source),
        })),
    projects: !enabled('PROJECT')
      ? []
      : values.projects.map((project) => ({
          name: project.name.trim(),
          where: optional(project.where),
          start: optional(project.start),
          end: end(project),
          team: null,
          lines: kept(project.lines),
          skills: skills ? project.skills : [],
          source: source(project.source),
        })),
    education: !enabled('EDUCATION')
      ? []
      : values.education.map((entry) => ({
          school: entry.school.trim(),
          major: optional(entry.major),
          degree: optional(entry.degree),
          start: optional(entry.start),
          end: end(entry),
          source: source(entry.source),
        })),
    activities: !enabled('ACTIVITY')
      ? []
      : values.activities.map((activity) => ({
          name: activity.name.trim(),
          where: optional(activity.where),
          start: optional(activity.start),
          end: end(activity),
          lines: kept(activity.lines),
          source: source(activity.source),
        })),
    awards: !enabled('AWARD')
      ? []
      : values.awards.map((award) => ({
          name: award.name.trim(),
          where: optional(award.where),
          date: optional(award.date),
          lines: kept(award.lines),
          source: source(award.source),
        })),
    certificates: !enabled('CERTIFICATE')
      ? []
      : values.certificates.map((certificate) => ({
          name: certificate.name.trim(),
          date: optional(certificate.date),
          source: source(certificate.source),
        })),
    languages: !enabled('LANGUAGE')
      ? []
      : values.languages.map((language) => ({
          name: language.name.trim(),
          score: optional(language.score),
          date: optional(language.date),
          source: source(language.source),
        })),
    answers: values.answers.map((answer) => ({
      questionId: answer.questionId,
      text: answer.text.trim(),
    })),
    // 빈 쪽과, 함께 올리지 않은 파일의 문서는 뺀다
    documents: values.documents
      .filter(({ type }) => values[fileOf(type).field] || originals?.[fileOf(type).field])
      .map(({ type, pages }) => ({ type, pages: pages.filter((page) => page.text.trim()) }))
      .filter(({ pages }) => pages.length > 0),
  }
}

/** 지금 칸 값을 확인 대화가 주고받는 모양으로. 빈 줄은 빼고 빈 값은 null로 보낸다 */
export function toSlots(values: Slots): IntakeSlots {
  const optional = (value: string) => value.trim() || null
  const end = (entry: Period) => (entry.current ? null : optional(entry.end))
  const lines = (entries: { id: string; value: string }[]) =>
    entries
      .filter((entry) => entry.value.trim())
      .map((entry) => ({ id: entry.id, text: entry.value.trim() }))
  return {
    careers: values.careers.map((career) => ({
      id: career.id,
      company: career.company.trim(),
      role: optional(career.role),
      start: optional(career.start),
      end: end(career),
      current: career.current,
      lines: lines(career.lines),
      source: career.source,
    })),
    projects: values.projects.map((project) => ({
      id: project.id,
      name: project.name.trim(),
      where: optional(project.where),
      team: null,
      start: optional(project.start),
      end: end(project),
      current: project.current,
      lines: lines(project.lines),
      skills: project.skills,
      source: project.source,
    })),
    education: values.education.map((entry) => ({
      id: entry.id,
      school: entry.school.trim(),
      major: optional(entry.major),
      degree: optional(entry.degree),
      start: optional(entry.start),
      end: end(entry),
      current: entry.current,
      source: entry.source,
    })),
    activities: values.activities.map((activity) => ({
      id: activity.id,
      name: activity.name.trim(),
      where: optional(activity.where),
      start: optional(activity.start),
      end: end(activity),
      current: activity.current,
      lines: lines(activity.lines),
      source: activity.source,
    })),
    awards: values.awards.map((award) => ({
      id: award.id,
      name: award.name.trim(),
      where: optional(award.where),
      date: optional(award.date),
      lines: lines(award.lines),
      source: award.source,
    })),
    certificates: values.certificates.map((certificate) => ({
      id: certificate.id,
      name: certificate.name.trim(),
      date: optional(certificate.date),
      source: certificate.source,
    })),
    languages: values.languages.map((language) => ({
      id: language.id,
      name: language.name.trim(),
      score: optional(language.score),
      date: optional(language.date),
      source: language.source,
    })),
  }
}

type SlotCard<K extends SlotKey> = IntakeSlots[K][number]

/** 확인 대화나 파일 읽기가 준 카드를 폼 값으로 */
export function fromSlot<K extends SlotKey>(key: K, card: SlotCard<K>): Slots[K][number] {
  const text = (value: string | null | undefined) => value ?? ''
  const lines = (entries: { id: string; text: string }[]) =>
    entries.map((entry) => ({ id: entry.id, value: entry.text }))
  const base = { id: card.id, source: card.source ?? null }
  const forms: { [Key in SlotKey]: (card: SlotCard<Key>) => Slots[Key][number] } = {
    careers: (career) => ({
      ...base,
      company: career.company,
      role: text(career.role),
      start: text(career.start),
      end: text(career.end),
      current: career.current,
      lines: lines(career.lines),
    }),
    projects: (project) => ({
      ...base,
      name: project.name,
      where: text(project.where),
      start: text(project.start),
      end: text(project.end),
      // 프로젝트는 진행 중을 따로 고르지 않는다. 끝이 비어 있으면 진행 중이다
      current: false,
      lines: lines(project.lines),
      skills: project.skills,
    }),
    education: (entry) => ({
      ...base,
      school: entry.school,
      major: text(entry.major),
      degree: text(entry.degree),
      start: text(entry.start),
      end: text(entry.end),
      current: entry.current,
    }),
    activities: (activity) => ({
      ...base,
      name: activity.name,
      where: text(activity.where),
      start: text(activity.start),
      end: text(activity.end),
      // 교육, 활동은 진행 중을 따로 고르지 않는다. 끝이 비어 있으면 진행 중이다
      current: false,
      lines: lines(activity.lines),
    }),
    awards: (award) => ({
      ...base,
      name: award.name,
      where: text(award.where),
      date: text(award.date),
      lines: lines(award.lines),
    }),
    certificates: (certificate) => ({
      ...base,
      name: certificate.name,
      date: text(certificate.date),
    }),
    languages: (language) => ({
      ...base,
      name: language.name,
      score: text(language.score),
      date: text(language.date),
    }),
  }
  return forms[key](card)
}

/** 파일 읽기 결과 칸 전체를 폼 값으로 */
export function fromSlots(slots: IntakeSlots): Slots {
  return {
    careers: slots.careers.map((card) => fromSlot('careers', card)),
    projects: slots.projects.map((card) => fromSlot('projects', card)),
    education: slots.education.map((card) => fromSlot('education', card)),
    activities: (slots.activities ?? []).map((card) => fromSlot('activities', card)),
    awards: (slots.awards ?? []).map((card) => fromSlot('awards', card)),
    certificates: slots.certificates.map((card) => fromSlot('certificates', card)),
    languages: (slots.languages ?? []).map((card) => fromSlot('languages', card)),
  }
}

/**
 * 제출한 공통 칸 지원서(ApplicationContent)를 고칠 폼 값으로. 경력 · 학력은 시작이 있고 끝이 비었으면 재직 중 · 재학 중이다.
 * 비밀번호와 동의는 다시 받지 않아 비워 두고 동의한 것으로 둔다
 */
export function fromContent(
  content: ApplicationContent,
  form: ApplicationFormSpec,
  basic: { name: string; email: string; phone: string },
): StructuredValues {
  const text = (value: string | null | undefined) => value ?? ''
  const lines = (entries: string[]) => entries.map((value) => ({ id: localId('l'), value }))
  const ongoing = (entry: { start: string | null; end: string | null }) =>
    Boolean(entry.start) && !entry.end
  const answers = new Map(content.answers.map((answer) => [answer.questionId, answer.text]))
  return {
    ...emptyValues(form),
    ...basic,
    consentPrivacy: true,
    consentAi: true,
    careers: content.careers.map((career) => ({
      id: localId('c'),
      source: career.source ?? null,
      company: career.company,
      role: text(career.role),
      start: text(career.start),
      end: text(career.end),
      current: ongoing(career),
      lines: lines(career.lines),
    })),
    projects: content.projects.map((project) => ({
      id: localId('c'),
      source: project.source ?? null,
      name: project.name,
      where: text(project.where),
      start: text(project.start),
      end: text(project.end),
      current: false,
      lines: lines(project.lines),
      skills: project.skills,
    })),
    education: content.education.map((entry) => ({
      id: localId('c'),
      source: entry.source ?? null,
      school: entry.school,
      major: text(entry.major),
      degree: text(entry.degree),
      start: text(entry.start),
      end: text(entry.end),
      current: ongoing(entry),
    })),
    activities: (content.activities ?? []).map((activity) => ({
      id: localId('c'),
      source: activity.source ?? null,
      name: activity.name,
      where: text(activity.where),
      start: text(activity.start),
      end: text(activity.end),
      current: false,
      lines: lines(activity.lines),
    })),
    awards: (content.awards ?? []).map((award) => ({
      id: localId('c'),
      source: award.source ?? null,
      name: award.name,
      where: text(award.where),
      date: text(award.date),
      lines: lines(award.lines),
    })),
    certificates: content.certificates.map((certificate) => ({
      id: localId('c'),
      source: certificate.source ?? null,
      name: certificate.name,
      date: text(certificate.date),
    })),
    languages: (content.languages ?? []).map((language) => ({
      id: localId('c'),
      source: language.source ?? null,
      name: language.name,
      score: text(language.score),
      date: text(language.date),
    })),
    answers: form.questions.map((question) => ({
      questionId: question.id,
      text: answers.get(question.id) ?? '',
    })),
    documents: content.documents ?? [],
  }
}
