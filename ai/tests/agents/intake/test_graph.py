from collections.abc import Sequence
from typing import Any
from uuid import uuid4

from pydantic import BaseModel

from hiremate_ai.agents.intake.assistant import (
    NO_TYPOS_REPLY,
    REST_FAILED_REPLY,
    TYPOS_FAILED_REPLY,
    UNDONE_PREFIX,
    UNDONE_SUFFIX,
    UNSURE_TYPOS_REPLY,
    Reply,
)
from hiremate_ai.agents.intake.edits import Typo, Typos, texts
from hiremate_ai.agents.intake.files import (
    FILE_CHARS,
    FILES_GONE_REPLY,
    NOT_FOUND_REPLY,
    FileHit,
    FileHits,
)
from hiremate_ai.agents.intake.graph import (
    DONE_REPLY,
    EDITS_HELP_REPLY,
    GONE_REPLY,
    MODEL_CALLS,
    NOT_APPLIED_REPLY,
    OK_REPLY,
    TURN_LIMIT_REPLY,
    UNCLEAR_REPLY,
    WRONG_NUMBER_REPLY,
    EditChange,
    EditsAnswer,
    IntakeSessions,
    Interpretation,
)
from hiremate_ai.agents.intake.handlers import BLIND_REPLY, FAILED_REPLY, GIVE_UP_REPLY, PERSONAL_REPLY, Draft
from hiremate_ai.agents.intake.slots import apply_ops
from hiremate_ai.agents.intake.types import (
    CompanyQuestion,
    Doubt,
    DoubtOption,
    FilePage,
    FileText,
    FormSection,
    FormSpec,
    FreeAnswer,
    IntakeAnswer,
    IntakeInput,
    IntakeOp,
    IntakePosting,
    IntakeSlots,
    IntakeTurnRequest,
    IntakeTurnResult,
    Language,
    Line,
    Quote,
    ReadDocument,
)
from hiremate_ai.llm.fake import FakeLlm, FakeResponse, LlmCall, ToolCall

FORM = FormSpec(
    sections=[
        FormSection(kind="CAREER", enabled=True, required=True, skills=False),
        FormSection(kind="PROJECT", enabled=True, required=False, skills=True),
        FormSection(kind="EDUCATION", enabled=True, required=False, skills=False),
        FormSection(kind="ACTIVITY", enabled=True, required=False, skills=False),
        FormSection(kind="CERTIFICATE", enabled=True, required=False, skills=False),
        FormSection(kind="LANGUAGE", enabled=True, required=False, skills=False),
    ],
    files="OPTIONAL",
    questions=[CompanyQuestion(id="motive", text="지원 동기를 적어 주세요", max_length=200)],
)
POSTING = IntakePosting(posting_id=uuid4(), company_name="다온페이", title="백엔드 개발자", blind=False, form=FORM)
SLOTS = IntakeSlots.model_validate(
    {
        "careers": [
            {
                "id": "c1",
                "company": "한빛카드",
                "role": "백엔드 개발자",
                "start": "2022.03",
                "lines": [
                    {"id": "l1", "text": "결제 API 응답 시간을 820ms에서 490ms로 줄였습니다."},
                    {"id": "l2", "text": "정산 배치를 Kafka로 바꿨습니다."},
                ],
                "source": {"kind": "RESUME", "pages": [1]},
            }
        ],
        "projects": [
            {
                "id": "c2",
                "name": "정산 배치 개선",
                "start": "2022.06",
                "end": "2022.12",
                "lines": [{"id": "l3", "text": "정산 배치를 Kafka로 바꿨습니다."}],
                "skills": ["Kafka"],
                "source": {"kind": "PORTFOLIO", "pages": [2]},
            }
        ],
    }
)
TYPO_SLOTS = SLOTS.model_copy(
    update={
        "careers": [
            SLOTS.careers[0].model_copy(
                update={
                    "lines": [
                        Line(id="l1", text="결제 써버를 개발햇습니다."),
                        Line(id="l2", text="정산 배치를 개선햇습니다."),
                    ]
                }
            )
        ],
        "projects": [SLOTS.projects[0].model_copy(update={"skills": ["Sprng", "Kafka"]})],
    }
)
OWNER = Doubt(
    id="d1",
    kind="LINE_OWNER",
    text="이 줄을 한빛카드 경력에 넣었어요. 맞나요?",
    quote=Quote(label="이력서 1쪽", text="정산 배치를 Kafka로 바꿨습니다."),
    targets=["c1.l2"],
    options=[
        DoubtOption(label="맞아요"),
        DoubtOption(label="지워 주세요", ops=[IntakeOp(op="removeLine", card="c1", line="l2")]),
    ],
)
MISSING = Doubt(
    id="d2",
    kind="PERIOD_MISSING",
    text="한빛카드 재직 기간의 끝이 적혀 있지 않아요. 언제까지였나요?",
    targets=["c1.period"],
    options=[DoubtOption(label="지금 다니고 있어요", ops=[IntakeOp(op="setCurrent", card="c1", current=True)])],
    free=FreeAnswer(card="c1", field="end"),
)
DOCUMENTS = [ReadDocument(type="RESUME", pages=2, read=True), ReadDocument(type="PORTFOLIO", pages=8, read=True)]
DONE = Reply(text="")


class Chat:
    """한 세션의 화면. 받은 변경을 칸에 적용해 다음 턴에 보낸다."""

    def __init__(
        self, sessions: IntakeSessions | None = None, slots: IntakeSlots = SLOTS, posting: IntakePosting = POSTING
    ) -> None:
        self.sessions = sessions or IntakeSessions()
        self.session = str(uuid4())
        self.posting = posting
        self.slots = slots
        self.answers: list[IntakeAnswer] = []
        self.statuses: list[str] = []
        self.llm = FakeLlm()
        self.texts: list[FileText] = []

    async def send(self, input: IntakeInput, *responses: FakeResponse) -> IntakeTurnResult:
        self.llm = FakeLlm(*responses)
        request = IntakeTurnRequest(
            session=self.session,
            posting=self.posting,
            slots=self.slots,
            answers=self.answers,
            input=input,
            texts=self.texts,
        )
        result = await self.sessions.turn(self.llm, request, self.statuses.append)
        applied = apply_ops(self.slots, self.answers, result.ops, self.posting.form)
        assert applied.ops == result.ops, "화면에 적용할 수 없는 변경을 냈다"
        self.slots, self.answers = applied.slots, applied.answers
        assert not self.llm._responses, "쓰지 않은 모델 응답이 남았다"
        assert len(self.llm.calls) <= MODEL_CALLS
        return result

    async def start(self, *doubts: Doubt, documents: list[ReadDocument] | None = None) -> IntakeTurnResult:
        return await self.send(IntakeInput(kind="START", doubts=list(doubts), documents=documents))

    async def pick(self, *choices: int, then: Sequence[FakeResponse] = ()) -> IntakeTurnResult:
        return await self.send(IntakeInput(kind="PICK", choices=list(choices)), *then)

    async def say(self, text: str, *responses: FakeResponse) -> IntakeTurnResult:
        return await self.send(IntakeInput(kind="MESSAGE", text=text), *responses)

    async def dismiss(self) -> IntakeTurnResult:
        return await self.send(IntakeInput(kind="DISMISS"))


def call(tool: str, /, **args: Any) -> ToolCall:
    return ToolCall(tool, args)


def number(target: str, slots: IntakeSlots = TYPO_SLOTS, nth: int = 0) -> int:
    """오타 찾기가 모델에게 보이는 글 번호."""
    found = [index for index, text in enumerate(texts(slots, [], FORM), 1) if text.target == target]
    return found[nth]


async def typos(chat: Chat, *items: Typo) -> IntakeTurnResult:
    return await chat.say("오타 확인해 줘", call("find_typos"), Typos(items=list(items)), DONE)


THREE_TYPOS = (
    Typo(text=number("c1.l1"), before="써버를", after="서버를"),
    Typo(text=number("c1.l1"), before="개발햇습니다", after="개발했습니다"),
    Typo(text=number("c1.l2"), before="개선햇습니다", after="개선했습니다"),
)


async def test_start_reports_the_files_and_asks_the_first_doubt() -> None:
    result = await Chat().start(OWNER, MISSING, documents=DOCUMENTS)

    assert result.reply == (
        "이력서 2쪽과 포트폴리오 8쪽을 읽고 왼쪽처럼 정리했어요. 포트폴리오 내용은 쪽마다 문서로 옮겼어요. "
        "그림 설명은 AI가 썼으니 원본 쪽과 견줘 꼭 확인해 주세요. 읽기 애매한 곳이 2군데 있어서 하나씩 여쭤볼게요."
    )
    assert result.question is not None
    assert (result.question.id, result.question.index, result.question.total) == ("d1", 1, 2)
    assert result.question.options == ["맞아요", "지워 주세요"]
    assert result.question.quote == OWNER.quote
    assert result.question.edits == []
    assert result.remaining == 2


