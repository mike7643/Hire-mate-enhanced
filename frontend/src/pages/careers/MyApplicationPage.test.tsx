import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { MyApplication } from '@/features/apply/api'
import { DEFAULT_APPLICATION_FORM } from '@/features/posting/applicationForm'
import type { PublicPosting } from '@/features/posting/api'
import { initialPoster } from '@/features/posting/poster-design'
import { MyApplicationPage } from '@/pages/careers/MyApplicationPage'

const posting: PublicPosting = {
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
  closeAt: '2026-12-31T00:00:00Z',
  state: 'OPEN',
  poster: initialPoster(),
  companyAddress: '',
  applicationForm: DEFAULT_APPLICATION_FORM,
}

function application(overrides: Partial<MyApplication> = {}): MyApplication {
  return {
    applicationNo: 7,
    name: '정유민',
    email: 'mine@example.com',
    phone: '010-0000-0000',
    submittedAt: '2026-12-01T00:00:00Z',
    revisedAt: null,
    content: {
      careers: [
        {
          company: '한빛정보시스템',
          role: '백엔드 개발',
          start: '2021.03',
          end: null,
          lines: ['주문 · 결제 서버 개발'],
          source: { kind: 'RESUME', pages: [1] },
        },
      ],
      projects: [],
      education: [],
      activities: [
        {
          name: '가상 백엔드 과정',
          where: '가상 교육원',
          start: '2025.01',
          end: '2025.06',
          lines: ['주문 API 개발'],
          source: null,
        },
      ],
      certificates: [],
      languages: [{ name: 'TOEIC', score: '900', date: '2025.03', source: null }],
      answers: [
        { questionId: 'q1', question: '지원 동기와 입사 후 하고 싶은 일', text: '결제를 좋아해요' },
        { questionId: 'q2', question: '가장 어려웠던 문제와 해결 과정', text: '장애 대응' },
      ],
    },
    files: [{ type: 'RESUME', fileName: '이력서.pdf' }],
    closeAt: '2026-12-31T00:00:00Z',
    editable: true,
    lock: null,
    ...overrides,
  }
}

type Sent = { method: string; url: string; body: unknown }

