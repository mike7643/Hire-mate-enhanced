import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { IntakeEdit, IntakeTurnResult, ReadingStatus } from '@/features/apply/intake'
import { StructuredApplicationForm } from '@/features/apply/StructuredApplicationForm'
import {
  DEFAULT_APPLICATION_FORM,
  type ApplicationFormSpec,
} from '@/features/posting/applicationForm'
import type { PublicPosting } from '@/features/posting/api'
import { initialPoster } from '@/features/posting/poster-design'
import { resetCsrf } from '@/lib/api/client'

type Section = ApplicationFormSpec['sections'][number]

function section(kind: Section['kind'], patch: Partial<Section> = {}): Section {
  return { kind, enabled: true, required: false, skills: kind === 'PROJECT', ...patch }
}

function spec(patch: Partial<ApplicationFormSpec> = {}): ApplicationFormSpec {
  return {
    sections: [
      section('CAREER'),
      section('PROJECT'),
      section('EDUCATION', { enabled: false }),
      section('ACTIVITY'),
      section('AWARD'),
      section('CERTIFICATE'),
      section('LANGUAGE'),
    ],
    files: 'OPTIONAL',
    questions: [{ id: 'q1', text: '지원 동기', maxLength: 500 }],
    ...patch,
  }
}

function posting(form: ApplicationFormSpec, blind = false): PublicPosting {
  return {
    postingId: 'posting-1',
    companyName: '테스트 기업',
    content: {
      title: '백엔드 개발자',
      jobCategory: '개발',
      career: '경력',
      employmentType: '정규직',
      location: '서울',
      intro: '',
      duties: ['결제 API 개발'],
      qualifications: [],
      preferred: [],
      benefits: [],
      roles: [],
      headcount: 1,
      position: '',
      education: '',
      workHours: '',
      salary: '',
      blind,
    },
    notices: [],
    stages: [],
    documents: [],
    openAt: '2026-11-01T00:00:00Z',
    closeAt: '2026-12-01T00:00:00Z',
    state: 'OPEN',
    poster: initialPoster(),
    companyAddress: '',
    applicationForm: form,
  }
}

const INTRO = '지원서를 같이 채워 볼게요.'
const encoder = new TextEncoder()

/** 이력서 한 장을 읽은 결과. 경력 하나이고 직무는 비어 있다 */
const READ: ReadingStatus = {
  status: 'DONE',
  documents: [{ type: 'RESUME', pages: 2, read: true }],
  slots: {
    careers: [
      {
        id: 'c1',
        company: '다온커머스',
        role: null,
        start: '2023.02',
        end: null,
        current: true,
        lines: [{ id: 'l1', text: '정산 API 개발' }],
        source: { kind: 'RESUME', pages: [1] },
      },
    ],
    projects: [],
    education: [],
    activities: [],
    awards: [],
    certificates: [],
    languages: [],
  },
  submitUntil: null,
}

type TurnBody = { readingId: string | null; input: Record<string, unknown> } & Record<
  string,
  unknown
>

let scrolled: string[] = []

beforeEach(() => {
  resetCsrf()
  scrolled = []
  Element.prototype.scrollIntoView = function (this: Element) {
    scrolled.push(this.id)
  }
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  )
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

/**
 * 지원서를 그린다. 보낸 요청(메서드와 경로), 확인 대화 요청 본문, FormData에 넣은 값을 돌려준다.
 * 확인 대화는 turns를 차례로 답하고, 다 쓰면 첫 인사만 답한다
 */
function renderForm(
  form: ApplicationFormSpec,
  {
    blind = false,
    turns = [],
    reading = READ,
  }: {
    blind?: boolean
    turns?: Partial<IntakeTurnResult>[]
    /** 읽기 상태. 여럿이면 물을 때마다 차례로 답하고 마지막 것을 계속 답한다 */
    reading?: ReadingStatus | ReadingStatus[]
  } = {},
) {
  const readings = Array.isArray(reading) ? [...reading] : [reading]
  const requests: string[] = []
  /** 확인 대화 요청 본문 */
  const bodies: TurnBody[] = []
  const queue = [...turns]
  const append = vi.spyOn(FormData.prototype, 'append')
  /** FormData에 넣은 이름과 값 */
  const appended = () => append.mock.calls as [string, unknown][]
  vi.stubGlobal('fetch', async (input: Request | string) => {
    const request =
      typeof input === 'string' ? new Request(new URL(input, 'http://localhost')) : input
    const path = new URL(request.url).pathname
    if (path.endsWith('/csrf')) return Response.json({ token: 'test', headerName: 'X-CSRF-TOKEN' })
    requests.push(`${request.method} ${path}`)
    if (path.endsWith('/intake/turn')) {
      bodies.push((await request.json()) as TurnBody)
      const result: IntakeTurnResult = {
        reply: '',
        ops: [],
        question: null,
        remaining: 0,
        resolved: [],
        sessionLost: false,
        ...(queue.shift() ?? { reply: INTRO }),
      }
      return new Response(encoder.encode(`event: done\ndata: ${JSON.stringify(result)}\n\n`), {
        headers: { 'Content-Type': 'text/event-stream' },
      })
    }
    if (path.endsWith('/readings')) return Response.json({ readingId: 'r1' }, { status: 202 })
    if (path.endsWith('/readings/r1')) {
      return Response.json(readings.length > 1 ? readings.shift() : readings[0])
    }
    if (path.endsWith('/school-check')) return Response.json({ documents: [] })
    return Response.json(
      {
        applicationNo: 1,
        name: '정유민',
        companyName: '테스트 기업',
        postingTitle: '백엔드 개발자',
      },
      { status: 201 },
    )
  })
  const onSubmitted = vi.fn()
  const onStarted = vi.fn()
  render(
    <QueryClientProvider client={new QueryClient()}>
      <StructuredApplicationForm
        posting={posting(form, blind)}
        form={form}
        onSubmitted={onSubmitted}
        onStarted={onStarted}
      />
    </QueryClientProvider>,
  )
  /** 지원서 접수 요청만 */
  const submits = () => requests.filter((request) => request.includes('/applications'))
  return { requests, submits, bodies, appended, onSubmitted, onStarted }
}

function fillBasicAndConsent() {
  fireEvent.change(screen.getByLabelText('이름'), { target: { value: '정유민' } })
  fireEvent.change(screen.getByLabelText('이메일'), { target: { value: 'a@example.com' } })
  fireEvent.change(screen.getByLabelText('연락처'), { target: { value: '010-0000-0000' } })
  fireEvent.change(screen.getByLabelText('비밀번호'), { target: { value: 'secret-pass' } })
  fireEvent.change(screen.getByLabelText('비밀번호 확인'), { target: { value: 'secret-pass' } })
  fireEvent.click(screen.getByRole('checkbox', { name: '개인정보 수집·이용에 동의합니다.' }))
  fireEvent.click(screen.getByRole('checkbox', { name: 'AI 활용 안내를 확인했습니다.' }))
}

/** 1단계를 채우고 지원서 작성으로 넘어가 첫 인사를 기다린다 */
async function toWriting(reply = INTRO) {
  fillBasicAndConsent()
  fireEvent.click(screen.getByRole('button', { name: '다음' }))
  expect(await screen.findByText(reply)).toBeInTheDocument()
}

function type(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } })
}

