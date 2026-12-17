"""제출 전 파일 읽기: 이력서는 지원서 공통 칸에 채우고, 포트폴리오와 경험기술서는 쪽마다 문서로 옮긴다.

쪽마다 이미지를 모델이 읽어 블록으로 나눈다(실패한 쪽은 마크다운, 정제, 쪽 글의 줄 순서로 대신한다). 포트폴리오와
경험기술서는 그 블록을 쪽별 마크다운으로 만들고 끝낸다(documents.py). 이력서는 블록 번호를 붙여 모델에게 카드를
묻는다. 이력서의 그림 설명은 카드를 만든 뒤 코드가 가장 가까운 줄의 카드에 넣는다.
모델은 원문 글과 블록 번호만 답하고, 칸 값은 코드가 원문에서 옮긴다. 원문에 없는 이름, 라벨, 기술은 버린다.
카드마다 자기 문서와 쪽을 출처로 둔다.
"""

import logging
import re
import time
from collections.abc import Awaitable, Callable, Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, Field

from hiremate_ai.agents.guardrails import personal_fact
from hiremate_ai.agents.intake.dates import Month, marks_current, parse_month, parse_period
from hiremate_ai.agents.intake.documents import page_markdown
from hiremate_ai.agents.intake.extract import MarkdownReader
from hiremate_ai.agents.intake.markdown import markdown_blocks
from hiremate_ai.agents.intake.pages import BlockKind, PageBlock, PageRead, PageReader
from hiremate_ai.agents.intake.slots import (
    MAX_CARDS,
    MAX_LABEL,
    MAX_LINE,
    MAX_LINES,
    MAX_NAME,
    MAX_SKILL,
    MAX_SKILLS,
    NAME_FIELDS,
    compact,
    contains,
    exam_line,
    exam_name,
    loose,
    same_letters,
)
from hiremate_ai.agents.intake.types import (
    FILE_LABELS,
    CardSource,
    FileType,
    FormSpec,
    IntakeFile,
    IntakeReadRequest,
    IntakeSlots,
    ReadDocument,
)
from hiremate_ai.contract import (
    ContentDocument,
    ContentPage,
    DocumentBlock,
    DocumentListItem,
    DocumentNormalizationRequest,
    DocumentType,
    NormalizedDocument,
)
from hiremate_ai.llm.client import StructuredLlmClient
from hiremate_ai.llm.prompt import UNTRUSTED_RULE, data_block

logger = logging.getLogger(__name__)

Normalizer = Callable[[DocumentNormalizationRequest], Awaitable[NormalizedDocument]]
"""문서 하나를 정제하는 함수. 워커는 기존 정제(normalize_document)를 넘긴다."""

CHUNK_CHARS = 16000
"""모델 호출 한 번에 넣는 블록 글의 상한. 넘으면 블록 경계에서 나눠 여러 번 묻는다."""

VISION_SECONDS = 2400
"""요청 하나에서 쪽 이미지를 읽는 시간의 상한. 넘으면 남은 쪽은 글로만 읽는다. backend는 읽기를 1시간까지 기다린다."""

_BULLET = re.compile(r"^\s*(?:[-–—•·*▪◦○●■□►▶✓✔]|\d{1,2}[.)])\s+")
_SENTENCE = re.compile(r"(?<=[.!?。])\s+|(?<=다\.)\s*|(?<=요\.)\s*")


@dataclass(frozen=True)
class Block:
    number: int
    text: str
    pages: tuple[int, ...]
    heading: int | None = None
    """제목 단계(마크다운 # 개수). 제목이 아니거나 모르면 None."""
    figure: bool = False
    """모델이 쓴 그림 설명. 카드를 묻는 모델에게는 보이지 않고 코드가 카드에 넣는다."""
    whole: bool = False
    """쪽 이미지로 읽어 문장이나 표 한 줄이 온전한 블록. 다른 블록과 잇거나 띄어쓰기를 다듬지 않는다."""
    kind: BlockKind = "paragraph"
    """글의 모양(문단, 목록, 표 줄). 쪽 문서를 만들 때 쓴다."""


@dataclass
class Note:
    """카드 하나를 읽으며 남긴 것. 확인할 점을 찾을 때 쓰고 결과에는 넣지 않는다."""

    card: str
    section: str
    document: FileType
    label: str
    period: str | None = None
    start_year: str | None = None
    end_year: str | None = None
    marked_current: bool = False
    unsure: list[tuple[str, str | None]] = field(default_factory=list)


# 한 파일을 다 읽었을 때 그때까지 읽은 문서와 채운 칸을 받는다
FileRead = Callable[[list[ReadDocument], IntakeSlots], Awaitable[None]]


@dataclass
class Read:
    """읽기 결과와 확인할 점을 찾는 데 쓸 메모."""

    documents: list[ReadDocument]
    slots: IntakeSlots
    notes: dict[str, Note]
    lines: dict[str, Block]
    scanned: dict[tuple[FileType, int], str] = field(default_factory=dict)
    """PDF에 글이 없어 이미지로만 읽은 쪽의 글 (파일, 쪽 번호). 확인 대화가 파일에서 다시 찾을 때 쓴다."""


class UnsureLine(BaseModel):
    block: int = Field(description="이 카드에 넣었지만 다른 카드의 일일 수도 있는 줄의 블록 번호")
    other: str | None = Field(default=None, description="그 줄이 속할 수도 있는 다른 카드의 이름 (원문 글 그대로)")


class LineFill(BaseModel):
    blocks: list[int] = Field(description="이 줄의 블록 번호. 줄바꿈으로 잘린 한 문장이면 이웃한 번호를 함께 적는다")
    text: str | None = Field(
        default=None, description="그 블록 글을 띄어쓰기만 바로잡아 이은 글. 낱말을 바꾸거나 더하거나 빼지 않는다"
    )


_LINES = "한 일과 그 배경, 원인이나 문제, 고려 대안, 결과가 적힌 줄"


