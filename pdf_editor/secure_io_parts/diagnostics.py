from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from typing import Any

from .runtime_context import secure_runtime_context

from .constants import SECURE_SOURCE_MODE_DIRECT

@dataclass
class SecureAccessStage:
    name: str
    ok: bool
    elapsed_ms: int = 0
    detail: str = ""
    error_code: int = 0

@dataclass
class SecureAccessDiagnostic:
    raw_path: str
    normal_error: str = ""
    normal_error_type: str = ""
    normal_errno: int = 0
    normal_winerror: int = 0
    runtime_context: dict[str, Any] = field(default_factory=dict)
    selected_mode: str = ""
    file_size: int = 0
    mapping_name: str = ""
    pdf_header_offset: int = -1
    stages: list[SecureAccessStage] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: time.strftime("%Y-%m-%dT%H:%M:%S"))

    def __post_init__(self) -> None:
        if not self.runtime_context:
            self.runtime_context = secure_runtime_context(self.raw_path)

    def user_hint(self) -> str:
        ctx = self.runtime_context or {}
        if ctx.get("process_architecture") == "x86":
            return "32비트/WOW64 실행이 감지되었습니다. 64비트 공식 빌드에서 다시 확인해 주세요."
        if ctx.get("path_kind") == "drive" and ctx.get("process_elevated") is True and ctx.get("drive_visible") is False:
            return "관리자 권한 세션에서 해당 드라이브가 보이지 않습니다. 프로그램을 종료한 뒤 일반 사용자 권한으로 다시 실행해 주세요."
        failed = next((stage for stage in reversed(self.stages) if not stage.ok), None)
        if failed is not None and int(failed.error_code or 0) == 5:
            return "Windows가 파일 읽기 요청을 거부했습니다. 관리자 권한으로 올리지 말고 일반 사용자 권한에서 시큐어 드라이브 연결 상태와 조직 보안정책을 확인해 주세요."
        return ""

    def add(self, name: str, ok: bool, *, started: float | None = None, detail: str = "", error_code: int = 0) -> None:
        elapsed = int((time.monotonic() - started) * 1000) if started is not None else 0
        self.stages.append(SecureAccessStage(str(name), bool(ok), elapsed, str(detail or ""), int(error_code or 0)))

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["stages"] = [asdict(stage) for stage in self.stages]
        return data

    def summary(self) -> str:
        failed = next((stage for stage in reversed(self.stages) if not stage.ok), None)
        if self.selected_mode == SECURE_SOURCE_MODE_DIRECT:
            return "시큐어 직접 읽기 경로로 PDF를 열었습니다."
        if failed is not None:
            code = f" (오류 {failed.error_code})" if failed.error_code else ""
            base = f"{failed.name} 단계 실패{code}: {failed.detail or '원인을 확인할 수 없습니다.'}"
            hint = self.user_hint()
            return base + (f"\n{hint}" if hint else "")
        return self.normal_error or "PDF 접근 진단 정보가 없습니다."

class SecureOpenError(RuntimeError):
    def __init__(self, message: str, diagnostic: SecureAccessDiagnostic):
        super().__init__(message)
        self.diagnostic = diagnostic
