import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { DEFAULT_APPLICATION_FORM } from '@/features/posting/applicationForm'
import type { PublicPosting } from '@/features/posting/api'
import { initialPoster } from '@/features/posting/poster-design'
import { ApplyPage } from '@/pages/careers/ApplyPage'

function posting(applicationForm: PublicPosting['applicationForm']): PublicPosting {
  return {
    postingId: 'posting-1',
    companyName: '테스트 기업',
    content: {
      title: '백엔드 개발자',
      jobCategory: '개발',
      career: '신입',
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
      blind: false,
    },
    notices: [],
    stages: [],
    documents: [],
    openAt: '2026-11-01T00:00:00Z',
    closeAt: '2026-12-01T00:00:00Z',
    state: 'OPEN',
    poster: initialPoster(),
    companyAddress: '',
    applicationForm,
  }
}

function renderPage(data: PublicPosting) {
  vi.stubGlobal('fetch', () => Promise.resolve(Response.json(data)))
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={['/careers/posting-1/apply']}>
        <Routes>
          <Route path="/careers/:postingId/apply" element={<ApplyPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() =>
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  ),
)
afterEach(() => vi.unstubAllGlobals())

describe('지원서 화면', () => {
  it('지원서 구성이 없는 공고는 PDF 지원서를 받는다', async () => {
    renderPage(posting(null))

    expect(await screen.findByLabelText('자기소개서 파일')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '경력 추가' })).not.toBeInTheDocument()
  })

  it('지원서 구성이 있는 공고는 공통 칸 지원서를 받는다', async () => {
    renderPage(posting(DEFAULT_APPLICATION_FORM))

    expect(await screen.findByRole('button', { name: '경력 추가' })).toBeInTheDocument()
    expect(screen.queryByLabelText('자기소개서 파일')).not.toBeInTheDocument()
  })
})
