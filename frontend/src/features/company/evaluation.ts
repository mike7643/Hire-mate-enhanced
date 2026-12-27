import type { Schemas } from '@/lib/api/client'

/** 서류 전형 순서에 쓰는 영역 비중. 영역마다 높음, 보통, 낮음 중 하나다 */
export type AreaLevels = Schemas['AreaLevels']
/** 세 단계가 생기기 전에 게시한 공고가 고정한 퍼센트. 보여 주기만 한다 */
export type AreaWeights = Schemas['AreaWeights']
export type Importance = Schemas['TalentImportance']['importance']

/** 줄 중요도와 영역 비중의 단계. 높음은 보통의 1.5배, 낮음은 절반으로 센다 (backend Importance) */
export const IMPORTANCES: { value: Importance; label: string }[] = [
  { value: 'HIGH', label: '높음' },
  { value: 'NORMAL', label: '보통' },
  { value: 'LOW', label: '낮음' },
]

export const AREAS: { key: keyof AreaLevels; label: string }[] = [
  { key: 'qualification', label: '자격요건' },
  { key: 'preference', label: '우대사항' },
  { key: 'talent', label: '인재상' },
]

const areaText = (value: Importance | number) =>
  typeof value === 'number'
    ? `${value}%`
    : IMPORTANCES.find((importance) => importance.value === value)!.label

export const areasText = (areas: AreaLevels | AreaWeights) =>
  AREAS.map((area) => `${area.label} ${areaText(areas[area.key])}`).join(', ')
