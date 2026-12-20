import { expect, it } from 'vitest'

import { draftOf, isChanged, missingFields, type CriteriaLine } from './criteria'

const line: CriteriaLine = {
  category: 'QUALIFICATION',
  text: '컴퓨터 관련 전공 학사 이상',
  required: true,
  drafted: true,
  criterionType: 'CONDITION',
  met: '학사 이상 졸업이 적혀 있다',
  partial: null,
  unmet: '졸업이 적혀 있지 않다',
  confirm: '',
  blocked: false,
  confirmed: true,
}

it('부분 충족 칸은 일부 인정 종류에서만 써야 한다', () => {
  const draft = draftOf(line)
  expect(missingFields(line, draft)).toEqual([])
  expect(missingFields(line, { ...draft, criterionType: 'COMPOSITE' })).toEqual(['부분 충족'])
  expect(missingFields(line, { ...draft, met: ' ', unmet: '' })).toEqual(['충족', '미충족'])
})

it('막힌 줄은 쓸 것도 바뀐 것도 없다', () => {
  const blocked = { ...line, blocked: true, met: '', unmet: '' }
  expect(missingFields(blocked, draftOf(blocked))).toEqual([])
  expect(isChanged(blocked, { ...draftOf(blocked), met: '고친 글' })).toBe(false)
})

it('종류나 글을 고치면 다시 확인해야 한다', () => {
  const draft = draftOf(line)
  expect(isChanged(line, draft)).toBe(false)
  expect(isChanged(line, { ...draft, met: `${draft.met}  ` })).toBe(false)
  expect(isChanged(line, { ...draft, criterionType: 'SINGLE' })).toBe(true)
  expect(isChanged(line, { ...draft, unmet: '재학, 수료는 미충족이다' })).toBe(true)
  // 일부 인정이 아니면 부분 충족 칸은 보내지 않으므로 견주지 않는다
  expect(isChanged(line, { ...draft, partial: '남은 글' })).toBe(false)
})