async def test_start_without_files_asks_for_the_first_career() -> None:
    result = await Chat(slots=IntakeSlots()).start()

    assert result.reply.startswith("지원서를 같이 채워 볼게요. 다닌 회사부터 알려 주세요.")
    assert result.question is None


async def test_picking_applies_the_option_and_moves_to_the_next_question() -> None:
    chat = Chat()
    await chat.start(OWNER, MISSING, documents=DOCUMENTS)

    removed = await chat.pick(2)
    assert removed.ops == [IntakeOp(op="removeLine", card="c1", line="l2")]
    assert removed.resolved == ["d1"]
    assert removed.question is not None and (removed.question.id, removed.question.index) == ("d2", 2)
    assert removed.remaining == 1

    current = await chat.pick(1)
    assert current.ops == [IntakeOp(op="setCurrent", card="c1", current=True)]
    assert current.reply == DONE_REPLY
    assert current.question is None
    assert chat.slots.careers[0].current


async def test_a_wrong_number_asks_again() -> None:
    chat = Chat()
    await chat.start(OWNER, documents=DOCUMENTS)

    result = await chat.say("3")

    assert result.reply == WRONG_NUMBER_REPLY
    assert result.question is not None and result.question.id == "d1"
    assert result.ops == []


async def test_a_typed_date_answers_the_period_question_without_the_model() -> None:
    chat = Chat()
    await chat.start(MISSING, documents=DOCUMENTS)

    result = await chat.say("2024.06")

    assert result.ops == [IntakeOp(op="set", card="c1", field="end", value="2024.06")]
    assert result.resolved == ["d2"]
    assert chat.slots.careers[0].end == "2024.06"


async def test_a_written_answer_is_read_by_the_model() -> None:
    chat = Chat()
    await chat.start(MISSING, documents=DOCUMENTS)

    result = await chat.say("작년 유월까지 다녔어요. 2024년 6월이요", Interpretation(answer=True, date="2024년 6월"))

    assert result.ops == [IntakeOp(op="set", card="c1", field="end", value="2024.06")]
    assert chat.statuses == ["답을 확인하고 있어요"]


async def test_a_date_the_applicant_did_not_write_is_not_used() -> None:
    chat = Chat()
    await chat.start(MISSING, documents=DOCUMENTS)

    result = await chat.say("한참 다녔어요", Interpretation(answer=True, date="2024.06"))

    assert result.reply == UNCLEAR_REPLY
    assert result.ops == []
    assert result.question is not None and result.question.id == "d2"


async def test_text_that_is_not_an_answer_is_handled_and_the_question_comes_back() -> None:
    chat = Chat()
    await chat.start(OWNER, documents=DOCUMENTS)

    result = await chat.say(
        "직무를 서버 개발자로 바꿔 줘",
        Interpretation(answer=False),
        call("change", find="백엔드 개발자", value="서버 개발자"),
        Reply(text="직무를 바꿨고 다른 곳도 고쳤어요."),
    )

    assert result.ops == [IntakeOp(op="set", card="c1", field="role", value="서버 개발자")]
    # 모델의 말 대신 코드가 쌓인 변경으로 알린다
    assert result.reply == "고쳤어요."
    assert result.question is not None and result.question.id == "d1"
    assert result.resolved == []


async def test_a_simple_request_takes_a_tool_call_and_a_reply() -> None:
    chat = Chat()
    await chat.start()

    result = await chat.say(
        "한빛카드 기간은 2023.05까지로 바꿔 줘", call("change", card="c1", field="end", value="2023.05"), DONE
    )

    assert result.ops == [IntakeOp(op="set", card="c1", field="end", value="2023.05")]
    assert [item.agent for item in chat.llm.calls] == ["intake.assistant", "intake.assistant"]
    assert chat.statuses == ["요청을 살펴보고 있어요"]


async def test_three_requests_in_one_message_are_all_handled() -> None:
    chat = Chat(slots=TYPO_SLOTS)
    await chat.start()

    result = await chat.say(
        "오타 확인해 주고 한빛카드 기간은 2023.05까지로 바꾸고 한빛카드에 장애 대응 당번을 맡았다고 넣어 줘",
        [
            call("find_typos"),
            call("change", card="c1", field="end", value="2023.05"),
            call("add", card="c1", lines=["장애 대응 당번을 맡았습니다"]),
        ],
        Typos(items=[THREE_TYPOS[0]]),
        DONE,
    )

    # 병렬 도구는 끝나는 순서가 정해지지 않는다
    assert sorted(result.ops, key=lambda op: op.op) == [
        IntakeOp(op="addLine", card="c1", line="l4", text="장애 대응 당번을 맡았습니다"),
        IntakeOp(op="set", card="c1", field="end", value="2023.05"),
    ]
    changed, card = result.reply.split(" 고칠 곳을")
    assert sorted(changed.split(" ")) == ["고쳤어요.", "추가했어요."]
    assert card == " 1군데 찾았어요. 고칠 것을 골라 주세요."
    assert result.question is not None and [edit.before for edit in result.question.edits] == ["써버를"]
    assert len(chat.llm.calls) == 3


async def test_a_failed_tool_is_called_again_with_other_arguments() -> None:
    chat = Chat()
    await chat.start()

    def second(llm_call: LlmCall) -> ToolCall:
        assert "'백앤드 개발자' 글을 지원서에서 찾지 못했다" in llm_call.user
        return call("change", find="백엔드 개발자", value="서버 개발자")

    result = await chat.say(
        "백앤드 개발자를 서버 개발자로 바꿔 줘",
        call("change", find="백앤드 개발자", value="서버 개발자"),
        second,
        DONE,
    )

    assert result.ops == [IntakeOp(op="set", card="c1", field="role", value="서버 개발자")]
    assert result.reply == "고쳤어요."
    assert result.question is None


async def test_changes_made_before_the_loop_fails_are_kept() -> None:
    chat = Chat()
    await chat.start()

    # 두 번째 모델 호출에서 응답이 없어 루프가 실패한다
    result = await chat.say(
        "직무를 서버 개발자로 바꾸고 지원 동기도 써 줘", call("change", find="백엔드 개발자", value="서버 개발자")
    )

    assert result.ops == [IntakeOp(op="set", card="c1", field="role", value="서버 개발자")]
    assert result.reply == f"고쳤어요. {REST_FAILED_REPLY}"


async def test_a_loop_that_fails_without_changes_says_so() -> None:
    chat = Chat()
    await chat.start()

    result = await chat.say("직무 바꿔 줘")

    assert result.reply == FAILED_REPLY


async def test_an_edit_target_in_many_places_is_asked_back() -> None:
    chat = Chat()
    await chat.start()

    result = await chat.say("Kafka를 RabbitMQ로 바꿔 줘", call("change", find="Kafka", value="RabbitMQ"), DONE)

    assert result.ops == []
    assert result.question is not None
    assert result.question.text == "'Kafka' 글이 여러 곳에 있어요. 어디를 바꿀까요?"
    assert result.question.options == [
        "한빛카드 경력의 한 일: 정산 배치를 Kafka로 바꿨습니다.",
        "정산 배치 개선 프로젝트의 한 일: 정산 배치를 Kafka로 바꿨습니다.",
        "정산 배치 개선 프로젝트의 기술: Kafka",
        "모두 바꿔 주세요",
    ]
    assert (result.question.index, result.question.total) == (0, 0)

    picked = await chat.pick(1)
    assert picked.ops == [IntakeOp(op="setLine", card="c1", line="l2", text="정산 배치를 RabbitMQ로 바꿨습니다.")]
    assert picked.question is None


async def test_picking_all_places_changes_each_one() -> None:
    chat = Chat()
    await chat.start()
    await chat.say("Kafka를 RabbitMQ로 바꿔 줘", call("change", find="Kafka", value="RabbitMQ"), DONE)

    picked = await chat.pick(4)

    assert picked.reply == "고쳤어요."
    assert chat.slots.careers[0].lines[1].text == "정산 배치를 RabbitMQ로 바꿨습니다."
    assert chat.slots.projects[0].lines[0].text == "정산 배치를 RabbitMQ로 바꿨습니다."
    assert chat.slots.projects[0].skills == ["RabbitMQ"]


