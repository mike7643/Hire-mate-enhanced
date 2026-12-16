from uuid import uuid4

import pytest

from hiremate_ai.agents.intake import read_application_files, reading
from hiremate_ai.agents.intake.pages import PageBlock, PageRead, PageReader
from hiremate_ai.agents.intake.reading import (
    ActivityFill,
    Block,
    CareerFill,
    CertificateFill,
    Fill,
    LanguageFill,
    LineFill,
    ProjectFill,
    UnsureLine,
    read_files,
    split_line,
)
from hiremate_ai.agents.intake.types import (
    CardSource,
    FilePage,
    FileText,
    FileType,
    FormSection,
    FormSpec,
    IntakeFile,
    IntakeReadRequest,
)
from hiremate_ai.contract import ApplicantDetail, DocumentNormalizationRequest, NormalizedDocument, PdfPage
from hiremate_ai.llm.fake import FakeLlm, LlmCall


def form(
    *, skills: bool = True, project: bool = True, activity: bool = True, certificate: bool = True, language: bool = True
) -> FormSpec:
    return FormSpec(
        sections=[
            FormSection(kind="CAREER", enabled=True, required=True, skills=False),
            FormSection(kind="PROJECT", enabled=project, required=False, skills=skills),
            FormSection(kind="EDUCATION", enabled=False, required=False, skills=False),
            FormSection(kind="ACTIVITY", enabled=activity, required=False, skills=False),
            FormSection(kind="CERTIFICATE", enabled=certificate, required=False, skills=False),
            FormSection(kind="LANGUAGE", enabled=language, required=False, skills=False),
        ],
        files="OPTIONAL",
    )


def request(*files: IntakeFile, spec: FormSpec | None = None) -> IntakeReadRequest:
    return IntakeReadRequest(
        reading_id=uuid4(),
        company_id=uuid4(),
        recruitment_id=uuid4(),
        blind=False,
        form=spec or form(),
        documents=list(files),
    )


def resume_of(applicant: ApplicantDetail) -> IntakeFile:
    text = next(document.text for document in applicant.documents if document.type == "RESUME")
    return IntakeFile(type="RESUME", pages=[PdfPage(number=1, text=text)])


PORTFOLIO = IntakeFile(
    type="PORTFOLIO",
    pages=[
        PdfPage(number=1, text="포트폴리오"),
        PdfPage(
            number=2,
            text="승인 서버 응답 개선\n2022.06 ~ 2022.12 · 3명\n• 승인 서버 응답 시간을 180ms에서 90ms로 줄였습니다.",
        ),
    ],
)


@pytest.fixture
def yumin(sample_applicants: dict[str, ApplicantDetail]) -> IntakeFile:
    return resume_of(sample_applicants["정유민"])


async def test_card_values_come_from_the_document_text(yumin: IntakeFile) -> None:
    # 블록: 1 정유민 | 백엔드 개발자, 2 경력, 3 한빛카드 결제플랫폼팀 2022.03 ~ 현재, 4~6 한 일, 7 기술, 8 기술 목록
    llm = FakeLlm(
        Fill(
            careers=[
                CareerFill(
                    company="한빛카드 결제플랫폼팀",
                    role="백엔드 개발자",
                    period="2022.03 ~ 현재",
                    blocks=[3],
                    lines=[LineFill(blocks=[4]), LineFill(blocks=[5])],
                )
            ],
            projects=[
                ProjectFill(name="정산 배치 개선", lines=[LineFill(blocks=[6])]),
                ProjectFill(
                    name="MySQL 정산 테이블", skills=["MySQL", "Rust"], blocks=[6], lines=[LineFill(blocks=[6])]
                ),
            ],
        )
    )

    read = await read_files(llm, request(yumin))

    career = read.slots.careers[0]
    assert (career.company, career.role, career.start, career.end, career.current) == (
        "한빛카드 결제플랫폼팀",
        "백엔드 개발자",
        "2022.03",
        None,
        True,
    )
    assert [line.text for line in career.lines] == [
        "카드 결제 승인 · 정산 API를 Java와 Spring Boot로 개발했습니다.",
        "하루 120만 건 승인 트랜잭션을 처리하는 승인 서버의 응답 시간을 180ms에서 90ms로 줄였습니다.",
    ]
    assert career.source is not None and (career.source.kind, career.source.pages) == ("RESUME", [1])
    # 원문에 없는 프로젝트 이름과 기술은 버린다
    assert [project.name for project in read.slots.projects] == ["MySQL 정산 테이블"]
    assert read.slots.projects[0].skills == ["MySQL"]
    assert "[3] 한빛카드 결제플랫폼팀 2022.03 ~ 현재" in llm.calls[0].user
    assert llm.calls[0].agent == "intake.read"


