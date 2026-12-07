"""확인 대화 그래프: entry → ask ⇄ request.

ask는 남은 확인할 점(Doubt)을 하나씩 interrupt로 묻는다. 번호를 고르면 그 선택지의 변경을 그대로 내고, 글로 답하면
모델 한 번으로 그 질문의 답인지 해석한다. 답이 아니면 request로 처리한 뒤 같은 질문을 다시 묻는다.
interrupt 상태(남은 질문, 질문 수, 최근 대화)는 ai 서버 프로세스 메모리(InMemorySaver)에만 둔다.
칸 값과 회사 문항 답은 턴마다 화면이 보내고, 실행 context로만 다룬다(체크포인트에 넣지 않는다).
"""

import asyncio
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from langgraph.types import Command, interrupt
from pydantic import BaseModel, Field

from hiremate_ai.agents.intake.dates import parse_month
from hiremate_ai.agents.intake.handlers import FAILED_REPLY, Outcome, Request, handle
from hiremate_ai.agents.intake.slots import apply_ops, contains
from hiremate_ai.agents.intake.types import (
    FILE_LABELS,
    Doubt,
    IntakeAnswer,
    IntakeInput,
    IntakeOp,
    IntakePosting,
    IntakeQuestion,
    IntakeSlots,
    IntakeTurnRequest,
    IntakeTurnResult,
)
from hiremate_ai.llm.chat import ModelCallBudget, new_model_call_budget, using_model_call_budget
from hiremate_ai.llm.client import StructuredLlmClient
from hiremate_ai.llm.prompt import UNTRUSTED_RULE, data_block

logger = logging.getLogger(__name__)

MODEL_CALLS = 6
"""턴 하나의 모델 호출 예산 (계획, 답 해석, 초안과 다시 쓰기)."""
MAX_TURNS = 60
IDLE_SECONDS = 3 * 60 * 60
MAX_SESSIONS = 1000
HISTORY = 12

TURN_LIMIT_REPLY = "더 이상 요청을 받을 수 없어요. 왼쪽에서 직접 고쳐 주세요."
WRONG_NUMBER_REPLY = "그 번호는 없어요. 다시 골라 주세요."
UNCLEAR_REPLY = "답을 알아듣지 못했어요. 번호를 고르거나 날짜를 2023.05처럼 적어 주세요."
NO_QUESTION_REPLY = "지금은 고를 질문이 없어요. 바꿀 내용을 적어 주세요."
DONE_REPLY = "여쭤볼 것은 다 여쭤봤어요. 더 고칠 곳은 눌러서 바로 고치거나 여기에 적어 주세요."
ANSWER_STATUS = "답을 확인하고 있어요"

_NUMBERS = re.compile(r"^\s*(\d{1,2})(?:\s*(?:,|\s)\s*(\d{1,2}))*\s*번?\s*$")


@dataclass
class TurnContext:
    """턴 하나 동안의 값. 저장하지 않는다."""

    llm: StructuredLlmClient
    posting: IntakePosting
    slots: IntakeSlots
    answers: list[IntakeAnswer]
    input: IntakeInput
    budget: ModelCallBudget
    status: Callable[[str], None]
    replies: list[str] = field(default_factory=list)
    ops: list[IntakeOp] = field(default_factory=list)
    resolved: list[str] = field(default_factory=list)

    def apply(self, ops: list[IntakeOp]) -> list[IntakeOp]:
        applied = apply_ops(self.slots, self.answers, ops, self.posting.form)
        self.slots, self.answers = applied.slots, applied.answers
        self.ops += applied.ops
        return applied.ops


class IntakeState(TypedDict, total=False):
    doubts: list[dict[str, Any]]
    total: int
    asked: int
    history: list[dict[str, str]]
    message: str | None


class Interpretation(BaseModel):
    answer: bool = Field(description="지원자 글이 이 질문에 대한 답이면 true")
    option: int | None = Field(default=None, description="고른 선택지 번호 (1부터)")
    date: str | None = Field(default=None, description="답에 적힌 날짜. 지원자 글 그대로")