async def test_values_the_applicant_did_not_write_are_not_used_and_asked_back() -> None:
    chat = Chat()
    await chat.start()

    def retry(llm_call: LlmCall) -> ToolCall:
        assert "새 값이 지원자 글에 없다" in llm_call.user
        return call("ask_back", missing="value")

    result = await chat.say(
        "직무 바꿔 줘", call("change", card="c1", field="role", value="플랫폼 엔지니어"), retry, DONE
    )

    assert result.ops == []
    assert result.reply == ""
    assert result.question is not None
    assert result.question.text == "어떤 값으로 바꿀까요? 넣을 글을 그대로 적어 주세요."
    assert result.question.free and result.question.options == []


async def test_fill_adds_a_chat_card_with_facts_from_the_message() -> None:
    chat = Chat()
    await chat.start()
    message = "2019년 3월부터 2021년 2월까지 다온커머스에서 주문 API를 만들었고 처리량을 3배로 늘렸어요"

    result = await chat.say(
        message,
        call(
            "add",
            section="CAREER",
            name="다온커머스",
            label="백엔드 개발자",
            period="2019년 3월부터 2021년 2월까지",
            lines=["주문 API 개발", "처리량 3배 증가", "응답 시간 50% 단축"],
        ),
        DONE,
    )

    (op,) = result.ops
    assert op.op == "addCard" and op.career is not None
    assert (op.career.company, op.career.role, op.career.start, op.career.end) == (
        "다온커머스",
        None,
        "2019.03",
        "2021.02",
    )
    assert [line.text for line in op.career.lines] == ["주문 API 개발", "처리량 3배 증가"]
    assert op.career.source is not None and op.career.source.kind == "CHAT"
    assert result.reply == "추가했어요."


async def test_fill_adds_an_activity_card_from_the_message() -> None:
    chat = Chat()
    await chat.start()
    message = "2025년 1월부터 2025년 6월까지 가상 교육원의 가상 백엔드 과정을 들으며 주문 API를 만들었어요"

    result = await chat.say(
        message,
        call(
            "add",
            section="ACTIVITY",
            name="가상 백엔드 과정",
            label="가상 교육원",
            period="2025년 1월부터 2025년 6월까지",
            lines=["주문 API를 만들었어요"],
        ),
        DONE,
    )

    (op,) = result.ops
    assert op.op == "addCard" and op.activity is not None
    assert (op.activity.name, op.activity.where, op.activity.start, op.activity.end) == (
        "가상 백엔드 과정",
        "가상 교육원",
        "2025.01",
        "2025.06",
    )
    assert [line.text for line in op.activity.lines] == ["주문 API를 만들었어요"]


async def add_award(*, enabled: bool) -> Chat:
    sections = [section for section in FORM.sections if section.kind != "AWARD"]
    sections.append(FormSection(kind="AWARD", enabled=enabled, required=False, skills=False))
    chat = Chat(posting=POSTING.model_copy(update={"form": FORM.model_copy(update={"sections": sections})}))
    await chat.start()
    await chat.say(
        "2024년 5월에 가상 협회의 가상 해커톤 대상을 받았어요",
        call("add", section="AWARD", name="가상 해커톤 대상", label="가상 협회", period="2024년 5월"),
        DONE,
    )
    return chat


async def test_award_goes_in_with_its_date() -> None:
    chat = await add_award(enabled=True)

    assert [(card.name, card.where, card.date) for card in chat.slots.awards] == [
        ("가상 해커톤 대상", "가상 협회", "2024.05")
    ]
    assert chat.slots.activities == SLOTS.activities


async def test_award_goes_to_activities_when_the_posting_has_no_award_slot() -> None:
    chat = await add_award(enabled=False)

    assert chat.slots.awards == []
    card = chat.slots.activities[-1]
    assert (card.name, card.where, card.start, card.end) == ("가상 해커톤 대상", "가상 협회", "2024.05", "2024.05")


EXAM_SLOTS = SLOTS.model_copy(
    update={
        "languages": [
            Language(id="c7", name="토익", score="800", date="2023.02"),
            Language(id="c8", name="오픽"),
        ]
    }
)


async def test_language_goes_in_with_its_score_and_date() -> None:
    chat = Chat()
    await chat.start()

    result = await chat.say(
        "2025년 3월에 본 토익 900점 추가해 줘",
        call("add", section="LANGUAGE", name="토익 900", score="900", period="2025년 3월"),
        DONE,
    )

    (card,) = chat.slots.languages
    assert (card.name, card.score, card.date) == ("토익", "900", "2025.03")
    assert card.source is not None and card.source.kind == "CHAT"
    assert result.reply == "추가했어요."

    undone = await chat.say("되돌려 줘", call("undo"), DONE)
    assert [op.op for op in undone.ops] == ["removeCard"]
    assert chat.slots == SLOTS


async def test_taken_month_in_another_format_is_kept_only_if_the_applicant_said_it() -> None:
    chat = Chat()
    await chat.start()

    await chat.say(
        "2023년 2월에 본 토익 800점도 넣고, 2021년 11월 정보처리기사도 넣어 줘",
        [
            call("add", section="LANGUAGE", name="토익", score="800", period="2023.02"),
            call("add", section="CERTIFICATE", name="정보처리기사", period="2021.12"),
        ],
        DONE,
    )

    assert [(card.score, card.date) for card in chat.slots.languages] == [("800", "2023.02")]
    assert [card.date for card in chat.slots.certificates] == [None]


async def test_date_change_in_another_format_is_kept_only_if_the_applicant_said_it() -> None:
    chat = Chat(slots=IntakeSlots(languages=[Language(id="c1", name="토익", score="900점")]))
    await chat.start()

    await chat.say("토익은 2025년 3월에 봤어", [call("change", card="c1", field="start", value="2025.04")], DONE)
    assert chat.slots.languages[0].date is None

    await chat.say(
        "토익 900은 2025년 3월에 봤어",
        [
            call("change", card="c1", field="start", value="2025.03"),
            call("add", section="LANGUAGE", name="토익", score="900"),
        ],
        DONE,
    )
    assert [(card.score, card.date) for card in chat.slots.languages] == [("900점", "2025.03")]


async def test_another_attempt_is_added_even_if_the_model_points_at_the_first_card() -> None:
    chat = Chat(slots=IntakeSlots(languages=[Language(id="c1", name="토익", score="920")]))
    await chat.start()

    await chat.say(
        "2023년 2월에 본 토익 800점도 넣어 줘",
        [call("add", section="LANGUAGE", name="토익", score="800", period="2023.02", card="c1")],
        DONE,
    )

    assert [(card.score, card.date) for card in chat.slots.languages] == [("920", None), ("800", "2023.02")]


async def test_score_added_to_a_language_card_without_a_section_fills_that_card() -> None:
    chat = Chat(slots=IntakeSlots(languages=[Language(id="c1", name="OPIc")]))
    await chat.start()

    result = await chat.say("OPIc은 IH 받았어", [call("add", name="OPIc", score="IH", card="c1")], DONE)

    assert [(card.name, card.score) for card in chat.slots.languages] == [("OPIc", "IH")]
    assert "하지 못한" not in result.reply


async def test_language_fills_an_empty_score_and_keeps_another_attempt() -> None:
    chat = Chat(slots=EXAM_SLOTS)
    await chat.start()

    await chat.say(
        "오픽 IH, 토익 900 넣어 줘",
        [
            call("add", section="LANGUAGE", name="오픽", score="IH"),
            call("add", section="LANGUAGE", name="토익", score="900"),
        ],
        DONE,
    )

    assert [(card.name, card.score) for card in chat.slots.languages] == [
        ("토익", "800"),
        ("오픽", "IH"),
        ("토익", "900"),
    ]


async def test_language_score_and_date_change() -> None:
    chat = Chat(slots=EXAM_SLOTS)
    await chat.start()

    await chat.say(
        "토익 점수를 850으로, 시기를 2023.05로 바꿔 줘",
        [
            call("change", card="c7", field="score", value="850"),
            call("change", card="c7", field="start", value="2023.05"),
        ],
        DONE,
    )
    assert (chat.slots.languages[0].score, chat.slots.languages[0].date) == ("850", "2023.05")

    await chat.say("850을 870으로 바꿔 줘", call("change", find="850", value="870"), DONE)
    assert chat.slots.languages[0].score == "870"

    wrong = await chat.say("토익 점수 올려 줘", call("change", card="c7", field="score", value="990"), DONE)
    assert wrong.ops == []


