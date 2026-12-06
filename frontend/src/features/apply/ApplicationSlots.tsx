import { Plus, X } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import {
  get,
  useFieldArray,
  useFormContext,
  useWatch,
  type FieldErrors,
  type FieldPath,
} from 'react-hook-form'

import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { EMPTY_SLOTS, LIMITS, type StructuredValues } from '@/features/apply/structured'
import type { SectionKind } from '@/features/posting/applicationForm'

type Name = FieldPath<StructuredValues>

/** 칸 종류마다 카드 목록. 카드를 더하고 빼며, 칸 전체의 오류(필수)는 목록 아래에 보인다 */
export function SlotCards({ kind, skills }: { kind: SectionKind; skills: boolean }) {
  switch (kind) {
    case 'CAREER':
      return <CareerCards />
    case 'PROJECT':
      return <ProjectCards skills={skills} />
    case 'EDUCATION':
      return <EducationCards />
    case 'CERTIFICATE':
      return <CertificateCards />
  }
}

function CareerCards() {
  const { control } = useFormContext<StructuredValues>()
  const cards = useFieldArray({ control, name: 'careers' })
  return (
    <CardList
      label="경력"
      name="careers"
      onAdd={() => cards.append(structuredClone(EMPTY_SLOTS.careers))}
    >
      {cards.fields.map((field, index) => {
        const title = `경력 ${index + 1}`
        return (
          <Card key={field.id} title={title} onRemove={() => cards.remove(index)}>
            <div className="grid grid-cols-2 gap-2">
              <TextSlot
                label="회사"
                aria={`${title} 회사`}
                name={`careers.${index}.company`}
                max={LIMITS.name}
              />
              <TextSlot
                label="직무"
                aria={`${title} 직무`}
                name={`careers.${index}.role`}
                max={LIMITS.label}
              />
            </div>
            <PeriodSlot title={title} base={`careers.${index}`} current="재직 중" />
            <LinesSlot title={title} name={`careers.${index}.lines`} />
          </Card>
        )
      })}
    </CardList>
  )
}

function ProjectCards({ skills }: { skills: boolean }) {
  const { control } = useFormContext<StructuredValues>()
  const cards = useFieldArray({ control, name: 'projects' })
  return (
    <CardList
      label="프로젝트"
      name="projects"
      onAdd={() => cards.append(structuredClone(EMPTY_SLOTS.projects))}
    >
      {cards.fields.map((field, index) => {
        const title = `프로젝트 ${index + 1}`
        return (
          <Card key={field.id} title={title} onRemove={() => cards.remove(index)}>
            <TextSlot
              label="이름"
              aria={`${title} 이름`}
              name={`projects.${index}.name`}
              max={LIMITS.name}
            />
            <PeriodSlot title={title} base={`projects.${index}`} current="진행 중" />
            <div className="grid grid-cols-[1fr_120px] gap-2">
              <TextSlot
                label="소속"
                aria={`${title} 소속`}
                name={`projects.${index}.where`}
                max={LIMITS.label}
              />
              <TextSlot
                label="인원"
                aria={`${title} 인원`}
                name={`projects.${index}.team`}
                max={LIMITS.team}
              />
            </div>
            <LinesSlot title={title} name={`projects.${index}.lines`} />
            {skills && <SkillsSlot title={title} index={index} />}
          </Card>
        )
      })}
    </CardList>
  )
}

function EducationCards() {
  const { control } = useFormContext<StructuredValues>()
  const cards = useFieldArray({ control, name: 'education' })
  return (
    <CardList
      label="학력"
      name="education"
      onAdd={() => cards.append(structuredClone(EMPTY_SLOTS.education))}
    >
      {cards.fields.map((field, index) => {
        const title = `학력 ${index + 1}`
        return (
          <Card key={field.id} title={title} onRemove={() => cards.remove(index)}>
            <div className="grid grid-cols-[1fr_1fr_120px] gap-2">
              <TextSlot
                label="학교"
                aria={`${title} 학교`}
                name={`education.${index}.school`}
                max={LIMITS.name}
              />
              <TextSlot
                label="전공"
                aria={`${title} 전공`}
                name={`education.${index}.major`}
                max={LIMITS.name}
              />
              <TextSlot
                label="학위"
                aria={`${title} 학위`}
                name={`education.${index}.degree`}
                max={LIMITS.label}
              />
            </div>
            <PeriodSlot title={title} base={`education.${index}`} current="재학 중" />
          </Card>
        )
      })}
    </CardList>
  )
}

