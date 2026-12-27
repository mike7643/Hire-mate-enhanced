import { fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi, type Mock } from 'vitest'

import type { CandidateDetail, StageOverview } from '@/features/screening/api'
import { CandidateCard } from '@/features/screening/CandidateCard'

const state = vi.hoisted((): { detail?: CandidateDetail; reread: Mock; retry: Mock } => ({
  reread: vi.fn(),
  retry: vi.fn(),
}))

vi.mock('@/features/screening/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/screening/api')>()),
  useCandidateDetail: () => ({ data: state.detail }),
  useReread: () => ({ mutate: state.reread, isPending: false }),
  useRetryAnalysis: () => ({ mutate: state.retry, isPending: false }),
  useSaveMemo: () => ({ mutate: vi.fn(), isPending: false }),
}))
vi.mock('@/features/screening/store', () => ({
  useStageUi: () => ({ checked: [], toggleChecked: vi.fn(), open: vi.fn(), tableOpen: false }),
}))
vi.mock('@/components/ApplicantAvatar', () => ({ ApplicantAvatar: () => null }))
vi.mock('@/features/screening/DocumentViewer', () => ({ DocumentViewer: () => null }))

function card(row: Partial<CandidateDetail['row']>) {
  state.detail = {
    row: {
      applicationId: 'a1',
      name: '한서우',
      decision: 'PENDING',
      careerYears: null,
      analysisStatus: 'DONE',
      unreadable: false,
      ...row,
    },
    documents: [
      { type: 'RESUME', fileId: 'f1', fileName: '이력서.pdf', text: '' },
      { type: 'COVER_LETTER', fileId: 'f2', fileName: '자기소개서.pdf', text: '' },
    ],
    memo: '',
    schoolMentions: [],
    originalsWithName: [],
  } as unknown as CandidateDetail
  render(
    <CandidateCard
      overview={{ stageId: 's1', recruitmentId: 'r1', type: 'DOCUMENT' } as StageOverview}
      applicationId="a1"
      editable
      selectedCount={0}
    />,
  )
}

beforeEach(() => {
  state.reread.mockClear()
})

describe('CandidateCard 서류를 읽지 못한 지원자', () => {
  it('파일 문제라고 알리고 서류마다 원본을 열며, 다시 읽기를 요청한다', () => {
    card({ unreadable: true })

    expect(screen.getByText(/파일 문제예요/)).toBeInTheDocument()
    const links = screen.getAllByRole('link', { name: '원본 PDF' })
    expect(links.map((link) => link.getAttribute('href'))).toEqual([
      '/api/recruitments/r1/applications/a1/documents/RESUME',
      '/api/recruitments/r1/applications/a1/documents/COVER_LETTER',
    ])
    expect(screen.queryByRole('button', { name: '다시 분석' })).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: '다시 읽기' }))
    expect(state.reread).toHaveBeenCalledTimes(1)
  })

  it('글자를 읽은 지원자와 다시 읽는 중인 지원자에는 보이지 않는다', () => {
    card({})
    card({ analysisStatus: 'PENDING' })
    expect(screen.queryByRole('button', { name: '다시 읽기' })).not.toBeInTheDocument()
    expect(screen.queryByText(/파일 문제예요/)).not.toBeInTheDocument()
  })

  it('분석에 실패한 지원자에는 다시 분석만 보인다', () => {
    card({ analysisStatus: 'FAILED' })
    expect(screen.getByRole('button', { name: '다시 분석' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '다시 읽기' })).not.toBeInTheDocument()
  })
})
