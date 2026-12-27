import type { AreaLevels, Importance } from '@/features/company/evaluation'
import type { Posting } from '@/features/posting/api'
import { followLines } from '@/features/posting/required'

/** 공고의 서류 평가 비중과 줄 중요도. 중요도가 생기기 전에 게시한 공고에는 없다 */
export type PostingEvaluation = NonNullable<Posting['evaluation']>
/** 높음과 낮음으로 정한 줄의 글. 여기에 없는 줄은 보통이다 */
export type ImportanceMarks = PostingEvaluation['preferred']

/** 편집 중인 비중과 중요도. custom이 false면 회사 설정을 따르고 levels는 쓰지 않는다 */
export interface EvaluationDraft {
  custom: boolean
  levels: AreaLevels
  qualifications: ImportanceMarks
  preferred: ImportanceMarks
}

const NO_LEVELS: AreaLevels = { qualification: 'NORMAL', preference: 'NORMAL', talent: 'NORMAL' }
const NO_MARKS: ImportanceMarks = { high: [], low: [] }

/** levels에 회사 비중을 넣지 않는다. 넣으면 회사 설정이 바뀌었을 때 저장하지 않은 중요도까지 버려진다 */
export function toEvaluationDraft(evaluation: Posting['evaluation']): EvaluationDraft {
  return {
    custom: Boolean(evaluation?.levels),
    levels: evaluation?.levels ?? NO_LEVELS,
    qualifications: evaluation?.qualifications ?? NO_MARKS,
    preferred: evaluation?.preferred ?? NO_MARKS,
  }
}

export function importanceOf(marks: ImportanceMarks, line: string): Importance {
  if (marks.high.includes(line)) return 'HIGH'
  return marks.low.includes(line) ? 'LOW' : 'NORMAL'
}

export function withImportance(
  marks: ImportanceMarks,
  line: string,
  importance: Importance,
): ImportanceMarks {
  const high = marks.high.filter((item) => item !== line)
  const low = marks.low.filter((item) => item !== line)
  return {
    high: importance === 'HIGH' ? [...high, line] : high,
    low: importance === 'LOW' ? [...low, line] : low,
  }
}

/** 줄이 바뀔 때 중요도도 필수 표시처럼 고친 줄을 따라가게 한다 */
export const followMarks = (marks: ImportanceMarks, before: string[], after: string[]) => ({
  high: followLines(marks.high, before, after),
  low: followLines(marks.low, before, after),
})

/** before에서 정했지만 after에는 남지 않은 줄의 수 */
export const droppedMarks = (before: ImportanceMarks, after: ImportanceMarks) =>
  [...before.high, ...before.low].filter((line) => importanceOf(after, line) === 'NORMAL').length
