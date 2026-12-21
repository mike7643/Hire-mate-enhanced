import { toast, type Action } from 'sonner'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ADMIN_REQUEST_LABEL, requestAdmin, toastAiError } from '@/lib/admin-request'
import { ApiError, resetCsrf } from '@/lib/api/client'

vi.mock('sonner', () => ({ toast: { error: vi.fn(), success: vi.fn() } }))

const SENT = '관리자에게 확인 요청을 보냈어요.'
const NOT_SENT = '관리자에게 확인 요청을 보내지 못했어요. 잠시 후 다시 시도해 주세요.'

/** 서버 대신 받는다. CSRF 토큰은 내주고, 그 밖의 요청은 모은 뒤 respond의 응답을 돌려준다 */
function server(respond: () => Response = () => new Response(null, { status: 204 })) {
  const requests: { path: string; body: unknown }[] = []
  vi.stubGlobal('fetch', async (input: Request | string) => {
    if (typeof input === 'string') {
      return Response.json({ token: 'token', headerName: 'X-CSRF-TOKEN' })
    }
    requests.push({ path: new URL(input.url).pathname, body: await input.json() })
    return respond()
  })
  return requests
}

afterEach(() => {
  vi.clearAllMocks()
  vi.unstubAllGlobals()
  resetCsrf()
  window.history.replaceState(null, '', '/')
})

describe('AI 오류 토스트', () => {
  it('AI 서버 오류면 토스트에 [관리자에게 확인 요청]을 붙이고, 닫을 때까지 둔다', () => {
    toastAiError(new ApiError(502, 'AI_UNAVAILABLE', ''))

    const [shown, options] = vi.mocked(toast.error).mock.calls[0]
    expect(shown).toContain('관리자')
    expect(options).toMatchObject({
      action: { label: ADMIN_REQUEST_LABEL },
      duration: Infinity,
      closeButton: true,
    })
  })

  it('토스트의 버튼을 누르면 오류 코드와 화면에 보인 문구를 함께 보낸다', async () => {
    const requests = server()
    window.history.replaceState(null, '', '/hr/recruitments/r1/report')
    toastAiError(new ApiError(502, 'AI_UNAVAILABLE', ''))
    const [shown, options] = vi.mocked(toast.error).mock.calls[0]

    ;(options?.action as Action).onClick({} as Parameters<Action['onClick']>[0])

    await vi.waitFor(() => expect(toast.success).toHaveBeenCalledWith(SENT))
    expect(requests).toEqual([
      {
        path: '/api/companies/me/admin-requests',
        body: { page: '/hr/recruitments/r1/report', errorCode: 'AI_UNAVAILABLE', message: shown },
      },
    ])
  })

  it('입력 오류처럼 관리자가 필요 없는 오류는 문구만 보인다', () => {
    toastAiError(new ApiError(409, 'POSTING_NOT_OPEN', ''))

    expect(toast.error).toHaveBeenCalledWith(expect.stringContaining('접수 기간'))
  })
})

describe('관리자 확인 요청', () => {
  it('누른 화면 경로와 오류를 서버에 저장한 뒤에 보냈다고 알린다', async () => {
    const requests = server()
    window.history.replaceState(null, '', '/hr/recruitments/r1/stages/s1?tab=chat')

    await requestAdmin({ message: 'AI 분석에 실패했어요.' })

    // 쿼리 문자열은 보내지 않는다. 오류 없이 누른 자리는 코드가 비어 있다
    expect(requests).toEqual([
      {
        path: '/api/companies/me/admin-requests',
        body: {
          page: '/hr/recruitments/r1/stages/s1',
          errorCode: null,
          message: 'AI 분석에 실패했어요.',
        },
      },
    ])
    expect(toast.success).toHaveBeenCalledWith(SENT)
    expect(toast.error).not.toHaveBeenCalled()
  })

  it('면접관 모드에서는 면접관에게 열린 경로로 보낸다', async () => {
    const requests = server()
    window.history.replaceState(null, '', '/interviewer/stages/s1')

    await requestAdmin()

    expect(requests).toEqual([
      {
        path: '/api/interviewer/admin-requests',
        body: { page: '/interviewer/stages/s1', errorCode: null, message: null },
      },
    ])
    expect(toast.success).toHaveBeenCalledWith(SENT)
  })

  it('서버가 저장하지 못하면 보냈다고 하지 않고 보내지 못했다고 알린다', async () => {
    server(() =>
      Response.json({ code: 'INTERNAL_ERROR' }, { status: 500, statusText: 'Server Error' }),
    )

    await requestAdmin({ code: 'INTERNAL_ERROR' })

    expect(toast.success).not.toHaveBeenCalled()
    expect(toast.error).toHaveBeenCalledWith(NOT_SENT)
  })

  it('서버에 닿지 못해도 보내지 못했다고 알린다', async () => {
    vi.stubGlobal('fetch', () => Promise.reject(new TypeError('Failed to fetch')))

    await requestAdmin({ code: 'UNKNOWN' })

    expect(toast.success).not.toHaveBeenCalled()
    expect(toast.error).toHaveBeenCalledWith(NOT_SENT)
  })

  it('서버 상한보다 긴 글은 잘라서 보낸다', async () => {
    const requests = server()

    await requestAdmin({ code: 'E'.repeat(60), message: '가'.repeat(600) })

    expect(requests[0].body).toMatchObject({ errorCode: 'E'.repeat(50), message: '가'.repeat(500) })
    expect(toast.success).toHaveBeenCalledWith(SENT)
  })
})
