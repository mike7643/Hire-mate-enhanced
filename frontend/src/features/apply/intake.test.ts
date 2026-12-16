import { describe, expect, it } from 'vitest'

import { applyOps, sourceLabel, type IntakeOp } from '@/features/apply/intake'
import type { StructuredValues } from '@/features/apply/structured'
import type { ApplicationFormSpec } from '@/features/posting/applicationForm'

const form: ApplicationFormSpec = {
  sections: [
    { kind: 'CAREER', enabled: true, required: false, skills: false },
    { kind: 'PROJECT', enabled: true, required: false, skills: true },
    { kind: 'EDUCATION', enabled: false, required: false, skills: false },
    { kind: 'ACTIVITY', enabled: true, required: false, skills: false },
    { kind: 'AWARD', enabled: true, required: false, skills: false },
    { kind: 'CERTIFICATE', enabled: true, required: false, skills: false },
    { kind: 'LANGUAGE', enabled: true, required: false, skills: false },
  ],
  files: 'OPTIONAL',
  questions: [{ id: 'q1', text: '지원 동기', maxLength: 500 }],
}

type Values = Pick<
  StructuredValues,
  | 'careers'
  | 'projects'
  | 'education'
  | 'activities'
  | 'awards'
  | 'certificates'
  | 'languages'
  | 'answers'
>

function values(): Values {
  return {
    careers: [
      {
        id: 'c1',
        source: { kind: 'RESUME', pages: [1] },
        company: '다온커머스',
        role: '',
        start: '2023.02',
        end: '',
        current: true,
        lines: [
          { id: 'l1', value: '정산 API 개발' },
          { id: 'l2', value: '결제 배치 운영' },
        ],
      },
    ],
    projects: [
      {
        id: 'c2',
        source: null,
        name: '정산 배치 재작성',
        where: '',
        start: '2024.01',
        end: '2024.06',
        current: false,
        lines: [],
        skills: ['Kafka'],
      },
    ],
    education: [],
    activities: [],
    awards: [],
    certificates: [],
    languages: [],
    answers: [{ questionId: 'q1', text: '' }],
  }
}

