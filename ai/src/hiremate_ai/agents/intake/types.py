"""지원서 2단계(제출 전 파일 읽기와 AI 확인 대화)의 요청, 응답 타입.

backend의 apply.Intake*, ai.application.Intake* 레코드와 같다.
"""

import base64
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BeforeValidator, Field, PlainSerializer

from hiremate_ai.contract import ContractModel, PdfPage

SectionKind = Literal["CAREER", "PROJECT", "EDUCATION", "ACTIVITY", "CERTIFICATE"]
FileType = Literal["RESUME", "PORTFOLIO"]

SECTION_LABELS: dict[str, str] = {
    "CAREER": "경력",
    "PROJECT": "프로젝트",
    "EDUCATION": "학력",
    "ACTIVITY": "교육, 활동",
    "CERTIFICATE": "자격",
}
FILE_LABELS: dict[str, str] = {"RESUME": "이력서", "PORTFOLIO": "포트폴리오"}


class FormSection(ContractModel):
    kind: SectionKind
    enabled: bool
    required: bool
    skills: bool


class CompanyQuestion(ContractModel):
    id: str
    text: str
    max_length: int


class FormSpec(ContractModel):
    """공고의 지원서 구성 (posting.ApplicationFormSpec)."""

    sections: list[FormSection]
    files: Literal["NONE", "OPTIONAL", "REQUIRED"]
    questions: list[CompanyQuestion] = Field(default_factory=list)

    def section(self, kind: str) -> FormSection | None:
        return next((section for section in self.sections if section.kind == kind), None)

    def enabled(self, kind: str) -> bool:
        section = self.section(kind)
        return section is not None and section.enabled

    def skills(self) -> bool:
        section = self.section("PROJECT")
        return section is not None and section.enabled and section.skills


class CardSource(ContractModel):
    """카드 하나의 출처. 파일이면 그 파일의 쪽, 대화면 CHAT이다."""

    kind: Literal["RESUME", "PORTFOLIO", "CHAT"]
    pages: list[int] = Field(default_factory=list)


class Line(ContractModel):
    id: str
    text: str


class Career(ContractModel):
    id: str
    company: str
    role: str | None = None
    start: str | None = None
    end: str | None = None
    current: bool = False
    lines: list[Line] = Field(default_factory=list)
    source: CardSource | None = None


class Project(ContractModel):
    id: str
    name: str
    where: str | None = None
    team: str | None = None
    start: str | None = None
    end: str | None = None
    current: bool = False
    lines: list[Line] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    source: CardSource | None = None


class Education(ContractModel):
    id: str
    school: str
    major: str | None = None
    degree: str | None = None
    start: str | None = None
    end: str | None = None
    current: bool = False
    source: CardSource | None = None


class Activity(ContractModel):
    id: str
    name: str
    where: str | None = None
    start: str | None = None
    end: str | None = None
    current: bool = False
    lines: list[Line] = Field(default_factory=list)
    source: CardSource | None = None


class Certificate(ContractModel):
    id: str
    name: str
    date: str | None = None
    source: CardSource | None = None


class IntakeSlots(ContractModel):
    """지원서를 쓰는 동안의 공통 칸 (apply.IntakeSlots). 끝이 비고 current가 아니면 끝을 아직 모르는 것이다."""

    careers: list[Career] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    activities: list[Activity] = Field(default_factory=list)
    certificates: list[Certificate] = Field(default_factory=list)


class IntakeAnswer(ContractModel):
    question_id: str
    text: str


OpKind = Literal[
    "set",
    "setCurrent",
    "addCard",
    "removeCard",
    "setLine",
    "addLine",
    "removeLine",
    "moveLine",
    "addSkill",
    "removeSkill",
    "setAnswer",
]


class IntakeOp(ContractModel):
    """칸 변경 하나 (ai.application.IntakeOp). 화면이 지금 칸 값에 적용한다."""

    op: OpKind
    card: str | None = None
    field: str | None = None
    value: str | None = None
    current: bool | None = None
    line: str | None = None
    text: str | None = None
    to: str | None = None
    skill: str | None = None
    question_id: str | None = None
    career: Career | None = None
    project: Project | None = None
    education: Education | None = None
    activity: Activity | None = None
    certificate: Certificate | None = None


