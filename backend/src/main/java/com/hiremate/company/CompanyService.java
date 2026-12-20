package com.hiremate.company;

import com.hiremate.company.application.DefaultNoticeTemplates;
import com.hiremate.company.domain.Company;
import com.hiremate.company.domain.CompanyEvaluation;
import com.hiremate.company.domain.CompanyFile;
import com.hiremate.company.domain.CompanyFileRepository;
import com.hiremate.company.domain.CompanyRepository;
import com.hiremate.company.domain.NoticeTemplate;
import com.hiremate.company.domain.NoticeTemplateRepository;
import com.hiremate.file.FileDownload;
import com.hiremate.file.FileService;
import com.hiremate.file.StoredFileInfo;
import com.hiremate.global.ApiException;
import com.hiremate.global.JsonText;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.function.Function;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.core.type.TypeReference;

/** 기업 정보와 설정(회사 소개 · 채용 공고 · 안내 메일). 다른 모듈은 조회 메서드로 설정을 가져간다. */
@Service
public class CompanyService {

    private final CompanyRepository companies;
    private final NoticeTemplateRepository noticeTemplates;
    private final CompanyFileRepository companyFiles;
    private final FileService files;
    private final ApplicationEventPublisher events;

    public CompanyService(CompanyRepository companies, NoticeTemplateRepository noticeTemplates,
            CompanyFileRepository companyFiles, FileService files, ApplicationEventPublisher events) {
        this.companies = companies;
        this.noticeTemplates = noticeTemplates;
        this.companyFiles = companyFiles;
        this.files = files;
        this.events = events;
    }

    @Transactional
    public CompanyInfo createCompany(String name) {
        Company company = companies.save(new Company(name));
        return new CompanyInfo(company.getId(), company.getName());
    }

    @Transactional(readOnly = true)
    public CompanyProfile profile(UUID companyId) {
        return toProfile(company(companyId));
    }

    @Transactional
    public CompanyProfile updateProfile(UUID companyId, String intro, String culture, List<Talent> talents,
            List<String> benefits, String address) {
        Company company = company(companyId);
        String before = company.cultureText();
        company.updateProfile(intro, culture, talents, benefits, address);
        String text = company.cultureText();
        if (!text.equals(before) || !text.equals(company.getCultureFactorsSource())) {
            events.publishEvent(new CompanyProfileChanged(companyId, text));
        }
        return toProfile(company);
    }

    /**
     * 지원자 분석에 쓰는 인재상: 설정에 적은 인재상, 그다음 회사 소개 · 조직 문화 글에서 AI가 뽑은 요소.
     * 글에서 뽑은 요소가 설정의 인재상과 이름이 같으면 한 번만 둔다. 글이 바뀐 뒤 아직 다시 뽑지 않았으면 글의 요소는 빠진다.
     */
    @Transactional(readOnly = true)
    public List<Talent> factors(UUID companyId) {
        Company company = company(companyId);
        List<Talent> factors = new ArrayList<>(company.getTalents());
        if (company.cultureText().equals(company.getCultureFactorsSource())) {
            company.getCultureFactors().stream()
                    .filter(factor -> factors.stream().noneMatch(talent -> same(talent.title(), factor.title())))
                    .forEach(factors::add);
        }
        return List.copyOf(factors);
    }

    /** AI가 회사 글에서 뽑은 인재상 요소를 남긴다. 그 사이 글이 바뀌었으면 남기지 않는다. */
    @Transactional
    public boolean recordCultureFactors(UUID companyId, String source, List<Talent> factors) {
        return company(companyId).recordCultureFactors(source, factors);
    }

    /** '협업을 중요시한다'와 '협업'처럼 한쪽 이름이 다른 쪽을 품으면 같은 요소로 본다. */
    private static boolean same(String left, String right) {
        String a = left.replace(" ", "");
        String b = right.replace(" ", "");
        return !a.isEmpty() && !b.isEmpty() && (a.contains(b) || b.contains(a));
    }

    @Transactional(readOnly = true)
    public PostingSettings postingSettings(UUID companyId) {
        Company company = company(companyId);
        return new PostingSettings(company.getWritingStyle(), List.copyOf(company.getRequiredNotices()));
    }

    @Transactional
    public PostingSettings updatePostingSettings(UUID companyId, String writingStyle, List<String> requiredNotices) {
        company(companyId).updatePostingSettings(writingStyle, requiredNotices);
        return postingSettings(companyId);
    }

    /** 서류 평가 기준. 인재상은 지원자 순서에 쓰는 것(factors)을 모두 보여 준다. 정한 적이 없으면 처음 값이다. */
    @Transactional(readOnly = true)
    public EvaluationSettings evaluationSettings(UUID companyId) {
        Company company = company(companyId);
        CompanyEvaluation saved = company.evaluation();
        Set<String> written = company.getTalents().stream().map(Talent::title).collect(Collectors.toSet());
        return new EvaluationSettings(saved.areas(), factors(companyId).stream().map(Talent::title).distinct()
                .map(title -> new EvaluationSettings.TalentImportance(title, saved.talents().of(title),
                        !written.contains(title)))
                .toList());
    }

