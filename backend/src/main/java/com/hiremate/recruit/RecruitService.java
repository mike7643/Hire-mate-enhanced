package com.hiremate.recruit;

import com.hiremate.global.ApiException;
import com.hiremate.recruit.domain.Recruitment;
import com.hiremate.recruit.domain.RecruitmentRepository;
import com.hiremate.recruit.domain.Stage;
import com.hiremate.recruit.domain.StageRepository;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.stream.Collectors;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** 채용과 전형 구성, 진행 상태. 모든 조회와 변경은 기업 범위 안에서만 한다. */
@Service
public class RecruitService {

    private final RecruitmentRepository recruitments;
    private final StageRepository stages;
    private final ApplicationEventPublisher events;

    public RecruitService(RecruitmentRepository recruitments, StageRepository stages,
            ApplicationEventPublisher events) {
        this.recruitments = recruitments;
        this.stages = stages;
        this.events = events;
    }

    @Transactional
    public RecruitmentInfo create(UUID companyId, String title, List<StageDraft> plan) {
        Recruitment recruitment = recruitments.save(new Recruitment(companyId, title));
        saveStages(recruitment.getId(), plan, Map.of());
        return toInfo(recruitment);
    }

    @Transactional(readOnly = true)
    public RecruitmentInfo get(UUID companyId, UUID recruitmentId) {
        return toInfo(recruitment(companyId, recruitmentId));
    }

    /** 최근에 만든 채용부터. */
    @Transactional(readOnly = true)
    public List<RecruitmentInfo> list(UUID companyId) {
        List<Recruitment> found = recruitments.findByCompanyIdAndDeletedAtIsNullOrderByCreatedAtDesc(companyId);
        Map<UUID, List<StageInfo>> stagesByRecruitment = stages
                .findByRecruitmentIdInOrderBySeq(found.stream().map(Recruitment::getId).toList()).stream()
                .map(RecruitService::toInfo)
                .collect(Collectors.groupingBy(StageInfo::recruitmentId));
        return found.stream()
                .map(recruitment -> toInfo(recruitment,
                        stagesByRecruitment.getOrDefault(recruitment.getId(), List.of())))
                .toList();
    }

    /** 전형이 속한 채용. 다른 기업의 전형이면 404다. */
    @Transactional(readOnly = true)
    public RecruitmentInfo getByStage(UUID companyId, UUID stageId) {
        Stage stage = stages.findById(stageId).orElseThrow(RecruitService::stageNotFound);
        return recruitments.findByIdAndCompanyIdAndDeletedAtIsNull(stage.getRecruitmentId(), companyId)
                .map(this::toInfo)
                .orElseThrow(RecruitService::stageNotFound);
    }

    @Transactional
    public void rename(UUID companyId, UUID recruitmentId, String title) {
        recruitment(companyId, recruitmentId).rename(title);
    }

    /** 공고 모듈이 초안을 지운 뒤, 작성 중인 채용과 전형 구성을 함께 지운다. */
    @Transactional
    public void deleteDraft(UUID companyId, UUID recruitmentId) {
        Recruitment recruitment = recruitment(companyId, recruitmentId);
        requireStatus(recruitment, RecruitmentStatus.DRAFT, "RECRUITMENT_LOCKED");
        stages.deleteByRecruitmentId(recruitmentId);
        stages.flush();
        recruitments.delete(recruitment);
    }

    /** 종료된 채용은 관련 지원 자료와 평가 기록을 보존하고 조회 대상에서 제외한다. */
    @Transactional
    public void archiveClosed(UUID companyId, UUID recruitmentId) {
        Recruitment recruitment = recruitment(companyId, recruitmentId);
        requireStatus(recruitment, RecruitmentStatus.CLOSED, "RECRUITMENT_LOCKED");
        recruitment.archive();
    }