async def test_language_goes_to_certificates_when_the_posting_has_no_language_slot() -> None:
    sections = [
        section.model_copy(update={"enabled": False}) if section.kind == "LANGUAGE" else section
        for section in FORM.sections
    ]
    form = FORM.model_copy(update={"sections": sections})
    chat = Chat(posting=POSTING.model_copy(update={"form": form}))
    await chat.start()

    await chat.say(
        "오픽 등급은 IH이고 2025년 3월에 땄어요",
        call("add", section="LANGUAGE", name="오픽", score="IH", period="2025년 3월"),
        DONE,
    )

    assert chat.slots.languages == []
    assert [(card.name, card.date) for card in chat.slots.certificates] == [("오픽 IH", "2025.03")]
    assert "자격 (어학 시험 포함" in chat.llm.calls[0].user


async def test_removing_one_attempt_names_its_score() -> None:
    chat = Chat(slots=EXAM_SLOTS)
    await chat.start()

    result = await chat.say("토익 지워 줘", call("remove", card="c7"), DONE)

    assert result.question is not None and result.question.text == "토익 800 어학을 지울까요?"


async def test_text_that_fits_no_slot_asks_where_to_put_it() -> None:
    chat = Chat()
    await chat.start()

    result = await chat.say(
        "밤새 장애를 같이 막은 동료들이 기억에 남아요",
        call("add", lines=["밤새 장애를 같이 막은 동료들이 기억에 남아요"]),
        DONE,
    )

    assert result.question is not None
    assert result.question.options == ["한빛카드 경력의 한 일로", "정산 배치 개선 프로젝트의 한 일로", "넣지 않을게요"]
    skipped = await chat.pick(3)
    assert skipped.ops == []
    assert skipped.reply == OK_REPLY


async def test_personal_details_do_not_go_into_the_form() -> None:
    chat = Chat()
    await chat.start()

    result = await chat.say(
        "저는 30살이고 한빛카드 직무는 서버 개발자예요", call("change", card="c1", field="role", value="30살"), DONE
    )

    assert result.ops == []
    assert result.reply == PERSONAL_REPLY


async def test_school_names_stay_out_of_a_blind_posting() -> None:
    chat = Chat(posting=POSTING.model_copy(update={"blind": True}))
    await chat.start()

    result = await chat.say("한빛대학교 학사를 넣어 줘", call("add", section="EDUCATION", name="한빛대학교 학사"), DONE)

    assert result.ops == []
    assert result.reply == BLIND_REPLY


async def test_removing_a_whole_card_is_confirmed() -> None:
    chat = Chat()
    await chat.start()

    asked = await chat.say("정산 배치 개선은 빼 줘", call("remove", card="c2"), DONE)
    assert asked.ops == []
    assert asked.question is not None and asked.question.text == "정산 배치 개선 프로젝트를 지울까요?"

    removed = await chat.pick(1)
    assert removed.ops == [IntakeOp(op="removeCard", card="c2")]
    assert chat.slots.projects == []


async def test_a_draft_with_facts_not_in_the_form_is_rewritten_once() -> None:
    chat = Chat()
    await chat.start()

    def first(llm_call: LlmCall) -> Draft:
        assert "820ms" in llm_call.user
        return Draft(text="결제 지연을 99% 줄인 경험으로 지원합니다.")

    result = await chat.say(
        "지원 동기 초안 써 줘",
        call("write_answer", question="Q1"),
        first,
        Draft(text="결제 API 응답 시간을 820ms에서 490ms로 줄인 경험을 다온페이에서 이어 가고 싶습니다."),
        DONE,
    )

    assert result.ops == [
        IntakeOp(
            op="setAnswer",
            question_id="motive",
            text="결제 API 응답 시간을 820ms에서 490ms로 줄인 경험을 다온페이에서 이어 가고 싶습니다.",
        )
    ]
    assert result.reply == "답 초안을 썼어요. 직접 다듬어 주세요."
    assert chat.statuses == ["요청을 살펴보고 있어요", "답 초안을 쓰고 있어요"]


async def test_a_draft_that_keeps_inventing_facts_is_not_written() -> None:
    chat = Chat()
    await chat.start()

    result = await chat.say(
        "지원 동기 써 줘", call("write_answer"), Draft(text="99% 줄였습니다."), Draft(text="AWS로 옮겼습니다."), DONE
    )

    assert result.ops == []
    assert result.reply.startswith("지원서와 말씀하신 내용에 없는 사실이 들어가서")


async def test_reply_mentions_empty_required_sections() -> None:
    chat = Chat(slots=IntakeSlots())
    await chat.start()

    result = await chat.say("뭘 더 채우면 돼?", Reply(text="경력부터 채워 주세요."))

    assert result.reply == "경력부터 채워 주세요. 아직 비어 있는 필수 칸: 경력"


async def test_a_reply_that_claims_an_unmade_change_is_not_shown() -> None:
    chat = Chat()
    await chat.start()

    result = await chat.say("직무 좀 고쳐 줘", Reply(text="직무를 서버 개발자로 고쳤어요."))

    assert result.ops == []
    assert result.reply == FAILED_REPLY


async def test_typos_come_as_a_card_and_picks_leave_the_rest() -> None:
    chat = Chat(slots=TYPO_SLOTS)
    await chat.start(OWNER, documents=DOCUMENTS)

    shown = await chat.say(
        "오타 확인해 줘", Interpretation(answer=False), call("find_typos"), Typos(items=list(THREE_TYPOS)), DONE
    )

    assert shown.reply == "고칠 곳을 3군데 찾았어요. 고칠 것을 골라 주세요."
    assert shown.ops == []
    question = shown.question
    assert question is not None
    assert [(edit.id, edit.place, edit.before, edit.after, edit.target) for edit in question.edits] == [
        ("e1", "한빛카드 경력의 한 일", "써버를", "서버를", "c1.l1"),
        ("e2", "한빛카드 경력의 한 일", "개발햇습니다", "개발했습니다", "c1.l1"),
        ("e3", "한빛카드 경력의 한 일", "개선햇습니다", "개선했습니다", "c1.l2"),
    ]
    assert (question.options, question.free, question.multiple) == ([], True, True)
    assert (question.index, question.total, question.targets) == (0, 0, ["c1.l1", "c1.l2"])
    assert shown.remaining == 1
    assert chat.statuses[-1] == "오타를 찾고 있어요"

    picked = await chat.pick(2)
    assert picked.ops == [IntakeOp(op="setLine", card="c1", line="l1", text="결제 써버를 개발했습니다.")]
    assert picked.reply == "고쳤어요."
    assert picked.question is not None and [edit.id for edit in picked.question.edits] == ["e1", "e3"]
    assert picked.resolved == []

    rest = await chat.pick(1, 2)
    assert [line.text for line in chat.slots.careers[0].lines] == [
        "결제 서버를 개발했습니다.",
        "정산 배치를 개선했습니다.",
    ]
    assert rest.question is not None and rest.question.id == "d1" and rest.question.index == 1


async def test_two_edits_in_the_same_line_both_go_in() -> None:
    chat = Chat(slots=TYPO_SLOTS)
    await chat.start()
    await typos(chat, *THREE_TYPOS)

    result = await chat.pick(1, 2, 3)

    assert result.ops == [
        IntakeOp(op="setLine", card="c1", line="l1", text="결제 서버를 개발햇습니다."),
        IntakeOp(op="setLine", card="c1", line="l1", text="결제 서버를 개발했습니다."),
        IntakeOp(op="setLine", card="c1", line="l2", text="정산 배치를 개선했습니다."),
    ]
    assert result.question is None


async def test_edits_are_checked_against_the_text_when_picked() -> None:
    chat = Chat(slots=TYPO_SLOTS)
    await chat.start()
    await typos(chat, *THREE_TYPOS)
    # 지원자가 그사이 왼쪽에서 첫 줄을 직접 고쳤다
    chat.slots = apply_ops(
        chat.slots, [], [IntakeOp(op="setLine", card="c1", line="l1", text="결제 서버를 만들었습니다.")], FORM
    ).slots

    result = await chat.pick(3)

    assert result.ops == [IntakeOp(op="setLine", card="c1", line="l2", text="정산 배치를 개선했습니다.")]
    assert result.reply == f"고쳤어요. {GONE_REPLY}"
    assert result.question is None


async def test_a_picked_edit_whose_text_is_gone_is_not_put_in() -> None:
    chat = Chat(slots=TYPO_SLOTS)
    await chat.start()
    await typos(chat, *THREE_TYPOS)
    chat.slots = apply_ops(
        chat.slots, [], [IntakeOp(op="setLine", card="c1", line="l2", text="정산 배치를 고쳤습니다.")], FORM
    ).slots

    result = await chat.pick(3)

    assert result.ops == []
    assert result.reply == GONE_REPLY
    assert result.question is not None and [edit.id for edit in result.question.edits] == ["e1", "e2"]


