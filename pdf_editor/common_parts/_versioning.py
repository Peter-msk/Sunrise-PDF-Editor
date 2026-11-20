from __future__ import annotations

from ._imports import *

def parse_version_tuple(value: str) -> tuple[int, ...]:
    """Return numeric version tuple such as (2, 4, 0). Non-numeric suffixes are ignored."""
    nums = re.findall(r"\d+", value or "")
    return tuple(int(x) for x in nums[:4]) or (0,)


def is_newer_version(remote: str, local: str) -> bool:
    return parse_version_tuple(remote) > parse_version_tuple(local)


def text_sha256(value: str) -> str:
    return hashlib.sha256((value or "").encode("utf-8", errors="ignore")).hexdigest()

__all__ = [name for name in globals() if not name.startswith('_')]
