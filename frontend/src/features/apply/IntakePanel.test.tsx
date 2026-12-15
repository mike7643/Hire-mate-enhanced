import { fireEvent, render, screen, within } from '@testing-library/react'
import type { ComponentProps } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { IntakeEdit, IntakeQuestion } from '@/features/apply/intake'
import { IntakePanel } from '@/features/apply/IntakePanel'

const E1: IntakeEdit = {
  id: 'e1',
  place: '다온커머스 경력의 한 일',
  before: '써버를',
  after: '서버를',
  target: 'c1.l1',
}
const E2: IntakeEdit = {
  id: 'e2',
  place: '지원 동기',
  before: '하고싶습니다',
  after: '하고 싶습니다',
  target: 'answers.q1',
}
const E3: IntakeEdit = {
  id: 'e3',
  place: '지원 동기',
  before: '겅험',
  after: '경험',
  target: 'answers.q1',
}

function card(edits: IntakeEdit[]): IntakeQuestion {
  return {
    id: 'x1',
    text: '고칠 곳을 골라 주세요.',
    quote: null,
    options: [],
    free: true,
    multiple: false,
    targets: edits.map((edit) => edit.target),
    index: 0,
    total: 0,
    edits,
  }
}

let scrolls = 0

beforeEach(() => {
  scrolls = 0
  Element.prototype.scrollIntoView = () => {
    scrolls += 1
  }
})

function props(question: IntakeQuestion | null): ComponentProps<typeof IntakePanel> {
  return {
    messages: [{ role: 'ai', text: '오타를 찾았어요.' }],
    question,
    pending: false,
    steps: [],
    reading: null,
    examples: [],
    onSend: vi.fn(),
    onPick: vi.fn(),
    onFix: vi.fn(),
    onFixAll: vi.fn(),
    onDismiss: vi.fn(),
  }
}

function items() {
  return within(screen.getByRole('region', { name: '수정안' })).getAllByRole('listitem')
}

describe('수정안 카드', () => {
  it('줄마다 번호, 어디인지, 원래 글에서 고친 글을 보이고 화면 읽기에서도 구분한다', () => {
    render(<IntakePanel {...props(card([E1, E2]))} />)

    expect(screen.queryByRole('region', { name: '질문' })).not.toBeInTheDocument()
    expect(items()).toHaveLength(2)
    expect(items()[0]).toHaveTextContent('1번 수정안, 다온커머스 경력의 한 일')
    expect(items()[0]).toHaveTextContent('원래 글 써버를 고친 글 서버를')
    expect(within(items()[0]).getByText('써버를').tagName).toBe('DEL')
    expect(within(items()[0]).getByText('서버를').tagName).toBe('INS')
    expect(items()[1]).toHaveTextContent('2번 수정안, 지원 동기')
    expect(items()[1]).toHaveTextContent('원래 글 하고싶습니다 고친 글 하고 싶습니다')
  })

  it('[수정]은 그 번호를, [모두 수정]과 [그만 볼게요]는 각자의 동작을 부른다', () => {
    const given = props(card([E1, E2]))
    render(<IntakePanel {...given} />)

    fireEvent.click(screen.getByRole('button', { name: '2번 수정' }))
    fireEvent.click(screen.getByRole('button', { name: '모두 수정' }))
    fireEvent.click(screen.getByRole('button', { name: '그만 볼게요' }))

    expect(given.onFix).toHaveBeenCalledWith(2)
    expect(given.onFixAll).toHaveBeenCalledTimes(1)
    expect(given.onDismiss).toHaveBeenCalledTimes(1)
    expect(given.onPick).not.toHaveBeenCalled()
  })

  it('질문이 오면 대화 아래의 카드가 화면 밖에 남지 않게 입력창까지 스크롤한다', () => {
    const seen: (string | null)[] = []
    Element.prototype.scrollIntoView = function (this: Element) {
      seen.push(this.getAttribute('aria-label'))
    }
    const given = props(null)
    const { rerender } = render(<IntakePanel {...given} />)
    expect(seen).not.toContain('AI 확인 입력')

    rerender(<IntakePanel {...given} question={card([E1])} />)

    expect(seen.at(-1)).toBe('AI 확인 입력')
  })

  it('같은 ID의 카드가 항목만 줄어 다시 오면 남은 항목에 번호를 다시 매기고 아래로 스크롤한다', () => {
    const given = props(card([E1, E2, E3]))
    const { rerender } = render(<IntakePanel {...given} />)
    rerender(<IntakePanel {...given} pending />)
    const before = scrolls

    rerender(<IntakePanel {...given} question={card([E2, E3])} />)

    expect(items()).toHaveLength(2)
    expect(items()[0]).toHaveTextContent('1번 수정안, 지원 동기')
    expect(items()[0]).toHaveTextContent('원래 글 하고싶습니다')
    expect(items()[1]).toHaveTextContent('2번 수정안, 지원 동기')
    expect(items()[1]).toHaveTextContent('원래 글 겅험')
    expect(scrolls).toBeGreaterThan(before)
    fireEvent.click(screen.getByRole('button', { name: '1번 수정' }))
    expect(given.onFix).toHaveBeenCalledWith(1)
  })

  it('수정안이 많아도 입력창을 밀어내지 않게 카드 안의 목록만 스크롤한다', () => {
    const many = Array.from({ length: 10 }, (_, index) => ({
      ...E1,
      id: `e${index + 1}`,
      before: '아주 긴 글 '.repeat(30),
    }))
    render(<IntakePanel {...props(card(many))} />)

    const region = screen.getByRole('region', { name: '수정안' })
    expect(items()).toHaveLength(10)
    expect(region).toHaveClass('max-h-[55%]', 'min-h-0')
    expect(within(region).getByRole('list')).toHaveClass('overflow-y-auto', 'min-h-0')
    expect(screen.getByLabelText('AI 확인 입력')).toBeInTheDocument()
  })

  it('수정안이 없는 질문은 지금 질문 카드로 보인다', () => {
    const question = { ...card([]), options: ['한빛카드', '다온커머스'], free: false }
    render(<IntakePanel {...props(question)} />)

    expect(screen.getByRole('region', { name: '질문' })).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: '수정안' })).not.toBeInTheDocument()
  })
})