async def test_resume_and_portfolio_cards_are_never_merged(yumin: IntakeFile) -> None:
    llm = FakeLlm(
        Fill(
            projects=[ProjectFill(name="승인 서버 응답 개선", period="2022.03 ~ 2022.09", lines=[LineFill(blocks=[5])])]
        ),
        Fill(
            projects=[ProjectFill(name="승인 서버 응답 개선", period="2022.06 ~ 2022.12", lines=[LineFill(blocks=[4])])]
        ),
    )
    yumin = IntakeFile(
        type="RESUME", pages=[PdfPage(number=1, text=yumin.pages[0].text + "\n승인 서버 응답 개선 2022.03 ~ 2022.09")]
    )

    reading = await read_application_files(llm, request(yumin, PORTFOLIO))

    resume, portfolio = reading.slots.projects
    assert resume.source is not None and resume.source.kind == "RESUME"
    assert portfolio.source is not None and (portfolio.source.kind, portfolio.source.pages) == ("PORTFOLIO", [2])
    assert (portfolio.start, portfolio.end, portfolio.team) == ("2022.06", "2022.12", None)
    assert [line.text for line in portfolio.lines] == ["승인 서버 응답 시간을 180ms에서 90ms로 줄였습니다."]
    assert [doubt.kind for doubt in reading.doubts] == ["PERIOD_CONFLICT"]
    assert [document.read for document in reading.documents] == [True, True]


async def test_current_needs_a_marker_in_the_document() -> None:
    file = IntakeFile(type="RESUME", pages=[PdfPage(number=1, text="다온커머스 2021.03 ~\n- 주문 API 개발")])
    llm = FakeLlm(Fill(careers=[CareerFill(company="다온커머스", period="2021.03 ~", current=True, blocks=[1])]))

    read = await read_files(llm, request(file))

    assert (read.slots.careers[0].start, read.slots.careers[0].current) == ("2021.03", False)


async def test_disabled_sections_and_skills_are_dropped(yumin: IntakeFile) -> None:
    llm = FakeLlm(
        Fill(
            careers=[CareerFill(company="한빛카드", blocks=[3])],
            projects=[ProjectFill(name="정산 테이블", skills=["MySQL"], lines=[LineFill(blocks=[6])])],
        )
    )
    read = await read_files(llm, request(yumin, spec=form(project=False)))
    assert read.slots.projects == []

    llm = FakeLlm(Fill(projects=[ProjectFill(name="정산 테이블", skills=["MySQL"], lines=[LineFill(blocks=[6])])]))
    read = await read_files(llm, request(yumin, spec=form(skills=False)))
    assert read.slots.projects[0].skills == []


async def test_two_cards_claiming_one_line_keep_it_in_the_first(yumin: IntakeFile) -> None:
    llm = FakeLlm(
        Fill(
            projects=[
                ProjectFill(name="승인 서버", lines=[LineFill(blocks=[5])]),
                ProjectFill(
                    name="정산 API",
                    lines=[LineFill(blocks=[5]), LineFill(blocks=[4])],
                    unsure=[UnsureLine(block=4, other="승인 서버")],
                ),
            ]
        )
    )

    read = await read_files(llm, request(yumin))

    first, second = read.slots.projects
    assert len(first.lines) == 1
    assert len(second.lines) == 1
    assert read.notes[first.id].unsure == [(first.lines[0].id, "정산 API")]
    assert read.notes[second.id].unsure == [(second.lines[0].id, "승인 서버")]


async def test_normalized_blocks_are_numbered_and_failure_falls_back_to_page_lines(yumin: IntakeFile) -> None:
    async def normalize(document: DocumentNormalizationRequest) -> NormalizedDocument:
        return NormalizedDocument.model_validate(
            {
                "document": {"id": str(document.document_id), "type": "resume", "title": None, "pageCount": 1},
                "blocks": [
                    {
                        "id": "s1",
                        "type": "section",
                        "title": "경력",
                        "pages": [1],
                        "blocks": [
                            {"id": "p1", "type": "paragraph", "pages": [1], "text": "한빛카드 2022.03 ~ 현재"},
                            {"id": "a1", "type": "artifact", "pages": [1], "role": "page_number", "text": "1"},
                            {
                                "id": "l1",
                                "type": "list",
                                "pages": [1],
                                "items": [{"id": "i1", "text": "정산 API 개발", "pages": [1], "items": []}],
                            },
                        ],
                    }
                ],
            }
        )

    def check(call: LlmCall) -> Fill:
        assert "[1] 경력\n[2] 한빛카드 2022.03 ~ 현재\n[3] 정산 API 개발" in call.user
        return Fill()

    await read_files(FakeLlm(check), request(yumin), normalize)

    async def broken(document: DocumentNormalizationRequest) -> NormalizedDocument:
        raise RuntimeError("정제 실패")

    def lines(call: LlmCall) -> Fill:
        assert "[2] 경력" in call.user
        return Fill()

    await read_files(FakeLlm(lines), request(yumin), broken)