    /**
     * 게시 전에만 전형 구성을 바꿀 수 있다 (OI-01 MVP 기본값). 이름이 같은 전형은 입력해 둔 안내를 이어 받는다.
     */
    @Transactional
    public RecruitmentInfo replaceStages(UUID companyId, UUID recruitmentId, List<StageDraft> plan) {
        Recruitment recruitment = recruitment(companyId, recruitmentId);
        requireStatus(recruitment, RecruitmentStatus.DRAFT, "RECRUITMENT_LOCKED");
        Map<String, StageGuide> guides = stages.findByRecruitmentIdOrderBySeq(recruitmentId).stream()
                .collect(Collectors.toMap(Stage::getName, Stage::guide, (first, second) -> first));
        stages.deleteByRecruitmentId(recruitmentId);
        stages.flush();
        saveStages(recruitmentId, plan, guides);
        return toInfo(recruitment);
    }

    /** 전형 안내는 채용이 끝나기 전까지 고칠 수 있다. 면접 일정처럼 앞 전형이 끝난 뒤에 정하는 안내가 있다. */
    @Transactional
    public StageInfo changeGuide(UUID companyId, UUID stageId, StageGuide guide) {
        Stage stage = stage(companyId, stageId);
        if (recruitment(companyId, stage.getRecruitmentId()).getStatus() == RecruitmentStatus.CLOSED) {
            throw new ApiException(HttpStatus.CONFLICT, "RECRUITMENT_CLOSED", "The recruitment has ended.");
        }
        stage.changeGuide(guide);
        return toInfo(stage);
    }

    @Transactional
    public RecruitmentInfo publish(UUID companyId, UUID recruitmentId) {
        Recruitment recruitment = recruitment(companyId, recruitmentId);
        requireStatus(recruitment, RecruitmentStatus.DRAFT, "RECRUITMENT_ALREADY_PUBLISHED");
        if (stages.findByRecruitmentIdOrderBySeq(recruitmentId).isEmpty()) {
            throw new ApiException(HttpStatus.CONFLICT, "STAGES_REQUIRED", "At least one stage is required.");
        }
        recruitment.publish();
        return toInfo(recruitment);
    }

    /** 공고가 마감되면 첫 전형을 시작한다. 이미 시작했으면 아무것도 하지 않는다. */
    @Transactional
    public Optional<StageInfo> startFirstStage(UUID companyId, UUID recruitmentId) {
        Recruitment recruitment = recruitment(companyId, recruitmentId);
        if (recruitment.getStatus() != RecruitmentStatus.PUBLISHED) {
            return Optional.empty();
        }
        Stage first = stages.findByRecruitmentIdOrderBySeq(recruitmentId).getFirst();
        first.activate();
        recruitment.moveTo(first.getId());
        return Optional.of(toInfo(first));
    }

    /** 진행 중인 전형의 결과를 확정한다. */
    @Transactional
    public StageInfo confirmStage(UUID companyId, UUID stageId, UUID memberId, String memberName) {
        lockStage(companyId, stageId);
        Stage stage = stage(companyId, stageId);
        if (stage.getStatus() != StageStatus.ACTIVE) {
            throw new ApiException(HttpStatus.CONFLICT, "STAGE_NOT_ACTIVE", "The stage is not in progress.");
        }
        stage.confirm(memberId, memberName);
        events.publishEvent(new StageConfirmed(stageId, companyId));
        return toInfo(stage);
    }

    /**
     * 확정한 전형을 진행 중으로 돌린다. 전형을 종료하기 전(다음 전형을 시작하기 전)에만 할 수 있다.
     * 다른 모듈이 {@link StageConfirmCancelled}를 받아 막으면(안내를 이미 보냈으면) 취소하지 않는다.
     */
    @Transactional
    public StageInfo cancelConfirm(UUID companyId, UUID stageId) {
        lockStage(companyId, stageId);
        Stage stage = stage(companyId, stageId);
        if (stage.getStatus() != StageStatus.CONFIRMED) {
            throw new ApiException(HttpStatus.CONFLICT, "STAGE_NOT_CONFIRMED",
                    "Only confirmed stages that are not finished can be reopened.");
        }
        events.publishEvent(new StageConfirmCancelled(stageId, companyId));
        stage.cancelConfirm();
        return toInfo(stage);
    }