async def test_edits_can_be_answered_in_words() -> None:
    chat = Chat(slots=TYPO_SLOTS)
    await chat.start()
    await typos(chat, *THREE_TYPOS)

    own = await chat.say(
        "2번은 '개발했어요'로 해 줘",
        EditsAnswer(kind="own", changes=[EditChange(number=2, text="개발했어요")]),
    )
    assert own.ops == [IntakeOp(op="setLine", card="c1", line="l1", text="결제 써버를 개발했어요.")]

    rest = await chat.say("3번 빼고 다", EditsAnswer(kind="except", numbers=[2]))
    assert rest.ops == [IntakeOp(op="setLine", card="c1", line="l1", text="결제 서버를 개발했어요.")]
    assert rest.question is not None and [edit.id for edit in rest.question.edits] == ["e3"]


async def test_words_the_applicant_did_not_write_are_not_put_in() -> None:
    chat = Chat(slots=TYPO_SLOTS)
    await chat.start()
    await typos(chat, *THREE_TYPOS)

    result = await chat.say("1번은 다르게", EditsAnswer(kind="own", changes=[EditChange(number=1, text="서버를 만든")]))

    assert result.ops == []
    assert result.reply == EDITS_HELP_REPLY
    assert result.question is not None and len(result.question.edits) == 3


async def test_another_request_keeps_the_edits_card() -> None:
    chat = Chat(slots=TYPO_SLOTS)
    await chat.start()
    shown = await typos(chat, *THREE_TYPOS)

    result = await chat.say(
        "직무를 서버 개발자로 바꿔 줘",
        EditsAnswer(kind="other"),
        call("change", find="백엔드 개발자", value="서버 개발자"),
        DONE,
    )

    assert result.ops == [IntakeOp(op="set", card="c1", field="role", value="서버 개발자")]
    assert result.question is not None and shown.question is not None
    assert (result.question.id, result.question.edits) == (shown.question.id, shown.question.edits)


async def test_dismiss_closes_the_edits_card_only() -> None:
    chat = Chat(slots=TYPO_SLOTS)
    await chat.start(OWNER, documents=DOCUMENTS)

    kept = await chat.dismiss()
    assert (kept.ops, kept.reply) == ([], "")
    assert kept.question is not None and kept.question.id == "d1"

    await chat.say(
        "오타 확인해 줘", Interpretation(answer=False), call("find_typos"), Typos(items=list(THREE_TYPOS)), DONE
    )
    closed = await chat.dismiss()
    assert closed.reply == OK_REPLY
    assert closed.question is not None and closed.question.id == "d1"
    assert closed.remaining == 1


async def test_dismiss_without_a_question_does_nothing() -> None:
    chat = Chat()
    await chat.start()

    result = await chat.dismiss()

    assert (result.ops, result.reply, result.question) == ([], "", None)


async def test_name_fixes_are_asked_one_by_one() -> None:
    chat = Chat(slots=TYPO_SLOTS)
    await chat.start()

    asked = await typos(chat, Typo(text=number("c2.skills"), before="Sprng", after="Spring"))

    assert asked.question is not None
    assert asked.question.text == "정산 배치 개선 프로젝트의 기술에 적힌 'Sprng', 'Spring'의 오타인가요?"
    assert asked.question.options == ["네, 고쳐 주세요", "아니요, 그대로 둘게요"]
    assert asked.question.edits == []
    fixed = await chat.pick(1)
    assert fixed.ops == [
        IntakeOp(op="removeSkill", card="c2", skill="Sprng"),
        IntakeOp(op="addSkill", card="c2", skill="Spring", index=0),
    ]
    assert chat.slots.projects[0].skills == ["Spring", "Kafka"]


async def test_no_typos_and_a_failed_check_are_told_apart() -> None:
    chat = Chat(slots=TYPO_SLOTS)
    await chat.start()

    none = await typos(chat)
    assert (none.reply, none.question) == (NO_TYPOS_REPLY, None)

    def down(_: LlmCall) -> Typos:
        raise RuntimeError("모델 서버가 꺼졌다")

    failed = await chat.say("오타 확인해 줘", call("find_typos"), down, DONE)
    assert (failed.reply, failed.question) == (TYPOS_FAILED_REPLY, None)


async def test_typos_dropped_by_the_checks_are_not_reported_as_none() -> None:
    chat = Chat(slots=TYPO_SLOTS)
    await chat.start()

    result = await typos(
        chat, Typo(text=number("c1.l1"), before="결제 써버를 개발햇습니다.", after="결제 서버 개발을 맡았습니다.")
    )

    assert (result.reply, result.question) == (UNSURE_TYPOS_REPLY, None)


def by_agent(*replies: Any) -> list[FakeResponse]:
    """병렬 도구의 모델 호출은 순서가 정해지지 않는다. 호출한 Agent에 맞는 응답을 차례로 준다."""
    queues: dict[str, list[Any]] = {}
    for reply in replies:
        queues.setdefault("intake.typos" if isinstance(reply, Typos) else "intake.draft", []).append(reply)

    def answer(llm_call: LlmCall) -> Any:
        return queues[llm_call.agent].pop(0)

    return [answer] * len(replies)


async def test_typos_and_a_draft_fit_in_the_call_budget() -> None:
    chat = Chat(slots=TYPO_SLOTS)
    await chat.start()

    result = await chat.say(
        "오타 확인하고 지원 동기 써 줘",
        [call("find_typos"), call("write_answer")],
        *by_agent(
            Typos(items=[THREE_TYPOS[0]]),
            Draft(text="99% 줄였습니다."),
            Draft(text="결제 서버 개발 경험을 다온페이에서 이어 가고 싶습니다."),
        ),
        DONE,
    )

    assert [op.op for op in result.ops] == ["setAnswer"]
    assert result.question is not None and result.question.edits
    assert result.reply == "답 초안을 썼어요. 직접 다듬어 주세요. 고칠 곳을 1군데 찾았어요. 고칠 것을 골라 주세요."
    assert len(chat.llm.calls) == 5


async def test_an_unclear_request_is_asked_back_and_a_pick_is_a_hint() -> None:
    chat = Chat()
    await chat.start()

    asked = await chat.say("직무를 서버 개발자로 바꿔 줘", call("ask_back", missing="target"), DONE)
    question = asked.question
    assert question is not None
    assert question.text == "어느 카드를 말씀하시는 건가요?"
    assert question.options == ["한빛카드 경력", "정산 배치 개선 프로젝트"]
    assert (question.free, question.index, question.total, asked.remaining) == (True, 0, 0, 0)

    def loop(llm_call: LlmCall) -> ToolCall:
        assert "c1 (한빛카드 경력)" in llm_call.user
        assert llm_call.user.endswith("지원자 글:\n직무를 서버 개발자로 바꿔 줘")
        # 버튼 글은 칸에 넣을 값의 근거가 아니다
        return call("change", card="c1", field="role", value="한빛카드 경력")

    picked = await chat.pick(1, then=[loop, call("change", card="c1", field="role", value="서버 개발자"), DONE])

    assert picked.ops == [IntakeOp(op="set", card="c1", field="role", value="서버 개발자")]
    assert picked.question is None


async def test_a_written_answer_to_a_clarify_is_joined_to_the_request() -> None:
    chat = Chat()
    await chat.start()
    await chat.say("서버 개발자로 바꿔 줘", call("ask_back", missing="target"), DONE)

    def loop(llm_call: LlmCall) -> ToolCall:
        assert llm_call.user.endswith("지원자 글:\n서버 개발자로 바꿔 줘\n한빛카드 직무요")
        return call("change", card="c1", field="role", value="서버 개발자")

    result = await chat.say("한빛카드 직무요", loop, DONE)

    assert result.ops == [IntakeOp(op="set", card="c1", field="role", value="서버 개발자")]


async def test_a_request_is_asked_back_at_most_twice() -> None:
    chat = Chat()
    await chat.start()

    first = await chat.say("그거 바꿔 줘", call("ask_back", missing="problem"), DONE)
    second = await chat.say("그거요", call("ask_back", missing="problem"), DONE)
    last = await chat.say("그거라니까요", call("ask_back", missing="problem"), DONE)

    assert first.question is not None and second.question is not None
    assert (first.question.id, second.question.id) == ("x1", "x2")
    assert (last.reply, last.question) == (GIVE_UP_REPLY, None)