function say(text: string) {
  type('AI 확인 입력', text)
  fireEvent.keyDown(screen.getByLabelText('AI 확인 입력'), { key: 'Enter' })
}

function submit() {
  fireEvent.click(screen.getByRole('button', { name: '제출하기' }))
}

function sentContent(appended: () => [string, unknown][]) {
  const content = appended().find(([name]) => name === 'content')?.[1]
  return JSON.parse(String(content)) as Record<string, unknown>
}

const pdf = () => new File(['%PDF'], '이력서.pdf', { type: 'application/pdf' })

/** 이력서를 고르고 파일 읽기를 누른 뒤 읽기 상태를 한 번 본 뒤까지 기다린다 */
async function readResume() {
  fireEvent.change(screen.getByLabelText('이력서 파일'), { target: { files: [pdf()] } })
  fireEvent.click(screen.getByRole('button', { name: '파일 읽기' }))
  expect(await screen.findByText(/파일을 읽고 있어요/)).toBeInTheDocument()
  await act(() => vi.advanceTimersByTimeAsync(2000))
}

describe('공통 칸 지원서', () => {
  it('비밀번호가 짧거나 확인과 다르면 넘어가지 않고, 맞으면 제출할 때 보낸다', async () => {
    const { appended, onSubmitted } = renderForm(spec())
    fillBasicAndConsent()
    type('비밀번호', 'short')
    type('비밀번호 확인', 'short')
    fireEvent.click(screen.getByRole('button', { name: '다음' }))
    expect(await screen.findByText('8~64자로 적어 주세요.')).toBeInTheDocument()

    type('비밀번호', 'secret-pass')
    type('비밀번호 확인', 'secret-pazz')
    fireEvent.click(screen.getByRole('button', { name: '다음' }))
    expect(await screen.findByText('비밀번호가 서로 달라요.')).toBeInTheDocument()

    type('비밀번호 확인', 'secret-pass')
    fireEvent.click(screen.getByRole('button', { name: '다음' }))
    expect(await screen.findByText(INTRO)).toBeInTheDocument()
    type('지원 동기', '답')
    submit()

    await waitFor(() => expect(onSubmitted).toHaveBeenCalled())
    expect(appended()).toContainEqual(['password', 'secret-pass'])
    expect(appended().map(([name]) => name)).not.toContain('passwordConfirm')
  })

  it('기본 정보와 동의를 마쳐야 지원서 작성으로 넘어가고, 넘어가면 확인 대화를 연다', async () => {
    const { requests, onStarted } = renderForm(spec())
    const steps = within(screen.getByRole('list', { name: '단계' }))
    fireEvent.click(screen.getByRole('button', { name: '다음' }))

    expect((await screen.findAllByText('입력이 필요해요')).length).toBeGreaterThan(0)
    expect(steps.getByText('정보 입력과 동의')).toHaveAttribute('aria-current', 'step')
    expect(requests).toEqual([])

    await toWriting()
    expect(steps.getByText('지원서 작성')).toHaveAttribute('aria-current', 'step')
    expect(onStarted).toHaveBeenCalled()
    expect(requests).toEqual(['POST /api/public/postings/posting-1/intake/turn'])
  })

  it('구성 순서대로 켠 칸만 보인다', async () => {
    renderForm(
      spec({
        sections: [
          section('PROJECT'),
          section('CAREER'),
          section('EDUCATION', { enabled: false }),
          section('CERTIFICATE'),
        ],
      }),
    )
    await toWriting()

    const titles = screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent ?? '')
    const order = ['프로젝트', '경력', '자격'].map((label) =>
      titles.findIndex((title) => title.startsWith(label)),
    )
    expect(order).not.toContain(-1)
    expect(order).toEqual([...order].sort((a, b) => a - b))
    expect(titles.some((title) => title.startsWith('학력'))).toBe(false)
  })

  it('채운 칸과 문항 답을 content로 보내고 이력서 · 자기소개서 파일은 보내지 않는다', async () => {
    const { appended, submits, onSubmitted } = renderForm(spec())
    await toWriting()
    fireEvent.click(screen.getByRole('button', { name: '경력 추가' }))
    type('경력 1 회사', '한빛정보시스템')
    type('경력 1 직무', '백엔드 개발')
    type('경력 1 시작', '2021.03')
    fireEvent.click(screen.getByRole('checkbox', { name: '경력 1 재직 중' }))
    type('경력 1 한 일', '- 주문 서버 개발\n- 배포 자동화\n- ')
    type('지원 동기', '정산 배치를 다시 만든 경험을 살리고 싶어요.')
    submit()

    await waitFor(() => expect(onSubmitted).toHaveBeenCalled())
    expect(submits()).toEqual(['POST /api/public/postings/posting-1/applications'])
    expect(sentContent(appended)).toEqual({
      careers: [
        {
          company: '한빛정보시스템',
          role: '백엔드 개발',
          start: '2021.03',
          end: null,
          lines: ['주문 서버 개발', '배포 자동화'],
          source: null,
        },
      ],
      projects: [],
      education: [],
      activities: [],
      awards: [],
      certificates: [],
      languages: [],
      answers: [{ questionId: 'q1', text: '정산 배치를 다시 만든 경험을 살리고 싶어요.' }],
      documents: [],
    })
    const names = appended().map(([name]) => name)
    expect(names).not.toContain('resume')
    expect(names).not.toContain('coverLetter')
    expect(names).not.toContain('readingId')
  })

  it('프로젝트의 기술 · 도구를 보내고 끝을 비우면 진행 중으로 보낸다', async () => {
    const { appended, onSubmitted } = renderForm(spec())
    await toWriting()
    fireEvent.click(screen.getByRole('button', { name: '프로젝트 추가' }))
    type('프로젝트 1 이름', '정산 배치 재작성')
    type('프로젝트 1 시작', '2024.01')
    expect(screen.queryByRole('checkbox', { name: '프로젝트 1 진행 중' })).not.toBeInTheDocument()
    expect(screen.queryByLabelText('프로젝트 1 인원')).not.toBeInTheDocument()
    type('프로젝트 1 기술 · 도구', 'Kafka')
    fireEvent.keyDown(screen.getByLabelText('프로젝트 1 기술 · 도구'), { key: 'Enter' })
    type('지원 동기', '답')
    submit()

    await waitFor(() => expect(onSubmitted).toHaveBeenCalled())
    expect(sentContent(appended).projects).toEqual([
      {
        name: '정산 배치 재작성',
        where: null,
        start: '2024.01',
        end: null,
        team: null,
        lines: [],
        skills: ['Kafka'],
        source: null,
      },
    ])
  })

  it('교육, 활동 카드를 이름, 기관, 기간, 내용으로 보내고 이름이 비면 보내지 않는다', async () => {
    const { appended, submits, onSubmitted } = renderForm(spec())
    await toWriting()
    fireEvent.click(screen.getByRole('button', { name: '교육, 활동 추가' }))
    type('교육, 활동 1 기관', '가상 교육원')
    type('교육, 활동 1 시작', '2025.01')
    type('교육, 활동 1 끝', '2025.06')
    type('교육, 활동 1 내용', '- 주문 API 개발')
    type('지원 동기', '답')
    submit()
    await waitFor(() =>
      expect(screen.getByLabelText('교육, 활동 1 이름')).toHaveAttribute('aria-invalid', 'true'),
    )
    expect(submits()).toEqual([])

    type('교육, 활동 1 이름', '가상 백엔드 과정')
    submit()

    await waitFor(() => expect(onSubmitted).toHaveBeenCalled())
    expect(sentContent(appended).activities).toEqual([
      {
        name: '가상 백엔드 과정',
        where: '가상 교육원',
        start: '2025.01',
        end: '2025.06',
        lines: ['주문 API 개발'],
        source: null,
      },
    ])
  })

  it('수상 카드를 상 이름, 기관, 시기, 내용으로 보내고 이름이 비면 보내지 않는다', async () => {
    const { submits, appended, onSubmitted } = renderForm(spec())
    await toWriting()
    type('지원 동기', '답')
    fireEvent.click(screen.getByRole('button', { name: '수상 추가' }))
    type('수상 1 기관', '가상 협회')
    type('수상 1 수상 시기', '2024.05')
    type('수상 1 내용', '- 주문 챗봇을 만들었어요')
    submit()
    expect(await screen.findByText('필수 항목이에요.')).toBeInTheDocument()
    expect(submits()).toEqual([])

    type('수상 1 상 이름', '가상 해커톤 대상')
    submit()

    await waitFor(() => expect(onSubmitted).toHaveBeenCalled())
    expect(sentContent(appended).awards).toEqual([
      {
        name: '가상 해커톤 대상',
        where: '가상 협회',
        date: '2024.05',
        lines: ['주문 챗봇을 만들었어요'],
        source: null,
      },
    ])
  })

  it('어학 카드를 시험 이름, 점수, 취득 시기로 보내고 이름이 비면 보내지 않는다', async () => {
    const { appended, submits, onSubmitted } = renderForm(spec())
    await toWriting()
    fireEvent.click(screen.getByRole('button', { name: '어학 추가' }))
    type('어학 1 점수나 등급', '900')
    type('어학 1 취득 시기', '2025.3')
    type('지원 동기', '답')
    submit()
    await waitFor(() =>
      expect(screen.getByLabelText('어학 1 시험 이름')).toHaveAttribute('aria-invalid', 'true'),
    )
    expect(screen.getByLabelText('어학 1 취득 시기')).toHaveAttribute('aria-invalid', 'true')
    expect(submits()).toEqual([])

    type('어학 1 시험 이름', 'TOEIC')
    type('어학 1 취득 시기', '2025.03')
    submit()

    await waitFor(() => expect(onSubmitted).toHaveBeenCalled())
    expect(sentContent(appended).languages).toEqual([
      { name: 'TOEIC', score: '900', date: '2025.03', source: null },
    ])
  })

  it('필수 칸을 비우고 제출하면 보내지 않고 그 칸으로 이동한다', async () => {
    const { submits } = renderForm(
      spec({
        sections: [
          section('CAREER', { required: true }),
          section('PROJECT'),
          section('EDUCATION', { enabled: false }),
          section('CERTIFICATE'),
        ],
      }),
    )
    await toWriting()
    expect(screen.getByText('빈 필수 칸 2개')).toBeInTheDocument()
    type('지원 동기', '답')
    expect(screen.getByText('빈 필수 칸 1개')).toBeInTheDocument()
    submit()

    const career = document.getElementById('apply-career')!
    expect(await within(career).findByText('필수 항목이에요.')).toBeInTheDocument()
    expect(scrolled.at(-1)).toBe('apply-career')
    expect(submits()).toEqual([])
  })

  it('문항 답이 길이를 넘으면 알리고 제출하지 않는다', async () => {
    const { submits } = renderForm(spec())
    await toWriting()
    type('지원 동기', '가'.repeat(501))

    expect(screen.getByText('500자까지 쓸 수 있어요.')).toBeInTheDocument()
    submit()
    await waitFor(() => expect(scrolled.at(-1)).toBe('apply-answers'))
    expect(submits()).toEqual([])
  })

  it('기술 · 도구 칸은 구성에서 켠 때만 보인다', async () => {
    renderForm(
      spec({
        sections: [
          section('CAREER'),
          section('PROJECT', { skills: false }),
          section('EDUCATION', { enabled: false }),
          section('CERTIFICATE'),
        ],
      }),
    )
    await toWriting()
    fireEvent.click(screen.getByRole('button', { name: '프로젝트 추가' }))

    expect(screen.getByLabelText('프로젝트 1 이름')).toBeInTheDocument()
    expect(screen.queryByLabelText('프로젝트 1 기술 · 도구')).not.toBeInTheDocument()
  })

  it('파일을 받지 않으면 파일 칸이 없다', () => {
    renderForm(spec({ files: 'NONE' }))
    expect(screen.queryByLabelText('이력서 파일')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('포트폴리오 파일')).not.toBeInTheDocument()
  })

  it('파일이 필수면 하나 이상 올려야 제출한다', async () => {
    const { submits } = renderForm(spec({ files: 'REQUIRED' }))
    await toWriting()
    type('지원 동기', '답')
    submit()

    expect(
      await screen.findByText('이력서나 포트폴리오 파일을 하나 이상 올려 주세요.'),
    ).toBeInTheDocument()
    expect(submits()).toEqual([])
  })

  it('블라인드 공고는 올린 파일이 있을 때만 학교 이름을 확인한다', async () => {
    const withoutFile = renderForm(spec(), { blind: true })
    await toWriting()
    type('지원 동기', '답')
    submit()
    await waitFor(() => expect(withoutFile.onSubmitted).toHaveBeenCalled())
    expect(withoutFile.submits()).toEqual(['POST /api/public/postings/posting-1/applications'])
  })

  it('블라인드 공고에 파일을 올리면 제출 전에 학교 이름을 확인한다', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const result = renderForm(spec(), { blind: true })
    await toWriting()
    type('지원 동기', '답')
    await readResume()
    expect(await screen.findByDisplayValue('다온커머스')).toBeInTheDocument()
    submit()
    await waitFor(() => expect(result.onSubmitted).toHaveBeenCalled())
    expect(result.submits()).toEqual([
      'POST /api/public/postings/posting-1/applications/school-check',
      'POST /api/public/postings/posting-1/applications',
    ])
    expect(result.appended()).toContainEqual(['resume', expect.any(File)])
  })

  it('기본 구성의 회사 문항을 모두 보인다', async () => {
    renderForm(DEFAULT_APPLICATION_FORM)
    await toWriting()
    for (const question of DEFAULT_APPLICATION_FORM.questions) {
      expect(screen.getByLabelText(question.text)).toBeInTheDocument()
    }
  })
})

