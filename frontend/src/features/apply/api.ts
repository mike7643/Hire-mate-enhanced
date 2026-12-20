import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import type { ApplicationContent } from '@/features/apply/structured'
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
  /** 경험기술서. 파일을 받는 공통 칸 지원서에서만 선택으로 올린다 */
  experience?: File | null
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
      if (input.experience) form.append('experience', input.experience)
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

/**
 * 다시 연 지원서. content는 서버의 ApplicationContent인데, OpenAPI 문서에서 같은 이름의 확인 대화 칸(IntakeSlots.Career 등)과
 * 섞여 생성 타입이 맞지 않는다. 그래서 같은 모양을 적은 ApplicationContent에 서버가 붙이는 문항 글(question)을 더해 쓴다
 */
export type MyApplication = Omit<Schemas['MyApplication'], 'content'> & {
  content: Omit<ApplicationContent, 'answers'> & {
    answers: { questionId: string; question: string | null; text: string }[]
  }
}

const mineKey = (postingId: string) => ['my-application', postingId]
const asMine = (value: Schemas['MyApplication']) => value as unknown as MyApplication

/**
 * 이메일과 비밀번호로 다시 연 지원서. 다시 열지 않았거나 30분이 지나면 null이다(로그인 화면을 보인다)
 */
export function useMyApplication(postingId: string) {
  return useQuery({
    queryKey: mineKey(postingId),
    queryFn: async () => {
      try {
        return asMine(
          await unwrap(
            api.GET('/api/public/postings/{postingId}/applications/mine', {
              params: { path: { postingId } },
            }),
          ),
        )
      } catch (error) {
        if (error instanceof ApiError && error.code === 'APPLICANT_SIGN_IN_REQUIRED') return null
        throw error
      }
    },
    retry: false,
  })
}

/** 지원서 다시 열기. 맞으면 다시 연 지원서를 바로 보인다 */
export function useApplicationLookup(postingId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: async (input: { email: string; password: string }) =>
      asMine(
        await unwrap(
          api.POST('/api/public/postings/{postingId}/applications/lookup', {
            params: { path: { postingId } },
            body: input,
          }),
        ),
      ),
    onSuccess: (mine: MyApplication) => client.setQueryData(mineKey(postingId), mine),
  })
}

/** 다시 열기 실패를 지원자에게 보일 글. 이메일이 있는지 드러내지 않게 서버도 화면도 같은 글이다 */
export function lookupError(error: unknown) {
  return error instanceof ApiError && error.code === 'INVALID_CREDENTIALS'
    ? '이메일이나 비밀번호가 맞지 않아요. 여러 번 틀리면 잠시 뒤에 다시 시도해 주세요.'
    : errorMessage(error)
}

/** 다시 연 지원서 고치기. 파일은 새로 고른 것만 보내고, 보내지 않으면 먼저 올린 원본이 남는다 */
export function useReviseApplication(postingId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: async (
      input: Pick<ApplicationInput, 'resume' | 'portfolio' | 'experience' | 'readingId'> & {
        content: string
      },
    ) => {
      const form = new FormData()
      form.append('content', input.content)
      if (input.resume) form.append('resume', input.resume)
      if (input.portfolio) form.append('portfolio', input.portfolio)
      if (input.experience) form.append('experience', input.experience)
      if (input.readingId) form.append('readingId', input.readingId)
      return asMine(
        await unwrap(
          api.POST('/api/public/postings/{postingId}/applications/mine', {
            params: { path: { postingId }, query: { content: '' } },
            // 지원서 내용이 주소에 남지 않도록 모든 값은 multipart 본문으로만 보낸다
            querySerializer: () => '',
            body: form as unknown as { resume?: string },
          }),
        ),
      )
    },
    onSuccess: (mine: MyApplication) => client.setQueryData(mineKey(postingId), mine),
  })
}

/** 고치기 실패를 지원자에게 보일 글 */
export function reviseError(error: unknown) {
  return error instanceof ApiError && error.code === 'APPLICATION_LOCKED'
    ? '접수가 마감됐거나 전형이 시작돼 더 고칠 수 없어요.'
    : error instanceof ApiError && error.code === 'APPLICANT_SIGN_IN_REQUIRED'
      ? '다시 연 지 30분이 지났어요. 이메일과 비밀번호로 다시 열어 주세요.'
      : errorMessage(error)
}

/** 다시 연 지원서 닫기. 같은 기기를 다른 사람이 쓸 수 있어 세션에서 지운다 */
export function useApplicationSignOut(postingId: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.POST('/api/public/postings/{postingId}/applications/mine/sign-out', {
          params: { path: { postingId } },
        }),
      ),
    onSuccess: () => client.setQueryData(mineKey(postingId), null),
  })
}

export type AnnouncedResult = Schemas['AnnouncedResult']

/**
 * 다시 연 지원서의 전형 결과. 담당자가 안내 메일을 보낸 전형만 온다. 지원서를 다시 연 동안에만 부른다
 */
export function useMyResults(postingId: string, enabled: boolean) {
  return useQuery({
    queryKey: [...mineKey(postingId), 'results'],
    queryFn: () =>
      unwrap(
        api.GET('/api/public/postings/{postingId}/applications/mine/results', {
          params: { path: { postingId } },
        }),
      ),
    enabled,
    retry: false,
  })
}

export type SchoolCheck = Schemas['SchoolCheck']

/** 블라인드 채용 지원서의 학교 이름 확인. 제출 전에 지원자에게 알리고, 제출을 막지는 않는다 */
export function useSchoolCheck(postingId: string) {
  return useMutation({
    mutationFn: (
      input: Pick<ApplicationInput, 'resume' | 'coverLetter' | 'portfolio' | 'experience'>,
    ) => {
      const form = new FormData()
      if (input.resume) form.append('resume', input.resume)
      if (input.coverLetter) form.append('coverLetter', input.coverLetter)
      if (input.portfolio) form.append('portfolio', input.portfolio)
      if (input.experience) form.append('experience', input.experience)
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
  EXPERIENCE: '경험기술서',
  CERTIFICATE: '자격, 어학',
} as const
