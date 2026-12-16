import {
  AREAS,
  WEIGHT_STEP,
  weightProblem,
  weightTotal,
  type AreaWeights,
} from '@/features/company/evaluation'

/** 영역 비중 세 칸과 합계. 합계가 100%가 아니면 얼마가 남거나 넘는지 알린다. 회사 설정과 공고 작성이 같이 쓴다 */
export function AreaWeightFields({
  value,
  onChange,
}: {
  value: AreaWeights
  onChange: (value: AreaWeights) => void
}) {
  const problem = weightProblem(value)
  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
        {AREAS.map((area) => (
          <label key={area.key} className="flex items-center gap-1.5">
            {area.label}
            <input
              aria-label={`${area.label} 비중`}
              type="number"
              min={0}
              max={100}
              step={WEIGHT_STEP}
              // 0을 빈 칸으로 두어야 지우고 새로 적을 때 앞에 0이 남지 않는다
              value={value[area.key] || ''}
              placeholder="0"
              onChange={(event) => onChange({ ...value, [area.key]: toWeight(event.target.value) })}
              className="h-8 w-16 rounded-md bg-muted px-2 text-right outline-none placeholder:text-foreground focus:ring-1 focus:ring-ring"
            />
            %
          </label>
        ))}
        <span className="ml-auto font-medium">합계 {weightTotal(value)}%</span>
      </div>
      {problem && (
        <p role="alert" className="text-xs text-destructive">
          {problem}
        </p>
      )}
    </div>
  )
}

const toWeight = (text: string) => Math.min(100, Math.max(0, Math.trunc(Number(text)) || 0))