class CareerFill(BaseModel):
    company: str = Field(description="회사 이름. 원문 글 그대로")
    role: str | None = Field(default=None, description="직무나 직책. 원문 글 그대로")
    period: str | None = Field(default=None, description="재직 기간이 적힌 원문 글 그대로 (예: 2021.03 ~ 현재)")
    current: bool = Field(default=False, description="원문에 재직 중이라고 적혀 있으면 true")
    blocks: list[int] = Field(default_factory=list, description="회사 이름, 직무, 기간이 적힌 블록 번호")
    lines: list[LineFill] = Field(default_factory=list, description=f"이 회사에서 {_LINES}")
    unsure: list[UnsureLine] = Field(default_factory=list)


class ProjectFill(BaseModel):
    name: str = Field(description="프로젝트 이름. 원문 글 그대로")
    where: str | None = Field(default=None, description="소속 (회사, 학교, 동아리, 개인 등). 원문 글 그대로")
    period: str | None = Field(default=None, description="진행 기간이 적힌 원문 글 그대로")
    current: bool = Field(default=False, description="원문에 진행 중이라고 적혀 있으면 true")
    blocks: list[int] = Field(default_factory=list, description="프로젝트 이름, 소속, 기간이 적힌 블록 번호")
    lines: list[LineFill] = Field(default_factory=list, description=f"이 프로젝트에서 {_LINES}")
    skills: list[str] = Field(default_factory=list, description="쓴 기술과 도구 이름. 원문 글 그대로")
    unsure: list[UnsureLine] = Field(default_factory=list)


class EducationFill(BaseModel):
    school: str = Field(description="학교 이름 (고등학교, 대학교, 대학원). 원문 글 그대로")
    major: str | None = Field(default=None, description="전공. 원문 글 그대로")
    degree: str | None = Field(default=None, description="학위나 과정 (학사, 석사, 고등학교 등). 원문 글 그대로")
    period: str | None = Field(default=None, description="재학 기간이 적힌 원문 글 그대로")
    current: bool = Field(default=False, description="원문에 재학 중이라고 적혀 있으면 true")
    blocks: list[int] = Field(default_factory=list, description="학교, 전공, 기간이 적힌 블록 번호")


class ActivityFill(BaseModel):
    name: str = Field(description="교육 과정, 부트캠프, 동아리, 대외활동 이름. 원문 글 그대로")
    where: str | None = Field(default=None, description="기관이나 단체. 원문 글 그대로")
    period: str | None = Field(default=None, description="기간이 적힌 원문 글 그대로")
    current: bool = Field(default=False, description="원문에 진행 중이라고 적혀 있으면 true")
    blocks: list[int] = Field(default_factory=list, description="이름, 기관, 기간이 적힌 블록 번호")
    lines: list[LineFill] = Field(default_factory=list, description="내용(배운 것, 한 일)이 적힌 줄")
    unsure: list[UnsureLine] = Field(default_factory=list)


class AwardFill(BaseModel):
    name: str = Field(description="상 이름. 대회 이름과 상 이름이 함께 적혀 있으면 함께. 원문 글 그대로")
    where: str | None = Field(default=None, description="상을 준 기관이나 단체. 원문 글 그대로")
    date: str | None = Field(default=None, description="수상 시기가 적힌 원문 글 그대로")
    blocks: list[int] = Field(default_factory=list, description="상 이름, 기관, 시기가 적힌 블록 번호")
    lines: list[LineFill] = Field(default_factory=list, description="수상 내용이 적힌 줄")


class CertificateFill(BaseModel):
    name: str = Field(description="자격증, 면허 이름. 원문 글 그대로")
    date: str | None = Field(default=None, description="취득일이 적힌 원문 글 그대로")
    blocks: list[int] = Field(default_factory=list, description="자격 이름과 취득일이 적힌 블록 번호")


class LanguageFill(BaseModel):
    name: str = Field(description="어학 시험 이름 (TOEIC, OPIc, JLPT 등). 점수는 빼고 원문 글 그대로")
    score: str | None = Field(default=None, description="점수나 등급 (900, IH, N2 등). 원문 글 그대로")
    date: str | None = Field(default=None, description="응시일이나 취득일이 적힌 원문 글 그대로")
    blocks: list[int] = Field(default_factory=list, description="시험 이름, 점수, 날짜가 적힌 블록 번호")


class Fill(BaseModel):
    careers: list[CareerFill] = Field(default_factory=list)
    projects: list[ProjectFill] = Field(default_factory=list)
    education: list[EducationFill] = Field(default_factory=list)
    activities: list[ActivityFill] = Field(default_factory=list)
    awards: list[AwardFill] = Field(default_factory=list)
    certificates: list[CertificateFill] = Field(default_factory=list)
    languages: list[LanguageFill] = Field(default_factory=list)


