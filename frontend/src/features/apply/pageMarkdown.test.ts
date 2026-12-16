import { describe, expect, it } from 'vitest'

import { parsePage } from '@/features/apply/pageMarkdown'

describe('쪽 문서 글 나누기', () => {
  it('제목, 들여쓴 목록, 번호 항목, 그림 설명, 표를 자리대로 나눈다', () => {
    const text = [
      '## 중복 주문 해결',
      '### 작업 내용',
      '주문이 두 번 들어왔습니다.',
      '',
      '- 키 설계',
      '    - 주문 번호로 키를 만듦',
      '1. 키 확인',
      '',
      '> **그림 설명**',
      '>',
      '> 서버가 저장소로 이어지는 흐름도.',
      '',
      '| 지표 | 후 |',
      '| --- | --- |',
      '| 지연 | 90ms |',
    ].join('\n')

    expect(parsePage(text)).toEqual([
      { kind: 'heading', level: 1, text: '중복 주문 해결' },
      { kind: 'heading', level: 2, text: '작업 내용' },
      { kind: 'paragraph', text: '주문이 두 번 들어왔습니다.' },
      {
        kind: 'list',
        items: [
          { text: '키 설계', children: ['주문 번호로 키를 만듦'] },
          { text: '1. 키 확인', children: [] },
        ],
      },
      { kind: 'figure', text: '서버가 저장소로 이어지는 흐름도.' },
      { kind: 'table', header: ['지표', '후'], rows: [['지연', '90ms']] },
    ])
  })

  it('문법에 맞지 않는 글도 버리지 않고 문단으로 둔다', () => {
    expect(parsePage('#제목처럼 쓴 글\n이어 쓴 글\n\n> 인용한 글\n\n> **그림 설명**')).toEqual([
      { kind: 'paragraph', text: '#제목처럼 쓴 글\n이어 쓴 글' },
      { kind: 'paragraph', text: '인용한 글' },
    ])
  })
})
