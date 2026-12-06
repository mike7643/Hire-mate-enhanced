import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import type { CandidateDetail } from '@/features/screening/api'
import { EvidenceDialog } from '@/features/screening/EvidenceDialog'

// 직무와 무관하게 쓰이는지 매장 운영 서류로 확인한다
const documents = [
  {
    type: 'PORTFOLIO',
    fileId: 'file-1',
    fileName: 'p.pdf',
    text: '매장 리뉴얼 프로젝트\n발주 전에 재고를 맞추는 데 매일 40분이 걸렸습니다.\n재고 대장을 바코드로 바꿨습니다.\n바꾼 뒤에는 12분이면 끝났습니다.',
  },
] as unknown as CandidateDetail['documents']

describe('판정 근거 모달', () => {
  it('근거가 나온 서류 전체를 보여 주고 근거 문장에만 밑줄을 친다', () => {
    render(
      <EvidenceDialog
        open
        onOpenChange={() => {}}
        title="재고 관리 개선"
        reason="재고 대장을 바꾼 본인 행동과 결과가 확인된다."
        metric="12분"
        quotes={[{ document: 'PORTFOLIO', sentence: '재고 대장을 바코드로 바꿨습니다.' }]}
        documents={documents}
        recruitmentId="recruit-1"
        applicationId="app-1"
        originalsWithName={['PORTFOLIO']}
      />,
    )

    // 프로젝트 제목 같은 앞뒤 문맥도 함께 보인다
    expect(screen.getByText(/매장 리뉴얼 프로젝트/)).toBeInTheDocument()
    const marks = document.querySelectorAll('mark')
    expect([...marks].map((mark) => mark.textContent)).toEqual(['재고 대장을 바코드로 바꿨습니다.'])
    expect(screen.getByRole('link', { name: '원본 PDF' })).toHaveAttribute(
      'href',
      '/api/recruitments/recruit-1/applications/app-1/documents/PORTFOLIO',
    )
    expect(screen.getByText('원본에는 이름이 보여요')).toBeInTheDocument()
  })

  it('원문에서 찾지 못한 근거만 있으면 알린다', () => {
    render(
      <EvidenceDialog
        open
        onOpenChange={() => {}}
        title="재고 관리 개선"
        reason=""
        metric=""
        quotes={[{ document: 'PORTFOLIO', sentence: '서류에 없는 문장입니다.' }]}
        documents={documents}
        recruitmentId="recruit-1"
        applicationId="app-1"
        originalsWithName={[]}
      />,
    )

    expect(screen.getByText('서류에서 근거 문장을 찾지 못했어요.')).toBeInTheDocument()
  })

  it('근거 서류 탭을 바꾸면 해당 서류의 원본 PDF를 연다', () => {
    const multiple = [
      ...documents,
      {
        type: 'RESUME',
        fileId: 'file-2',
        fileName: 'r.pdf',
        text: '재고 관리 업무를 수행했습니다.',
      },
    ] as CandidateDetail['documents']
    render(
      <EvidenceDialog
        open
        onOpenChange={() => {}}
        title="재고 관리"
        reason=""
        metric=""
        quotes={[
          { document: 'PORTFOLIO', sentence: '재고 대장을 바코드로 바꿨습니다.' },
          { document: 'RESUME', sentence: '재고 관리 업무를 수행했습니다.' },
        ]}
        documents={multiple}
        recruitmentId="recruit-1"
        applicationId="app-1"
        originalsWithName={[]}
      />,
    )
    fireEvent.click(screen.getByRole('tab', { name: /이력서/ }))
    expect(screen.getByRole('link', { name: '원본 PDF' })).toHaveAttribute(
      'href',
      '/api/recruitments/recruit-1/applications/app-1/documents/RESUME',
    )
  })

  it('원본 파일이 없는 서류는 원본 PDF 링크를 보이지 않는다', () => {
    const typed = [
      {
        type: 'COVER_LETTER',
        fileId: null,
        fileName: '자기소개서',
        text: '지원 동기\n재고 대장을 바코드로 바꿨습니다.',
      },
    ] as unknown as CandidateDetail['documents']
    render(
      <EvidenceDialog
        open
        onOpenChange={() => {}}
        title="재고 관리 개선"
        reason=""
        metric=""
        quotes={[{ document: 'COVER_LETTER', sentence: '재고 대장을 바코드로 바꿨습니다.' }]}
        documents={typed}
        recruitmentId="recruit-1"
        applicationId="app-1"
        originalsWithName={[]}
      />,
    )

    expect(document.querySelector('mark')?.textContent).toBe('재고 대장을 바코드로 바꿨습니다.')
    expect(screen.queryByRole('link', { name: '원본 PDF' })).not.toBeInTheDocument()
  })
})
