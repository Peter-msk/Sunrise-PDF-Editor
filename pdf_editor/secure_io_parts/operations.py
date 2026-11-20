from __future__ import annotations
from sunrise_group_paths import ensure_product_data_dir

import hashlib
import json
import logging
import os
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import fitz

from .constants import DOCUMENT_TRANSPORT_PATH, DOCUMENT_TRANSPORT_SHARED_MEMORY, SECURE_SOURCE_MODE_DIRECT
from .diagnostics import SecureAccessDiagnostic, SecureOpenError
from .helpers import secure_path_key
from .mapping import NamedDocumentMapping

@dataclass
class SecureOpenResult:
    document: fitz.Document
    source: NamedDocumentMapping
    diagnostic: SecureAccessDiagnostic

def open_secure_pdf(raw_path: str, *, normal_error: Exception | str | None = None) -> SecureOpenResult:
    diagnostic = SecureAccessDiagnostic(raw_path=str(raw_path), normal_error=str(normal_error or ""))
    if isinstance(normal_error, BaseException):
        diagnostic.normal_error_type = type(normal_error).__name__
        diagnostic.normal_errno = int(getattr(normal_error, "errno", 0) or 0)
        diagnostic.normal_winerror = int(getattr(normal_error, "winerror", 0) or 0)
    source: NamedDocumentMapping | None = None
    document: fitz.Document | None = None
    try:
        source = NamedDocumentMapping.open_original(str(raw_path), diagnostic)
        started = time.monotonic()
        document = source.open_fitz()
        diagnostic.add("fitz.open(stream)", True, started=started, detail=f"pages={document.page_count}")
        diagnostic.selected_mode = SECURE_SOURCE_MODE_DIRECT
        write_secure_access_diagnostic(diagnostic)
        return SecureOpenResult(document, source, diagnostic)
    except Exception as exc:
        if document is not None:
            try:
                document.close()
            except Exception:
                pass
        if source is not None:
            source.close()
        if isinstance(exc, SecureOpenError):
            diagnostic = exc.diagnostic
        else:
            diagnostic.add("fitz.open(stream)", False, detail=str(exc))
        write_secure_access_diagnostic(diagnostic)
        raise SecureOpenError(f"시큐어 직접 읽기 실패: {diagnostic.summary()}", diagnostic) from exc

def document_descriptor(source: Any | None) -> dict[str, Any]:
    if source is None or not hasattr(source, "descriptor"):
        return {
            "document_transport": DOCUMENT_TRANSPORT_PATH,
            "document_shm_name": "",
            "document_shm_size": 0,
            "document_identity": "",
            "document_generation": 0,
        }
    return dict(source.descriptor())

def open_fitz_from_descriptor(descriptor: dict[str, Any], path: str = "") -> tuple[fitz.Document, NamedDocumentMapping | None]:
    transport = str((descriptor or {}).get("document_transport", DOCUMENT_TRANSPORT_PATH) or DOCUMENT_TRANSPORT_PATH)
    if transport != DOCUMENT_TRANSPORT_SHARED_MEMORY:
        return fitz.open(str(path)), None
    mapping = NamedDocumentMapping.open_named(
        str(descriptor.get("document_shm_name", "") or ""),
        int(descriptor.get("document_shm_size", 0) or 0),
        identity=str(descriptor.get("document_identity", "") or ""),
    )
    try:
        return mapping.open_fitz(), mapping
    except Exception:
        mapping.close()
        raise

def close_document_source(source: Any | None) -> None:
    try:
        if source is not None and hasattr(source, "close"):
            source.close()
    except Exception:
        logging.exception("secure document source close failed")

def write_secure_access_diagnostic(diagnostic: SecureAccessDiagnostic) -> None:
    """Append metadata-only access diagnostics; never write PDF content."""
    try:
        if str(os.environ.get("SPE_SECURE_DIAGNOSTIC_LOG", "1")).strip().lower() in {"0", "false", "off", "no", "disabled"}:
            return
        if os.name == "nt":
            base = ensure_product_data_dir() / "diagnostics"
        else:
            base = Path(tempfile.gettempdir()) / "Sunrise_PDF_Editor" / "diagnostics"
        base.mkdir(parents=True, exist_ok=True)
        path = base / "secure_access.jsonl"
        payload = diagnostic.to_dict()
        raw_path = str(payload.pop("raw_path", "") or "")
        def _redact_path(value: Any) -> Any:
            if not raw_path or not isinstance(value, str):
                return value
            variants = {raw_path, raw_path.replace("\\", "/"), raw_path.replace("/", "\\")}
            out = value
            for variant in sorted((v for v in variants if v), key=len, reverse=True):
                out = out.replace(variant, "[SOURCE_PATH]")
            return out
        payload["normal_error"] = _redact_path(payload.get("normal_error", ""))
        for stage in payload.get("stages", []) or []:
            if isinstance(stage, dict):
                stage["detail"] = _redact_path(stage.get("detail", ""))
        payload["file_name"] = Path(raw_path).name
        payload["path_sha256"] = hashlib.sha256(
            secure_path_key(raw_path).encode("utf-8", errors="ignore")
        ).hexdigest() if raw_path else ""
        with path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
    except Exception:
        logging.exception("secure access diagnostic write failed")
