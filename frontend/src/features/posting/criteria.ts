import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { postingKeys } from '@/features/posting/api'
import { api, unwrap, type Schemas } from '@/lib/api/client'

/** 공고 줄마다 담당자가 확인하는 서류 판정 기준. 게시하면 잠긴다 */
export type CriteriaView = Schemas['CriteriaView']
export type CriteriaLine = Schemas['CriteriaLineView']
export type CriterionType = CriteriaLine['criterionType']

/** 화면에서 고치는 줄 하나의 값 */
export interface CriteriaDraft {
  criterionType: CriterionType
  met: string
  partial: string
  unmet: string
}

export const criteriaKey = (recruitmentId: string) => ['posting-criteria', recruitmentId] as const

/** 종류마다 화면에 쓰는 이름과, 서류 전형 화면에서 어떻게 보이는지 */
export const CRITERION_TYPES: { value: CriterionType; label: string; hint: string }[] = [
  {
    value: 'CONDITION',
    label: '있다/없다',
    hint: '학력, 자격, 기간처럼 둘로 갈리는 줄. O, X로 보여요.',
  },
  {
    value: 'SINGLE',
    label: '경험',
    hint: '경험이나 능력을 보는 줄. 여러 일이 적혀 있어도 하나만 했으면 충족이에요. 상, 중, 하로 보여요.',
  },
  {
    value: 'COMPOSITE',
    label: '경험, 일부 인정',
    hint: '여러 가지를 함께 보는 줄. 일부만 맞으면 부분 충족으로 봐요.',
  },
]

export const lineKey = (line: Pick<CriteriaLine, 'category' | 'text'>) =>
  `${line.category}:${line.text}`

export function draftOf(line: CriteriaLine): CriteriaDraft {
  return {
    criterionType: line.criterionType,
    met: line.met,
    partial: line.partial ?? '',
    unmet: line.unmet,
  }
}

/** 이 줄에서 아직 쓰지 않은 칸의 이름. 막힌 줄은 쓸 것이 없다 */
export function missingFields(line: CriteriaLine, draft: CriteriaDraft): string[] {
  if (line.blocked) return []
  return [
    !draft.met.trim() && '충족',
    draft.criterionType === 'COMPOSITE' && !draft.partial.trim() && '부분 충족',
    !draft.unmet.trim() && '미충족',
  ].filter((name): name is string => Boolean(name))
}

/** 저장된 기준과 화면의 값이 다른지. 다르면 다시 확인해야 한다 */
export function isChanged(line: CriteriaLine, draft: CriteriaDraft): boolean {
  if (line.blocked) return false
  const saved = draftOf(line)
  return (
    saved.criterionType !== draft.criterionType ||
    saved.met !== draft.met.trim() ||
    saved.unmet !== draft.unmet.trim() ||
    (draft.criterionType === 'COMPOSITE' && saved.partial !== draft.partial.trim())
  )
}

export function useCriteria(recruitmentId: string) {
  return useQuery({
    queryKey: criteriaKey(recruitmentId),
    queryFn: () =>
      unwrap(
        api.GET('/api/recruitments/{recruitmentId}/posting/criteria', {
          params: { path: { recruitmentId } },
        }),
      ),
  })
}

/** 아직 기준이 없는 줄의 AI 초안을 받는다. 초안은 확인이 아니다 */
export function useDraftCriteria(recruitmentId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.POST('/api/recruitments/{recruitmentId}/posting/criteria/draft', {
          params: { path: { recruitmentId } },
        }),
      ),
    onSuccess: (view) => queryClient.setQueryData(criteriaKey(recruitmentId), view),
  })
}

export function useConfirmCriteria(recruitmentId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (lines: Schemas['CriteriaInput'][]) =>
      unwrap(
        api.PUT('/api/recruitments/{recruitmentId}/posting/criteria', {
          params: { path: { recruitmentId } },
          body: { lines },
        }),
      ),
    onSuccess: (view) => {
      queryClient.setQueryData(criteriaKey(recruitmentId), view)
      void queryClient.invalidateQueries({ queryKey: postingKeys.posting(recruitmentId) })
    },
  })
}
