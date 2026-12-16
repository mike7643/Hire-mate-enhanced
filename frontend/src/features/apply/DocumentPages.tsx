import { Check, ExternalLink, Pencil } from 'lucide-react'
import { useState } from 'react'
import { useFormContext, useWatch } from 'react-hook-form'

import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import { PageMarkdownView } from '@/features/apply/PageMarkdownView'
import { LIMITS, type PageDocument, type StructuredValues } from '@/features/apply/structured'

/** 새 탭에서 파일의 그 쪽을 연다. 탭이 다 읽은 뒤 주소를 거둔다 */
function openOriginal(file: File, page: number) {
  const url = URL.createObjectURL(file)
  window.open(`${url}#page=${page}`, '_blank', 'noopener')
  setTimeout(() => URL.revokeObjectURL(url), 60_000)
}

/**
 * 포트폴리오나 경험기술서를 쪽마다 문서로 보이고 바로 고치게 한다. 쪽 머리의 [원본 보기]로 올린 파일의 같은 쪽과 견준다.
 * 제출한 지원서의 원본처럼 파일(file)이 화면에 없으면 [원본 보기]를 두지 않는다
 */
export function DocumentPages({
  type,
  label,
  file,
}: {
  type: PageDocument['type']
  label: string
  file: File | null
}) {
  const { control, setValue, formState } = useFormContext<StructuredValues>()
  const documents = useWatch({ control, name: 'documents' })
  const at = documents.findIndex((document) => document.type === type)
  if (at < 0) return null
  return (
    <div className="space-y-3">
      {documents[at].pages.map((page, index) => (
        <PageCard
          key={page.number}
          title={`${label} ${page.number}쪽`}
          number={page.number}
          text={page.text}
          error={formState.errors.documents?.[at]?.pages?.[index]?.text?.message}
          onOpen={file ? () => openOriginal(file, page.number) : undefined}
          onChange={(text) =>
            setValue(`documents.${at}.pages.${index}.text`, text, {
              shouldDirty: true,
              shouldValidate: formState.isSubmitted,
            })
          }
        />
      ))}
    </div>
  )
}

function PageCard({
  title,
  number,
  text,
  error,
  onOpen,
  onChange,
}: {
  title: string
  number: number
  text: string
  error: string | undefined
  onOpen?: () => void
  onChange: (text: string) => void
}) {
  const [editing, setEditing] = useState(false)
  return (
    <section aria-label={title} className="rounded-lg border">
      <div className="flex items-center gap-1 border-b px-3 py-1.5">
        <span className="mr-auto text-xs font-semibold text-muted-foreground">{number}쪽</span>
        {onOpen && (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            aria-label={`${title} 원본 보기`}
            onClick={onOpen}
          >
            <ExternalLink className="size-4" />
            원본 보기
          </Button>
        )}
        <Button
          type="button"
          variant="ghost"
          size="sm"
          aria-label={`${title} ${editing ? '다 고쳤어요' : '고치기'}`}
          onClick={() => setEditing(!editing)}
        >
          {editing ? <Check className="size-4" /> : <Pencil className="size-4" />}
          {editing ? '다 고쳤어요' : '고치기'}
        </Button>
      </div>
      <div className="px-4 py-3">
        {editing ? (
          <div className="space-y-1.5">
            <Textarea
              aria-label={`${title} 글`}
              aria-invalid={Boolean(error)}
              value={text}
              maxLength={LIMITS.page}
              className="min-h-60 leading-6"
              onChange={(event) => onChange(event.target.value)}
            />
            <p className="text-xs text-muted-foreground">
              줄 앞의 ##는 제목, ###은 소제목, -는 목록, &gt;는 그림 설명이에요. 글을 모두 지우면 이
              쪽은 내지 않아요.
            </p>
          </div>
        ) : text.trim() ? (
          <PageMarkdownView text={text} />
        ) : (
          <p className="text-sm text-muted-foreground">글이 없어 내지 않는 쪽이에요.</p>
        )}
        {error && <p className="mt-1 text-xs text-destructive">{error}</p>}
      </div>
    </section>
  )
}
