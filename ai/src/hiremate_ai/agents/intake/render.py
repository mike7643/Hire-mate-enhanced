"""PDF 한 쪽을 JPEG로 그리는 별도 프로세스의 진입점. 표준 입력으로 PDF를 받아 표준 출력으로 그림을 낸다.

지원자가 올린 파일은 믿을 수 없으므로 워커 안에서 열지 않는다. `images.page_image`가 이 파일을 경로로 실행하고
시간을 넘기면 끈다. 그래서 hiremate_ai의 다른 모듈과 설정(.env)을 읽지 않는다.
"""

import contextlib
import importlib
import io
import sys
from typing import Any

SCALE = 2.0
"""1pt를 몇 픽셀로 그리는지. A4 한 쪽이 1190 x 1684 픽셀이다."""
MAX_SIDE = 2000
"""긴 변의 상한(픽셀). 아주 큰 쪽도 이 안에 들어오게 줄여 그린다."""
MEMORY = 2 * 1024**3
QUALITY = 90


def render(content: bytes, number: int) -> bytes:
    """number(1부터)쪽의 JPEG. pypdfium2는 타입 정보가 없어 import_module로 부른다."""
    pdfium: Any = importlib.import_module("pypdfium2")
    document = pdfium.PdfDocument(content)
    document.init_forms()  # 입력 칸이 있는 PDF면 적힌 값도 그린다
    page = document[number - 1]
    side = max(page.get_size())
    image = page.render(scale=min(SCALE, MAX_SIDE / side)).to_pil().convert("RGB")
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=QUALITY)
    return out.getvalue()


def _limit_memory() -> None:
    """리눅스에서 메모리를 제한한다. macOS와 Windows는 주소 공간 제한이 없어 시간 제한과 그림 크기 상한만 지킨다."""
    if sys.platform == "linux":
        import resource

        with contextlib.suppress(ValueError, OSError):
            resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))


if __name__ == "__main__":
    _limit_memory()
    sys.stdout.buffer.write(render(sys.stdin.buffer.read(), int(sys.argv[1])))
