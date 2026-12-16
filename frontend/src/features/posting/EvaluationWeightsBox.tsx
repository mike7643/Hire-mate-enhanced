import { Link } from 'react-router'

import { Button } from '@/components/ui/button'
import { AreaWeightFields } from '@/features/company/AreaWeightFields'
import { weightsText, type AreaWeights } from '@/features/company/evaluation'

/**
 * 공고의 서류 평가 비중. 정하지 않으면 회사 설정을 따르고, 이 공고만 다르게 정할 수 있다.
 * 게시한 공고는 고정한 값만 보여 준다. 줄마다의 중요도는 자격 요건, 우대 사항의 줄 끝에서 정한다
 */
export function EvaluationWeightsBox({
  areas,
  companyAreas,
  published,
  onChange,
}: {
  /** 이 공고만의 비중. null이면 회사 설정을 따른다 */
  areas: AreaWeights | null
  companyAreas: AreaWeights
  published: boolean
  onChange: (areas: AreaWeights | null) => void
}) {
  const editing = areas !== null && !published
  return (
    <section className="space-y-2 rounded-xl border p-4 text-sm">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <h2 className="font-bold">서류 평가 비중</h2>
        {!editing && <span>{weightsText(areas ?? companyAreas)}</span>}
        <span className="text-xs text-muted-foreground">
          {published ? '게시할 때 고정했어요' : editing ? '이 공고에만 써요' : '회사 설정을 따라요'}
        </span>
        {!published && (
          <Button
            size="sm"
            variant="outline"
            className="ml-auto"
            onClick={() => onChange(editing ? null : companyAreas)}
          >
            {editing ? '회사 설정으로 되돌리기' : '이 공고만 바꾸기'}
          </Button>
        )}
      </div>
      {editing && <AreaWeightFields value={areas} onChange={onChange} />}
      {!published && (
        <p className="text-xs text-muted-foreground">
          필수 자격 요건을 모두 충족한 지원자를 이 비중과 줄 중요도 순으로 세워요. 인재상 중요도는{' '}
          <Link to="/hr/settings/evaluation" className="underline underline-offset-2">
            설정 › 평가 기준
          </Link>
          에서 정해요. 지원자에게는 보이지 않아요.
        </p>
      )}
    </section>
  )
}
