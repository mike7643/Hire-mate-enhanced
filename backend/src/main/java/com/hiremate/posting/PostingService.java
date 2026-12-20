package com.hiremate.posting;

import com.hiremate.company.CompanyProfile;
import com.hiremate.company.CompanyService;
import com.hiremate.company.EvaluationSettings;
import com.hiremate.company.MailStyleService;
import com.hiremate.company.PosterBrand;
import com.hiremate.company.ReceiptTemplate;
import com.hiremate.company.ReceiptTemplateService;
import com.hiremate.file.FileContent;
import com.hiremate.file.FileService;
import com.hiremate.global.ApiException;
import com.hiremate.global.JsonText;
import com.hiremate.mail.MailPreview;
import com.hiremate.posting.application.DummyScreeningRubric;
import com.hiremate.posting.domain.JobPosting;
import com.hiremate.posting.domain.JobPostingRepository;
import com.hiremate.recruit.RecruitService;
import com.hiremate.recruit.RecruitmentInfo;
import com.hiremate.recruit.RecruitmentStatus;
import com.hiremate.recruit.StageDraft;
import com.hiremate.recruit.StageType;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.EnumSet;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.stream.Collectors;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** 공고 작성. 새 채용은 기업 공고 Template(설정의 회사 소개 · 복지 · 필수 안내 문구)으로 시작한다. */
@Service
public class PostingService {

    static final String DEFAULT_TITLE = "새 채용";
    /** 회사 소개에 근무 조건 내용이 없을 때 새 공고에 넣는 예시 값. 공고 작성 화면 근무 조건 칸의 예시 글과 같다. */
    static final String EXAMPLE_LOCATION = "서울 강남구 테헤란로 123";
    static final String EXAMPLE_WORK_HOURS = "주 5일(월~금) 10:00~19:00";
    static final String EXAMPLE_SALARY = "회사 내규에 따름";
    /** 근무지 칸 길이. PostingContentRequest, job_postings 테이블과 같다. */
    private static final int MAX_LOCATION = 100;
    /** 새 공고의 전형 절차. 서류 전형은 맨 앞에 고정이고(화면에서 고치거나 옮길 수 없다), 최종 합격은 화면이 끝에 붙인다. */
    static final List<StageDraft> DEFAULT_STAGES = List.of(new StageDraft("서류 전형", StageType.DOCUMENT),
            new StageDraft("1차 면접", StageType.INTERVIEW), new StageDraft("최종 면접", StageType.INTERVIEW));
    /** 수정안의 changedFields에서 전형 절차와 필수 제출 서류의 이름. 나머지는 PostingContent의 JSON 이름이다. */
    static final String STAGES_FIELD = "stages";
    static final String DOCUMENTS_FIELD = "requiredDocuments";

    private final JobPostingRepository postings;
    private final RecruitService recruits;
    private final CompanyService companies;
    private final MailStyleService mailStyles;
    private final ReceiptTemplateService receiptTemplates;
    private final ApplicationEventPublisher events;
    private final DummyScreeningRubric dummyRubric;
    private final FileService files;
    private final ObjectProvider<PostingCloseHold> closeHolds;

    public PostingService(JobPostingRepository postings, RecruitService recruits, CompanyService companies,
            MailStyleService mailStyles, ReceiptTemplateService receiptTemplates, ApplicationEventPublisher events,
            DummyScreeningRubric dummyRubric, FileService files, ObjectProvider<PostingCloseHold> closeHolds) {
        this.postings = postings;
        this.recruits = recruits;
        this.companies = companies;
        this.mailStyles = mailStyles;
        this.receiptTemplates = receiptTemplates;
        this.events = events;
        this.dummyRubric = dummyRubric;
        this.files = files;
        this.closeHolds = closeHolds;
    }

    @Transactional
    public PostingView createDraft(UUID companyId) {
        CompanyProfile profile = companies.profile(companyId);
        RecruitmentInfo recruitment = recruits.create(companyId, DEFAULT_TITLE, DEFAULT_STAGES);
        JobPosting posting = postings.save(new JobPosting(recruitment.id(), companyId, DEFAULT_TITLE,
                defaultLocation(profile.address()), profile.intro(), profile.benefits(),
                companies.postingSettings(companyId).requiredNotices()));
        // 근무 요일 · 시간과 급여는 회사 소개에 없는 내용이라 예시 값으로 채우고, HR이 공고에서 고친다
        posting.fillWorkConditions(EXAMPLE_WORK_HOURS, EXAMPLE_SALARY);
        PosterBrand brand = companies.posterBrand(companyId);
        posting.changeDesign(new PosterDesign(PosterDesign.Template.valueOf(brand.template()),
                PosterDesign.Mood.valueOf(brand.mood()), brand.color(), brand.decoration(), false,
                brand.logoFileId() != null, brand.logoFileId()));
        return toView(posting, recruitment, profile.name());
    }

