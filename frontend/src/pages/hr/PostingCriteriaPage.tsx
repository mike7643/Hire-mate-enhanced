import { ArrowLeft, ArrowRight, Check, RefreshCw } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router'
import { toast } from 'sonner'

import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import { usePosting } from '@/features/posting/api'
import {
  CRITERION_TYPES,
  draftOf,
  isChanged,
  lineKey,
  missingFields,
  useConfirmCriteria,
  useCriteria,
  useDraftCriteria,
  type CriteriaDraft,
  type CriteriaLine,
  type CriteriaView,
} from '@/features/posting/criteria'
import { PostingStepHeader } from '@/features/posting/PostingStepHeader'
import { errorMessage } from '@/lib/api/client'
import { cn } from '@/lib/utils'

// 평가 기준 확인. 공고 줄마다 AI가 쓴 판정 기준 초안을 담당자가 보고 고쳐서 확인한다. 확인해야 게시할 수 있다
export function PostingCriteriaPage() {
  const { recruitmentId = '' } = useParams()
  const criteria = useCriteria(recruitmentId)
  const draft = useDraftCriteria(recruitmentId)
  const asked = useRef(false)
  const view = criteria.data
  const { mutate: askDraft } = draft

  // 기준이 없는 줄이 있으면 들어올 때 한 번 초안을 받는다. 실패하면 담당자가 직접 쓰거나 다시 받는다
  useEffect(() => {
    if (!view || view.locked || asked.current) return
    if (!view.lines.some((line) => !line.drafted)) return
    asked.current = true
    askDraft(undefined, {
      onError: () => toast.error('AI가 초안을 쓰지 못했어요. 직접 쓰거나 다시 받아 주세요.'),
    })
  }, [view, askDraft])

  if (criteria.isError) {
    return (
      <div className="p-6">
        <h1 className="sr-only">평가 기준</h1>
        <p className="text-sm text-muted-foreground">공고를 찾지 못했어요.</p>
      </div>
    )
  }
  if (!view) {
    return (
      <div className="space-y-4 p-6">
        <h1 className="sr-only">평가 기준</h1>
        <Skeleton className="h-40 w-full max-w-3xl" />
      </div>
    )
  }
  // 초안이 오거나 확인을 마치면 편집 상태를 새로 연다
  return (
    <CriteriaForm
      key={JSON.stringify(view.lines)}
      recruitmentId={recruitmentId}
      view={view}
      drafting={draft.isPending}
      onDraft={() =>
        askDraft(undefined, {
          onError: (error) => toast.error(errorMessage(error)),
        })
      }
    />
  )
}

function CriteriaForm({
  recruitmentId,
  view,
  drafting,
  onDraft,
}: {
  recruitmentId: string
  view: CriteriaView
  drafting: boolean
  onDraft: () => void
}) {
  const navigate = useNavigate()
  const posting = usePosting(recruitmentId)
  const confirm = useConfirmCriteria(recruitmentId)
  const [drafts, setDrafts] = useState<Record<string, CriteriaDraft>>(() =>
    Object.fromEntries(view.lines.map((line) => [lineKey(line), draftOf(line)])),
  )
  const [checked, setChecked] = useState(false)
  const base = `/hr/recruitments/${recruitmentId}/posting`
  const changed = view.lines.some((line) => isChanged(line, drafts[lineKey(line)]))
  const done = view.confirmed && !changed
  const undrafted = view.lines.some((line) => !line.drafted)

  const submit = () => {
    setChecked(true)
    const first = view.lines.find((line) => missingFields(line, drafts[lineKey(line)]).length > 0)
    if (first) {
      toast.error(`'${first.text}'의 기준을 모두 써 주세요.`)
      return
    }
    confirm.mutate(
      view.lines.map((line) => {
        const draft = drafts[lineKey(line)]
        return {
          category: line.category,
          text: line.text,
          criterionType: draft.criterionType,
          met: draft.met,
          partial: draft.criterionType === 'COMPOSITE' ? draft.partial : null,
          unmet: draft.unmet,
        }
      }),
      {
        onSuccess: () => toast.success('평가 기준을 확인했어요.'),
        onError: (error) => toast.error(errorMessage(error)),
      },
    )
  }

  const groups = [
    { label: '자격 요건', lines: view.lines.filter((line) => line.category === 'QUALIFICATION') },
    { label: '우대 사항', lines: view.lines.filter((line) => line.category === 'PREFERENCE') },
  ].filter((group) => group.lines.length > 0)

  return (
    <div className="flex h-full flex-col">
      <PostingStepHeader
        title="평가 기준"
        caption={view.locked ? '게시한 공고라 바꿀 수 없어요' : '지원자에게는 보이지 않아요'}
      >
        {view.locked ? (
          <Button variant="outline" onClick={() => void navigate(`${base}/status`)}>
            <ArrowLeft />
            공고 현황
          </Button>
        ) : (
          <>
            <Button variant="outline" className="min-w-20" onClick={() => void navigate(base)}>
              <ArrowLeft />
              이전
            </Button>
            {done ? (
              <Button
                className="min-w-20"
                onClick={() =>
                  void navigate(`${base}/${posting.data?.poster?.enabled ? 'poster' : 'publish'}`)
                }
              >
                다음
                <ArrowRight />
              </Button>
            ) : (
              <Button
                className="min-w-20"
                disabled={confirm.isPending || drafting}
                onClick={submit}
              >
                <Check />
                기준 확인
              </Button>
            )}
          </>
        )}
      </PostingStepHeader>
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-3xl space-y-6 p-6">
          <div className="space-y-1 rounded-lg bg-muted p-3 text-sm">
            {view.locked && !view.confirmed ? (
              <p>
                이 공고는 평가 기준 확인이 생기기 전에 게시했어요. 담당자가 확인한 기준이 없어 AI가
                쓴 초안으로 판정해요.
              </p>
            ) : view.locked ? (
              <p>게시할 때 담당자가 확인한 기준이에요. 모든 지원자를 이 기준으로 판정해요.</p>
            ) : (
              <>
                <p className="font-semibold">모든 지원자를 이 기준으로 판정해요.</p>
                <p className="text-muted-foreground">
                  AI가 쓴 초안을 줄마다 보고 고친 뒤 [기준 확인]을 눌러 주세요. 확인해야 게시할 수
                  있고, 게시하면 바꿀 수 없어요.
                </p>
              </>
            )}
            {!view.locked && undrafted && (
              <Button
                variant="outline"
                size="sm"
                className="mt-1"
                disabled={drafting}
                onClick={onDraft}
              >
                <RefreshCw className={cn(drafting && 'animate-spin')} />
                {drafting ? 'AI가 초안을 쓰는 중이에요' : 'AI 초안 받기'}
              </Button>
            )}
          </div>
          {view.lines.length === 0 && (
            <p className="text-sm text-muted-foreground">
              자격 요건과 우대 사항이 없어 확인할 기준이 없어요.
            </p>
          )}
          {groups.map((group) => (
            <section key={group.label} className="space-y-3">
              <h2 className="text-sm font-semibold text-muted-foreground">{group.label}</h2>
              {group.lines.map((line) => (
                <CriteriaCard
                  key={lineKey(line)}
                  line={line}
                  draft={drafts[lineKey(line)]}
                  locked={view.locked}
                  waiting={drafting && !line.drafted}
                  checked={checked}
                  onChange={(next) =>
                    setDrafts((current) => ({ ...current, [lineKey(line)]: next }))
                  }
                />
              ))}
            </section>
          ))}
        </div>
      </div>
    </div>
  )
}

