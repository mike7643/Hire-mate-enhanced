import { describe, expect, it } from 'vitest'

import { weightProblem, weightsText } from './evaluation'

const areas = (qualification: number, preference: number, talent: number) => ({
  qualification,
  preference,
  talent,
})

describe('영역 비중', () => {
  it('합계가 100이고 모두 5 단위면 문제가 없다', () => {
    expect(weightProblem(areas(50, 20, 30))).toBeNull()
    expect(weightProblem(areas(100, 0, 0))).toBeNull()
  })

  it('모자라거나 넘는 만큼 알리고, 합계가 맞아도 5 단위가 아니면 알린다', () => {
    expect(weightProblem(areas(50, 20, 20))).toBe('10%가 남았어요. 합계를 100%로 맞춰 주세요.')
    expect(weightProblem(areas(60, 20, 30))).toBe('10%가 넘었어요. 합계를 100%로 맞춰 주세요.')
    expect(weightProblem(areas(47, 23, 30))).toBe('비중은 5% 단위로 정해 주세요.')
  })

  it('비중을 한 줄로 쓴다', () => {
    expect(weightsText(areas(50, 20, 30))).toBe('자격요건 50%, 우대사항 20%, 인재상 30%')
  })
})
