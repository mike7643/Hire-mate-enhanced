import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { IMPORTANCES, type Importance } from '@/features/company/evaluation'
import { cn } from '@/lib/utils'

/** 줄 중요도나 영역 비중의 단계 하나. 보통이 아닌 값만 진하게 보여, 다르게 정한 곳이 눈에 띄게 한다 */
export function ImportanceSelect({
  label,
  hint = '같은 영역 안에서 지원자 순서에 더 크게, 또는 작게 반영해요. 지원자에게는 보이지 않아요',
  value,
  onChange,
  disabled,
}: {
  label: string
  /** 마우스를 올리면 보이는 설명 */
  hint?: string
  value: Importance
  onChange: (value: Importance) => void
  disabled?: boolean
}) {
  return (
    <Select
      value={value}
      onValueChange={(next) => onChange(next as Importance)}
      disabled={disabled}
    >
      <SelectTrigger
        size="sm"
        aria-label={label}
        title={hint}
        className={cn(
          'h-6 shrink-0 gap-0.5 self-center px-1.5 text-[11px]',
          value === 'NORMAL' ? 'text-muted-foreground' : 'font-semibold',
        )}
      >
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {IMPORTANCES.map((option) => (
          <SelectItem key={option.value} value={option.value} className="text-xs">
            {option.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}
