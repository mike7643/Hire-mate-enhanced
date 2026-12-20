import { QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { createQueryClient } from '@/app/query-client'

import { StageClosePage } from './StageClosePage'

const overview = {
  stageId: 's1',
  name: '서류 전형',
  type: 'DOCUMENT',
  status: 'CONFIRMED',
  last: false,
  recruitmentId: 'r1',
  recruitmentTitle: '결제 백엔드 개발자',
  recruitmentStatus: 'IN_PROGRESS',
  postingId: 'p1',
  applicantCount: 3,
  steps: [
    {
      stageId: 's1',
      name: '서류 전형',
      type: 'DOCUMENT',
      status: 'CONFIRMED',
      count: 3,
      icon: null,
    },
    {
      stageId: 's2',
      name: '1차 면접',
      type: 'INTERVIEW',
      status: 'PENDING',
      count: null,
      icon: null,
    },
  ],
  counts: { pending: 0, pass: 2, fail: 1, total: 3 },
  hasScores: false,
  confirmedAt: '2026-12-20T03:00:00Z',
  confirmedByName: '김담당',
  undecidedAtConfirm: 1,
  areas: null,
}

function notice(group: 'PASS' | 'FAIL', status: string) {
  return {
    noticeId: `n-${group}`,
    stageId: 's1',
    group,
    templateType: group === 'PASS' ? 'NEXT_STAGE' : 'REJECT',
    label: group === 'PASS' ? '합격 안내' : '불합격 안내',
    subject: '결과 안내',
    greeting: '',
    content: '내용',
    guide: '',
    guideMissing: [],
    onboarding: { startDate: '', place: '', documents: '', preparation: '', note: '' },
    applicationNoLine: null,
    interviewTimeHint: false,
    closing: '',
    requiredText: '',
    recipientCount: group === 'PASS' ? 2 : 1,
    status,
    sentCount: status === 'SENT' ? 1 : 0,
    failedCount: 0,
    sentAt: null,
  }
}

function mockServer(notices: unknown[]) {
  const fetch = vi.fn((input: Request | string) => {
    const url = typeof input === 'string' ? input : input.url
    const method = typeof input === 'string' ? 'GET' : input.method
    const path = new URL(url, 'http://localhost').pathname
    if (path === '/api/auth/csrf')
      return Promise.resolve(Response.json({ token: 't', headerName: 'X-CSRF-TOKEN' }))
    if (method === 'GET' && path === '/api/stages/s1')
      return Promise.resolve(Response.json(overview))
    if (method === 'GET' && path === '/api/stages/s1/notices')
      return Promise.resolve(Response.json(notices))
    if (method === 'GET' && path === '/api/stages/s1/interview-scheduling')
      return Promise.resolve(Response.json({ status: 'READY' }))
    if (method === 'DELETE' && path === '/api/stages/s1/confirm')
      return Promise.resolve(new Response(null, { status: 204 }))
    if (method === 'GET') return Promise.resolve(Response.json([]))
    return Promise.resolve(Response.json({ code: 'NOT_FOUND' }, { status: 404 }))
  })
  vi.stubGlobal('fetch', fetch)
  return fetch
}

function open() {
  const router = createMemoryRouter(
    [
      {
        path: '/hr/recruitments/:recruitmentId/stages/:stageId/close',
        element: <StageClosePage />,
      },
      { path: '/hr/recruitments/:recruitmentId/stages/:stageId', element: <p>전형 화면</p> },
    ],
    { initialEntries: ['/hr/recruitments/r1/stages/s1/close'] },
  )
  render(
    <QueryClientProvider client={createQueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
}

describe('StageClosePage 결과 확정 취소', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('안내를 보내기 전이면 확인을 받고 확정을 취소한 뒤 전형 화면으로 돌아간다', async () => {
    const fetch = mockServer([notice('PASS', 'DRAFT'), notice('FAIL', 'DRAFT')])
    open()

    fireEvent.click(await screen.findByRole('button', { name: '확정 취소' }))
    expect(await screen.findByText('결과 확정을 취소할까요?')).toBeInTheDocument()
    expect(screen.getByText(/미결정 1명은 다시 미결정이 돼요/)).toBeInTheDocument()
    const deleted = () =>
      fetch.mock.calls.some(
        ([input]) =>
          typeof input !== 'string' &&
          input.method === 'DELETE' &&
          input.url.endsWith('/api/stages/s1/confirm'),
      )
    expect(deleted()).toBe(false)

    fireEvent.click(screen.getAllByRole('button', { name: '확정 취소' }).at(-1)!)

    expect(await screen.findByText('전형 화면')).toBeInTheDocument()
    expect(deleted()).toBe(true)
  })

  it('안내를 하나라도 보냈으면 취소 버튼 대신 취소할 수 없다고 알린다', async () => {
    mockServer([notice('PASS', 'DRAFT'), notice('FAIL', 'SENT')])
    open()

    expect(
      await screen.findByText('안내를 보낸 뒤에는 확정을 취소할 수 없어요.'),
    ).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByRole('button', { name: '확정 취소' })).toBeNull())
  })
})