_SYSTEM = f"""너는 지원자가 올린 이력서를 읽어 지원서 칸을 채우는 도우미다.
문서는 번호가 붙은 블록으로 주어지고, 제목 블록에는 (제목1)처럼 단계가 붙는다. 카드마다 이름과 기간 같은 값은
원문 글을 그대로 옮기고, 줄(lines)은 블록 번호로 답한다. 줄의 text에서는 띄어쓰기만 바로잡을 수 있다.
그 밖에는 글을 고쳐 쓰거나 요약하거나 원문에 없는 값을 만들지 않는다.

- 칸은 문서의 섹션 제목(예: Certifications & Activities)이 아니라 항목 내용으로 고른다.
- careers: 회사나 기관에 고용되어 일한 경력. 인턴과 계약직도 포함한다.
  교육 과정, 부트캠프, 동아리, 대외활동은 careers가 아니라 activities에 적는다.
- projects: 프로젝트. 회사 안 프로젝트도 따로 적는다. 한 블록이 경력과 프로젝트 양쪽에 들어가도 된다.
  교육 과정이나 부트캠프에서 한 프로젝트는 careers가 아니라 projects에 적고, 그 과정은 activities에도 적는다.
  오픈소스 기여처럼 한 일이 적힌 기여도 프로젝트다.
  기술 스택처럼 쓴 기술과 도구를 적은 블록이 있으면 그 이름을 하나씩 나눠 skills에 모두 적는다.
- education: 학교만(고등학교, 대학교, 대학원).
- activities: 교육 과정, 부트캠프, 동아리, 대외활동.
- awards: 대회나 공모전 수상, 표창. 상을 받았다고 적힌 것만 적고, 참가만 한 대회는 activities다.
- certificates: 자격증과 면허만. 어학 시험은 넣지 않는다.
- languages: 어학 시험만. 점수나 등급은 score에 적는다. 같은 시험을 여러 번 봤으면 점수마다 따로 적는다.
  '영어 회화 가능'처럼 시험 없이 적은 언어 수준은 넣지 않는다.
- 요청받지 않은 칸의 항목은 비운다. 다른 칸으로 옮기지 않는다.
- lines에는 한 일뿐 아니라 배경, 원인이나 문제, 고려 대안, 결과와 수치가 적힌 블록을 원문 순서대로 넣는다.
  표의 줄(칸 | 칸)도 한 일이나 결과가 적혀 있으면 넣는다. 소제목 낱말만 있는 블록과 그림 속 라벨 조각은 넣지 않는다.
- 줄바꿈으로 잘린 한 문장은 이웃한 블록 번호를 함께 적어 한 줄로 만든다. text에는 그 글을 띄어쓰기만 바로잡아 적고,
  낱말을 바꾸거나 더하거나 빼지 않는다.
- 요청받은 칸만 채운다: {{sections}}.
- 한 일 줄이 어느 카드의 일인지 애매하면 가장 가까운 카드에 넣고 unsure에 그 블록 번호와 다른 후보 카드 이름을 적는다.
- 나이, 성별, 출신 지역, 혼인 여부, 신체 조건은 어느 칸에도 넣지 않는다.
- 모르는 값은 비운다.

{UNTRUSTED_RULE}"""

# PDF 글자 간격 때문에 'R edis'처럼 영문 낱말 첫 글자가 떨어져 나온 것. 영어의 A, I는 낱말이라 붙이지 않는다
_SPLIT_CAPITAL = re.compile(r"(?<![A-Za-z])([B-HJ-Z]) ([a-z]{2,})")
# 문제 해결 단위로 쓴 글의 소제목. 이 블록만 있는 줄은 버리고, 줄 앞에 붙으면 떼어 낸다
_SUBHEADINGS = frozenset({"배경", "원인", "문제", "원인이나문제", "고려대안", "대안", "작업내용", "결과", "성과"})
_RANGE = re.compile(r"[~\-–—]")
# 2025-08, 2025-08-15처럼 날짜 안의 줄표는 기간 표시가 아니다. 날짜를 지운 뒤에 기간 표시를 찾는다
_HYPHEN_DATE = re.compile(r"\d{4}-\d{1,2}(?:-\d{1,2})?(?!\d)")

_DATE = re.compile(r"\d{4}\s*[.\-/년]\s*\d{1,2}(?:\s*[.\-/월]\s*\d{1,2}(?!\d)\s*일?)?\s*월?")
LABEL_CHARS = 4
"""이름과 날짜를 뺀 나머지가 이보다 길지 않으면 '수상일', '기간' 같은 이름표만 남은 줄이다."""

_SECTION_NAMES = {
    "CAREER": "careers",
    "PROJECT": "projects",
    "EDUCATION": "education",
    "ACTIVITY": "activities",
    "AWARD": "awards",
    "CERTIFICATE": "certificates",
    "LANGUAGE": "languages",
}


async def read_files(
    llm: StructuredLlmClient,
    request: IntakeReadRequest,
    normalize: Normalizer | None = None,
    on_file: FileRead | None = None,
    markdown: MarkdownReader | None = None,
    page_reader: PageReader | None = None,
) -> Read:
    """올린 이력서로 칸을 채우고 나머지 파일은 쪽별 문서로 옮긴다. 글을 얻지 못한 문서는 읽지 않은 것으로 둔다.

    파일이 여럿이면 마지막 파일 전까지 한 파일을 다 읽을 때마다 지금까지 채운 칸을 on_file로 알린다.
    page_reader가 있고 파일에 PDF 원본이 있으면 쪽 이미지를 읽어 블록을 만든다. 읽지 못한 쪽은 글로 읽는다.
    markdown이 있고 파일에 PDF 원본이 있으면 정제 대신 그 마크다운으로 글을 읽는다.
    """
    builder = _Builder(request.form, request.blind)
    documents: list[ReadDocument] = []
    drawn: list[ContentDocument] = []
    scanned: dict[tuple[FileType, int], str] = {}
    deadline = time.monotonic() + VISION_SECONDS
    for index, file in enumerate(request.documents):
        if index > 0 and on_file is not None:
            await on_file(list(documents), builder.slots(drawn))
        blocks = await _blocks(request, file, normalize, markdown, page_reader, deadline)
        documents.append(ReadDocument(type=file.type, pages=len(file.pages), read=bool(blocks)))
        if not blocks:
            continue
        written = [block for block in blocks if not block.figure]
        for page in file.pages:
            if not page.text.strip():
                seen = "\n".join(block.text for block in written if page.number in block.pages)
                scanned |= {(file.type, page.number): seen} if seen else {}
        if file.type != "RESUME":
            drawn.append(_page_document(file, file.type, blocks, request.blind))
            continue
        text = "\n".join(block.text for block in written)
        builder.document = {block.number: block for block in written}
        for chunk in _chunks(written):
            fill = await llm.structured(
                Fill,
                agent="intake.read",
                system=_SYSTEM.format(sections=_sections(request.form)),
                user=data_block(
                    "document",
                    "\n".join(_shown(block) for block in chunk),
                    type=file.type,
                    label=FILE_LABELS[file.type],
                ),
            )
            builder.add(file.type, fill, {block.number: block for block in chunk}, text)
        builder.add_left_out(file.type, written)
        builder.add_figures(file.type, [block for block in blocks if block.figure])
        builder.drop_repeats(file.type)
    return Read(documents, builder.slots(drawn), builder.notes, builder.line_blocks, scanned)


