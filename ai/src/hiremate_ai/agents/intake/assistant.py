"""확인 대화의 좁은 ReAct 루프: 지원자 글 하나의 부탁을 도구로 처리한다.

LlmClient.tool_agent로 만든다. 도구는 칸을 바로 바꾸지 않고 턴의 칸 사본(Sheet)에 코드로 확인한 변경을 쌓거나,
지원자에게 물을 질문(수정안 카드, 되묻기, 고르기)을 쌓는다. 실제 반영은 턴의 답으로 받은 변경을 지원자 화면이 한다.
루프 안에서는 interrupt를 쓰지 않는다. 쌓인 질문은 루프가 끝난 뒤 그래프의 ask가 묻는다.
모델의 마지막 답은 짧은 말이고, 바꾼 사실은 코드가 쌓인 변경으로 알린다.
루프가 중간에 실패해도 이미 확인한 변경은 남긴다.
"""

import logging
import re
from typing import Annotated

from langchain.tools import ToolRuntime, tool
from langchain_core.tools import BaseTool
from pydantic import BaseModel, BeforeValidator, Field

from hiremate_ai.agents.guardrails import personal_fact
from hiremate_ai.agents.intake import handlers
from hiremate_ai.agents.intake.edits import find_typos as typo_check
from hiremate_ai.agents.intake.edits import fix
from hiremate_ai.agents.intake.files import FILES_FAILED_REPLY, FILES_GONE_REPLY, NOT_FOUND_REPLY, search
from hiremate_ai.agents.intake.handlers import (
    ASKS,
    FAILED_REPLY,
    ChangeField,
    Missing,
    Work,
    allowed,
    blocked,
    place_passages,
    summary,
)
from hiremate_ai.agents.intake.slots import SECTION_KEYS
from hiremate_ai.agents.intake.types import SECTION_LABELS, FileType, Option, SectionKind, Waiting
from hiremate_ai.agents.intake.undo import MAX_UNDO
from hiremate_ai.agents.intake.undo import undo as undo_changes
from hiremate_ai.llm.chat import LlmFailureReason, LlmOutputError
from hiremate_ai.llm.client import LlmClient, StructuredLlmClient
from hiremate_ai.llm.prompt import data_block

logger = logging.getLogger(__name__)

LOOP_CALLS = 5
"""루프의 모델 호출 상한. 부탁을 한꺼번에 부르는 한 번, 실패한 것을 고쳐 부르는 두 번, 반복한 호출을 되돌려 받는
한 번(공통 미들웨어가 그때 도구를 뺀다), 마지막 답 한 번이다."""
ASSIST_STATUS = "요청을 살펴보고 있어요"
REST_FAILED_REPLY = "나머지 요청은 처리하지 못했어요. 다시 말씀해 주시거나 왼쪽에서 직접 고쳐 주세요."
HELP_REPLY = "왼쪽 내용은 눌러서 바로 고치거나 여기에 적어 주세요."
EDITS_TEXT = "오타와 띄어쓰기 수정안이에요. 고칠 것을 골라 주세요."
NO_TYPOS_REPLY = "오타나 띄어쓰기에서 고칠 곳을 찾지 못했어요."
TYPOS_FAILED_REPLY = "오타를 확인하지 못했어요. 잠시 뒤 다시 말씀해 주세요."
UNSURE_TYPOS_REPLY = "고칠 곳이 있어 보였지만 확실하지 않아 수정안을 내지 않았어요. 고칠 곳을 짚어 주시면 고칠게요."
MORE_TYPOS_REPLY = "더 있을 수 있어요. 고친 뒤 다시 확인해 달라고 해 주세요."
NO_UNDO_REPLY = "되돌릴 변경이 없어요."
UNDONE_PREFIX = "하지 못한 부탁이 있어요: "
UNDONE_SUFFIX = "다시 말씀해 주시거나 왼쪽에서 직접 고쳐 주세요."

