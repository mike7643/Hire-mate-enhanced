import { Plus, Sparkles, X } from 'lucide-react'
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
import { Textarea } from '@/components/ui/textarea'
import { sourceLabel } from '@/features/apply/intake'
import { useSlotMark, useSlotMarks } from '@/features/apply/marks'
import {
  FIGURE_MARK,
  LIMITS,
  localId,
  newCard,
  type CardSource,
  type StructuredValues,
} from '@/features/apply/structured'
import type { SectionKind } from '@/features/posting/applicationForm'
import { cn } from '@/lib/utils'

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
    case 'ACTIVITY':
      return <ActivityCards />
    case 'AWARD':
      return <AwardCards />
    case 'CERTIFICATE':
      return <CertificateCards />
    case 'LANGUAGE':
      return <LanguageCards />
  }
}

function CareerCards() {
  const { control } = useFormContext<StructuredValues>()
  const cards = useFieldArray({ control, name: 'careers', keyName: 'key' })
  return (
    <CardList label="경력" name="careers" onAdd={() => cards.append(newCard('careers'))}>
      {cards.fields.map((field, index) => {
        const title = `경력 ${index + 1}`
        const manual = !field.source
        return (
          <Card
            key={field.key}
            id={field.id}
            source={field.source}
            title={title}
            onRemove={() => cards.remove(index)}
          >
            <div className="grid grid-cols-2 gap-2">
              <TextSlot
                label="회사"
                aria={`${title} 회사`}
                name={`careers.${index}.company`}
                mark={`${field.id}.company`}
                max={LIMITS.name}
              />
              <OptionalSlot
                manual={manual}
                label="직무"
                aria={`${title} 직무`}
                name={`careers.${index}.role`}
                mark={`${field.id}.role`}
                max={LIMITS.label}
              />
            </div>
            <PeriodSlot
              title={title}
              base={`careers.${index}`}
              mark={`${field.id}.period`}
              current="재직 중"
            />
            <LinesSlot title={title} card={field.id} name={`careers.${index}.lines`} />
          </Card>
        )
      })}
    </CardList>
  )
}

function ProjectCards({ skills }: { skills: boolean }) {
  const { control } = useFormContext<StructuredValues>()
  const cards = useFieldArray({ control, name: 'projects', keyName: 'key' })
  return (
    <CardList label="프로젝트" name="projects" onAdd={() => cards.append(newCard('projects'))}>
      {cards.fields.map((field, index) => {
        const title = `프로젝트 ${index + 1}`
        const manual = !field.source
        return (
          <Card
            key={field.key}
            id={field.id}
            source={field.source}
            title={title}
            onRemove={() => cards.remove(index)}
          >
            <TextSlot
              label="이름"
              aria={`${title} 이름`}
              name={`projects.${index}.name`}
              mark={`${field.id}.name`}
              max={LIMITS.name}
            />
            <PeriodSlot title={title} base={`projects.${index}`} mark={`${field.id}.period`} />
            <OptionalSlot
              manual={manual}
              label="소속"
              aria={`${title} 소속`}
              name={`projects.${index}.where`}
              mark={`${field.id}.where`}
              max={LIMITS.label}
            />
            <LinesSlot title={title} card={field.id} name={`projects.${index}.lines`} />
            {skills && <SkillsSlot title={title} index={index} mark={`${field.id}.skills`} />}
          </Card>
        )
      })}
    </CardList>
  )
}

function EducationCards() {
  const { control } = useFormContext<StructuredValues>()
  const cards = useFieldArray({ control, name: 'education', keyName: 'key' })
  return (
    <CardList label="학력" name="education" onAdd={() => cards.append(newCard('education'))}>
      {cards.fields.map((field, index) => {
        const title = `학력 ${index + 1}`
        const manual = !field.source
        return (
          <Card
            key={field.key}
            id={field.id}
            source={field.source}
            title={title}
            onRemove={() => cards.remove(index)}
          >
            <div className="flex flex-wrap items-end gap-2 [&>*]:flex-1">
              <TextSlot
                label="학교"
                aria={`${title} 학교`}
                name={`education.${index}.school`}
                mark={`${field.id}.school`}
                max={LIMITS.name}
              />
              <OptionalSlot
                manual={manual}
                label="전공"
                aria={`${title} 전공`}
                name={`education.${index}.major`}
                mark={`${field.id}.major`}
                max={LIMITS.name}
              />
              <OptionalSlot
                manual={manual}
                label="학위"
                aria={`${title} 학위`}
                name={`education.${index}.degree`}
                mark={`${field.id}.degree`}
                max={LIMITS.label}
              />
            </div>
            <PeriodSlot
              title={title}
              base={`education.${index}`}
              mark={`${field.id}.period`}
              current="재학 중"
            />
          </Card>
        )
      })}
    </CardList>
  )
}

