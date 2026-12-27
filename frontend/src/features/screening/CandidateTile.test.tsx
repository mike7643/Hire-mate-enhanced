import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import type { CandidateRow } from '@/features/screening/api'
import { CandidateTile } from '@/features/screening/CandidateTile'

afterEach(cleanup)

function tile(row: Partial<CandidateRow>) {
  const { container } = render(
    <CandidateTile
      row={
        {
          name: '김지원',
          decision: 'PENDING',
          analysisStatus: 'DONE',
          aboveLine: false,
          aiSelected: false,
          missingRequired: [],
          unknownRequired: [],
          careerYears: 3,
          score: null,
          ...row,
        } as CandidateRow
      }
      documentStage
      scoreStage={false}
      active={false}
      action={null}
      labels={new Map([['Q-01', 'Java 경력']])}
      onOpen={() => {}}
    />,
  )
  return container.firstElementChild as HTMLElement
}

describe('CandidateTile', () => {
  it('분석에 실패한 미결정 지원자는 빨간 테두리와 글자로 알린다', () => {
    const card = tile({ analysisStatus: 'FAILED' })
    expect(card.className).toContain('border-destructive')
    expect(screen.getByText('분석 실패')).toBeInTheDocument()
  })

  it('담당자가 결정했거나 분석이 끝난 지원자에는 빨간 테두리를 두지 않는다', () => {
    expect(tile({ analysisStatus: 'FAILED', decision: 'FAIL' }).className).not.toContain(
      'border-destructive',
    )
    expect(tile({ analysisStatus: 'DONE' }).className).not.toContain('border-destructive')
    expect(screen.queryByText('분석 실패')).not.toBeInTheDocument()
  })

  it('서류의 글자를 읽지 못한 지원자는 분석 실패와 다른 글자로 알리고 면접에서 확인할 개수를 세지 않는다', () => {
    const card = tile({
      unreadable: true,
      aboveLine: true,
      careerYears: null,
      unknownRequired: ['Q-01', 'Q-03'],
    })
    expect(card.className).toContain('border-destructive')
    expect(card.className).not.toContain('border-dashed')
    expect(screen.getByText('서류를 읽지 못함').className).toContain('text-destructive')
    expect(screen.queryByText('분석 실패')).not.toBeInTheDocument()
    expect(screen.queryByText(/면접에서 확인/)).not.toBeInTheDocument()
    expect(card.title).toBe(
      '서류의 글자를 읽지 못했어요. 지원자 카드에서 원본을 확인하거나 다시 읽을 수 있어요.',
    )
  })

  it('담당자가 결정한 못 읽은 지원자에는 빨간 테두리를 두지 않는다', () => {
    const card = tile({ unreadable: true, decision: 'PASS', careerYears: null })
    expect(card.className).not.toContain('border-destructive')
    expect(screen.getByText('서류를 읽지 못함')).toBeInTheDocument()
  })

  it('확인 필요인 필수 조건이 있는 선 위 지원자는 면접에서 확인할 항목을 알려 준다', () => {
    const card = tile({ aboveLine: true, unknownRequired: ['Q-01', 'Q-03'] })
    expect(card.className).not.toContain('border-dashed')
    expect(screen.getByText('면접에서 확인 2개')).toBeInTheDocument()
    // 이름을 아직 받지 못한 항목은 ID로 보인다
    expect(card.title).toBe('면접에서 확인할 항목: Java 경력, Q-03')
  })

  it('선 아래 지원자는 못 채운 필수 조건과 면접에서 확인할 항목을 나눠 알려 준다', () => {
    const card = tile({ missingRequired: ['Q-02'], unknownRequired: ['Q-01'] })
    expect(card.className).toContain('border-dashed')
    expect(card.title).toBe(
      '필수 조건 1개를 채우지 못했거나 아직 판정하지 못했어요\n면접에서 확인할 항목: Java 경력',
    )
    expect(screen.queryByText(/면접에서 확인 1개/)).not.toBeInTheDocument()
  })

  it('확인할 필수 조건이 없는 선 위 지원자에는 아무것도 붙이지 않는다', () => {
    const card = tile({ aboveLine: true })
    expect(card.title).toBe('')
    expect(screen.queryByText(/면접에서 확인/)).not.toBeInTheDocument()
  })
})