async def test_document_without_text_is_not_read() -> None:
    empty = IntakeFile(type="PORTFOLIO", pages=[PdfPage(number=1, text="  ")])
    reading = await read_application_files(FakeLlm(), request(empty))
    assert [(document.type, document.read) for document in reading.documents] == [("PORTFOLIO", False)]


def test_long_line_is_split_by_sentence() -> None:
    sentence = "가" * 200 + "했습니다."
    parts = split_line(f"- {sentence} {sentence}")
    assert parts == [sentence, sentence]
    assert all(len(part) <= 300 for part in split_line("나" * 700))


def test_intake_file_reads_base64_content() -> None:
    file = IntakeFile.model_validate({"type": "PORTFOLIO", "pages": [], "content": "JVBERi0="})

    assert file.content == b"%PDF-"
    assert file.model_dump(mode="json", by_alias=True)["content"] == "JVBERi0="
    assert IntakeFile.model_validate({"type": "PORTFOLIO", "pages": []}).content is None


def fixed_blocks(
    monkeypatch: pytest.MonkeyPatch, *blocks: tuple[str, int | None], kind: FileType = "PORTFOLIO"
) -> IntakeFile:
    """정제나 마크다운 없이 블록을 고정한다. 블록은 (글, 제목 단계)이고 모두 1쪽이다."""
    numbered = [Block(number, text, (1,), heading) for number, (text, heading) in enumerate(blocks, start=1)]

    async def fixed(*_: object) -> list[Block]:
        return numbered

    monkeypatch.setattr(reading, "_blocks", fixed)
    return IntakeFile(type=kind, pages=[PdfPage(number=1, text="쪽 글")])


async def card_lines(file: IntakeFile, *lines: LineFill) -> list[str]:
    read = await read_files(FakeLlm(Fill(projects=[ProjectFill(name="쪽 글", lines=list(lines))])), request(file))
    return [line.text for line in read.slots.projects[0].lines] if read.slots.projects else []


async def test_spacing_only_rewrite_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, ("쪽 글", None), ("R edis 기반 세션 분리", None))
    assert await card_lines(file, LineFill(blocks=[2], text="Redis 기반  세션 분리")) == ["Redis 기반 세션 분리"]


async def test_rewrite_with_changed_words_falls_back_to_source(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, ("쪽 글", None), ("Redis 기반 세 션 분리", None))
    assert await card_lines(file, LineFill(blocks=[2], text="Redis 기반 세션 통합")) == ["Redis 기반 세 션 분리"]
    assert await card_lines(file, LineFill(blocks=[2], text="redis 기반 세션 분리")) == ["Redis 기반 세 션 분리"]


async def test_split_capital_word_is_joined_without_rewrite(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, ("쪽 글", None), ("R edis 기반 재고 캐시 분리, R edisson 잠금 적용", None))
    assert await card_lines(file, LineFill(blocks=[2])) == ["Redis 기반 재고 캐시 분리, Redisson 잠금 적용"]


async def test_english_words_after_a_or_i_stay_apart(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, ("쪽 글", None), ("A rest API 문서와 I am 소개 문구", None))
    assert await card_lines(file, LineFill(blocks=[2])) == ["A rest API 문서와 I am 소개 문구"]


async def test_leading_subheading_block_is_dropped_from_joined_line(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, ("쪽 글", None), ("작업 내용", None), ("Redis 기반 재고 캐시 분리", None))
    assert await card_lines(file, LineFill(blocks=[2, 3])) == ["Redis 기반 재고 캐시 분리"]
    assert await card_lines(file, LineFill(blocks=[2])) == []


async def test_adjacent_blocks_join_into_one_line(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, ("쪽 글", None), ("조회 지연을", None), ("200ms로 줄임", None))
    assert await card_lines(file, LineFill(blocks=[3, 2], text="조회 지연을 200ms로 줄임")) == [
        "조회 지연을 200ms로 줄임"
    ]