_INTERPRET_SYSTEM = f"""너는 지원서 확인 질문에 지원자가 글로 한 답을 해석한다.
지원자 글이 질문의 답이면 answer를 true로 하고, 선택지 가운데 하나를 뜻하면 그 번호를, 날짜를 말했으면 날짜 글을 적는다.
질문과 상관없는 요청이나 다른 이야기면 answer를 false로 한다.

{UNTRUSTED_RULE}"""


def intro(context: TurnContext, count: int) -> str:
    """START 첫 답. 읽은 파일과 물어볼 점 수를 알린다."""
    read = [document for document in context.input.documents or [] if document.read]
    if read:
        files = "과 ".join(f"{FILE_LABELS[document.type]} {document.pages}쪽" for document in read)
        follow = (
            f"읽기 애매한 곳이 {count}군데 있어서 하나씩 여쭤볼게요."
            if count
            else "왼쪽 내용은 눌러서 바로 고치거나 여기에 적어 주세요."
        )
        return f"{files}을 읽고 왼쪽처럼 정리했어요. {follow}"
    form = context.posting.form
    if form.enabled("CAREER"):
        text = "지원서를 같이 채워 볼게요. 다닌 회사부터 알려 주세요. 회사, 직무, 기간, 한 일이면 충분해요."
        return text + (" 경력이 없으면 프로젝트부터 얘기해도 돼요." if form.enabled("PROJECT") else "")
    if form.enabled("PROJECT"):
        return "지원서를 같이 채워 볼게요. 해 본 프로젝트부터 알려 주세요. 이름, 기간, 맡은 일이면 충분해요."
    return "지원서를 같이 채워 볼게요. 채울 내용을 알려 주세요."


def question_of(doubt: Doubt, asked: int, total: int) -> IntakeQuestion:
    """화면의 질문 카드. 대화 중 되묻기(CHOICE)는 번호(index, total)를 붙이지 않는다."""
    choice = doubt.kind == "CHOICE"
    return IntakeQuestion(
        id=doubt.id,
        text=doubt.text,
        quote=doubt.quote,
        options=[option.label for option in doubt.options],
        free=doubt.free is not None,
        multiple=doubt.multiple,
        targets=doubt.targets,
        index=0 if choice else asked + 1,
        total=0 if choice else total,
    )


def _entry(state: IntakeState, runtime: Runtime[TurnContext]) -> Command[Literal["ask", "request", "__end__"]]:
    context = runtime.context
    if context.input.kind == "START":
        doubts = [doubt.model_dump(mode="json", by_alias=True) for doubt in context.input.doubts or []]
        context.replies.append(intro(context, len(doubts)))
        return Command(
            goto="ask", update={"doubts": doubts, "total": len(doubts), "asked": 0, "history": [], "message": None}
        )
    if context.input.kind == "MESSAGE":
        return Command(goto="request", update={"message": context.input.text or ""})
    context.replies.append(NO_QUESTION_REPLY)
    return Command(goto="__end__")


async def _ask(state: IntakeState, runtime: Runtime[TurnContext]) -> Command[Literal["ask", "request", "__end__"]]:
    context = runtime.context
    doubts = state.get("doubts") or []
    if not doubts:
        return Command(goto="__end__")
    doubt = Doubt.model_validate(doubts[0])
    rest = doubts[1:]
    asked = state.get("asked", 0)
    question = question_of(doubt, asked, state.get("total", 0))
    # 여기까지는 다시 실행해도 같은 값이다. interrupt 뒤부터가 지원자 답을 처리하는 부분이다
    answer = IntakeInput.model_validate(interrupt(question.model_dump(mode="json", by_alias=True)))
    numbers = answer.choices if answer.kind == "PICK" else _numbers(answer.text or "")
    if numbers is not None:
        if (
            not numbers
            or any(not 1 <= number <= len(doubt.options) for number in numbers)
            or (len(set(numbers)) > 1 and not doubt.multiple)
        ):
            context.replies.append(WRONG_NUMBER_REPLY)
            return Command(goto="ask")
        picked = [op for number in sorted(set(numbers)) for op in doubt.options[number - 1].ops]
        context.apply(picked)
        return _resolve(context, doubt, rest, asked, choice_reply="고쳤어요." if picked else "알겠어요.")
    text = (answer.text or "").strip()
    if doubt.kind == "CHOICE":
        # 고르지 않고 다른 말을 했다: 되묻기를 접고 그 말을 처리한다
        return Command(goto="request", update={"doubts": rest, "message": text})
    try:
        answered = await _interpret(context, doubt, text)
    except Exception as error:
        logger.warning("확인 질문 답을 해석하지 못했다 reason=%s", type(error).__name__)
        context.replies.append(UNCLEAR_REPLY)
        return Command(goto="ask")
    if answered is None:
        return Command(goto="request", update={"message": text})
    ops = answered
    if ops and not context.apply(ops):
        context.replies.append(UNCLEAR_REPLY)
        return Command(goto="ask")
    return _resolve(context, doubt, rest, asked, choice_reply="")