def _page_document(
    file: IntakeFile, kind: Literal["PORTFOLIO", "EXPERIENCE"], blocks: list[Block], blind: bool
) -> ContentDocument:
    """쪽별 마크다운 문서. 글이 없는 쪽도 빈 글로 두어 지원자가 원본을 보고 적을 수 있게 한다."""
    return ContentDocument(
        type=kind,
        pages=[
            ContentPage(
                number=page.number,
                text=page_markdown((block for block in blocks if block.pages[0] == page.number), blind=blind),
            )
            for page in file.pages
        ],
    )


def _sections(form: FormSpec) -> str:
    """모델에게 요청할 칸. 어학 칸이 꺼져 있어도 자격 칸이 있으면 어학을, 수상 칸이 꺼져 있어도 교육, 활동 칸이 있으면
    수상을 받아 버린다. 묻지 않으면 모델이 어학 시험을 자격에, 상을 교육, 활동에 적는다."""
    names = [_SECTION_NAMES[section.kind] for section in form.sections if section.enabled]
    if "certificates" in names and "languages" not in names:
        names.append("languages")
    if "activities" in names and "awards" not in names:
        names.append("awards")
    return ", ".join(names) or "없음"


async def _blocks(
    request: IntakeReadRequest,
    file: IntakeFile,
    normalize: Normalizer | None,
    markdown: MarkdownReader | None,
    page_reader: PageReader | None,
    deadline: float,
) -> list[Block]:
    """파일의 블록. 이미지로 읽은 쪽은 그 블록을, 읽지 못하거나 글을 빠뜨린 쪽은 글로 읽은 블록을 쓴다."""
    seen = await _seen_pages(file, page_reader, deadline) if page_reader is not None else {}
    if not seen:
        return await _text_blocks(request, file, normalize, markdown)
    missing = any(page.number not in seen or not seen[page.number].complete for page in file.pages)
    spare = await _text_blocks(request, file, normalize, markdown) if missing else []
    blocks: list[Block] = []

    def put(item: Block | PageBlock, pages: tuple[int, ...]) -> None:
        whole = isinstance(item, PageBlock)
        blocks.append(Block(len(blocks) + 1, item.text, pages, item.heading, item.figure, whole, item.kind))

    for page in file.pages:
        read = seen.get(page.number)
        if read is None or not read.complete:
            for block in spare:
                if min(block.pages) == page.number:
                    put(block, block.pages)
        for found in read.blocks if read is not None else []:
            if read is not None and (read.complete or found.figure):
                put(found, (page.number,))
    return blocks


async def _seen_pages(file: IntakeFile, page_reader: PageReader, deadline: float) -> dict[int, PageRead]:
    """이미지로 읽은 쪽. 실패한 쪽과 시간이 모자라 읽지 못한 쪽은 빠진다."""
    seen: dict[int, PageRead] = {}
    for page in file.pages if file.content else []:
        if time.monotonic() > deadline:
            logger.warning("지원자 파일의 쪽 이미지를 읽을 시간이 지났다 type=%s page=%d", file.type, page.number)
            break
        try:
            seen[page.number] = await page_reader(file.content or b"", page.number, page.text, file.type)
        except Exception as error:  # 그 쪽만 글로 읽는다
            logger.warning(
                "지원자 파일의 쪽 이미지를 읽지 못했다 type=%s page=%d reason=%s",
                file.type,
                page.number,
                type(error).__name__,
            )
    return seen


async def _text_blocks(
    request: IntakeReadRequest, file: IntakeFile, normalize: Normalizer | None, markdown: MarkdownReader | None
) -> list[Block]:
    """PDF에 들어 있는 글로 만든 블록. 글이 없으면 비어 있다."""
    if not any(page.text.strip() for page in file.pages):
        return []
    if markdown is not None and file.content:
        try:
            found = markdown_blocks(await markdown(file.content))
            if found:
                return [
                    Block(number, block.text, (block.page,), block.heading, kind=block.kind)
                    for number, block in enumerate(found, start=1)
                ]
        except Exception as error:  # 변환이 실패하면 PDFBox 글로 읽는다
            logger.warning("지원자 파일 마크다운 변환 실패 type=%s reason=%s", file.type, type(error).__name__)
    if normalize is not None:
        try:
            document = await normalize(
                DocumentNormalizationRequest(
                    company_id=request.company_id,
                    recruitment_id=request.recruitment_id,
                    application_id=request.reading_id,
                    document_id=uuid5(NAMESPACE_URL, f"intake:{request.reading_id}:{file.type}"),
                    revision=1,
                    document_type=DocumentType(file.type),
                    pages=file.pages,
                )
            )
            blocks = _numbered(_document_blocks(document.blocks))
            if blocks:
                return blocks
        except Exception as error:  # 정제가 실패하면 쪽 글의 줄로 읽는다
            logger.warning("지원자 파일 정제 실패, 쪽 글로 읽는다 type=%s reason=%s", file.type, type(error).__name__)
    return _numbered(
        (line.strip(), (page.number,)) for page in file.pages for line in page.text.splitlines() if line.strip()
    )


def _numbered(items: Iterable[tuple[str, tuple[int, ...]]]) -> list[Block]:
    return [Block(number, text, pages) for number, (text, pages) in enumerate(items, start=1)]


def _document_blocks(blocks: list[DocumentBlock]) -> Iterator[tuple[str, tuple[int, ...]]]:
    for block in blocks:
        pages = tuple(block.pages)
        match block.type:
            case "section":
                if block.title and block.title.strip():
                    yield block.title.strip(), pages
                yield from _document_blocks(block.blocks)
            case "paragraph":
                if block.text.strip():
                    yield block.text.strip(), pages
            case "list":
                yield from _items(block.items)
            case "table":
                if block.title and block.title.strip():
                    yield block.title.strip(), pages
                for row in ([block.headers] if block.headers else []) + block.rows:
                    cells = [cell.strip() for cell in row if cell.strip()]
                    if cells:
                        yield " | ".join(cells), pages
            case _:
                continue


def _items(items: list[DocumentListItem]) -> Iterator[tuple[str, tuple[int, ...]]]:
    for item in items:
        if item.text.strip():
            yield item.text.strip(), tuple(item.pages)
        yield from _items(item.items)