async def test_non_adjacent_blocks_stay_separate(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, ("쪽 글", None), ("첫 줄 글", None), ("가운데", None), ("셋째 줄 글", None))
    assert await card_lines(file, LineFill(blocks=[2, 4], text="첫 줄 글 셋째 줄 글")) == ["첫 줄 글", "셋째 줄 글"]


async def test_heading_and_label_blocks_are_not_lines(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, ("쪽 글", None), ("캐시 도입", 2), ("결과", None), ("조회 지연을 줄임", None))
    lines = [LineFill(blocks=[2]), LineFill(blocks=[3]), LineFill(blocks=[4])]
    assert await card_lines(file, *lines) == ["조회 지연을 줄임"]


TOPICS = (
    ("별빛", 1),
    ("Project - 1", 3),
    ("캐시 도입으로 조회 지연 해결", 2),
    ("배경 글 줄", None),
    ("인증 흐름 정리", 2),
    ("작업 글 줄", None),
)


async def project_names(file: IntakeFile, *fills: ProjectFill) -> list[str]:
    read = await read_files(FakeLlm(Fill(projects=list(fills))), request(file))
    return [project.name for project in read.slots.projects]


async def test_project_name_comes_from_top_heading(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, *TOPICS)
    fill = ProjectFill(name="Project - 1", blocks=[2], lines=[LineFill(blocks=[4])])
    assert await project_names(file, fill) == ["별빛"]


async def test_each_topic_is_its_own_card(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, *TOPICS)
    assert await project_names(
        file,
        ProjectFill(name="Project - 1", topic_block=3, lines=[LineFill(blocks=[4])]),
        ProjectFill(name="Project - 1", topic_block=5, lines=[LineFill(blocks=[6])]),
    ) == ["별빛 / 캐시 도입으로 조회 지연 해결", "별빛 / 인증 흐름 정리"]


async def test_topic_must_be_another_heading(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, *TOPICS)
    assert await project_names(file, ProjectFill(name="별빛", topic_block=4, lines=[LineFill(blocks=[6])])) == ["별빛"]
    assert await project_names(file, ProjectFill(name="별빛", topic_block=1, lines=[LineFill(blocks=[6])])) == ["별빛"]


async def test_without_headings_model_name_is_checked(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, ("별빛 서비스", None), ("작업 글 줄", None))
    assert await project_names(file, ProjectFill(name="별빛 서비스", lines=[LineFill(blocks=[2])])) == ["별빛 서비스"]
    assert await project_names(file, ProjectFill(name="없는 이름", lines=[LineFill(blocks=[2])])) == []


async def test_long_topic_is_trimmed_to_name_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, ("별빛", 1), ("가" * 150, 2), ("작업 글 줄", None))
    (name,) = await project_names(file, ProjectFill(name="별빛", topic_block=2, lines=[LineFill(blocks=[3])]))
    assert len(name) == 100 and name.startswith("별빛 / 가")


async def test_prompt_marks_headings(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, *TOPICS)

    def check(call: LlmCall) -> Fill:
        assert "[1] (제목1) 별빛\n[2] (제목3) Project - 1" in call.user
        assert "[4] 배경 글 줄" in call.user
        return Fill()

    await read_files(FakeLlm(check), request(file))


async def no_normalize(document: DocumentNormalizationRequest) -> NormalizedDocument:
    raise AssertionError("마크다운으로 읽으면 정제를 부르지 않는다")


async def test_markdown_reader_replaces_normalization() -> None:
    file = IntakeFile(type="PORTFOLIO", pages=[PdfPage(number=1, text="별빛\n작업 글")], content=b"%PDF-")

    async def markdown(content: bytes) -> list[tuple[int, str]]:
        assert content == b"%PDF-"
        return [(1, "# 별빛\n\n작업 글 줄")]

    def check(call: LlmCall) -> Fill:
        assert "[1] (제목1) 별빛\n[2] 작업 글 줄" in call.user
        return Fill()

    await read_files(FakeLlm(check), request(file), no_normalize, markdown=markdown)


async def test_markdown_failure_falls_back_to_page_lines() -> None:
    file = IntakeFile(type="PORTFOLIO", pages=[PdfPage(number=1, text="별빛\n작업 글")], content=b"%PDF-")

    async def broken(content: bytes) -> list[tuple[int, str]]:
        raise RuntimeError("변환 실패")

    async def empty(content: bytes) -> list[tuple[int, str]]:
        return [(1, "[Image]")]

    def check(call: LlmCall) -> Fill:
        assert "[1] 별빛\n[2] 작업 글" in call.user
        return Fill()

    await read_files(FakeLlm(check), request(file), markdown=broken)
    await read_files(FakeLlm(check), request(file), markdown=empty)


