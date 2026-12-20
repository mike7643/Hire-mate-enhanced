import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { toast } from 'sonner'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { TooltipProvider } from '@/components/ui/tooltip'
import { DEFAULT_APPLICATION_FORM } from '@/features/posting/applicationForm'
import { postingKeys, type Posting } from '@/features/posting/api'
import { initialPoster } from '@/features/posting/poster-design'
import { resetCsrf } from '@/lib/api/client'
import { PostingEditorPage } from '@/pages/hr/PostingEditorPage'
import { chooseImportance } from '@/test/importance'

const posting: Posting = {
  postingId: 'posting-1',
  recruitmentId: 'recruitment-1',
  companyName: '테스트 기업',
  status: 'DRAFT',
  content: {
    title: '백엔드 개발자',
    jobCategory: '',
    career: '',
    employmentType: '',
    location: '',
    intro: '',
    duties: ['결제 개발'],
    qualifications: ['Java 3년 이상', '대용량 처리'],
    preferred: ['Kafka 운영', '오픈소스 기여'],
    benefits: [],
    roles: [],
    blind: false,
    headcount: null,
    position: '',
    education: '',
    workHours: '',
    salary: '',
  },
  notices: [],
  stages: [],
  documents: [],
  openAt: null,
  closeAt: null,
  publishedAt: null,
  closedAt: null,
  suggestion: null,
  poster: initialPoster(),
  required: { qualifications: [], preferred: [] },
  applicationForm: DEFAULT_APPLICATION_FORM,
  criteriaConfirmed: true,
  evaluation: {
    areas: null,
    companyAreas: { qualification: 50, preference: 20, talent: 30 },
    qualifications: { high: [], low: [] },
    preferred: { high: [], low: [] },
  },
}