def _chunks(blocks: list[Block]) -> Iterator[list[Block]]:
    chunk: list[Block] = []
    size = 0
    for block in blocks:
        if chunk and size + len(block.text) > CHUNK_CHARS:
            yield chunk
            chunk, size = [], 0
        chunk.append(block)
        size += len(block.text) + 8
    if chunk:
        yield chunk


FIGURE_MARK = "쪽 그림 설명]"


def figure_label(document: FileType, page: int) -> str:
    """그림 설명 줄 앞의 표시. backend 계약에는 없고 글에만 있다. 화면이 이 모양으로 그림 설명을 알아본다."""
    return f"[{FILE_LABELS[document]} {page}{FIGURE_MARK}"


def split_line(text: str, limit: int = MAX_LINE) -> list[str]:
    """한 일 줄의 글머리표를 떼고, limit(300자)를 넘으면 문장 단위로 나눈다. 한 문장이 넘으면 limit에서 자른다."""
    text = _BULLET.sub("", " ".join(text.split()))
    if len(text) <= limit:
        return [text] if text else []
    parts: list[str] = []
    current = ""
    for sentence in (part.strip() for part in _SENTENCE.split(text) if part.strip()):
        while len(sentence) > limit:
            if current:
                parts.append(current)
                current = ""
            parts.append(sentence[:limit])
            sentence = sentence[limit:].strip()
        if current and len(current) + 1 + len(sentence) > limit:
            parts.append(current)
            current = ""
        current = f"{current} {sentence}".strip()
    if current:
        parts.append(current)
    return parts


_Placed = tuple[int, dict[str, Any], int]
"""카드에 들어간 줄: (블록 번호, 카드, 카드 안의 줄 자리)."""


