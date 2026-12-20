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
          careerYears: 3,
          score: null,
          ...row,
        } as CandidateRow
      }
      documentStage
      scoreStage={false}
      active={false}
      action={null}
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
})
