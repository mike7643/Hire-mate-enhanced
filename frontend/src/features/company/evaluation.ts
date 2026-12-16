import type { Schemas } from '@/lib/api/client'

/** 서류 전형 순서에 쓰는 영역 비중(%) */
export type AreaWeights = Schemas['AreaWeights']
export type Importance = Schemas['TalentImportance']['importance']

/** 줄 중요도. 같은 영역 안에서 높음은 보통의 1.5배, 낮음은 절반으로 센다 (backend Importance) */
export const IMPORTANCES: { value: Importance; label: string }[] = [
  { value: 'HIGH', label: '높음' },
  { value: 'NORMAL', label: '보통' },
  { value: 'LOW', label: '낮음' },
]

export const AREAS: { key: keyof AreaWeights; label: string }[] = [
  { key: 'qualification', label: '자격요건' },
  { key: 'preference', label: '우대사항' },
  { key: 'talent', label: '인재상' },
]

export const WEIGHT_STEP = 5

export const weightTotal = (areas: AreaWeights) =>
  AREAS.reduce((sum, area) => sum + areas[area.key], 0)

/** 저장할 수 없는 비중이면 그 이유. backend AreaWeights#checked와 같은 규칙이다 */
export function weightProblem(areas: AreaWeights): string | null {
  const rest = 100 - weightTotal(areas)
  if (rest !== 0) {
    return `${Math.abs(rest)}%가 ${rest > 0 ? '남았어요' : '넘었어요'}. 합계를 100%로 맞춰 주세요.`
  }
  return AREAS.some((area) => areas[area.key] % WEIGHT_STEP !== 0)
    ? `비중은 ${WEIGHT_STEP}% 단위로 정해 주세요.`
    : null
}

export const weightsText = (areas: AreaWeights) =>
  AREAS.map((area) => `${area.label} ${areas[area.key]}%`).join(', ')