/** 파일에서 찾은 질문 하나를 묻는 첫 답 */
const asked: Partial<IntakeTurnResult> = {
  reply: '이력서 2쪽을 읽고 왼쪽처럼 정리했어요. 읽기 애매한 곳이 1군데 있어서 하나씩 여쭤볼게요.',
  question: {
    id: 'd1',
    text: '다온커머스 입사 시기가 언제인가요?',
    quote: { label: '이력서 1쪽', text: '2023.02 ~ 현재' },
    options: ['2023.02', '2023.03'],
    free: true,
    multiple: false,
    targets: ['c1.period'],
    index: 1,
    total: 1,
    edits: [],
  },
  remaining: 1,
}

describe('올린 파일 읽기와 확인 대화', () => {
  it('파일이 여럿이면 먼저 다 읽은 파일의 카드를 잠근 채 보이고, 다 읽으면 고칠 수 있다', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const both = (type: 'RESUME' | 'PORTFOLIO') => ({ type, pages: 1, read: true })
    renderForm(spec(), {
      reading: [
        { ...READ, status: 'READING', documents: [both('RESUME')] },
        { ...READ, documents: [both('RESUME'), both('PORTFOLIO')] },
      ],
    })
    await toWriting()
    fireEvent.change(screen.getByLabelText('이력서 파일'), { target: { files: [pdf()] } })
    fireEvent.change(screen.getByLabelText('포트폴리오 파일'), { target: { files: [pdf()] } })
    fireEvent.click(screen.getByRole('button', { name: '파일 읽기' }))

    await act(() => vi.advanceTimersByTimeAsync(2000))
    expect(await screen.findByLabelText('경력 1 회사')).toHaveValue('다온커머스')
    expect(screen.getByLabelText('경력 1 회사')).toBeDisabled()
    expect(screen.getByText(/포트폴리오도 읽고 있어요/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '제출하기' })).toBeDisabled()

    await act(() => vi.advanceTimersByTimeAsync(2000))
    await waitFor(() => expect(screen.getByLabelText('경력 1 회사')).toBeEnabled())
    // 먼저 채운 카드가 있어도 이 읽기가 채운 것이라 바꿀지 묻지 않는다
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    expect(screen.queryByText(/포트폴리오도 읽고 있어요/)).not.toBeInTheDocument()
  })

  it('경험기술서는 선택으로 올려 함께 읽고, AI가 쓴 그림 설명을 확인하라고 알린다', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const slots = structuredClone(READ.slots)!
    slots.careers[0].lines.push({ id: 'l99', text: '[경험기술서 1쪽 그림 설명] 흐름도.' })
    const { appended } = renderForm(spec(), {
      reading: [
        { ...READ, slots, documents: [{ type: 'EXPERIENCE' as const, pages: 1, read: true }] },
      ],
    })
    await toWriting()
    expect(screen.queryByText(/그림과 차트는 AI가 글로 설명했어요/)).not.toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('경험기술서 파일'), { target: { files: [pdf()] } })
    fireEvent.click(screen.getByRole('button', { name: '파일 읽기' }))
    await act(() => vi.advanceTimersByTimeAsync(2000))

    expect(await screen.findByText(/그림과 차트는 AI가 글로 설명했어요/)).toBeInTheDocument()
    expect(appended()).toContainEqual(['experience', expect.any(File)])
  })

  describe('포트폴리오 문서', () => {
    const slots = {
      ...structuredClone(READ.slots!),
      documents: [
        {
          type: 'PORTFOLIO' as const,
          pages: [
            { number: 1, text: '## 정산 배치\n\n- 키 설계\n\n> **그림 설명**\n>\n> 흐름도.' },
            { number: 2, text: '둘째 쪽 글' },
          ],
        },
      ],
    }
    const done: ReadingStatus = {
      ...READ,
      documents: [{ type: 'PORTFOLIO', pages: 2, read: true }],
      slots,
    }
    const required = spec({
      sections: [section('CAREER'), section('PROJECT', { required: true })],
    })

    async function readPortfolio() {
      vi.useFakeTimers({ shouldAdvanceTime: true })
      fireEvent.change(screen.getByLabelText('포트폴리오 파일'), { target: { files: [pdf()] } })
      fireEvent.click(screen.getByRole('button', { name: '파일 읽기' }))
      expect(await screen.findByText(/파일을 읽고 있어요/)).toBeInTheDocument()
      await act(() => vi.advanceTimersByTimeAsync(2000))
      await screen.findByRole('region', { name: '포트폴리오 1쪽' })
    }

    it('쪽마다 문서로 보이고, 고친 글을 보내며, 필수인 프로젝트 칸을 대신한다', async () => {
      const { appended, bodies, onSubmitted } = renderForm(required, { reading: done })
      await toWriting()
      type('지원 동기', '답')
      await readPortfolio()

      const first = screen.getByRole('region', { name: '포트폴리오 1쪽' })
      expect(within(first).getByRole('heading', { name: '정산 배치' })).toBeInTheDocument()
      expect(within(first).getByRole('figure', { name: '그림 설명' })).toHaveTextContent('흐름도.')
      expect(screen.queryByText(/빈 필수 칸/)).not.toBeInTheDocument()

      fireEvent.click(screen.getByRole('button', { name: '포트폴리오 1쪽 고치기' }))
      type('포트폴리오 1쪽 글', '## 정산 배치 개편')
      fireEvent.click(screen.getByRole('button', { name: '포트폴리오 1쪽 다 고쳤어요' }))
      expect(screen.getByRole('heading', { name: '정산 배치 개편' })).toBeInTheDocument()
      fireEvent.click(screen.getByRole('button', { name: '포트폴리오 2쪽 고치기' }))
      type('포트폴리오 2쪽 글', ' ')
      submit()

      await waitFor(() => expect(onSubmitted).toHaveBeenCalled())
      expect(sentContent(appended).documents).toEqual([
        { type: 'PORTFOLIO', pages: [{ number: 1, text: '## 정산 배치 개편' }] },
      ])
      // 확인 대화에는 문서를 보내지 않는다
      expect(JSON.stringify(bodies)).not.toContain('정산 배치')
    })

    it('원본 보기는 올린 파일의 같은 쪽을 새 탭으로 연다', async () => {
      const open = vi.spyOn(window, 'open').mockReturnValue(null)
      URL.createObjectURL = vi.fn(() => 'blob:test')
      URL.revokeObjectURL = vi.fn()
      renderForm(required, { reading: done })
      await toWriting()
      await readPortfolio()

      fireEvent.click(screen.getByRole('button', { name: '포트폴리오 2쪽 원본 보기' }))

      expect(open).toHaveBeenCalledWith('blob:test#page=2', '_blank', 'noopener')
    })

    it('파일을 다른 파일로 바꾸면 앞 파일의 문서를 지운다', async () => {
      renderForm(required, { reading: done })
      await toWriting()
      await readPortfolio()

      fireEvent.change(screen.getByLabelText('포트폴리오 파일'), { target: { files: [pdf()] } })

      expect(screen.queryByRole('region', { name: '포트폴리오 1쪽' })).not.toBeInTheDocument()
      expect(screen.getByText(/빈 필수 칸/)).toBeInTheDocument()
    })
  })

  it('AI가 쓴 그림 설명 줄만 칠하고, 그 줄을 지우면 표시도 없앤다', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const slots = structuredClone(READ.slots)!
    const figure = '[이력서 1쪽 그림 설명] 흐름도.'
    slots.careers[0].lines = [
      { id: 'l1', text: '주문 API를 만들었습니다.' },
      { id: 'l2', text: figure },
    ]
    renderForm(spec(), { reading: [{ ...READ, slots }] })
    await toWriting()
    fireEvent.change(screen.getByLabelText('이력서 파일'), { target: { files: [pdf()] } })
    fireEvent.click(screen.getByRole('button', { name: '파일 읽기' }))
    await act(() => vi.advanceTimersByTimeAsync(2000))

    const painted = () =>
      [...document.querySelectorAll('[data-figure-line]')].map((line) => line.textContent)
    expect(await screen.findByText('AI가 쓴 설명')).toBeInTheDocument()
    expect(painted()).toEqual([`- ${figure}`])

    fireEvent.change(screen.getByLabelText('경력 1 한 일'), {
      target: { value: '- 주문 API를 만들었습니다.' },
    })
    expect(painted()).toEqual([])
    expect(screen.queryByText('AI가 쓴 설명')).not.toBeInTheDocument()
  })

  it('읽는 동안 칸과 제출을 잠그고, 끝나면 칸을 채운 뒤 질문을 띄운다', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const { bodies, appended, onSubmitted } = renderForm(spec(), {
      turns: [{ reply: INTRO }, asked],
    })
    await toWriting()
    fireEvent.change(screen.getByLabelText('이력서 파일'), { target: { files: [pdf()] } })
    fireEvent.click(screen.getByRole('button', { name: '파일 읽기' }))

    expect(await screen.findByText(/파일을 읽고 있어요/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '제출하기' })).toBeDisabled()
    expect(screen.getByLabelText('AI 확인 입력')).toBeDisabled()
    expect(screen.queryByRole('button', { name: '경력 추가' })).not.toBeInTheDocument()
    expect(screen.getByLabelText('지원 동기')).toBeEnabled()

    await act(() => vi.advanceTimersByTimeAsync(2000))
    expect(await screen.findByText(asked.reply!)).toBeInTheDocument()
    expect(screen.getByLabelText('경력 1 회사')).toHaveValue('다온커머스')
    expect(screen.getByText('이력서 1쪽')).toBeInTheDocument()
    // 값이 없는 직무는 숨기고 추가 단추로 연다
    expect(screen.queryByLabelText('경력 1 직무')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '경력 1 직무 추가' }))
    expect(screen.getByLabelText('경력 1 직무')).toBeInTheDocument()

    expect(bodies[1]).toMatchObject({ readingId: 'r1', input: { kind: 'START' } })
    const card = within(screen.getByRole('region', { name: '질문' }))
    expect(card.getByText('1/1')).toBeInTheDocument()
    expect(card.getByText('원문 · 이력서 1쪽')).toBeInTheDocument()
    expect(screen.getByLabelText('경력 1 시작')).toHaveClass('ring-ai')
    expect(screen.getByText('남은 질문 1개 · 빈 필수 칸 1개')).toBeInTheDocument()
    type('지원 동기', '답')
    submit()

    await waitFor(() => expect(onSubmitted).toHaveBeenCalled())
    expect(appended()).toContainEqual(['readingId', 'r1'])
    expect((sentContent(appended).careers as unknown[])[0]).toMatchObject({
      company: '다온커머스',
      start: '2023.02',
      end: null,
      lines: ['정산 API 개발'],
      source: { kind: 'RESUME', pages: [1] },
    })
  })

  it('질문 카드의 번호를 누르면 고른 번호를 보내고 AI가 바꾼 칸을 초록으로 보인다', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const { bodies } = renderForm(spec(), {
      turns: [
        { reply: INTRO },
        asked,
        {
          reply: '고쳤어요.',
          ops: [{ op: 'set', card: 'c1', field: 'start', value: '2023.03' }],
          resolved: ['d1'],
        },
      ],
    })
    await toWriting()
    await readResume()
    fireEvent.click(await screen.findByRole('button', { name: /2023\.03/ }))

    expect(await screen.findByText('고쳤어요.')).toBeInTheDocument()
    expect(bodies[2]).toMatchObject({ input: { kind: 'PICK', choices: [2] } })
    expect(screen.getByText('2. 2023.03')).toBeInTheDocument()
    expect(screen.getByLabelText('경력 1 시작')).toHaveValue('2023.03')
    expect(screen.getByLabelText('경력 1 시작')).toHaveClass('bg-pass')
    expect(screen.queryByRole('region', { name: '질문' })).not.toBeInTheDocument()
  })

  it('칸에 이미 내용이 있으면 파일 내용으로 바꿀지 묻는다', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    renderForm(spec())
    await toWriting()
    fireEvent.click(screen.getByRole('button', { name: '경력 추가' }))
    type('경력 1 회사', '한빛정보시스템')
    type('지원 동기', '그대로 둘 답')
    await readResume()

    const dialog = await screen.findByRole('alertdialog')
    expect(
      within(dialog).getByText('지원서 칸과 문서를 파일 내용으로 바꿀까요?'),
    ).toBeInTheDocument()
    fireEvent.click(within(dialog).getByRole('button', { name: '바꾸기' }))

    await waitFor(() => expect(screen.getByLabelText('경력 1 회사')).toHaveValue('다온커머스'))
    expect(screen.queryByLabelText('경력 2 회사')).not.toBeInTheDocument()
    expect(screen.getByLabelText('지원 동기')).toHaveValue('그대로 둘 답')
  })

  it('파일을 골라도 바로 읽지 않고, 파일 읽기를 눌러야 고른 파일을 함께 읽는다', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    renderForm(spec())
    await toWriting()
    const button = () => screen.getByRole('button', { name: '파일 읽기' })
    expect(button()).toBeDisabled()
    expect(button()).not.toHaveClass('bg-ai')

    fireEvent.change(screen.getByLabelText('이력서 파일'), { target: { files: [pdf()] } })
    fireEvent.change(screen.getByLabelText('포트폴리오 파일'), { target: { files: [pdf()] } })
    expect(screen.queryByText(/파일을 읽고 있어요/)).not.toBeInTheDocument()
    expect(button()).toBeEnabled()
    // 누를 수 있으면 AI 색으로 채워 눈에 띄게 한다
    expect(button()).toHaveClass('bg-ai')

    fireEvent.click(button())
    expect(await screen.findByText(/파일을 읽고 있어요/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '읽는 중…' })).toBeDisabled()
    await act(() => vi.advanceTimersByTimeAsync(2000))
    await waitFor(() => expect(screen.getByLabelText('경력 1 회사')).toHaveValue('다온커머스'))
    // 읽은 파일이 그대로면 다시 누르지 못하고, 파일을 바꾸면 다시 누를 수 있다
    expect(button()).toBeDisabled()
    fireEvent.change(screen.getByLabelText('이력서 파일'), { target: { files: [pdf()] } })
    expect(button()).toBeEnabled()
  })

  it('파일을 빼면 그 파일에서 온 카드를 지우고 다른 카드는 둔다', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    renderForm(spec())
    await toWriting()
    await readResume()
    expect(await screen.findByText('이력서 1쪽')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '경력 추가' }))
    type('경력 2 회사', '한빛정보시스템')

    fireEvent.click(screen.getByRole('button', { name: '빼기' }))
    expect(screen.queryByText('이력서 1쪽')).not.toBeInTheDocument()
    expect(screen.getByLabelText('경력 1 회사')).toHaveValue('한빛정보시스템')
    expect(screen.queryByLabelText('경력 2 회사')).not.toBeInTheDocument()
  })

  it('읽지 못하면 알리고 대화나 직접 입력으로 채우게 한다', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    renderForm(spec(), { reading: { ...READ, status: 'FAILED', documents: [], slots: null } })
    await toWriting()
    await readResume()

    expect(
      await screen.findByText('파일을 읽지 못했어요. 대화나 직접 입력으로 채워 주세요.'),
    ).toBeInTheDocument()
    expect(screen.getByText(INTRO)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '경력 추가' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '제출하기' })).toBeEnabled()
  })

  it('확인 대화의 보내기를 눌러도 지원서를 제출하지 않는다', async () => {
    const { bodies } = renderForm(spec(), { turns: [{ reply: INTRO }, { reply: '확인했어요.' }] })
    await toWriting()
    // 폼 안에 폼이 있으면 브라우저가 페이지를 새로 불러와 적은 내용이 사라진다
    expect(document.querySelector('form form')).toBeNull()
    type('AI 확인 입력', '경력이 없어요')
    fireEvent.click(screen.getByRole('button', { name: '보내기' }))

    expect(await screen.findByText('확인했어요.')).toBeInTheDocument()
    expect(bodies[1]).toMatchObject({ input: { kind: 'MESSAGE', text: '경력이 없어요' } })
    // 제출을 시도했다면 빈 필수 칸이 오류로 표시된다
    expect(screen.getByLabelText('지원 동기')).not.toHaveAttribute('aria-invalid', 'true')
  })

  it('대화로 채운 카드는 출처를 대화로 적는다', async () => {
    const { bodies } = renderForm(spec(), {
      turns: [
        { reply: INTRO },
        {
          reply: '경력에 넣었어요.',
          ops: [
            {
              op: 'addCard',
              career: {
                id: 'c1',
                company: '다온커머스',
                role: '서버 개발',
                start: '2023.03',
                end: null,
                current: true,
                lines: [],
                source: { kind: 'CHAT', pages: [] },
              },
            },
          ],
        },
      ],
    })
    await toWriting()
    type('지원 동기', '쓰던 답')
    say('다온커머스에서 2023년 3월부터 서버 개발해요')

    expect(await screen.findByText('경력에 넣었어요.')).toBeInTheDocument()
    expect(bodies[1]).toMatchObject({
      input: { kind: 'MESSAGE', text: '다온커머스에서 2023년 3월부터 서버 개발해요' },
      answers: [{ questionId: 'q1', text: '쓰던 답' }],
    })
    expect(screen.getByLabelText('경력 1 회사')).toHaveValue('다온커머스')
    expect(screen.getByText('대화')).toBeInTheDocument()
  })

  it('대화를 잃었으면 답한 질문을 빼고 다시 연 뒤 보낸 글을 다시 보낸다', async () => {
    const { bodies } = renderForm(spec(), {
      turns: [
        { reply: INTRO },
        { sessionLost: true },
        { reply: '다시 연 인사' },
        { reply: '알겠어요.' },
      ],
    })
    await toWriting()
    say('안녕하세요')

    expect(await screen.findByText('알겠어요.')).toBeInTheDocument()
    expect(bodies.map((body) => body.input)).toEqual([
      { kind: 'START' },
      { kind: 'MESSAGE', text: '안녕하세요' },
      { kind: 'START', resolved: [] },
      { kind: 'MESSAGE', text: '안녕하세요' },
    ])
    expect(screen.queryByText('다시 연 인사')).not.toBeInTheDocument()
  })

  it('대화를 잃었으면 파일에서 찾은 질문의 고르기는 다시 연 뒤 다시 보낸다', async () => {
    const { bodies } = renderForm(spec(), {
      turns: [
        asked,
        { sessionLost: true },
        { ...asked, reply: '다시 연 인사' },
        { reply: '고쳤어요.' },
      ],
    })
    await toWriting(asked.reply)
    fireEvent.click(screen.getByRole('button', { name: /2023\.03/ }))

    expect(await screen.findByText('고쳤어요.')).toBeInTheDocument()
    expect(bodies.map((body) => body.input)).toEqual([
      { kind: 'START' },
      { kind: 'PICK', choices: [2] },
      { kind: 'START', resolved: [] },
      { kind: 'PICK', choices: [2] },
    ])
  })
})

