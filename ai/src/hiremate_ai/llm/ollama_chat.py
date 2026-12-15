"""Ollama의 OpenAI 호환 API(/v1/chat/completions)로 부르는 채팅 모델."""

from typing import Any

from langchain_core.language_models import LanguageModelInput
from langchain_openai import ChatOpenAI


class OllamaChatOpenAI(ChatOpenAI):
    """출력 상한을 max_tokens로 보낸다.

    ChatOpenAI는 max_completion_tokens로 바꿔 보내는데 Ollama는 이 이름을 무시해, 모델이 같은 값을
    되풀이하기 시작하면 시간 한도까지 멈추지 않는다.
    """

    def _get_request_payload(
        self, input_: LanguageModelInput, *, stop: list[str] | None = None, **kwargs: Any
    ) -> dict[str, Any]:
        payload: dict[str, Any] = super()._get_request_payload(input_, stop=stop, **kwargs)
        if "max_completion_tokens" in payload:
            payload["max_tokens"] = payload.pop("max_completion_tokens")
        return payload
