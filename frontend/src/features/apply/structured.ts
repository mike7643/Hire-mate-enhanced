import { z } from 'zod'

import type { ApplicationFormSpec, SectionKind } from '@/features/posting/applicationForm'

/** 공통 칸 지원서(backend ApplicationContent) 요청 JSON. 문항 글은 서버가 공고 구성에서 채운다 */
export type ApplicationContent = {
  careers: {
    company: string
    role: string | null
    start: string | null
    end: string | null
    lines: string[]
  }[]
  projects: {
    name: string
    where: string | null
    start: string | null
    end: string | null
    team: string | null
    lines: string[]
    skills: string[]
  }[]
  education: {
    school: string
    major: string | null
    degree: string | null
    start: string | null
    end: string | null
  }[]
  certificates: { name: string; date: string | null }[]
  answers: { questionId: string; text: string }[]
}

/** 칸 종류마다 폼 값의 이름. backend ApplicationContent의 필드 이름과 같다 */
export const SLOT_KEYS = {
  CAREER: 'careers',
  PROJECT: 'projects',
  EDUCATION: 'education',
  CERTIFICATE: 'certificates',
} as const satisfies Record<SectionKind, string>

/** 길이 상한. backend ApplicationContent와 같다 */
export const LIMITS = {
  name: 100,
  label: 50,
  team: 20,
  lines: 20,
  line: 300,
  skills: 20,
  skill: 50,
}

export const REQUIRED = '필수 항목이에요.'
export const FILE_REQUIRED = '이력서나 포트폴리오 파일을 하나 이상 올려 주세요.'
const PERIOD = /^(19|20)\d{2}\.(0[1-9]|1[0-2])$/
const PERIOD_FORMAT = 'YYYY.MM 형식으로 적어 주세요.'

export function tooLong(max: number) {
  return `${max}자까지 쓸 수 있어요.`
}

const line = z.object({ value: z.string() })
const period = { start: z.string(), end: z.string(), current: z.boolean() }
const file = z.instanceof(File).nullable()

const shape = z.object({
  name: z.string().trim().min(1).max(100),
  email: z.email(),
  phone: z.string().regex(/^[0-9+\-() ]{9,20}$/),
  careers: z.array(
    z.object({ company: z.string(), role: z.string(), ...period, lines: z.array(line) }),
  ),
  projects: z.array(
    z.object({
      name: z.string(),
      where: z.string(),
      team: z.string(),
      ...period,
      lines: z.array(line),
      skills: z.array(z.string()),
    }),
  ),
  education: z.array(
    z.object({ school: z.string(), major: z.string(), degree: z.string(), ...period }),
  ),
  certificates: z.array(z.object({ name: z.string(), date: z.string() })),
  answers: z.array(z.object({ questionId: z.string(), text: z.string() })),
  resume: file,
  portfolio: file,
  consentPrivacy: z.boolean(),
  consentAi: z.boolean(),
})

export type StructuredValues = z.infer<typeof shape>
type Period = { start: string; end: string; current: boolean }
type Path = (string | number)[]

