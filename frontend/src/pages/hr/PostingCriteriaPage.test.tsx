import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'

import { criteriaKey, type CriteriaLine, type CriteriaView } from '@/features/posting/criteria'
import { resetCsrf } from '@/lib/api/client'
import { PostingCriteriaPage } from '@/pages/hr/PostingCriteriaPage'

const ID = 'recruitment-1'
const degree: CriteriaLine = {
  category: 'QUALIFICATION',
  text: '컴퓨터 관련 전공 학사 이상',
  required: true,
  drafted: true,
  criterionType: 'CONDITION',
  met: '학사 이상 졸업이 적혀 있다',
  partial: null,
  unmet: '졸업이 적혀 있지 않다',
  confirm: '재학 중은 미충족으로 봤어요.',
  blocked: false,
  confirmed: false,
}
const payment: CriteriaLine = {
  ...degree,
  category: 'PREFERENCE',
  text: '결제 연동 경험',
  required: false,
  criterionType: 'SINGLE',
  met: '결제 연동을 했다고 적혀 있다',
  unmet: '기록이 없다',
  confirm: '',
}
const empty: CriteriaLine = { ...payment, drafted: false, met: '', unmet: '' }

afterEach(() => {
  vi.unstubAllGlobals()
  resetCsrf()
})

function page(view: CriteriaView, draft?: () => Response) {
  const confirmed: unknown[] = []
  let drafts = 0
  vi.stubGlobal('fetch', async (input: Request | string) => {
    const url = typeof input === 'string' ? input : input.url
    if (url.endsWith('/csrf')) return Response.json({ token: 'test', headerName: 'X-CSRF-TOKEN' })
    if (input instanceof Request && input.method === 'POST' && url.endsWith('/criteria/draft')) {
      drafts += 1
      return draft ? draft() : Response.json(view)
    }
    if (input instanceof Request && input.method === 'PUT' && url.endsWith('/criteria')) {
      const body = (await input.json()) as { lines: { criterionType: string }[] }
      confirmed.push(body)
      return Response.json({
        ...view,
        confirmed: true,
        lines: view.lines.map((line, index) => ({
          ...line,
          ...body.lines[index],
          drafted: true,
          confirmed: true,
        })),
      })
    }
    return Response.json({ code: 'NOT_FOUND' }, { status: 404 })
  })
  const query = new QueryClient({
    defaultOptions: { queries: { staleTime: Infinity, retry: false } },
  })
  query.setQueryData(criteriaKey(ID), view)
  const router = createMemoryRouter(
    [
      {
        path: '/hr/recruitments/:recruitmentId/posting/criteria',
        element: <PostingCriteriaPage />,
      },
      { path: '/hr/recruitments/:recruitmentId/posting/:step', element: <p>다음 화면</p> },
    ],
    { initialEntries: [`/hr/recruitments/${ID}/posting/criteria`] },
  )
  render(
    <QueryClientProvider client={query}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return { confirmed, router, drafts: () => drafts }
}

it('초안을 보고 고쳐서 확인해야 다음 단계로 간다', async () => {
  const { confirmed, router } = page({ locked: false, confirmed: false, lines: [degree, payment] })
  const card = within(screen.getByRole('article', { name: degree.text }))
  expect(card.getByText('AI 초안')).toBeInTheDocument()
  expect(card.getByText(/재학 중은 미충족으로 봤어요/)).toBeInTheDocument()
  expect(card.getByRole('radio', { name: '있다/없다' })).toBeChecked()
  expect(screen.queryByRole('button', { name: '다음' })).not.toBeInTheDocument()

  // 일부 인정으로 바꾸면 부분 충족 칸을 써야 한다
  const second = within(screen.getByRole('article', { name: payment.text }))
  fireEvent.click(second.getByRole('radio', { name: '경험, 일부 인정' }))
  fireEvent.click(screen.getByRole('button', { name: '기준 확인' }))
  expect(confirmed).toHaveLength(0)
  expect(second.getByLabelText('부분 충족')).toHaveAttribute('aria-invalid', 'true')

  fireEvent.change(second.getByLabelText('부분 충족'), { target: { value: '테스트 결제만 했다' } })
  fireEvent.click(screen.getByRole('button', { name: '기준 확인' }))
  await waitFor(() => expect(confirmed).toHaveLength(1))
  expect(confirmed[0]).toEqual({
    lines: [
      {
        category: 'QUALIFICATION',
        text: degree.text,
        criterionType: 'CONDITION',
        met: degree.met,
        partial: null,
        unmet: degree.unmet,
      },
      {
        category: 'PREFERENCE',
        text: payment.text,
        criterionType: 'COMPOSITE',
        met: payment.met,
        partial: '테스트 결제만 했다',
        unmet: payment.unmet,
      },
    ],
  })
  fireEvent.click(await screen.findByRole('button', { name: '다음' }))
  await waitFor(() => expect(router.state.location.pathname).toMatch(/\/publish$/))
})

it('기준이 없는 줄이 있으면 들어올 때 한 번 초안을 받고, 실패하면 직접 쓰게 한다', async () => {
  const { drafts } = page({ locked: false, confirmed: false, lines: [degree, empty] }, () =>
    Response.json({ code: 'AI_UNAVAILABLE' }, { status: 502 }),
  )
  await waitFor(() => expect(drafts()).toBe(1))
  const card = within(screen.getByRole('article', { name: empty.text }))
  expect(await card.findByText('직접 써 주세요')).toBeInTheDocument()
  expect(card.getByLabelText('충족')).toHaveValue('')
  expect(screen.getByRole('button', { name: 'AI 초안 받기' })).toBeEnabled()
  expect(drafts()).toBe(1)
})

it('게시한 공고는 읽기만 하고, 확인한 기준이 없는 예전 공고는 그 사실을 알린다', () => {
  const { drafts } = page({ locked: true, confirmed: false, lines: [empty] })
  expect(screen.getByText(/평가 기준 확인이 생기기 전에 게시했어요/)).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: '기준 확인' })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'AI 초안 받기' })).not.toBeInTheDocument()
  expect(drafts()).toBe(0)
})

it('채용 판단에 쓰면 안 되는 조건인 줄은 기준 칸 없이 알린다', () => {
  page({
    locked: false,
    confirmed: false,
    lines: [{ ...degree, text: '30세 이하', blocked: true, met: '', unmet: '', confirm: '' }],
  })
  const card = within(screen.getByRole('article', { name: '30세 이하' }))
  expect(card.getByText(/채용 판단에 쓰면 안 되는 조건/)).toBeInTheDocument()
  expect(card.queryByLabelText('충족')).not.toBeInTheDocument()
})
