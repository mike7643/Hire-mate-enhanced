import { fireEvent, screen } from '@testing-library/react'

/** 중요도 선택 칸을 키보드로 열어 고른다. 편집 화면 전체에서 역할로 찾으면 느려 펼친 목록 안에서만 찾는다 */
export function chooseImportance(label: string, option: string) {
  fireEvent.keyDown(screen.getByLabelText(label), { key: 'Enter' })
  const found = [...document.querySelectorAll('[role="option"]')].find(
    (item) => item.textContent === option,
  )
  if (!found) throw new Error(`중요도 목록에 없는 값: ${option}`)
  fireEvent.keyDown(found, { key: 'Enter' })
}
