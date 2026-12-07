"""지원서 2단계: 제출 전 파일 읽기와 지원자가 AI와 함께 칸을 확인하는 대화.

읽기는 AI 워커 작업(intake/read), 확인 대화는 ai 서버 경로(POST /agents/intake/turn)다.
지원자가 제출하기 전 자료라 저장하지 않고, 모델 호출 로그에도 본문을 남기지 않는다.
"""

from hiremate_ai.agents.intake.doubts import find_doubts
from hiremate_ai.agents.intake.reading import Normalizer, read_files
from hiremate_ai.agents.intake.types import IntakeReading, IntakeReadRequest
from hiremate_ai.llm.client import StructuredLlmClient


async def read_application_files(
    llm: StructuredLlmClient, request: IntakeReadRequest, normalize: Normalizer | None = None
) -> IntakeReading:
    """올린 이력서와 포트폴리오를 읽어 칸을 채우고 물어볼 점을 찾는다."""
    read = await read_files(llm, request, normalize)
    return IntakeReading(documents=read.documents, slots=read.slots, doubts=find_doubts(read))


__all__ = ["read_application_files"]
