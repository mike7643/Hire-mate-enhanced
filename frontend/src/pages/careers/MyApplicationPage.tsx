import { CheckCircle2 } from 'lucide-react'
import { useState, type FormEvent, type ReactNode } from 'react'
import { Link, useParams } from 'react-router'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import {
  DOCUMENT_LABELS,
  lookupError,
  useApplicationLookup,
  useApplicationSignOut,
  useMyApplication,
  useMyResults,
  type AnnouncedResult,
  type MyApplication,
} from '@/features/apply/api'
import { PageMarkdownView } from '@/features/apply/PageMarkdownView'
import { StructuredApplicationForm } from '@/features/apply/StructuredApplicationForm'
import { fileOf } from '@/features/apply/structured'
import { SECTION_LABELS } from '@/features/posting/applicationForm'
import { usePublicPosting } from '@/features/posting/api'
import { CareersHeader } from '@/features/posting/CareersPosting'
import { errorMessage } from '@/lib/api/client'
import { formatDateTime } from '@/lib/format'

const LOCKS: Record<NonNullable<MyApplication['lock']>, string> = {
  CLOSED: '접수가 마감돼 더 고칠 수 없어요.',
  IN_PROGRESS: '전형이 시작돼 더 고칠 수 없어요.',
}

/**
 * 제출한 지원서 다시 보기. 지원서를 낼 때 적은 이메일과 비밀번호로 열고, 접수 마감 전이면 지원서 작성 화면을 값이 채워진 채로
 * 열어 고친다. 지원자에게는 낸 내용, 고칠 수 있는지와 담당자가 안내 메일을 보낸 전형 결과만 보인다
 */
export function MyApplicationPage() {
  const { postingId = '' } = useParams()
  const posting = usePublicPosting(postingId)
  const mine = useMyApplication(postingId)
  const signOut = useApplicationSignOut(postingId)
  const results = useMyResults(postingId, Boolean(mine.data))
  const [editing, setEditing] = useState(false)
  const [revised, setRevised] = useState(false)
  const postingPath = `/careers/${postingId}`

  if (!posting.data || mine.isPending) {
    return (
      <div className="p-6">
        <h1 className="sr-only">제출한 지원서</h1>
        {posting.isError ? (
          <p className="text-sm text-muted-foreground">공고를 찾지 못했어요.</p>
        ) : (
          <Skeleton className="h-80 w-full" />
        )}
      </div>
    )
  }

  const header = <CareersHeader companyName={posting.data.companyName} postingPath={postingPath} />
  const application = mine.data
  const form = posting.data.applicationForm
  if (application && editing && application.editable && form) {
    return (
      <div className="flex h-dvh flex-col">
        {header}
        <StructuredApplicationForm
          posting={posting.data}
          form={form}
          revision={{
            application,
            onRevised: () => {
              setEditing(false)
              setRevised(true)
            },
            onCancel: () => setEditing(false),
          }}
        />
      </div>
    )
  }

  return (
    <div className="min-h-screen">
      {header}
      <main className="mx-auto max-w-[760px] px-6 py-8">
        {mine.isError ? (
          <p role="alert" className="text-sm text-destructive">
            {errorMessage(mine.error)}
          </p>
        ) : !application ? (
          <SignIn postingId={postingId} title={posting.data.content.title} />
        ) : (
          <div className="space-y-6">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h1 className="text-xl font-bold">제출한 지원서</h1>
                <p className="mt-1 text-sm text-muted-foreground">
                  {posting.data.content.title} · 지원번호 {application.applicationNo}번 · 제출{' '}
                  {formatDateTime(application.submittedAt)}
                  {application.revisedAt &&
                    ` · 마지막 수정 ${formatDateTime(application.revisedAt)}`}
                </p>
              </div>
              <div className="flex gap-2">
                <Button variant="outline" onClick={() => signOut.mutate()}>
                  닫기
                </Button>
                {application.editable && form && (
                  <Button onClick={() => setEditing(true)}>고치기</Button>
                )}
              </div>
            </div>
            {revised && (
              <p role="status" className="flex items-center gap-2 text-sm text-pass-foreground">
                <CheckCircle2 className="size-4" />
                고친 지원서를 냈어요.
              </p>
            )}
            <p className="text-sm text-muted-foreground">
              {application.lock
                ? LOCKS[application.lock]
                : `${formatDateTime(application.closeAt)} 마감 전까지 고칠 수 있어요.`}{' '}
              전형 결과는 입력한 이메일로 안내드리고, 안내한 결과는 여기에서도 볼 수 있어요.
            </p>
            <Results results={results.data} failed={results.isError} />
            <Submitted application={application} />
            <Button variant="outline" asChild>
              <Link to={postingPath}>공고로 돌아가기</Link>
            </Button>
          </div>
        )}
      </main>
    </div>
  )
}

