import { ArrowDown, ArrowUp, X } from 'lucide-react'
import { useId, useState } from 'react'

import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Switch } from '@/components/ui/switch'
import {
  ANSWER_LENGTHS,
  lengthLabel,
  SECTION_LABELS,
  type ApplicationFormSpec,
  type SectionKind,
} from '@/features/posting/applicationForm'
import { blockedTopic, topicWithParticle } from '@/features/posting/questionGuard'
import { cn } from '@/lib/utils'

type FormSection = ApplicationFormSpec['sections'][number]
type FilePolicy = ApplicationFormSpec['files']

const SECTION_SLOTS: Record<SectionKind, string> = {
  CAREER: '회사 · 직무 · 기간 · 한 일',
  PROJECT: '이름 · 기간 · 소속 · 인원 · 한 일',
  EDUCATION: '학교 · 전공 · 기간',
  ACTIVITY: '이름, 기관, 기간, 내용',
  AWARD: '상 이름, 기관, 수상 시기, 내용',
  CERTIFICATE: '자격 이름 · 취득 시기',
  LANGUAGE: '시험 이름, 점수나 등급, 취득 시기',
}

const FILE_POLICIES: { value: FilePolicy; label: string; description: string }[] = [
  { value: 'NONE', label: '받지 않음', description: '파일을 받지 않아요' },
  {
    value: 'OPTIONAL',
    label: '선택',
    description:
      '지원자가 원하면 이력서 · 포트폴리오 파일을 함께 올려요. 경험기술서도 선택으로 받아요',
  },
  {
    value: 'REQUIRED',
    label: '필수',
    description:
      '이력서나 포트폴리오 파일을 하나 이상 올려야 지원할 수 있어요. 경험기술서는 선택이에요',
  },
]

const MAX_QUESTIONS = 10

/** 새 문항의 id. http로 연 페이지에는 crypto.randomUUID가 없어 시각과 난수로 만든다 */
function questionId() {
  return typeof crypto.randomUUID === 'function'
    ? crypto.randomUUID()
    : `q-${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`
}

/**
 * 공고마다 정하는 지원서 구성. 공통 칸(경력 · 프로젝트 · 학력 · 자격)을 켜고 끄고 필수와 순서를 정하고,
 * 이력서 · 포트폴리오 파일을 받을지와 회사 문항을 정한다. 기본 정보 · 동의는 늘 받는다
 */