function CertificateCards() {
  const { control } = useFormContext<StructuredValues>()
  const cards = useFieldArray({ control, name: 'certificates' })
  return (
    <CardList
      label="자격"
      name="certificates"
      onAdd={() => cards.append(structuredClone(EMPTY_SLOTS.certificates))}
    >
      {cards.fields.map((field, index) => {
        const title = `자격 ${index + 1}`
        return (
          <Card key={field.id} title={title} onRemove={() => cards.remove(index)}>
            <div className="grid grid-cols-[1fr_140px] gap-2">
              <TextSlot
                label="이름"
                aria={`${title} 이름`}
                name={`certificates.${index}.name`}
                max={LIMITS.name}
              />
              <TextSlot
                label="취득 시기"
                hint="YYYY.MM"
                aria={`${title} 취득 시기`}
                name={`certificates.${index}.date`}
                max={7}
              />
            </div>
          </Card>
        )
      })}
    </CardList>
  )
}

function CardList({
  label,
  name,
  onAdd,
  children,
}: {
  label: string
  name: 'careers' | 'projects' | 'education' | 'certificates'
  onAdd: () => void
  children: ReactNode
}) {
  const { formState } = useFormContext<StructuredValues>()
  const error = message(formState.errors, `${name}.root`)
  return (
    <div className="space-y-2">
      {children}
      <Button type="button" variant="outline" size="sm" onClick={onAdd}>
        <Plus className="size-4" />
        {label} 추가
      </Button>
      {error && <p className="text-xs text-destructive">{error}</p>}
    </div>
  )
}

function Card({
  title,
  onRemove,
  children,
}: {
  title: string
  onRemove: () => void
  children: ReactNode
}) {
  return (
    <div className="space-y-3 rounded-lg border p-3">
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold text-muted-foreground">{title}</span>
        <Button
          type="button"
          variant="ghost"
          size="icon-sm"
          aria-label={`${title} 빼기`}
          onClick={onRemove}
        >
          <X className="size-4" />
        </Button>
      </div>
      {children}
    </div>
  )
}

/** 보이는 라벨, 입력 칸, 그 칸의 오류. aria는 화면 읽기와 테스트가 쓰는 카드 번호가 붙은 이름이다 */
function TextSlot({
  label,
  hint,
  aria,
  name,
  max,
  disabled,
}: {
  label: string
  hint?: string
  aria: string
  name: Name
  max: number
  disabled?: boolean
}) {
  const { register, formState } = useFormContext<StructuredValues>()
  const error = message(formState.errors, name)
  return (
    <label className="block space-y-1">
      <span className="text-xs text-muted-foreground">
        {label}
        {hint && <span className="ml-1 text-muted-foreground/70">{hint}</span>}
      </span>
      <Input
        aria-label={aria}
        aria-invalid={Boolean(error)}
        maxLength={max}
        disabled={disabled}
        {...register(name)}
      />
      {error && <span className="block text-xs text-destructive">{error}</span>}
    </label>
  )
}

function PeriodSlot({
  title,
  base,
  current,
}: {
  title: string
  base: `careers.${number}` | `projects.${number}` | `education.${number}`
  current: string
}) {
  const { setValue, formState } = useFormContext<StructuredValues>()
  const checked = useWatch<StructuredValues>({ name: `${base}.current` }) === true
  return (
    <div className="grid grid-cols-[1fr_1fr_auto] items-start gap-2">
      <TextSlot label="시작" hint="YYYY.MM" aria={`${title} 시작`} name={`${base}.start`} max={7} />
      <TextSlot
        label="끝"
        hint="YYYY.MM"
        aria={`${title} 끝`}
        name={`${base}.end`}
        max={7}
        disabled={checked}
      />
      <label className="mt-6 flex h-8 items-center gap-1.5 text-sm">
        <Checkbox
          aria-label={`${title} ${current}`}
          checked={checked}
          onCheckedChange={(value) =>
            setValue(`${base}.current`, value === true, {
              shouldValidate: formState.isSubmitted,
            })
          }
        />
        {current}
      </label>
    </div>
  )
}