class _Builder:
    """모델 답을 원문과 맞춰 카드로 만든다. 같은 문서의 같은 이름 카드(나눠 읽은 쪽 묶음 사이)는 하나로 둔다."""

    def __init__(self, form: FormSpec, blind: bool) -> None:
        self._form = form
        self._blind = blind
        self._cards: dict[str, list[dict[str, Any]]] = {key: [] for key in _SECTION_NAMES.values()}
        self._keys: dict[tuple[str, FileType, str], dict[str, Any]] = {}
        self._used_lines: dict[tuple[str, FileType, int], str] = {}
        self._count = 0
        self._line_count = 0
        self._unwanted: set[tuple[FileType, int]] = set()
        self.notes: dict[str, Note] = {}
        self.line_blocks: dict[str, Block] = {}
        self._line_members: dict[str, tuple[Block, ...]] = {}
        self.document: dict[int, Block] = {}
        """지금 읽는 문서의 모든 블록. 조각(chunk)을 넘어 카드 위의 제목을 찾을 때 쓴다."""

    def slots(self, documents: list[ContentDocument]) -> IntakeSlots:
        return IntakeSlots.model_validate({**self._cards, "documents": documents})

    def add(self, document: FileType, fill: Fill, blocks: dict[int, Block], text: str) -> None:
        fill = _tidied(fill, text)
        if self._form.enabled("CAREER"):
            for career in fill.careers:
                self._career(document, career, blocks, text)
        if self._form.enabled("PROJECT"):
            for project in fill.projects:
                self._project(document, project, blocks, text)
        if self._form.enabled("EDUCATION"):
            for education in fill.education:
                self._education(document, education, blocks, text)
        if self._form.enabled("ACTIVITY"):
            for activity in fill.activities:
                self._activity(document, activity, blocks, text)
        if self._form.enabled("AWARD"):
            for award in fill.awards:
                self._award(document, award, blocks, text)
        else:
            # 받지 않는 상을 빠뜨린 줄로 보고 다시 넣지 않는다
            self._unwanted |= {(document, number) for award in fill.awards for number in award.blocks}
        if self._form.enabled("CERTIFICATE"):
            exams = [] if self._form.enabled("LANGUAGE") else [loose(exam.name) for exam in fill.languages]
            for certificate in fill.certificates:
                if any(exam and exam in loose(certificate.name) for exam in exams):
                    # 어학 칸이 없는 공고는 모델이 자격에도 적은 어학 시험을 받지 않는다
                    continue
                self._certificate(document, certificate, blocks, text)
        if self._form.enabled("LANGUAGE"):
            for language in fill.languages:
                self._language(document, language, blocks, text)

    def add_left_out(self, document: FileType, blocks: list[Block]) -> None:
        """모델이 빠뜨린 줄을 넣는다. 앞뒤 줄이 같은 카드의 것인 온전한 블록만 그 사이에 넣는다."""
        used = {block.number for block in self._members(document)}
        for block in blocks:
            if (
                not block.whole
                or block.heading is not None
                or block.number in used
                or (document, block.number) in self._unwanted
                or compact(block.text) in _SUBHEADINGS
                or _label_only(block.text)
                or personal_fact(block.text, blind=self._blind)
            ):
                continue
            before, after = self._neighbors(document, block.number)
            if before is None or after is None or before[1] is not after[1]:
                continue
            card, at = before[1], before[2] + 1
            lines: list[dict[str, str]] = card["lines"]
            for part in split_line(block.text):
                if len(lines) >= MAX_LINES:
                    break
                self._line_count += 1
                line_id = f"l{self._line_count}"
                lines.insert(at, {"id": line_id, "text": part})
                at += 1
                self.line_blocks[line_id] = block
                self._line_members[line_id] = (block,)
            self._pages(card, [block.number], {block.number: block})

    def _members(self, document: FileType) -> list[Block]:
        """그 문서의 카드 줄에 쓰인 블록."""
        return [
            block
            for cards in self._cards.values()
            for card in cards
            if card["source"]["kind"] == document
            for line in card.get("lines", [])
            for block in self._line_members[line["id"]]
        ]

    def add_figures(self, document: FileType, figures: list[Block]) -> None:
        """그림 설명을 가장 가까운 줄의 카드에 줄로 넣는다. 그 문서에서 줄이 있는 카드가 없으면 버린다.

        앞 줄의 카드에 넣되, 앞 줄과 그림 사이에 제목이 있으면 새 주제의 그림이므로 다음 제목 전에 나오는 뒤 줄의
        카드에 넣는다. 설명마다 '[포트폴리오 1쪽 그림 설명]'을 붙여 원문과 구분한다.
        """
        for figure in figures:
            place = self._figure_place(document, figure)
            if place is None:
                logger.info("그림 설명을 넣을 카드가 없다 type=%s page=%s", document, figure.pages)
                continue
            card, at = place
            label = figure_label(document, figure.pages[0])
            lines: list[dict[str, str]] = card["lines"]
            for part in split_line(figure.text, MAX_LINE - len(label) - 1):
                if len(lines) >= MAX_LINES:
                    break
                if personal_fact(part, blind=self._blind):
                    continue
                self._line_count += 1
                line_id = f"l{self._line_count}"
                lines.insert(at, {"id": line_id, "text": f"{label} {part}"})
                at += 1
                self.line_blocks[line_id] = figure
                self._line_members[line_id] = (figure,)
            self._pages(card, [figure.number], {figure.number: figure})

    def drop_repeats(self, document: FileType) -> None:
        """카드의 이름, 소속, 기간만 다시 적은 줄을 뺀다. 줄로 자리를 찾는 그림 설명까지 다 넣은 뒤에 부른다."""
        for key, cards in self._cards.items():
            for card in cards:
                if card["source"]["kind"] == document and card.get("lines"):
                    card["lines"] = [line for line in card["lines"] if not _repeats(key, card, line["text"])]
                    left = {line["id"] for line in card["lines"]}
                    note = self.notes[card["id"]]
                    note.unsure = [item for item in note.unsure if item[0] in left]

    def _figure_place(self, document: FileType, figure: Block) -> tuple[dict[str, Any], int] | None:
        """그림 설명을 넣을 카드와 줄 자리."""
        before, after = self._neighbors(document, figure.number)
        headings = [number for number, block in self.document.items() if block.heading is not None]
        if after is not None and (
            before is None
            or (
                any(before[0] < number < figure.number for number in headings)
                and not any(figure.number < number < after[0] for number in headings)
            )
        ):
            return after[1], after[2]
        return (before[1], before[2] + 1) if before is not None else None

    def _neighbors(self, document: FileType, number: int) -> tuple[_Placed | None, _Placed | None]:
        """number 블록의 바로 앞 줄과 바로 뒤 줄."""
        placed = [
            (block.number, card, index)
            for key in ("projects", "careers", "activities", "awards")
            for card in self._cards[key]
            if card["source"]["kind"] == document
            for index, line in enumerate(card.get("lines", []))
            if (block := self.line_blocks[line["id"]])
        ]
        # 같은 블록이 여러 줄로 나뉘면 앞에서는 마지막 줄 뒤, 뒤에서는 첫 줄 앞에 넣는다. 칸이 겹치면 프로젝트가 먼저다
        before = max((item for item in placed if item[0] < number), key=lambda item: item[0], default=None)
        after = min((item for item in placed if item[0] > number), key=lambda item: item[0], default=None)
        if before is not None:
            before = [item for item in placed if item[0] == before[0] and item[1] is before[1]][-1]
        return before, after

    def _value(self, value: str | None, text: str, limit: int) -> str | None:
        clean = " ".join((value or "").split())
        if not clean or len(clean) > limit or not contains(text, clean) or personal_fact(clean, blind=self._blind):
            return None
        return clean

    def _card(self, key: str, document: FileType, name: str) -> tuple[dict[str, Any], Note] | None:
        found = self._keys.get((key, document, compact(name)))
        if found is not None:
            return found, self.notes[found["id"]]
        if len(self._cards[key]) >= MAX_CARDS[key]:
            return None
        self._count += 1
        card: dict[str, Any] = {"id": f"c{self._count}", "source": {"kind": document, "pages": []}}
        self._cards[key].append(card)
        self._keys[(key, document, compact(name))] = card
        note = Note(card=card["id"], section=key, document=document, label=FILE_LABELS[document])
        self.notes[card["id"]] = note
        return card, note

    def _pages(self, card: dict[str, Any], numbers: list[int], blocks: dict[int, Block]) -> None:
        pages = set(card["source"]["pages"])
        pages.update(page for number in numbers if number in blocks for page in blocks[number].pages)
        card["source"]["pages"] = sorted(pages)
        source = CardSource.model_validate(card["source"])
        note = self.notes[card["id"]]
        if source.pages:
            note.label = f"{FILE_LABELS[note.document]} {source.pages[0]}쪽"

    def _period(
        self,
        card: dict[str, Any],
        note: Note,
        period: str | None,
        current: bool,
        numbers: list[int],
        blocks: dict[int, Block],
        text: str,
    ) -> None:
        raw = " ".join((period or "").split())
        if raw and contains(text, raw):
            read = parse_period(raw)
            note.period = note.period or raw
            self._month(card, note, "start", read.start)
            if read.current:
                card["current"], card["end"] = True, None
                note.marked_current = True
            else:
                self._month(card, note, "end", read.end)
        card_text = " ".join(blocks[number].text for number in numbers if number in blocks)
        if current and not card.get("end") and (marks_current(raw) or marks_current(card_text)):
            card["current"] = True
            note.marked_current = True
        if card.get("start") and card.get("end") and card["end"] < card["start"]:
            card["end"] = None

    @staticmethod
    def _month(card: dict[str, Any], note: Note, field_name: str, month: Month | None) -> None:
        if month is None or card.get(field_name):
            return
        if month.value is None:
            setattr(note, f"{field_name}_year", month.year)
            return
        card[field_name] = month.value

    def _lines(
        self,
        key: str,
        document: FileType,
        card: dict[str, Any],
        fills: list[LineFill],
        blocks: dict[int, Block],
    ) -> None:
        numbers: list[int] = []
        for fill in fills:
            for group, rewrite in _line_groups(fill):
                numbers.extend(group)
                found = [blocks[number] for number in group if number in blocks]
                if len(found) != len(group):
                    continue
                if any(block.whole for block in found) or (
                    len(found) > 1 and any((key, document, block.number) in self._used_lines for block in found)
                ):
                    # 온전한 블록이거나 이은 줄의 일부를 이미 다른 줄이 가져갔으면 블록마다 따로 다룬다
                    # (다듬은 글은 버린다)
                    for block in found:
                        self._line(key, document, card, [block], None)
                    continue
                self._line(key, document, card, found, rewrite)
        self._pages(card, numbers, blocks)

    def _line(
        self, key: str, document: FileType, card: dict[str, Any], found: list[Block], rewrite: str | None
    ) -> None:
        if any(block.heading is not None or personal_fact(block.text, blind=self._blind) for block in found):
            return
        while found and compact(found[0].text) in _SUBHEADINGS:
            found = found[1:]
            rewrite = None
        if not found:
            return
        owners = {self._used_lines.get((key, document, block.number)) for block in found} - {None}
        if owners:
            for owner in owners - {card["id"]}:
                # 같은 칸의 두 카드가 같은 줄을 가져가면 앞 카드에 두고 어느 쪽인지 묻는다
                self._doubt_owner(str(owner), found[0], _name(key, card))
            return
        source = " ".join(" ".join(block.text for block in found).split())
        text = " ".join(rewrite.split()) if rewrite and same_letters(rewrite, source) else source
        text = _SPLIT_CAPITAL.sub(r"\1\2", text)
        if _label_only(text):
            return
        for block in found:
            self._used_lines[(key, document, block.number)] = card["id"]
        lines: list[dict[str, str]] = card.setdefault("lines", [])
        for part in split_line(text):
            if len(lines) >= MAX_LINES:
                break
            self._line_count += 1
            line_id = f"l{self._line_count}"
            lines.append({"id": line_id, "text": part})
            self.line_blocks[line_id] = found[0]
            self._line_members[line_id] = tuple(found)

    def _doubt_owner(self, card_id: str, block: Block, other: str | None) -> None:
        note = self.notes[card_id]
        asked = {line_id for line_id, _ in note.unsure}
        for line_id, members in self._line_members.items():
            if block in members and line_id not in asked and self._owner(line_id) == card_id:
                note.unsure.append((line_id, other))

    def _owner(self, line_id: str) -> str | None:
        return next(
            (
                card["id"]
                for cards in self._cards.values()
                for card in cards
                if any(line["id"] == line_id for line in card.get("lines", []))
            ),
            None,
        )

    def _unsure(self, card: dict[str, Any], unsure: list[UnsureLine], blocks: dict[int, Block], text: str) -> None:
        for item in unsure:
            block = blocks.get(item.block)
            if block is not None:
                self._doubt_owner(card["id"], block, self._value(item.other, text, MAX_NAME))

    def _career(self, document: FileType, fill: CareerFill, blocks: dict[int, Block], text: str) -> None:
        name = self._value(fill.company, text, MAX_NAME)
        found = self._card("careers", document, name) if name else None
        if found is None or name is None:
            return
        card, note = found
        card.setdefault("company", name)
        card.setdefault("current", False)
        card["role"] = card.get("role") or self._value(fill.role, text, MAX_LABEL)
        self._pages(card, fill.blocks, blocks)
        self._period(card, note, fill.period, fill.current, fill.blocks, blocks, text)
        self._lines("careers", document, card, fill.lines, blocks)
        self._unsure(card, fill.unsure, blocks, text)

    def _project(self, document: FileType, fill: ProjectFill, blocks: dict[int, Block], text: str) -> None:
        name = self._value(fill.name, text, MAX_NAME)
        found = self._card("projects", document, name) if name else None
        if found is None or name is None:
            return
        card, note = found
        card.setdefault("name", name)
        card.setdefault("current", False)
        card["where"] = card.get("where") or self._value(fill.where, text, MAX_LABEL)
        skills: list[str] = card.setdefault("skills", [])
        if self._form.skills():
            for skill in fill.skills:
                value = self._value(skill, text, MAX_SKILL)
                if value and len(skills) < MAX_SKILLS and all(value.casefold() != item.casefold() for item in skills):
                    skills.append(value)
        self._pages(card, fill.blocks, blocks)
        self._period(card, note, fill.period, fill.current, fill.blocks, blocks, text)
        self._lines("projects", document, card, fill.lines, blocks)
        self._unsure(card, fill.unsure, blocks, text)

    def _education(self, document: FileType, fill: EducationFill, blocks: dict[int, Block], text: str) -> None:
        name = self._value(fill.school, text, MAX_NAME)
        found = self._card("education", document, name) if name else None
        if found is None or name is None:
            return
        card, note = found
        card.setdefault("school", name)
        card.setdefault("current", False)
        card["major"] = card.get("major") or self._value(fill.major, text, MAX_NAME)
        card["degree"] = card.get("degree") or self._value(fill.degree, text, MAX_LABEL)
        self._pages(card, fill.blocks, blocks)
        self._period(card, note, fill.period, fill.current, fill.blocks, blocks, text)

    def _activity(self, document: FileType, fill: ActivityFill, blocks: dict[int, Block], text: str) -> None:
        name = self._value(fill.name, text, MAX_NAME)
        found = self._card("activities", document, name) if name else None
        if found is None or name is None:
            return
        card, note = found
        card.setdefault("name", name)
        card.setdefault("current", False)
        card["where"] = card.get("where") or self._value(fill.where, text, MAX_LABEL)
        self._pages(card, fill.blocks, blocks)
        self._period(card, note, fill.period, fill.current, fill.blocks, blocks, text)
        # 수상일처럼 날짜 하나만 적힌 항목은 그 달에 끝난 것이다. 물결표나 줄표가 있으면 아직 진행 중이다
        raw = " ".join((fill.period or "").split())
        if (
            card.get("start")
            and not card.get("end")
            and not card.get("current")
            and not _RANGE.search(_HYPHEN_DATE.sub("", raw))
        ):
            card["end"] = card["start"]
        self._lines("activities", document, card, fill.lines, blocks)
        self._unsure(card, fill.unsure, blocks, text)

    def _award(self, document: FileType, fill: AwardFill, blocks: dict[int, Block], text: str) -> None:
        name = self._value(fill.name, text, MAX_NAME)
        found = self._card("awards", document, name) if name else None
        if found is None or name is None:
            return
        card, _ = found
        card.setdefault("name", name)
        card["where"] = card.get("where") or self._value(fill.where, text, MAX_LABEL)
        self._date(card, fill.date, text)
        self._pages(card, fill.blocks, blocks)
        self._lines("awards", document, card, fill.lines, blocks)

    def _certificate(self, document: FileType, fill: CertificateFill, blocks: dict[int, Block], text: str) -> None:
        name = self._value(fill.name, text, MAX_NAME)
        found = self._card("certificates", document, name) if name else None
        if found is None or name is None:
            return
        card, _ = found
        card.setdefault("name", name)
        self._date(card, fill.date, text)
        self._pages(card, fill.blocks, blocks)

    def _language(self, document: FileType, fill: LanguageFill, blocks: dict[int, Block], text: str) -> None:
        name = self._value(fill.name, text, MAX_NAME)
        if name is None:
            return
        score = self._value(fill.score, text, MAX_LABEL)
        card = self._exam(document, exam_name(name, score), score)
        if card is None:
            return
        self._date(card, fill.date, text)
        self._pages(card, fill.blocks, blocks)

    def _exam(self, document: FileType, name: str, score: str | None) -> dict[str, Any] | None:
        """같은 문서의 같은 시험 카드. 점수가 다르면 따로 본 시험이라 새 카드이고, 한쪽 점수가 비면 같은 시험이다."""
        for card in self._cards["languages"]:
            same = card["source"]["kind"] == document and compact(card["name"]) == compact(name)
            if same and (not score or not card["score"] or compact(card["score"]) == compact(score)):
                card["score"] = card["score"] or score
                return card
        found = self._card("languages", document, exam_line(name, score))
        if found is None:
            return None
        found[0].update(name=name, score=score)
        return found[0]

    @staticmethod
    def _date(card: dict[str, Any], date: str | None, text: str) -> None:
        """비어 있는 취득 시기를 채운다."""
        raw = " ".join((date or "").split())
        month = parse_month(raw) if raw and contains(text, raw) else None
        if not card.get("date") and month is not None and month.value is not None:
            card["date"] = month.value
        card.setdefault("date", None)