describe('칸 변경 적용', () => {
  it('값을 바꾸고 바뀐 곳을 카드 ID와 칸 이름으로 알린다', () => {
    const result = applyOps(
      values(),
      [
        { op: 'set', card: 'c1', field: 'start', value: '2023.03' },
        { op: 'set', card: 'c1', field: 'role', value: '서버 개발' },
        { op: 'setLine', card: 'c1', line: 'l1', text: '정산 API 설계와 개발' },
        { op: 'addSkill', card: 'c2', skill: 'Redis' },
        { op: 'setAnswer', questionId: 'q1', text: '정산을 다시 만든 경험을 살리고 싶어요.' },
      ],
      form,
    )

    expect(result.values.careers[0]).toMatchObject({ start: '2023.03', role: '서버 개발' })
    expect(result.values.careers[0].lines[0].value).toBe('정산 API 설계와 개발')
    expect(result.values.projects[0].skills).toEqual(['Kafka', 'Redis'])
    expect(result.values.answers[0].text).toBe('정산을 다시 만든 경험을 살리고 싶어요.')
    expect(result.changed).toEqual(['c1.period', 'c1.role', 'c1.l1', 'c2.skills', 'answers.q1'])
    expect([...result.touched].sort()).toEqual(['answers', 'careers', 'projects'])
  })

  it('형식이 틀리거나 끝이 시작보다 앞서는 기간, 빈 이름은 바꾸지 않는다', () => {
    const before = values()
    const result = applyOps(
      before,
      [
        { op: 'set', card: 'c1', field: 'start', value: '2023-03' },
        { op: 'set', card: 'c2', field: 'end', value: '2023.12' },
        { op: 'set', card: 'c1', field: 'company', value: ' ' },
        { op: 'set', card: 'c1', field: 'unknown', value: '값' },
      ],
      form,
    )

    expect(result.values.careers[0].start).toBe('2023.02')
    expect(result.values.projects[0].end).toBe('2024.06')
    expect(result.values.careers[0].company).toBe('다온커머스')
    expect(result.changed).toEqual([])
    expect(before.careers[0].start).toBe('2023.02')
  })

  it('끝을 적으면 재직 중을 풀고, 재직 중으로 바꾸면 끝을 비운다', () => {
    const ended = applyOps(
      values(),
      [{ op: 'set', card: 'c1', field: 'end', value: '2024.08' }],
      form,
    )
    expect(ended.values.careers[0]).toMatchObject({ end: '2024.08', current: false })

    const current = applyOps(values(), [{ op: 'setCurrent', card: 'c2', current: true }], form)
    expect(current.values.projects[0]).toMatchObject({ end: '', current: true })
  })

  it('지원자가 그사이 지운 카드나 줄을 가리키는 변경은 건너뛴다', () => {
    const result = applyOps(
      values(),
      [
        { op: 'set', card: 'c9', field: 'company', value: '한빛' },
        { op: 'setLine', card: 'c1', line: 'l9', text: '없는 줄' },
      ],
      form,
    )
    expect(result.values).toEqual(values())
    expect(result.changed).toEqual([])
  })

  it('줄을 다른 카드로 옮기고, 지우기는 바뀐 곳에 넣지 않는다', () => {
    const result = applyOps(
      values(),
      [
        { op: 'moveLine', card: 'c1', line: 'l2', to: 'c2' },
        { op: 'removeLine', card: 'c1', line: 'l1' },
      ],
      form,
    )

    expect(result.values.careers[0].lines).toEqual([])
    expect(result.values.projects[0].lines).toEqual([{ id: 'l2', value: '결제 배치 운영' }])
    expect(result.changed).toEqual(['c2.l2'])
  })

  it('카드를 더하되 꺼진 칸이나 이미 있는 ID는 넣지 않는다', () => {
    const career: NonNullable<IntakeOp['career']> = {
      id: 'c3',
      company: '한빛정보시스템',
      role: null,
      start: '2021.03',
      end: '2022.12',
      current: false,
      lines: [{ id: 'l3', text: '주문 서버 개발' }],
      source: { kind: 'CHAT', pages: [] },
    }
    const result = applyOps(
      values(),
      [
        { op: 'addCard', career },
        { op: 'addCard', career: { ...career, id: 'c1' } },
        {
          op: 'addCard',
          education: {
            id: 'c4',
            school: '한빛대학교',
            major: null,
            degree: null,
            start: null,
            end: null,
            current: false,
            source: { kind: 'CHAT', pages: [] },
          },
        },
      ],
      form,
    )

    expect(result.values.careers.map((card) => card.id)).toEqual(['c1', 'c3'])
    expect(result.values.careers[1]).toMatchObject({
      company: '한빛정보시스템',
      role: '',
      lines: [{ id: 'l3', value: '주문 서버 개발' }],
      source: { kind: 'CHAT', pages: [] },
    })
    expect(result.values.education).toEqual([])
    expect(result.changed).toEqual(['c3'])
  })

  it('교육, 활동 카드를 더하고 그 카드에 한 일 줄을 옮긴다', () => {
    const activity: NonNullable<IntakeOp['activity']> = {
      id: 'c5',
      name: '가상 백엔드 과정',
      where: '가상 교육원',
      start: '2025.01',
      end: '2025.06',
      current: false,
      lines: [{ id: 'l5', text: '주문 API 개발' }],
      source: { kind: 'CHAT', pages: [] },
    }
    const result = applyOps(
      values(),
      [
        { op: 'addCard', activity },
        { op: 'moveLine', card: 'c1', line: 'l2', to: 'c5' },
      ],
      form,
    )

    expect(result.values.activities).toEqual([
      {
        id: 'c5',
        source: { kind: 'CHAT', pages: [] },
        name: '가상 백엔드 과정',
        where: '가상 교육원',
        start: '2025.01',
        end: '2025.06',
        current: false,
        lines: [
          { id: 'l5', value: '주문 API 개발' },
          { id: 'l2', value: '결제 배치 운영' },
        ],
      },
    ])
  })

  it('어학 카드를 더하고 점수와 취득 시기를 바꾼다', () => {
    const language: NonNullable<IntakeOp['language']> = {
      id: 'c6',
      name: 'TOEIC',
      score: '800',
      date: null,
      source: { kind: 'CHAT', pages: [] },
    }
    const result = applyOps(
      values(),
      [
        { op: 'addCard', language },
        { op: 'set', card: 'c6', field: 'score', value: '900' },
        { op: 'set', card: 'c6', field: 'date', value: '2025.13' },
        { op: 'set', card: 'c6', field: 'date', value: '2025.03' },
        { op: 'setCurrent', card: 'c6', current: true },
      ],
      form,
    )

    expect(result.values.languages).toEqual([
      {
        id: 'c6',
        source: { kind: 'CHAT', pages: [] },
        name: 'TOEIC',
        score: '900',
        date: '2025.03',
      },
    ])
    expect(result.changed).toEqual(['c6', 'c6.score', 'c6.date'])
  })

  it('줄과 기술은 index 자리(0부터)에 넣고, index가 없거나 길이를 넘으면 맨 뒤에 넣는다', () => {
    const result = applyOps(
      values(),
      [
        { op: 'addLine', card: 'c1', line: 'l3', text: '첫 줄', index: 0 },
        { op: 'addLine', card: 'c1', line: 'l4', text: '가운데 줄', index: 2 },
        { op: 'addLine', card: 'c1', line: 'l5', text: '넘친 줄', index: 99 },
        { op: 'addLine', card: 'c1', line: 'l6', text: '끝 줄', index: null },
        { op: 'addSkill', card: 'c2', skill: 'Java', index: 0 },
        { op: 'addSkill', card: 'c2', skill: 'Redis' },
      ],
      form,
    )

    expect(result.values.careers[0].lines.map((line) => line.id)).toEqual([
      'l3',
      'l1',
      'l4',
      'l2',
      'l5',
      'l6',
    ])
    expect(result.values.projects[0].skills).toEqual(['Java', 'Kafka', 'Redis'])
  })

  it('지운 카드를 index 자리로 되살리고, 옮긴 줄은 옮길 카드의 index 자리에 넣는다', () => {
    const career: NonNullable<IntakeOp['career']> = {
      id: 'c3',
      company: '한빛정보시스템',
      role: null,
      start: null,
      end: null,
      current: false,
      lines: [],
      source: { kind: 'RESUME', pages: [1] },
    }
    const start = values()
    start.projects[0].lines = [{ id: 'l7', value: '배치 설계' }]
    const result = applyOps(
      start,
      [
        { op: 'addCard', career, index: 0 },
        { op: 'moveLine', card: 'c1', line: 'l2', to: 'c2', index: 0 },
      ],
      form,
    )

    expect(result.values.careers.map((card) => card.id)).toEqual(['c3', 'c1'])
    expect(result.values.projects[0].lines.map((line) => line.id)).toEqual(['l2', 'l7'])
    expect(result.changed).toEqual(['c3', 'c2.l2'])
  })

  it('빈 setAnswer는 답을 비운다', () => {
    const start = values()
    start.answers[0].text = 'AI가 쓴 첫 초안'
    const result = applyOps(start, [{ op: 'setAnswer', questionId: 'q1', text: '' }], form)

    expect(result.values.answers[0].text).toBe('')
    expect(result.changed).toEqual(['answers.q1'])
    expect([...result.touched]).toEqual(['answers'])

    // 이미 빈 답을 비우는 변경은 적용하지 않는다 (ai slots.py와 같다)
    const empty = applyOps(values(), [{ op: 'setAnswer', questionId: 'q1', text: ' ' }], form)
    expect(empty.changed).toEqual([])
    expect([...empty.touched]).toEqual([])
  })

  it('기술 · 도구가 꺼진 공고에는 기술을 넣지 않는다', () => {
    const off: ApplicationFormSpec = {
      ...form,
      sections: form.sections.map((section) => ({ ...section, skills: false })),
    }
    const result = applyOps(values(), [{ op: 'addSkill', card: 'c2', skill: 'Redis' }], off)
    expect(result.values.projects[0].skills).toEqual(['Kafka'])
  })
})

describe('출처 글', () => {
  it('파일과 쪽, 대화를 적는다', () => {
    expect(sourceLabel(null)).toBe('')
    expect(sourceLabel({ kind: 'CHAT', pages: [] })).toBe('대화')
    expect(sourceLabel({ kind: 'RESUME', pages: [1] })).toBe('이력서 1쪽')
    expect(sourceLabel({ kind: 'PORTFOLIO', pages: [5, 3, 4] })).toBe('포트폴리오 3–5쪽')
    expect(sourceLabel({ kind: 'PORTFOLIO', pages: [2, 7] })).toBe('포트폴리오 2, 7쪽')
    expect(sourceLabel({ kind: 'RESUME', pages: [] })).toBe('이력서')
  })
})