    /** 면접 시작·최초 배정과 결과 확정이 같은 전형에서 엇갈리지 않게 직렬화한다. */
    @Transactional
    public void lockStage(UUID companyId, UUID stageId) {
        Stage stage = stages.lock(stageId).orElseThrow(RecruitService::stageNotFound);
        recruitment(companyId, stage.getRecruitmentId());
    }

    /**
     * 확정한 전형을 종료하고 다음 전형을 시작한다. 다음 전형이 없으면 채용을 종료하고 빈 값을 돌려준다.
     */
    @Transactional
    public Optional<StageInfo> finishStage(UUID companyId, UUID stageId) {
        Stage stage = stage(companyId, stageId);
        if (stage.getStatus() != StageStatus.CONFIRMED) {
            throw new ApiException(HttpStatus.CONFLICT, "STAGE_NOT_CONFIRMED", "Confirm the stage results first.");
        }
        stage.finish();
        events.publishEvent(new StageFinished(stageId, companyId));
        Recruitment recruitment = recruitment(companyId, stage.getRecruitmentId());
        Optional<Stage> next = stages.findByRecruitmentIdOrderBySeq(stage.getRecruitmentId()).stream()
                .filter(candidate -> candidate.getSeq() > stage.getSeq())
                .findFirst();
        if (next.isEmpty()) {
            recruitment.close();
            events.publishEvent(new RecruitmentClosed(recruitment.getId(), companyId));
            return Optional.empty();
        }
        next.get().activate();
        recruitment.moveTo(next.get().getId());
        return Optional.of(toInfo(next.get()));
    }

    private void saveStages(UUID recruitmentId, List<StageDraft> plan, Map<String, StageGuide> guides) {
        List<Stage> created = new ArrayList<>();
        for (int i = 0; i < plan.size(); i++) {
            StageDraft draft = plan.get(i);
            created.add(new Stage(recruitmentId, i + 1, draft.name(), draft.type(),
                    guides.getOrDefault(draft.name(), StageGuide.EMPTY), draft.icon()));
        }
        stages.saveAll(created);
    }

    private Stage stage(UUID companyId, UUID stageId) {
        Stage stage = stages.findById(stageId).orElseThrow(RecruitService::stageNotFound);
        recruitments.findByIdAndCompanyIdAndDeletedAtIsNull(stage.getRecruitmentId(), companyId)
                .orElseThrow(RecruitService::stageNotFound);
        return stage;
    }

    private Recruitment recruitment(UUID companyId, UUID recruitmentId) {
        return recruitments.findByIdAndCompanyIdAndDeletedAtIsNull(recruitmentId, companyId).orElseThrow(
                () -> new ApiException(HttpStatus.NOT_FOUND, "RECRUITMENT_NOT_FOUND", "Recruitment not found."));
    }

    private static void requireStatus(Recruitment recruitment, RecruitmentStatus status, String code) {
        if (recruitment.getStatus() != status) {
            throw new ApiException(HttpStatus.CONFLICT, code, "The recruitment cannot be changed in this status.");
        }
    }

    private static ApiException stageNotFound() {
        return new ApiException(HttpStatus.NOT_FOUND, "STAGE_NOT_FOUND", "Stage not found.");
    }

    private RecruitmentInfo toInfo(Recruitment recruitment) {
        return toInfo(recruitment, stages.findByRecruitmentIdOrderBySeq(recruitment.getId()).stream()
                .map(RecruitService::toInfo)
                .toList());
    }

    private static RecruitmentInfo toInfo(Recruitment recruitment, List<StageInfo> stageInfos) {
        return new RecruitmentInfo(recruitment.getId(), recruitment.getCompanyId(), recruitment.getTitle(),
                recruitment.getStatus(), recruitment.getCurrentStageId(), stageInfos, recruitment.getCreatedAt(),
                recruitment.getPublishedAt(), recruitment.getClosedAt());
    }

    private static StageInfo toInfo(Stage stage) {
        return new StageInfo(stage.getId(), stage.getRecruitmentId(), stage.getSeq(), stage.getName(),
                stage.getType(), stage.getStatus(), stage.getConfirmedAt(), stage.getConfirmedByName(),
                stage.getDoneAt(), stage.guide(), stage.getIcon());
    }
}