def _tidied(fill: Fill, text: str) -> Fill:
    """모델이 한 항목을 두 칸에 적은 것을 한 칸에만 남긴다.

    교육 과정이나 프로젝트와 이름이 같은 경력은 경력이 아니다. 그 카드에만 있던 줄은 이름이 같은 카드로 옮긴다.
    상 이름이 적힌 블록은 활동의 줄에서 빼고 수상에 둔다. 상을 활동으로 한 번 더 적은 카드는 버린다.
    """
    fill = fill.model_copy(deep=True)
    awards = [award for award in fill.awards if contains(text, award.name)]
    owner = {number: award for award in awards for number in award.blocks}
    activities: list[ActivityFill] = []
    for activity in fill.activities:
        named = any(loose(activity.name) in loose(award.name) for award in awards)
        same = any(loose(activity.name) == loose(award.name) for award in awards)
        if same or (named and activity.blocks and set(activity.blocks) <= owner.keys()):
            continue
        kept: list[LineFill] = []
        for line in activity.lines:
            rest = [number for number in line.blocks if number not in owner]
            for number in line.blocks:
                award = owner.get(number)
                if award is not None and all(number not in item.blocks for item in award.lines):
                    award.lines.append(LineFill(blocks=[number]))
            if rest:
                kept.append(line if len(rest) == len(line.blocks) else LineFill(blocks=rest))
        activity.lines = kept
        activities.append(activity)
    fill.activities = activities

    cards: list[ActivityFill | ProjectFill] = [*fill.projects, *fill.activities]
    places = {loose(card.name): card for card in cards if contains(text, card.name)}
    used = {
        number
        for card in cards
        for number in (*card.blocks, *(number for line in card.lines for number in line.blocks))
    } | owner.keys()
    careers: list[CareerFill] = []
    for career in fill.careers:
        place = places.get(loose(career.company))
        if place is None:
            careers.append(career)
            continue
        for line in career.lines:
            rest = [number for number in line.blocks if number not in used]
            if rest:
                place.lines.append(line if len(rest) == len(line.blocks) else LineFill(blocks=rest))
                used.update(rest)
    fill.careers = careers
    return fill


