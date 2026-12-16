import { zodResolver } from '@hookform/resolvers/zod'
import { ArrowRight, ChevronRight, LoaderCircle, Sparkles } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { FormProvider, useForm, useFormContext, useWatch, type FieldErrors } from 'react-hook-form'

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from '@/components/ui/resizable'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import {
  reviseError,
  submitError,
  useReviseApplication,
  useSchoolCheck,
  useSubmitApplication,
  type ApplicationInput,
  type MyApplication,
  type SchoolCheck,
} from '@/features/apply/api'
import { Consent, Field, FilePicker, SchoolNameDialog } from '@/features/apply/ApplicationForm'
import { SlotCards } from '@/features/apply/ApplicationSlots'
import { DocumentPages } from '@/features/apply/DocumentPages'
import { IntakePanel } from '@/features/apply/IntakePanel'
import {
  addDocuments,
  dropDocument,
  dropFileCards,
  READ_FAILED,
  replaceSlots,
  useFileReading,
  useIntake,
} from '@/features/apply/intake'
import { SlotMarksContext, useSlotMark } from '@/features/apply/marks'
import { PhotoField } from '@/features/apply/PhotoField'
import {
  emptyValues,
  fileOf,
  FIGURE_MARK,
  FILES,
  fromContent,
  hasPages,
  PASSWORD,
  SLOT_KEYS,
  structuredSchema,
  toContent,
  tooLong,
  type FileField,
  type FileKind,
  type IntakeSlots,
  type Originals,
  type StructuredValues,
} from '@/features/apply/structured'
import {
  SECTION_LABELS,
  type ApplicationFormSpec,
  type SectionKind,
} from '@/features/posting/applicationForm'
import type { PublicPosting } from '@/features/posting/api'
import { BlindNotice } from '@/features/posting/CareersPosting'
import { formatDateTime } from '@/lib/format'
import { useMediaQuery } from '@/lib/use-media-query'
import { cn } from '@/lib/utils'

const STEP_ONE = [
  'name',
  'email',
  'phone',
  'password',
  'passwordConfirm',
  'consentPrivacy',
] as const
const STEPS = ['정보 입력과 동의', '지원서 작성', '제출'] as const
/** 칸에 나눠 넣지 않고 쪽마다 문서로 옮기는 파일 */
const PAGED_FILES = [
  { field: 'portfolio', kind: 'PORTFOLIO', label: '포트폴리오' },
  { field: 'experience', kind: 'EXPERIENCE', label: '경험기술서' },
] as const
/** 파일마다 값 하나를 둔 객체 */
const byField = <T,>(value: (file: (typeof FILES)[number]) => T) =>
  Object.fromEntries(FILES.map((file) => [file.field, value(file)])) as Record<FileField, T>

/**
 * 대화를 처음 열 때 입력창에 넣어 볼 수 있는 글. 누르면 입력창에 들어가고 보내지는 않는다.
 * 읽은 파일(searchable)이 있으면 그 파일에서 다시 찾는 글을 먼저 두고, 빈 칸부터 적는 글은 뺀다(칸이 이미 채워져 있다)
 */
function examples(spec: ApplicationFormSpec, searchable: FileField | null): string[] {
  const on = (kind: SectionKind) =>
    spec.sections.some((section) => section.kind === kind && section.enabled)
  const file = FILES.find((item) => item.field === searchable)?.label
  return [
    searchable ? `${file}에서 ○○ 부분 다시 찾아 줘` : null,
    on('CAREER') ? '○○에서 2023.03부터 백엔드 개발을 하고 있어요' : null,
    on('PROJECT') ? '○○ 프로젝트를 2024.01부터 2024.06까지 4명이 함께 했어요' : null,
    !searchable && on('CAREER') && on('PROJECT') ? '경력이 없어요. 프로젝트부터 적을게요' : null,
    spec.questions.length > 0 ? '1번 문항 초안 써 줘' : null,
    '오타 확인해 줘',
  ].filter((example): example is string => example !== null)
}

/** 제출한 지원서를 고칠 때 넘기는 값 */
type Revision = {
  application: MyApplication
  onRevised: (result: MyApplication) => void
  onCancel: () => void
}

