import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { toast } from 'sonner'
import { afterEach, expect, it, vi } from 'vitest'

import { AdminRequestButton } from '@/components/AdminRequestButton'
import { resetCsrf } from '@/lib/api/client'

vi.mock('sonner', () => ({ toast: { error: vi.fn(), success: vi.fn() } }))

afterEach(() => {
  vi.clearAllMocks()
  vi.unstubAllGlobals()
  resetCsrf()
})

it('보내는 동안은 다시 누를 수 없고, 저장이 끝나면 보냈다고 알린다', async () => {
  const bodies: unknown[] = []
  let finish: (response: Response) => void = () => {}
  vi.stubGlobal('fetch', async (input: Request | string) => {
    if (typeof input === 'string') {
      return Response.json({ token: 'token', headerName: 'X-CSRF-TOKEN' })
    }
    bodies.push(await input.json())
    return new Promise<Response>((resolve) => {
      finish = resolve
    })
  })
  render(<AdminRequestButton message="AI 분석에 실패했어요." />)
  const button = screen.getByRole('button', { name: '관리자에게 확인 요청' })

  fireEvent.click(button)
  await waitFor(() => expect(bodies).toHaveLength(1))
  expect(button).toBeDisabled()
  fireEvent.click(button)
  expect(bodies).toHaveLength(1)
  expect(toast.success).not.toHaveBeenCalled()

  finish(new Response(null, { status: 204 }))

  await waitFor(() => expect(button).toBeEnabled())
  expect(bodies).toEqual([{ page: '/', errorCode: null, message: 'AI 분석에 실패했어요.' }])
  expect(toast.success).toHaveBeenCalledWith('관리자에게 확인 요청을 보냈어요.')
})
