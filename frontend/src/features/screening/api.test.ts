import { describe, expect, it } from 'vitest'

import { careerLabel, careerYearsLabel, hasPendingAnalysis } from '@/features/screening/api'

describe('hasPendingAnalysis', () => {
  it('분석 중인 지원자가 있을 때만 다시 불러온다', () => {
    expect(hasPendingAnalysis([{ analysisStatus: 'DONE' }, { analysisStatus: 'PENDING' }])).toBe(
      true,
    )
    expect(hasPendingAnalysis([{ analysisStatus: 'DONE' }, { analysisStatus: 'FAILED' }])).toBe(
      false,
    )
    expect(hasPendingAnalysis([])).toBe(false)
  })
})

describe('careerLabel', () => {
  it('경력을 읽기 전에는 분석 상태를 보여 준다', () => {
    const row = { careerYears: null, lastCompany: null, unreadable: false }
    expect(careerLabel({ ...row, analysisStatus: 'PENDING' })).toBe('분석 중')
    expect(careerLabel({ ...row, analysisStatus: 'FAILED' })).toBe('분석 실패')
    expect(
      careerLabel({ ...row, careerYears: 5, lastCompany: 'OO카드', analysisStatus: 'DONE' }),
    ).toBe('경력 5년 · OO카드')
  })

  it('서류의 글자를 읽지 못했으면 이유를 보여 주고, 목록 카드의 경력 자리는 비운다', () => {
    const row = { careerYears: null, lastCompany: null, analysisStatus: 'DONE' as const }
    expect(careerLabel({ ...row, unreadable: true })).toBe('서류를 읽지 못함')
    expect(careerYearsLabel({ ...row, unreadable: true })).toBe('')
    expect(careerYearsLabel({ ...row, unreadable: false })).toBe('경력 확인 필요')
    expect(careerYearsLabel({ ...row, analysisStatus: 'FAILED', unreadable: false })).toBe('')
  })
})
