import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { posterBrandKey } from '@/features/posting/poster-api'
import { api, unwrap, type Schemas } from '@/lib/api/client'

export type CompanyProfile = Schemas['CompanyProfile']
export type PostingSettings = Schemas['PostingSettings']
export type EvaluationSettings = Schemas['EvaluationSettings']
export type NoticeTemplate = Schemas['NoticeTemplateInfo']
export type NoticeTemplateType = NoticeTemplate['type']
export type CompanyFile = Schemas['CompanyFileInfo']
export type FileCategory = CompanyFile['category']
export type MailStyle = Schemas['MailStyle']
/** 저장하거나 미리볼 메일 색과 부품 */
export type MailLook = Schemas['MailLookRequest']
export type ReceiptTemplate = Schemas['ReceiptTemplateView']
export type InterviewerAccount = Schemas['InterviewerAccount']

export const companyKeys = {
  profile: ['company', 'profile'] as const,
  postingSettings: ['company', 'posting-settings'] as const,
  evaluationSettings: ['company', 'evaluation-settings'] as const,
  noticeTemplates: ['company', 'notice-templates'] as const,
  files: (category: FileCategory) => ['company', 'files', category] as const,
  mailStyle: ['company', 'mail-style'] as const,
  receiptTemplate: ['company', 'receipt-template'] as const,
  interviewers: ['company', 'interviewers'] as const,
  hrMembers: ['company', 'hr-members'] as const,
}

/** 기업 설정의 면접관 계정. HR만 연다. */
export function useInterviewerAccounts() {
  return useQuery({
    queryKey: companyKeys.interviewers,
    queryFn: () => unwrap(api.GET('/api/companies/me/interviewers')),
  })
}

export function useCreateInterviewer() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['InterviewerAccountRequest']) =>
      unwrap(api.POST('/api/companies/me/interviewers', { body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: companyKeys.interviewers }),
  })
}

/** 기업 설정의 HR 담당자 계정. 같은 기업의 HR을 더한다 */
export function useHrMembers() {
  return useQuery({
    queryKey: companyKeys.hrMembers,
    queryFn: () => unwrap(api.GET('/api/companies/me/hr-members')),
  })
}

export function useCreateHrMember() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['HrAccountRequest']) =>
      unwrap(api.POST('/api/companies/me/hr-members', { body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: companyKeys.hrMembers }),
  })
}

export function useCompanyProfile() {
  return useQuery({
    queryKey: companyKeys.profile,
    queryFn: () => unwrap(api.GET('/api/companies/me/profile')),
  })
}

export function useSaveCompanyProfile() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['ProfileRequest']) =>
      unwrap(api.PUT('/api/companies/me/profile', { body })),
    onSuccess: (profile) => {
      queryClient.setQueryData(companyKeys.profile, profile)
      // 인재상이 바뀌면 평가 기준의 인재상 목록도 바뀐다
      void queryClient.invalidateQueries({ queryKey: companyKeys.evaluationSettings })
    },
  })
}

/** 서류 평가 비중과 인재상 중요도. 회사 글에서 AI가 인재상을 새로 찾을 수 있어 열 때마다 다시 받는다 */
export function useEvaluationSettings() {
  return useQuery({
    queryKey: companyKeys.evaluationSettings,
    queryFn: () => unwrap(api.GET('/api/companies/me/evaluation-settings')),
    refetchOnMount: 'always',
  })
}

export function useSaveEvaluationSettings() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['EvaluationSettingsRequest']) =>
      unwrap(api.PUT('/api/companies/me/evaluation-settings', { body })),
    onSuccess: (settings) => {
      queryClient.setQueryData(companyKeys.evaluationSettings, settings)
      // 비중을 따로 정하지 않은 작성 중 공고는 회사 설정을 따른다
      void queryClient.invalidateQueries({ queryKey: ['posting'] })
    },
  })
}

export function usePostingSettings() {
  return useQuery({
    queryKey: companyKeys.postingSettings,
    queryFn: () => unwrap(api.GET('/api/companies/me/posting-settings')),
  })
}

export function useSavePostingSettings() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['PostingSettingsRequest']) =>
      unwrap(api.PUT('/api/companies/me/posting-settings', { body })),
    onSuccess: (settings) => queryClient.setQueryData(companyKeys.postingSettings, settings),
  })
}

export function useNoticeTemplates() {
  return useQuery({
    queryKey: companyKeys.noticeTemplates,
    queryFn: () => unwrap(api.GET('/api/companies/me/notice-templates')),
  })
}

export function useSaveNoticeTemplate() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ type, ...body }: NoticeTemplate) =>
      unwrap(
        api.PUT('/api/companies/me/notice-templates/{type}', { params: { path: { type } }, body }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: companyKeys.noticeTemplates }),
  })
}

export function useCompanyFiles(category: FileCategory) {
  return useQuery({
    queryKey: companyKeys.files(category),
    queryFn: () => unwrap(api.GET('/api/companies/me/files', { params: { query: { category } } })),
  })
}