    /**
     * 영역 비중과 인재상 중요도를 저장한다. 지금 인재상에 없는 제목은 저장하지 않는다. 보내지 않은 인재상의 중요도는 그대로 둔다
     * (회사 글을 고치면 AI가 다시 뽑을 때까지 그 요소가 잠깐 빠진다). 이미 게시한 공고에는 적용되지 않는다.
     */
    @Transactional
    public EvaluationSettings updateEvaluationSettings(UUID companyId, AreaWeights areas,
            Map<String, Importance> talents) {
        Company company = company(companyId);
        Set<String> known = factors(companyId).stream().map(Talent::title).collect(Collectors.toSet());
        Map<String, Importance> changed = talents.entrySet().stream().filter(entry -> known.contains(entry.getKey()))
                .collect(Collectors.toMap(Map.Entry::getKey, Map.Entry::getValue));
        ImportanceMarks before = company.evaluation().talents();
        company.changeEvaluation(new CompanyEvaluation(areas.checked(), new ImportanceMarks(
                marked(before.high(), changed, Importance.HIGH), marked(before.low(), changed, Importance.LOW))));
        return evaluationSettings(companyId);
    }

    private static List<String> marked(List<String> before, Map<String, Importance> changed, Importance importance) {
        return Stream.concat(before.stream().filter(title -> !changed.containsKey(title)),
                changed.entrySet().stream().filter(entry -> entry.getValue() == importance).map(Map.Entry::getKey)
                        .sorted()).toList();
    }

    @Transactional(readOnly = true)
    public PosterBrand posterBrand(UUID companyId) {
        PosterBrand saved = JsonText.read(company(companyId).getPosterBrand(), PosterBrand.class);
        return saved == null ? PosterBrand.DEFAULT : saved;
    }

    @Transactional
    public PosterBrand updatePosterBrand(UUID companyId, PosterBrand brand) {
        company(companyId).changePosterBrand(JsonText.write(brand));
        return brand;
    }

    /** 현재 기업 안에만 새 템플릿을 추가한다. 공고에는 디자인 값을 복사하므로 기존 공고를 바꾸지 않는다. */
    @Transactional
    public PosterBrand addPosterTemplate(UUID companyId, String name, String template, String color,
            String canvasJson) {
        PosterBrand brand = posterBrand(companyId);
        String title = name.strip();
        String source = PosterTemplate.sourceId(canvasJson);
        if (!source.isEmpty() && brand.templates().stream()
                .anyMatch(item -> source.equals(PosterTemplate.sourceId(item.canvasJson())))) {
            return brand;
        }
        if (brand.templates().size() >= 12 || brand.templates().stream()
                .anyMatch(item -> item.name().equalsIgnoreCase(title))) {
            throw new ApiException(HttpStatus.CONFLICT, "POSTER_TEMPLATE_CONFLICT",
                    "템플릿은 12개까지 저장할 수 있고 이름은 중복될 수 없어요.");
        }
        String mood = switch (template) {
            case "EDITORIAL" -> "WARM";
            case "BOLD" -> "LIVELY";
            case "PREMIUM" -> "PREMIUM";
            case "NATURAL" -> "NATURAL";
            default -> "TRUST";
        };
        List<PosterTemplate> templates = new ArrayList<>(brand.templates());
        templates.add(new PosterTemplate(UUID.randomUUID(), title, template, mood, color, 1, canvasJson));
        return updatePosterBrand(companyId, new PosterBrand(brand.template(), brand.mood(), brand.color(),
                brand.decoration(), brand.logoFileId(), templates));
    }

    /** 승인된 원본의 영상만 보충하며 저장된 이름·배색·본문 배치는 유지한다. */
    @Transactional
    public void attachPosterTemplateMotion(UUID companyId, String sourceId, String url, int height,
            int clipHeight, String background) {
        if (!sourceId.matches("orshot:[1-9][0-9]*")
                || !url.matches("https://storage\\.orshot\\.com/[A-Za-z0-9_./-]+\\.mp4")
                || height < 10 || height > 20000 || clipHeight < 260 || clipHeight > 480
                || !background.startsWith("data:image/jpeg;base64,") || background.length() > 160000) {
            throw new IllegalArgumentException("Invalid poster motion");
        }
        PosterBrand brand = posterBrand(companyId);
        List<PosterTemplate> templates = brand.templates().stream().map(item -> {
            if (!sourceId.equals(PosterTemplate.sourceId(item.canvasJson()))) {
                return item;
            }
            Map<String, Object> canvas = JsonText.read(item.canvasJson(), new TypeReference<>() { });
            canvas.put("media", Map.of("url", url, "height", height, "clipHeight", clipHeight, "version", 2));
            var nodes = JsonText.read(item.canvasJson(), tools.jackson.databind.JsonNode.class);
            var objects = nodes.path("objects");
            for (var object : objects) {
                if (object.path("hmId").asString("").equals("canva-header")
                        && object instanceof tools.jackson.databind.node.ObjectNode image) {
                    image.put("src", background);
                }
            }
            canvas.put("objects", objects);
            return new PosterTemplate(item.id(), item.name(), item.template(), item.mood(), item.color(),
                    item.decoration(), JsonText.write(canvas));
        }).toList();
        if (!templates.equals(brand.templates())) {
            updatePosterBrand(companyId, new PosterBrand(brand.template(), brand.mood(), brand.color(),
                    brand.decoration(), brand.logoFileId(), templates));
        }
    }