def _resolve(
    context: TurnContext, doubt: Doubt, rest: list[dict[str, Any]], asked: int, *, choice_reply: str
) -> Command[Literal["ask", "request", "__end__"]]:
    if doubt.kind == "CHOICE":
        context.replies.append(choice_reply)
        return Command(goto="ask", update={"doubts": rest})
    context.resolved.append(doubt.id)
    if not any(item.get("kind") != "CHOICE" for item in rest):
        context.replies.append(DONE_REPLY)
    return Command(goto="ask", update={"doubts": rest, "asked": asked + 1})


def _numbers(text: str) -> list[int] | None:
    """번호만 적은 글(예: 2, 1, 3번)이면 그 번호들. 날짜 같은 큰 수는 번호로 보지 않는다."""
    if not _NUMBERS.match(text):
        return None
    return [int(number) for number in re.findall(r"\d{1,2}", text)]


async def _interpret(context: TurnContext, doubt: Doubt, text: str) -> list[IntakeOp] | None:
    """글 답을 변경으로. 질문의 답이 아니면 None이고, 답인데 쓸 값이 없으면 ValueError다."""
    free = doubt.free
    if free is not None and len(text) <= 20:
        month = parse_month(text)
        if month is not None and month.value is not None:
            return [IntakeOp(op="set", card=free.card, field=free.field, value=month.value)]
    context.status(ANSWER_STATUS)
    options = "\n".join(f"{number}. {option.label}" for number, option in enumerate(doubt.options, 1))
    parts = [f"질문: {doubt.text}"]
    if doubt.quote is not None:
        parts.append(data_block("document", doubt.quote.text, label=doubt.quote.label))
    parts.append("선택지:\n" + (options or "(없음)"))
    if free is not None:
        parts.append("날짜로도 답할 수 있다.")
    parts.append(f"지원자 글:\n{text}")
    with using_model_call_budget(context.budget):
        result = await context.llm.structured(
            Interpretation, agent="intake.answer", system=_INTERPRET_SYSTEM, user="\n\n".join(parts)
        )
    if not result.answer:
        return None
    if result.option is not None and 1 <= result.option <= len(doubt.options):
        return list(doubt.options[result.option - 1].ops)
    date = " ".join((result.date or "").split())
    month = parse_month(date) if free is not None and date and contains(text, date) else None
    if free is not None and month is not None and month.value is not None:
        return [IntakeOp(op="set", card=free.card, field=free.field, value=month.value)]
    raise ValueError("답에서 쓸 값을 찾지 못했다")


async def _request(state: IntakeState, runtime: Runtime[TurnContext]) -> Command[Literal["ask"]]:
    context = runtime.context
    message = state.get("message") or ""
    history = list(state.get("history") or [])
    request = Request(
        llm=context.llm,
        posting=context.posting,
        slots=context.slots,
        answers=context.answers,
        message=message,
        history=history,
        status=context.status,
    )
    try:
        with using_model_call_budget(context.budget):
            outcome = await handle(request)
    except Exception as error:
        logger.warning("지원서 확인 요청을 처리하지 못했다 reason=%s", type(error).__name__)
        outcome = Outcome(FAILED_REPLY)
    context.slots, context.answers = request.slots, request.answers
    context.ops += outcome.ops
    if outcome.reply:
        context.replies.append(outcome.reply)
    doubts = list(state.get("doubts") or [])
    if outcome.choice is not None:
        choice = outcome.choice.model_copy(update={"id": f"x{len(history) // 2 + 1}"})
        doubts.insert(0, choice.model_dump(mode="json", by_alias=True))
    history.append({"role": "applicant", "text": message})
    if outcome.reply:
        history.append({"role": "assistant", "text": outcome.reply})
    return Command(goto="ask", update={"doubts": doubts, "message": None, "history": history[-HISTORY:]})


