import { keepPreviousData, useMutation, useQuery } from '@tanstack/react-query'

import { api, ApiError, errorMessage, unwrap, type Schemas } from '@/lib/api/client'

export type ApplicationPage = Schemas['ApplicationPage']

export type ApplicationInput = {
  name: string
  email: string
  phone: string
  certificates: string
  consentPrivacy: boolean
  consentAi: boolean
  resume: File | null
  coverLetter: File | null
  portfolio: File | null
  photo: File | null
  /** 공통 칸 지원서(ApplicationContent) JSON. 지원서 구성이 있는 공고만 보낸다 */
  content?: string
  /** 제출 전에 올린 파일을 AI가 읽은 기록. 마감 뒤 늦은 제출을 받을 때 서버가 본다 */
  readingId?: string | null
  /** 지원서를 조회하고 고칠 때 쓸 비밀번호. 공통 칸 지원서만 보낸다 */
  password?: string
}

/** 지원서 접수 실패를 지원자에게 보일 글 */
export function submitError(error: unknown) {
  return error instanceof ApiError && error.code === 'ALREADY_APPLIED'
    ? '이미 이 이메일로 지원했어요.'
    : error instanceof ApiError && error.code === 'POSTING_NOT_OPEN'
      ? '지원 접수 기간이 아니에요.'
      : errorMessage(error)
}

export function useSubmitApplication(postingId: string) {
  return useMutation({
    mutationFn: (input: ApplicationInput) => {
      const form = new FormData()
      form.append('name', input.name)
      form.append('email', input.email)
      form.append('phone', input.phone)
      if (input.certificates.trim()) form.append('certificates', input.certificates.trim())
      form.append('consentPrivacy', String(input.consentPrivacy))
      form.append('consentAi', String(input.consentAi))
      if (input.content) form.append('content', input.content)
      if (input.password) form.append('password', input.password)
      if (input.resume) form.append('resume', input.resume)
      if (input.coverLetter) form.append('coverLetter', input.coverLetter)
      if (input.portfolio) form.append('portfolio', input.portfolio)
      if (input.photo) form.append('photo', input.photo)
      if (input.readingId) form.append('readingId', input.readingId)
      return unwrap(
        api.POST('/api/public/postings/{postingId}/applications', {
          params: {
            path: { postingId },
            query: {
              name: input.name,
              email: input.email,
              phone: input.phone,
              consentPrivacy: input.consentPrivacy,
              consentAi: input.consentAi,
            },
          },
          // 개인정보가 주소에 남지 않도록 모든 값은 multipart 본문으로만 보낸다
          querySerializer: () => '',
          body: form as unknown as { resume?: string; coverLetter?: string },
        }),
      )
    },
  })
}

export type SchoolCheck = Schemas['SchoolCheck']

/** 블라인드 채용 지원서의 학교 이름 확인. 제출 전에 지원자에게 알리고, 제출을 막지는 않는다 */
export function useSchoolCheck(postingId: string) {
  return useMutation({
    mutationFn: (input: Pick<ApplicationInput, 'resume' | 'coverLetter' | 'portfolio'>) => {
      const form = new FormData()
      if (input.resume) form.append('resume', input.resume)
      if (input.coverLetter) form.append('coverLetter', input.coverLetter)
      if (input.portfolio) form.append('portfolio', input.portfolio)
      return unwrap(
        api.POST('/api/public/postings/{postingId}/applications/school-check', {
          params: { path: { postingId } },
          body: form as unknown as { resume?: string; coverLetter?: string },
        }),
      )
    },
  })
}

/** 지원자 목록 한 쪽. page는 0부터 센다. 쪽을 넘기는 동안에는 앞 쪽을 그대로 보인다 */
export function useApplications(recruitmentId: string, size = 5, page = 0) {
  return useQuery({
    queryKey: ['applications', recruitmentId, size, page],
    queryFn: () =>
      unwrap(
        api.GET('/api/recruitments/{recruitmentId}/applications', {
          params: { path: { recruitmentId }, query: { page, size } },
        }),
      ),
    placeholderData: keepPreviousData,
    refetchInterval: 30_000,
  })
}

export const DOCUMENT_LABELS = {
  RESUME: '이력서',
  COVER_LETTER: '자기소개서',
  PORTFOLIO: '포트폴리오',
  CERTIFICATE: '자격증',
} as const
