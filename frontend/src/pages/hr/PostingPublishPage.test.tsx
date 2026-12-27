import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { postingKeys, type Posting } from '@/features/posting/api'
import { initialPoster } from '@/features/posting/poster-design'
import { resetCsrf } from '@/lib/api/client'
import { PostingPublishPage } from '@/pages/hr/PostingPublishPage'

const posting: Posting = {
  postingId: 'posting-1',
  recruitmentId: 'recruitment-1',
  companyName: '테스트 기업',
  status: 'DRAFT',
  content: {
    title: '마케팅 신입 채용',
    jobCategory: '마케팅',
    career: '신입',
    employmentType: '정규직',
    location: '서울',
    intro: '회사를 소개합니다.',
    duties: ['마케팅 캠페인 운영'],
    qualifications: ['마케팅 기초 지식'],
    preferred: [],
    benefits: ['교육 지원'],
    roles: [],
    headcount: 3,
    position: '',
    education: '',
    workHours: '',
    salary: '',
    blind: false,
  },
  notices: [],
  stages: [],
  documents: [],
  openAt: null,
  closeAt: null,
  publishedAt: null,
  closedAt: null,
  suggestion: null,
  poster: initialPoster(),
  required: { qualifications: [], preferred: [] },
  applicationForm: null,
  criteriaConfirmed: true,
  evaluation: {
    levels: null,
    areas: null,
    companyLevels: { qualification: 'HIGH', preference: 'LOW', talent: 'NORMAL' },
    qualifications: { high: [], low: [] },
    preferred: { high: [], low: [] },
  },
}

// 2026-11-04 10:00 (로컬 시간)
const NOW = new Date(2026, 10, 4, 10, 0)

beforeEach(() => {
  resetCsrf()
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(NOW)
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

function publishPage(current: Posting = posting) {
  const sent: { openAt: string; closeAt: string }[] = []
  vi.stubGlobal('fetch', async (input: Request | string) => {
    const url = typeof input === 'string' ? input : input.url
    if (url.endsWith('/csrf')) return Response.json({ token: 'test', headerName: 'X-CSRF-TOKEN' })
    if (input instanceof Request && input.method === 'POST' && url.endsWith('/publish')) {
      sent.push((await input.json()) as { openAt: string; closeAt: string })
      return Response.json({ ...posting, status: 'PUBLISHED' })
    }
    return Response.json({ code: 'NOT_FOUND' }, { status: 404 })
  })
  const query = new QueryClient({
    defaultOptions: { queries: { staleTime: Infinity, retry: false } },
  })
  query.setQueryData(postingKeys.posting(posting.recruitmentId), current)
  const router = createMemoryRouter(
    [
      { path: '/hr/recruitments/:recruitmentId/posting/publish', element: <PostingPublishPage /> },
      { path: '/hr/recruitments/:recruitmentId/posting/status', element: <p>게시 현황</p> },
    ],
    { initialEntries: [`/hr/recruitments/${posting.recruitmentId}/posting/publish`] },
  )
  render(
    <QueryClientProvider client={query}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return { sent }
}

describe('접수 기간', () => {
  it('지금보다 앞선 날짜는 달력에서 고를 수 없다', () => {
    publishPage()
    fireEvent.click(screen.getByRole('button', { name: '접수 시작' }))
    expect(screen.getByRole('button', { name: '11월 3일' })).toBeDisabled()
    expect(screen.getByRole('button', { name: '11월 4일' })).toBeEnabled()
  })

  it('달력에서 고른 날짜는 [확인]을 눌러야 들어간다', () => {
    publishPage()
    const close = screen.getByRole('button', { name: '접수 마감' })
    expect(close).toHaveTextContent('2026. 11. 18. 23:59')
    fireEvent.click(close)
    fireEvent.click(screen.getByRole('button', { name: '11월 20일' }))
    expect(close).toHaveTextContent('2026. 11. 18. 23:59')
    fireEvent.click(screen.getByRole('button', { name: '확인' }))
    expect(close).toHaveTextContent('2026. 11. 20. 23:59')
  })

  it('페이지를 연 사이 마감이 지났으면 게시 확인 창을 열지 않는다', () => {
    publishPage()
    vi.setSystemTime(new Date(2026, 10, 19, 9, 0))
    fireEvent.click(screen.getByRole('button', { name: '글 공고 게시' }))
    expect(screen.queryByRole('button', { name: '게시' })).not.toBeInTheDocument()
  })

  it('이미 지난 시작 시간은 게시한 때로 보낸다', async () => {
    const { sent } = publishPage()
    // 시작(11:00)을 정해 둔 채 11:30에 게시한다
    const later = new Date(2026, 10, 4, 11, 30)
    vi.setSystemTime(later)
    fireEvent.click(screen.getByRole('button', { name: '글 공고 게시' }))
    fireEvent.click(screen.getByRole('button', { name: '게시' }))
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]).toEqual({
      openAt: later.toISOString(),
      closeAt: new Date(2026, 10, 18, 23, 59).toISOString(),
    })
  })
})

describe('게시 확인 창의 서류 평가 기준', () => {
  it('고정될 비중과 중요도를 보여 주고, 게시하면 바꿀 수 없다고 알린다', () => {
    publishPage({
      ...posting,
      required: { qualifications: ['마케팅 기초 지식'], preferred: ['콘텐츠 제작'] },
      evaluation: {
        ...posting.evaluation!,
        preferred: { high: ['콘텐츠 제작'], low: ['영어 회화'] },
      },
    })
    fireEvent.click(screen.getByRole('button', { name: '글 공고 게시' }))

    // 우대사항의 높음은 필수 표시로도 저장되지만 거르는 조건이 아니라 필수로 세지 않는다
    expect(screen.getByText(/서류 필수 조건 1개/)).toBeInTheDocument()
    expect(screen.getByText('자격요건 높음, 우대사항 낮음, 인재상 보통')).toBeInTheDocument()
    expect(screen.getByText('높음: 콘텐츠 제작')).toBeInTheDocument()
    expect(screen.getByText('낮음: 영어 회화')).toBeInTheDocument()
    expect(screen.getByText(/게시하면 비중과 중요도를 바꿀 수 없어요/)).toBeInTheDocument()
  })
})