    /** 작성 중이면 초안을 지우고, 종료된 채용은 기록을 보존하며 목록에서 제거한다. */
    @Transactional
    public void deleteRecruitment(UUID companyId, UUID recruitmentId) {
        JobPosting posting = lockPosting(companyId, recruitmentId);
        RecruitmentInfo recruitment = recruits.get(companyId, recruitmentId);
        if (recruitment.status() == RecruitmentStatus.CLOSED) {
            recruits.archiveClosed(companyId, recruitmentId);
            return;
        }
        requireDraft(recruitment);
        postings.delete(posting);
        postings.flush();
        recruits.deleteDraft(companyId, recruitmentId);
    }

    private JobPosting lockPosting(UUID companyId, UUID recruitmentId) {
        return postings.lockPosting(recruitmentId, companyId)
                .orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "POSTING_NOT_FOUND", "Posting not found."));
    }

    /** 새 공고의 근무지는 회사 주소로 채운다. 회사 주소가 없거나 근무지 칸(100자)에 들어가지 않으면 예시 값을 넣는다. */
    private static String defaultLocation(String address) {
        return !address.isBlank() && address.length() <= MAX_LOCATION ? address : EXAMPLE_LOCATION;
    }

    @Transactional(readOnly = true)
    public PostingView view(UUID companyId, UUID recruitmentId) {
        return toView(posting(companyId, recruitmentId), recruits.get(companyId, recruitmentId),
                companies.profile(companyId).name());
    }

    /** AI 수정 요청에 넘길 현재 본문과 전형 절차. */
    @Transactional(readOnly = true)
    public PostingDraftContext draftContext(UUID companyId, UUID recruitmentId) {
        JobPosting posting = posting(companyId, recruitmentId);
        RecruitmentInfo recruitment = recruits.get(companyId, recruitmentId);
        return new PostingDraftContext(recruitmentId, recruitment.status(), posting.content(),
                recruitment.stages().stream()
                        .map(stage -> new StageDraft(stage.name(), stage.type(), stage.icon())).toList(),
                requiredExtras(posting));
    }

    /**
     * 서류 평가 기준. 항목은 공고의 자격요건 · 우대사항 줄이고, 필수 표시는 공고 작성 화면에서 '필수'로 표시한 줄이다 (PostingRubric).
     * 유형 · 판정 기준은 담당자가 게시 전에 확인한 기준이다. 확인한 기준이 없는 예전 공고는 AI가 초안을 써서 판정한다.
     * 다른 기업의 채용이면 404다.
     */
    @Transactional(readOnly = true)
    public ScreeningRubric screeningRubric(UUID companyId, UUID recruitmentId) {
        JobPosting posting = posting(companyId, recruitmentId);
        return PostingRubric.of(dummyRubric.of(companyId, recruitmentId), posting.content(), posting.required(),
                posting.criteria());
    }

    /** 평가 기준 확인 화면. 게시한 공고는 잠겨 있다. 확인한 기준이 없는 예전 공고는 줄만 보인다. */
    @Transactional(readOnly = true)
    public PostingCriteria.CriteriaView criteria(UUID companyId, UUID recruitmentId) {
        JobPosting posting = posting(companyId, recruitmentId);
        return criteriaView(posting, recruits.get(companyId, recruitmentId));
    }

    private static PostingCriteria.CriteriaView criteriaView(JobPosting posting, RecruitmentInfo recruitment) {
        return posting.criteria().view(posting.content(), posting.required(),
                recruitment.status() != RecruitmentStatus.DRAFT);
    }

    /** 아직 초안도 확인한 기준도 없는 줄. 게시한 공고면 비어 있다 (AI에게 초안을 묻지 않는다). */
    @Transactional(readOnly = true)
    public List<PostingCriteria.CriteriaTarget> criteriaToDraft(UUID companyId, UUID recruitmentId) {
        JobPosting posting = posting(companyId, recruitmentId);
        if (recruits.get(companyId, recruitmentId).status() != RecruitmentStatus.DRAFT) {
            return List.of();
        }
        PostingCriteria criteria = posting.criteria();
        return PostingCriteria.targets(posting.content()).stream()
                .filter(target -> criteria.find(target.category(), target.text()) == null).toList();
    }

    /**
     * AI가 쓴 초안을 남긴다. 공고에 있는 줄, 아직 기준이 없는 줄만 받는다 (담당자가 확인한 기준을 덮어쓰지 않는다).
     * 초안은 확인 전이라 판정에 쓰지 않는다.
     */
    @Transactional
    public PostingCriteria.CriteriaView saveCriteriaDrafts(UUID companyId, UUID recruitmentId,
            List<PostingCriteria.CriteriaDraft> drafts) {
        JobPosting posting = lockPosting(companyId, recruitmentId);
        RecruitmentInfo recruitment = recruits.get(companyId, recruitmentId);
        requireDraft(recruitment);
        PostingCriteria saved = posting.criteria();
        List<PostingCriteria.Line> lines = new ArrayList<>();
        for (PostingCriteria.CriteriaTarget target : PostingCriteria.targets(posting.content())) {
            PostingCriteria.Line kept = saved.find(target.category(), target.text());
            if (kept != null) {
                lines.add(kept);
                continue;
            }
            String key = PostingCriteria.key(target.category(), target.text());
            drafts.stream().filter(draft -> PostingCriteria.key(draft.category(), draft.text()).equals(key))
                    .findFirst().ifPresent(draft -> lines.add(new PostingCriteria.Line(target.category(),
                            target.text(), draft.criterionType(), cut(draft.met()), cut(draft.partial()),
                            cut(draft.unmet()), cut(draft.confirm()), draft.blocked(), false)));
        }
        posting.changeCriteria(new PostingCriteria(lines));
        return criteriaView(posting, recruitment);
    }

    private static String cut(String text) {
        return text == null || text.length() <= PostingCriteria.MAX_RULE ? text
                : text.substring(0, PostingCriteria.MAX_RULE);
    }

    /**
     * 담당자가 줄마다 본 판정 기준을 확인한다. 공고의 모든 줄을 보내야 하고, 충족과 미충족 기준을 써야 한다.
     * 복합 경험형은 부분 충족 기준도 써야 한다. 채용 판단에 쓰면 안 되는 조건으로 표시된 줄은 기준 없이 확인한다 (판정하지 않는다).
     */
    @Transactional
    public PostingCriteria.CriteriaView confirmCriteria(UUID companyId, UUID recruitmentId,
            List<PostingCriteria.CriteriaInput> inputs) {
        JobPosting posting = lockPosting(companyId, recruitmentId);
        RecruitmentInfo recruitment = recruits.get(companyId, recruitmentId);
        requireDraft(recruitment);
        PostingCriteria saved = posting.criteria();
        List<PostingCriteria.Line> lines = new ArrayList<>();
        for (PostingCriteria.CriteriaTarget target : PostingCriteria.targets(posting.content())) {
            String key = PostingCriteria.key(target.category(), target.text());
            PostingCriteria.CriteriaInput input = inputs.stream()
                    .filter(item -> PostingCriteria.key(item.category(), item.text()).equals(key)).findFirst()
                    .orElseThrow(() -> new ApiException(HttpStatus.CONFLICT, "CRITERIA_CHANGED",
                            "The posting lines changed. Reload the criteria."));
            PostingCriteria.Line draft = saved.find(target.category(), target.text());
            boolean blocked = draft != null && draft.blocked();
            String confirm = draft == null ? "" : draft.confirm();
            if (blocked) {
                lines.add(new PostingCriteria.Line(target.category(), target.text(),
                        ScreeningRubric.CriterionType.SINGLE, "", null, "", confirm, true, true));
                continue;
            }
            boolean composite = input.criterionType() == ScreeningRubric.CriterionType.COMPOSITE;
            String partial = composite && input.partial() != null ? input.partial().strip() : "";
            if (input.met().isBlank() || input.unmet().isBlank() || composite && partial.isEmpty()) {
                throw new ApiException(HttpStatus.BAD_REQUEST, "CRITERIA_INCOMPLETE",
                        "Write the rules of every line: " + target.text());
            }
            lines.add(new PostingCriteria.Line(target.category(), target.text(), input.criterionType(),
                    input.met().strip(), composite ? partial : null, input.unmet().strip(), confirm, false, true));
        }
        posting.changeCriteria(new PostingCriteria(lines));
        return criteriaView(posting, recruitment);
    }

    /**
     * 게시하며 고정한 서류 평가 비중과 중요도. 작성 중이거나, 중요도가 생기기 전에 게시한 공고면 비어 있다.
     * 비어 있는 게시 공고는 지원자를 충족 개수 순으로 세운다.
     */
    @Transactional(readOnly = true)
    public Optional<PostingEvaluation> evaluation(UUID companyId, UUID recruitmentId) {
        JobPosting posting = posting(companyId, recruitmentId);
        return posting.getPublishedAt() == null ? Optional.empty() : Optional.ofNullable(posting.evaluation());
    }

    /**
     * 본문과 서류 필수 조건을 함께 저장한다. 게시 전에만 고칠 수 있다(requireDraft). 채용명이 바뀌면 채용 이름도 함께 바꾼다.
     * required가 null이면 표시는 그대로 두고, 본문에서 빠진 줄의 표시만 뺀다.
     */
    @Transactional
    public PostingView updateContent(UUID companyId, UUID recruitmentId, PostingContent content,
            RequiredCriteria required) {
        return updateContent(companyId, recruitmentId, content, required, null, null, null);
    }

    /**
     * blind가 null이면 블라인드 여부를, form이 null이면 지원서 구성을 그대로 둔다. 블라인드면 학력 칸은 비워 저장하고,
     * 지원서 구성은 바뀐 블라인드 여부로 검사한다 (블라인드 채용은 학력 칸을 켤 수 없다).
     * evaluation이 null이면 비중과 중요도를 그대로 두고, 본문에서 빠진 줄의 중요도만 뺀다.
     */
    @Transactional
    public PostingView updateContent(UUID companyId, UUID recruitmentId, PostingContent content,
            RequiredCriteria required, Boolean blind, ApplicationFormSpec form, PostingEvaluation evaluation) {
        JobPosting posting = posting(companyId, recruitmentId);
        requireDraft(recruits.get(companyId, recruitmentId));
        ApplicationFormSpec checked = form == null ? posting.getApplicationForm() : form.normalized();
        if (checked != null) {
            checked.validate(blind == null ? posting.isBlind() : blind);
        }
        if (form != null) {
            posting.changeApplicationForm(checked);
        }
        if (blind != null) {
            posting.changeBlind(blind);
        }
        posting.update(content);
        if (required != null) {
            posting.markRequired(required);
        }
        if (evaluation != null) {
            if (evaluation.areas() != null) {
                evaluation.areas().checked();
            }
            posting.changeEvaluation(evaluation);
        }
        recruits.rename(companyId, recruitmentId, content.title());
        return view(companyId, recruitmentId);
    }

    /** 디자인 변경도 공고 게시 전에 HR이 실행한다. 타 기업 파일 ID를 주입할 수 없다. */
    @Transactional
    public PostingView updatePoster(UUID companyId, UUID recruitmentId, PosterDesign design) {
        JobPosting posting = posting(companyId, recruitmentId);
        RecruitmentInfo recruitment = recruits.get(companyId, recruitmentId);
        requireDraft(recruitment);
        if (!recruitment.stages().stream().map(stage -> stage.name()).toList()
                .containsAll(design.stageIcons().keySet())) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_POSTER_STAGE", "현재 공고의 전형만 지정할 수 있어요.");
        }
        UUID logo = design.logoFileId();
        UUID oldLogo = posting.design() == null ? null : posting.design().logoFileId();
        if (logo != null && !logo.equals(oldLogo) && !logo.equals(companies.posterBrand(companyId).logoFileId())) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_POSTER_LOGO", "등록한 기업 로고만 사용할 수 있어요.");
        }
        posting.changeDesign(design);
        return view(companyId, recruitmentId);
    }

    @Transactional(readOnly = true)
    public FileContent posterLogo(UUID companyId, UUID recruitmentId) {
        JobPosting posting = posting(companyId, recruitmentId);
        PosterDesign design = posting.design();
        if (design == null || !design.showLogo() || design.logoFileId() == null) {
            throw new ApiException(HttpStatus.NOT_FOUND, "LOGO_NOT_FOUND", "공고 로고가 없어요.");
        }
        return files.read(companyId, design.logoFileId());
    }

    @Transactional(readOnly = true)
    public FileContent publicPosterLogo(UUID postingId) {
        PublicPostingView published = publicView(postingId);
        if (published.poster() == null || !published.poster().enabled()) {
            throw new ApiException(HttpStatus.NOT_FOUND, "LOGO_NOT_FOUND", "공고 로고가 없어요.");
        }
        JobPosting posting = postings.findById(postingId).orElseThrow();
        return posterLogo(posting.getCompanyId(), posting.getRecruitmentId());
    }

    @Transactional
    public PostingView suggest(UUID companyId, UUID recruitmentId, PostingSuggestion suggestion) {
        JobPosting posting = posting(companyId, recruitmentId);
        requireDraft(recruits.get(companyId, recruitmentId));
        posting.suggest(JsonText.write(suggestion));
        return view(companyId, recruitmentId);
    }

    /**
     * HR이 공고 작성 화면에서 전형 절차를 직접 정한다. 이름이 같은 전형이 둘이면 안내가 섞여 400이다.
     * 수정안에 전형 절차가 있으면 HR이 직접 정한 것을 따르고 수정안에서 뺀다. 게시한 뒤에는 바꿀 수 없다(409).
     */
    @Transactional
    public PostingView changeStages(UUID companyId, UUID recruitmentId, List<StageDraft> plan) {
        JobPosting posting = posting(companyId, recruitmentId);
        if (plan.stream().map(StageDraft::name).distinct().count() < plan.size()) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "DUPLICATE_STAGE_NAME", "Stage names must be unique.");
        }
        recruits.replaceStages(companyId, recruitmentId, plan);
        PostingSuggestion suggestion = JsonText.read(posting.getPendingSuggestion(), PostingSuggestion.class);
        if (suggestion != null && suggestion.changedFields().contains(STAGES_FIELD)) {
            keepRest(posting, suggestion, Set.of(STAGES_FIELD));
        }
        return view(companyId, recruitmentId);
    }

    /**
     * 수정안을 적용한다. 고른 칸만 수정안으로 바꾸고, 나머지 바뀐 칸은 수정안으로 남긴다.
     *
     * @param fields 적용할 칸 이름(changedFields의 이름). 비어 있으면 바뀐 칸을 모두 적용한다
     */
    @Transactional
    public PostingView applySuggestion(UUID companyId, UUID recruitmentId, List<String> fields) {
        JobPosting posting = posting(companyId, recruitmentId);
        PostingSuggestion suggestion = JsonText.read(posting.getPendingSuggestion(), PostingSuggestion.class);
        if (suggestion == null) {
            throw new ApiException(HttpStatus.CONFLICT, "NO_SUGGESTION", "There is no suggestion to apply.");
        }
        Set<String> chosen = chosenFields(suggestion, fields);
        requireDraft(recruits.get(companyId, recruitmentId));
        boolean stages = chosen.contains(STAGES_FIELD) && suggestion.stages() != null;
        boolean documents = chosen.contains(DOCUMENTS_FIELD) && suggestion.requiredExtras() != null;
        PostingContent merged = merge(posting.content(), suggestion.content(), chosen);
        posting.update(merged);
        recruits.rename(companyId, recruitmentId, merged.title());
        if (stages) {
            recruits.replaceStages(companyId, recruitmentId, suggestion.stages());
        }
        if (documents && posting.getApplicationForm() != null) {
            posting.changeApplicationForm(withExtras(posting.getApplicationForm(), suggestion.requiredExtras()));
        } else if (documents) {
            posting.changeRequiredExtras(suggestion.requiredExtras().stream().map(Enum::name).sorted().toList());
        }
        keepRest(posting, suggestion, chosen);
        return view(companyId, recruitmentId);
    }

    /**
     * 수정안을 되돌린다. 고른 칸만 수정안에서 빼고 나머지는 남긴다.
     *
     * @param fields 되돌릴 칸 이름. 비어 있으면 수정안 전체를 되돌린다
     */
    @Transactional
    public PostingView discardSuggestion(UUID companyId, UUID recruitmentId, List<String> fields) {
        JobPosting posting = posting(companyId, recruitmentId);
        PostingSuggestion suggestion = JsonText.read(posting.getPendingSuggestion(), PostingSuggestion.class);
        if (suggestion != null) {
            keepRest(posting, suggestion, chosenFields(suggestion, fields));
        }
        return view(companyId, recruitmentId);
    }

    /** 처리할 칸. 수정안이 바꾸지 않은 칸만 골랐으면 400이다. */
    private static Set<String> chosenFields(PostingSuggestion suggestion, List<String> fields) {
        if (fields == null || fields.isEmpty()) {
            return Set.copyOf(suggestion.changedFields());
        }
        Set<String> chosen = fields.stream().filter(suggestion.changedFields()::contains).collect(Collectors.toSet());
        if (chosen.isEmpty()) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "NOT_IN_SUGGESTION",
                    "The suggestion does not change these fields.");
        }
        return chosen;
    }

    /**
     * 처리한 칸을 뺀 수정안을 남긴다. 남은 칸이 없으면 수정안을 지운다.
     * 남은 수정안의 본문은 지금 공고에서 남은 칸만 수정안으로 바꾼 것이다. 그 사이 HR이 고친 칸을 덮지 않는다.
     */
    private static void keepRest(JobPosting posting, PostingSuggestion suggestion, Set<String> done) {
        List<String> rest = suggestion.changedFields().stream().filter(field -> !done.contains(field)).toList();
        if (rest.isEmpty()) {
            posting.clearSuggestion();
            return;
        }
        Set<String> restFields = Set.copyOf(rest);
        posting.suggest(JsonText.write(new PostingSuggestion(merge(posting.content(), suggestion.content(), restFields),
                restFields.contains(STAGES_FIELD) ? suggestion.stages() : null,
                restFields.contains(DOCUMENTS_FIELD) ? suggestion.requiredExtras() : null, rest)));
    }

    /** fields에 있는 칸만 suggested에서, 나머지는 current에서 가져온다. 칸 이름은 PostingContent의 JSON 이름이다. */
    private static PostingContent merge(PostingContent current, PostingContent suggested, Set<String> fields) {
        return new PostingContent(
                pick(fields, "title", current.title(), suggested.title()),
                pick(fields, "jobCategory", current.jobCategory(), suggested.jobCategory()),
                pick(fields, "employmentType", current.employmentType(), suggested.employmentType()),
                pick(fields, "career", current.career(), suggested.career()),
                pick(fields, "location", current.location(), suggested.location()),
                pick(fields, "intro", current.intro(), suggested.intro()),
                pick(fields, "duties", current.duties(), suggested.duties()),
                pick(fields, "qualifications", current.qualifications(), suggested.qualifications()),
                pick(fields, "preferred", current.preferred(), suggested.preferred()),
                pick(fields, "benefits", current.benefits(), suggested.benefits()),
                pick(fields, "headcount", current.headcount(), suggested.headcount()),
                pick(fields, "position", current.position(), suggested.position()),
                pick(fields, "education", current.education(), suggested.education()),
                pick(fields, "workHours", current.workHours(), suggested.workHours()),
                pick(fields, "salary", current.salary(), suggested.salary()),
                pick(fields, "roles", current.roles(), suggested.roles()), current.blind());
    }

    private static <T> T pick(Set<String> fields, String name, T current, T suggested) {
        return fields.contains(name) ? suggested : current;
    }

    /** 지원자에게 보낼 접수 확인 메일. 보내는 때의 설정 › 안내 메일 양식에 지원자 값을 채우고 필수 문구를 붙인다. */
    @Transactional(readOnly = true)
    public ReceiptMail receiptMail(UUID companyId, UUID recruitmentId, String applicantName, int applicationNo) {
        JobPosting posting = posting(companyId, recruitmentId);
        String companyName = companies.profile(companyId).name();
        ReceiptTemplate filled = receiptTemplates.template(companyId).fill(companyName, posting.getTitle(),
                applicantName, applicationNo);
        return new ReceiptMail(filled.subject(), filled.toMail(companyName, posting.getTitle()),
                mailStyles.brand(companyId));
    }

    /** 게시 화면에 보여 줄 접수 확인 메일. 지금 설정의 양식으로 만들고 지원자 이름과 지원번호는 예시다. */
    @Transactional(readOnly = true)
    public MailPreview receiptPreview(UUID companyId, UUID recruitmentId) {
        ReceiptMail receipt = receiptMail(companyId, recruitmentId, "홍길동", 1);
        return MailPreview.of(receipt.subject(), receipt.content(), receipt.brand());
    }

    /**
     * HR이 접수 기간을 정해 게시한다. AI는 게시하지 않는다. 이미 지난 시작 시간은 게시한 때로 고친다.
     * 서류 평가 비중과 중요도는 이때 값으로 고정해, 그 뒤 회사 설정이 바뀌어도 모든 지원자를 같은 기준으로 세운다.
     * 자격요건 · 우대사항의 모든 줄에 담당자가 확인한 판정 기준이 있어야 게시한다.
     */
    @Transactional
    public PostingView publish(UUID companyId, UUID recruitmentId, UUID memberId, Instant openAt, Instant closeAt) {
        Instant now = Instant.now();
        if (!closeAt.isAfter(openAt) || !closeAt.isAfter(now)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_PERIOD", "Check the application period.");
        }
        JobPosting posting = lockPosting(companyId, recruitmentId);
        requireBlindConditions(posting);
        if (!posting.criteria().confirmedFor(posting.content())) {
            throw new ApiException(HttpStatus.CONFLICT, "CRITERIA_NOT_CONFIRMED",
                    "Confirm the screening criteria of every line before publishing.");
        }
        recruits.publish(companyId, recruitmentId);
        EvaluationSettings settings = companies.evaluationSettings(companyId);
        posting.freezeEvaluation(settings.areas(), settings.talentMarks());
        posting.publish(openAt.isBefore(now) ? now : openAt, closeAt, memberId);
        return view(companyId, recruitmentId);
    }

    /** 블라인드 채용은 자격 요건 · 우대 사항에 학력 · 출신 학교 조건이 있으면 게시하지 않는다. */
    private static void requireBlindConditions(JobPosting posting) {
        if (!posting.isBlind()) {
            return;
        }
        PostingContent content = posting.content();
        List<String> lines = new ArrayList<>(BlindTerms.linesWithBlindTerms(content.qualifications()));
        lines.addAll(BlindTerms.linesWithBlindTerms(content.preferred()));
        if (!lines.isEmpty()) {
            throw new ApiException(HttpStatus.CONFLICT, "BLIND_CONDITION",
                    "A blind posting cannot use education or school conditions: " + String.join(" / ", lines));
        }
    }

    /** 접수를 마감하고 첫 전형을 시작한다. 이미 마감했으면 그대로 둔다. */
    @Transactional
    public PostingView close(UUID companyId, UUID recruitmentId) {
        JobPosting posting = posting(companyId, recruitmentId);
        if (posting.getPublishedAt() == null) {
            throw new ApiException(HttpStatus.CONFLICT, "POSTING_NOT_PUBLISHED", "The posting is not published.");
        }
        if (posting.getClosedAt() == null) {
            posting.close();
            recruits.startFirstStage(companyId, recruitmentId).ifPresent(stage ->
                    events.publishEvent(new PostingClosed(recruitmentId, companyId, stage.id())));
        }
        return view(companyId, recruitmentId);
    }

    /** 접수 기간이 끝난 공고를 찾아 마감한다. 마감을 미룰 이유(PostingCloseHold)가 있는 공고는 다음에 다시 본다. */
    @Transactional
    public int closeExpired(Instant now) {
        List<JobPosting> expired = postings.findByClosedAtIsNullAndCloseAtBefore(now).stream()
                .filter(posting -> closeHolds.orderedStream()
                        .noneMatch(hold -> hold.holds(posting.getId(), posting.getCloseAt(), now)))
                .toList();
        expired.forEach(posting -> close(posting.getCompanyId(), posting.getRecruitmentId()));
        return expired.size();
    }

    /** 지원자용 공고. 게시하지 않은 공고는 찾지 못한 것으로 다룬다. */
    @Transactional(readOnly = true)
    public PublicPostingView publicView(UUID postingId) {
        JobPosting posting = postings.findById(postingId)
                .filter(found -> found.getPublishedAt() != null)
                .orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "POSTING_NOT_FOUND", "Posting not found."));
        RecruitmentInfo recruitment = recruits.get(posting.getCompanyId(), posting.getRecruitmentId());
        CompanyProfile company = companies.profile(posting.getCompanyId());
        return new PublicPostingView(posting.getId(), company.name(),
                posting.content(), List.copyOf(posting.getNotices()),
                recruitment.stages().stream()
                        .map(stage -> new PublicPostingView.PublicStage(stage.name(), stage.type(), stage.icon()))
                        .toList(),
                documents(posting), posting.getOpenAt(), posting.getCloseAt(),
                state(posting, Instant.now()), posting.design(), company.address(), posting.getApplicationForm());
    }

    /** 지원서 접수에 필요한 공고 정보. 접수 중이 아니면 409다. */
    @Transactional(readOnly = true)
    public ApplicationTarget openTarget(UUID postingId) {
        ApplicationWindow window = applicationWindow(postingId);
        if (window.state() != PublicPostingView.State.OPEN) {
            throw new ApiException(HttpStatus.CONFLICT, "POSTING_NOT_OPEN", "The posting is not open.");
        }
        return window.target();
    }

    /** 지원서 접수에 필요한 공고 정보와 접수 기간. 게시하지 않은 공고는 404다. */
    @Transactional(readOnly = true)
    public ApplicationWindow applicationWindow(UUID postingId) {
        PublicPostingView view = publicView(postingId);
        JobPosting posting = postings.findById(postingId).orElseThrow();
        return new ApplicationWindow(new ApplicationTarget(posting.getId(), posting.getRecruitmentId(),
                posting.getCompanyId(), view.companyName(), posting.getTitle(), requiredExtras(posting),
                posting.isBlind(), posting.getApplicationForm()), view.state(), posting.getCloseAt(),
                posting.getClosedAt());
    }

    static PublicPostingView.State state(JobPosting posting, Instant now) {
        if (posting.getClosedAt() != null || !now.isBefore(posting.getCloseAt())) {
            return PublicPostingView.State.CLOSED;
        }
        return now.isBefore(posting.getOpenAt()) ? PublicPostingView.State.UPCOMING : PublicPostingView.State.OPEN;
    }

    JobPosting posting(UUID companyId, UUID recruitmentId) {
        return postings.findByRecruitmentIdAndCompanyId(recruitmentId, companyId)
                .orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "POSTING_NOT_FOUND", "Posting not found."));
    }

    /**
     * 게시한 공고는 본문 · 전형 절차 · 필수 제출 서류를 바꿀 수 없다. 모든 지원자가 같은 공고를 보고 지원하게 한다.
     * 일정 · 장소가 바뀔 수 있는 전형별 안내만 채용이 끝나기 전까지 고칠 수 있다 (NoticeService.changeGuide).
     */
    private static void requireDraft(RecruitmentInfo recruitment) {
        if (recruitment.status() != RecruitmentStatus.DRAFT) {
            throw new ApiException(HttpStatus.CONFLICT, "RECRUITMENT_LOCKED", "A published posting cannot change.");
        }
    }

    /**
     * 필수로 받는 추가 서류. 지원서 구성이 있으면 구성에서 정한다: 파일 필수면 포트폴리오, 자격 칸 필수면 자격증.
     * 공고 AI가 보는 값과 화면의 필수 서류 표시가 구성과 어긋나지 않게 한다.
     */
    static Set<DocumentType> requiredExtras(JobPosting posting) {
        Set<DocumentType> extras = EnumSet.noneOf(DocumentType.class);
        ApplicationFormSpec form = posting.getApplicationForm();
        if (form == null) {
            posting.getRequiredExtras().forEach(name -> extras.add(DocumentType.valueOf(name)));
            return extras;
        }
        if (form.files() == ApplicationFormSpec.FilePolicy.REQUIRED) {
            extras.add(DocumentType.PORTFOLIO);
        }
        if (form.section(ApplicationFormSpec.SectionKind.CERTIFICATE).required()) {
            extras.add(DocumentType.CERTIFICATE);
        }
        return extras;
    }

    /** 공고 AI의 필수 서류 수정안을 지원서 구성에 옮긴다. 포트폴리오는 파일 필수, 자격증은 자격 칸 필수다. */
    private static ApplicationFormSpec withExtras(ApplicationFormSpec form, Set<DocumentType> extras) {
        ApplicationFormSpec.FilePolicy files = extras.contains(DocumentType.PORTFOLIO)
                ? ApplicationFormSpec.FilePolicy.REQUIRED
                : form.files() == ApplicationFormSpec.FilePolicy.REQUIRED ? ApplicationFormSpec.FilePolicy.OPTIONAL
                : form.files();
        boolean certificate = extras.contains(DocumentType.CERTIFICATE);
        return new ApplicationFormSpec(form.sections().stream()
                .map(section -> section.kind() != ApplicationFormSpec.SectionKind.CERTIFICATE ? section
                        : new ApplicationFormSpec.FormSection(section.kind(), section.enabled() || certificate,
                                certificate, section.skills()))
                .toList(), files, form.questions());
    }

    /** 공고에 보이는 제출 서류. 지원서 구성이 있으면 구성을 따르고, 없으면(이전에 게시한 공고) PDF 서류 목록이다. */
    private static List<RequiredDocument> documents(JobPosting posting) {
        ApplicationFormSpec form = posting.getApplicationForm();
        return form == null ? documents(requiredExtras(posting)) : documents(form);
    }

    /**
     * 지원서 구성이 있는 공고의 제출 서류: 칸과 회사 문항을 직접 쓰는 지원서와 구성의 파일 정책이다. 자기소개서 PDF는 받지 않는다.
     * 파일 필수는 이력서나 포트폴리오 중 하나 이상이라 한 줄로 적는다.
     */
    static List<RequiredDocument> documents(ApplicationFormSpec form) {
        List<RequiredDocument> rows = new ArrayList<>();
        rows.add(new RequiredDocument(DocumentType.COVER_LETTER, "지원서 직접 작성", "", true));
        if (form.files() != ApplicationFormSpec.FilePolicy.NONE) {
            boolean required = form.files() == ApplicationFormSpec.FilePolicy.REQUIRED;
            rows.add(new RequiredDocument(DocumentType.RESUME, required ? "이력서나 포트폴리오" : "이력서 · 포트폴리오",
                    "PDF", required));
            rows.add(new RequiredDocument(DocumentType.EXPERIENCE, DocumentType.EXPERIENCE.label(),
                    DocumentType.EXPERIENCE.format(), false));
        }
        return rows;
    }

    static List<RequiredDocument> documents(Set<DocumentType> extras) {
        return Arrays.stream(DocumentType.values())
                .filter(type -> type != DocumentType.EXPERIENCE)
                .map(type -> new RequiredDocument(type, type.label(), type.format(),
                        type.alwaysRequired() || extras.contains(type)))
                .toList();
    }

    private PostingView toView(JobPosting posting, RecruitmentInfo recruitment, String companyName) {
        List<PostingView.PostingStage> stages = recruitment.stages().stream()
                .map(stage -> new PostingView.PostingStage(stage.id(), stage.name(), stage.type(), stage.status(),
                        stage.icon()))
                .toList();
        PostingSuggestion suggestion = JsonText.read(posting.getPendingSuggestion(), PostingSuggestion.class);
        PostingView.PostingSuggestionView suggestionView = suggestion == null
                ? null
                : new PostingView.PostingSuggestionView(
                suggestion.content(),
                suggestion.stages() == null ? null : suggestion.stages().stream()
                        .map(stage -> new PostingView.PostingStage(
                                null, stage.name(), stage.type(), null, stage.icon()))
                        .toList(),
                suggestion.requiredExtras() == null ? null : documents(suggestion.requiredExtras()),
                suggestion.changedFields());
        return new PostingView(posting.getId(), recruitment.id(), companyName, recruitment.status(),
                posting.content(), List.copyOf(posting.getNotices()), stages, documents(posting),
                posting.getOpenAt(), posting.getCloseAt(), posting.getPublishedAt(), posting.getClosedAt(),
                suggestionView, posting.design(), posting.required(), posting.getApplicationForm(),
                evaluationView(posting), posting.criteria().confirmedFor(posting.content()));
    }

    private PostingView.EvaluationView evaluationView(JobPosting posting) {
        PostingEvaluation evaluation = posting.evaluation();
        return evaluation == null ? null : new PostingView.EvaluationView(evaluation.areas(),
                companies.evaluationSettings(posting.getCompanyId()).areas(), evaluation.qualifications(),
                evaluation.preferred());
    }
}
