import { render, screen } from '@testing-library/react'
import { useRef } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { useAutoHeight } from '@/lib/use-auto-height'

function Input({ value }: { value: string }) {
  const ref = useRef<HTMLTextAreaElement>(null)
  useAutoHeight(ref, value)
  return <textarea ref={ref} value={value} readOnly />
}

const contentHeight = (height: number) =>
  vi.spyOn(HTMLElement.prototype, 'scrollHeight', 'get').mockReturnValue(height)

afterEach(() => vi.restoreAllMocks())

describe('useAutoHeight', () => {
  it('글 높이에 맞추고 최대 높이에서 멈춘다', () => {
    contentHeight(48)
    const { rerender } = render(<Input value="두 줄" />)
    expect(screen.getByRole('textbox')).toHaveStyle({ height: '48px' })

    contentHeight(400)
    rerender(<Input value="긴 글" />)
    expect(screen.getByRole('textbox')).toHaveStyle({ height: '160px' })
  })

  it('숨겨져 높이를 잴 수 없으면 0으로 굳히지 않는다', () => {
    contentHeight(0)
    render(<Input value="" />)
    expect(screen.getByRole('textbox').style.height).toBe('auto')
  })
})
