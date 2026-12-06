import { zodResolver } from '@hookform/resolvers/zod'
import { AlertCircle, CheckCircle2 } from 'lucide-react'
import { useState } from 'react'
import {
  FormProvider,
  useForm,
  useWatch,
  type DeepPartial,
  type FieldErrors,
} from 'react-hook-form'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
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
import { PhotoField } from '@/features/apply/PhotoField'
import {
  emptyValues,
  SLOT_KEYS,
  structuredSchema,
  toContent,
  tooLong,
  type StructuredValues,
} from '@/features/apply/structured'
import { SECTION_LABELS, type ApplicationFormSpec } from '@/features/posting/applicationForm'
import type { PublicPosting } from '@/features/posting/api'
import { formatDateTime } from '@/lib/format'
import { cn } from '@/lib/utils'

type Part = {
  id: string
  label: string
  required: boolean
  fields: (keyof StructuredValues)[]
  filled: (values: DeepPartial<StructuredValues>) => boolean
}

/** 지원서 작성 화면의 순서. 기본 정보, 구성 순서의 켠 칸, 회사 문항, 파일, 동의다 */
function parts(form: ApplicationFormSpec): Part[] {
  return [
    {
      id: 'basic',
      label: '기본 정보',
      required: true,
      fields: ['name', 'email', 'phone'],
      filled: (values) => Boolean(values.name?.trim() && values.email?.trim() && values.phone),
    },
    ...form.sections
      .filter((section) => section.enabled)
      .map((section) => {
        const key = SLOT_KEYS[section.kind]
        return {
          id: section.kind.toLowerCase(),
          label: SECTION_LABELS[section.kind],
          required: section.required,
          fields: [key],
          filled: (values: DeepPartial<StructuredValues>) => (values[key]?.length ?? 0) > 0,
        }
      }),
    ...(form.questions.length > 0
      ? [
          {
            id: 'answers',
            label: '회사 문항',
            required: true,
            fields: ['answers'] as (keyof StructuredValues)[],
            filled: (values: DeepPartial<StructuredValues>) =>
              (values.answers ?? []).every((answer) => answer?.text?.trim()),
          },
        ]
      : []),
    ...(form.files !== 'NONE'
      ? [
          {
            id: 'files',
            label: '파일',
            required: form.files === 'REQUIRED',
            fields: ['resume', 'portfolio'] as (keyof StructuredValues)[],
            filled: (values: DeepPartial<StructuredValues>) =>
              Boolean(values.resume || values.portfolio),
          },
        ]
      : []),
    {
      id: 'consent',
      label: '동의',
      required: true,
      fields: ['consentPrivacy'],
      filled: (values) => Boolean(values.consentPrivacy && values.consentAi),
    },
  ]
}