beforeEach(() => {
  resetCsrf()
  sessionStorage.clear()
  Element.prototype.scrollIntoView = vi.fn()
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
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

function renderEditor(base: Posting = posting, applied: Posting = base) {
  const puts: Record<string, unknown>[] = []
  vi.stubGlobal('fetch', async (input: Request | string) => {
    const request =
      typeof input === 'string' ? new Request(new URL(input, 'http://localhost')) : input
    if (request.url.endsWith('/csrf'))
      return Response.json({ token: 'test', headerName: 'X-CSRF-TOKEN' })
    if (request.url.endsWith('/suggestion/apply')) return Response.json(applied)
    if (request.method === 'PUT') {
      const body = (await request.json()) as Record<string, unknown>
      puts.push(body)
      // 서버처럼 저장한 필수 표시와 중요도를 돌려준다
      return Response.json({
        ...base,
        required: {
          qualifications: body.requiredQualifications,
          preferred: body.requiredPreferred,
        },
        evaluation: { ...base.evaluation, ...(body.evaluation as object) },
      })
    }
    throw new Error(`Unexpected request: ${request.method} ${request.url}`)
  })
  const query = new QueryClient({
    defaultOptions: { queries: { staleTime: Infinity, retry: false } },
  })
  query.setQueryData(postingKeys.posting(base.recruitmentId), base)
  const router = createMemoryRouter(
    [{ path: '/hr/recruitments/:recruitmentId/posting', element: <PostingEditorPage /> }],
    { initialEntries: [`/hr/recruitments/${base.recruitmentId}/posting`] },
  )
  render(
    <QueryClientProvider client={query}>
      <TooltipProvider>
        <RouterProvider router={router} />
      </TooltipProvider>
    </QueryClientProvider>,
  )
  return puts
}

const save = () => fireEvent.click(screen.getByRole('button', { name: '임시 저장' }))
const setWeight = (name: string, value: string) =>
  fireEvent.change(screen.getByRole('spinbutton', { name }), { target: { value } })

describe('공고 줄 중요도', () => {
  it('우대 사항에는 필수가 없고, 높음은 면접 질문이 참고하는 표시로도 저장한다', async () => {
    const puts = renderEditor()
    expect(
      screen.queryByRole('button', { name: '우대 사항 1번 서류 필수 조건' }),
    ).not.toBeInTheDocument()

    chooseImportance('우대 사항 1번 중요도', '높음')
    chooseImportance('우대 사항 2번 중요도', '낮음')
    chooseImportance('자격 요건 2번 중요도', '높음')
    save()

    await waitFor(() => expect(puts).toHaveLength(1))
    expect(puts[0]).toMatchObject({
      requiredQualifications: [],
      requiredPreferred: ['Kafka 운영'],
      evaluation: {
        areas: null,
        qualifications: { high: ['대용량 처리'], low: [] },
        preferred: { high: ['Kafka 운영'], low: ['오픈소스 기여'] },
      },
    })
    // 저장한 뒤에는 저장하지 않은 편집이 남지 않는다
    await waitFor(() => expect(screen.getByRole('button', { name: '임시 저장' })).toBeDisabled())
    expect(screen.queryByText(/변경 내용은 이 탭에 임시 보관돼요/)).not.toBeInTheDocument()
  })

  it('자격 요건을 필수로 켜면 중요도를 지우고, 끄면 보통으로 돌아온다', async () => {
    const puts = renderEditor()
    const label = '자격 요건 2번 중요도'
    const required = screen.getByRole('button', { name: '자격 요건 2번 서류 필수 조건' })
    chooseImportance(label, '높음')

    fireEvent.click(required)
    expect(screen.queryByRole('combobox', { name: label })).not.toBeInTheDocument()
    fireEvent.click(required)
    expect(screen.getByRole('combobox', { name: label })).toHaveTextContent('보통')
    fireEvent.click(required)
    save()

    await waitFor(() => expect(puts).toHaveLength(1))
    expect(puts[0]).toMatchObject({
      requiredQualifications: ['대용량 처리'],
      evaluation: { qualifications: { high: [], low: [] } },
    })
  })

  it('줄을 고치면 중요도가 고친 줄을 따라간다', () => {
    renderEditor()
    chooseImportance('우대 사항 1번 중요도', '높음')
    fireEvent.change(screen.getByRole('textbox', { name: '우대 사항 1' }), {
      target: { value: 'Kafka 운영 2년' },
    })
    expect(screen.getByRole('combobox', { name: '우대 사항 1번 중요도' })).toHaveTextContent('높음')
  })

  it('AI 수정안으로 바뀐 줄은 보통으로 돌아가고 몇 개인지 알린다', async () => {
    const evaluation = posting.evaluation!
    const base: Posting = {
      ...posting,
      required: { qualifications: [], preferred: ['Kafka 운영'] },
      evaluation: { ...evaluation, preferred: { high: ['Kafka 운영'], low: ['오픈소스 기여'] } },
      suggestion: {
        content: { ...posting.content, preferred: ['Kafka 운영 2년', '오픈소스 기여'] },
        stages: null,
        documents: null,
        changedFields: ['preferred'],
      },
    }
    renderEditor(base, {
      ...base,
      suggestion: null,
      content: base.suggestion!.content,
      required: { qualifications: [], preferred: [] },
      evaluation: { ...evaluation, preferred: { high: [], low: ['오픈소스 기여'] } },
    })

    const info = vi.spyOn(toast, 'info')
    fireEvent.click(screen.getByRole('button', { name: '모두 적용' }))

    await waitFor(() =>
      expect(info).toHaveBeenCalledWith(
        'AI가 바꾼 줄의 중요도 1개가 보통으로 돌아갔어요. 필요하면 다시 골라 주세요.',
      ),
    )
    expect(info).toHaveBeenCalledTimes(1)
    expect(screen.getByRole('combobox', { name: '우대 사항 1번 중요도' })).toHaveTextContent('보통')
    expect(screen.getByRole('combobox', { name: '우대 사항 2번 중요도' })).toHaveTextContent('낮음')
  })
})

describe('공고의 서류 평가 비중', () => {
  it('회사 설정을 따르다가 이 공고만 바꾸고, 다시 회사 설정으로 되돌린다', async () => {
    const puts = renderEditor()
    expect(screen.getByText('자격요건 50%, 우대사항 20%, 인재상 30%')).toBeInTheDocument()
    expect(screen.getByText('회사 설정을 따라요')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: '이 공고만 바꾸기' }))
    setWeight('우대사항 비중', '40')
    setWeight('인재상 비중', '10')
    save()
    await waitFor(() => expect(puts).toHaveLength(1))
    expect(puts[0]).toMatchObject({
      evaluation: { areas: { qualification: 50, preference: 40, talent: 10 } },
    })

    fireEvent.click(screen.getByRole('button', { name: '회사 설정으로 되돌리기' }))
    expect(screen.getByText('회사 설정을 따라요')).toBeInTheDocument()
    save()
    await waitFor(() => expect(puts).toHaveLength(2))
    expect(puts[1]).toMatchObject({ evaluation: { areas: null } })
  })

  it('합계가 100%가 아니면 저장하지 않고 이유를 알린다', async () => {
    const puts = renderEditor()
    fireEvent.click(screen.getByRole('button', { name: '이 공고만 바꾸기' }))
    setWeight('인재상 비중', '10')
    const error = vi.spyOn(toast, 'error')
    save()
    fireEvent.click(screen.getByRole('button', { name: /다음/ }))
    await waitFor(() => expect(error).toHaveBeenCalledTimes(2))
    expect(error).toHaveBeenLastCalledWith(
      '서류 평가 비중을 확인해 주세요. 20%가 남았어요. 합계를 100%로 맞춰 주세요.',
    )
    expect(puts).toHaveLength(0)
  })

  it('저장하지 않은 비중과 중요도는 화면을 다시 열어도 복구한다', () => {
    renderEditor()
    fireEvent.click(screen.getByRole('button', { name: '이 공고만 바꾸기' }))
    setWeight('인재상 비중', '10')
    chooseImportance('우대 사항 1번 중요도', '높음')
    cleanup()

    renderEditor()
    expect(screen.getByRole('spinbutton', { name: '인재상 비중' })).toHaveValue(10)
    expect(screen.getByRole('combobox', { name: '우대 사항 1번 중요도' })).toHaveTextContent('높음')
    expect(screen.getByText(/저장하지 않은 편집을 복구했어요/)).toBeInTheDocument()
  })

  it('게시한 공고는 고정한 값을 보여 주기만 하고, 비중이 없던 예전 공고에는 보이지 않는다', () => {
    const areas = { qualification: 40, preference: 30, talent: 30 }
    const evaluation = {
      ...posting.evaluation!,
      areas,
      preferred: { high: ['Kafka 운영'], low: [] },
    }
    const published: Posting = { ...posting, status: 'PUBLISHED', evaluation }
    renderEditor(published)
    expect(screen.getByText('자격요건 40%, 우대사항 30%, 인재상 30%')).toBeInTheDocument()
    expect(screen.getByText('게시할 때 고정했어요')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '이 공고만 바꾸기' })).not.toBeInTheDocument()
    expect(screen.getByLabelText('우대 사항 1번 중요도')).toHaveTextContent('높음')
    expect(screen.queryByRole('combobox', { name: /중요도/ })).not.toBeInTheDocument()
    cleanup()

    renderEditor({ ...published, evaluation: null })
    expect(screen.queryByText('서류 평가 비중')).not.toBeInTheDocument()
  })
})