async def test_without_content_markdown_is_not_used() -> None:
    file = IntakeFile(type="PORTFOLIO", pages=[PdfPage(number=1, text="별빛")])

    async def markdown(content: bytes) -> list[tuple[int, str]]:
        raise AssertionError("PDF 원본이 없으면 부르지 않는다")

    await read_files(FakeLlm(Fill()), request(file), markdown=markdown)


async def test_resume_projects_keep_model_names(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(
        monkeypatch,
        ("홍길동", 1),
        ("경력", 2),
        ("결제 서버 개선", 3),
        ("작업 A 줄", None),
        ("정산 배치 개선", 3),
        ("작업 B 줄", None),
        kind="RESUME",
    )
    assert await project_names(
        file,
        ProjectFill(name="결제 서버 개선", blocks=[3], lines=[LineFill(blocks=[4])]),
        ProjectFill(name="정산 배치 개선", blocks=[5], lines=[LineFill(blocks=[6])]),
    ) == ["결제 서버 개선", "정산 배치 개선"]


async def test_two_projects_on_one_page_take_the_heading_above_them(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, ("별빛", 1), ("작업 글 줄", None), ("달빛", 1), ("다른 작업 줄", None))
    assert await project_names(
        file,
        ProjectFill(name="별빛", lines=[LineFill(blocks=[2])]),
        ProjectFill(name="달빛", lines=[LineFill(blocks=[4])]),
    ) == ["별빛", "달빛"]


async def test_project_title_is_found_across_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, ("별빛", 1), ("캐시 도입 주제", 2), ("배경 글 줄을 길게 적음", None))
    monkeypatch.setattr(reading, "CHUNK_CHARS", 20)
    llm = FakeLlm(Fill(), Fill(projects=[ProjectFill(name="배경", lines=[LineFill(blocks=[3])])]))

    read = await read_files(llm, request(file))

    assert len(llm.calls) == 2
    assert [project.name for project in read.slots.projects] == ["별빛"]


async def test_claimed_part_of_a_joined_line_is_split_and_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(
        monkeypatch, ("가 카드", None), ("나 카드", None), ("앞 문장 조각", None), ("뒤 문장 조각", None)
    )
    llm = FakeLlm(
        Fill(
            projects=[
                ProjectFill(name="가 카드", lines=[LineFill(blocks=[4])]),
                ProjectFill(name="나 카드", lines=[LineFill(blocks=[3, 4], text="앞 문장 조각 뒤 문장 조각")]),
            ]
        )
    )

    read = await read_files(llm, request(file))

    first, second = read.slots.projects
    assert [line.text for line in first.lines] == ["뒤 문장 조각"]
    assert [line.text for line in second.lines] == ["앞 문장 조각"]
    assert read.notes[first.id].unsure == [(first.lines[0].id, "나 카드")]


async def test_unsure_on_a_later_block_of_a_joined_line_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(
        monkeypatch, ("가 카드", None), ("나 카드", None), ("앞 문장 조각", None), ("뒤 문장 조각", None)
    )
    llm = FakeLlm(
        Fill(
            projects=[
                ProjectFill(
                    name="가 카드",
                    lines=[LineFill(blocks=[3, 4])],
                    unsure=[UnsureLine(block=4, other="나 카드")],
                )
            ]
        )
    )

    read = await read_files(llm, request(file))

    (card,) = read.slots.projects
    assert read.notes[card.id].unsure == [(card.lines[0].id, "나 카드")]


ACTIVITY_BLOCKS = (
    ("가상 백엔드 과정 (2025.01 ~ 2025.06)", None),
    ("가상 교육원", None),
    ("팀 프로젝트로 주문 API 개발", None),
)


def activity_fill(name: str = "가상 백엔드 과정") -> Fill:
    return Fill(
        activities=[
            ActivityFill(
                name=name,
                where="가상 교육원",
                period="2025.01 ~ 2025.06",
                blocks=[1, 2],
                lines=[LineFill(blocks=[3])],
            )
        ]
    )


async def test_activity_card_keeps_source_name_and_lines(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, *ACTIVITY_BLOCKS, kind="RESUME")

    read = await read_files(FakeLlm(activity_fill()), request(file))

    (card,) = read.slots.activities
    assert (card.name, card.where, card.start, card.end) == ("가상 백엔드 과정", "가상 교육원", "2025.01", "2025.06")
    assert [line.text for line in card.lines] == ["팀 프로젝트로 주문 API 개발"]
    assert card.source is not None and (card.source.kind, card.source.pages) == ("RESUME", [1])