// 공고마다 HR이 정한 구성의 지원서. 칸에 채운 글이 지원서이고, 올린 파일은 원본으로 남는다
export function StructuredApplicationForm({
  posting,
  form: spec,
  onSubmitted,
}: {
  posting: PublicPosting
  form: ApplicationFormSpec
  onSubmitted: (result: { applicationNo: number; name: string }) => void
}) {
  const submit = useSubmitApplication(posting.postingId)
  const checkSchools = useSchoolCheck(posting.postingId)
  const [found, setFound] = useState<{
    input: ApplicationInput
    documents: SchoolCheck['documents']
  } | null>(null)
  const [serverError, setServerError] = useState('')
  const [photo, setPhoto] = useState<File | null>(null)
  const form = useForm<StructuredValues>({
    resolver: zodResolver(structuredSchema(spec)),
    defaultValues: emptyValues(spec),
  })
  const values = useWatch({ control: form.control })
  const errors = form.formState.errors
  const sections = parts(spec)
  const skills = spec.sections.find((section) => section.kind === 'PROJECT')?.skills ?? false
  const required = sections.filter((section) => section.required)
  const done = required.filter((section) => section.filled(values)).length
  const hasError = (section: Part) => section.fields.some((field) => errors[field])
  const validate = { shouldValidate: form.formState.isSubmitted }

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
    const first = sections.find((section) => section.fields.some((field) => invalid[field]))
    document
      .getElementById(`apply-${first?.id}`)
      ?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }

  const fileProps = (field: 'resume' | 'portfolio') => ({
    value: values[field] ?? null,
    error: Boolean(errors.resume && !values.resume && !values.portfolio),
    onChange: (picked: File | null) => form.setValue(field, picked, validate),
  })

  return (
    <FormProvider {...form}>
      <form
        noValidate
        onSubmit={(event) => void form.handleSubmit(onValid, onInvalid)(event)}
        className="flex items-start gap-8"
      >
        <div className="min-w-0 flex-1 space-y-6">
          <div>
            <h1 className="text-xl font-bold">지원서 작성</h1>
            <p className="mt-1 text-xs text-muted-foreground">
              {posting.content.title} · 마감 {formatDateTime(posting.closeAt)}
            </p>
          </div>
          {!posting.content.blind && (
            <Field id="photo" label="증명사진" required={false}>
              <PhotoField onChange={setPhoto} />
            </Field>
          )}
          <Field id="basic" label="기본 정보" required error={hasError(sections[0])}>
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
          {spec.sections
            .filter((section) => section.enabled)
            .map((section) => (
              <Field
                key={section.kind}
                id={section.kind.toLowerCase()}
                label={SECTION_LABELS[section.kind]}
                required={section.required}
                error={Boolean(errors[SLOT_KEYS[section.kind]])}
              >
                <SlotCards kind={section.kind} skills={skills} />
              </Field>
            ))}
          {spec.questions.length > 0 && (
            <Field id="answers" label="회사 문항" required error={Boolean(errors.answers)}>
              <div className="space-y-4">
                {spec.questions.map((question, index) => {
                  const length = values.answers?.[index]?.text?.length ?? 0
                  const over = length > question.maxLength
                  const error = over
                    ? tooLong(question.maxLength)
                    : errors.answers?.[index]?.text?.message
                  return (
                    <div key={question.id} className="space-y-1.5">
                      <label htmlFor={`apply-answer-${index}`} className="text-sm font-medium">
                        {question.text}
                      </label>
                      <Textarea
                        id={`apply-answer-${index}`}
                        rows={question.maxLength > 100 ? 5 : 2}
                        aria-invalid={Boolean(error)}
                        {...form.register(`answers.${index}.text`)}
                      />
                      <div className="flex justify-between text-xs">
                        <span className="text-destructive">{error}</span>
                        <span className={cn('text-muted-foreground', over && 'text-destructive')}>
                          {length} / {question.maxLength}
                        </span>
                      </div>
                    </div>
                  )
                })}
              </div>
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
                올린 파일은 원본으로 보관해요. 경력과 프로젝트는 위 칸에 적어 주세요.
              </p>
              {errors.resume?.message && (
                <p className="text-xs text-destructive">{errors.resume.message}</p>
              )}
            </Field>
          )}
          <Field id="consent" label="동의" required error={Boolean(errors.consentPrivacy)}>
            <div className="space-y-2.5">
              <Consent
                checked={Boolean(values.consentPrivacy)}
                onChange={(checked) => form.setValue('consentPrivacy', checked, validate)}
                label="개인정보 수집·이용에 동의합니다."
                title="개인정보 수집·이용 안내"
                body={`수집 항목: 이름, 이메일, 연락처, 지원서에 적은 내용, 올린 파일, 선택한 증명사진\n이용 목적: ${posting.companyName} 채용 전형 진행과 결과 안내\n보관 기간: 채용 종료 후 회사가 정한 기간까지 보관한 뒤 파기합니다.\n동의하지 않으면 지원할 수 없어요.`}
              />
              <Consent
                checked={Boolean(values.consentAi)}
                onChange={(checked) => form.setValue('consentAi', checked, validate)}
                label="AI 활용 안내를 확인했습니다."
                title="AI 활용 안내"
                body={`제출한 자료는 채용 담당자의 검토를 돕기 위해 AI가 분석해요.\nAI는 근거를 정리하고 검토 순서를 제안할 뿐이며, 합격 · 불합격은 채용 담당자가 직접 결정합니다.\n나이, 성별, 출신 지역, 혼인 여부, 신체 조건은 분석과 탐색에 쓰지 않아요.`}
              />
            </div>
          </Field>
          {serverError && (
            <p role="alert" className="text-sm text-destructive">
              {serverError}
            </p>
          )}
        </div>
        <aside className="sticky top-6 w-[240px] shrink-0 rounded-xl border p-4">
          <div className="flex items-center justify-between text-sm font-semibold">
            필수 항목
            <span>
              {done} / {required.length}
            </span>
          </div>
          <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-muted">
            <div
              className="h-full bg-foreground transition-all"
              style={{ width: `${(done / required.length) * 100}%` }}
            />
          </div>
          <ul className="mt-4 space-y-2.5 text-sm">
            {sections.map((section) => (
              <li
                key={section.id}
                className={cn('flex items-center gap-2', hasError(section) && 'font-semibold')}
              >
                {hasError(section) ? (
                  <AlertCircle className="size-4 text-fail-foreground" />
                ) : (
                  <CheckCircle2
                    className={cn(
                      'size-4',
                      section.filled(values) ? 'text-pass-foreground' : 'text-muted-foreground/50',
                    )}
                  />
                )}
                {section.label}
                {!section.required && (
                  <span className="text-xs font-normal text-muted-foreground">선택</span>
                )}
              </li>
            ))}
          </ul>
          <Button
            type="submit"
            className="mt-5 h-10 w-full"
            disabled={submit.isPending || checkSchools.isPending}
          >
            제출하기
          </Button>
        </aside>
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
