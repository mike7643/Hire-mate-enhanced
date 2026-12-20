import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'

import { HrAccounts } from '@/features/company/HrAccounts'
import { resetCsrf } from '@/lib/api/client'

afterEach(() => {
  vi.unstubAllGlobals()
  resetCsrf()
})

it('담당자 목록에서 나를 표시하고, 새 담당자 계정을 만들면 목록에 더한다', async () => {
  const members = [
    {
      memberId: 'm-1',
      name: '김팀장',
      email: 'kim@example.com',
      createdAt: '2026-12-01T00:00:00Z',
    },
  ]
  const sent: unknown[] = []
  vi.stubGlobal('fetch', async (input: Request | string) => {
    const url = typeof input === 'string' ? input : input.url
    if (url.endsWith('/csrf')) return Response.json({ token: 'test', headerName: 'X-CSRF-TOKEN' })
    if (url.endsWith('/api/auth/me'))
      return Response.json({ memberId: 'm-1', companyId: 'c-1', name: '김팀장', role: 'HR' })
    if (url.endsWith('/hr-members') && input instanceof Request && input.method === 'POST') {
      const body = (await input.json()) as { name: string; email: string }
      sent.push(body)
      const created = { memberId: 'm-2', ...body, createdAt: '2026-12-20T00:00:00Z' }
      members.push(created)
      return Response.json(created, { status: 201 })
    }
    if (url.endsWith('/hr-members')) return Response.json(members)
    return Response.json({ code: 'NOT_FOUND' }, { status: 404 })
  })
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <HrAccounts />
    </QueryClientProvider>,
  )
  expect(await screen.findByText('김팀장')).toBeInTheDocument()
  expect(await screen.findByText('나')).toBeInTheDocument()

  fireEvent.change(screen.getByLabelText('이름'), { target: { value: '이대리' } })
  fireEvent.change(screen.getByLabelText('이메일'), { target: { value: 'lee@example.com' } })
  fireEvent.change(screen.getByLabelText('처음 비밀번호 (12자 이상)'), {
    target: { value: 'short' },
  })
  fireEvent.click(screen.getByRole('button', { name: '계정 만들기' }))
  expect(await screen.findByText('비밀번호는 12자 이상이에요.')).toBeInTheDocument()
  expect(sent).toHaveLength(0)

  fireEvent.change(screen.getByLabelText('처음 비밀번호 (12자 이상)'), {
    target: { value: 'test-password-2026' },
  })
  fireEvent.click(screen.getByRole('button', { name: '계정 만들기' }))
  await waitFor(() => expect(sent).toHaveLength(1))
  expect(sent[0]).toMatchObject({ name: '이대리', email: 'lee@example.com' })
  expect(await screen.findByText('이대리')).toBeInTheDocument()
})