# 모델이 하지 않은 변경을 했다고 쓴 답을 가린다
_CLAIM = re.compile(r"고쳤|바꿨|바꾸었|추가했|넣었|지웠|옮겼|되돌렸|채웠|작성했|수정했|반영했|적용했|삭제했|썼어")


def _one_or_many(value: object) -> object:
    """목록 인자에 글 하나가 오면 목록으로 받는다. 작은 모델이 자주 그렇게 쓴다."""
    return [value] if isinstance(value, str) else value


def _names(value: object) -> object:
    """기술 이름 목록. 글 하나면 쉼표로 나눈다."""
    if isinstance(value, str):
        return [name.strip() for name in value.split(",") if name.strip()]
    return value


Texts = Annotated[list[str] | None, BeforeValidator(_one_or_many)]
Names = Annotated[list[str] | None, BeforeValidator(_names)]


class Reply(BaseModel):
    text: str = Field(description="지원자에게 할 짧은 말. 두 문장 안")


@tool
async def change(
    runtime: ToolRuntime[Work],
    find: Annotated[str, Field(description="바꿀 글. 지원서에 적힌 그대로")] = "",
    value: Annotated[str, Field(description="새 값. 지원자 글에 적힌 그대로")] = "",
    card: Annotated[str, Field(description="카드 번호 (c1처럼)")] = "",
    field: ChangeField | None = None,
) -> str:
    """지원서에 있는 값을 고친다.

    글을 바꾸면 find와 value를 쓴다. 카드의 칸을 채우거나 바꾸면 card, field, value를 쓴다.
    field: name 이름, role 직무, where 소속, major 전공, degree 학위,
    score 어학 점수나 등급, start 시작이나 취득 시기, end 끝, current 지금 하는 중,
    skill 기술 더하기, line 한 일 더하기.
    """
    return handlers.change(runtime.context, find=find, value=value, card=card, field=field)


@tool
async def add(
    runtime: ToolRuntime[Work],
    section: SectionKind | None = None,
    name: Annotated[str, Field(description="회사, 프로젝트, 학교, 과정이나 활동, 수상, 자격, 어학 시험 이름")] = "",
    label: Annotated[str, Field(description="경력은 직무, 프로젝트는 소속, 학력은 전공, 활동과 수상은 기관")] = "",
    score: Annotated[str, Field(description="어학 시험의 점수나 등급")] = "",
    degree: Annotated[str, Field(description="학력의 학위나 과정")] = "",
    period: Annotated[str, Field(description="기간이나 취득 시기. 지원자 글 그대로")] = "",
    lines: Annotated[Texts, Field(description="한 일. 지원자 글의 사실만 짧은 문장으로")] = None,
    skills: Annotated[Names, Field(description="쓴 기술 이름")] = None,
    card: Annotated[str, Field(description="한 일이나 기술을 더할 카드 번호 (c1처럼)")] = "",
) -> str:
    """지원서에 없는 내용을 지원자 글로 넣는다.

    새 카드는 section과 name을 쓴다. 이미 있는 카드에 한 일이나 기술을 더하면 card와 lines, skills를 쓴다.
    어느 칸에도 맞지 않으면 lines만 쓴다. 어디에 넣을지는 코드가 지원자에게 묻는다.
    """
    return handlers.add(
        runtime.context,
        section=section,
        name=name,
        label=label,
        score=score,
        degree=degree,
        period=period,
        lines=lines or [],
        skills=skills or [],
        card=card,
    )


@tool
async def move_lines(
    runtime: ToolRuntime[Work],
    lines: Annotated[Texts, Field(description="옮길 줄 번호 (l1처럼)")],
    to: Annotated[str, Field(description="옮길 카드 번호 (c1처럼)")],
) -> str:
    """한 일 줄을 다른 카드로 옮긴다."""
    return handlers.move_lines(runtime.context, lines=lines or [], to=to)