async def test_a_change_whose_target_is_not_found_is_asked_back() -> None:
    chat = Chat()
    await chat.start()

    result = await chat.say(
        "'백앤드'를 '서버'로 바꿔 줘",
        call("change", find="백앤드", value="서버"),
        Reply(text="지원서에서 찾지 못했어요."),
    )

    assert result.reply == ""
    assert result.question is not None and result.question.text == "어느 카드를 말씀하시는 건가요?"


async def test_undo_goes_back_a_turn_at_a_time() -> None:
    chat = Chat()
    await chat.start()
    await chat.say("직무를 서버 개발자로 바꿔 줘", call("change", find="백엔드 개발자", value="서버 개발자"), DONE)
    await chat.say(
        "직무를 플랫폼 개발자로 바꿔 줘", call("change", card="c1", field="role", value="플랫폼 개발자"), DONE
    )

    # 같은 되돌리기를 두 번 불러도 한 번만 되돌린다
    undone = await chat.say("되돌려 줘", call("undo", count=1), call("undo", count=1), DONE)
    assert undone.ops == [IntakeOp(op="set", card="c1", field="role", value="서버 개발자")]
    assert undone.reply == "되돌렸어요."

    again = await chat.say("한 번 더 되돌려 줘", [call("undo", count=1), call("undo", count=1)], DONE)
    assert again.ops == [IntakeOp(op="set", card="c1", field="role", value="백엔드 개발자")]
    assert chat.slots == SLOTS

    nothing = await chat.say("또 되돌려 줘", call("undo"), DONE)
    assert (nothing.ops, nothing.reply) == ([], "되돌릴 변경이 없어요.")


async def test_undo_covers_picks_and_edits() -> None:
    chat = Chat(slots=TYPO_SLOTS)
    await chat.start(MISSING, documents=DOCUMENTS)
    await chat.pick(1)
    await typos(chat, *THREE_TYPOS)
    await chat.pick(3)

    edit = await chat.say("되돌려 줘", EditsAnswer(kind="other"), call("undo"), DONE)
    assert edit.ops == [IntakeOp(op="setLine", card="c1", line="l2", text="정산 배치를 개선햇습니다.")]
    assert edit.question is not None and [item.id for item in edit.question.edits] == ["e1", "e2"]
    await chat.dismiss()

    pick = await chat.say("하나 더 되돌려 줘", call("undo"), DONE)
    assert pick.ops == [
        IntakeOp(op="setCurrent", card="c1", current=False),
        IntakeOp(op="set", card="c1", field="end", value=None),
        IntakeOp(op="set", card="c1", field="start", value="2022.03"),
    ]
    assert chat.slots == TYPO_SLOTS


async def test_unknown_session_is_reported_lost() -> None:
    chat = Chat()

    result = await chat.say("안녕")

    assert result.session_lost


async def test_turns_per_session_are_limited() -> None:
    chat = Chat(IntakeSessions(max_turns=2))
    await chat.start()
    await chat.say("안녕", Reply(text="네."))

    result = await chat.say("또 안녕")

    assert result.reply == TURN_LIMIT_REPLY


async def test_idle_sessions_are_forgotten() -> None:
    now = [0.0]
    sessions = IntakeSessions(idle_seconds=10, clock=lambda: now[0])
    chat = Chat(sessions)
    await chat.start(OWNER, documents=DOCUMENTS)

    now[0] = 11
    other = Chat(sessions)
    await other.start()

    assert (await chat.pick(1)).session_lost


# 실제 로컬 모델(Gemma)이 낸 인자 그대로


async def test_card_and_field_win_over_find_for_a_period() -> None:
    chat = Chat()
    await chat.start()

    result = await chat.say(
        "한빛카드 종료를 2024.05로 바꿔 줘",
        call("change", card="c1", field="end", find="2024.02", value="2024.05"),
        DONE,
    )

    assert result.ops == [IntakeOp(op="set", card="c1", field="end", value="2024.05")]
    assert result.reply == "고쳤어요."


async def test_a_period_asked_back_is_changed_by_card_and_field() -> None:
    chat = Chat()
    await chat.start()
    await chat.say("기간 바꿔 줘", call("ask_back", card="c1", missing="period"), DONE)

    result = await chat.say(
        "끝을 2024.06으로", call("change", card="c1", field="end", find="2024.02", value="2024.06"), DONE
    )

    assert result.ops == [IntakeOp(op="set", card="c1", field="end", value="2024.06")]


async def test_skills_go_into_an_existing_card_and_a_single_string_is_a_list() -> None:
    chat = Chat()
    await chat.start()

    result = await chat.say(
        "정산 배치 개선에 Redis 기술 추가하고 한빛카드에 장애 대응을 맡았다고 넣어 줘",
        [call("add", card="c2", skills="Redis"), call("add", card="c1", lines="장애 대응을 맡았습니다")],
        DONE,
    )

    # 병렬 도구는 끝나는 순서가 정해지지 않는다
    assert sorted(result.ops, key=lambda op: op.op) == [
        IntakeOp(op="addLine", card="c1", line="l4", text="장애 대응을 맡았습니다"),
        IntakeOp(op="addSkill", card="c2", skill="Redis"),
    ]
    assert result.reply == "추가했어요."


async def test_requests_that_stay_undone_are_told() -> None:
    chat = Chat(slots=TYPO_SLOTS)
    await chat.start()

    result = await chat.say(
        "다온랩 종료를 2024.05로 바꾸고, 주문 API 개발에 Redis 기술 추가하고, 오타도 확인해 줘",
        [
            call("change", card="c9", field="end", value="2024.05"),
            call("add", card="c8", skills=["Redis"]),
            call("find_typos"),
        ],
        Typos(items=[THREE_TYPOS[0]]),
        DONE,
    )

    undone, rest = result.reply.split(f". {UNDONE_SUFFIX} ")
    assert undone.startswith(UNDONE_PREFIX)
    assert sorted(undone.removeprefix(UNDONE_PREFIX).split(", ")) == ["'2024.05' 넣기", "기술 Redis 더하기"]
    assert rest == "고칠 곳을 1군데 찾았어요. 고칠 것을 골라 주세요."


async def test_a_request_done_on_a_later_try_is_not_told_as_undone() -> None:
    chat = Chat()
    await chat.start()

    result = await chat.say(
        "한빛카드 종료를 2024.05로 바꿔 줘",
        call("change", card="c9", field="end", value="2024.05"),
        call("change", card="c1", field="end", value="2024.05"),
        DONE,
    )

    assert result.reply == "고쳤어요."


async def test_asking_back_again_and_again_is_one_question_and_not_a_failure() -> None:
    chat = Chat()
    await chat.start()

    def again(llm_call: LlmCall) -> ToolCall:
        assert "이미 되물었다" in llm_call.user
        return call("ask_back", missing="target")

    # 마지막 답을 내지 못하고 루프가 끝난다
    result = await chat.say(
        "기간 바꿔 줘", call("ask_back", missing="target"), call("ask_back", missing="period"), again
    )

    assert result.reply == ""
    assert result.question is not None and result.question.text == "어느 카드를 말씀하시는 건가요?"


async def test_the_loop_has_room_to_fix_calls_after_a_parallel_round() -> None:
    chat = Chat()
    await chat.start()

    result = await chat.say(
        "직무를 서버 개발자로, 한빛카드 끝을 2024.05로 바꾸고 정산 배치 개선에 Redis 추가해 줘",
        [
            call("change", find="백앤드 개발자", value="서버 개발자"),
            call("change", card="c9", field="end", value="2024.05"),
            call("add", card="c8", skills=["Redis"]),
        ],
        call("change", find="백엔드 개발자", value="서버 개발자"),
        call("change", card="c1", field="end", value="2024.05"),
        call("add", card="c2", skills=["Redis"]),
        DONE,
    )

    assert [op.op for op in result.ops] == ["set", "set", "addSkill"]
    assert result.reply == "고쳤어요. 추가했어요."


async def test_undo_said_while_the_edits_card_is_open_is_another_request() -> None:
    chat = Chat(slots=TYPO_SLOTS)
    await chat.start()
    await typos(chat, *THREE_TYPOS)
    await chat.pick(3)

    def read(llm_call: LlmCall) -> EditsAnswer:
        assert "되돌려" in llm_call.system
        return EditsAnswer(kind="other")

    result = await chat.say("되돌려 줘", read, call("undo"), DONE)

    assert result.ops == [IntakeOp(op="setLine", card="c1", line="l2", text="정산 배치를 개선햇습니다.")]
    assert result.question is not None and [edit.id for edit in result.question.edits] == ["e1", "e2"]


async def test_personal_details_without_a_target_get_the_personal_reply() -> None:
    chat = Chat()
    await chat.start()

    result = await chat.say("나는 29살 남자야 이것도 넣어 줘", call("ask_back", missing="problem"), DONE)

    assert (result.reply, result.question) == (PERSONAL_REPLY, None)


