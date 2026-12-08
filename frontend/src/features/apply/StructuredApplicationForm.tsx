import { zodResolver } from '@hookform/resolvers/zod'
import { ChevronRight, LoaderCircle } from 'lucide-react'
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
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import {
  submitError,
  useSchoolCheck,
  useSubmitApplication,
  type ApplicationInput,
  type SchoolCheck,
} from '@/features/apply/api'
import { Consent, Field, FilePicker, SchoolNameDialog } from '@/features/apply/ApplicationForm'
import { SlotCards } from '@/features/apply/ApplicationSlots'
import { IntakePanel } from '@/features/apply/IntakePanel'
import {
  clearSources,
  READ_FAILED,
  replaceSlots,
  useFileReading,
  useIntake,
} from '@/features/apply/intake'
import { SlotMarksContext, useSlotMark } from '@/features/apply/marks'
import { PhotoField } from '@/features/apply/PhotoField'
import {
  emptyValues,
  SLOT_KEYS,
  structuredSchema,
  toContent,
  tooLong,
  type IntakeSlots,
  type StructuredValues,
} from '@/features/apply/structured'
import {
  SECTION_LABELS,
  type ApplicationFormSpec,
  type SectionKind,
} from '@/features/posting/applicationForm'
import type { PublicPosting } from '@/features/posting/api'
import { formatDateTime } from '@/lib/format'
import { cn } from '@/lib/utils'

const STEP_ONE = ['name', 'email', 'phone', 'consentPrivacy'] as const
const STEPS = ['정보 입력과 동의', '지원서 작성', '제출'] as const
type FileField = 'resume' | 'portfolio'
const FILE_KINDS = { resume: 'RESUME', portfolio: 'PORTFOLIO' } as const

/** 대화를 처음 열 때 입력창에 넣어 볼 수 있는 글. 누르면 입력창에 들어가고 보내지는 않는다 */
function examples(spec: ApplicationFormSpec): string[] {
  const on = (kind: SectionKind) =>
    spec.sections.some((section) => section.kind === kind && section.enabled)
  return [
    on('CAREER') ? '○○에서 2023.03부터 백엔드 개발을 하고 있어요' : null,
    on('PROJECT') ? '○○ 프로젝트를 2024.01부터 2024.06까지 4명이 함께 했어요' : null,
    on('CAREER') && on('PROJECT') ? '경력이 없어요. 프로젝트부터 적을게요' : null,
    spec.questions.length > 0 ? '1번 문항 초안 써 줘' : null,
  ].filter((example): example is string => example !== null)
}

/**
 * 공고마다 HR이 정한 구성의 지원서. 1단계에서 기본 정보와 동의를 받고, 2단계에서 올린 파일을 AI가 읽어 칸을 채운 뒤
 * 지원자가 오른쪽 확인 패널의 질문에 답하거나 직접 고친다. 칸에 채운 글이 지원서이고, 올린 파일은 원본으로 남는다
 */