@tool
async def remove(
    runtime: ToolRuntime[Work],
    card: Annotated[str, Field(description="통째로 지울 카드 번호 (c1처럼)")] = "",
    lines: Annotated[Texts, Field(description="지울 줄 번호 (l1처럼)")] = None,
) -> str:
    """줄이나 카드를 지운다. 카드를 통째로 지우는 것은 코드가 지원자에게 한 번 더 묻는다."""
    return handlers.remove(runtime.context, card=card, lines=lines or [])


@tool
async def ask_back(
    runtime: ToolRuntime[Work],
    missing: Missing,
    card: Annotated[str, Field(description="대상 카드를 알면 그 번호 (c1처럼)")] = "",
) -> str:
    """부탁을 이해하지 못했을 때 지원자에게 되묻는다. 질문과 버튼은 코드가 만든다.

    missing: target 어디를 바꿀지 모름, value 넣을 값이 없음, period 기간을 모름, problem 무엇을 원하는지 모름.
    """
    return handlers.ask_back(runtime.context, missing=missing, card=card)


@tool
async def undo(
    runtime: ToolRuntime[Work], count: Annotated[int, Field(description="되돌릴 횟수. 한 번이면 1")] = 1
) -> str:
    """앞서 바꾼 것을 되돌린다."""
    work = runtime.context
    done = undo_changes(work.sheet, work.changes, min(max(count, 1), MAX_UNDO))
    if not done.turns:
        work.note(NO_UNDO_REPLY)
        return "되돌릴 변경이 없다."
    work.note("되돌렸어요." + (" 그사이 직접 고친 곳은 그대로 뒀어요." if done.kept else ""))
    return f"{done.turns}번 되돌렸다."