/** 공고 구성에 맞춘 검사. 칸 전체의 오류는 `<칸>.root`에 둔다 */
export function structuredSchema(form: ApplicationFormSpec) {
  const maxLength = new Map(form.questions.map((question) => [question.id, question.maxLength]))
  return shape.superRefine((values, context) => {
    const issue = (path: Path, message: string) =>
      context.addIssue({ code: 'custom', path, message })
    const text = (path: Path, value: string, max: number, required = false) => {
      const trimmed = value.trim()
      if (required && !trimmed) issue(path, REQUIRED)
      else if (trimmed.length > max) issue(path, tooLong(max))
    }
    const lines = (path: Path, values: { value: string }[]) =>
      values.forEach((entry, i) => text([...path, i, 'value'], entry.value, LIMITS.line))
    const dates = (path: Path, entry: Period, current: string, startRequired: boolean) => {
      const start = entry.start.trim()
      const end = entry.current ? '' : entry.end.trim()
      if (!start) {
        if (startRequired) issue([...path, 'start'], REQUIRED)
        else if (end) issue([...path, 'start'], '시작을 먼저 적어 주세요.')
        return
      }
      if (!PERIOD.test(start)) issue([...path, 'start'], PERIOD_FORMAT)
      if (entry.current) return
      if (!end) issue([...path, 'end'], `끝을 적거나 ${current}을 골라 주세요.`)
      else if (!PERIOD.test(end)) issue([...path, 'end'], PERIOD_FORMAT)
      else if (PERIOD.test(start) && end < start) issue([...path, 'end'], '끝이 시작보다 앞서요.')
    }

    for (const section of form.sections) {
      const key = SLOT_KEYS[section.kind]
      if (section.enabled && section.required && values[key].length === 0) {
        issue([key, 'root'], REQUIRED)
      }
    }
    values.careers.forEach((career, i) => {
      text(['careers', i, 'company'], career.company, LIMITS.name, true)
      text(['careers', i, 'role'], career.role, LIMITS.label)
      dates(['careers', i], career, '재직 중', true)
      lines(['careers', i, 'lines'], career.lines)
    })
    values.projects.forEach((project, i) => {
      text(['projects', i, 'name'], project.name, LIMITS.name, true)
      text(['projects', i, 'where'], project.where, LIMITS.label)
      text(['projects', i, 'team'], project.team, LIMITS.team)
      dates(['projects', i], project, '진행 중', false)
      lines(['projects', i, 'lines'], project.lines)
    })
    values.education.forEach((entry, i) => {
      text(['education', i, 'school'], entry.school, LIMITS.name, true)
      text(['education', i, 'major'], entry.major, LIMITS.name)
      text(['education', i, 'degree'], entry.degree, LIMITS.label)
      dates(['education', i], entry, '재학 중', false)
    })
    values.certificates.forEach((certificate, i) => {
      text(['certificates', i, 'name'], certificate.name, LIMITS.name, true)
      const date = certificate.date.trim()
      if (date && !PERIOD.test(date)) issue(['certificates', i, 'date'], PERIOD_FORMAT)
    })
    values.answers.forEach((answer, i) =>
      text(['answers', i, 'text'], answer.text, maxLength.get(answer.questionId) ?? 0, true),
    )
    if (form.files === 'REQUIRED' && !values.resume && !values.portfolio) {
      issue(['resume'], FILE_REQUIRED)
    }
    if (!values.consentPrivacy || !values.consentAi) issue(['consentPrivacy'], REQUIRED)
  })
}

export function emptyValues(form: ApplicationFormSpec): StructuredValues {
  return {
    name: '',
    email: '',
    phone: '',
    careers: [],
    projects: [],
    education: [],
    certificates: [],
    answers: form.questions.map((question) => ({ questionId: question.id, text: '' })),
    resume: null,
    portfolio: null,
    consentPrivacy: false,
    consentAi: false,
  }
}

export const EMPTY_SLOTS = {
  careers: { company: '', role: '', start: '', end: '', current: false, lines: [{ value: '' }] },
  projects: {
    name: '',
    where: '',
    team: '',
    start: '',
    end: '',
    current: false,
    lines: [{ value: '' }],
    skills: [] as string[],
  },
  education: { school: '', major: '', degree: '', start: '', end: '', current: false },
  certificates: { name: '', date: '' },
}

/** 검사를 마친 값을 보낼 JSON으로 옮긴다. 꺼진 칸은 비우고, 빈 값은 null, 빈 줄은 뺀다 */
export function toContent(values: StructuredValues, form: ApplicationFormSpec): ApplicationContent {
  const enabled = (kind: SectionKind) =>
    form.sections.find((section) => section.kind === kind)?.enabled ?? false
  const skills = form.sections.find((section) => section.kind === 'PROJECT')?.skills ?? false
  const optional = (value: string) => value.trim() || null
  const end = (entry: Period) => (entry.current ? null : optional(entry.end))
  const kept = (lines: { value: string }[]) =>
    lines.map((entry) => entry.value.trim()).filter(Boolean)
  return {
    careers: !enabled('CAREER')
      ? []
      : values.careers.map((career) => ({
          company: career.company.trim(),
          role: optional(career.role),
          start: optional(career.start),
          end: end(career),
          lines: kept(career.lines),
        })),
    projects: !enabled('PROJECT')
      ? []
      : values.projects.map((project) => ({
          name: project.name.trim(),
          where: optional(project.where),
          start: optional(project.start),
          end: end(project),
          team: optional(project.team),
          lines: kept(project.lines),
          skills: skills ? project.skills : [],
        })),
    education: !enabled('EDUCATION')
      ? []
      : values.education.map((entry) => ({
          school: entry.school.trim(),
          major: optional(entry.major),
          degree: optional(entry.degree),
          start: optional(entry.start),
          end: end(entry),
        })),
    certificates: !enabled('CERTIFICATE')
      ? []
      : values.certificates.map((certificate) => ({
          name: certificate.name.trim(),
          date: optional(certificate.date),
        })),
    answers: values.answers.map((answer) => ({
      questionId: answer.questionId,
      text: answer.text.trim(),
    })),
  }
}
