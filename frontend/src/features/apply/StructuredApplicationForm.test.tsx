import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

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
      section('CERTIFICATE'),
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
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

/** 지원서를 그린다. 보낸 요청 경로와 FormData에 넣은 값을 돌려준다 */
function renderForm(form: ApplicationFormSpec, blind = false) {
  const requests: string[] = []
  const append = vi.spyOn(FormData.prototype, 'append')
  /** FormData에 넣은 이름과 값 */
  const appended = () => append.mock.calls as [string, unknown][]
  vi.stubGlobal('fetch', (input: Request | string) => {
    const url = typeof input === 'string' ? input : input.url
    if (url.endsWith('/csrf')) {
      return Promise.resolve(Response.json({ token: 'test', headerName: 'X-CSRF-TOKEN' }))
    }
    requests.push(new URL(url, 'http://localhost').pathname)
    if (url.includes('/school-check')) return Promise.resolve(Response.json({ documents: [] }))
    return Promise.resolve(
      Response.json(
        {
          applicationNo: 1,
          name: '정유민',
          companyName: '테스트 기업',
          postingTitle: '백엔드 개발자',
        },
        { status: 201 },
      ),
    )
  })
  const onSubmitted = vi.fn()
  render(
    <QueryClientProvider client={new QueryClient()}>
      <StructuredApplicationForm
        posting={posting(form, blind)}
        form={form}
        onSubmitted={onSubmitted}
      />
    </QueryClientProvider>,
  )
  return { requests, appended, onSubmitted }
}

function fillBasicAndConsent() {
  fireEvent.change(screen.getByLabelText('이름'), { target: { value: '정유민' } })
  fireEvent.change(screen.getByLabelText('이메일'), { target: { value: 'a@example.com' } })
  fireEvent.change(screen.getByLabelText('연락처'), { target: { value: '010-0000-0000' } })
  fireEvent.click(screen.getByRole('checkbox', { name: '개인정보 수집·이용에 동의합니다.' }))
  fireEvent.click(screen.getByRole('checkbox', { name: 'AI 활용 안내를 확인했습니다.' }))
}

function type(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } })
}

function submit() {
  fireEvent.click(screen.getByRole('button', { name: '제출하기' }))
}

function sentContent(appended: () => [string, unknown][]) {
  const content = appended().find(([name]) => name === 'content')?.[1]
  return JSON.parse(String(content)) as Record<string, unknown>
}

