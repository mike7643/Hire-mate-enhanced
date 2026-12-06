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
      'CERTIFICATE',
    ])
  })

  it('블라인드 채용이면 학력 칸을 켤 수 없다', () => {
    render(<Harness blind onChange={vi.fn()} />)

    expect(screen.getByRole('switch', { name: '학력' })).toBeDisabled()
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

  it('파일 정책을 필수로 바꾸면 설명도 바뀐다', () => {
    const onChange = vi.fn()
    render(<Harness onChange={onChange} />)

    fireEvent.click(screen.getByRole('button', { name: '필수' }))

    expect(last(onChange).files).toBe('REQUIRED')
    expect(
      screen.getByText('이력서나 포트폴리오 파일을 하나 이상 올려야 지원할 수 있어요'),
    ).toBeInTheDocument()
  })
})
