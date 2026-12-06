import type { Schemas } from '@/lib/api/client'

export type ApplicationFormSpec = Schemas['ApplicationFormSpec']
export type SectionKind = Schemas['FormSection']['kind']

/** HireMate 기본 구성. backend ApplicationFormSpec.defaults()와 같다 */
export const DEFAULT_APPLICATION_FORM: ApplicationFormSpec = {
  sections: [
    { kind: 'CAREER', enabled: true, required: false, skills: false },
    { kind: 'PROJECT', enabled: true, required: false, skills: true },
    { kind: 'EDUCATION', enabled: false, required: false, skills: false },
    { kind: 'CERTIFICATE', enabled: true, required: false, skills: false },
  ],
  files: 'OPTIONAL',
  questions: [
    { id: 'q1', text: '지원 동기와 입사 후 하고 싶은 일', maxLength: 500 },
    { id: 'q2', text: '가장 어려웠던 문제와 해결 과정', maxLength: 800 },
  ],
}

export const SECTION_LABELS: Record<SectionKind, string> = {
  CAREER: '경력',
  PROJECT: '프로젝트',
  EDUCATION: '학력',
  CERTIFICATE: '자격',
}

/** 회사 문항 답 길이. backend ApplicationFormSpec.LENGTHS와 같다 */
export const ANSWER_LENGTHS = [100, 500, 800, 1000] as const

export function lengthLabel(length: number) {
  return length === 100 ? '짧은 답' : `${length}자`
}
