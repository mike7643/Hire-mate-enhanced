import { describe, expect, it } from 'vitest'

import { areasText } from './evaluation'

describe('영역 비중을 한 줄로 쓰기', () => {
  it('영역마다 높음, 보통, 낮음을 쓴다', () => {
    expect(areasText({ qualification: 'HIGH', preference: 'LOW', talent: 'NORMAL' })).toBe(
      '자격요건 높음, 우대사항 낮음, 인재상 보통',
    )
  })

  it('퍼센트로 게시한 예전 공고는 고정한 퍼센트를 그대로 쓴다', () => {
    expect(areasText({ qualification: 45, preference: 0, talent: 55 })).toBe(
      '자격요건 45%, 우대사항 0%, 인재상 55%',
    )
  })
})