export function useUploadCompanyFile(category: FileCategory) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (file: File) => {
      const form = new FormData()
      form.append('file', file)
      return unwrap(
        api.POST('/api/companies/me/files', {
          params: { query: { category } },
          // openapi-fetch는 FormData를 그대로 보낸다
          body: form as unknown as { file: string },
        }),
      )
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: companyKeys.files(category) }),
  })
}

export function useDeleteCompanyFile(category: FileCategory) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (fileId: string) =>
      unwrap(api.DELETE('/api/companies/me/files/{fileId}', { params: { path: { fileId } } })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: companyKeys.files(category) }),
  })
}

export function companyFileUrl(fileId: string) {
  return `/api/companies/me/files/${fileId}/content`
}

/** 메일 꾸밈(색, 부품, 로고, 배너). 모든 안내 메일과 접수 확인 메일에 쓴다 */
export function useMailStyle() {
  return useQuery({
    queryKey: companyKeys.mailStyle,
    queryFn: () => unwrap(api.GET('/api/companies/me/mail-style')),
  })
}

export function useSaveMailLook() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (look: MailLook) => unwrap(api.PUT('/api/companies/me/mail-style', { body: look })),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: companyKeys.mailStyle })
      void queryClient.invalidateQueries({ queryKey: companyKeys.receiptTemplate })
    },
  })
}

/** 회사 로고 그림 주소. 설정 › 회사 소개에서 올리고, 안내 메일과 공고 포스터에 같이 쓴다 */
export const COMPANY_LOGO_URL = '/api/companies/me/logo'

/** 회사 로고를 올리거나(file) 지운다(null). 메일 꾸밈과 포스터 기본값이 같이 바뀌어 둘 다 다시 받는다 */
export function useCompanyLogo() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (file: File | null) => {
      if (!file) return unwrap(api.DELETE('/api/companies/me/logo'))
      const form = new FormData()
      form.append('file', file)
      return unwrap(
        api.POST('/api/companies/me/logo', {
          // openapi-fetch는 FormData를 그대로 보낸다
          body: form as unknown as { file: string },
        }),
      )
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: companyKeys.mailStyle })
      void queryClient.invalidateQueries({ queryKey: companyKeys.receiptTemplate })
      void queryClient.invalidateQueries({ queryKey: posterBrandKey })
    },
  })
}

/** 메일 배너. 배너 머리에 들어간다. 로고는 설정 › 회사 소개에서 올린다 (useCompanyLogo) */
export function useUploadMailBanner() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (file: File) => {
      const form = new FormData()
      form.append('file', file)
      // openapi-fetch는 FormData를 그대로 보낸다
      const body = form as unknown as { file: string }
      return unwrap(api.POST('/api/companies/me/mail-style/banner', { body }))
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: companyKeys.mailStyle })
      void queryClient.invalidateQueries({ queryKey: companyKeys.receiptTemplate })
    },
  })
}

export function useDeleteMailBanner() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => unwrap(api.DELETE('/api/companies/me/mail-style/banner')),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: companyKeys.mailStyle })
      void queryClient.invalidateQueries({ queryKey: companyKeys.receiptTemplate })
    },
  })
}

/** 고르는 중인 색과 부품으로 만든 예시 메일. 바꾸는 동안 앞 미리보기를 그대로 둔다 */
export function useMailStylePreview(look: MailLook | null) {
  return useQuery({
    queryKey: [...companyKeys.mailStyle, 'preview', look],
    enabled: look !== null,
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.GET('/api/companies/me/mail-style/preview', {
          params: {
            query: {
              color: look?.color,
              header: look?.header ?? undefined,
              box: look?.box ?? undefined,
            },
          },
        }),
      ),
  })
}

/** 접수 확인 메일 양식. 지원서를 내면 바로 가는 메일이라 AI는 쓰지 않고, 모든 공고에 같이 쓴다 */
export function useReceiptTemplate() {
  return useQuery({
    queryKey: companyKeys.receiptTemplate,
    queryFn: () => unwrap(api.GET('/api/companies/me/receipt-template')),
  })
}

export function useSaveReceiptTemplate() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: { subject: string; body: string }) =>
      unwrap(api.PUT('/api/companies/me/receipt-template', { body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: companyKeys.receiptTemplate }),
  })
}

/** 저장한 접수 확인 메일 양식으로 만든 예시 메일. 메일 색 · 로고를 바꾸면 새로 받는다 */
/** 저장한 접수 확인 메일 양식의 예시 메일. look을 주면 메일 꾸밈에서 고르는 중인 모양으로 그린다 */
export function useReceiptTemplatePreview(look?: MailLook) {
  return useQuery({
    queryKey: [...companyKeys.receiptTemplate, 'preview', look ?? null],
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.GET('/api/companies/me/receipt-template/preview', {
          params: {
            query: {
              color: look?.color,
              header: look?.header ?? undefined,
              box: look?.box ?? undefined,
            },
          },
        }),
      ),
  })
}
