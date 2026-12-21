import { LifeBuoy } from 'lucide-react'
import { useState } from 'react'

import { Button } from '@/components/ui/button'
import { ADMIN_REQUEST_LABEL, requestAdmin } from '@/lib/admin-request'

/**
 * AI 서버 · 서버 오류 안내 아래에 붙이는 [관리자에게 확인 요청] 버튼 (QA CM-08).
 * AI 분석 실패 · 리포트 실패 · 안내 초안 실패처럼 AI 작업이 실패한 자리에도 붙인다.
 * message는 버튼 옆에 보인 오류 문구다. 요청과 함께 저장한다. 보내는 동안은 다시 누를 수 없다.
 */
export function AdminRequestButton({ message }: { message?: string }) {
  const [sending, setSending] = useState(false)

  async function send() {
    setSending(true)
    try {
      await requestAdmin({ message })
    } finally {
      setSending(false)
    }
  }

  return (
    <Button
      type="button"
      variant="outline"
      size="sm"
      disabled={sending}
      onClick={() => void send()}
    >
      <LifeBuoy />
      {ADMIN_REQUEST_LABEL}
    </Button>
  )
}