async def test_activity_with_one_date_ends_that_month(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, ("가상 해커톤 대상", None), ("수상일 : 2025.08", None), kind="RESUME")
    fill = Fill(activities=[ActivityFill(name="가상 해커톤 대상", period="2025.08", blocks=[1, 2])])

    read = await read_files(FakeLlm(fill), request(file))

    (card,) = read.slots.activities
    assert (card.start, card.end, card.current) == ("2025.08", "2025.08", False)


@pytest.mark.parametrize("period", ["2025-08", "2025-08-15"])
async def test_activity_with_one_hyphen_date_ends_that_month(monkeypatch: pytest.MonkeyPatch, period: str) -> None:
    file = fixed_blocks(monkeypatch, ("가상 해커톤 대상", None), (f"수상일 : {period}", None), kind="RESUME")
    fill = Fill(activities=[ActivityFill(name="가상 해커톤 대상", period=period, blocks=[1, 2])])

    read = await read_files(FakeLlm(fill), request(file))

    (card,) = read.slots.activities
    assert (card.start, card.end) == ("2025.08", "2025.08")


async def test_activity_with_hyphen_range_stays_open(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, ("가상 개발 동아리 2026.02-", None), kind="RESUME")
    fill = Fill(activities=[ActivityFill(name="가상 개발 동아리", period="2026.02-", blocks=[1])])

    read = await read_files(FakeLlm(fill), request(file))

    (card,) = read.slots.activities
    assert (card.start, card.end) == ("2026.02", None)


async def test_activity_with_open_range_stays_open(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, ("가상 개발 동아리 (2026.02 ~)", None), kind="RESUME")
    fill = Fill(activities=[ActivityFill(name="가상 개발 동아리", period="2026.02 ~", blocks=[1])])

    read = await read_files(FakeLlm(fill), request(file))

    (card,) = read.slots.activities
    assert (card.start, card.end) == ("2026.02", None)


async def test_activity_off_drops_cards(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, *ACTIVITY_BLOCKS, kind="RESUME")

    read = await read_files(FakeLlm(activity_fill()), request(file, spec=form(activity=False)))

    assert read.slots.model_dump(exclude_defaults=True) == {}


async def test_activity_name_not_in_source_is_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, *ACTIVITY_BLOCKS, kind="RESUME")

    read = await read_files(FakeLlm(activity_fill("없는 과정")), request(file))

    assert read.slots.activities == []


async def test_system_prompt_names_activities_by_content(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, *ACTIVITY_BLOCKS, kind="RESUME")
    llm = FakeLlm(Fill())

    await read_files(llm, request(file))

    system = llm.calls[0].system
    assert "항목 내용으로 고른다" in system
    assert "activities:" in system
    assert "careers, projects, activities, certificates, languages" in system


LANGUAGE_BLOCKS = (
    ("정보처리기사 2024.06", None),
    ("TOEIC 900 2025.03.15", None),
    ("TOEIC 800 2023.02", None),
    ("OPIc", None),
    ("등급 IH", None),
)


def language_fill(*languages: LanguageFill) -> Fill:
    return Fill(
        certificates=[CertificateFill(name="정보처리기사", date="2024.06", blocks=[1])], languages=list(languages)
    )


async def test_languages_keep_scores_and_each_attempt(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, *LANGUAGE_BLOCKS, kind="RESUME")
    fill = language_fill(
        LanguageFill(name="TOEIC 900", score="900", date="2025.03.15", blocks=[2]),
        LanguageFill(name="TOEIC", score="800", date="2023.02", blocks=[3]),
        LanguageFill(name="OPIc", score="IH", blocks=[4, 5]),
        LanguageFill(name="TOEIC", score="900", blocks=[2]),
    )

    read = await read_files(FakeLlm(fill), request(file))

    assert [card.name for card in read.slots.certificates] == ["정보처리기사"]
    assert [(card.name, card.score, card.date) for card in read.slots.languages] == [
        ("TOEIC", "900", "2025.03"),
        ("TOEIC", "800", "2023.02"),
        ("OPIc", "IH", None),
    ]
    assert read.slots.languages[0].source == CardSource(kind="RESUME", pages=[1])


