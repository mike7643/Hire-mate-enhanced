/** 쪽 문서의 글 덩어리. 문법은 ai 서버 intake.documents가 쓰고 backend PageMarkdown이 읽는 것과 같다 */
export type PageBlock =
  | { kind: 'heading'; level: 1 | 2; text: string }
  | { kind: 'list'; items: PageItem[] }
  | { kind: 'table'; header: string[] | null; rows: string[][] }
  | { kind: 'figure'; text: string }
  | { kind: 'paragraph'; text: string }
export type PageItem = { text: string; children: string[] }

const HEADING = /^(#{1,6})\s+(\S.*)$/
const ITEM = /^(\s*)(?:[-*•]\s+|(?=\d{1,2}\.\s))(\S.*)$/
const RULE = /^\|[\s:|-]+$/
const FIGURE = '**그림 설명**'

/** 번호로 시작하는 목록 글 ("1. 키 확인"). 번호가 글에 있어 글머리표를 붙이지 않는다 */
export const numbered = (text: string) => /^\d{1,2}\.\s/.test(text)

const quoted = (line: string) => line.startsWith('>')
const row = (line: string) => line.startsWith('|')
const item = (line: string) => ITEM.test(line)
const plain = (line: string) =>
  Boolean(line.trim()) && !quoted(line) && !row(line) && !item(line) && !HEADING.test(line)

/** 쪽 하나의 글을 덩어리로 나눈다. 문법에 맞지 않는 글도 버리지 않고 문단으로 둔다 */
export function parsePage(text: string): PageBlock[] {
  const lines = text.split(/\r?\n/)
  const blocks: PageBlock[] = []
  let at = 0
  while (at < lines.length) {
    const line = lines[at]
    const heading = HEADING.exec(line)
    if (!line.trim()) {
      at += 1
      continue
    }
    if (heading) {
      blocks.push({
        kind: 'heading',
        level: heading[1].length <= 2 ? 1 : 2,
        text: heading[2].trim(),
      })
      at += 1
      continue
    }
    const same = [quoted, row, item].find((kind) => kind(line)) ?? plain
    let end = at + 1
    while (end < lines.length && same(lines[end])) end += 1
    const block = parseBlock(lines.slice(at, end), same)
    if (block) blocks.push(block)
    at = end
  }
  return blocks
}

function parseBlock(lines: string[], kind: (line: string) => boolean): PageBlock | null {
  if (kind === quoted) {
    const text = lines
      .map((line) => line.slice(1).trim())
      .join('\n')
      .trim()
    if (!text.startsWith(FIGURE)) return text ? { kind: 'paragraph', text } : null
    const described = text.slice(FIGURE.length).trim().replace(/\s+/g, ' ')
    return described ? { kind: 'figure', text: described } : null
  }
  if (kind === row) {
    const rows = lines.filter((line) => !RULE.test(line)).map(cells)
    if (rows.length === 0) return null
    const headed = lines.length > 1 && RULE.test(lines[1])
    return { kind: 'table', header: headed ? rows[0] : null, rows: headed ? rows.slice(1) : rows }
  }
  if (kind === item) {
    const items: PageItem[] = []
    for (const line of lines) {
      const [, indent, text] = ITEM.exec(line) ?? ['', '', line]
      if (indent.length >= 2 && items.length > 0) items[items.length - 1].children.push(text.trim())
      else items.push({ text: text.trim(), children: [] })
    }
    return { kind: 'list', items }
  }
  return { kind: 'paragraph', text: lines.join('\n').trim() }
}

function cells(line: string) {
  return line
    .trim()
    .replace(/^\||\|$/g, '')
    .split('|')
    .map((cell) => cell.trim())
}
