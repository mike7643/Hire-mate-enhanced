import { useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'

import { Skeleton } from '@/components/ui/skeleton'
import {
  useEvaluationSettings,
  useSaveEvaluationSettings,
  type EvaluationSettings,
} from '@/features/company/api'
import { AreaLevelFields } from '@/features/company/AreaLevelFields'
import type { Importance } from '@/features/company/evaluation'
import { ImportanceSelect } from '@/features/company/ImportanceSelect'
import { SettingsRow, SettingsSection } from '@/features/company/SettingsSection'
import { errorMessage } from '@/lib/api/client'

// 서류 전형에서 지원자를 세우는 기준. 새 공고는 이 비중으로 시작하고, 게시하면 그때 값으로 고정된다
export function EvaluationSettingsForm() {
  const settings = useEvaluationSettings()
  if (!settings.data) {
    return (
      <SettingsSection title="평가 기준">
        {settings.isError ? (
          <p className="text-sm text-muted-foreground">{errorMessage(settings.error)}</p>
        ) : (
          <Skeleton className="h-40 w-full" />
        )}
      </SettingsSection>
    )
  }
  return <Form settings={settings.data} />
}

function Form({ settings }: { settings: EvaluationSettings }) {
  const save = useSaveEvaluationSettings()
  const [levels, setLevels] = useState(settings.levels)
  // 바꾼 인재상만 들고 있어, 화면을 연 사이 AI가 찾은 인재상이 늘어도 그대로 보인다
  const [changed, setChanged] = useState<Record<string, Importance>>({})
  const talents = settings.talents.map((talent) => ({
    ...talent,
    importance: changed[talent.title] ?? talent.importance,
  }))

  const onSave = () =>
    save.mutate(
      { levels, talents: talents.map(({ title, importance }) => ({ title, importance })) },
      {
        onSuccess: () => {
          setChanged({})
          toast.success('평가 기준을 저장했어요.')
        },
        onError: (error) => toast.error(errorMessage(error)),
      },
    )

  return (
    <SettingsSection title="평가 기준" saving={save.isPending} onSave={onSave}>
      <p className="text-sm text-muted-foreground">
        서류 전형에서 필수 자격요건을 모두 통과한(부분 충족, 확인 필요 포함) 지원자를 어떤 순서로
        볼지 정해요. 부분 충족은 충족의 절반만 반영하고, 확인 필요는 반영하지 않고 면접에서
        확인해요. 합격, 불합격은 정하지 않아요. 새로 게시하는 공고부터 쓰고, 이미 게시한 공고에는
        적용되지 않아요.
      </p>
      <SettingsRow label="서류 평가 비중">
        <div className="pt-1">
          <AreaLevelFields value={levels} onChange={setLevels} />
        </div>
      </SettingsRow>
      <SettingsRow label="인재상 중요도">
        {talents.length === 0 ? (
          <p className="pt-2 text-sm text-muted-foreground">
            등록한 인재상이 없어요.{' '}
            <Link to="/hr/settings" className="underline underline-offset-2">
              회사 소개
            </Link>
            에서 인재상을 적으면 여기에서 중요도를 정할 수 있어요.
          </p>
        ) : (
          <ul className="divide-y rounded-lg border">
            {talents.map((talent) => (
              <li key={talent.title} className="flex items-center gap-2 px-3 py-2 text-sm">
                <span className="min-w-0 flex-1 break-keep">{talent.title}</span>
                {talent.fromCompanyText && (
                  <span className="shrink-0 text-xs text-muted-foreground">회사 글에서 찾음</span>
                )}
                <ImportanceSelect
                  label={`${talent.title} 중요도`}
                  value={talent.importance}
                  onChange={(importance) =>
                    setChanged((current) => ({ ...current, [talent.title]: importance }))
                  }
                />
              </li>
            ))}
          </ul>
        )}
      </SettingsRow>
    </SettingsSection>
  )
}