def build_graph(checkpointer: InMemorySaver) -> CompiledStateGraph[IntakeState, TurnContext, IntakeState, IntakeState]:
    graph = StateGraph(IntakeState, context_schema=TurnContext)
    graph.add_node("entry", _entry)
    graph.add_node("ask", _ask)
    graph.add_node("request", _request)
    graph.add_edge(START, "entry")
    return graph.compile(checkpointer=checkpointer)


async def run_turn(
    graph: CompiledStateGraph[IntakeState, TurnContext, IntakeState, IntakeState],
    llm: StructuredLlmClient,
    request: IntakeTurnRequest,
    status: Callable[[str], None],
) -> IntakeTurnResult:
    """대화 한 번. 남은 질문이 있으면 지원자 답으로 이어 가고, 없으면 새로 실행한다."""
    context = TurnContext(
        llm=llm,
        posting=request.posting,
        slots=request.slots,
        answers=request.answers,
        input=request.input,
        budget=new_model_call_budget(MODEL_CALLS),
        status=status,
    )
    config: RunnableConfig = {"configurable": {"thread_id": request.session}}
    snapshot = await graph.aget_state(config)
    waiting = any(task.interrupts for task in snapshot.tasks)
    value: Any = (
        Command(resume=request.input.model_dump(mode="json", by_alias=True))
        if waiting and request.input.kind != "START"
        else {}
    )
    result = await graph.ainvoke(value, config, context=context)
    interrupts = result.get("__interrupt__") or []
    question = IntakeQuestion.model_validate(interrupts[0].value) if interrupts else None
    doubts = result.get("doubts") or []
    return IntakeTurnResult(
        reply="\n".join(reply for reply in context.replies if reply),
        ops=context.ops,
        question=question,
        remaining=sum(1 for doubt in doubts if doubt.get("kind") != "CHOICE"),
        resolved=context.resolved,
    )


class IntakeSessions:
    """확인 대화 세션들. 쓰지 않은 지 오래된 세션은 지우고, 세션 수와 세션당 턴 수에 상한을 둔다."""

    def __init__(
        self,
        *,
        idle_seconds: float = IDLE_SECONDS,
        max_sessions: int = MAX_SESSIONS,
        max_turns: int = MAX_TURNS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._saver = InMemorySaver()
        self.graph = build_graph(self._saver)
        self._idle = idle_seconds
        self._max_sessions = max_sessions
        self._max_turns = max_turns
        self._clock = clock
        self._used: dict[str, float] = {}
        self._turns: dict[str, int] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def turn(
        self, llm: StructuredLlmClient, request: IntakeTurnRequest, status: Callable[[str], None]
    ) -> IntakeTurnResult:
        session = request.session
        await self._sweep(keep=session)
        lock = self._locks.setdefault(session, asyncio.Lock())
        async with lock:
            if request.input.kind != "START" and session not in self._used:
                return IntakeTurnResult(reply="", session_lost=True)
            turns = self._turns.get(session, 0)
            self._used[session] = self._clock()
            if turns >= self._max_turns:
                return IntakeTurnResult(reply=TURN_LIMIT_REPLY)
            self._turns[session] = turns + 1
            if request.input.kind == "START":
                await self._saver.adelete_thread(session)
            return await run_turn(self.graph, llm, request, status)

    async def _sweep(self, *, keep: str) -> None:
        now = self._clock()
        idle = [session for session, used in self._used.items() if now - used > self._idle]
        over = len(self._used) - len(idle) - self._max_sessions + (0 if keep in self._used else 1)
        if over > 0:
            oldest = sorted((used, session) for session, used in self._used.items() if session not in idle)
            idle += [session for _, session in oldest if session != keep][:over]
        for session in idle:
            lock = self._locks.get(session)
            if lock is not None and lock.locked():
                continue
            await self._saver.adelete_thread(session)
            self._used.pop(session, None)
            self._turns.pop(session, None)
            self._locks.pop(session, None)