export function ApplicationFormEditor({
  form,
  blind,
  disabled,
  onChange,
}: {
  form: ApplicationFormSpec
  blind: boolean
  disabled: boolean
  onChange: (form: ApplicationFormSpec) => void
}) {
  const [newQuestion, setNewQuestion] = useState('')
  const newQuestionId = useId()
  const [questionError, setQuestionError] = useState('')

  const changeSection = (kind: SectionKind, patch: Partial<FormSection>) =>
    onChange({
      ...form,
      sections: form.sections.map((section) =>
        section.kind === kind ? { ...section, ...patch } : section,
      ),
    })
  const move = (index: number, by: number) => {
    const target = index + by
    if (target < 0 || target >= form.sections.length) return
    const sections = [...form.sections]
    ;[sections[index], sections[target]] = [sections[target], sections[index]]
    onChange({ ...form, sections })
  }
  const changeQuestion = (
    index: number,
    patch: Partial<ApplicationFormSpec['questions'][number]>,
  ) =>
    onChange({
      ...form,
      questions: form.questions.map((question, at) =>
        at === index ? { ...question, ...patch } : question,
      ),
    })
  const addQuestion = () => {
    const text = newQuestion.trim()
    if (!text) {
      setQuestionError('문항을 적어 주세요.')
      return
    }
    const topic = blockedTopic(text)
    if (topic) {
      setQuestionError(`${topicWithParticle(topic)} 지원자에게 물을 수 없어요.`)
      return
    }
    onChange({
      ...form,
      questions: [...form.questions, { id: questionId(), text, maxLength: 100 }],
    })
    setNewQuestion('')
    setQuestionError('')
  }

  const summary = [
    '기본 정보 · 동의',
    ...form.sections
      .filter((section) => section.enabled)
      .map(
        (section) =>
          SECTION_LABELS[section.kind] +
          (section.kind === 'PROJECT' && section.skills ? '(기술 · 도구 포함)' : '') +
          (section.required ? ' 필수' : ''),
      ),
    `회사 문항 ${form.questions.length}개`,
  ].join(' → ')
  const files = FILE_POLICIES.find((policy) => policy.value === form.files) ?? FILE_POLICIES[1]

  return (
    <div className="divide-y rounded-xl border text-sm">
      <div className="flex items-center gap-3 px-4 py-3">
        <div className="min-w-0 flex-1">
          <p className="font-medium">기본 정보 · 동의</p>
          <p className="text-xs text-muted-foreground">
            이름 · 이메일 · 전화번호 · 개인정보와 AI 활용 동의
          </p>
        </div>
        <span className="text-xs text-muted-foreground">늘 받아요</span>
      </div>
      {form.sections.map((section, index) => {
        const label = SECTION_LABELS[section.kind]
        const locked = blind && section.kind === 'EDUCATION'
        return (
          <div key={section.kind} className="flex flex-wrap items-center gap-3 px-4 py-3">
            <Switch
              aria-label={label}
              checked={section.enabled && !locked}
              disabled={disabled || locked}
              onCheckedChange={(enabled) =>
                changeSection(section.kind, {
                  enabled,
                  required: enabled ? section.required : false,
                })
              }
            />
            <div className="min-w-0 flex-1">
              <p className="font-medium">{label}</p>
              <p className="text-xs text-muted-foreground">
                {locked ? '블라인드 채용이면 켤 수 없어요' : SECTION_SLOTS[section.kind]}
              </p>
            </div>
            {section.kind === 'PROJECT' && (
              <label className="flex items-center gap-1.5 text-xs">
                <Checkbox
                  aria-label="기술 · 도구"
                  checked={section.skills}
                  disabled={disabled || !section.enabled}
                  onCheckedChange={(checked) =>
                    changeSection(section.kind, { skills: checked === true })
                  }
                />
                기술 · 도구
              </label>
            )}
            <select
              aria-label={`${label} 필수 여부`}
              className="h-7 rounded-md border bg-background px-2 text-xs disabled:opacity-50"
              value={section.required ? 'required' : 'optional'}
              disabled={disabled || !section.enabled || locked}
              onChange={(event) =>
                changeSection(section.kind, { required: event.target.value === 'required' })
              }
            >
              <option value="optional">선택</option>
              <option value="required">필수</option>
            </select>
            <div className="flex">
              <Button
                size="icon-sm"
                variant="ghost"
                aria-label={`${label} 위로`}
                disabled={disabled || index === 0}
                onClick={() => move(index, -1)}
              >
                <ArrowUp />
              </Button>
              <Button
                size="icon-sm"
                variant="ghost"
                aria-label={`${label} 아래로`}
                disabled={disabled || index === form.sections.length - 1}
                onClick={() => move(index, 1)}
              >
                <ArrowDown />
              </Button>
            </div>
          </div>
        )
      })}
      <div className="flex flex-wrap items-center gap-3 px-4 py-3">
        <div className="min-w-0 flex-1">
          <p className="font-medium">이력서 · 포트폴리오 파일</p>
          <p className="text-xs text-muted-foreground">{files.description}</p>
          {form.files !== 'NONE' && (
            <p className="text-xs text-muted-foreground">
              올린 파일은 원본으로 보관하고, 서류 분석은 지원자가 확인한 지원서 글로 해요
            </p>
          )}
        </div>
        <div className="flex rounded-md bg-muted p-0.5 text-xs">
          {FILE_POLICIES.map((policy) => (
            <button
              key={policy.value}
              type="button"
              aria-pressed={form.files === policy.value}
              disabled={disabled}
              onClick={() => onChange({ ...form, files: policy.value })}
              className={cn(
                'rounded px-2.5 py-1',
                form.files === policy.value
                  ? 'bg-background font-medium shadow-sm'
                  : 'text-muted-foreground',
              )}
            >
              {policy.label}
            </button>
          ))}
        </div>
      </div>
      <div className="space-y-2 px-4 py-3">
        <p className="font-medium">회사 문항</p>
        {form.questions.map((question, index) => {
          const name = `회사 문항 ${index + 1}`
          const topic = blockedTopic(question.text)
          return (
            <div key={question.id || index} className="space-y-1">
              <div className="flex items-center gap-2">
                <span className="w-4 shrink-0 text-xs text-muted-foreground">{index + 1}</span>
                <Input
                  aria-label={name}
                  value={question.text}
                  disabled={disabled}
                  maxLength={300}
                  onChange={(event) => changeQuestion(index, { text: event.target.value })}
                  className="h-8 text-sm"
                />
                <select
                  aria-label={`${name} 길이`}
                  className="h-8 rounded-md border bg-background px-2 text-xs"
                  value={String(question.maxLength)}
                  disabled={disabled}
                  onChange={(event) =>
                    changeQuestion(index, { maxLength: Number(event.target.value) })
                  }
                >
                  {ANSWER_LENGTHS.map((length) => (
                    <option key={length} value={String(length)}>
                      {lengthLabel(length)}
                    </option>
                  ))}
                </select>
                <Button
                  size="icon-sm"
                  variant="ghost"
                  aria-label={`${name} 빼기`}
                  disabled={disabled}
                  onClick={() =>
                    onChange({ ...form, questions: form.questions.filter((_, at) => at !== index) })
                  }
                >
                  <X />
                </Button>
              </div>
              {!question.text.trim() ? (
                <p className="pl-6 text-xs text-destructive">
                  문항을 적어 주세요. 저장 전에 고쳐 주세요.
                </p>
              ) : (
                topic && (
                  <p className="pl-6 text-xs text-destructive">
                    {topicWithParticle(topic)} 지원자에게 물을 수 없어요. 저장 전에 고쳐 주세요.
                  </p>
                )
              )}
            </div>
          )
        })}
        {!disabled && form.questions.length < MAX_QUESTIONS && (
          <div className="space-y-1 pl-6">
            <Label htmlFor={newQuestionId} className="text-xs font-normal text-muted-foreground">
              새 회사 문항
            </Label>
            <div className="flex items-center gap-2">
              <Input
                id={newQuestionId}
                value={newQuestion}
                maxLength={300}
                onChange={(event) => {
                  setNewQuestion(event.target.value)
                  setQuestionError('')
                }}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' && !event.nativeEvent.isComposing) {
                    event.preventDefault()
                    addQuestion()
                  }
                }}
                className="h-8 text-sm"
              />
              <Button size="sm" variant="outline" onClick={addQuestion}>
                문항 추가
              </Button>
            </div>
          </div>
        )}
        {questionError && <p className="pl-6 text-xs text-destructive">{questionError}</p>}
      </div>
      <p className="px-4 py-2.5 text-xs text-muted-foreground">
        {summary} · 파일 {files.label}
      </p>
    </div>
  )
}