function SignIn({ postingId, title }: { postingId: string; title: string }) {
  const lookup = useApplicationLookup(postingId)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!email.trim() || !password) return
    lookup.mutate({ email: email.trim(), password })
  }
  return (
    <form onSubmit={submit} className="mx-auto max-w-sm space-y-4 py-8">
      <div>
        <h1 className="text-xl font-bold">제출한 지원서 보기</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          {title}에 지원할 때 적은 이메일과 비밀번호를 입력해 주세요.
        </p>
      </div>
      <label className="block space-y-1">
        <span className="text-xs text-muted-foreground">이메일</span>
        <Input
          aria-label="이메일"
          type="email"
          autoComplete="email"
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />
      </label>
      <label className="block space-y-1">
        <span className="text-xs text-muted-foreground">비밀번호</span>
        <Input
          aria-label="비밀번호"
          type="password"
          autoComplete="current-password"
          maxLength={64}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
      </label>
      {lookup.isError && (
        <p role="alert" className="text-sm text-destructive">
          {lookupError(lookup.error)}
        </p>
      )}
      <Button type="submit" className="w-full" disabled={lookup.isPending}>
        지원서 열기
      </Button>
    </form>
  )
}

/** 낸 지원서를 읽기 전용으로. 칸마다 카드 하나를 한 줄 제목과 한 일 줄로 보인다 */
const RESULT_LABELS: Record<AnnouncedResult['result'], string> = { PASS: '합격', FAIL: '불합격' }

/** 전형 결과. 안내 메일을 보낸 전형만 보인다. 아직 안내한 결과가 없으면 그렇게 알린다 */
function Results({ results, failed }: { results?: AnnouncedResult[]; failed: boolean }) {
  return (
    <Section title="전형 결과">
      {failed ? (
        <p role="alert" className="text-sm text-destructive">
          전형 결과를 불러오지 못했어요. 잠시 뒤에 다시 열어 주세요.
        </p>
      ) : !results ? (
        <Skeleton className="h-12 w-full" />
      ) : results.length === 0 ? (
        <p className="rounded-xl border border-dashed p-4 text-sm text-muted-foreground">
          아직 안내한 결과가 없어요. 결과가 나오면 이메일로 먼저 알려 드려요.
        </p>
      ) : (
        <ul className="divide-y rounded-xl border">
          {results.map((result) => (
            <li key={result.stageSeq} className="flex items-center gap-3 px-4 py-3 text-sm">
              <span className="font-semibold">{result.stageName}</span>
              <span className={result.result === 'PASS' ? 'text-pass-foreground' : undefined}>
                {result.finalPass ? '최종 합격' : RESULT_LABELS[result.result]}
              </span>
              <span className="ml-auto text-xs text-muted-foreground">
                {formatDateTime(result.announcedAt)} 안내
              </span>
            </li>
          ))}
        </ul>
      )}
    </Section>
  )
}