async def test_language_score_not_in_source_is_left_out(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, *LANGUAGE_BLOCKS, kind="RESUME")
    fill = language_fill(
        LanguageFill(name="OPIc", score="AL", blocks=[4]), LanguageFill(name="JLPT", score="N2", blocks=[4])
    )

    read = await read_files(FakeLlm(fill), request(file))

    assert [(card.name, card.score) for card in read.slots.languages] == [("OPIc", None)]


@pytest.mark.parametrize("scores", [(None, "900"), ("900", None)])
async def test_language_without_a_score_joins_the_same_exam(
    monkeypatch: pytest.MonkeyPatch, scores: tuple[str | None, str | None]
) -> None:
    file = fixed_blocks(monkeypatch, *LANGUAGE_BLOCKS, kind="RESUME")
    fill = language_fill(*(LanguageFill(name="TOEIC", score=score, blocks=[2]) for score in scores))

    read = await read_files(FakeLlm(fill), request(file))

    assert [(card.name, card.score) for card in read.slots.languages] == [("TOEIC", "900")]


async def test_languages_go_to_certificates_when_only_that_slot_is_on(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, *LANGUAGE_BLOCKS, kind="RESUME")
    llm = FakeLlm(
        language_fill(
            LanguageFill(name="TOEIC", score="900", date="2025.03.15", blocks=[2]),
            LanguageFill(name="OPIc", score="IH", blocks=[4, 5]),
        )
    )

    read = await read_files(llm, request(file, spec=form(language=False)))

    assert read.slots.languages == []
    assert [(card.name, card.date) for card in read.slots.certificates] == [
        ("정보처리기사", "2024.06"),
        ("TOEIC 900", "2025.03"),
        ("OPIc IH", None),
    ]
    assert "certificates, languages" in llm.calls[0].system


async def test_languages_and_certificates_stay_out_of_closed_slots(monkeypatch: pytest.MonkeyPatch) -> None:
    file = fixed_blocks(monkeypatch, *LANGUAGE_BLOCKS, kind="RESUME")
    fill = language_fill(LanguageFill(name="TOEIC", score="900", blocks=[2]))

    both = FakeLlm(fill)
    closed = await read_files(both, request(file, spec=form(certificate=False, language=False)))
    only = await read_files(FakeLlm(fill), request(file, spec=form(certificate=False)))

    assert closed.slots.model_dump(exclude_defaults=True) == {}
    assert "languages" not in both.calls[0].system.split("요청받은 칸만 채운다:")[1].splitlines()[0]
    assert only.slots.certificates == [] and [card.name for card in only.slots.languages] == ["TOEIC"]


async def test_reading_keeps_the_page_texts_but_not_the_pdf() -> None:
    portfolio = PORTFOLIO.model_copy(
        update={"pages": [*PORTFOLIO.pages, PdfPage(number=3, text="  ")], "content": b"%PDF-1.7"}
    )

    reading = await read_application_files(FakeLlm(Fill()), request(portfolio), markdown=None)

    assert reading.texts == [
        FileText(
            type="PORTFOLIO",
            pages=[FilePage(number=1, text="포트폴리오"), FilePage(number=2, text=PORTFOLIO.pages[1].text)],
        )
    ]
    assert "content" not in reading.model_dump_json()


def seen(*blocks: PageBlock, complete: bool = True) -> PageRead:
    return PageRead(list(blocks), complete)


def pages_reader(**found: PageRead) -> PageReader:
    async def read(content: bytes, number: int, source: str) -> PageRead:
        return found[f"p{number}"]

    return read


def upload(*texts: str) -> IntakeFile:
    pages = [PdfPage(number=number, text=text) for number, text in enumerate(texts, start=1)]
    return IntakeFile(type="PORTFOLIO", pages=pages, content=b"%PDF-")


