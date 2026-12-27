import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import type { CandidateDetail } from '@/features/screening/api'
import { DocumentViewer } from '@/features/screening/DocumentViewer'

// 정리(digest)를 아직 만들지 못한 서류를 보려면 테스트가 false로 바꾼다
const analysis = vi.hoisted(() => ({ digests: true }))

vi.mock('@/features/screening/api', () => ({
  useCandidateAnalysis: () => ({
    isPending: false,
    data: {
      agent: 'Application Agent',
      stub: false,
      criteria: [],
      conditions: [],
      notable: [],
      checks: [],
      holds: [],
      highlights: [],
      summaries: [],
      digests: !analysis.digests
        ? []
        : [
            {
              document: 'RESUME',
              sections: [
                {
                  title: '경력',
                  layout: 'table',
                  columns: ['업무'],
                  rows: [{ title: '', cells: ['이력서 요약'], tags: [], evidence: [] }],
                  tags: [],
                  items: [],
                },
              ],
            },
            {
              document: 'PORTFOLIO',
              sections: [
                {
                  title: '프로젝트',
                  layout: 'table',
                  columns: ['이름'],
                  rows: [{ title: '', cells: ['포트폴리오 요약'], tags: [], evidence: [] }],
                  tags: [],
                  items: [],
                },
              ],
            },
          ],
    },
  }),
}))

vi.mock('@/features/screening/table', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/screening/table')>()),
  useTalentFit: () => ({ data: { items: [] }, isPending: false }),
  useCandidateTable: () => ({ data: { features: [] } }),
}))

const detail = {
  row: { applicationId: 'app-1', analysisStatus: 'DONE' },
  documents: [
    { type: 'RESUME', fileId: 'file-1', fileName: 'resume.pdf', text: '이력서 원문입니다.' },
    {
      type: 'PORTFOLIO',
      fileId: 'file-2',
      fileName: 'portfolio.pdf',
      text: '포트폴리오 원문입니다.',
    },
  ],
  normalized: [],
  originalsWithName: ['RESUME'],
} as unknown as CandidateDetail

describe('DocumentViewer 서류를 읽지 못한 지원자', () => {
  it('분석 탭과 서류 탭에서 분석 결과 대신 글자를 읽지 못했다고 알린다', () => {
    const unreadable = {
      ...detail,
      row: { ...detail.row, unreadable: true },
      documents: detail.documents.map((document) => ({ ...document, text: '' })),
    }
    render(<DocumentViewer stageId="s1" recruitmentId="r1" detail={unreadable} />)
    expect(screen.getByText(/글자를 읽지 못해 분석한 내용이 없어요/)).toBeInTheDocument()
    expect(screen.queryByText('조건 확인')).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: '이력서' }))
    expect(screen.getByText(/PDF에서 글자를 읽지 못했어요/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '원본 PDF' })).toBeInTheDocument()
  })
})

/** 공통 칸 지원서. 이력서는 원본 PDF가 있고, 포트폴리오 · 자기소개서는 칸에 적은 글만 있다 */
const structured = {
  row: { applicationId: 'app-1', analysisStatus: 'DONE' },
  documents: [
    { type: 'RESUME', fileId: 'file-1', fileName: 'resume.pdf', text: '이력서 원문입니다.' },
    { type: 'PORTFOLIO', fileId: null, fileName: '포트폴리오', text: '정산 배치 재작성' },
    { type: 'COVER_LETTER', fileId: null, fileName: '자기소개서', text: '지원 동기' },
  ],
  normalized: [
    {
      type: 'COVER_LETTER',
      document: {
        schemaVersion: '1.0',
        document: { id: 'doc', type: 'cover_letter', title: null, pageCount: 1 },
        blocks: [
          {
            id: 'b1',
            type: 'section',
            title: '지원 동기',
            pages: [1],
            blocks: [
              { id: 'b2', type: 'paragraph', pages: [1], text: '정산 배치를 다시 만들었어요.' },
            ],
          },
        ],
      },
    },
  ],
  originalsWithName: [],
} as unknown as CandidateDetail