/**
 * 공고마다 HR이 정한 구성의 지원서. 1단계에서 기본 정보와 동의를 받고, 2단계에서 올린 파일을 AI가 읽어 칸을 채운 뒤
 * 지원자가 오른쪽 확인 패널의 질문에 답하거나 직접 고친다. 칸에 채운 글이 지원서이고, 올린 파일은 원본으로 남는다.
 * revision을 넘기면 제출한 지원서를 값이 채워진 2단계로 열어 고친다. 기본 정보 · 비밀번호 · 동의 · 사진은 고치지 않는다
 */
export function StructuredApplicationForm({
  posting,
  form: spec,
  onSubmitted,
  onStarted,
  revision,
}: {
  posting: PublicPosting
  form: ApplicationFormSpec
  onSubmitted?: (result: { applicationNo: number; name: string }) => void
  /** 2단계로 넘어갔을 때. 공고가 그사이 마감돼도 화면은 지원서를 그대로 둔다 */
  onStarted?: () => void
  revision?: Revision
}) {
  const submit = useSubmitApplication(posting.postingId)
  const revise = useReviseApplication(posting.postingId)
  const checkSchools = useSchoolCheck(posting.postingId)
  // 고치는 지원서에 먼저 올린 원본. 새로 고르지 않으면 그대로 남는다
  const originals: Originals | undefined =
    revision && byField(({ kind }) => revision.application.files.some((file) => file.type === kind))
  const [step, setStep] = useState<1 | 2>(revision ? 2 : 1)
  const started = useRef(false)
  const [found, setFound] = useState<{
    input: ApplicationInput
    documents: SchoolCheck['documents']
  } | null>(null)
  const [serverError, setServerError] = useState('')
  const [photo, setPhoto] = useState<File | null>(null)
  const [readingKey, setReadingKey] = useState(0)
  // 끝난 읽기. read는 그 읽기에서 글을 읽은 파일이다
  const [reading, setReading] = useState<{
    id: string
    submitUntil: string | null
    read: FileKind[]
  } | null>(null)
  const [replacing, setReplacing] = useState<{ id: string; slots: IntakeSlots } | null>(null)
  const form = useForm<StructuredValues>({
    resolver: zodResolver(structuredSchema(spec, originals)),
    defaultValues: revision
      ? fromContent(revision.application.content, spec, revision.application)
      : emptyValues(spec),
  })
  // 읽기를 시작할 때 칸이 비어 있었으면 다 읽은 파일의 카드를 바로 채워 보인다. 끝날 때까지는 고치지 못하게 잠근다
  const [fillWhileReading, setFillWhileReading] = useState(false)
  const [readSoFar, setReadSoFar] = useState<FileKind[]>([])
  // 마지막으로 읽기를 시작한 파일. 고른 파일이 이와 같으면 파일 읽기를 다시 누르지 못한다
  const [readFiles, setReadFiles] = useState<Record<FileField, File | null> | null>(null)
  const fileReading = useFileReading(posting.postingId, (progress) => {
    if (!fillWhileReading || !progress.slots) return
    replaceSlots(form, progress.slots)
    setReadSoFar(progress.documents.map((document) => document.type))
  })
  const intake = useIntake(posting.postingId, spec, form)
  const values = useWatch({ control: form.control })
  const errors = form.formState.errors
  const enabled = spec.sections.filter((section) => section.enabled)
  const skills = spec.sections.find((section) => section.kind === 'PROJECT')?.skills ?? false
  const validate = { shouldValidate: form.formState.isSubmitted }
  const readingNow = fileReading.isPending
  // 아직 읽는 파일 (이력서를 먼저 다 읽었으면 포트폴리오)
  const rest = FILES.filter(({ field, kind }) => values[field] && !readSoFar.includes(kind)).map(
    ({ label }) => label,
  )
  const documents = values.documents ?? []
  const figures =
    Object.values(SLOT_KEYS).some((key) =>
      JSON.stringify(values[key] ?? []).includes(FIGURE_MARK),
    ) || documents.some(({ pages }) => pages?.some((page) => page.text?.includes('**그림 설명**')))
  // 쪽 문서로 옮긴 파일과, 지금 읽고 있어 곧 문서가 생길 파일
  const written = PAGED_FILES.filter(({ kind }) => documents.some(({ type }) => type === kind))
  const paged = PAGED_FILES.filter(
    (file) =>
      written.includes(file) ||
      (readingNow && Boolean(values[file.field]) && !readSoFar.includes(file.kind)),
  )
  const wide = useMediaQuery('(min-width: 1024px)')

  // 고치는 지원서는 바로 2단계로 열어 확인 대화를 시작한다
  useEffect(() => {
    if (!revision || started.current) return
    started.current = true
    intake.start(null)
  }, [revision, intake])

  // 2단계에서 화면을 떠나면 적은 내용과 대화가 사라진다
  useEffect(() => {
    if (step !== 2) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [step])

  const empty =
    enabled.filter(
      (section) =>
        section.required &&
        (values[SLOT_KEYS[section.kind]]?.length ?? 0) === 0 &&
        !(section.kind === 'PROJECT' && hasPages(documents)),
    ).length +
    (values.answers ?? []).filter((answer) => !answer?.text?.trim()).length +
    (spec.files === 'REQUIRED' &&
    !values.resume &&
    !values.portfolio &&
    !originals?.resume &&
    !originals?.portfolio
      ? 1
      : 0)
  const status = [
    intake.remaining > 0 ? `남은 질문 ${intake.remaining}개` : null,
    empty > 0 ? `빈 필수 칸 ${empty}개` : null,
  ]
    .filter(Boolean)
    .join(' · ')

  const next = async () => {
    if (!(await form.trigger([...STEP_ONE], { shouldFocus: true }))) return
    setStep(2)
    onStarted?.()
    if (!started.current) {
      started.current = true
      intake.start(null)
    }
  }

  /** 지금 올린 파일을 함께 읽는다. 끝나면 칸을 채우고(이미 칸이 있으면 묻고) 대화를 새로 연다 */
  const read = () => {
    const files = byField(({ field }) => form.getValues(field))
    if (FILES.every(({ field }) => !files[field])) return
    setReadFiles(files)
    setReading(null)
    setReadingKey((key) => key + 1)
    setReadSoFar([])
    const current = form.getValues()
    const filled =
      Object.values(SLOT_KEYS).some((key) => current[key].length > 0) || hasPages(current.documents)
    setFillWhileReading(!filled)
    fileReading.mutate(files, {
      onSuccess: (result) => {
        if (!result) return
        setReadSoFar([])
        const { readingId, status: read } = result
        if (read.status !== 'DONE' || !read.slots || !read.documents.some((item) => item.read)) {
          setReadFiles(null)
          intake.notify(READ_FAILED)
          return
        }
        setReading({
          id: readingId,
          submitUntil: read.submitUntil,
          read: read.documents.filter((document) => document.read).map((document) => document.type),
        })
        if (filled) {
          setReplacing({ id: readingId, slots: read.slots })
          return
        }
        replaceSlots(form, read.slots)
        intake.start(readingId)
      },
      onError: () => {
        setReadFiles(null)
        intake.notify(READ_FAILED)
      },
    })
  }

  /** 쪽 문서는 그 파일을 옮긴 글이라, 다른 파일로 바꾸면 앞 파일의 문서를 지운다 */
  const pickFile = (field: FileField, picked: File | null) => {
    form.setValue(field, picked, validate)
    dropDocument(form, byField(({ kind }) => kind)[field])
  }

  /** 파일을 빼면 그 파일에서 온 카드를 지운다. 읽는 중이면 읽기를 멈추고 파일 읽기를 다시 누르게 한다 */
  const removeFile = (field: FileField) => {
    form.setValue(field, null, validate)
    if (readingNow) {
      fileReading.cancel()
      setReadFiles(null)
    } else if (readFiles) {
      setReadFiles({ ...readFiles, [field]: null })
    }
    const { kind } = FILES.find((file) => file.field === field) ?? FILES[0]
    dropDocument(form, kind)
    // 고치는 지원서는 새 파일을 빼면 먼저 올린 원본이 남으니 그 원본의 카드는 두고 문서는 되살린다
    if (!originals?.[field]) dropFileCards(form, kind)
    else {
      const submitted = revision?.application.content.documents ?? []
      addDocuments(
        form,
        submitted.filter((document) => document.type === kind),
      )
    }
  }
  const picked = FILES.some(({ field }) => values[field])
  // 파일에서 다시 찾을 수 있는 파일. 읽기가 끝났고 아직 올려 둔 파일이다 (포트폴리오를 먼저 고른다)
  const searchable =
    (['portfolio', 'experience', 'resume'] as const).find(
      (field) => values[field] && reading?.read.includes(byField(({ kind }) => kind)[field]),
    ) ?? null
  const alreadyRead =
    readFiles !== null && FILES.every(({ field }) => readFiles[field] === (values[field] ?? null))

  const send = (input: ApplicationInput) => {
    if (revision) {
      revise.mutate(
        {
          content: input.content ?? '',
          resume: input.resume,
          portfolio: input.portfolio,
          experience: input.experience,
          readingId: input.readingId,
        },
        {
          onSuccess: (result) => revision.onRevised(result),
          onError: (error) => setServerError(reviseError(error)),
        },
      )
      return
    }
    submit.mutate(input, {
      onSuccess: (result) => onSubmitted?.(result),
      onError: (error) => setServerError(submitError(error)),
    })
  }

  const onValid = (data: StructuredValues) => {
    setServerError('')
    const input: ApplicationInput = {
      name: data.name.trim(),
      email: data.email.trim(),
      phone: data.phone,
      certificates: '',
      consentPrivacy: data.consentPrivacy,
      consentAi: data.consentAi,
      resume: data.resume,
      coverLetter: null,
      portfolio: data.portfolio,
      experience: data.experience,
      photo: posting.content.blind ? null : photo,
      content: JSON.stringify(toContent(data, spec, originals)),
      readingId: reading?.id ?? null,
      password: data.password,
    }
    // 학교 이름은 올린 파일에서만 찾는다. 칸에 적은 글은 서버가 가려 저장한다
    if (!posting.content.blind || FILES.every(({ field }) => !input[field])) {
      send(input)
      return
    }
    checkSchools.mutate(input, {
      onSuccess: ({ documents }) =>
        documents.length > 0 ? setFound({ input, documents }) : send(input),
      onError: () => send(input),
    })
  }

  const onInvalid = (invalid: FieldErrors<StructuredValues>) => {
    if (STEP_ONE.some((field) => invalid[field])) {
      setStep(1)
      return
    }
    const order: { id: string; fields: (keyof StructuredValues)[] }[] = [
      { id: 'files', fields: ['resume'] },
      ...enabled.map((section) => ({
        id: section.kind.toLowerCase(),
        fields: [SLOT_KEYS[section.kind]],
      })),
      { id: 'documents', fields: ['documents'] },
      { id: 'answers', fields: ['answers'] },
    ]
    const first = order.find((entry) => entry.fields.some((field) => invalid[field]))
    document
      .getElementById(`apply-${first?.id}`)
      ?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }

  const fileProps = (field: FileField) => ({
    value: values[field] ?? null,
    // 경험기술서는 선택이라 파일 필수 오류를 표시하지 않는다
    error: Boolean(errors.resume && !values.resume && !values.portfolio && field !== 'experience'),
    onChange: (picked: File | null) => pickFile(field, picked),
    onRemove: () => removeFile(field),
  })

  const header = (
    <header className="flex min-h-16 shrink-0 flex-wrap items-center gap-x-6 gap-y-2 border-b px-6 py-3">
      <div className="flex min-w-0 items-center gap-3">
        <h1 className="shrink-0 text-xl font-bold">{revision ? '지원서 고치기' : '지원서 작성'}</h1>
        <span className="truncate text-sm text-muted-foreground">
          {posting.content.title} · 마감 {formatDateTime(posting.closeAt)}
          {reading?.submitUntil &&
            ` · 이 파일로 ${formatDateTime(reading.submitUntil)}까지 제출할 수 있어요`}
        </span>
      </div>
      <ol
        aria-label="단계"
        hidden={Boolean(revision)}
        className="flex items-center gap-1.5 text-sm"
      >
        {STEPS.map((label, index) => (
          <li key={label} className="flex items-center gap-1.5">
            {index > 0 && <ChevronRight className="size-4 text-muted-foreground/60" />}
            {index === 0 && step === 2 ? (
              <button
                type="button"
                onClick={() => setStep(1)}
                className="text-muted-foreground underline-offset-2 hover:underline"
              >
                {label}
              </button>
            ) : (
              <span
                aria-current={index + 1 === step ? 'step' : undefined}
                className={cn(index + 1 === step ? 'font-semibold' : 'text-muted-foreground')}
              >
                {label}
              </span>
            )}
          </li>
        ))}
      </ol>
      <div className="ml-auto flex shrink-0 items-center gap-3">
        {step === 1 ? (
          <Button type="button" className="min-w-20" onClick={() => void next()}>
            다음
            <ArrowRight />
          </Button>
        ) : (
          <>
            {status && <span className="text-sm text-muted-foreground">{status}</span>}
            {revision && (
              <Button type="button" variant="outline" onClick={revision.onCancel}>
                취소
              </Button>
            )}
            <Button
              type="submit"
              className="min-w-20"
              disabled={
                readingNow || submit.isPending || revise.isPending || checkSchools.isPending
              }
            >
              {revision ? '고친 내용 제출' : '제출하기'}
            </Button>
          </>
        )}
      </div>
    </header>
  )

  const content = (
    <div className="mx-auto max-w-[760px] space-y-6 px-6 py-6">
      {posting.content.blind && <BlindNotice />}
      {!posting.content.blind && !revision && (
        <Field id="photo" label="증명사진" required={false}>
          <PhotoField onChange={setPhoto} />
        </Field>
      )}
      {spec.files !== 'NONE' && (
        <Field
          id="files"
          label="파일"
          required={spec.files === 'REQUIRED'}
          format="PDF"
          error={Boolean(errors.resume)}
        >
          <div className="grid grid-cols-3 gap-2">
            {FILES.map(({ field, label }) => (
              <div key={field} className="min-w-0 space-y-1">
                <span className="text-xs text-muted-foreground">
                  {label}
                  {field === 'experience' && ' (선택)'}
                </span>
                <FilePicker label={label} {...fileProps(field)} />
              </div>
            ))}
          </div>
          <ReadButton
            ready={picked && !alreadyRead && !readingNow}
            reading={readingNow}
            onClick={read}
          />
          {revision?.application.files.map((file) => (
            <p key={file.type} className="text-xs text-muted-foreground">
              제출한 {fileOf(file.type).label}: {file.fileName}
              {values[fileOf(file.type).field] ? ' → 새 파일로 바꿔요' : ''}
            </p>
          ))}
          <p className="text-xs text-muted-foreground">
            {revision
              ? '새로 고르고 파일 읽기를 누르면 읽고 원본을 그 파일로 바꿔요. 고르지 않으면 제출한 파일이 그대로 남아요.'
              : '파일을 다 고른 뒤 파일 읽기를 누르면 함께 읽어요. 이력서는 아래 칸을 채우고, 포트폴리오와 경험기술서는 쪽마다 문서로 옮겨요. 파일은 원본으로 함께 제출돼요.'}
          </p>
          {figures && (
            <p className="text-xs text-ai">
              그림과 차트는 AI가 글로 설명했어요. 보라색으로 표시한 그림 설명이 맞는지 확인하고 고쳐
              주세요. 담당자도 이 글을 읽어요.
            </p>
          )}
          {errors.resume?.message && (
            <p className="text-xs text-destructive">{errors.resume.message}</p>
          )}
        </Field>
      )}
      <SlotMarksContext
        value={{ changed: intake.changed, targets: new Set(intake.question?.targets) }}
      >
        {enabled.map((section) => (
          <Field
            key={section.kind}
            id={section.kind.toLowerCase()}
            label={SECTION_LABELS[section.kind]}
            required={section.required}
            error={Boolean(errors[SLOT_KEYS[section.kind]])}
          >
            {section.kind === 'PROJECT' && hasPages(documents) && (
              <p className="text-xs text-muted-foreground">
                올린 {written.map(({ label }) => label).join(', ')} 내용은 아래 문서로 들어가요. 더
                적을 프로젝트가 없으면 비워 두세요.
              </p>
            )}
            {!readingNow ? (
              <SlotCards kind={section.kind} skills={skills} />
            ) : readSoFar.length > 0 && (values[SLOT_KEYS[section.kind]]?.length ?? 0) > 0 ? (
              <div className="space-y-2">
                <fieldset disabled aria-busy className="opacity-90">
                  <SlotCards kind={section.kind} skills={skills} />
                </fieldset>
                <ReadingNote rest={rest} />
              </div>
            ) : (
              <ReadingSlot label={SECTION_LABELS[section.kind]} />
            )}
          </Field>
        ))}
        <div id="apply-documents" className="space-y-6 empty:hidden">
          {paged.map(({ field, kind, label }) => (
            <Field
              key={kind}
              id={`document-${field}`}
              label={`${label} 문서`}
              required={false}
              error={false}
            >
              {written.some((file) => file.kind === kind) ? (
                <>
                  <p className="text-xs text-muted-foreground">
                    올린 파일을 쪽마다 글로 옮겼어요. 원본과 다른 곳이 있으면 고쳐 주세요. 담당자도
                    이 문서를 읽어요.
                  </p>
                  <fieldset disabled={readingNow} aria-busy={readingNow} className="space-y-2">
                    <DocumentPages type={kind} label={label} file={values[field] ?? null} />
                  </fieldset>
                </>
              ) : (
                <ReadingSlot label={`${label} 글`} />
              )}
            </Field>
          ))}
        </div>
        {spec.questions.length > 0 && (
          <Field id="answers" label="회사 문항" required error={Boolean(errors.answers)}>
            <div className="space-y-4">
              {spec.questions.map((question, index) => (
                <Answer
                  key={question.id}
                  index={index}
                  question={question}
                  length={values.answers?.[index]?.text?.length ?? 0}
                  error={errors.answers?.[index]?.text?.message}
                />
              ))}
            </div>
          </Field>
        )}
      </SlotMarksContext>
      {serverError && (
        <p role="alert" className="text-sm text-destructive">
          {serverError}
        </p>
      )}
    </div>
  )

  const panel = (
    <IntakePanel
      messages={intake.messages}
      question={intake.question}
      pending={intake.pending}
      steps={intake.steps}
      reading={readingNow ? readingKey : null}
      examples={examples(spec, searchable)}
      onSend={intake.say}
      onPick={intake.pick}
      onFix={intake.fix}
      onFixAll={intake.fixAll}
      onDismiss={intake.dismiss}
    />
  )

  return (
    <FormProvider {...form}>
      <form
        noValidate
        onSubmit={(event) => void form.handleSubmit(onValid, onInvalid)(event)}
        className="flex min-h-0 flex-1 flex-col"
      >
        {header}

        <div hidden={step !== 1} className="min-h-0 flex-1 overflow-auto">
          <div className="mx-auto max-w-[760px] space-y-6 px-6 py-6">
            <Field
              id="basic"
              label="기본 정보"
              required
              error={Boolean(errors.name || errors.email || errors.phone)}
            >
              <div className="grid grid-cols-3 gap-2">
                {(
                  [
                    ['name', '이름', 'text'],
                    ['email', '이메일', 'email'],
                    ['phone', '연락처', 'tel'],
                  ] as const
                ).map(([name, label, type]) => (
                  <label key={name} className="block space-y-1">
                    <span className="text-xs text-muted-foreground">{label}</span>
                    <Input
                      aria-label={label}
                      type={type}
                      aria-invalid={Boolean(errors[name])}
                      {...form.register(name)}
                    />
                  </label>
                ))}
              </div>
            </Field>
            <Field
              id="password"
              label="비밀번호"
              required
              error={Boolean(errors.password || errors.passwordConfirm)}
            >
              <div className="grid grid-cols-2 gap-2">
                {(
                  [
                    ['password', '비밀번호', 'new-password'],
                    ['passwordConfirm', '비밀번호 확인', 'new-password'],
                  ] as const
                ).map(([name, label, autoComplete]) => (
                  <label key={name} className="block space-y-1">
                    <span className="text-xs text-muted-foreground">{label}</span>
                    <Input
                      aria-label={label}
                      type="password"
                      autoComplete={autoComplete}
                      maxLength={PASSWORD.max}
                      aria-invalid={Boolean(errors[name])}
                      {...form.register(name)}
                    />
                    {errors[name]?.message && (
                      <span className="block text-xs text-destructive">{errors[name].message}</span>
                    )}
                  </label>
                ))}
              </div>
              <p className="text-xs text-muted-foreground">
                제출한 지원서를 이메일과 이 비밀번호로 다시 보고 고칠 수 있어요. {PASSWORD.min}자
                이상 적어 주세요.
              </p>
            </Field>
            <Field id="consent" label="동의" required error={Boolean(errors.consentPrivacy)}>
              <div className="space-y-2.5">
                <Consent
                  checked={Boolean(values.consentPrivacy)}
                  onChange={(checked) =>
                    form.setValue('consentPrivacy', checked, {
                      shouldValidate: Boolean(errors.consentPrivacy),
                    })
                  }
                  label="개인정보 수집·이용에 동의합니다."
                  title="개인정보 수집·이용 안내"
                  body={`수집 항목: 이름, 이메일, 연락처, 비밀번호(암호화해 보관), 지원서에 적은 내용, 올린 파일, 선택한 증명사진\n이용 목적: ${posting.companyName} 채용 전형 진행과 결과 안내\n보관 기간: 채용 종료 후 회사가 정한 기간까지 보관한 뒤 파기합니다.\n동의하지 않으면 지원할 수 없어요.`}
                />
                <Consent
                  checked={Boolean(values.consentAi)}
                  onChange={(checked) =>
                    form.setValue('consentAi', checked, {
                      shouldValidate: Boolean(errors.consentPrivacy),
                    })
                  }
                  label="AI 활용 안내를 확인했습니다."
                  title="AI 활용 안내"
                  body={`올린 파일은 지원서 칸을 채우려고 AI가 먼저 읽어요. 제출 전에 직접 확인하고 고칠 수 있어요.\n제출한 자료는 채용 담당자의 검토를 돕기 위해 AI가 분석해요.\nAI는 근거를 정리하고 검토 순서를 제안할 뿐이며, 합격 · 불합격은 채용 담당자가 직접 결정합니다.\n나이, 성별, 출신 지역, 혼인 여부, 신체 조건은 분석과 탐색에 쓰지 않아요.`}
                />
              </div>
            </Field>
          </div>
        </div>

        {/* 공고 작성 화면처럼 왼쪽은 지원서, 오른쪽은 AI 확인. 넓은 화면에서는 경계를 끌어 너비를 바꾼다 */}
        <div hidden={step !== 2} className="min-h-0 flex-1">
          {wide ? (
            <ResizablePanelGroup id="apply-editor" className="h-full">
              <ResizablePanel id="apply-content" minSize={420} className="overflow-auto">
                {content}
              </ResizablePanel>
              <ResizableHandle withHandle aria-label="AI 확인 너비 조절" />
              <ResizablePanel
                id="apply-intake"
                defaultSize={360}
                minSize={300}
                groupResizeBehavior="preserve-pixel-size"
              >
                {panel}
              </ResizablePanel>
            </ResizablePanelGroup>
          ) : (
            <div className="h-full overflow-auto">
              {content}
              <div className="h-[560px] border-t">{panel}</div>
            </div>
          )}
        </div>

        <AlertDialog open={replacing !== null} onOpenChange={(open) => !open && setReplacing(null)}>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>지원서 칸과 문서를 파일 내용으로 바꿀까요?</AlertDialogTitle>
              <AlertDialogDescription>
                지금 칸과 문서에 적힌 내용은 지워지고, 회사 문항 답은 그대로 남아요.
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel
                onClick={() => addDocuments(form, replacing?.slots.documents ?? [])}
              >
                그대로 두기
              </AlertDialogCancel>
              <AlertDialogAction
                onClick={() => {
                  if (!replacing) return
                  replaceSlots(form, replacing.slots)
                  intake.start(replacing.id)
                  setReplacing(null)
                }}
              >
                바꾸기
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
        <SchoolNameDialog
          documents={found?.documents ?? null}
          onReupload={() => {
            setFound(null)
            document
              .getElementById('apply-files')
              ?.scrollIntoView({ behavior: 'smooth', block: 'center' })
          }}
          onSubmit={() => {
            if (found) send(found.input)
            setFound(null)
          }}
          onClose={() => setFound(null)}
        />
      </form>
    </FormProvider>
  )
}

function Answer({
  index,
  question,
  length,
  error,
}: {
  index: number
  question: ApplicationFormSpec['questions'][number]
  length: number
  error: string | undefined
}) {
  const { register } = useFormContext<StructuredValues>()
  const marked = useSlotMark(`answers.${question.id}`)
  const over = length > question.maxLength
  const message = over ? tooLong(question.maxLength) : error
  return (
    <div className="space-y-1.5">
      <label htmlFor={`apply-answer-${index}`} className="text-sm font-medium">
        {question.text}
      </label>
      <Textarea
        id={`apply-answer-${index}`}
        rows={question.maxLength > 100 ? 5 : 2}
        aria-invalid={Boolean(message)}
        className={marked}
        {...register(`answers.${index}.text`)}
      />
      <div className="flex justify-between text-xs">
        <span className="text-destructive">{message}</span>
        <span className={cn('text-muted-foreground', over && 'text-destructive')}>
          {length} / {question.maxLength}
        </span>
      </div>
    </div>
  )
}

/** 먼저 읽은 파일의 카드 아래에 남은 파일을 읽고 있다고 알린다 */
function ReadingNote({ rest }: { rest: string[] }) {
  return (
    <p className="flex items-center gap-2 text-xs text-ai">
      <LoaderCircle className="size-3.5 animate-spin motion-reduce:animate-none" />
      {rest.length > 0 ? `${rest.join(' · ')}도 읽고 있어요.` : '마저 읽고 있어요.'} 다 읽으면 고칠
      수 있어요.
    </p>
  )
}

/** 파일을 읽는 동안 채워질 칸 자리. 빛이 지나가고 무엇을 찾는지 적어 둔다. */
function ReadingSlot({ label }: { label: string }) {
  return (
    <div
      aria-hidden
      className="relative h-24 w-full overflow-hidden rounded-md border border-ai/15 bg-ai-soft/60 p-4"
    >
      <div className="flex items-center gap-2 text-xs text-ai">
        <LoaderCircle className="size-3.5 animate-spin motion-reduce:animate-none" />
        파일에서 {label} 찾는 중
      </div>
      <div className="mt-3 space-y-2">
        <Skeleton className="h-2.5 w-3/4 bg-ai/10" />
        <Skeleton className="h-2.5 w-1/2 bg-ai/10 [animation-delay:200ms]" />
      </div>
      <div className="pointer-events-none absolute inset-0 animate-[reading-sweep_1.6s_ease-in-out_infinite] bg-gradient-to-r from-transparent via-white/60 to-transparent motion-reduce:hidden" />
    </div>
  )
}

/** 파일 읽기 버튼. 누를 수 있으면 AI 색으로 채우고 바깥 고리가 은은하게 퍼진다 (움직임 줄이기면 색만) */
function ReadButton({
  ready,
  reading,
  onClick,
}: {
  ready: boolean
  reading: boolean
  onClick: () => void
}) {
  const filled = ready || reading
  return (
    <span className="relative inline-flex w-fit">
      {ready && (
        <span
          aria-hidden
          className="absolute inset-0 animate-ping rounded-lg bg-ai/30 [animation-duration:1.8s] motion-reduce:hidden"
        />
      )}
      <Button
        type="button"
        variant={filled ? 'default' : 'outline'}
        size="lg"
        disabled={!ready}
        onClick={onClick}
        className={cn(
          "relative h-11 rounded-lg px-6 text-base font-semibold [&_svg:not([class*='size-'])]:size-5",
          filled && 'bg-ai text-white hover:bg-ai/90 disabled:opacity-80',
        )}
      >
        {reading ? <LoaderCircle className="animate-spin" aria-hidden /> : <Sparkles aria-hidden />}
        {reading ? '읽는 중…' : '파일 읽기'}
      </Button>
    </span>
  )
}
