import { describe, expect, it } from 'vitest'

import { followMarks, importanceOf, withImportance } from './importance'

const marks = { high: ['Kafka 운영'], low: ['오픈소스 기여'] }

describe('줄 중요도', () => {
  it('표시하지 않은 줄은 보통이다', () => {
    expect(importanceOf(marks, 'Kafka 운영')).toBe('HIGH')
    expect(importanceOf(marks, '오픈소스 기여')).toBe('LOW')
    expect(importanceOf(marks, 'SQL')).toBe('NORMAL')
  })

  it('한 줄은 한 곳에만 두고, 보통으로 바꾸면 표시를 지운다', () => {
    expect(withImportance(marks, 'Kafka 운영', 'LOW')).toEqual({
      high: [],
      low: ['오픈소스 기여', 'Kafka 운영'],
    })
    expect(withImportance(marks, 'Kafka 운영', 'NORMAL')).toEqual({
      high: [],
      low: ['오픈소스 기여'],
    })
  })

  it('줄을 고치면 고친 글을 따라가고, 줄을 지우면 빠진다', () => {
    const before = ['Kafka 운영', '오픈소스 기여']
    expect(followMarks(marks, before, ['Kafka 운영 2년', '오픈소스 기여'])).toEqual({
      high: ['Kafka 운영 2년'],
      low: ['오픈소스 기여'],
    })
    expect(followMarks(marks, before, ['Kafka 운영'])).toEqual({ high: ['Kafka 운영'], low: [] })
  })
})