function ActivityCards() {
  const { control } = useFormContext<StructuredValues>()
  const cards = useFieldArray({ control, name: 'activities', keyName: 'key' })
  return (
    <CardList
      label="교육, 활동"
      name="activities"
      onAdd={() => cards.append(newCard('activities'))}
    >
      {cards.fields.map((field, index) => {
        const title = `교육, 활동 ${index + 1}`
        const manual = !field.source
        return (
          <Card
            key={field.key}
            id={field.id}
            source={field.source}
            title={title}
            onRemove={() => cards.remove(index)}
          >
            <div className="grid grid-cols-2 gap-2">
              <TextSlot
                label="이름"
                aria={`${title} 이름`}
                name={`activities.${index}.name`}
                mark={`${field.id}.name`}
                max={LIMITS.name}
              />
              <OptionalSlot
                manual={manual}
                label="기관"
                aria={`${title} 기관`}
                name={`activities.${index}.where`}
                mark={`${field.id}.where`}
                max={LIMITS.label}
              />
            </div>
            <PeriodSlot title={title} base={`activities.${index}`} mark={`${field.id}.period`} />
            <LinesSlot
              title={title}
              card={field.id}
              name={`activities.${index}.lines`}
              label="내용"
            />
          </Card>
        )
      })}
    </CardList>
  )
}

function AwardCards() {
  const { control } = useFormContext<StructuredValues>()
  const cards = useFieldArray({ control, name: 'awards', keyName: 'key' })
  return (
    <CardList label="수상" name="awards" onAdd={() => cards.append(newCard('awards'))}>
      {cards.fields.map((field, index) => {
        const title = `수상 ${index + 1}`
        return (
          <Card
            key={field.key}
            id={field.id}
            source={field.source}
            title={title}
            onRemove={() => cards.remove(index)}
          >
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-[1fr_1fr_140px]">
              <TextSlot
                label="상 이름"
                aria={`${title} 상 이름`}
                name={`awards.${index}.name`}
                mark={`${field.id}.name`}
                max={LIMITS.name}
                className="col-span-2 sm:col-span-1"
              />
              <TextSlot
                label="기관"
                aria={`${title} 기관`}
                name={`awards.${index}.where`}
                mark={`${field.id}.where`}
                max={LIMITS.label}
              />
              <TextSlot
                label="수상 시기"
                hint="YYYY.MM"
                aria={`${title} 수상 시기`}
                name={`awards.${index}.date`}
                mark={`${field.id}.date`}
                max={7}
              />
            </div>
            <LinesSlot title={title} card={field.id} name={`awards.${index}.lines`} label="내용" />
          </Card>
        )
      })}
    </CardList>
  )
}

function CertificateCards() {
  const { control } = useFormContext<StructuredValues>()
  const cards = useFieldArray({ control, name: 'certificates', keyName: 'key' })
  return (
    <CardList label="자격" name="certificates" onAdd={() => cards.append(newCard('certificates'))}>
      {cards.fields.map((field, index) => {
        const title = `자격 ${index + 1}`
        return (
          <Card
            key={field.key}
            id={field.id}
            source={field.source}
            title={title}
            onRemove={() => cards.remove(index)}
          >
            <div className="grid grid-cols-[1fr_140px] gap-2">
              <TextSlot
                label="이름"
                aria={`${title} 이름`}
                name={`certificates.${index}.name`}
                mark={`${field.id}.name`}
                max={LIMITS.name}
              />
              <TextSlot
                label="취득 시기"
                hint="YYYY.MM"
                aria={`${title} 취득 시기`}
                name={`certificates.${index}.date`}
                mark={`${field.id}.date`}
                max={7}
              />
            </div>
          </Card>
        )
      })}
    </CardList>
  )
}

