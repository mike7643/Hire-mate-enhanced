import { ArrowUp, Sparkles } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

import type { IntakeMessage, IntakeQuestion } from '@/features/apply/intake'
import { LiveSteps, StepsSummary } from '@/features/chat/ChatSteps'
import type { ChatStep } from '@/features/chat/steps'
import { cn } from '@/lib/utils'
import { useAutoHeight } from '@/lib/use-auto-height'

const WAITING: ChatStep = { text: '확인하고 있어요', depth: 0 }

/**
 * 지원서 오른쪽 확인 패널. 대화, 처리 과정, 질문 카드(번호 선택지와 직접 입력), 입력창이다.
 * 파일을 읽는 동안에는 걸린 시간만 보이고 입력을 잠근다.
 */
export function IntakePanel({
  messages,
  question,
  pending,
  steps,
  reading,
  examples,
  onSend,
  onPick,
}: {
  messages: IntakeMessage[]
  question: IntakeQuestion | null
  pending: boolean
  steps: ChatStep[]
  /** 읽기를 시작한 순서. 읽는 동안만 값이 있다 */
  reading: number | null
  examples: string[]
  onSend: (text: string) => void
  onPick: (choice: number) => void
}) {
  const [text, setText] = useState('')
  const input = useRef<HTMLTextAreaElement>(null)
  useAutoHeight(input, text)
  const bottom = useRef<HTMLDivElement>(null)
  const locked = pending || reading !== null

  useEffect(() => {
    bottom.current?.scrollIntoView({ block: 'end' })
  }, [messages.length, pending, question?.id])

  const send = (message: string) => {
    const trimmed = message.trim()
    if (!trimmed || locked) return
    onSend(trimmed)
    setText('')
  }
  const asked = messages.some((message) => message.role === 'user')

  return (
    <aside aria-label="AI 확인" className="flex h-full min-h-0 w-full flex-col rounded-xl border">
      <div className="flex h-12 shrink-0 items-center gap-2 px-4 text-sm font-semibold">
        <Sparkles className="size-4 text-ai" />
        AI 확인
      </div>
      <div className="min-h-0 flex-1 space-y-4 overflow-auto px-4 pb-4">
        {messages.map((message, index) =>
          message.role === 'user' ? (
            <div key={index} className="ml-6 rounded-xl bg-muted px-3 py-2 text-sm">
              {message.text}
            </div>
          ) : (
            <div key={index} className="flex gap-2 text-sm">
              <Sparkles className="mt-0.5 size-4 shrink-0 text-ai" />
              <div className="min-w-0 flex-1 space-y-1.5">
                {message.steps && (
                  <StepsSummary steps={message.steps} seconds={message.seconds ?? null} />
                )}
                <p className="whitespace-pre-wrap">{message.text}</p>
              </div>
            </div>
          ),
        )}
        {reading !== null && <ReadingLine key={reading} />}
        {pending && <LiveSteps steps={steps.length ? steps : [WAITING]} />}
        {!asked && !question && reading === null && !pending && examples.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {examples.map((example) => (
              <button
                key={example}
                type="button"
                onClick={() => {
                  setText(example)
                  input.current?.focus()
                }}
                className="rounded-full border px-3 py-1 text-xs hover:bg-muted"
              >
                {example}
              </button>
            ))}
          </div>
        )}
        <div ref={bottom} />
      </div>
      {question && !pending && (
        <QuestionCard question={question} onPick={onPick} onFree={() => input.current?.focus()} />
      )}
      <form
        className="m-3 flex items-end gap-2 rounded-xl border px-3 py-2"
        onSubmit={(event) => {
          event.preventDefault()
          send(text)
        }}
      >
        <textarea
          ref={input}
          rows={1}
          aria-label="AI 확인 입력"
          value={text}
          disabled={reading !== null}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            // Enter는 보내기, Shift + Enter는 줄바꿈. 한글을 조합하는 중의 Enter는 보내지 않는다
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault()
              send(text)
            }
          }}
          placeholder={question ? '번호나 답을 입력' : '고칠 내용이나 채울 내용을 입력'}
          className="min-w-0 flex-1 resize-none bg-transparent py-1 text-sm leading-5 outline-none placeholder:text-muted-foreground"
        />
        <button
          type="submit"
          aria-label="보내기"
          disabled={!text.trim() || locked}
          className={cn(
            'flex size-7 shrink-0 items-center justify-center rounded-full bg-muted text-muted-foreground',
            text.trim() && !locked && 'bg-foreground text-background',
          )}
        >
          <ArrowUp className="size-4" />
        </button>
      </form>
    </aside>
  )
}

function QuestionCard({
  question,
  onPick,
  onFree,
}: {
  question: IntakeQuestion
  onPick: (choice: number) => void
  onFree: () => void
}) {
  return (
    <section
      aria-label="질문"
      className="mx-3 -mb-1 space-y-2 rounded-xl border border-ai/40 bg-ai-soft/40 p-3 text-sm"
    >
      <div className="flex items-start justify-between gap-2">
        <p className="font-medium">{question.text}</p>
        {question.total > 0 && (
          <span className="shrink-0 text-xs text-muted-foreground">
            {question.index}/{question.total}
          </span>
        )}
      </div>
      {question.quote && (
        <blockquote className="rounded-md bg-background px-2.5 py-1.5 text-xs">
          <span className="block text-muted-foreground">원문 · {question.quote.label}</span>
          {question.quote.text}
        </blockquote>
      )}
      <ol className="space-y-1">
        {question.options.map((option, index) => (
          <li key={option}>
            <button
              type="button"
              onClick={() => onPick(index + 1)}
              className="flex w-full items-center gap-2 rounded-md border bg-background px-2.5 py-1.5 text-left hover:bg-muted"
            >
              <span className="text-xs text-muted-foreground">{index + 1}</span>
              {option}
            </button>
          </li>
        ))}
        {question.free && (
          <li>
            <button
              type="button"
              onClick={onFree}
              className="flex w-full items-center gap-2 rounded-md border border-dashed bg-background px-2.5 py-1.5 text-left text-muted-foreground hover:bg-muted"
            >
              직접 입력
            </button>
          </li>
        )}
      </ol>
    </section>
  )
}

/** 파일을 읽는 동안의 한 줄. 걸린 시간을 1초마다 늘린다 */
function ReadingLine() {
  const [seconds, setSeconds] = useState(0)
  useEffect(() => {
    const started = Date.now()
    const timer = setInterval(() => setSeconds(Math.floor((Date.now() - started) / 1000)), 1000)
    return () => clearInterval(timer)
  }, [])
  const minutes = Math.floor(seconds / 60)
  const elapsed = minutes > 0 ? `${minutes}분 ${seconds % 60}초` : `${seconds}초`
  return (
    <div role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
      <Sparkles className="size-4 animate-pulse text-ai" />
      파일을 읽고 있어요 · {elapsed}
    </div>
  )
}
