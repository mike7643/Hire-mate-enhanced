import { Sparkles } from 'lucide-react'
import { useMemo } from 'react'

import { numbered, parsePage, type PageBlock } from '@/features/apply/pageMarkdown'
import { cn } from '@/lib/utils'

/** 쪽 하나의 글을 문서로 그린다. 그림 설명은 그림이 있던 자리에 상자로 두고 AI가 썼다고 밝힌다 */
export function PageMarkdownView({ text }: { text: string }) {
  const blocks = useMemo(() => parsePage(text), [text])
  return (
    <div className="space-y-3 text-sm leading-6 break-words">
      {blocks.map((block, index) => (
        <BlockView key={index} block={block} />
      ))}
    </div>
  )
}

function BlockView({ block }: { block: PageBlock }) {
  switch (block.kind) {
    case 'heading':
      return block.level === 1 ? (
        <h3 className="text-base font-bold">{block.text}</h3>
      ) : (
        <h4 className="font-semibold">{block.text}</h4>
      )
    case 'list':
      return (
        <ul className="space-y-1">
          {block.items.map((item, index) => (
            <li key={index} className={bullet(item.text)}>
              {item.text}
              {item.children.length > 0 && (
                <ul className="mt-1 space-y-1">
                  {item.children.map((child, at) => (
                    <li key={at} className={bullet(child)}>
                      {child}
                    </li>
                  ))}
                </ul>
              )}
            </li>
          ))}
        </ul>
      )
    case 'table':
      return (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-[13px]">
            {block.header && (
              <thead>
                <tr>
                  {block.header.map((cell, index) => (
                    <th key={index} className="border bg-muted/50 px-2 py-1 font-medium">
                      {cell}
                    </th>
                  ))}
                </tr>
              </thead>
            )}
            <tbody>
              {block.rows.map((row, index) => (
                <tr key={index}>
                  {row.map((cell, at) => (
                    <td key={at} className="border px-2 py-1 align-top">
                      {cell}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )
    case 'figure':
      return (
        <figure
          aria-label="그림 설명"
          className="space-y-1 rounded-md border border-ai/20 bg-ai-soft/60 px-3 py-2"
        >
          <figcaption className="flex items-center gap-1 text-xs font-medium text-ai">
            <Sparkles aria-hidden className="size-3" />
            그림 설명 (AI가 쓴 글)
          </figcaption>
          <p>{block.text}</p>
        </figure>
      )
    case 'paragraph':
      return <p className="whitespace-pre-wrap">{block.text}</p>
  }
}

const bullet = (text: string) => cn('ml-5', numbered(text) ? 'list-none' : 'list-disc')