function renderPage(server: {
  mine: MyApplication | null
  password?: string
  results?: unknown[]
}) {
  const sent: Sent[] = []
  vi.stubGlobal('fetch', async (request: Request | string) => {
    const input =
      typeof request === 'string' ? new Request(new URL(request, 'http://localhost')) : request
    const url = input.url
    const body: unknown =
      input.method === 'POST' && /\/applications\/(lookup|mine)$/.test(url)
        ? (input.headers.get('Content-Type') ?? '').includes('json')
          ? ((await input.json()) as unknown)
          : await input.formData()
        : null
    sent.push({ method: input.method, url, body })
    const problem = (status: number, code: string) =>
      Response.json({ code }, { status, headers: { 'Content-Type': 'application/problem+json' } })
    if (url.endsWith('/csrf')) return Response.json({ token: 'test', headerName: 'X-CSRF-TOKEN' })
    if (url.endsWith('/intake/turn')) {
      const done = { reply: '안녕하세요', ops: [], question: null, remaining: 0, resolved: [] }
      return new Response(`event: done\ndata: ${JSON.stringify(done)}\n\n`, {
        headers: { 'Content-Type': 'text/event-stream' },
      })
    }
    if (url.endsWith('/mine/results')) {
      if (!server.mine) return problem(401, 'APPLICANT_SIGN_IN_REQUIRED')
      return Response.json(server.results ?? [])
    }
    if (url.endsWith('/applications/lookup')) {
      const { password } = body as { password: string }
      if (password !== server.password) return problem(401, 'INVALID_CREDENTIALS')
      server.mine = application()
      return Response.json(server.mine)
    }
    if (url.endsWith('/applications/mine')) {
      if (!server.mine) return problem(401, 'APPLICANT_SIGN_IN_REQUIRED')
      if (input.method === 'POST') {
        server.mine = { ...server.mine, revisedAt: '2026-12-08T00:00:00Z' }
      }
      return Response.json(server.mine)
    }
    return Response.json(posting)
  })
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={['/careers/posting-1/application']}>
        <Routes>
          <Route path="/careers/:postingId/application" element={<MyApplicationPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return sent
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

describe('제출한 지원서 화면', () => {
  it('이메일과 비밀번호가 맞지 않으면 같은 안내를 보이고, 맞으면 낸 지원서를 보인다', async () => {
    renderPage({ mine: null, password: 'secret-pass' })

    fireEvent.change(await screen.findByLabelText('이메일'), {
      target: { value: 'mine@example.com' },
    })
    fireEvent.change(screen.getByLabelText('비밀번호'), { target: { value: 'wrong-pass' } })
    fireEvent.click(screen.getByRole('button', { name: '지원서 열기' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('이메일이나 비밀번호가 맞지 않아요.')

    fireEvent.change(screen.getByLabelText('비밀번호'), { target: { value: 'secret-pass' } })
    fireEvent.click(screen.getByRole('button', { name: '지원서 열기' }))
    expect(await screen.findByRole('heading', { name: '제출한 지원서' })).toBeInTheDocument()
    expect(screen.getByText(/지원번호 7번/)).toBeInTheDocument()
    expect(screen.getByText(/한빛정보시스템/)).toBeInTheDocument()
    expect(screen.getByText('교육, 활동')).toBeInTheDocument()
    expect(screen.getByText(/가상 백엔드 과정/)).toBeInTheDocument()
    expect(screen.getByText('주문 API 개발')).toBeInTheDocument()
    expect(screen.getByText('어학')).toBeInTheDocument()
    expect(screen.getByText(/TOEIC.*900.*2025\.03/)).toBeInTheDocument()
    expect(screen.getByText('이력서: 이력서.pdf')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '고치기' })).toBeInTheDocument()
  })

  it('고치기를 누르면 낸 값이 채워진 지원서를 열고, 고친 칸과 남긴 원본의 출처를 보낸다', async () => {
    const sent = renderPage({ mine: application() })

    fireEvent.click(await screen.findByRole('button', { name: '고치기' }))
    const company = await screen.findByLabelText('경력 1 회사')
    expect(company).toHaveValue('한빛정보시스템')
    expect(screen.getByText('제출한 이력서: 이력서.pdf')).toBeInTheDocument()
    expect(screen.getByLabelText('비밀번호')).not.toBeVisible()

    fireEvent.change(company, { target: { value: '새빛소프트' } })
    fireEvent.click(screen.getByRole('button', { name: '고친 내용 제출' }))

    expect(await screen.findByText('고친 지원서를 냈어요.')).toBeInTheDocument()
    const revision = sent.find(
      (request) => request.method === 'POST' && request.url.endsWith('/applications/mine'),
    )
    const content = JSON.parse((revision?.body as FormData).get('content') as string) as {
      careers: { company: string; end: string | null; source: unknown }[]
      answers: { questionId: string; text: string }[]
    }
    expect(content.careers[0]).toMatchObject({
      company: '새빛소프트',
      end: null,
      source: { kind: 'RESUME', pages: [1] },
    })
    expect(content.answers).toEqual([
      { questionId: 'q1', text: '결제를 좋아해요' },
      { questionId: 'q2', text: '장애 대응' },
    ])
    expect((revision?.body as FormData).get('resume')).toBeNull()
  })

  it('안내한 전형 결과를 보이고, 안내한 결과가 없으면 없다고 알린다', async () => {
    renderPage({ mine: application() })
    expect(await screen.findByText(/아직 안내한 결과가 없어요/)).toBeInTheDocument()
  })

  it('안내한 전형의 합격, 불합격과 최종 합격을 전형 이름과 함께 보인다', async () => {
    renderPage({
      mine: application(),
      results: [
        {
          stageSeq: 1,
          stageName: '서류 전형',
          result: 'PASS',
          finalPass: false,
          announcedAt: '2026-12-10T00:00:00Z',
        },
        {
          stageSeq: 2,
          stageName: '1차 면접',
          result: 'PASS',
          finalPass: true,
          announcedAt: '2026-12-15T00:00:00Z',
        },
      ],
    })
    expect(await screen.findByText('서류 전형')).toBeInTheDocument()
    expect(screen.getByText('합격')).toBeInTheDocument()
    expect(screen.getByText('1차 면접')).toBeInTheDocument()
    expect(screen.getByText('최종 합격')).toBeInTheDocument()
  })

  it('마감한 지원서는 고칠 수 없다고 알리고 고치기를 보이지 않는다', async () => {
    renderPage({ mine: application({ editable: false, lock: 'CLOSED' }) })

    expect(await screen.findByText(/접수가 마감돼 더 고칠 수 없어요./)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '고치기' })).not.toBeInTheDocument()
  })

  it('닫으면 다시 이메일과 비밀번호를 묻는다', async () => {
    renderPage({ mine: application() })

    fireEvent.click(await screen.findByRole('button', { name: '닫기' }))
    await waitFor(() =>
      expect(screen.getByRole('button', { name: '지원서 열기' })).toBeInTheDocument(),
    )
  })
})