async def test_removing_a_card_says_removed() -> None:
    chat = Chat()
    await chat.start()
    await chat.say("정산 배치 개선 지워 줘", call("remove", card="c2"), DONE)

    removed = await chat.pick(1)

    assert removed.reply == "지웠어요."


# 파일에서 다시 찾기

FILES = [
    FileText(type="RESUME", pages=[FilePage(number=1, text="한빛카드 백엔드 개발자\n2022.03 ~ 2024.02")]),
    FileText(
        type="PORTFOLIO",
        pages=[
            FilePage(number=3, text="2023.05 ~ 2023.11 정산 배치 재작성"),
            FilePage(
                number=4,
                text="결제 장애 때 커넥션 풀 고갈을 확인하고\n타임아웃을 조정했습니다. 장애 회고를 정리했습니다.",
            ),
        ],
    ),
]


def file_chat(**kwargs: Any) -> Chat:
    chat = Chat(**kwargs)
    chat.texts = FILES
    return chat


async def test_a_passage_found_in_a_file_goes_in_only_after_picking() -> None:
    chat = file_chat()
    await chat.start()

    def look(llm_call: LlmCall) -> FileHits:
        assert llm_call.agent == "intake.files"
        assert "찾을 내용: 장애 해결" in llm_call.user
        assert "2. 포트폴리오 4쪽" in llm_call.user and "이력서 1쪽" not in llm_call.user
        return FileHits(items=[FileHit(page=2, text="커넥션 풀 고갈을 확인하고 타임아웃을 조정했습니다")])

    found = await chat.say(
        "포트폴리오에서 장애 해결한 부분 다시 보고 넣어 줘",
        call("find_in_files", query="장애 해결", file="PORTFOLIO", insert=True),
        look,
        DONE,
    )

    assert found.ops == []
    assert found.reply == "파일에서 1군데 찾았어요. 넣을 곳을 골라 주세요."
    question = found.question
    assert question is not None
    assert question.text == "파일에서 찾은 글이에요. 어디에 넣을까요?"
    assert question.quote == Quote(label="포트폴리오 4쪽", text="커넥션 풀 고갈을 확인하고 타임아웃을 조정했습니다")
    assert question.options == ["한빛카드 경력의 한 일로", "정산 배치 개선 프로젝트의 한 일로", "넣지 않을게요"]
    assert chat.statuses[-1] == "파일을 다시 보고 있어요"

    put = await chat.pick(2)
    assert put.ops == [
        IntakeOp(op="addLine", card="c2", line="l4", text="커넥션 풀 고갈을 확인하고 타임아웃을 조정했습니다")
    ]
    assert put.reply == "넣었어요."


async def test_a_card_named_in_the_request_is_the_only_place_offered() -> None:
    chat = file_chat()
    await chat.start()

    found = await chat.say(
        "포트폴리오에서 장애 해결한 부분 정산 배치 개선에 넣어 줘",
        call("find_in_files", query="장애 해결", card="c2", insert=True),
        FileHits(items=[FileHit(page=3, text="장애 회고를 정리했습니다.")]),
        DONE,
    )

    assert found.question is not None
    assert found.question.options == ["정산 배치 개선 프로젝트의 한 일로", "넣지 않을게요"]


async def test_a_passage_that_is_not_in_the_file_is_not_shown() -> None:
    chat = file_chat()
    await chat.start()

    result = await chat.say(
        "포트폴리오에서 장애 해결한 부분 넣어 줘",
        call("find_in_files", query="장애 해결", insert=True),
        FileHits(items=[FileHit(page=3, text="장애를 30분 만에 해결했습니다.")]),
        DONE,
    )

    assert (result.reply, result.question, result.ops) == (NOT_FOUND_REPLY, None, [])


async def test_several_passages_are_asked_one_by_one() -> None:
    chat = file_chat()
    await chat.start()

    first = await chat.say(
        "포트폴리오에서 장애 얘기 넣어 줘",
        call("find_in_files", query="장애", file="PORTFOLIO", insert=True),
        FileHits(
            items=[
                FileHit(page=2, text="결제 장애 때 커넥션 풀 고갈을 확인하고 타임아웃을 조정했습니다."),
                FileHit(page=2, text="장애 회고를 정리했습니다."),
            ]
        ),
        DONE,
    )

    assert first.reply == "파일에서 2군데 찾았어요. 넣을 곳을 골라 주세요."
    assert first.question is not None and first.question.quote is not None
    assert first.question.quote.text.startswith("결제 장애 때")
    second = await chat.pick(1)
    assert second.question is not None and second.question.quote is not None
    assert second.question.quote.text == "장애 회고를 정리했습니다."
    both = await chat.pick(1)
    assert [line.text for line in chat.slots.careers[0].lines[2:]] == [
        "결제 장애 때 커넥션 풀 고갈을 확인하고 타임아웃을 조정했습니다.",
        "장애 회고를 정리했습니다.",
    ]
    assert both.question is None


async def test_a_question_about_a_file_is_answered_with_the_page() -> None:
    chat = file_chat()
    await chat.start()

    result = await chat.say(
        "이력서에 한빛카드 기간이 뭐라고 돼 있어?",
        call("find_in_files", query="한빛카드 기간", file="RESUME", insert=False),
        FileHits(items=[FileHit(page=1, text="2022.03 ~ 2024.02")]),
        Reply(text="2022.03부터 2024.02까지예요."),
    )

    assert result.reply == "이력서 1쪽에 이렇게 적혀 있어요: '2022.03 ~ 2024.02'"
    assert (result.ops, result.question) == ([], None)


async def test_without_file_texts_the_applicant_is_asked_to_upload_again() -> None:
    chat = Chat()
    await chat.start()

    result = await chat.say("포트폴리오에서 장애 얘기 넣어 줘", call("find_in_files", query="장애", insert=True), DONE)

    assert result.reply == FILES_GONE_REPLY
    assert [item.agent for item in chat.llm.calls] == ["intake.assistant", "intake.assistant"]


async def test_personal_details_and_school_names_in_files_are_held_back() -> None:
    chat = file_chat()
    chat.texts = [
        FileText(type="RESUME", pages=[FilePage(number=1, text="29살 남자입니다. 한빛대학교 학사를 마쳤습니다.")])
    ]
    await chat.start()

    personal = await chat.say(
        "이력서 소개 넣어 줘",
        call("find_in_files", query="소개", insert=True),
        FileHits(items=[FileHit(page=1, text="29살 남자입니다.")]),
        DONE,
    )
    assert (personal.reply, personal.question) == (PERSONAL_REPLY, None)

    blind = file_chat(posting=POSTING.model_copy(update={"blind": True}))
    blind.texts = chat.texts
    await blind.start()
    school = await blind.say(
        "이력서 학력 넣어 줘",
        call("find_in_files", query="학력", insert=True),
        FileHits(items=[FileHit(page=1, text="한빛대학교 학사를 마쳤습니다.")]),
        DONE,
    )
    assert (school.reply, school.question) == (BLIND_REPLY, None)


async def test_long_files_are_read_up_to_a_limit() -> None:
    chat = Chat()
    chat.texts = [
        FileText(
            type="PORTFOLIO",
            pages=[FilePage(number=number, text=f"{number}쪽 " + "가" * 3000) for number in range(1, 11)],
        )
    ]
    await chat.start()

    def look(llm_call: LlmCall) -> FileHits:
        assert len(llm_call.user) < FILE_CHARS + 2000
        assert "포트폴리오 10쪽" not in llm_call.user
        return FileHits()

    result = await chat.say(
        "포트폴리오에서 장애 얘기 찾아 줘", call("find_in_files", query="장애", insert=True), look, DONE
    )

    assert result.reply.startswith(NOT_FOUND_REPLY)
    assert "앞 5쪽까지만" in result.reply


async def test_file_texts_stay_out_of_the_conversation_state() -> None:
    chat = file_chat()
    await chat.start()
    await chat.say(
        "포트폴리오에서 장애 해결한 부분 넣어 줘",
        call("find_in_files", query="장애 해결", insert=True),
        FileHits(items=[FileHit(page=3, text="장애 회고를 정리했습니다.")]),
        DONE,
    )

    state = await chat.sessions.graph.aget_state({"configurable": {"thread_id": chat.session}})

    assert "정산 배치 재작성" not in str(state.values)
    assert "2022.03 ~ 2024.02" not in str(state.values)


