from __future__ import annotations

import configparser
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import tempfile
import urllib.parse
import urllib.request
from sunrise_group_paths import ensure_product_data_dir

from .. import APP_VERSION
from .policy import (
    ControlDecision,
    ControlError,
    normalize_operation,
    normalize_update,
    requires_update,
    version_tuple,
)

CONTROL_ID = "sunrise_pdf_editor"
CONTROL_URL = os.environ.get(
    "SUNRISE_CONTROL_URL",
    "https://raw.githubusercontent.com/Peter-msk/Sunrise_Control/main/control.txt",
)
CONTROL_SCHEMA_VERSION = 1
CONTROL_NETWORK_TIMEOUT_SECONDS = 3.0
CONTROL_MAX_BYTES = 256 * 1024
DEFAULT_CACHE_TTL_SECONDS = 6 * 60 * 60
DEFAULT_FALLBACK_OPERATION = "allow"
DEFAULT_FALLBACK_UPDATE = "block"
CONTROL_CACHE_FILE_NAME = "control_cache.json"


def control_cache_path() -> Path:
    return ensure_product_data_dir() / CONTROL_CACHE_FILE_NAME


def fallback_decision(*, current_version: str = APP_VERSION, source: str = "fallback") -> ControlDecision:
    del current_version  # reserved for a future fallback minimum-version contract
    return ControlDecision(
        source=source,
        operation=DEFAULT_FALLBACK_OPERATION,
        update=DEFAULT_FALLBACK_UPDATE,
    )


def _bounded_positive_int(value: str, *, default: int, minimum: int, maximum: int) -> int:
    try:
        number = int(str(value).strip())
    except Exception:
        return default
    return max(minimum, min(maximum, number))


def _parse_control_text(text: str, *, control_id: str, current_version: str, source: str) -> tuple[ControlDecision, int, str, str]:
    parser = configparser.ConfigParser(interpolation=None, strict=True)
    parser.optionxform = str.lower
    try:
        parser.read_string(str(text or ""))
    except Exception as exc:
        raise ControlError(f"control parse failed: {exc}") from exc

    if not parser.has_section("global"):
        raise ControlError("control [global] section missing")
    global_section = parser["global"]
    try:
        schema_version = int(str(global_section.get("schema_version", "")).strip())
    except Exception as exc:
        raise ControlError("control schema_version is invalid") from exc
    if schema_version != CONTROL_SCHEMA_VERSION:
        raise ControlError(f"unsupported control schema: {schema_version}")

    default_operation = normalize_operation(global_section.get("default_operation", "allow"))
    default_update = normalize_update(global_section.get("default_update", "allow"))
    fallback_operation = normalize_operation(global_section.get("fallback_operation", DEFAULT_FALLBACK_OPERATION))
    fallback_update = normalize_update(global_section.get("fallback_update", DEFAULT_FALLBACK_UPDATE))

    ttl = _bounded_positive_int(
        global_section.get("cache_ttl_seconds", str(DEFAULT_CACHE_TTL_SECONDS)),
        default=DEFAULT_CACHE_TTL_SECONDS,
        minimum=60,
        maximum=7 * 24 * 60 * 60,
    )
    revision = _bounded_positive_int(
        global_section.get("control_revision", "0"), default=0, minimum=0, maximum=2_147_483_647
    )

    product_name = f"product.{control_id}"
    section = parser[product_name] if parser.has_section(product_name) else None
    operation = normalize_operation(section.get("operation", default_operation) if section else default_operation)
    update = normalize_update(section.get("update", default_update) if section else default_update)
    minimum_version = str(section.get("minimum_version", "") if section else "").strip()
    if minimum_version:
        version_tuple(minimum_version)
    message = str(section.get("message", "") if section else "").strip()

    decision = ControlDecision(
        source=source,
        operation=operation,
        update=update,
        minimum_version=minimum_version,
        update_required_now=(update == "required" and requires_update(current_version, minimum_version)),
        message=message,
        control_revision=revision,
    )
    return decision, ttl, fallback_operation, fallback_update


def parse_control_text(text: str, *, control_id: str = CONTROL_ID, current_version: str = APP_VERSION, source: str = "remote") -> ControlDecision:
    """Parse and validate a Control v1 document without performing I/O."""
    decision, _ttl, _fallback_operation, _fallback_update = _parse_control_text(
        text, control_id=control_id, current_version=current_version, source=source
    )
    return decision