class Quote(ContractModel):
    """질문의 근거가 된 파일 글. label은 "이력서 2쪽"처럼 어디서 읽었는지다."""

    label: str
    text: str


class DoubtOption(ContractModel):
    label: str
    ops: list[IntakeOp] = Field(default_factory=list)


class FreeAnswer(ContractModel):
    """직접 입력으로 받을 값. 날짜면 카드의 그 칸(start, end)에 YYYY.MM으로 넣는다."""

    card: str
    field: Literal["start", "end"]


class Doubt(ContractModel):
    """지원자에게 물어볼 점 하나.

    읽기에서 찾거나(LINE_OWNER, PERIOD_MISSING, PERIOD_CONFLICT) 대화 중에 되묻는다(CHOICE).
    """

    id: str
    kind: Literal["PERIOD_CONFLICT", "LINE_OWNER", "PERIOD_MISSING", "CHOICE"]
    text: str
    quote: Quote | None = None
    targets: list[str] = Field(default_factory=list)
    options: list[DoubtOption]
    free: FreeAnswer | None = None
    multiple: bool = False


class ReadDocument(ContractModel):
    type: FileType
    pages: int
    read: bool


class IntakeReading(ContractModel):
    """파일 읽기 결과 (apply.IntakeReading)."""

    documents: list[ReadDocument] = Field(default_factory=list)
    slots: IntakeSlots = Field(default_factory=IntakeSlots)
    doubts: list[Doubt] = Field(default_factory=list)


def _pdf_from_base64(value: object) -> object:
    return base64.b64decode(value, validate=True) if isinstance(value, str) else value


Base64Pdf = Annotated[
    bytes,
    BeforeValidator(_pdf_from_base64),
    PlainSerializer(lambda value: base64.b64encode(value).decode("ascii"), when_used="json"),
]
"""JSON에서 표준 base64(줄바꿈 없음)로 오가는 PDF 원본. pydantic Base64Bytes는 줄바꿈을 넣어 쓰지 않는다."""


class IntakeFile(ContractModel):
    type: FileType
    pages: list[PdfPage] = Field(default_factory=list)
    content: Base64Pdf | None = None
    """PDF 원본. 있으면 워커가 OpenDocKit으로 쪽 구조를 다시 읽는다."""


class IntakeReadRequest(ContractModel):
    """파일 읽기 작업(intake/read)의 요청 (apply.IntakeReadRequest)."""

    reading_id: UUID
    company_id: UUID
    recruitment_id: UUID
    blind: bool
    form: FormSpec
    documents: list[IntakeFile]


class IntakePosting(ContractModel):
    posting_id: UUID
    company_name: str
    title: str
    blind: bool
    form: FormSpec


class IntakeInput(ContractModel):
    """대화 한 번의 입력. START의 doubts, documents는 backend가 읽기 결과에서 붙인다."""

    kind: Literal["START", "MESSAGE", "PICK"]
    text: str | None = None
    choices: list[int] | None = None
    doubts: list[Doubt] | None = None
    documents: list[ReadDocument] | None = None


class IntakeTurnRequest(ContractModel):
    session: str = Field(min_length=1, max_length=64)
    posting: IntakePosting
    slots: IntakeSlots
    answers: list[IntakeAnswer] = Field(default_factory=list)
    input: IntakeInput


class IntakeQuestion(ContractModel):
    id: str
    text: str
    quote: Quote | None = None
    options: list[str]
    free: bool
    multiple: bool
    targets: list[str]
    index: int
    total: int


class IntakeStatus(ContractModel):
    """처리 단계 문구 (ai.application.ChatStatus와 같은 모양). 문구는 코드 상수다."""

    text: str
    depth: int = 0


class IntakeTurnResult(ContractModel):
    reply: str
    ops: list[IntakeOp] = Field(default_factory=list)
    question: IntakeQuestion | None = None
    remaining: int = 0
    resolved: list[str] = Field(default_factory=list)
    session_lost: bool = False