export function StructuredApplicationForm({
  posting,
  form: spec,
  onSubmitted,
  onStarted,
}: {
  posting: PublicPosting
  form: ApplicationFormSpec
  onSubmitted: (result: { applicationNo: number; name: string }) => void
  /** 2단계로 넘어갔을 때. 공고가 그사이 마감돼도 화면은 지원서를 그대로 둔다 */
  onStarted?: () => void
}) {
  const submit = useSubmitApplication(posting.postingId)
  const checkSchools = useSchoolCheck(posting.postingId)
  const fileReading = useFileReading(posting.postingId)
  const [step, setStep] = useState<1 | 2>(1)
  const started = useRef(false)
  const [found, setFound] = useState<{
    input: ApplicationInput
    documents: SchoolCheck['documents']
  } | null>(null)
  const [serverError, setServerError] = useState('')
  const [photo, setPhoto] = useState<File | null>(null)
  const [readingKey, setReadingKey] = useState(0)
  const [reading, setReading] = useState<{ id: string; submitUntil: string | null } | null>(null)
  const [replacing, setReplacing] = useState<{ id: string; slots: IntakeSlots } | null>(null)
  const form = useForm<StructuredValues>({
    resolver: zodResolver(structuredSchema(spec)),
    defaultValues: emptyValues(spec),
  })
  const intake = useIntake(posting.postingId, spec, form)
  const values = useWatch({ control: form.control })
  const errors = form.formState.errors
  const enabled = spec.sections.filter((section) => section.enabled)
  const skills = spec.sections.find((section) => section.kind === 'PROJECT')?.skills ?? false
  const validate = { shouldValidate: form.formState.isSubmitted }
  const readingNow = fileReading.isPending

  // 2단계에서 화면을 떠나면 적은 내용과 대화가 사라진다
  useEffect(() => {
    if (step !== 2) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [step])

  const empty =
    enabled.filter(
      (section) => section.required && (values[SLOT_KEYS[section.kind]]?.length ?? 0) === 0,
    ).length +
    (values.answers ?? []).filter((answer) => !answer?.text?.trim()).length +
    (spec.files === 'REQUIRED' && !values.resume && !values.portfolio ? 1 : 0)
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
    const files = { resume: form.getValues('resume'), portfolio: form.getValues('portfolio') }
    if (!files.resume && !files.portfolio) {
      fileReading.cancel()
      return
    }
    setReading(null)
    setReadingKey((key) => key + 1)
    fileReading.mutate(files, {
      onSuccess: (result) => {
        if (!result) return
        const { readingId, status: read } = result
        if (read.status !== 'DONE' || !read.slots) {
          intake.notify(READ_FAILED)
          return
        }
        setReading({ id: readingId, submitUntil: read.submitUntil })
        const current = form.getValues()
        if (Object.values(SLOT_KEYS).some((key) => current[key].length > 0)) {
          setReplacing({ id: readingId, slots: read.slots })
          return
        }
        replaceSlots(form, read.slots)
        intake.start(readingId)
      },
      onError: () => intake.notify(READ_FAILED),
    })
  }

  const pickFile = (field: FileField, picked: File | null) => {
    form.setValue(field, picked, validate)
    read()
  }

  /** 파일을 빼면 칸은 그대로 두고 그 파일에서 온 카드의 출처만 지운다. 읽는 중이면 남은 파일로 다시 읽는다 */
  const removeFile = (field: FileField) => {
    form.setValue(field, null, validate)
    clearSources(form, FILE_KINDS[field])
    if (readingNow) read()
  }

  const send = (input: ApplicationInput) =>
    submit.mutate(input, {
      onSuccess: (result) => onSubmitted(result),
      onError: (error) => setServerError(submitError(error)),
    })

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
      photo: posting.content.blind ? null : photo,
      content: JSON.stringify(toContent(data, spec)),
      readingId: reading?.id ?? null,
    }
    // 학교 이름은 올린 파일에서만 찾는다. 칸에 적은 글은 서버가 가려 저장한다
    if (!posting.content.blind || (!input.resume && !input.portfolio)) {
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
      { id: 'answers', fields: ['answers'] },
    ]
    const first = order.find((entry) => entry.fields.some((field) => invalid[field]))
    document
      .getElementById(`apply-${first?.id}`)
      ?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }

  const fileProps = (field: FileField) => ({
    value: values[field] ?? null,
    error: Boolean(errors.resume && !values.resume && !values.portfolio),
    onChange: (picked: File | null) => pickFile(field, picked),
    onRemove: () => removeFile(field),
  })

  return (
    <FormProvider {...form}>
      <form
        noValidate
        onSubmit={(event) => void form.handleSubmit(onValid, onInvalid)(event)}
        className="space-y-6"
      >
        <div className="flex flex-wrap items-end gap-x-4 gap-y-2">
          <div className="min-w-0 flex-1">
            <h1 className="text-xl font-bold">지원서 작성</h1>
            <p className="mt-1 text-xs text-muted-foreground">
              {posting.content.title} · 마감 {formatDateTime(posting.closeAt)}
              {reading?.submitUntil &&
                ` · 이 파일로 ${formatDateTime(reading.submitUntil)}까지 제출할 수 있어요`}
            </p>
          </div>
          {step === 2 && (
            <>
              {status && <span className="text-sm text-muted-foreground">{status}</span>}
              <Button
                type="submit"
                className="h-10 px-6"
                disabled={readingNow || submit.isPending || checkSchools.isPending}
              >
                제출하기
              </Button>
            </>
          )}
        </div>
        <ol aria-label="단계" className="flex items-center gap-1.5 text-sm">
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

        <div hidden={step !== 1} className="max-w-[640px] space-y-6">
          {!posting.content.blind && (
            <Field id="photo" label="증명사진" required={false}>
              <PhotoField onChange={setPhoto} />
            </Field>
          )}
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
                body={`수집 항목: 이름, 이메일, 연락처, 지원서에 적은 내용, 올린 파일, 선택한 증명사진\n이용 목적: ${posting.companyName} 채용 전형 진행과 결과 안내\n보관 기간: 채용 종료 후 회사가 정한 기간까지 보관한 뒤 파기합니다.\n동의하지 않으면 지원할 수 없어요.`}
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
          <div className="flex justify-end">
            <Button type="button" className="h-10 px-6" onClick={() => void next()}>
              다음
            </Button>
          </div>
        </div>

        <div hidden={step !== 2} className="lg:flex lg:items-start lg:gap-6">
          <div className="min-w-0 flex-1 space-y-6">
            {spec.files !== 'NONE' && (
              <Field
                id="files"
                label="파일"
                required={spec.files === 'REQUIRED'}
                format="PDF"
                error={Boolean(errors.resume)}
              >
                <div className="grid grid-cols-2 gap-2">
                  <div className="space-y-1">
                    <span className="text-xs text-muted-foreground">이력서</span>
                    <FilePicker label="이력서" {...fileProps('resume')} />
                  </div>
                  <div className="space-y-1">
                    <span className="text-xs text-muted-foreground">포트폴리오</span>
                    <FilePicker label="포트폴리오" {...fileProps('portfolio')} />
                  </div>
                </div>
                <p className="text-xs text-muted-foreground">
                  고르면 바로 읽어서 아래 칸을 채워요. 파일은 원본으로 함께 제출돼요.
                </p>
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
                  {readingNow ? (
                    <ReadingSlot label={SECTION_LABELS[section.kind]} />
                  ) : (
                    <SlotCards kind={section.kind} skills={skills} />
                  )}
                </Field>
              ))}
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
          <div className="mt-6 h-[560px] lg:sticky lg:top-6 lg:mt-0 lg:h-[calc(100vh-3rem)] lg:w-[360px] lg:shrink-0">
            <IntakePanel
              messages={intake.messages}
              question={intake.question}
              pending={intake.pending}
              steps={intake.steps}
              reading={readingNow ? readingKey : null}
              examples={examples(spec)}
              onSend={intake.say}
              onPick={intake.pick}
            />
          </div>
        </div>

        <AlertDialog open={replacing !== null} onOpenChange={(open) => !open && setReplacing(null)}>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>
                경력 · 프로젝트 · 학력 · 자격 칸을 파일 내용으로 바꿀까요?
              </AlertDialogTitle>
              <AlertDialogDescription>
                지금 칸에 적힌 내용은 지워지고, 회사 문항 답은 그대로 남아요.
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>그대로 두기</AlertDialogCancel>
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
