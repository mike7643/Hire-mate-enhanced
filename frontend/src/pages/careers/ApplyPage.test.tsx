import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { DEFAULT_APPLICATION_FORM } from '@/features/posting/applicationForm'
import type { PublicPosting } from '@/features/posting/api'
import { initialPoster } from '@/features/posting/poster-design'
import { ApplyPage } from '@/pages/careers/ApplyPage'

function posting(applicationForm: PublicPosting['applicationForm']): PublicPosting {
  return {
    postingId: 'posting-1',
    companyName: '테스트 기업',
    content: {
      title: '백엔드 개발자',
      jobCategory: '개발',
      career: '신입',
      employmentType: '정규직',
      location: '서울',
      intro: '',
      duties: ['결제 API 개발'],
      qualifications: [],
      preferred: [],
      benefits: [],
      roles: [],
      headcount: 1,
      position: '',
      education: '',
      workHours: '',
      salary: '',
      blind: false,
    },
    notices: [],
    stages: [],
    documents: [],
    openAt: '2026-11-01T00:00:00Z',
    closeAt: '2026-12-01T00:00:00Z',
    state: 'OPEN',
    poster: initialPoster(),
    companyAddress: '',
    applicationForm,
  }
}

function renderPage(data: PublicPosting) {
  const current = { posting: data }
  vi.stubGlobal('fetch', (input: Request | string) => {
    const url = typeof input === 'string' ? input : input.url
    if (url.endsWith('/csrf')) {
      return Promise.resolve(Response.json({ token: 'test', headerName: 'X-CSRF-TOKEN' }))
    }
    if (url.endsWith('/intake/turn')) {
      const done = { reply: '안녕하세요', ops: [], question: null, remaining: 0, resolved: [] }
      return Promise.resolve(
        new Response(`event: done\ndata: ${JSON.stringify(done)}\n\n`, {
          headers: { 'Content-Type': 'text/event-stream' },
        }),
      )
    }
    return Promise.resolve(Response.json(current.posting))
  })
  const client = new QueryClient()
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/careers/posting-1/apply']}>
        <Routes>
          <Route path="/careers/:postingId/apply" element={<ApplyPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  /** 공고를 바꿔 다시 불러온다 */
  return async (next: PublicPosting) => {
    current.posting = next
    await act(() => client.refetchQueries())
    // 쿼리 알림은 다음 틱에 화면으로 간다
    await act(() => new Promise((resolve) => setTimeout(resolve, 0)))
  }
}

beforeEach(() => {
  Element.prototype.scrollIntoView = vi.fn()
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  )
})
afterEach(() => vi.unstubAllGlobals())

describe('지원서 화면', () => {
  it('지원서 구성이 없는 공고는 PDF 지원서를 받는다', async () => {
    renderPage(posting(null))

    expect(await screen.findByLabelText('자기소개서 파일')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '경력 추가' })).not.toBeInTheDocument()
  })

  it('지원서 구성이 있는 공고는 공통 칸 지원서를 받는다', async () => {
    renderPage(posting(DEFAULT_APPLICATION_FORM))

    expect(await screen.findByRole('button', { name: '다음' })).toBeInTheDocument()
    expect(screen.getByRole('list', { name: '단계' })).toBeInTheDocument()
    expect(screen.queryByLabelText('자기소개서 파일')).not.toBeInTheDocument()
  })

  it('지원서 작성을 시작한 뒤 공고가 마감돼도 지원서를 그대로 둔다', async () => {
    const open = posting(DEFAULT_APPLICATION_FORM)
    const reload = renderPage(open)
    fireEvent.change(await screen.findByLabelText('이름'), { target: { value: '정유민' } })
    fireEvent.change(screen.getByLabelText('이메일'), { target: { value: 'a@example.com' } })
    fireEvent.change(screen.getByLabelText('연락처'), { target: { value: '010-0000-0000' } })
    fireEvent.change(screen.getByLabelText('비밀번호'), { target: { value: 'secret-pass' } })
    fireEvent.change(screen.getByLabelText('비밀번호 확인'), { target: { value: 'secret-pass' } })
    fireEvent.click(screen.getByRole('checkbox', { name: '개인정보 수집·이용에 동의합니다.' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'AI 활용 안내를 확인했습니다.' }))
    fireEvent.click(screen.getByRole('button', { name: '다음' }))
    expect(await screen.findByText('안녕하세요')).toBeInTheDocument()

    await reload({ ...open, state: 'CLOSED' })
    expect(screen.queryByText('지금은 지원 접수 기간이 아니에요.')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: '제출하기' })).toBeInTheDocument()
  })

  it('지원서 작성을 시작하기 전에 마감되면 접수 기간이 아니라고 알린다', async () => {
    const open = posting(DEFAULT_APPLICATION_FORM)
    const reload = renderPage(open)
    await screen.findByRole('button', { name: '다음' })

    await reload({ ...open, state: 'CLOSED' })
    expect(screen.getByText('지금은 지원 접수 기간이 아니에요.')).toBeInTheDocument()
  })
})