def _model_tools(llm: StructuredLlmClient) -> list[BaseTool]:
    """모델을 한 번 더 부르는 도구. 모델 연결은 실행 context가 아니라 여기에 담는다."""

    @tool
    async def write_answer(
        runtime: ToolRuntime[Work], question: Annotated[str, Field(description="회사 문항 번호 (Q1처럼)")] = ""
    ) -> str:
        """회사 문항의 답 초안을 쓴다."""
        work = runtime.context
        try:
            return await handlers.write_answer(work, llm, question=question)
        except Exception as error:
            logger.warning("답 초안을 쓰지 못했다 reason=%s", type(error).__name__)
            work.note("답 초안을 쓰지 못했어요. 잠시 뒤 다시 말씀해 주세요.")
            return "초안을 쓰지 못했다."

    @tool
    async def find_typos(runtime: ToolRuntime[Work]) -> str:
        """지원서 글과 회사 문항 답의 오타와 띄어쓰기를 찾아 수정안을 지원자에게 보인다. 지원자가 골라서 고친다."""
        work = runtime.context
        sheet = work.sheet
        try:
            found = await typo_check(llm, work.posting, sheet.slots, sheet.answers, work.status)
        except Exception as error:
            logger.warning("오타를 확인하지 못했다 reason=%s", type(error).__name__)
            work.note(TYPOS_FAILED_REPLY)
            return "오타를 확인하지 못했다."
        # 모델을 기다리는 동안 다른 도구가 바꾼 글에는 넣을 수 없는 수정안을 뺀다
        edits = [edit for edit in found.edits if fix(sheet, edit) is not None]
        names = [edit for edit in found.names if fix(sheet, edit) is not None]
        if not edits and not names:
            # 코드가 버린 수정안이 있으면 고칠 곳이 없다고 단정하지 않는다
            unsure = found.dropped or found.edits or found.names
            work.note(UNSURE_TYPOS_REPLY if unsure else NO_TYPOS_REPLY)
            return "확실한 수정안이 없다." if unsure else "고칠 곳이 없다."
        if edits:
            work.questions.append(
                Waiting(
                    id="",
                    kind="EDITS",
                    text=EDITS_TEXT,
                    targets=list(dict.fromkeys(edit.target for edit in edits)),
                    multiple=True,
                    edits=[edit.model_copy(update={"id": f"e{number}"}) for number, edit in enumerate(edits, 1)],
                )
            )
        work.questions += [
            Waiting(
                id="",
                kind="CHOICE",
                text=f"{edit.place}에 적힌 '{edit.before}', '{edit.after}'의 오타인가요?",
                targets=[edit.target],
                options=[Option(label="네, 고쳐 주세요", edits=[edit]), Option(label="아니요, 그대로 둘게요")],
            )
            for edit in names
        ]
        work.later.append(f"고칠 곳을 {len(edits) + len(names)}군데 찾았어요. 고칠 것을 골라 주세요.")
        if found.more:
            work.later.append(MORE_TYPOS_REPLY)
        return f"수정안 {len(edits) + len(names)}개를 지원자에게 보인다."

    @tool
    async def find_in_files(
        runtime: ToolRuntime[Work],
        query: Annotated[str, Field(description="찾을 내용")],
        insert: Annotated[bool, Field(description="지원서에 넣어 달라면 true, 무엇이 적혀 있는지 묻기만 하면 false")],
        file: FileType | None = None,
        card: Annotated[str, Field(description="찾은 글을 넣을 카드 번호를 알면 (c1처럼)")] = "",
    ) -> str:
        """지원자가 올린 이력서(RESUME), 포트폴리오(PORTFOLIO), 경험기술서(EXPERIENCE)에서 내용을 다시 찾는다.

        넣을 때는 찾은 원문과 쪽을 지원자에게 보이고 어디에 넣을지 묻는다. 묻기만 하면 원문과 쪽으로 답한다.
        """
        work = runtime.context
        if not work.texts:
            work.note(FILES_GONE_REPLY)
            return "파일 글이 없다. 지원자에게 파일을 다시 올려 달라고 알렸다."
        try:
            found = await search(llm, work.texts, query, file, work.status)
        except Exception as error:
            logger.warning("파일을 다시 보지 못했다 reason=%s", type(error).__name__)
            work.note(FILES_FAILED_REPLY)
            return "파일을 다시 보지 못했다."
        kept = [passage for passage in found.passages if allowed(work, passage.text)]
        held = [passage for passage in found.passages if passage not in kept]
        if held:
            work.note(blocked(work, held[0].text))
        if not kept:
            if not held:
                cut = f" 파일이 길어 앞 {found.pages}쪽까지만 찾아봤어요." if found.cut else ""
                work.not_found = work.not_found or NOT_FOUND_REPLY + cut
                return "찾지 못했다. 지원자에게 알렸으니 되묻지 말고 Reply로 끝낸다."
            return "찾은 글이 지원서에 넣지 않는 정보라 보이지 않는다."
        work.found_files = True
        listed = "\n".join(f"{passage.label}: {passage.text}" for passage in kept)
        if not insert:
            for passage in kept:
                work.note(f"{passage.label}에 이렇게 적혀 있어요: '{passage.context or passage.text}'")
            return f"찾은 글을 지원자에게 보였다.\n{listed}"
        if not place_passages(work, [(passage.label, passage.text) for passage in kept], card):
            for passage in kept:
                work.note(f"{passage.label}에 이렇게 적혀 있어요: '{passage.text}'")
            work.note("넣을 경력, 프로젝트, 활동, 수상 카드가 없어요. 카드를 먼저 만들어 주세요.")
            return "넣을 카드가 없다."
        work.later.append(f"파일에서 {len(kept)}군데 찾았어요. 넣을 곳을 골라 주세요.")
        return (
            "찾은 글을 지원자에게 보이고 넣을 곳을 묻는다. 지원자가 고르면 들어가니 직접 넣거나 되묻지 말고 "
            f"Reply로 끝낸다.\n{listed}"
        )

    return [write_answer, find_typos, find_in_files]


TOOLS: list[BaseTool] = [change, add, move_lines, remove, ask_back, undo]
"""모델을 부르지 않는 도구."""

