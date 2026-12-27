package com.hiremate.screening;

import com.hiremate.activity.ActivityService;
import com.hiremate.apply.AnalysisStatus;
import com.hiremate.apply.ApplicantDetail;
import com.hiremate.apply.ApplicantDocument;
import com.hiremate.apply.ApplicantInfo;
import com.hiremate.apply.ApplicationService;
import com.hiremate.apply.CriterionMark;
import com.hiremate.company.CompanyService;
import com.hiremate.company.Talent;
import com.hiremate.global.ApiException;
import com.hiremate.posting.BlindMask;
import com.hiremate.posting.PostingEvaluation;
import com.hiremate.posting.PostingService;
import com.hiremate.posting.ScreeningRubric;
import com.hiremate.recruit.RecruitService;
import com.hiremate.recruit.RecruitmentInfo;
import com.hiremate.recruit.StageInfo;
import com.hiremate.recruit.StageStatus;
import com.hiremate.recruit.StageType;
import com.hiremate.screening.application.WeightedFit;
import com.hiremate.screening.domain.StageCandidate;
import com.hiremate.screening.domain.StageCandidateRepository;
import com.hiremate.screening.domain.StageTab;
import com.hiremate.screening.domain.StageTabRepository;
import com.hiremate.screening.domain.TabSelection;
import com.hiremate.screening.domain.TabSelectionRepository;
import java.math.BigDecimal;
import java.text.Collator;
import java.util.Collection;
import java.util.Comparator;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.function.Function;
import java.util.stream.Collectors;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * 공통 전형 화면 (FR-10 ~ FR-24). 지원자 상태를 바꾸는 유일한 모듈이다.
 * 선택 지원자는 탭마다 따로 두고, AI Chat의 선택 편집 명령도 이 서비스가 대상과 권한을 검증한 뒤 탭에 실행한다.
 * 결정한 지원자는 탭에 행이 남아도 선택 지원자에 보이지 않는다. 빼기 · 비우기 · 교체는 보이는 선택 지원자에만
 * 적용하므로, 결정을 되돌리면 그 지원자는 원래 탭에 AI 표시 그대로 돌아온다.
 */
@Service
public class ScreeningService {

    /** 점수 높은 순. 점수가 없으면 뒤에 선다. */
    private static final Comparator<BigDecimal> HIGH_FIRST = Comparator.nullsLast(Comparator.reverseOrder());

    /** 순서 값이 같은 지원자는 이름 가나다순이다. */
    private static final Collator NAME_ORDER = Collator.getInstance(Locale.KOREAN);

    private final StageCandidateRepository candidates;
    private final StageTabRepository tabRepository;
    private final TabSelectionRepository selections;
    private final StageTabService tabs;
    private final RecruitService recruits;
    private final ApplicationService applications;
    private final PostingService postings;
    private final ActivityService activity;
    private final CompanyService companies;
    private final ApplicationEventPublisher events;

    public ScreeningService(StageCandidateRepository candidates, StageTabRepository tabRepository,
            TabSelectionRepository selections, StageTabService tabs, RecruitService recruits,
            ApplicationService applications, PostingService postings, ActivityService activity,
            CompanyService companies, ApplicationEventPublisher events) {
        this.candidates = candidates;
        this.tabRepository = tabRepository;
        this.selections = selections;
        this.tabs = tabs;
        this.recruits = recruits;
        this.applications = applications;
        this.postings = postings;
        this.activity = activity;
        this.companies = companies;
        this.events = events;
    }

    /** 전형을 시작하며 대상 지원자를 넣고 첫 탭을 만든다. 첫 전형은 지원자 전원, 이후 전형은 앞 전형 합격자다. */
    @Transactional
    public void startStage(UUID companyId, UUID stageId, Collection<UUID> applicationIds) {
        if (candidates.existsByStageId(stageId)) {
            return;
        }
        RecruitmentInfo recruitment = recruits.getByStage(companyId, stageId);
        candidates.saveAll(applicationIds.stream()
                .map(applicationId -> new StageCandidate(stageId, recruitment.id(), companyId, applicationId))
                .toList());
        if (!tabRepository.existsByStageId(stageId)) {
            tabRepository.save(new StageTab(companyId, stageId, 1));
        }
        events.publishEvent(new StageCandidatesStarted(companyId, stageId, List.copyOf(applicationIds)));
    }

    /** 전형 전체 지원자 ID. 면접처럼 공통 설정을 적용하는 업무 모듈이 사용한다. */
    @Transactional(readOnly = true)
    public List<UUID> applicationIds(UUID companyId, UUID stageId) {
        recruits.getByStage(companyId, stageId);
        return candidates.findByStageIdAndCompanyId(stageId, companyId).stream()
                .map(StageCandidate::getApplicationId).toList();
    }