function Submitted({ application }: { application: MyApplication }) {
  const content = application.content
  const period = (start: string | null, end: string | null) =>
    start ? `${start} ~ ${end ?? ''}` : null
  const join = (...parts: (string | null | undefined)[]) => parts.filter(Boolean).join(' · ')
  return (
    <div className="space-y-6">
      {application.files.length > 0 && (
        <Section title="파일">
          {application.files.map((file) => (
            <Card key={file.type} title={`${DOCUMENT_LABELS[file.type]}: ${file.fileName}`} />
          ))}
        </Section>
      )}
      {content.careers.length > 0 && (
        <Section title={SECTION_LABELS.CAREER}>
          {content.careers.map((career, index) => (
            <Card
              key={index}
              title={join(career.company, career.role, period(career.start, career.end))}
              lines={career.lines}
            />
          ))}
        </Section>
      )}
      {content.projects.length > 0 && (
        <Section title={SECTION_LABELS.PROJECT}>
          {content.projects.map((project, index) => (
            <Card
              key={index}
              title={join(project.name, project.where, period(project.start, project.end))}
              lines={[
                ...project.lines,
                ...(project.skills.length > 0 ? [`기술 · 도구: ${project.skills.join(', ')}`] : []),
              ]}
            />
          ))}
        </Section>
      )}
      {content.education.length > 0 && (
        <Section title={SECTION_LABELS.EDUCATION}>
          {content.education.map((entry, index) => (
            <Card
              key={index}
              title={join(entry.school, entry.major, entry.degree, period(entry.start, entry.end))}
            />
          ))}
        </Section>
      )}
      {(content.activities ?? []).length > 0 && (
        <Section title={SECTION_LABELS.ACTIVITY}>
          {(content.activities ?? []).map((activity, index) => (
            <Card
              key={index}
              title={join(
                activity.name,
                activity.where,
                activity.start && activity.start === activity.end
                  ? activity.start
                  : period(activity.start, activity.end),
              )}
              lines={activity.lines}
            />
          ))}
        </Section>
      )}
      {(content.awards ?? []).length > 0 && (
        <Section title={SECTION_LABELS.AWARD}>
          {(content.awards ?? []).map((award, index) => (
            <Card
              key={index}
              title={join(award.name, award.where, award.date)}
              lines={award.lines}
            />
          ))}
        </Section>
      )}
      {content.certificates.length > 0 && (
        <Section title={SECTION_LABELS.CERTIFICATE}>
          {content.certificates.map((certificate, index) => (
            <Card key={index} title={join(certificate.name, certificate.date)} />
          ))}
        </Section>
      )}
      {(content.languages ?? []).length > 0 && (
        <Section title={SECTION_LABELS.LANGUAGE}>
          {(content.languages ?? []).map((language, index) => (
            <Card key={index} title={join(language.name, language.score, language.date)} />
          ))}
        </Section>
      )}
      {(content.documents ?? []).map((document) => (
        <Section key={document.type} title={`${fileOf(document.type).label} 문서`}>
          {document.pages.map((page) => (
            <div key={page.number} className="rounded-md border px-4 py-3">
              <p className="mb-2 text-xs font-semibold text-muted-foreground">{page.number}쪽</p>
              <PageMarkdownView text={page.text} />
            </div>
          ))}
        </Section>
      ))}
      {content.answers.length > 0 && (
        <Section title="회사 문항">
          {content.answers.map((answer) => (
            <div key={answer.questionId} className="space-y-1">
              {answer.question && <p className="text-sm font-medium">{answer.question}</p>}
              <p className="text-sm whitespace-pre-wrap text-muted-foreground">{answer.text}</p>
            </div>
          ))}
        </Section>
      )}
    </div>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="space-y-2">
      <h2 className="text-sm font-bold">{title}</h2>
      <div className="space-y-2">{children}</div>
    </section>
  )
}

function Card({ title, lines = [] }: { title: string; lines?: string[] }) {
  return (
    <div className="rounded-md border px-4 py-3">
      <p className="text-sm font-medium">{title}</p>
      {lines.length > 0 && (
        <ul className="mt-1 list-disc space-y-0.5 pl-5 text-sm text-muted-foreground">
          {lines.map((line, index) => (
            <li key={index}>{line}</li>
          ))}
        </ul>
      )}
    </div>
  )
}