_SYSTEM = """너는 지원자가 지원서를 채우고 고치도록 돕는 도우미다. 지원자 글의 부탁을 도구로 처리한다.
- 부탁이 여럿이면 하나도 빼지 않고 부탁마다 도구를 부른다. 서로 상관없는 도구는 한 번에 같이 불러도 된다.
- 도구는 바꿀 것을 확인해 쌓기만 한다. 지원서에는 지원자 화면이 넣는다.
- 값은 지원자 글에 적힌 그대로 옮긴다. 지원자 글에 없는 사실을 만들지 않는다.
- 올린 이력서, 포트폴리오, 경험기술서의 내용을 다시 보거나 넣어 달라면 find_in_files를 쓴다. 파일 글은 도구로만 본다.
- 포트폴리오와 경험기술서를 옮긴 쪽 문서는 도구로 고치지 못한다. 고쳐 달라면 왼쪽 문서의 그 쪽에서 직접 고치라고 답한다.
- 도구 결과를 보고 다음을 정한다. 실패하면 인자를 고쳐 다시 부르거나 ask_back으로 되묻는다.
- 분명한 부탁은 되묻지 않는다. 지원자가 고른 대상이 있으면 그 대상을 쓴다.
- 다 하면 Reply로 짧게 답한다. 바꾼 내용은 화면이 따로 알리므로 Reply에 쓰지 않는다.
- 어학에는 시험만 넣는다. '영어 회화 가능'처럼 시험 없이 말한 수준은 넣지 않고, 시험 이름과 점수를 알려 달라고 답한다.
- 질문에는 두 문장 안으로 답한다. 합격 가능성이나 평가는 말하지 않는다. 지원서 제출은 지원자가 직접 한다.
- 나이, 성별, 출신 지역, 혼인 여부, 가족, 신체 조건은 어느 칸에도 넣지 않는다."""


async def assist(work: Work, llm: LlmClient) -> str:
    """지원자 글 하나를 도구 루프로 처리하고 지원자에게 할 말을 돌려준다. 실패해도 예외를 내지 않는다."""
    work.status(ASSIST_STATUS)
    before = len(work.sheet.ops)
    agent = llm.tool_agent(
        Reply,
        agent="intake.assistant",
        system=_SYSTEM,
        tools=[*TOOLS, *_model_tools(llm)],
        context=Work,
        max_calls=LOOP_CALLS,
    )
    text = ""
    failed = False
    plain = False
    try:
        text = (await agent.run(_prompt(work), context=work)).text
    except LlmOutputError as error:
        # 작은 모델은 Reply를 부르지 않고 그냥 글로 끝내기도 한다. 도구 일은 끝났으니 실패가 아니다
        plain = error.reason is LlmFailureReason.FORMAT
        failed = not plain
        logger.warning("지원서 확인 루프가 답 없이 끝났다 reason=%s", error.reason.value)
    except Exception as error:
        logger.warning("지원서 확인 요청을 처리하지 못했다 reason=%s", type(error).__name__)
        failed = True
    if work.not_found and not work.found_files:
        work.note(work.not_found)
    if work.asked_place:
        # 파일 글을 넣을 곳을 묻는 질문이 대상을 고르게 하므로 같은 부탁을 또 되묻지 않는다 (병렬 호출이면 먼저 쌓인다)
        work.questions = [question for question in work.questions if question.kind != "CLARIFY"]
    changed = len(work.sheet.ops) > before
    if not changed and personal_fact(work.message, blind=work.posting.blind):
        # 개인 정보를 넣어 달라는 말에 무엇을 원하는지 되묻지 않는다
        work.questions = [
            question
            for question in work.questions
            if not (question.kind == "CLARIFY" and question.text == ASKS["problem"])
        ]
        work.note(blocked(work, work.message))
    if work.missed and not changed and not work.questions:
        # 칸을 고치려 했지만 대상을 찾지 못했다: 안내 대신 되묻는다
        handlers.ask_back(work, missing="target", card="")
    quiet = not (work.notes or work.later or work.questions or work.undone)
    if plain and quiet:
        text, failed = await _answer(work, llm)
    return _compose(work, text, failed)