    @Transactional(readOnly = true)
    public StageOverview overview(UUID companyId, UUID stageId) {
        RecruitmentInfo recruitment = recruits.getByStage(companyId, stageId);
        StageInfo stage = recruitment.stage(stageId).orElseThrow();
        Map<UUID, List<StageCandidate>> byStage = candidates
                .findByRecruitmentIdAndCompanyId(recruitment.id(), companyId).stream()
                .collect(Collectors.groupingBy(StageCandidate::getStageId));
        List<StageCandidate> current = byStage.getOrDefault(stageId, List.of());
        List<StageOverview.StageStep> steps = recruitment.stages().stream()
                .map(step -> new StageOverview.StageStep(step.id(), step.name(), step.type(), step.status(),
                        byStage.containsKey(step.id()) ? (long) byStage.get(step.id()).size() : null, step.icon()))
                .toList();
        Optional<PostingEvaluation> evaluation = stage.type() == StageType.DOCUMENT
                ? postings.evaluation(companyId, recruitment.id()) : Optional.empty();
        return new StageOverview(stageId, stage.name(), stage.type(), stage.status(),
                recruitment.isLastStage(stageId), recruitment.id(), recruitment.title(), recruitment.status(),
                postings.view(companyId, recruitment.id()).postingId(),
                applications.count(companyId, recruitment.id()), steps, counts(current),
                current.stream().anyMatch(candidate -> candidate.getScore() != null), stage.confirmedAt(),
                stage.confirmedByName(), current.stream().filter(StageCandidate::isUndecidedAtConfirm).count(),
                evaluation.map(PostingEvaluation::levels).orElse(null),
                evaluation.map(PostingEvaluation::areas).orElse(null));
    }

    /**
     * 전체 지원자 리스트. 서류 전형은 선 위(필수 자격요건 통과 · ↑로 올림) 지원자를 먼저, 그 안에서 공고에 고정한 비중과
     * 중요도로 센 값(WeightedFit)이 큰 순으로 세우고 같으면 이름 순이다. 비중이 생기기 전에 게시한 공고는 자격요건 + 우대사항
     * 충족 개수에 상으로 판정한 인재상 개수를 더한 값으로 센다. 부분 충족은 필수 자격요건을 채운 것으로 보고, 순서에서는
     * 충족의 절반으로 센다. 확인 필요인 필수 자격요건은 통과로 보고, 순서에서는 0으로 센다. 분석이 끝나지 않은 지원자는
     * 선 아래 맨 뒤다.
     * 평가 전형은 점수 높은 순이다. filter에 맞지 않는 지원자는 빠진다.
     */
    @Transactional(readOnly = true)
    public CandidatePage candidates(UUID companyId, UUID stageId, UUID tabId, String query, CandidateFilter filter,
            int page, int size) {
        StageContext context = context(companyId, stageId);
        List<StageCandidate> all = candidates.findByStageIdAndCompanyId(stageId, companyId);
        Map<UUID, TabSelection> selected = tabId == null ? Map.of() : visible(tabs.tab(companyId, stageId, tabId), all);
        Set<UUID> suspects = schoolSuspects(context, all);
        List<CandidateRow> rows = rows(context, all, selected, filter, suspects);
        if (query != null && !query.isBlank()) {
            // 화면 검색은 이름만 찾는다. 경력 · 키워드로 찾기는 AI Chat이 맡는다
            String keyword = query.trim().toLowerCase(Locale.ROOT);
            rows = rows.stream().filter(row -> matches(row, keyword)).toList();
        }
        int from = Math.min(Math.max(page, 0) * Math.clamp(size, 1, 200), rows.size());
        int to = Math.min(from + Math.clamp(size, 1, 200), rows.size());
        return new CandidatePage(rows.size(), rows.subList(from, to), rows.stream().map(CandidateRow::applicationId)
                .filter(suspects::contains).toList());
    }

    /** 탭의 선택 지원자. 넣은 순서이고, 결정한 지원자는 빠진다. */
    @Transactional(readOnly = true)
    public CandidatePage selection(UUID companyId, UUID stageId, UUID tabId) {
        StageContext context = context(companyId, stageId);
        List<StageCandidate> all = candidates.findByStageIdAndCompanyId(stageId, companyId);
        Map<UUID, TabSelection> selected = visible(tabs.tab(companyId, stageId, tabId), all);
        // 넣은 순서대로, 한 번에 넣었으면 리스트 순서대로 둔다
        List<CandidateRow> rows = rows(context, all, selected, CandidateFilter.NONE, Set.of()).stream()
                .filter(CandidateRow::selected)
                .sorted(Comparator.comparing(row -> selected.get(row.applicationId()).getSelectedAt()))
                .toList();
        return new CandidatePage(rows.size(), rows);
    }

    /** HR이 직접 넣는다. 테두리 없이 들어가고, 서류 전형의 기준 미달 지원자는 ↑로 올린 뒤에만 넣는다. */
    @Transactional
    public void add(UUID companyId, UUID stageId, UUID tabId, Collection<UUID> applicationIds) {
        add(companyId, stageId, tabId, applicationIds, false);
    }