def _fetch_remote_text(url: str = CONTROL_URL) -> str:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme.lower() != "https":
        raise ControlError("control endpoint must use HTTPS")
    request = urllib.request.Request(url, headers={"User-Agent": f"Sunrise PDF Editor/{APP_VERSION}"})
    with urllib.request.urlopen(request, timeout=CONTROL_NETWORK_TIMEOUT_SECONDS) as response:
        final_url = str(response.geturl() or url)
        final = urllib.parse.urlsplit(final_url)
        if final.scheme.lower() != "https" or final.hostname != "raw.githubusercontent.com":
            raise ControlError("control redirect target is not allowed")
        raw = response.read(CONTROL_MAX_BYTES + 1)
    if len(raw) > CONTROL_MAX_BYTES:
        raise ControlError("control response is too large")
    return raw.decode("utf-8", errors="strict")


def _save_valid_cache(decision: ControlDecision, ttl_seconds: int, path: Path, *, control_id: str, fallback_operation: str, fallback_update: str) -> None:
    payload = {
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "schema_version": CONTROL_SCHEMA_VERSION,
        "control_revision": int(decision.control_revision),
        "control_id": control_id,
        "fallback_operation": fallback_operation,
        "fallback_update": fallback_update,
        "operation": decision.operation,
        "update": decision.update,
        "minimum_version": decision.minimum_version,
        "message": decision.message,
        "cache_ttl_seconds": int(ttl_seconds),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=str(path.parent), delete=False) as handle:
            temp_name = handle.name
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    finally:
        if temp_name:
            try:
                Path(temp_name).unlink(missing_ok=True)
            except Exception:
                pass


def _load_valid_cache(path: Path, *, control_id: str, current_version: str) -> ControlDecision | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            return None
        if int(payload.get("schema_version") or 0) != CONTROL_SCHEMA_VERSION:
            return None
        if str(payload.get("control_id") or "") != control_id:
            return None
        fetched_at = datetime.fromisoformat(str(payload.get("fetched_at") or ""))
        if fetched_at.tzinfo is None:
            fetched_at = fetched_at.replace(tzinfo=timezone.utc)
        ttl = _bounded_positive_int(
            str(payload.get("cache_ttl_seconds") or DEFAULT_CACHE_TTL_SECONDS),
            default=DEFAULT_CACHE_TTL_SECONDS,
            minimum=60,
            maximum=7 * 24 * 60 * 60,
        )
        age_seconds = (datetime.now(timezone.utc) - fetched_at.astimezone(timezone.utc)).total_seconds()
        if age_seconds < 0 or age_seconds > ttl:
            return None
        operation = normalize_operation(str(payload.get("operation") or ""))
        update = normalize_update(str(payload.get("update") or ""))
        minimum_version = str(payload.get("minimum_version") or "").strip()
        if minimum_version:
            version_tuple(minimum_version)
        return ControlDecision(
            source="cache",
            operation=operation,
            update=update,
            minimum_version=minimum_version,
            update_required_now=(update == "required" and requires_update(current_version, minimum_version)),
            message=str(payload.get("message") or "").strip(),
            control_revision=int(payload.get("control_revision") or 0),
        )
    except Exception:
        return None



def _load_cached_fallback(path: Path, *, control_id: str) -> ControlDecision | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            return None
        if int(payload.get("schema_version") or 0) != CONTROL_SCHEMA_VERSION:
            return None
        if str(payload.get("control_id") or "") != control_id:
            return None
        return ControlDecision(
            source="fallback-cache",
            operation=normalize_operation(str(payload.get("fallback_operation") or DEFAULT_FALLBACK_OPERATION)),
            update=normalize_update(str(payload.get("fallback_update") or DEFAULT_FALLBACK_UPDATE)),
            control_revision=int(payload.get("control_revision") or 0),
        )
    except Exception:
        return None

def resolve_control(
    *,
    control_id: str = CONTROL_ID,
    current_version: str = APP_VERSION,
    cache_path: Path | None = None,
    url: str = CONTROL_URL,
) -> ControlDecision:
    """Resolve remote → valid cache → fail-open fallback for Sunrise Control v1."""
    cache = Path(cache_path) if cache_path is not None else control_cache_path()
    try:
        text = _fetch_remote_text(url)
        decision, ttl, remote_fallback_operation, remote_fallback_update = _parse_control_text(
            text,
            control_id=control_id,
            current_version=current_version,
            source="remote",
        )
        try:
            _save_valid_cache(
                decision,
                ttl,
                cache,
                control_id=control_id,
                fallback_operation=remote_fallback_operation,
                fallback_update=remote_fallback_update,
            )
        except Exception as exc:
            logging.info("Sunrise Control cache write failed: %s", exc)
        return decision
    except Exception as exc:
        logging.info("Sunrise Control remote lookup failed; trying cache: %s", exc)

    cached = _load_valid_cache(cache, control_id=control_id, current_version=current_version)
    if cached is not None:
        return cached
    cached_fallback = _load_cached_fallback(cache, control_id=control_id)
    if cached_fallback is not None:
        return cached_fallback
    return fallback_decision(current_version=current_version)
