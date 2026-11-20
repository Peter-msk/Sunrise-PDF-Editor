from __future__ import annotations

from pathlib import Path

CERTIFY_FLAG = "--release-certify-smoke"
DOCUMENT_CERTIFY_FLAG = "--release-certify-document-smoke"
SOAK_FLAG = "--release-certify-soak"
SOAK_SECONDS_FLAG = "--release-certify-soak-seconds"
CERTIFY_ENV = "SPE_RELEASE_CERTIFY_SMOKE"

def certification_report_from_argv(argv: list[str]) -> Path | None:
    """Return report path from the explicit certification CLI switch."""
    try:
        index = argv.index(CERTIFY_FLAG)
    except ValueError:
        return None
    if index + 1 >= len(argv):
        raise ValueError(f"{CERTIFY_FLAG} requires an output JSON path")
    return Path(argv[index + 1]).expanduser()

def document_certification_report_from_argv(argv: list[str]) -> Path | None:
    """Return report path for explicit document-I/O runtime certification."""
    try:
        index = argv.index(DOCUMENT_CERTIFY_FLAG)
    except ValueError:
        return None
    if index + 1 >= len(argv):
        raise ValueError(f"{DOCUMENT_CERTIFY_FLAG} requires an output JSON path")
    return Path(argv[index + 1]).expanduser()

def soak_report_from_argv(argv: list[str]) -> tuple[Path, int] | None:
    """Return packaged soak report path and requested duration from argv."""
    try:
        index = argv.index(SOAK_FLAG)
    except ValueError:
        return None
    if index + 1 >= len(argv):
        raise ValueError(f"{SOAK_FLAG} requires an output JSON path")
    seconds = 30 * 60
    if SOAK_SECONDS_FLAG in argv:
        sec_index = argv.index(SOAK_SECONDS_FLAG)
        if sec_index + 1 >= len(argv):
            raise ValueError(f"{SOAK_SECONDS_FLAG} requires an integer")
        try:
            seconds = max(1, int(argv[sec_index + 1]))
        except Exception as exc:
            raise ValueError(f"{SOAK_SECONDS_FLAG} requires an integer") from exc
    return Path(argv[index + 1]).expanduser(), seconds
