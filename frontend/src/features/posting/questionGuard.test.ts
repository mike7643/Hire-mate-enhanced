import { describe, expect, it } from 'vitest'

import { blockedTopic } from '@/features/posting/questionGuard'

// backend QuestionGuardTests와 같은 문장으로 같은 결과를 낸다
describe('blockedTopic', () => {
  it('나이, 성별, 혼인 여부, 출신 지역, 신체 조건, 가족 · 재산을 묻는 문항을 막는다', () => {
    expect(blockedTopic('결혼 여부를 적어 주세요')).toBe('혼인 여부')
    expect(blockedTopic('부모님 직업은 무엇인가요?')).toBe('가족 · 재산')
    expect(blockedTopic('키와 몸무게를 적어 주세요')).toBe('신체 조건')
    expect(blockedTopic('나이가 어떻게 되나요?')).toBe('나이')
    expect(blockedTopic('고향이 어디인가요?')).toBe('출신 지역')
    expect(blockedTopic('성별을 알려 주세요')).toBe('성별')
  })

  it('직무 문항은 막지 않는다. 장애 대응은 신체 조건이 아니다', () => {
    expect(blockedTopic('장애 대응 주말 당번 근무가 가능한가요?')).toBeNull()
    expect(blockedTopic('가장 어려웠던 기술 문제와 해결 과정')).toBeNull()
    expect(blockedTopic('지원 동기')).toBeNull()
  })
})
