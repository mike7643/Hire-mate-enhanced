import type { Schemas } from '@/lib/api/client'

export type ApplicationFormSpec = Schemas['ApplicationFormSpec']
export type SectionKind = Schemas['FormSection']['kind']

/** HireMate 기본 구성. backend ApplicationFormSpec.defaults()와 같다 */
export const DEFAULT_APPLICATION_FORM: ApplicationFormSpec = {
  sections: [
    { kind: 'CAREER', enabled: true, required: false, skills: false },
    { kind: 'PROJECT', enabled: true, required: false, skills: true },
    { kind: 'EDUCATION', enabled: false, required: false, skills: false },
    { kind: 'ACTIVITY', enabled: true, required: false, skills: false },
    { kind: 'AWARD', enabled: true, required: false, skills: false },
    { kind: 'CERTIFICATE', enabled: true, required: false, skills: false },
    { kind: 'LANGUAGE', enabled: true, required: false, skills: false },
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
  ACTIVITY: '교육, 활동',
  AWARD: '수상',
  CERTIFICATE: '자격',
  LANGUAGE: '어학',
}

/** 회사 문항 답 길이. backend ApplicationFormSpec.LENGTHS와 같다 */
export const ANSWER_LENGTHS = [100, 500, 800, 1000] as const

export function lengthLabel(length: number) {
  return length === 100 ? '짧은 답' : `${length}자`
}

/**
 * 구성이 없던 초안의 첫 구성. 공고 AI로 받아 둔 필수 서류를 옮긴다: 포트폴리오는 파일 필수, 자격증은 자격 칸 필수다.
 * backend PostingService.withExtras와 같다
 */
export function formWithDocuments(
  form: ApplicationFormSpec,
  documents: { type: string; required: boolean }[],
): ApplicationFormSpec {
  const required = (type: string) =>
    documents.some((document) => document.type === type && document.required)
  const certificate = required('CERTIFICATE')
  return {
    ...form,
    files: required('PORTFOLIO') ? 'REQUIRED' : form.files,
    sections: form.sections.map((section) =>
      section.kind === 'CERTIFICATE' && certificate
        ? { ...section, enabled: true, required: true }
        : section,
    ),
  }
}