_REPLY_SYSTEM = """너는 지원자가 지원서를 채우도록 돕는 도우미다. 지원자 글에 두 문장 안으로 짧게 답한다.
지원서를 바꿨거나 바꾸겠다고 말하지 않는다. 어학에는 시험만 넣는다.
시험 없이 말한 수준이면 시험 이름과 점수를 알려 달라고 한다.
합격 가능성이나 평가는 말하지 않는다. 지원서 제출은 지원자가 직접 한다."""


async def _answer(work: Work, llm: StructuredLlmClient) -> tuple[str, bool]:
    """루프가 아무 일 없이 글로 끝났을 때 한 번 더 물어 짧은 답을 받는다. (답, 실패)."""
    try:
        reply = await llm.structured(Reply, agent="intake.reply", system=_REPLY_SYSTEM, user=_prompt(work))
    except Exception as error:
        logger.warning("지원서 확인 답을 받지 못했다 reason=%s", type(error).__name__)
        return "", True
    return reply.text, False


def _compose(work: Work, text: str, failed: bool) -> str:
    """지원자에게 할 말. 바꾼 것, 끝내 하지 못한 부탁, 질문 카드로 이어지는 말 순서다.

    되묻기가 있으면 그 답으로 부탁을 다시 처리하므로 하지 못한 부탁으로 알리지 않는다. 질문을 쌓은 뒤 마지막 답만
    내지 못한 것은 실패로 알리지 않는다.
    """
    asked = any(question.kind == "CLARIFY" for question in work.questions)
    undone = [] if asked else work.undone_labels()
    parts = list(work.notes)
    if undone:
        parts.append(f"{UNDONE_PREFIX}{', '.join(undone)}. {UNDONE_SUFFIX}")
    elif failed and not work.questions and parts:
        parts.append(REST_FAILED_REPLY)
    parts += dict.fromkeys(work.later)
    if parts or work.questions:
        return " ".join(parts)
    if failed:
        return FAILED_REPLY
    return _spoken(work, text)


def _spoken(work: Work, text: str) -> str:
    """아무것도 바꾸지 않은 턴의 모델 답. 하지 않은 변경을 했다고 쓰면 내보내지 않는다."""
    text = " ".join(text.split())[:500]
    if _CLAIM.search(text):
        return FAILED_REPLY
    data = work.sheet.slots.model_dump()
    empty = [
        SECTION_LABELS[section.kind]
        for section in work.posting.form.sections
        if section.enabled
        and section.required
        and not data[SECTION_KEYS[section.kind]]
        # 포트폴리오나 경험기술서를 냈으면 프로젝트는 그 문서로 채운 것이다
        and not (section.kind == "PROJECT" and any(text.type != "RESUME" for text in work.texts))
    ]
    text = text or HELP_REPLY
    return f"{text} 아직 비어 있는 필수 칸: {', '.join(empty)}" if empty else text


def _prompt(work: Work) -> str:
    form = work.posting.form
    marks = {
        "PROJECT": " (기술 칸 있음)" if form.skills() else "",
        "ACTIVITY": "" if form.enabled("AWARD") else " (수상 포함. 수상은 section을 AWARD로 쓴다)",
        "CERTIFICATE": "" if form.enabled("LANGUAGE") else " (어학 시험 포함. 어학 시험은 section을 LANGUAGE로 쓴다)",
    }
    sections = [
        SECTION_LABELS[section.kind] + marks.get(section.kind, "") for section in form.sections if section.enabled
    ]
    history = "\n".join(
        f"{'지원자' if item['role'] == 'applicant' else '도우미'}: {item['text']}" for item in work.history
    )
    parts = [
        f"공고: {work.posting.company_name} {work.posting.title}",
        "받는 칸: " + (", ".join(sections) or "없음"),
        data_block("application", summary(work.sheet.slots, work.posting, work.sheet.answers)),
        "이전 대화:\n" + (history or "(없음)"),
    ]
    if work.hints:
        parts.append("지원자가 버튼으로 고른 대상:\n" + data_block("picked", "\n".join(work.hints)))
    parts.append(f"지원자 글:\n{work.message}")
    return "\n\n".join(parts)