describe('공통 칸 지원서', () => {
  it('구성 순서대로 켠 칸만 보인다', () => {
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

    const titles = screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent ?? '')
    const order = ['프로젝트', '경력', '자격'].map((label) =>
      titles.findIndex((title) => title.startsWith(label)),
    )
    expect(order).not.toContain(-1)
    expect(order).toEqual([...order].sort((a, b) => a - b))
    expect(titles.some((title) => title.startsWith('학력'))).toBe(false)
    const progress = within(screen.getByRole('complementary'))
      .getAllByRole('listitem')
      .map((item) => item.textContent ?? '')
    expect(progress.findIndex((item) => item.startsWith('프로젝트'))).toBeLessThan(
      progress.findIndex((item) => item.startsWith('경력')),
    )
    expect(progress.some((item) => item.startsWith('학력'))).toBe(false)
  })

  it('채운 칸과 문항 답을 content로 보내고 이력서 · 자기소개서 파일은 보내지 않는다', async () => {
    const { appended, requests, onSubmitted } = renderForm(spec())
    fillBasicAndConsent()
    fireEvent.click(screen.getByRole('button', { name: '경력 추가' }))
    type('경력 1 회사', '한빛정보시스템')
    type('경력 1 직무', '백엔드 개발')
    type('경력 1 시작', '2021.03')
    fireEvent.click(screen.getByRole('checkbox', { name: '경력 1 재직 중' }))
    type('경력 1 한 일 1', '주문 서버 개발')
    type('지원 동기', '정산 배치를 다시 만든 경험을 살리고 싶어요.')
    submit()

    await waitFor(() => expect(onSubmitted).toHaveBeenCalled())
    expect(requests).toEqual(['/api/public/postings/posting-1/applications'])
    expect(sentContent(appended)).toEqual({
      careers: [
        {
          company: '한빛정보시스템',
          role: '백엔드 개발',
          start: '2021.03',
          end: null,
          lines: ['주문 서버 개발'],
        },
      ],
      projects: [],
      education: [],
      certificates: [],
      answers: [{ questionId: 'q1', text: '정산 배치를 다시 만든 경험을 살리고 싶어요.' }],
    })
    const names = appended().map(([name]) => name)
    expect(names).not.toContain('resume')
    expect(names).not.toContain('coverLetter')
  })

  it('프로젝트의 기술 · 도구와 진행 중을 보낸다', async () => {
    const { appended, onSubmitted } = renderForm(spec())
    fillBasicAndConsent()
    fireEvent.click(screen.getByRole('button', { name: '프로젝트 추가' }))
    type('프로젝트 1 이름', '정산 배치 재작성')
    type('프로젝트 1 시작', '2024.01')
    fireEvent.click(screen.getByRole('checkbox', { name: '프로젝트 1 진행 중' }))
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
      },
    ])
  })

  it('필수 칸을 비우고 제출하면 보내지 않고 그 칸으로 이동한다', async () => {
    const { requests } = renderForm(
      spec({
        sections: [
          section('CAREER', { required: true }),
          section('PROJECT'),
          section('EDUCATION', { enabled: false }),
          section('CERTIFICATE'),
        ],
      }),
    )
    fillBasicAndConsent()
    type('지원 동기', '답')
    submit()

    const career = document.getElementById('apply-career')!
    expect(await within(career).findByText('필수 항목이에요.')).toBeInTheDocument()
    expect(scrolled[0]).toBe('apply-career')
    expect(requests).toEqual([])
  })

  it('문항 답이 길이를 넘으면 알리고 제출하지 않는다', async () => {
    const { requests } = renderForm(spec())
    fillBasicAndConsent()
    type('지원 동기', '가'.repeat(501))

    expect(screen.getByText('500자까지 쓸 수 있어요.')).toBeInTheDocument()
    submit()
    await waitFor(() => expect(scrolled[0]).toBe('apply-answers'))
    expect(requests).toEqual([])
  })

  it('기술 · 도구 칸은 구성에서 켠 때만 보인다', () => {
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
    fireEvent.click(screen.getByRole('button', { name: '프로젝트 추가' }))

    expect(screen.getByLabelText('프로젝트 1 이름')).toBeInTheDocument()
    expect(screen.queryByLabelText('프로젝트 1 기술 · 도구')).not.toBeInTheDocument()
  })

  it('파일을 받지 않으면 파일 칸이 없다', () => {
    renderForm(spec({ files: 'NONE' }))
    expect(screen.queryByLabelText('이력서 파일')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('포트폴리오 파일')).not.toBeInTheDocument()
  })

  it('파일 칸에 올린 파일은 원본으로만 남는다고 알린다', () => {
    renderForm(spec())
    expect(
      screen.getByText('올린 파일은 원본으로 보관해요. 경력과 프로젝트는 위 칸에 적어 주세요.'),
    ).toBeInTheDocument()
  })

  it('파일이 필수면 하나 이상 올려야 제출한다', async () => {
    const { requests } = renderForm(spec({ files: 'REQUIRED' }))
    fillBasicAndConsent()
    type('지원 동기', '답')
    submit()

    expect(
      await screen.findByText('이력서나 포트폴리오 파일을 하나 이상 올려 주세요.'),
    ).toBeInTheDocument()
    expect(requests).toEqual([])
  })

  it('블라인드 공고는 올린 파일이 있을 때만 학교 이름을 확인한다', async () => {
    const withoutFile = renderForm(spec(), true)
    fillBasicAndConsent()
    type('지원 동기', '답')
    submit()
    await waitFor(() => expect(withoutFile.onSubmitted).toHaveBeenCalled())
    expect(withoutFile.requests).toEqual(['/api/public/postings/posting-1/applications'])
  })

  it('블라인드 공고에 파일을 올리면 제출 전에 학교 이름을 확인한다', async () => {
    const result = renderForm(spec(), true)
    fillBasicAndConsent()
    type('지원 동기', '답')
    const pdf = new File(['%PDF'], '이력서.pdf', { type: 'application/pdf' })
    fireEvent.change(screen.getByLabelText('이력서 파일'), { target: { files: [pdf] } })
    submit()
    await waitFor(() => expect(result.onSubmitted).toHaveBeenCalled())
    expect(result.requests).toEqual([
      '/api/public/postings/posting-1/applications/school-check',
      '/api/public/postings/posting-1/applications',
    ])
    expect(result.appended()).toContainEqual(['resume', pdf])
  })

  it('기본 구성의 회사 문항을 모두 보인다', () => {
    renderForm(DEFAULT_APPLICATION_FORM)
    for (const question of DEFAULT_APPLICATION_FORM.questions) {
      expect(screen.getByLabelText(question.text)).toBeInTheDocument()
    }
  })
})