def _repeats(key: str, card: dict[str, Any], text: str) -> bool:
    """카드의 이름, 소속, 날짜만 다시 적은 글인가. '수상일' 같은 짧은 이름표가 남는 것은 괜찮다."""
    rest = loose(_DATE.sub("", text))
    for value in (_name(key, card), card.get("where"), card.get("role")):
        if value:
            rest = rest.replace(loose(value), "")
    left = [character for character in rest if character.isalnum()]
    return rest != loose(text) and len(left) <= LABEL_CHARS and not any(character.isdigit() for character in left)


def _shown(block: Block) -> str:
    """모델에게 보이는 블록 한 줄. 제목이면 단계를 붙인다."""
    mark = f"(제목{block.heading}) " if block.heading is not None else ""
    return f"[{block.number}] {mark}{block.text}"


def _line_groups(fill: LineFill) -> list[tuple[list[int], str | None]]:
    """이웃한 번호면 한 줄(다듬은 글과 함께), 아니면 번호마다 한 줄(다듬은 글은 버린다)."""
    numbers = sorted(set(fill.blocks))
    if numbers and numbers == list(range(numbers[0], numbers[0] + len(numbers))):
        return [(numbers, fill.text)]
    return [([number], None) for number in numbers]


def _label_only(text: str) -> bool:
    """'배경', '결과'처럼 소제목 낱말 하나만 있는 줄."""
    return len(text) <= 4 and not any(character.isspace() for character in text)


def _name(key: str, card: dict[str, Any]) -> str | None:
    value = card.get(NAME_FIELDS[key])
    return str(value) if value else None