function LinesSlot({
  title,
  name,
}: {
  title: string
  name: `careers.${number}.lines` | `projects.${number}.lines`
}) {
  const { control } = useFormContext<StructuredValues>()
  const lines = useFieldArray({ control, name })
  return (
    <div className="space-y-1.5">
      <span className="text-xs text-muted-foreground">한 일</span>
      {lines.fields.map((field, index) => (
        <div key={field.id} className="flex items-start gap-1.5">
          <div className="flex-1">
            <LineInput aria={`${title} 한 일 ${index + 1}`} name={`${name}.${index}.value`} />
          </div>
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label={`${title} 한 일 ${index + 1} 빼기`}
            onClick={() => lines.remove(index)}
          >
            <X className="size-4" />
          </Button>
        </div>
      ))}
      {lines.fields.length < LIMITS.lines && (
        <Button
          type="button"
          variant="ghost"
          size="sm"
          aria-label={`${title} 한 일 추가`}
          onClick={() => lines.append({ value: '' })}
        >
          <Plus className="size-4" />줄 추가
        </Button>
      )}
    </div>
  )
}

function LineInput({ aria, name }: { aria: string; name: Name }) {
  const { register, formState } = useFormContext<StructuredValues>()
  const error = message(formState.errors, name)
  return (
    <>
      <Input
        aria-label={aria}
        aria-invalid={Boolean(error)}
        maxLength={LIMITS.line}
        {...register(name)}
      />
      {error && <span className="block text-xs text-destructive">{error}</span>}
    </>
  )
}

/** 기술 · 도구 칩. Enter나 쉼표, 칸을 떠날 때 적은 이름을 칩으로 더한다 */
function SkillsSlot({ title, index }: { title: string; index: number }) {
  const { setValue } = useFormContext<StructuredValues>()
  const skills = useWatch<StructuredValues, `projects.${number}.skills`>({
    name: `projects.${index}.skills`,
  })
  const [draft, setDraft] = useState('')
  const set = (next: string[]) => setValue(`projects.${index}.skills`, next)
  const add = () => {
    const name = draft.trim()
    setDraft('')
    if (!name || skills.length >= LIMITS.skills) return
    const key = name.toLowerCase()
    if (skills.some((skill) => skill.toLowerCase() === key)) return
    set([...skills, name])
  }
  return (
    <label className="block space-y-1">
      <span className="text-xs text-muted-foreground">기술 · 도구</span>
      {skills.length > 0 && (
        <span className="flex flex-wrap gap-1.5">
          {skills.map((skill) => (
            <span
              key={skill}
              className="inline-flex items-center gap-1 rounded-md bg-muted px-2 py-0.5 text-xs"
            >
              {skill}
              <button
                type="button"
                aria-label={`${skill} 빼기`}
                onClick={() => set(skills.filter((item) => item !== skill))}
              >
                <X className="size-3" />
              </button>
            </span>
          ))}
        </span>
      )}
      {skills.length < LIMITS.skills && (
        <Input
          aria-label={`${title} 기술 · 도구`}
          value={draft}
          maxLength={LIMITS.skill}
          onChange={(event) => setDraft(event.target.value.replace(',', ''))}
          onBlur={add}
          onKeyDown={(event) => {
            if (event.nativeEvent.isComposing) return
            if (event.key === 'Enter' || event.key === ',') {
              event.preventDefault()
              add()
            }
          }}
        />
      )}
    </label>
  )
}

function message(errors: FieldErrors<StructuredValues>, name: string): string | undefined {
  return (get(errors, name) as { message?: string } | undefined)?.message
}
