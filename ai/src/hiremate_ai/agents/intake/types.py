"""지원서 2단계(제출 전 파일 읽기와 AI 확인 대화)의 요청, 응답 타입.

backend의 apply.Intake*, ai.application.Intake* 레코드와 같다.
"""

import base64
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BeforeValidator, Field, PlainSerializer

from hiremate_ai.contract import ContentDocument, ContractModel, DocumentType, PdfPage

SectionKind = Literal["CAREER", "PROJECT", "EDUCATION", "ACTIVITY", "AWARD", "CERTIFICATE", "LANGUAGE"]
FileType = Literal["RESUME", "PORTFOLIO", "EXPERIENCE"]

SECTION_LABELS: dict[str, str] = {
    "CAREER": "경력",
    "PROJECT": "프로젝트",
    "EDUCATION": "학력",
    "ACTIVITY": "교육, 활동",
    "AWARD": "수상",
    "CERTIFICATE": "자격",
    "LANGUAGE": "어학",
}
FILE_LABELS: dict[str, str] = {"RESUME": "이력서", "PORTFOLIO": "포트폴리오", "EXPERIENCE": "경험기술서"}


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

    kind: Literal["RESUME", "PORTFOLIO", "EXPERIENCE", "CHAT"]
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


class Award(ContractModel):
    id: str
    name: str
    where: str | None = None
    date: str | None = None
    lines: list[Line] = Field(default_factory=list)
    source: CardSource | None = None


class Certificate(ContractModel):
    id: str
    name: str
    date: str | None = None
    source: CardSource | None = None


class Language(ContractModel):
    id: str
    name: str
    score: str | None = None
    date: str | None = None
    source: CardSource | None = None


class IntakeSlots(ContractModel):
    """지원서를 쓰는 동안의 공통 칸 (apply.IntakeSlots). 끝이 비고 current가 아니면 끝을 아직 모르는 것이다.

    documents는 쪽마다 문서로 옮긴 포트폴리오, 경험기술서다. 지원자가 화면에서 고치고 확인 대화에는 보내지 않는다.
    """

    careers: list[Career] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    activities: list[Activity] = Field(default_factory=list)
    awards: list[Award] = Field(default_factory=list)
    certificates: list[Certificate] = Field(default_factory=list)
    languages: list[Language] = Field(default_factory=list)
    documents: list[ContentDocument] = Field(default_factory=list)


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
    """칸 변경 하나 (ai.application.IntakeOp). 화면이 지금 칸 값에 적용한다. setAnswer의 빈 글은 답을 비운다."""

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
    index: int | None = None
    """addCard, addLine, addSkill, moveLine이 들어갈 자리(0부터). 비거나 길이를 넘으면 맨 뒤다."""
    career: Career | None = None
    project: Project | None = None
    education: Education | None = None
    activity: Activity | None = None
    award: Award | None = None
    certificate: Certificate | None = None
    language: Language | None = None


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


class FilePage(ContractModel):
    """파일 한 쪽의 글. 쪽 번호와 글만 둔다."""

    number: int = Field(ge=1)
    text: str


class FileText(ContractModel):
    """올린 파일 하나의 쪽별 글. 확인 대화에서 파일을 다시 찾을 때 쓴다. PDF 원본은 담지 않는다."""

    type: FileType
    pages: list[FilePage] = Field(default_factory=list)


class IntakeReading(ContractModel):
    """파일 읽기 결과 (apply.IntakeReading). texts는 backend가 읽기 기록에만 두고 대화 턴마다 다시 보낸다."""

    documents: list[ReadDocument] = Field(default_factory=list)
    slots: IntakeSlots = Field(default_factory=IntakeSlots)
    doubts: list[Doubt] = Field(default_factory=list)
    texts: list[FileText] = Field(default_factory=list)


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
    """PDF 원본. 있으면 워커가 쪽 이미지를 만들어 읽는다."""


class IntakeReadRequest(ContractModel):
    """파일 읽기 작업(intake/read)의 요청 (apply.IntakeReadRequest)."""

    reading_id: UUID
    company_id: UUID
    recruitment_id: UUID
    blind: bool
    form: FormSpec
    documents: list[IntakeFile]