async def test_figures_join_the_card_of_the_nearest_line() -> None:
    reader = pages_reader(
        p1=seen(
            PageBlock("알림 중복 제거", 1),  # 1
            PageBlock("키를 만들어 중복 알림을 막았습니다."),  # 2
            PageBlock("서버가 저장소로 이어지는 흐름도.", figure=True),  # 3
            PageBlock("재시도 간격을 늘렸습니다."),  # 4
        ),
        p2=seen(
            PageBlock("검색 속도 개선", 1),  # 5
            PageBlock("요청이 캐시로 가는 도식.", figure=True),  # 6
            PageBlock("색인을 나눠 검색을 빠르게 했습니다."),  # 7
        ),
    )
    llm = FakeLlm(
        Fill(
            projects=[
                ProjectFill(name="알림 중복 제거", lines=[LineFill(blocks=[2]), LineFill(blocks=[4])]),
                ProjectFill(name="검색 속도 개선", lines=[LineFill(blocks=[7])]),
            ]
        )
    )

    read = await read_files(llm, request(upload("글", "글")), page_reader=reader)

    assert [[line.text for line in project.lines] for project in read.slots.projects] == [
        [
            "키를 만들어 중복 알림을 막았습니다.",
            "[포트폴리오 1쪽 그림 설명] 서버가 저장소로 이어지는 흐름도.",
            "재시도 간격을 늘렸습니다.",
        ],
        ["[포트폴리오 2쪽 그림 설명] 요청이 캐시로 가는 도식.", "색인을 나눠 검색을 빠르게 했습니다."],
    ]
    # 그림 설명은 카드를 묻는 모델에게 보이지 않는다
    assert "흐름도" not in llm.calls[0].user


async def test_long_figures_are_split_with_a_label_and_personal_facts_are_dropped() -> None:
    figure = " ".join(f"{number}번 상자가 다음 상자로 이어진다." for number in range(30)) + " 나이는 29세이다."
    reader = pages_reader(p1=seen(PageBlock("흐름을 바꿨습니다."), PageBlock(figure, figure=True)))
    llm = FakeLlm(Fill(projects=[ProjectFill(name="흐름을 바꿨습니다.", lines=[LineFill(blocks=[1])])]))

    read = await read_files(llm, request(upload("글")), page_reader=reader)

    lines = [line.text for line in read.slots.projects[0].lines][1:]
    assert len(lines) > 1
    assert all(line.startswith("[포트폴리오 1쪽 그림 설명] ") and len(line) <= 300 for line in lines)


async def test_pages_the_model_cannot_read_use_the_text_of_the_file() -> None:
    async def reader(content: bytes, number: int, source: str) -> PageRead:
        if number == 1:
            raise TimeoutError
        return seen(PageBlock("일부만 옮긴 글"), PageBlock("화면 캡처.", figure=True), complete=False)

    llm = FakeLlm(Fill())

    await read_files(llm, request(upload("첫 쪽의 글", "둘째 쪽의 글")), page_reader=reader)

    assert "[1] 첫 쪽의 글\n[2] 둘째 쪽의 글" in llm.calls[0].user
    assert "일부만" not in llm.calls[0].user


async def test_scanned_pages_are_read_and_kept_for_the_file_search() -> None:
    reader = pages_reader(p1=seen(PageBlock("스캔한 이력서 글"), PageBlock("도식.", figure=True)))

    reading_result = await read_application_files(FakeLlm(Fill()), request(upload("")), page_reader=reader)

    assert reading_result.documents[0].read
    assert reading_result.texts == [FileText(type="PORTFOLIO", pages=[FilePage(number=1, text="스캔한 이력서 글")])]


async def test_page_lines_stay_as_written_and_a_left_out_line_comes_back() -> None:
    reader = pages_reader(
        p1=seen(
            PageBlock("중복 주문 해결", 1),  # 1
            PageBlock("Redis에 키를 24시간 보관했습니다."),  # 2
            PageBlock("같은 키면 저장된 응답을 돌려줬습니다."),  # 3: 모델이 빠뜨린다
            PageBlock("결과", 2),  # 4
            PageBlock("지표 | 전 | 후"),  # 5
            PageBlock("오류 | 2% | 0%"),  # 6
            PageBlock("화면 개선", 1),  # 7
            PageBlock("어느 카드에도 넣지 않은 글"),  # 8: 앞뒤 줄의 카드가 달라 넣지 않는다
            PageBlock("화면을 고쳤습니다."),  # 9
        )
    )
    llm = FakeLlm(
        Fill(
            projects=[
                ProjectFill(
                    name="중복 주문 해결",
                    lines=[
                        LineFill(blocks=[2], text="Redis 에 키를 24 시간 보관했습니다."),
                        LineFill(blocks=[5, 6], text="지표 | 전 | 후 오류 | 2% | 0%"),
                    ],
                ),
                ProjectFill(name="화면 개선", lines=[LineFill(blocks=[9])]),
            ]
        )
    )

    read = await read_files(llm, request(upload("글")), page_reader=reader)

    assert [[line.text for line in project.lines] for project in read.slots.projects] == [
        [
            "Redis에 키를 24시간 보관했습니다.",
            "같은 키면 저장된 응답을 돌려줬습니다.",
            "지표 | 전 | 후",
            "오류 | 2% | 0%",
        ],
        ["화면을 고쳤습니다."],
    ]