    private void add(UUID companyId, UUID stageId, UUID tabId, Collection<UUID> applicationIds, boolean byAi) {
        StageContext context = activeContext(companyId, stageId);
        StageTab tab = tabs.tab(companyId, stageId, tabId);
        Map<UUID, TabSelection> rows = tabRows(tab);
        for (StageCandidate candidate : targets(companyId, stageId, applicationIds)) {
            requireSelectable(context, candidate);
            TabSelection row = rows.get(candidate.getApplicationId());
            if (row == null) {
                selections.save(new TabSelection(tab.getId(), candidate.getApplicationId(), byAi));
            } else if (byAi) {
                row.markAi(true);
            }
        }
    }

    /** Chat으로 넣는다. 이미 선택 지원자에 있던 지원자까지 테두리를 붙이고, 넣을 수 있는 조건은 직접 넣기와 같다. */
    @Transactional
    public void addByAi(UUID companyId, UUID stageId, UUID tabId, Collection<UUID> applicationIds) {
        add(companyId, stageId, tabId, applicationIds, true);
    }

    /** 빼기는 결정이 아니다. 뺀 지원자는 결정 전 상태 그대로 리스트에 남는다. */
    @Transactional
    public void remove(UUID companyId, UUID stageId, UUID tabId, Collection<UUID> applicationIds) {
        activeContext(companyId, stageId);
        StageTab tab = tabs.tab(companyId, stageId, tabId);
        Map<UUID, TabSelection> visible = visible(tab, candidates.findByStageIdAndCompanyId(stageId, companyId));
        targets(companyId, stageId, applicationIds).stream()
                .map(candidate -> visible.get(candidate.getApplicationId()))
                .filter(row -> row != null)
                .forEach(selections::delete);
    }

    /** 탭의 선택 지원자를 비운다. */
    @Transactional
    public void clear(UUID companyId, UUID stageId, UUID tabId) {
        activeContext(companyId, stageId);
        StageTab tab = tabs.tab(companyId, stageId, tabId);
        Map<UUID, TabSelection> visible = visible(tab, candidates.findByStageIdAndCompanyId(stageId, companyId));
        selections.deleteAll(visible.values());
    }

    /**
     * AI 탐색 결과를 선택 지원자에 반영한다. AI는 결정하지 않은 지원자만, 서류 전형에서는 기준을 넘은 지원자만 고를 수 있다.
     * AI가 고른 지원자는 이미 선택 지원자에 있었어도 테두리를 붙인다.
     * 조건에 맞지 않는 대상은 빼고 반영한 지원자 ID를 돌려준다. 추가는 신규 대상만, 교체와 좁히기는 최종 대상을 돌려준다.
     */
    @Transactional
    public List<UUID> applyAiSelection(UUID companyId, UUID stageId, UUID tabId, SelectionMode mode,
            Collection<UUID> applicationIds) {
        StageContext context = activeContext(companyId, stageId);
        StageTab tab = tabs.tab(companyId, stageId, tabId);
        List<StageCandidate> all = candidates.findByStageIdAndCompanyId(stageId, companyId);
        Map<UUID, StageCandidate> byApplication = all.stream()
                .collect(Collectors.toMap(StageCandidate::getApplicationId, Function.identity()));
        Map<UUID, TabSelection> rows = tabRows(tab);
        Map<UUID, TabSelection> visible = visible(tab, all);
        Set<UUID> recommended = recommended(context, infos(context));
        List<StageCandidate> chosen = applicationIds.stream().distinct()
                .filter(byApplication::containsKey)
                .map(byApplication::get)
                .filter(candidate -> candidate.getDecision() == Decision.PENDING)
                .filter(candidate -> aboveLine(context.type(), candidate, recommended))
                .filter(candidate -> mode != SelectionMode.NARROW || visible.containsKey(candidate.getApplicationId()))
                .toList();
        if (chosen.isEmpty()) {
            return List.of();
        }
        List<UUID> applied = chosen.stream()
                .map(StageCandidate::getApplicationId)
                .filter(applicationId -> mode != SelectionMode.ADD || !visible.containsKey(applicationId))
                .toList();
        if (mode != SelectionMode.ADD) {
            Set<UUID> retained = chosen.stream().map(StageCandidate::getApplicationId).collect(Collectors.toSet());
            if (!visible.keySet().equals(retained)) {
                visible.values().stream().filter(row -> !retained.contains(row.getApplicationId()))
                        .forEach(selections::delete);
            }
        }
        for (StageCandidate candidate : chosen) {
            TabSelection row = rows.get(candidate.getApplicationId());
            if (row == null) {
                selections.save(new TabSelection(tab.getId(), candidate.getApplicationId(), true));
            } else {
                row.markAi(true);
            }
        }
        return applied;
    }

    /** 회색(기준 미달) 지원자를 선 위로 올린다. 선택 지원자에 넣거나 합격 처리하지 않는다. */
    @Transactional
    public void promote(UUID companyId, UUID stageId, UUID applicationId) {
        StageContext context = activeContext(companyId, stageId);
        if (context.type() != StageType.DOCUMENT) {
            throw new ApiException(HttpStatus.CONFLICT, "NOT_DOCUMENT_STAGE", "Only document stages have a line.");
        }
        candidate(companyId, stageId, applicationId).promote();
    }