describe('서류 원문 보기', () => {
  it.each([
    ['이력서', '이력서 요약', '이력서 원문입니다.'],
    ['포트폴리오', '포트폴리오 요약', '포트폴리오 원문입니다.'],
  ])('%s에서 요약과 원문을 전환한다', (tab, summary, original) => {
    render(<DocumentViewer stageId="stage-1" recruitmentId="recruit-1" detail={detail} />)
    fireEvent.click(screen.getByRole('tab', { name: tab }))
    expect(screen.getByText(summary)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '원문 보기' }))
    expect(screen.getByText(original)).toBeInTheDocument()
    expect(screen.queryByText(summary)).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '정리 보기' }))
    expect(screen.getByText(summary)).toBeInTheDocument()
  })
})

describe('원본 파일이 없는 서류', () => {
  it('칸에 적은 글을 보이고 원본 PDF 링크는 없다', () => {
    render(<DocumentViewer stageId="stage-1" recruitmentId="recruit-1" detail={structured} />)

    fireEvent.click(screen.getByRole('tab', { name: '자기소개서' }))
    expect(screen.getByText('정산 배치를 다시 만들었어요.')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: '원본 PDF' })).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: '이력서' }))
    expect(screen.getByRole('link', { name: '원본 PDF' })).toHaveAttribute(
      'href',
      '/api/recruitments/recruit-1/applications/app-1/documents/RESUME',
    )
  })

  it('정리가 없으면 원본 PDF 대신 원문 보기로 안내한다', () => {
    analysis.digests = false
    try {
      render(<DocumentViewer stageId="stage-1" recruitmentId="recruit-1" detail={structured} />)
      fireEvent.click(screen.getByRole('tab', { name: '포트폴리오' }))

      expect(
        screen.getByText('정리한 내용이 없어요. 원문 보기로 확인해 주세요.'),
      ).toBeInTheDocument()
      expect(screen.queryByRole('link', { name: '원본 PDF' })).not.toBeInTheDocument()
    } finally {
      analysis.digests = true
    }
  })
})

describe('그림 설명과 경험기술서', () => {
  it('경험기술서를 낸 지원자에게만 탭을 두고, 그림이 있는 쪽을 원본 PDF에서 연다', () => {
    const { rerender } = render(
      <DocumentViewer stageId="stage-1" recruitmentId="recruitment-1" detail={detail} />,
    )
    expect(screen.queryByRole('tab', { name: '경험기술서' })).not.toBeInTheDocument()

    const withExperience = {
      ...detail,
      documents: [
        ...detail.documents,
        {
          type: 'EXPERIENCE',
          fileId: 'file-3',
          fileName: 'experience.pdf',
          text: '[경험기술서 2쪽 그림 설명] 흐름도.\n[경험기술서 2쪽 그림 설명] 이어진 설명.',
        },
      ],
    } as unknown as CandidateDetail
    rerender(
      <DocumentViewer stageId="stage-1" recruitmentId="recruitment-1" detail={withExperience} />,
    )
    fireEvent.click(screen.getByRole('tab', { name: '경험기술서' }))

    expect(screen.getByText(/AI가 그림을 보고 쓰고 지원자가 확인한 글/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '경험기술서 2쪽' })).toHaveAttribute(
      'href',
      '/api/recruitments/recruitment-1/applications/app-1/documents/EXPERIENCE#page=2',
    )
  })

  it('쪽 문서로 낸 서류는 문서를 먼저 보이고, 정리는 눌러서 본다', () => {
    render(
      <DocumentViewer
        stageId="stage-1"
        recruitmentId="recruit-1"
        detail={{ ...detail, pageDocuments: ['PORTFOLIO'] }}
      />,
    )
    fireEvent.click(screen.getByRole('tab', { name: '포트폴리오' }))

    expect(screen.getByText('포트폴리오 원문입니다.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '정리 보기' }))
    expect(screen.getByText('포트폴리오 요약')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: '이력서' }))
    expect(screen.getByText('이력서 요약')).toBeInTheDocument()
  })
})