function CriteriaCard({
  line,
  draft,
  locked,
  waiting,
  checked,
  onChange,
}: {
  line: CriteriaLine
  draft: CriteriaDraft
  locked: boolean
  waiting: boolean
  checked: boolean
  onChange: (draft: CriteriaDraft) => void
}) {
  const missing = checked ? missingFields(line, draft) : []
  const status = line.blocked
    ? null
    : isChanged(line, draft)
      ? '고쳤어요'
      : line.confirmed
        ? '확인함'
        : line.drafted
          ? 'AI 초안'
          : locked
            ? null
            : '직접 써 주세요'
  const fields = [
    { name: '충족', key: 'met' as const },
    ...(draft.criterionType === 'COMPOSITE'
      ? [{ name: '부분 충족', key: 'partial' as const }]
      : []),
    { name: '미충족', key: 'unmet' as const },
  ]
  const hint = CRITERION_TYPES.find((type) => type.value === draft.criterionType)?.hint
  return (
    <article className="space-y-3 rounded-lg border p-4" aria-label={line.text}>
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-semibold">{line.text}</h3>
        {line.required && (
          <span className="rounded bg-foreground px-1.5 py-0.5 text-xs font-semibold text-background">
            필수
          </span>
        )}
        {status && (
          <span
            className={cn(
              'ml-auto rounded px-1.5 py-0.5 text-xs font-semibold',
              status === '확인함'
                ? 'bg-pass text-pass-foreground'
                : 'bg-muted text-muted-foreground',
            )}
          >
            {status}
          </span>
        )}
      </div>
      {line.blocked ? (
        <p className="rounded-md bg-destructive/10 p-2 text-sm text-destructive">
          채용 판단에 쓰면 안 되는 조건이라 판정하지 않아요. 공고 작성에서 이 줄을 고쳐 주세요.
        </p>
      ) : waiting ? (
        <Skeleton className="h-24 w-full" />
      ) : locked && !line.drafted ? null : (
        <>
          <div className="space-y-1.5">
            <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label="종류">
              {CRITERION_TYPES.map((type) => (
                <button
                  key={type.value}
                  type="button"
                  role="radio"
                  aria-checked={draft.criterionType === type.value}
                  disabled={locked}
                  onClick={() => onChange({ ...draft, criterionType: type.value })}
                  className={cn(
                    'rounded-md border px-2.5 py-1 text-sm',
                    draft.criterionType === type.value
                      ? 'border-foreground bg-foreground text-background'
                      : 'text-muted-foreground',
                    !locked && draft.criterionType !== type.value && 'hover:bg-muted',
                  )}
                >
                  {type.label}
                </button>
              ))}
            </div>
            <p className="text-xs text-muted-foreground">{hint}</p>
          </div>
          {fields.map((field) => (
            <label key={field.key} className="block space-y-1 text-sm">
              <span className="font-medium text-muted-foreground">{field.name}</span>
              <Textarea
                value={draft[field.key]}
                maxLength={500}
                rows={2}
                readOnly={locked}
                aria-invalid={missing.includes(field.name)}
                onChange={(event) => onChange({ ...draft, [field.key]: event.target.value })}
              />
            </label>
          ))}
          {line.confirm && (
            <p className="rounded-md bg-amber-50 p-2 text-sm text-amber-900">
              AI가 고른 해석: {line.confirm}
            </p>
          )}
        </>
      )}
    </article>
  )
}