async def test_a_hit_with_the_real_page_number_is_still_found() -> None:
    chat = file_chat()
    await chat.start()

    found = await chat.say(
        "포트폴리오에서 커넥션 풀 장애 해결한 부분 정산 배치 개선에 넣어 줘",
        call("find_in_files", query="커넥션 풀 장애 해결", file="PORTFOLIO", card="c2", insert=True),
        # 목록 번호(2)가 아니라 실제 쪽 번호(4)를 냈다
        FileHits(items=[FileHit(page=4, text="커넥션 풀 고갈을 확인하고 타임아웃을 조정했습니다.")]),
        DONE,
    )

    assert found.question is not None and found.question.quote is not None
    assert found.question.quote.label == "포트폴리오 4쪽"


async def test_not_found_is_not_told_when_another_search_found_it() -> None:
    chat = file_chat()
    await chat.start()

    def first(llm_call: LlmCall) -> ToolCall:
        assert "되묻지 말고" in llm_call.user
        return call("find_in_files", query="한빛카드 재직 기간", file="RESUME", insert=False)

    result = await chat.say(
        "이력서에 한빛카드 재직 기간이 뭐라고 돼 있어?",
        call("find_in_files", query="재직", file="PORTFOLIO", insert=False),
        FileHits(),
        first,
        FileHits(items=[FileHit(page=1, text="2022.03 ~ 2024.02")]),
        DONE,
    )

    assert result.reply == "이력서 1쪽에 이렇게 적혀 있어요: '2022.03 ~ 2024.02'"


def test_the_file_tool_makes_the_model_say_whether_to_insert() -> None:
    from hiremate_ai.agents.intake.assistant import _model_tools

    (tool,) = [item for item in _model_tools(FakeLlm()) if item.name == "find_in_files"]

    schema = tool.tool_call_schema
    assert isinstance(schema, type) and issubclass(schema, BaseModel)
    assert "insert" in schema.model_json_schema()["required"]


async def test_a_plain_text_ending_after_tool_work_is_not_a_failure() -> None:
    chat = Chat()
    await chat.start()

    # 작은 모델이 Reply 대신 그냥 글로 끝냈다
    result = await chat.say(
        "포트폴리오에서 장애 얘기 찾아서 넣어 줘", call("find_in_files", query="장애", insert=True), []
    )

    assert result.reply == FILES_GONE_REPLY


async def test_a_plain_text_ending_in_conversation_is_answered_once_more() -> None:
    chat = Chat()
    await chat.start()

    result = await chat.say("이 지원서 언제 제출돼?", [], Reply(text="지원서 제출은 지원자가 직접 해요."))

    assert result.reply == "지원서 제출은 지원자가 직접 해요."
    assert [item.agent for item in chat.llm.calls] == ["intake.assistant", "intake.reply"]


async def test_leaving_one_out_is_worked_out_by_code() -> None:
    chat = Chat(slots=TYPO_SLOTS)
    await chat.start()
    await typos(chat, *THREE_TYPOS)

    result = await chat.say("마지막 거 빼고 다 고쳐 줘", EditsAnswer(kind="except", numbers=[3]))

    assert result.question is not None and [edit.id for edit in result.question.edits] == ["e3"]


async def test_own_words_change_only_the_named_edit() -> None:
    chat = Chat(slots=TYPO_SLOTS)
    await chat.start()
    await typos(chat, *THREE_TYPOS)

    result = await chat.say(
        "2번은 개발했어요로 고쳐 줘",
        EditsAnswer(kind="own", numbers=[1, 2, 3], changes=[EditChange(number=2, text="개발했어요")]),
    )

    assert result.ops == [IntakeOp(op="setLine", card="c1", line="l1", text="결제 써버를 개발했어요.")]


async def test_leaving_out_an_unknown_number_fixes_nothing() -> None:
    chat = Chat(slots=TYPO_SLOTS)
    await chat.start()
    await typos(chat, *THREE_TYPOS)

    result = await chat.say("9번 빼고 다", EditsAnswer(kind="except", numbers=[9]))

    assert (result.ops, result.reply) == ([], EDITS_HELP_REPLY)


async def test_the_edits_answer_knows_which_is_the_last() -> None:
    chat = Chat(slots=TYPO_SLOTS)
    await chat.start()
    await typos(chat, *THREE_TYPOS)

    def read(llm_call: LlmCall) -> EditsAnswer:
        assert "마지막은 3번이다" in llm_call.user
        return EditsAnswer(kind="only", numbers=[1, 2])

    result = await chat.say("마지막 거 빼고 다 고쳐 줘", read)

    assert result.question is not None and [edit.id for edit in result.question.edits] == ["e3"]


async def test_a_change_without_a_field_is_cleared_by_a_later_add_on_the_card() -> None:
    chat = Chat()
    await chat.start()

    result = await chat.say(
        "정산 배치 개선에 Redis 기술 추가해 줘",
        call("change", card="c2", skills="Redis"),
        call("add", card="c2", skills="Redis"),
        Reply(text="요청하신 내용을 수정했습니다."),
    )

    assert result.ops == [IntakeOp(op="addSkill", card="c2", skill="Redis")]
    assert result.reply == "추가했어요."


async def test_file_text_goes_in_only_through_the_file_question() -> None:
    chat = file_chat()
    await chat.start()

    def copy(llm_call: LlmCall) -> ToolCall:
        return call("add", card="c2", lines="커넥션 풀 고갈을 확인하고 타임아웃을 조정했습니다.")

    def told(llm_call: LlmCall) -> Reply:
        assert "find_in_files" in llm_call.user.split("[tool add]")[-1]
        return Reply(text="추가했습니다.")

    result = await chat.say(
        "포트폴리오에서 커넥션 풀 장애 해결한 부분 다시 보고 정산 배치 개선에 넣어 줘",
        call("find_in_files", query="커넥션 풀 장애 해결", insert=True),
        FileHits(items=[FileHit(page=4, text="커넥션 풀 고갈을 확인하고 타임아웃을 조정했습니다.")]),
        copy,
        told,
    )

    assert result.ops == []
    assert result.reply == "파일에서 1군데 찾았어요. 넣을 곳을 골라 주세요."


async def test_no_asking_back_after_a_file_question() -> None:
    chat = file_chat()
    await chat.start()

    result = await chat.say(
        "포트폴리오에서 장애 관련 내용 다 찾아서 넣어 줘",
        [call("find_in_files", query="장애", file="PORTFOLIO", insert=True), call("ask_back", missing="target")],
        FileHits(items=[FileHit(page=2, text="장애 회고를 정리했습니다.")]),
        DONE,
    )

    assert result.question is not None and result.question.quote is not None
    assert await chat.pick(3) == IntakeTurnResult(reply=OK_REPLY)


async def test_a_picked_line_gets_a_free_id_at_pick_time() -> None:
    chat = file_chat()
    await chat.start()
    await chat.say(
        "포트폴리오에서 장애 회고 넣어 줘",
        call("find_in_files", query="장애 회고", insert=True),
        FileHits(items=[FileHit(page=3, text="장애 회고를 정리했습니다.")]),
        DONE,
    )
    # 그사이 지원자가 화면에서 같은 ID의 줄을 만들었다
    chat.slots = apply_ops(
        chat.slots, [], [IntakeOp(op="addLine", card="c1", line="l4", text="직접 쓴 줄")], FORM
    ).slots

    put = await chat.pick(2)

    assert put.ops == [IntakeOp(op="addLine", card="c2", line="l5", text="장애 회고를 정리했습니다.")]
    assert put.reply == "넣었어요."


async def test_a_pick_that_puts_nothing_in_says_so() -> None:
    chat = Chat()
    await chat.start()
    await chat.say("정산 배치 개선 지워 줘", call("remove", card="c2"), DONE)
    chat.slots = chat.slots.model_copy(update={"projects": []})

    result = await chat.pick(1)

    assert (result.ops, result.reply) == ([], NOT_APPLIED_REPLY)


def test_the_file_search_prompt_asks_for_the_line_that_answers() -> None:
    from hiremate_ai.agents.intake import files

    assert "답하는 줄" in files._SYSTEM


async def test_an_answer_from_a_file_shows_the_next_line_too() -> None:
    chat = file_chat()
    await chat.start()

    result = await chat.say(
        "이력서에 한빛카드 재직 기간이 뭐라고 돼 있어?",
        call("find_in_files", query="한빛카드 재직 기간", file="RESUME", insert=False),
        # 제목 줄을 골랐다
        FileHits(items=[FileHit(page=1, text="한빛카드 백엔드 개발자")]),
        DONE,
    )

    assert result.reply == "이력서 1쪽에 이렇게 적혀 있어요: '한빛카드 백엔드 개발자 2022.03 ~ 2024.02'"
