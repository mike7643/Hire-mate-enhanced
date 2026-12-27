import { AREAS, type AreaLevels } from '@/features/company/evaluation'
import { ImportanceSelect } from '@/features/company/ImportanceSelect'

/** 영역 비중 세 칸. 줄 중요도와 같은 선택 칸으로 고른다. 회사 설정과 공고 작성이 같이 쓴다 */
export function AreaLevelFields({
  value,
  onChange,
}: {
  value: AreaLevels
  onChange: (value: AreaLevels) => void
}) {
  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
        {AREAS.map((area) => (
          <div key={area.key} className="flex items-center gap-1.5">
            {area.label}
            <ImportanceSelect
              label={`${area.label} 비중`}
              hint="다른 영역과 견줘 지원자 순서에 더 크게, 또는 작게 반영해요. 지원자에게는 보이지 않아요"
              value={value[area.key]}
              onChange={(level) => onChange({ ...value, [area.key]: level })}
            />
          </div>
        ))}
      </div>
      <p className="text-xs text-muted-foreground">
        높음은 낮음의 3배, 보통은 낮음의 2배로 반영해요. 모두 같으면 세 영역을 똑같이 봐요.
      </p>
    </div>
  )
}