class TranscribeFile(ContractModel):
    document_id: UUID
    type: DocumentType
    page_count: int = Field(ge=0)
    content: Base64Pdf


class DocumentTranscribeRequest(ContractModel):
    """제출한 서류를 쪽 이미지로 다시 읽는 작업(application/transcribe)의 요청 (apply.DocumentTranscribeRequest)."""

    documents: list[TranscribeFile]


class TranscriptDocument(ContractModel):
    document_id: UUID
    pages: list[FilePage] = Field(default_factory=list)


class DocumentTranscript(ContractModel):
    """다시 읽은 서류의 쪽별 글 (apply.DocumentTranscript). 보이는 글자만 담고 그림 설명은 담지 않는다."""

    documents: list[TranscriptDocument] = Field(default_factory=list)


class IntakePosting(ContractModel):
    posting_id: UUID
    company_name: str
    title: str
    blind: bool
    form: FormSpec


class IntakeInput(ContractModel):
    """대화 한 번의 입력. START의 doubts, documents는 backend가 읽기 결과에서 붙인다. DISMISS는 수정안 카드를 닫는다."""

    kind: Literal["START", "MESSAGE", "PICK", "DISMISS"]
    text: str | None = None
    choices: list[int] | None = None
    doubts: list[Doubt] | None = None
    documents: list[ReadDocument] | None = None


class IntakeTurnRequest(ContractModel):
    """대화 한 번의 요청.

    texts는 읽은 파일의 쪽별 글이고 실행 context로만 쓴다(체크포인트, 호출 로그에 남기지 않는다).
    """

    session: str = Field(min_length=1, max_length=64)
    posting: IntakePosting
    slots: IntakeSlots
    answers: list[IntakeAnswer] = Field(default_factory=list)
    input: IntakeInput
    texts: list[FileText] = Field(default_factory=list)


class Edit(ContractModel):
    """수정안 하나. target 칸의 글에서 before를 after로 바꾼다. 번호(1부터)는 목록 순서다."""

    id: str
    place: str
    before: str
    after: str
    target: str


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
    edits: list[Edit] = Field(default_factory=list)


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


CHAT_KINDS = ("CHOICE", "EDITS", "CLARIFY")
"""대화 중에 생긴 질문. 순서 번호(index, total), remaining, resolved에 넣지 않고 파일에서 찾은 질문보다 먼저 묻는다."""


class Option(DoubtOption):
    """기다리는 질문의 선택지. edits는 고르는 순간의 칸 값에 넣는 수정안, hint는 되묻기에서 고른 대상이다."""

    edits: list[Edit] = Field(default_factory=list)
    hint: str | None = None


class Waiting(ContractModel):
    """확인 대화에서 기다리는 질문 하나. ai 서버 메모리의 대화 상태에만 두고 backend에 보내지 않는다.

    파일에서 찾은 질문(Doubt)과 대화 중에 생긴 질문(CHOICE, EDITS 수정안 카드, CLARIFY 되묻기)을 함께 담는다.
    """

    id: str
    kind: Literal["PERIOD_CONFLICT", "LINE_OWNER", "PERIOD_MISSING", "CHOICE", "EDITS", "CLARIFY"]
    text: str
    quote: Quote | None = None
    targets: list[str] = Field(default_factory=list)
    options: list[Option] = Field(default_factory=list)
    free: FreeAnswer | None = None
    multiple: bool = False
    edits: list[Edit] = Field(default_factory=list)
    request: str = ""
    """CLARIFY: 되묻게 한 지원자 부탁. 답을 받으면 이 글과 합쳐 다시 처리한다."""
    hints: list[str] = Field(default_factory=list)
    """CLARIFY: 앞서 버튼으로 고른 대상. 지원자 글과 섞지 않는다."""
    tries: int = 0
    """CLARIFY: 이 부탁에 되물은 수."""

    @property
    def chat(self) -> bool:
        return self.kind in CHAT_KINDS

    @classmethod
    def of(cls, doubt: Doubt) -> "Waiting":
        return cls.model_validate(doubt.model_dump())