    /** 추가한 템플릿만 지운다. 공고에 복사된 디자인과 기본 제공 양식은 바꾸지 않는다. */
    @Transactional
    public PosterBrand deletePosterTemplate(UUID companyId, UUID templateId) {
        PosterBrand brand = posterBrand(companyId);
        List<PosterTemplate> remaining = brand.templates().stream()
                .filter(item -> !item.id().equals(templateId)).toList();
        if (remaining.size() == brand.templates().size()) {
            throw new ApiException(HttpStatus.NOT_FOUND, "POSTER_TEMPLATE_NOT_FOUND", "추가한 템플릿을 찾을 수 없어요.");
        }
        return updatePosterBrand(companyId, new PosterBrand(brand.template(), brand.mood(), brand.color(),
                brand.decoration(), brand.logoFileId(), remaining));
    }

    /** 네 가지 유형을 모두 돌려준다. 등록하지 않은 유형은 기본 양식이다. */
    @Transactional(readOnly = true)
    public List<NoticeTemplateInfo> noticeTemplates(UUID companyId) {
        Map<NoticeTemplateType, NoticeTemplateInfo> saved = noticeTemplates.findByCompanyId(companyId).stream()
                .map(NoticeTemplate::toInfo)
                .collect(Collectors.toMap(NoticeTemplateInfo::type, Function.identity()));
        return Arrays.stream(NoticeTemplateType.values())
                .map(type -> saved.getOrDefault(type, DefaultNoticeTemplates.of(type)))
                .toList();
    }

    @Transactional(readOnly = true)
    public NoticeTemplateInfo noticeTemplate(UUID companyId, NoticeTemplateType type) {
        return noticeTemplates.findByCompanyIdAndType(companyId, type)
                .map(NoticeTemplate::toInfo)
                .orElseGet(() -> DefaultNoticeTemplates.of(type));
    }

    @Transactional
    public NoticeTemplateInfo updateNoticeTemplate(UUID companyId, NoticeTemplateInfo info) {
        company(companyId);
        NoticeTemplate template = noticeTemplates.findByCompanyIdAndType(companyId, info.type())
                .orElseGet(() -> noticeTemplates.save(new NoticeTemplate(companyId, info)));
        template.update(info);
        return template.toInfo();
    }

    @Transactional(readOnly = true)
    public List<CompanyFileInfo> files(UUID companyId, CompanyFileCategory category) {
        return companyFiles.findByCompanyIdAndCategoryOrderByCreatedAt(companyId, category).stream()
                .map(CompanyService::toFileInfo)
                .toList();
    }

    @Transactional
    public CompanyFileInfo addFile(UUID companyId, CompanyFileCategory category, String name, byte[] content) {
        StoredFileInfo stored = files.storePdf(companyId, name, content);
        CompanyFile file = companyFiles.save(
                new CompanyFile(stored.fileId(), companyId, category, stored.originalName(), stored.size()));
        return toFileInfo(file);
    }

    @Transactional
    public void deleteFile(UUID companyId, UUID fileId) {
        companyFiles.delete(companyFile(companyId, fileId));
        companyFiles.flush();
        files.delete(companyId, fileId);
    }

    @Transactional(readOnly = true)
    public FileDownload fileContent(UUID companyId, UUID fileId) {
        companyFile(companyId, fileId);
        return files.download(companyId, fileId);
    }

    private CompanyFile companyFile(UUID companyId, UUID fileId) {
        return companyFiles.findByFileIdAndCompanyId(fileId, companyId)
                .orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "FILE_NOT_FOUND", "File not found."));
    }

    private Company company(UUID companyId) {
        return companies.findById(companyId)
                .orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "COMPANY_NOT_FOUND", "Company not found."));
    }

    private static CompanyProfile toProfile(Company company) {
        return new CompanyProfile(company.getId(), company.getName(), company.getIntro(), company.getCulture(),
                List.copyOf(company.getTalents()), List.copyOf(company.getBenefits()), company.getAddress());
    }

    private static CompanyFileInfo toFileInfo(CompanyFile file) {
        return new CompanyFileInfo(file.getFileId(), file.getCategory(), file.getName(), file.getSizeBytes(),
                file.getCreatedAt());
    }
}
