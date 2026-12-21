import { toast } from 'sonner'

import { api, ApiError, errorMessage, needsAdmin, unwrap } from '@/lib/api/client'

/** [관리자에게 확인 요청] 버튼 글자. 오류 안내 아래 버튼과 오류 토스트의 버튼이 같다 */
export const ADMIN_REQUEST_LABEL = '관리자에게 확인 요청'

/** 무슨 오류 때문에 눌렀는지. 화면에 보인 오류 문구와, 오류를 알 때는 그 코드 */
export type AdminRequestCause = { code?: string; message?: string }

// 서버가 받는 글 길이 상한 (backend AdminRequestService). 넘으면 요청이 거절되므로 잘라서 보낸다
const PAGE_MAX = 300
const CODE_MAX = 50
const MESSAGE_MAX = 500

/**
 * 관리자에게 확인을 요청한다 (QA CM-08, CM-11). 누른 화면 경로와 오류를 서버에 저장하고, 저장했을 때만 보냈다고 알린다.
 * 서버 오류 때문에 뜨는 버튼이라 이 요청도 실패할 수 있다. 그때는 보내지 못했다고 알린다.
 * 화면 경로는 쿼리 문자열을 빼고 보낸다. 면접관 모드(/interviewer)는 면접관에게 열린 경로로 보낸다.
 */
export async function requestAdmin(cause: AdminRequestCause = {}) {
  const { pathname } = window.location
  const body = {
    page: pathname.slice(0, PAGE_MAX),
    errorCode: cause.code?.slice(0, CODE_MAX) ?? null,
    message: cause.message?.slice(0, MESSAGE_MAX) ?? null,
  }
  try {
    await unwrap(
      /^\/interviewer(\/|$)/.test(pathname)
        ? api.POST('/api/interviewer/admin-requests', { body })
        : api.POST('/api/companies/me/admin-requests', { body }),
    )
    toast.success('관리자에게 확인 요청을 보냈어요.')
  } catch {
    toast.error('관리자에게 확인 요청을 보내지 못했어요. 잠시 후 다시 시도해 주세요.')
  }
}

/**
 * AI 기능의 요청이 실패했을 때 띄우는 오류 토스트. AI 서버 · 서버 오류면 토스트에 [관리자에게 확인 요청]을 붙인다.
 * 버튼을 누르기 전에 사라지지 않게 이 토스트는 자동으로 닫지 않고, × 로 닫을 때까지 둔다.
 * 버튼을 누르면 토스트가 닫혀서 보내는 동안 다시 누를 수 없다.
 * 그 밖의 오류(입력 잘못, 권한 등)는 문구만 보이고 다른 토스트처럼 금방 사라진다.
 */
export function toastAiError(error: unknown) {
  const message = errorMessage(error)
  if (needsAdmin(error)) {
    const code = error instanceof ApiError ? error.code : undefined
    toast.error(message, {
      action: {
        label: ADMIN_REQUEST_LABEL,
        onClick: () => void requestAdmin({ code, message }),
      },
      duration: Infinity,
      closeButton: true,
    })
  } else {
    toast.error(message)
  }
}
