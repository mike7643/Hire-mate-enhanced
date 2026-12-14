from typing import Any
from uuid import uuid4

from hiremate_ai.agents.intake.graph import (
    DONE_REPLY,
    TURN_LIMIT_REPLY,
    UNCLEAR_REPLY,
    WRONG_NUMBER_REPLY,
    IntakeSessions,
    Interpretation,
)
from hiremate_ai.agents.intake.handlers import PERSONAL_REPLY, Draft, Plan, PlanCard, PlanChange
from hiremate_ai.agents.intake.slots import apply_ops
from hiremate_ai.agents.intake.types import (
    CompanyQuestion,
    Doubt,
    DoubtOption,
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
    Quote,
    ReadDocument,
)
from hiremate_ai.llm.fake import FakeLlm, FakeResponse

FORM = FormSpec(
    sections=[
        FormSection(kind="CAREER", enabled=True, required=True, skills=False),
        FormSection(kind="PROJECT", enabled=True, required=False, skills=True),
        FormSection(kind="ACTIVITY", enabled=True, required=False, skills=False),
        FormSection(kind="CERTIFICATE", enabled=True, required=False, skills=False),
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


class Chat:
    """한 세션의 화면. 받은 변경을 칸에 적용해 다음 턴에 보낸다."""

    def __init__(self, sessions: IntakeSessions | None = None, slots: IntakeSlots = SLOTS) -> None:
        self.sessions = sessions or IntakeSessions()
        self.session = str(uuid4())
        self.slots = slots
        self.answers: list[IntakeAnswer] = []
        self.statuses: list[str] = []

    async def send(self, input: IntakeInput, *responses: FakeResponse) -> IntakeTurnResult:
        llm = FakeLlm(*responses)
        request = IntakeTurnRequest(
            session=self.session, posting=POSTING, slots=self.slots, answers=self.answers, input=input
        )
        result = await self.sessions.turn(llm, request, self.statuses.append)
        applied = apply_ops(self.slots, self.answers, result.ops, FORM)
        assert applied.ops == result.ops, "화면에 적용할 수 없는 변경을 냈다"
        self.slots, self.answers = applied.slots, applied.answers
        assert not llm._responses, "쓰지 않은 모델 응답이 남았다"
        return result

    async def start(self, *doubts: Doubt, documents: list[ReadDocument] | None = None) -> IntakeTurnResult:
        return await self.send(IntakeInput(kind="START", doubts=list(doubts), documents=documents))

    async def pick(self, *choices: int) -> IntakeTurnResult:
        return await self.send(IntakeInput(kind="PICK", choices=list(choices)))

    async def say(self, text: str, *responses: FakeResponse) -> IntakeTurnResult:
        return await self.send(IntakeInput(kind="MESSAGE", text=text), *responses)


def reply(text: str) -> Plan:
    return Plan(kind="reply", reply=text)


async def test_start_reports_the_files_and_asks_the_first_doubt() -> None:
    result = await Chat().start(OWNER, MISSING, documents=DOCUMENTS)

    assert result.reply == (
        "이력서 2쪽과 포트폴리오 8쪽을 읽고 왼쪽처럼 정리했어요. 읽기 애매한 곳이 2군데 있어서 하나씩 여쭤볼게요."
    )
    assert result.question is not None
    assert (result.question.id, result.question.index, result.question.total) == ("d1", 1, 2)
    assert result.question.options == ["맞아요", "지워 주세요"]
    assert result.question.quote == OWNER.quote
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
        Plan(kind="edit", changes=[PlanChange(find="백엔드 개발자", value="서버 개발자")]),
    )

    assert result.ops == [IntakeOp(op="set", card="c1", field="role", value="서버 개발자")]
    assert result.reply == "고쳤어요."
    assert result.question is not None and result.question.id == "d1"
    assert result.resolved == []


async def test_an_edit_target_in_many_places_is_asked_back() -> None:
    chat = Chat()
    await chat.start()

    result = await chat.say(
        "Kafka를 RabbitMQ로 바꿔 줘", Plan(kind="edit", changes=[PlanChange(find="Kafka", value="RabbitMQ")])
    )

    assert result.ops == []
    assert result.question is not None
    assert result.question.text == "'Kafka' 글이 여러 곳에 있어요. 어디를 바꿀까요?"
    assert result.question.options[-1] == "모두 바꿔 주세요"
    assert (result.question.index, result.question.total) == (0, 0)

    picked = await chat.pick(1)
    assert picked.ops == [IntakeOp(op="setLine", card="c1", line="l2", text="정산 배치를 RabbitMQ로 바꿨습니다.")]
    assert picked.question is None


async def test_values_the_applicant_did_not_write_are_not_used() -> None:
    chat = Chat()
    await chat.start()

    result = await chat.say(
        "직무 바꿔 줘", Plan(kind="edit", changes=[PlanChange(card="c1", field="role", value="플랫폼 엔지니어")])
    )

    assert result.ops == []
    assert result.reply == "어느 칸을 바꿀지 찾지 못했어요. 바꿀 곳을 눌러서 직접 고쳐 주세요."


async def test_fill_adds_a_chat_card_with_facts_from_the_message() -> None:
    chat = Chat()
    await chat.start()
    message = "2019년 3월부터 2021년 2월까지 다온커머스에서 주문 API를 만들었고 처리량을 3배로 늘렸어요"

    result = await chat.say(
        message,
        Plan(
            kind="fill",
            cards=[
                PlanCard(
                    section="CAREER",
                    name="다온커머스",
                    label="백엔드 개발자",
                    period="2019년 3월부터 2021년 2월까지",
                    lines=["주문 API 개발", "처리량 3배 증가", "응답 시간 50% 단축"],
                )
            ],
        ),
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
        Plan(
            kind="fill",
            cards=[
                PlanCard(
                    section="ACTIVITY",
                    name="가상 백엔드 과정",
                    label="가상 교육원",
                    period="2025년 1월부터 2025년 6월까지",
                    lines=["주문 API를 만들었어요"],
                )
            ],
        ),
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


async def test_text_that_fits_no_slot_asks_where_to_put_it() -> None:
    chat = Chat()
    await chat.start()

    result = await chat.say("밤새 장애를 같이 막은 동료들이 기억에 남아요", Plan(kind="fill", nowhere=True))

    assert result.question is not None
    assert result.question.options == ["한빛카드 경력의 한 일로", "정산 배치 개선 프로젝트의 한 일로", "넣지 않을게요"]
    skipped = await chat.pick(3)
    assert skipped.ops == []
    assert skipped.reply == "알겠어요."


async def test_personal_details_do_not_go_into_the_form() -> None:
    chat = Chat()
    await chat.start()

    result = await chat.say(
        "저는 30살이고 한빛카드 직무는 서버 개발자예요",
        Plan(kind="edit", changes=[PlanChange(card="c1", field="role", value="30살")]),
    )

    assert result.ops == []
    assert result.reply == PERSONAL_REPLY


async def test_removing_a_whole_card_is_confirmed() -> None:
    chat = Chat()
    await chat.start()

    asked = await chat.say("정산 배치 개선은 빼 줘", Plan(kind="remove", card="c2"))
    assert asked.ops == []
    assert asked.question is not None and asked.question.text == "정산 배치 개선 프로젝트를 지울까요?"

    removed = await chat.pick(1)
    assert removed.ops == [IntakeOp(op="removeCard", card="c2")]
    assert chat.slots.projects == []


async def test_a_draft_with_facts_not_in_the_form_is_rewritten_once() -> None:
    chat = Chat()
    await chat.start()

    def first(call: Any) -> Draft:
        assert "820ms" in call.user
        return Draft(text="결제 지연을 99% 줄인 경험으로 지원합니다.")

    result = await chat.say(
        "지원 동기 초안 써 줘",
        Plan(kind="draft", question="Q1"),
        first,
        Draft(text="결제 API 응답 시간을 820ms에서 490ms로 줄인 경험을 다온페이에서 이어 가고 싶습니다."),
    )

    assert result.ops == [
        IntakeOp(
            op="setAnswer",
            question_id="motive",
            text="결제 API 응답 시간을 820ms에서 490ms로 줄인 경험을 다온페이에서 이어 가고 싶습니다.",
        )
    ]
    assert chat.statuses == ["요청을 살펴보고 있어요", "답 초안을 쓰고 있어요"]


async def test_a_draft_that_keeps_inventing_facts_is_not_written() -> None:
    chat = Chat()
    await chat.start()

    result = await chat.say(
        "지원 동기 써 줘",
        Plan(kind="draft"),
        Draft(text="99% 줄였습니다."),
        Draft(text="AWS로 옮겼습니다."),
    )

    assert result.ops == []
    assert result.reply.startswith("지원서와 말씀하신 내용에 없는 사실이 들어가서")


async def test_reply_mentions_empty_required_sections() -> None:
    chat = Chat(slots=IntakeSlots())
    await chat.start()

    result = await chat.say("뭘 더 채우면 돼?", reply("경력부터 채워 주세요."))

    assert result.reply == "경력부터 채워 주세요. 아직 비어 있는 필수 칸: 경력"


async def test_unknown_session_is_reported_lost() -> None:
    chat = Chat()

    result = await chat.say("안녕")

    assert result.session_lost


async def test_turns_per_session_are_limited() -> None:
    chat = Chat(IntakeSessions(max_turns=2))
    await chat.start()
    await chat.say("안녕", reply("네."))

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
