import { createContext, useContext } from 'react'

/**
 * 확인 대화가 칸에 남기는 표시. changed는 AI가 이번 턴에 바꾼 곳(초록), targets는 지금 질문이 묻는 곳(보라)이다.
 * 이름은 카드(c1), 칸(c1.company), 기간(c1.period), 줄(c1.l3), 기술(c1.skills), 문항(answers.q1)이다
 */
export type SlotMarks = { changed: ReadonlySet<string>; targets: ReadonlySet<string> }

const NO_MARKS: SlotMarks = { changed: new Set(), targets: new Set() }
export const SlotMarksContext = createContext<SlotMarks>(NO_MARKS)

/** 이름에 맞는 표시 클래스. 묻는 곳이 바뀐 곳보다 앞선다 */
export function useSlotMark(name: string | undefined) {
  return useSlotMarks(name ? [name] : [])
}

/** 여러 이름을 한 칸에 보일 때(한 일 줄들) 하나라도 걸리면 그 표시를 쓴다 */
export function useSlotMarks(names: readonly string[]) {
  const marks = useContext(SlotMarksContext)
  if (names.some((name) => marks.targets.has(name))) return 'ring-2 ring-ai'
  return names.some((name) => marks.changed.has(name)) ? 'bg-pass' : ''
}