    /** 체크한 지원자를 한 번에 결정한다. 확인 창 없이 반영되고, 결정한 지원자는 선택 지원자에서 빠진다. */
    @Transactional
    public void decide(UUID companyId, UUID stageId, UUID memberId, Collection<UUID> applicationIds,
            Decision decision) {
        if (decision == Decision.PENDING) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_INPUT", "Choose pass or fail.");
        }
        activeContext(companyId, stageId);
        for (StageCandidate candidate : targets(companyId, stageId, applicationIds)) {
            candidate.decide(decision, memberId);
            activity.record(companyId, memberId, "DECIDE", "APPLICATION", candidate.getApplicationId(),
                    decision.name());
        }
    }

    /**
     * 방금 한 결정을 되돌린다. 지원자는 원래 있던 탭들에 같은 순서와 AI 표시로 다시 보이고,
     * 되돌리기를 누른 탭에 없던 지원자는 그 탭에 들어온다.
     */
    @Transactional
    public void revert(UUID companyId, UUID stageId, UUID tabId, UUID memberId, Collection<UUID> applicationIds) {
        activeContext(companyId, stageId);
        StageTab tab = tabs.tab(companyId, stageId, tabId);
        Map<UUID, TabSelection> rows = tabRows(tab);
        for (StageCandidate candidate : targets(companyId, stageId, applicationIds)) {
            if (candidate.getDecision() != Decision.PENDING) {
                candidate.revert();
                if (!rows.containsKey(candidate.getApplicationId())) {
                    selections.save(new TabSelection(tab.getId(), candidate.getApplicationId(), false));
                }
                activity.record(companyId, memberId, "REVERT_DECISION", "APPLICATION", candidate.getApplicationId(),
                        null);
            }
        }
    }

    @Transactional(readOnly = true)
    public CandidateDetail detail(UUID companyId, UUID stageId, UUID applicationId) {
        StageContext context = context(companyId, stageId);
        StageCandidate candidate = candidate(companyId, stageId, applicationId);
        ApplicantDetail applicant = applications.detail(companyId, applicationId);
        Lines lines = lines(context);
        Set<UUID> recommended = recommended(lines, infos(context));
        // 카드는 탭을 모르므로 선택 표시를 붙이지 않는다
        return new CandidateDetail(toRow(context.type(), candidate, applicant.info(), recommended, null, lines),
                applicant.info().email(),
                applicant.phone(), applicant.info().submittedAt(), applicant.certificates(), applicant.documents(),
                candidate.getMemo(), checksSchools(context)
                        ? schoolMentions(applicant.documents()) : List.of(), candidate.isSchoolCleared(),
                applications.originalsWithName(companyId, applicationId),
                applications.normalizedDocuments(companyId, applicationId),
                applicant.content() == null ? List.of() : applicant.content().pagedTypes());
    }

    /** 서류 전형에서 블라인드 위반 의심을 해제한다. 지원자는 리스트의 원래 자리로 돌아간다. 결정이나 감점이 아니다. */
    @Transactional
    public void clearSchoolMention(UUID companyId, UUID stageId, UUID applicationId) {
        schoolCandidate(companyId, stageId, applicationId).clearSchoolMention();
    }

    /** 해제 취소. 지원자가 리스트 맨 아래의 블라인드 위반 의심으로 다시 간다. */
    @Transactional
    public void undoClearSchoolMention(UUID companyId, UUID stageId, UUID applicationId) {
        schoolCandidate(companyId, stageId, applicationId).undoClearSchoolMention();
    }

    private StageCandidate schoolCandidate(UUID companyId, UUID stageId, UUID applicationId) {
        StageContext context = activeContext(companyId, stageId);
        if (context.type() != StageType.DOCUMENT) {
            throw new ApiException(HttpStatus.CONFLICT, "NOT_DOCUMENT_STAGE", "Only document stages check schools.");
        }
        return candidate(companyId, stageId, applicationId);
    }

    /** 블라인드 채용 서류 전형만 출신 학교를 쓴 문장을 본다. 해제한 지원자도 해제 취소를 위해 문장을 준다. */
    private boolean checksSchools(StageContext context) {
        return context.type() == StageType.DOCUMENT
                && postings.view(context.companyId(), context.recruitmentId()).content().blind();
    }

    /** 서류 전형에서 블라인드 위반이 의심되는 지원자: 서류에 출신 학교를 쓰고 HR이 아직 해제하지 않았다. */
    private Set<UUID> schoolSuspects(StageContext context, List<StageCandidate> all) {
        if (!checksSchools(context)) {
            return Set.of();
        }
        Set<UUID> mentioners = applications.schoolMentioners(context.companyId(), context.recruitmentId());
        return all.stream()
                .filter(candidate -> !candidate.isSchoolCleared())
                .map(StageCandidate::getApplicationId)
                .filter(mentioners::contains)
                .collect(Collectors.toSet());
    }

    /** 서류에 출신 학교를 쓴 문장. 서류 본문은 저장할 때 학교 이름을 가려 두었다. */
    private static List<String> schoolMentions(List<ApplicantDocument> documents) {
        return documents.stream()
                .flatMap(document -> BlindMask.attendedSentences(document.text()).stream())
                .distinct()
                .toList();
    }

    @Transactional
    public void changeMemo(UUID companyId, UUID stageId, UUID applicationId, String memo) {
        candidate(companyId, stageId, applicationId).changeMemo(memo);
    }

    /** 평가 결과의 총점. 평가 전형 리스트 오른쪽에 붙고 점수 높은 순 정렬에 쓴다. */
    @Transactional
    public void recordScore(UUID companyId, UUID stageId, UUID applicationId, BigDecimal score) {
        candidate(companyId, stageId, applicationId).changeScore(score);
    }

    /**
     * 전형 결과 확정. 합격자만 다음 전형 대상이 되고, 불합격과 미결정은 모두 불합격으로 확정된다 (FR-24).
     * 서류 전형은 분석이 끝나지 않은 미결정 지원자가 있으면 409다. 담당자가 보지 못한 채 불합격이 되지 않게 한다.
     */
    @Transactional
    public StageOverview.DecisionCounts confirm(UUID companyId, UUID stageId, UUID memberId, String memberName) {
        List<StageCandidate> all = candidates.findByStageIdAndCompanyId(stageId, companyId);
        StageContext context = context(companyId, stageId);
        if (context.type() == StageType.DOCUMENT && context.status() == StageStatus.ACTIVE) {
            Map<UUID, ApplicantInfo> infos = infos(context);
            long unanalyzed = all.stream().filter(candidate -> effective(candidate) == Decision.PENDING)
                    .map(candidate -> infos.get(candidate.getApplicationId()))
                    .filter(info -> info == null || info.analysisStatus() != AnalysisStatus.DONE).count();
            if (unanalyzed > 0) {
                throw new ApiException(HttpStatus.CONFLICT, "ANALYSIS_INCOMPLETE",
                        unanalyzed + " undecided applicants are not analyzed.");
            }
        }
        StageOverview.DecisionCounts before = counts(all);
        recruits.confirmStage(companyId, stageId, memberId, memberName);
        all.forEach(StageCandidate::confirm);
        // 끝난 전형의 탭에는 이름과 대화만 남는다
        List<UUID> tabIds = tabRepository.findByStageIdAndCompanyIdOrderByNumber(stageId, companyId).stream()
                .map(StageTab::getId).toList();
        selections.deleteAll(selections.findByTabIdIn(tabIds));
        activity.record(companyId, memberId, "CONFIRM_STAGE", "STAGE", stageId,
                "pass=" + before.pass() + ", fail=" + (before.fail() + before.pending()));
        return before;
    }

    /**
     * 전형 결과 확정을 취소한다. 전형이 진행 중으로 돌아가고 지원자는 확정 전의 결정(합격, 불합격, 미결정)으로 돌아간다.
     * 확정하며 불합격이 된 미결정 지원자도 다시 미결정이다. 전형을 종료했거나 안내를 이미 보냈으면 409다.
     * 확정할 때 비운 탭의 선택 지원자는 돌아오지 않는다.
     */
    @Transactional
    public void cancelConfirm(UUID companyId, UUID stageId, UUID memberId) {
        recruits.cancelConfirm(companyId, stageId);
        candidates.findByStageIdAndCompanyId(stageId, companyId).forEach(StageCandidate::cancelConfirm);
        activity.record(companyId, memberId, "CANCEL_CONFIRM_STAGE", "STAGE", stageId, null);
    }

    /** 확정한 결과. 전형을 확정하기 전에는 409다. */
    @Transactional(readOnly = true)
    public StageResults results(UUID companyId, UUID stageId) {
        StageContext context = context(companyId, stageId);
        if (context.status() == StageStatus.ACTIVE || context.status() == StageStatus.PENDING) {
            throw new ApiException(HttpStatus.CONFLICT, "STAGE_NOT_CONFIRMED", "Confirm the stage results first.");
        }
        List<StageCandidate> all = candidates.findByStageIdAndCompanyId(stageId, companyId);
        return new StageResults(stageId,
                all.stream().filter(candidate -> candidate.getFinalResult() == Decision.PASS)
                        .map(StageCandidate::getApplicationId).toList(),
                all.stream().filter(candidate -> candidate.getFinalResult() == Decision.FAIL)
                        .map(StageCandidate::getApplicationId).toList(),
                all.stream().filter(StageCandidate::isUndecidedAtConfirm).count());
    }

    /** 전형을 종료하고 합격자로 다음 전형을 시작한다. 마지막 전형이면 채용이 끝나고 빈 값이다. */
    @Transactional
    public Optional<UUID> finish(UUID companyId, UUID stageId, UUID memberId) {
        StageResults results = results(companyId, stageId);
        Optional<StageInfo> next = recruits.finishStage(companyId, stageId);
        next.ifPresent(stage -> startStage(companyId, stage.id(), results.passed()));
        activity.record(companyId, memberId, "FINISH_STAGE", "STAGE", stageId, null);
        return next.map(StageInfo::id);
    }

    /** 채용의 전형별 대상 · 결정 인원. 대시보드와 리포트가 쓴다. */
    @Transactional(readOnly = true)
    public Map<UUID, StageOverview.DecisionCounts> stageCounts(UUID companyId, UUID recruitmentId) {
        return candidates.findByRecruitmentIdAndCompanyId(recruitmentId, companyId).stream()
                .collect(Collectors.groupingBy(StageCandidate::getStageId)).entrySet().stream()
                .collect(Collectors.toMap(Map.Entry::getKey, entry -> counts(entry.getValue())));
    }

    /** 지원자의 이전 전형 메모와 결과. 다음 전형 화면에서 함께 본다. */
    @Transactional(readOnly = true)
    public List<StageCandidateView> history(UUID companyId, UUID applicationId) {
        List<StageCandidate> found = candidates.findByApplicationIdAndCompanyId(applicationId, companyId);
        if (found.isEmpty()) {
            return List.of();
        }
        RecruitmentInfo recruitment = recruits.get(companyId, found.getFirst().getRecruitmentId());
        return recruitment.stages().stream()
                .flatMap(stage -> found.stream().filter(candidate -> candidate.getStageId().equals(stage.id()))
                        .map(candidate -> new StageCandidateView(stage.id(), stage.name(), stage.type(),
                                candidate.getDecision(), candidate.getFinalResult(), candidate.getScore(),
                                candidate.getMemo())))
                .toList();
    }

    private StageContext context(UUID companyId, UUID stageId) {
        RecruitmentInfo recruitment = recruits.getByStage(companyId, stageId);
        StageInfo stage = recruitment.stage(stageId).orElseThrow();
        return new StageContext(companyId, recruitment.id(), stageId, stage.type(), stage.status());
    }

    private StageContext activeContext(UUID companyId, UUID stageId) {
        StageContext context = context(companyId, stageId);
        if (context.status() != StageStatus.ACTIVE) {
            throw new ApiException(HttpStatus.CONFLICT, "STAGE_NOT_ACTIVE", "The stage is not in progress.");
        }
        return context;
    }

    private void requireSelectable(StageContext context, StageCandidate candidate) {
        if (candidate.getDecision() != Decision.PENDING) {
            throw new ApiException(HttpStatus.CONFLICT, "ALREADY_DECIDED", "Decided applicants are not selectable.");
        }
        Set<UUID> recommended = context.type() == StageType.DOCUMENT
                ? recommended(context, infos(context))
                : Set.of();
        if (!aboveLine(context.type(), candidate, recommended)) {
            throw new ApiException(HttpStatus.CONFLICT, "BELOW_LINE", "Move the applicant above the line first.");
        }
    }

    private List<StageCandidate> targets(UUID companyId, UUID stageId, Collection<UUID> applicationIds) {
        List<StageCandidate> found = candidates.findByStageIdAndCompanyIdAndApplicationIdIn(stageId, companyId,
                applicationIds);
        if (found.size() != new HashSet<>(applicationIds).size()) {
            throw new ApiException(HttpStatus.NOT_FOUND, "CANDIDATE_NOT_FOUND", "Applicant not found in this stage.");
        }
        return found;
    }

    private StageCandidate candidate(UUID companyId, UUID stageId, UUID applicationId) {
        return candidates.findByStageIdAndCompanyIdAndApplicationId(stageId, companyId, applicationId).orElseThrow(
                () -> new ApiException(HttpStatus.NOT_FOUND, "CANDIDATE_NOT_FOUND", "Applicant not found."));
    }

    /** 탭의 선택 행 전부. 결정한 지원자의 숨은 행도 있다. */
    private Map<UUID, TabSelection> tabRows(StageTab tab) {
        return selections.findByTabIdOrderBySelectedAt(tab.getId()).stream()
                .collect(Collectors.toMap(TabSelection::getApplicationId, Function.identity(),
                        (first, second) -> first, LinkedHashMap::new));
    }

    /** 탭의 선택 지원자: 결정하지 않은 지원자의 행만. */
    private Map<UUID, TabSelection> visible(StageTab tab, List<StageCandidate> all) {
        Set<UUID> pending = all.stream().filter(candidate -> candidate.getDecision() == Decision.PENDING)
                .map(StageCandidate::getApplicationId).collect(Collectors.toSet());
        Map<UUID, TabSelection> visible = new LinkedHashMap<>(tabRows(tab));
        visible.keySet().retainAll(pending);
        return visible;
    }

    private Map<UUID, ApplicantInfo> infos(StageContext context) {
        return applications.applicants(context.companyId(), context.recruitmentId()).stream()
                .collect(Collectors.toMap(ApplicantInfo::applicationId, Function.identity()));
    }

    /** suspects는 서류 전형에서 블라인드 위반이 의심되는 지원자다. 리스트 맨 아래에 모인다. */
    private List<CandidateRow> rows(StageContext context, List<StageCandidate> all,
            Map<UUID, TabSelection> selected, CandidateFilter filter, Set<UUID> suspects) {
        Map<UUID, ApplicantInfo> infos = infos(context);
        Lines lines = lines(context);
        Set<UUID> recommended = recommended(lines, infos);
        // 서류는 점수를 매기지 않는다. 평가 점수가 같거나 점수가 없는 전형은 이름 순이다
        Comparator<CandidateRow> byName = Comparator.comparing(CandidateRow::name, NAME_ORDER);
        Comparator<CandidateRow> order = switch (context.type()) {
            case DOCUMENT -> Comparator.comparing((CandidateRow row) -> suspects.contains(row.applicationId()))
                    .thenComparing(row -> !row.aboveLine())
                    .thenComparing(row -> row.analysisStatus() != AnalysisStatus.DONE)
                    .thenComparing(row -> lines.value(infos.get(row.applicationId())), Comparator.reverseOrder())
                    .thenComparing(CandidateRow::name, NAME_ORDER);
            case ASSESSMENT -> Comparator.comparing(CandidateRow::score, HIGH_FIRST).thenComparing(byName);
            case INTERVIEW -> byName;
        };
        return all.stream()
                .filter(candidate -> filter.decisions().isEmpty() || filter.decisions().contains(effective(candidate)))
                .filter(candidate -> lines.passes(infos.get(candidate.getApplicationId()), filter))
                .map(candidate -> toRow(context.type(), candidate, infos.get(candidate.getApplicationId()),
                        recommended, selected.get(candidate.getApplicationId()), lines))
                .sorted(order.thenComparing(row -> infos.get(row.applicationId()).applicationNo()))
                .toList();
    }

    /**
     * 서류 전형의 선 위 지원자: 분석이 끝났고 필수 자격요건이 모두 충족, 부분 충족, 확인 필요 가운데 하나인 지원자. 확인
     * 필요는 면접에서 확인한다. 필수 자격요건이 없으면 분석이 끝난 지원자 모두다.
     * 서류 전형이 아니면 비어 있다.
     */
    private Set<UUID> recommended(StageContext context, Map<UUID, ApplicantInfo> infos) {
        return recommended(lines(context), infos);
    }

    private static Set<UUID> recommended(Lines lines, Map<UUID, ApplicantInfo> infos) {
        if (!lines.document()) {
            return Set.of();
        }
        return infos.values().stream()
                .filter(info -> info.analysisStatus() == AnalysisStatus.DONE && lines.missing(info).isEmpty())
                .map(ApplicantInfo::applicationId)
                .collect(Collectors.toSet());
    }

    /** 필수 조건 · 평가 항목 · 인재상. 서류 전형이 아니면 모두 비어 있다. */
    private Lines lines(StageContext context) {
        if (context.type() != StageType.DOCUMENT) {
            return new Lines(false, List.of(), List.of(), Set.of(), List.of(), null);
        }
        List<ScreeningRubric.Criterion> criteria = postings
                .screeningRubric(context.companyId(), context.recruitmentId()).criteria();
        List<String> talents = companies.factors(context.companyId()).stream().map(Talent::title).toList();
        return new Lines(true, criteria.stream().map(ScreeningRubric.Criterion::criterionId).toList(),
                criteria.stream().filter(ScreeningService::required).map(ScreeningRubric.Criterion::criterionId)
                        .toList(),
                WeightedFit.conditions(criteria), talents,
                postings.evaluation(context.companyId(), context.recruitmentId())
                        .map(evaluation -> WeightedFit.of(evaluation, criteria, talents)).orElse(null));
    }

    /** 필수 자격요건: 공고 평가 기준에서 중요 표시한 자격요건. 우대사항은 필수가 아니다. 표 보기 · 거르기의 '필수'와 같다. */
    public static boolean required(ScreeningRubric.Criterion criterion) {
        return criterion.important() && criterion.category() == ScreeningRubric.Category.QUALIFICATION;
    }

    private static boolean aboveLine(StageType type, StageCandidate candidate, Set<UUID> recommended) {
        return type != StageType.DOCUMENT || candidate.isPromoted()
                || recommended.contains(candidate.getApplicationId());
    }

    /** 화면에 보이는 이름으로 찾는다. 블라인드 채용이면 가린 이름(예: 12번 지원자)이라 실제 이름으로는 찾지 못한다. */
    private static boolean matches(CandidateRow row, String keyword) {
        return row.name().toLowerCase(Locale.ROOT).contains(keyword);
    }

    /** selection은 고른 탭에서 보이는 선택 행이다. 없으면 선택 지원자가 아니다. */
    private static CandidateRow toRow(StageType type, StageCandidate candidate, ApplicantInfo info,
            Set<UUID> recommended, TabSelection selection, Lines lines) {
        boolean document = type == StageType.DOCUMENT;
        return new CandidateRow(candidate.getApplicationId(), info.name(), info.careerYears(), info.lastCompany(),
                candidate.getFinalResult() != null ? candidate.getFinalResult() : candidate.getDecision(),
                selection != null, selection != null && selection.isAi(), aboveLine(type, candidate, recommended),
                candidate.getScore(), info.analysisStatus(), document ? info.shortfalls() : List.of(), lines.met(info),
                lines.criteria().size(), lines.strong(info), lines.talents().size(),
                document ? lines.missing(info) : List.of(), document ? lines.unknown(info) : List.of());
    }

    private static StageOverview.DecisionCounts counts(List<StageCandidate> all) {
        long pass = all.stream().filter(candidate -> effective(candidate) == Decision.PASS).count();
        long fail = all.stream().filter(candidate -> effective(candidate) == Decision.FAIL).count();
        return new StageOverview.DecisionCounts(all.size() - pass - fail, pass, fail, all.size());
    }

    private static Decision effective(StageCandidate candidate) {
        return candidate.getFinalResult() != null ? candidate.getFinalResult() : candidate.getDecision();
    }

    private record StageContext(UUID companyId, UUID recruitmentId, UUID stageId, StageType type,
            StageStatus status) {
    }

    /**
     * 서류 전형의 줄 세우기 기준. criteria는 평가 항목 ID, required는 필수 조건 ID, conditions는 조건형(O · X) 항목 ID,
     * talents는 인재상 제목이다. fit은 게시할 때 고정한 비중이고, 비중이 생기기 전에 게시한 공고면 null이다.
     */
    private record Lines(boolean document, List<String> criteria, List<String> required, Set<String> conditions,
            List<String> talents, WeightedFit fit) {

        /**
         * 선 위, 선 아래 안에서 지원자를 세우는 값. 비중이 없는 공고는 충족 개수(부분 충족은 절반)에 상인 인재상 개수를 더한다.
         * 소수를 쓰지 않게 하나를 WeightedFit.FULL로 센다.
         */
        long value(ApplicantInfo info) {
            if (fit != null) {
                return fit.value(info.criterionMarks(), info.highTalents());
            }
            return criteria.stream().mapToLong(id -> credit(info, id)).sum() + (long) WeightedFit.FULL * strong(info);
        }

        private int credit(ApplicantInfo info, String id) {
            return WeightedFit.credit(info.criterionMarks().get(id), conditions.contains(id));
        }

        int met(ApplicantInfo info) {
            return (int) criteria.stream().filter(id -> info.criterionMarks().get(id) == CriterionMark.MET).count();
        }

        int strong(ApplicantInfo info) {
            return (int) talents.stream().filter(info.highTalents()::contains).count();
        }

        /**
         * 필수 조건의 판정. 분석이 끝났는데 판정이 하나도 없으면 서류의 글자를 읽지 못한 것이라 모두 확인 필요로 본다. 파일
         * 문제로 떨어뜨리지 않고 담당자가 원본을 확인하게 한다.
         */
        private CriterionMark mark(ApplicantInfo info, String id) {
            boolean unreadable = info.analysisStatus() == AnalysisStatus.DONE && info.criterionMarks().isEmpty();
            return unreadable ? CriterionMark.UNKNOWN : info.criterionMarks().get(id);
        }

        /** 통과하지 못한 필수 조건: 미충족, 조건형의 부분 충족, 판정이 없는 것. 확인 필요는 통과라 넣지 않는다. */
        List<String> missing(ApplicantInfo info) {
            return required.stream()
                    .filter(id -> !WeightedFit.passes(mark(info, id), conditions.contains(id)))
                    .toList();
        }

        /** 통과로 보고 면접에서 확인할 필수 조건(확인 필요). 분석이 끝나지 않았으면 지난 판정이 남아 있어도 비어 있다. */
        List<String> unknown(ApplicantInfo info) {
            if (info.analysisStatus() != AnalysisStatus.DONE) {
                return List.of();
            }
            return required.stream().filter(id -> mark(info, id) == CriterionMark.UNKNOWN).toList();
        }

        /**
         * 거르기에서 고른 평가 항목과 인재상(T-1, T-2 …)이 모두 표 보기 표기로 O 또는 중 이상인가.
         * 조건형은 충족(O)만, 경험형은 충족 · 부분 충족(상 · 중)을, 인재상은 상 · 중을 남긴다. 확인 필요는 필수 조건에서는
         * 통과지만 거르기에는 남기지 않는다.
         */
        boolean passes(ApplicantInfo info, CandidateFilter filter) {
            return filter.criteria().stream().allMatch(id -> credit(info, id) > 0)
                    && filter.talents().stream().allMatch(id -> talent(id)
                            .filter(title -> info.highTalents().contains(title) || info.midTalents().contains(title))
                            .isPresent());
        }

        /** 표 보기 열 ID(T-1부터)의 인재상 제목. 없는 ID면 비어 있다. */
        private Optional<String> talent(String id) {
            if (!id.matches("T-\\d{1,3}")) {
                return Optional.empty();
            }
            int index = Integer.parseInt(id.substring(2)) - 1;
            return index >= 0 && index < talents.size() ? Optional.of(talents.get(index)) : Optional.empty();
        }
    }
}
