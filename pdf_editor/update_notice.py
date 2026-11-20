from __future__ import annotations

import json
import urllib.request
from dataclasses import dataclass
from typing import Any

from .common import APP_VERSION, NETWORK_TIMEOUT_SECONDS, is_newer_version


@dataclass(frozen=True)
class UpdateManifest:
    version: str
    version_name: str = ""
    release_url: str = ""
    download_url: str = ""
    release_notes: str = ""
    force: bool = False
    sha256: str = ""
    size_bytes: int = 0
    product_id: str = ""
    channel: str = ""
    security_profile: str = ""
    update_policy: str = ""


def fetch_text(url: str, timeout: int = NETWORK_TIMEOUT_SECONDS) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": f"Sunrise PDF Editor/{APP_VERSION}"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def fetch_json(url: str, timeout: int = NETWORK_TIMEOUT_SECONDS) -> dict[str, Any]:
    text = fetch_text(url, timeout=timeout).strip()
    if not text:
        return {}
    data = json.loads(text)
    return data if isinstance(data, dict) else {}


def _manifest_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str) and value.strip().lower() in ("true", "false", "1", "0"):
        return value.strip().lower() in ("true", "1")
    raise ValueError("invalid update boolean")


def _manifest_size(value: Any) -> int:
    if value is None or value == "":
        return 0
    if isinstance(value, bool):
        raise ValueError("invalid update size")
    if isinstance(value, int) and value >= 0:
        return value
    if isinstance(value, str) and value.strip().isascii() and value.strip().isdecimal():
        return int(value.strip())
    raise ValueError("invalid update size")


def parse_manifest(data: dict[str, Any]) -> UpdateManifest:
    if not isinstance(data, dict):
        raise ValueError("update manifest must be an object")
    force = _manifest_bool(data.get("force")) or _manifest_bool(data.get("required"))
    size = data.get("size_bytes") or data.get("installer_size", 0)
    return UpdateManifest(
        version=str(data.get("version") or data.get("latest_version") or "").strip(),
        version_name=str(data.get("version_name") or data.get("name") or "").strip(),
        release_url=str(data.get("release_url") or data.get("url") or "").strip(),
        download_url=str(data.get("download_url") or "").strip(),
        release_notes=str(data.get("release_notes") or data.get("notes") or data.get("message") or "").strip(),
        force=force,
        sha256=str(data.get("sha256") or data.get("installer_sha256") or "").strip(),
        size_bytes=_manifest_size(size),
        product_id=str(data.get("product_id") or "").strip(),
        channel=str(data.get("channel") or "").strip(),
        security_profile=str(data.get("security_profile") or "").strip(),
        update_policy=str(data.get("update_policy") or data.get("runtime_policy") or "").strip(),
    )


def is_update_available(manifest: UpdateManifest, current_version: str = APP_VERSION) -> bool:
    return bool(manifest.version) and is_newer_version(manifest.version, current_version)