describe('수정안 카드', () => {
  const edit = (id: string, before: string, after: string): IntakeEdit => ({
    id,
    place: '지원 동기',
    before,
    after,
    target: 'answers.q1',
  })
  const E1 = edit('e1', '써버를', '서버를')
  const E2 = edit('e2', '하고싶습니다', '하고 싶습니다')
  const E3 = edit('e3', '겅험', '경험')
  const found = (edits: IntakeEdit[]): Partial<IntakeTurnResult> => ({
    reply: `오타 ${edits.length}곳을 찾았어요.`,
    question: {
      id: 'x1',
      text: '고칠 곳을 골라 주세요.',
      quote: null,
      options: [],
      free: true,
      multiple: false,
      targets: ['answers.q1'],
      index: 0,
      total: 0,
      edits,
    },
  })
  const region = () => screen.getByRole('region', { name: '수정안' })

  it('처음 열면 오타 확인을 예시로 보인다', async () => {
    renderForm(spec())
    await toWriting()

    fireEvent.click(screen.getByRole('button', { name: '오타 확인해 줘' }))
    expect(screen.getByLabelText('AI 확인 입력')).toHaveValue('오타 확인해 줘')
  })

  it('[수정]은 그 번호를, [모두 수정]은 남은 모든 번호를 고르기로 보내고 대화에 남긴다', async () => {
    const { bodies } = renderForm(spec(), {
      turns: [
        { reply: INTRO },
        found([E1, E2, E3]),
        { reply: '1번을 고쳤어요.', question: found([E2, E3]).question },
        { reply: '모두 고쳤어요.' },
      ],
    })
    await toWriting()
    say('오타 확인해 줘')
    fireEvent.click(
      within(await screen.findByRole('region', { name: '수정안' })).getByRole('button', {
        name: '1번 수정',
      }),
    )

    expect(await screen.findByText('1번을 고쳤어요.')).toBeInTheDocument()
    expect(screen.getByText('1번 수정')).toBeInTheDocument()
    expect(bodies[2].input).toEqual({ kind: 'PICK', choices: [1] })
    expect(within(region()).getAllByRole('listitem')[0]).toHaveTextContent('하고싶습니다')
    fireEvent.click(within(region()).getByRole('button', { name: '모두 수정' }))

    expect(await screen.findByText('모두 고쳤어요.')).toBeInTheDocument()
    expect(screen.getByText('모두 수정')).toBeInTheDocument()
    expect(bodies[3].input).toEqual({ kind: 'PICK', choices: [1, 2] })
    expect(screen.queryByRole('region', { name: '수정안' })).not.toBeInTheDocument()
  })

  it('[모두 수정]은 10개까지만 고른다', async () => {
    const many = Array.from({ length: 11 }, (_, index) => edit(`e${index + 1}`, '써버를', '서버를'))
    const { bodies } = renderForm(spec(), {
      turns: [{ reply: INTRO }, found(many), { reply: '고쳤어요.' }],
    })
    await toWriting()
    say('오타 확인해 줘')
    fireEvent.click(
      within(await screen.findByRole('region', { name: '수정안' })).getByRole('button', {
        name: '모두 수정',
      }),
    )

    expect(await screen.findByText('고쳤어요.')).toBeInTheDocument()
    expect(bodies[2].input).toEqual({ kind: 'PICK', choices: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10] })
  })

  it('[그만 볼게요]는 닫기를 보내고 대화에 남긴다', async () => {
    const { bodies } = renderForm(spec(), {
      turns: [{ reply: INTRO }, found([E1]), { reply: '다른 것도 도와드릴게요.' }],
    })
    await toWriting()
    say('오타 확인해 줘')
    fireEvent.click(
      within(await screen.findByRole('region', { name: '수정안' })).getByRole('button', {
        name: '그만 볼게요',
      }),
    )

    expect(await screen.findByText('다른 것도 도와드릴게요.')).toBeInTheDocument()
    expect(screen.getByText('그만 볼게요')).toBeInTheDocument()
    expect(bodies[2].input).toEqual({ kind: 'DISMISS' })
  })

  it('대화를 잃었으면 대화 중에 생긴 질문의 고르기와 닫기는 다시 보내지 않고 다시 말해 달라고 한다', async () => {
    const lost = '대화가 끊겨서 방금 고른 것은 반영하지 못했어요. 다시 말씀해 주세요.'
    const { bodies } = renderForm(spec(), {
      turns: [
        { reply: INTRO },
        found([E1, E2]),
        { sessionLost: true },
        { ...asked, reply: '다시 연 인사' },
        found([E1, E2]),
        { sessionLost: true },
        { reply: '다시 연 인사' },
      ],
    })
    await toWriting()
    say('오타 확인해 줘')
    fireEvent.click(
      within(await screen.findByRole('region', { name: '수정안' })).getByRole('button', {
        name: '2번 수정',
      }),
    )

    expect(await screen.findByText(lost)).toBeInTheDocument()
    expect(screen.queryByText('다시 연 인사')).not.toBeInTheDocument()
    expect(
      within(screen.getByRole('region', { name: '질문' })).getByText('1/1'),
    ).toBeInTheDocument()
    expect(bodies.map((body) => body.input)).toEqual([
      { kind: 'START' },
      { kind: 'MESSAGE', text: '오타 확인해 줘' },
      { kind: 'PICK', choices: [2] },
      { kind: 'START', resolved: [] },
    ])

    say('오타 확인해 줘')
    fireEvent.click(
      within(await screen.findByRole('region', { name: '수정안' })).getByRole('button', {
        name: '그만 볼게요',
      }),
    )

    await waitFor(() => expect(screen.getAllByText(lost)).toHaveLength(2))
    expect(bodies.slice(4).map((body) => body.input)).toEqual([
      { kind: 'MESSAGE', text: '오타 확인해 줘' },
      { kind: 'DISMISS' },
      { kind: 'START', resolved: [] },
    ])
  })
})

