import { fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'

import { ApplicationFormEditor } from '@/features/posting/ApplicationFormEditor'
import {
  DEFAULT_APPLICATION_FORM,
  type ApplicationFormSpec,
} from '@/features/posting/applicationForm'

function Harness({
  blind = false,
  onChange,
}: {
  blind?: boolean
  onChange: (form: ApplicationFormSpec) => void
}) {
  const [form, setForm] = useState(DEFAULT_APPLICATION_FORM)
  return (
    <ApplicationFormEditor
      form={form}
      blind={blind}
      disabled={false}
      onChange={(next) => {
        setForm(next)
        onChange(next)
      }}
    />
  )
}

const last = (onChange: ReturnType<typeof vi.fn>) =>
  onChange.mock.calls.at(-1)?.[0] as ApplicationFormSpec

describe('ApplicationFormEditor', () => {
  it('칸을 끄면 필수와 기술 · 도구를 고를 수 없고, 다시 켜서 필수로 바꾼다', () => {
    const onChange = vi.fn()
    render(<Harness onChange={onChange} />)

    fireEvent.click(screen.getByRole('switch', { name: '프로젝트' }))
    expect(screen.getByRole('combobox', { name: '프로젝트 필수 여부' })).toBeDisabled()
    expect(screen.getByRole('checkbox', { name: '기술 · 도구' })).toBeDisabled()

    fireEvent.click(screen.getByRole('switch', { name: '프로젝트' }))
    fireEvent.change(screen.getByRole('combobox', { name: '프로젝트 필수 여부' }), {
      target: { value: 'required' },
    })
    expect(last(onChange).sections.find((section) => section.kind === 'PROJECT')).toMatchObject({
      enabled: true,
      required: true,
    })
  })

  it('칸 순서를 바꾼다', () => {
    const onChange = vi.fn()
    render(<Harness onChange={onChange} />)

    fireEvent.click(screen.getByRole('button', { name: '경력 아래로' }))

    expect(last(onChange).sections.map((section) => section.kind)).toEqual([
      'PROJECT',
      'CAREER',
      'EDUCATION',
      'ACTIVITY',
      'AWARD',
      'CERTIFICATE',
      'LANGUAGE',
    ])
  })

  it('블라인드 채용이면 학력 칸을 켤 수 없다', () => {
    render(<Harness blind onChange={vi.fn()} />)

    expect(screen.getByRole('switch', { name: '학력' })).toBeDisabled()
    expect(screen.getByRole('switch', { name: '교육, 활동' })).toBeEnabled()
    expect(screen.getByRole('switch', { name: '어학' })).toBeEnabled()
    expect(screen.getByText('블라인드 채용이면 켤 수 없어요')).toBeInTheDocument()
  })

  it('개인 조건을 묻는 문항은 넣지 않고, 직무 문항은 짧은 답으로 넣는다', () => {
    const onChange = vi.fn()
    render(<Harness onChange={onChange} />)
    const input = screen.getByRole('textbox', { name: '새 회사 문항' })

    fireEvent.change(input, { target: { value: '결혼 여부를 적어 주세요' } })
    fireEvent.click(screen.getByRole('button', { name: '문항 추가' }))
    expect(screen.getByText('혼인 여부는 지원자에게 물을 수 없어요.')).toBeInTheDocument()
    expect(onChange).not.toHaveBeenCalled()

    fireEvent.change(input, { target: { value: '주말 당번 근무가 가능한가요?' } })
    fireEvent.click(screen.getByRole('button', { name: '문항 추가' }))
    const added = last(onChange).questions.at(-1)
    expect(added).toMatchObject({ text: '주말 당번 근무가 가능한가요?', maxLength: 100 })
    expect(screen.getByRole('combobox', { name: '회사 문항 3 길이' })).toHaveValue('100')
  })

  it('이미 넣은 문항을 비우면 문항을 적으라고 알린다', () => {
    render(<Harness onChange={vi.fn()} />)

    fireEvent.change(screen.getByRole('textbox', { name: '회사 문항 1' }), {
      target: { value: '  ' },
    })

    expect(screen.getByText('문항을 적어 주세요. 저장 전에 고쳐 주세요.')).toBeInTheDocument()
  })

  it('파일을 받으면 원본으로만 보관한다고 알리고, 받지 않으면 알리지 않는다', () => {
    render(<Harness onChange={vi.fn()} />)
    const note = '올린 파일은 원본으로 보관하고, 서류 분석은 지원자가 확인한 지원서 글로 해요'
    expect(screen.getByText(note)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: '받지 않음' }))

    expect(screen.queryByText(note)).not.toBeInTheDocument()
  })

  it('crypto.randomUUID가 없는 브라우저에서도 문항을 넣는다', () => {
    // http로 연 페이지(보안 컨텍스트가 아님)에는 randomUUID가 없다
    vi.stubGlobal('crypto', {})
    try {
      const onChange = vi.fn()
      render(<Harness onChange={onChange} />)
      fireEvent.change(screen.getByRole('textbox', { name: '새 회사 문항' }), {
        target: { value: '입사 후 맡고 싶은 일을 적어 주세요' },
      })
      fireEvent.click(screen.getByRole('button', { name: '문항 추가' }))

      const ids = last(onChange).questions.map((question) => question.id)
      expect(ids.at(-1)).toBeTruthy()
      expect(new Set(ids).size).toBe(ids.length)
    } finally {
      vi.unstubAllGlobals()
    }
  })

  it('새 문항 칸에 보이는 이름표가 있다', () => {
    render(<Harness onChange={vi.fn()} />)
    const input = screen.getByRole('textbox', { name: '새 회사 문항' })
    const label = document.querySelector(`label[for="${input.id}"]`)
    expect(input.id).not.toBe('')
    expect(label).toHaveTextContent('새 회사 문항')
  })

  it('파일 정책을 필수로 바꾸면 설명도 바뀐다', () => {
    const onChange = vi.fn()
    render(<Harness onChange={onChange} />)

    fireEvent.click(screen.getByRole('button', { name: '필수' }))

    expect(last(onChange).files).toBe('REQUIRED')
    expect(
      screen.getByText(/이력서나 포트폴리오 파일을 하나 이상 올려야 지원할 수 있어요/),
    ).toBeInTheDocument()
  })
})
