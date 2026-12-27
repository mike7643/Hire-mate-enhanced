import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { resetCsrf } from '@/lib/api/client'
import { chooseImportance } from '@/test/importance'

import type { EvaluationSettings } from './api'
import { EvaluationSettingsForm } from './EvaluationSettingsForm'

const settings: EvaluationSettings = {
  levels: { qualification: 'HIGH', preference: 'LOW', talent: 'NORMAL' },
  talents: [
    { title: '고객 신뢰', importance: 'LOW', fromCompanyText: false },
    { title: '협업', importance: 'NORMAL', fromCompanyText: true },
  ],
}

beforeEach(() => {
  resetCsrf()
  Element.prototype.scrollIntoView = vi.fn()
})
afterEach(() => vi.unstubAllGlobals())

function renderForm(current: EvaluationSettings = settings) {
  const puts: unknown[] = []
  vi.stubGlobal('fetch', async (input: Request | string) => {
    const url = typeof input === 'string' ? input : input.url
    if (url.endsWith('/csrf')) return Response.json({ token: 'test', headerName: 'X-CSRF-TOKEN' })
    if (input instanceof Request && input.method === 'PUT') {
      const body = (await input.json()) as Pick<EvaluationSettings, 'levels'>
      puts.push(body)
      return Response.json({ ...current, levels: body.levels })
    }
    return Response.json(current)
  })
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <EvaluationSettingsForm />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return puts
}

describe('평가 기준 설정', () => {
  it('영역마다 저장된 단계를 보여 주고, 모두 같은 단계로도 저장한다', async () => {
    const puts = renderForm()
    expect(await screen.findByRole('combobox', { name: '자격요건 비중' })).toHaveTextContent('높음')
    expect(screen.getByRole('combobox', { name: '우대사항 비중' })).toHaveTextContent('낮음')
    expect(screen.getByRole('combobox', { name: '인재상 비중' })).toHaveTextContent('보통')
    expect(screen.queryByText(/합계|%/)).not.toBeInTheDocument()

    chooseImportance('우대사항 비중', '높음')
    chooseImportance('인재상 비중', '높음')
    fireEvent.click(screen.getByRole('button', { name: '저장' }))

    await waitFor(() =>
      expect(puts).toMatchObject([
        { levels: { qualification: 'HIGH', preference: 'HIGH', talent: 'HIGH' } },
      ]),
    )
  })

  it('비중과 인재상 중요도를 함께 저장한다', async () => {
    const puts = renderForm()
    await screen.findByRole('combobox', { name: '자격요건 비중' })
    chooseImportance('자격요건 비중', '보통')
    chooseImportance('인재상 비중', '높음')
    chooseImportance('협업 중요도', '높음')
    fireEvent.click(screen.getByRole('button', { name: '저장' }))

    await waitFor(() =>
      expect(puts).toEqual([
        {
          levels: { qualification: 'NORMAL', preference: 'LOW', talent: 'HIGH' },
          talents: [
            { title: '고객 신뢰', importance: 'LOW' },
            { title: '협업', importance: 'HIGH' },
          ],
        },
      ]),
    )
  })

  it('회사 글에서 뽑은 인재상을 구분하고, 게시한 공고에는 적용되지 않는다고 알린다', async () => {
    renderForm()
    const found = (await screen.findByText('협업')).closest('li')!
    expect(within(found).getByText('회사 글에서 찾음')).toBeInTheDocument()
    expect(screen.getAllByText('회사 글에서 찾음')).toHaveLength(1)
    expect(screen.getByText(/이미 게시한 공고에는 적용되지 않아요/)).toBeInTheDocument()
  })

  it('인재상이 없으면 회사 소개에서 적도록 안내한다', async () => {
    renderForm({ ...settings, talents: [] })
    expect(await screen.findByRole('link', { name: '회사 소개' })).toHaveAttribute(
      'href',
      '/hr/settings',
    )
  })
})