describe('파일에서 다시 찾기 예시', () => {
  const both: ReadingStatus = {
    ...READ,
    documents: [
      { type: 'RESUME', pages: 2, read: true },
      { type: 'PORTFOLIO', pages: 3, read: true },
    ],
  }
  const search = (file: string) => ({ name: `${file}에서 ○○ 부분 다시 찾아 줘` })
  const fromScratch = { name: '경력이 없어요. 프로젝트부터 적을게요' }

  it('읽은 파일이 있을 때만 다시 찾는 예시를 보이고, 처음부터 적는 예시는 뺀다', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    renderForm(spec(), { reading: both })
    await toWriting()
    expect(screen.queryByRole('button', { name: /다시 찾아 줘/ })).not.toBeInTheDocument()
    expect(screen.getByRole('button', fromScratch)).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('이력서 파일'), { target: { files: [pdf()] } })
    fireEvent.change(screen.getByLabelText('포트폴리오 파일'), { target: { files: [pdf()] } })
    expect(screen.queryByRole('button', { name: /다시 찾아 줘/ })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '파일 읽기' }))
    expect(await screen.findByText(/파일을 읽고 있어요/)).toBeInTheDocument()
    await act(() => vi.advanceTimersByTimeAsync(2000))

    fireEvent.click(await screen.findByRole('button', search('포트폴리오')))
    expect(screen.getByLabelText('AI 확인 입력')).toHaveValue('포트폴리오에서 ○○ 부분 다시 찾아 줘')
    expect(screen.queryByRole('button', fromScratch)).not.toBeInTheDocument()
    expect(
      screen.getAllByRole('button', { name: /다시 찾아 줘|오타|초안|함께|하고 있어요/ }),
    ).toHaveLength(5)
  })

  it('이력서만 읽었으면 이력서에서 찾는 예시이고, 그 파일을 빼면 예시도 뺀다', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    renderForm(spec())
    await toWriting()
    await readResume()

    expect(await screen.findByRole('button', search('이력서'))).toBeInTheDocument()
    expect(screen.queryByRole('button', search('포트폴리오'))).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '빼기' }))
    expect(screen.queryByRole('button', { name: /다시 찾아 줘/ })).not.toBeInTheDocument()
  })

  it('읽지 못한 파일은 다시 찾는 예시를 보이지 않는다', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    renderForm(spec(), {
      reading: {
        ...both,
        documents: [
          { type: 'RESUME', pages: 2, read: true },
          { type: 'PORTFOLIO', pages: 3, read: false },
        ],
      },
    })
    await toWriting()
    fireEvent.change(screen.getByLabelText('포트폴리오 파일'), { target: { files: [pdf()] } })
    fireEvent.click(screen.getByRole('button', { name: '파일 읽기' }))
    expect(await screen.findByText(/파일을 읽고 있어요/)).toBeInTheDocument()
    await act(() => vi.advanceTimersByTimeAsync(2000))

    expect(await screen.findByRole('button', { name: '오타 확인해 줘' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /다시 찾아 줘/ })).not.toBeInTheDocument()
  })
})