function LanguageCards() {
  const { control } = useFormContext<StructuredValues>()
  const cards = useFieldArray({ control, name: 'languages', keyName: 'key' })
  return (
    <CardList label="어학" name="languages" onAdd={() => cards.append(newCard('languages'))}>
      {cards.fields.map((field, index) => {
        const title = `어학 ${index + 1}`
        return (
          <Card
            key={field.key}
            id={field.id}
            source={field.source}
            title={title}
            onRemove={() => cards.remove(index)}
          >
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-[1fr_120px_140px]">
              <TextSlot
                label="시험 이름"
                aria={`${title} 시험 이름`}
                name={`languages.${index}.name`}
                mark={`${field.id}.name`}
                max={LIMITS.name}
                className="col-span-2 sm:col-span-1"
              />
              <TextSlot
                label="점수나 등급"
                aria={`${title} 점수나 등급`}
                name={`languages.${index}.score`}
                mark={`${field.id}.score`}
                max={LIMITS.label}
              />
              <TextSlot
                label="취득 시기"
                hint="YYYY.MM"
                aria={`${title} 취득 시기`}
                name={`languages.${index}.date`}
                mark={`${field.id}.date`}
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
  name:
    'careers' | 'projects' | 'education' | 'activities' | 'awards' | 'certificates' | 'languages'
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
  id,
  source,
  title,
  onRemove,
  children,
}: {
  id: string
  source: CardSource | null
  title: string
  onRemove: () => void
  children: ReactNode
}) {
  const mark = useSlotMark(id)
  const label = sourceLabel(source)
  return (
    <div className={cn('space-y-3 rounded-lg border p-3', mark)}>
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold text-muted-foreground">
          {title}
          {label && <span className="ml-2 font-normal">{label}</span>}
        </span>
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
  mark,
  max,
  disabled,
  className,
  onInput,
}: {
  label: string
  hint?: string
  aria: string
  name: Name
  mark?: string
  max: number
  disabled?: boolean
  className?: string
  onInput?: () => void
}) {
  const { register, formState } = useFormContext<StructuredValues>()
  const error = message(formState.errors, name)
  const marked = useSlotMark(mark)
  return (
    <label className={cn('block space-y-1', className)}>
      <span className="text-xs text-muted-foreground">
        {label}
        {hint && <span className="ml-1 text-muted-foreground/70">{hint}</span>}
      </span>
      <Input
        aria-label={aria}
        aria-invalid={Boolean(error)}
        maxLength={max}
        disabled={disabled}
        className={marked}
        onInput={onInput}
        {...register(name)}
      />
      {error && <span className="block text-xs text-destructive">{error}</span>}
    </label>
  )
}

/**
 * 비어 있으면 숨기는 칸 (직무, 소속, 인원, 전공, 학위). 파일이나 대화로 채운 카드는 값이 없는 칸을 [+ 이름]으로 연다.
 * 직접 추가한 카드(manual)는 처음부터 보인다. 한 번 연 칸은 값을 지워도 그대로 둔다
 */
function OptionalSlot({ manual, ...props }: { manual: boolean } & Parameters<typeof TextSlot>[0]) {
  const [open, setOpen] = useState(manual)
  const value = useWatch<StructuredValues>({ name: props.name })
  if (!open && !value) {
    return (
      <Button
        type="button"
        variant="ghost"
        size="sm"
        aria-label={`${props.aria} 추가`}
        onClick={() => setOpen(true)}
        className="text-muted-foreground"
      >
        <Plus className="size-4" />
        {props.label}
      </Button>
    )
  }
  return <TextSlot {...props} onInput={() => setOpen(true)} />
}

function PeriodSlot({
  title,
  base,
  mark,
  current,
}: {
  title: string
  base: `careers.${number}` | `projects.${number}` | `education.${number}` | `activities.${number}`
  mark: string
  /** 재직 중, 재학 중처럼 끝 대신 고르는 칸. 없으면(프로젝트) 끝을 비워 두면 진행 중이다 */
  current?: string
}) {
  const { setValue, formState } = useFormContext<StructuredValues>()
  const checked = useWatch<StructuredValues>({ name: `${base}.current` }) === true && !!current
  return (
    <div
      className={cn('grid items-start gap-2', current ? 'grid-cols-[1fr_1fr_auto]' : 'grid-cols-2')}
    >
      <TextSlot
        label="시작"
        hint="YYYY.MM"
        aria={`${title} 시작`}
        name={`${base}.start`}
        mark={mark}
        max={7}
      />
      <TextSlot
        label="끝"
        hint="YYYY.MM"
        aria={`${title} 끝`}
        name={`${base}.end`}
        mark={mark}
        max={7}
        disabled={checked}
      />
      {current && (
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
      )}
    </div>
  )
}

/**
 * 한 일. 줄마다 칸을 두지 않고 "- " 목록 한 칸에 모두 보인다. 폼 값은 줄 배열(ID가 붙은 줄)로 두고
 * 대화가 줄을 바꾸면 글을 다시 그린다. Enter는 새 "- " 줄을 연다
 */
function LinesSlot({
  title,
  card,
  name,
  label = '한 일',
}: {
  title: string
  card: string
  name:
    | `careers.${number}.lines`
    | `projects.${number}.lines`
    | `activities.${number}.lines`
    | `awards.${number}.lines`
  /** 칸 이름. 교육, 활동과 수상은 한 일 대신 내용이다 */
  label?: string
}) {
  const { setValue, formState } = useFormContext<StructuredValues>()
  const lines = useWatch<StructuredValues, typeof name>({ name })
  const [text, setText] = useState(() => toBullets(lines))
  const marked = useSlotMarks(lines.map((line) => `${card}.${line.id}`))
  const error =
    message(formState.errors, `${name}.root`) ??
    lines.map((_, index) => message(formState.errors, `${name}.${index}.value`)).find(Boolean)

  // 파일 읽기나 확인 대화가 줄을 바꾸면 그 줄로 다시 그린다. 직접 적은 글이 만든 값이면 그대로 둔다
  const [seen, setSeen] = useState(lines)
  if (lines !== seen) {
    setSeen(lines)
    const written = fromBullets(text)
    if (
      written.length !== lines.length ||
      written.some((value, index) => value !== lines[index]?.value)
    ) {
      setText(toBullets(lines))
    }
  }

  const change = (next: string) => {
    setText(next)
    const values = fromBullets(next)
    setValue(
      name,
      values.map((value, index) => ({ id: lines[index]?.id ?? localId('l'), value })),
      { shouldValidate: formState.isSubmitted },
    )
  }

  return (
    <div className="space-y-1.5">
      <div className="flex items-center gap-2 text-xs">
        <span className="text-muted-foreground">{label}</span>
        {text.includes(FIGURE_MARK) && (
          <span className="flex items-center gap-1 rounded bg-ai/10 px-1.5 py-0.5 text-ai">
            <Sparkles aria-hidden className="size-3" />
            AI가 쓴 설명
          </span>
        )}
      </div>
      <div className="grid *:[grid-area:1/1]">
        <Textarea
          aria-label={`${title} ${label}`}
          aria-invalid={Boolean(error)}
          value={text}
          placeholder="- 맡은 일과 결과를 한 줄씩 적어 주세요"
          className={cn('min-h-20 leading-6', marked)}
          onChange={(event) => change(event.target.value)}
          onFocus={() => {
            if (!text) change('- ')
          }}
          onKeyDown={(event) => {
            // 한글을 조합하는 중의 Enter는 글자를 마치는 것이라 줄을 열지 않는다
            if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return
            event.preventDefault()
            const target = event.currentTarget
            const at = target.selectionStart
            const next = `${text.slice(0, at)}\n- ${text.slice(target.selectionEnd)}`
            change(next)
            requestAnimationFrame(() => target.setSelectionRange(at + 3, at + 3))
          }}
        />
        <FigureLines text={text} />
      </div>
      {error && <span className="block text-xs text-destructive">{error}</span>}
    </div>
  )
}

/**
 * AI가 쓴 그림 설명 줄을 칠한다. textarea 안의 한 줄만 칠할 수 없어, 같은 글을 같은 자리에 투명하게 겹친다.
 * 줄이 같은 곳에서 바뀌도록 글자 크기와 여백, 줄 높이를 Textarea와 맞춘다
 */
function FigureLines({ text }: { text: string }) {
  if (!text.includes(FIGURE_MARK)) return null
  return (
    <div
      aria-hidden
      className="pointer-events-none border border-transparent px-2.5 py-2 text-base leading-6 break-words whitespace-pre-wrap text-transparent select-none md:text-sm md:leading-6"
    >
      {text.split('\n').map((line, index) =>
        line.includes(FIGURE_MARK) ? (
          <div
            key={index}
            data-figure-line
            className="-mx-1.5 bg-ai/10 px-1.5 shadow-[inset_2px_0_0_var(--ai)]"
          >
            {line}
          </div>
        ) : (
          <div key={index}>{line || '\u200b'}</div>
        ),
      )}
    </div>
  )
}

/** 줄 배열을 "- " 목록 글로 */
function toBullets(lines: { value: string }[]) {
  return lines.map((line) => `- ${line.value}`).join('\n')
}

/** "- " 목록 글을 줄 배열로. 줄 앞의 -, *, • 표시는 떼어 낸다 */
function fromBullets(text: string) {
  return text.split('\n').map((line) => line.replace(/^\s*[-*•]\s?/, ''))
}

/** 기술 · 도구 칩. Enter나 쉼표, 칸을 떠날 때 적은 이름을 칩으로 더한다 */
function SkillsSlot({ title, index, mark }: { title: string; index: number; mark: string }) {
  const { setValue } = useFormContext<StructuredValues>()
  const skills = useWatch<StructuredValues, `projects.${number}.skills`>({
    name: `projects.${index}.skills`,
  })
  const [draft, setDraft] = useState('')
  const marked = useSlotMark(mark)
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
    <label className={cn('block space-y-1 rounded-md', marked)}>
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
