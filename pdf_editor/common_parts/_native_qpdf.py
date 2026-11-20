from __future__ import annotations

from ._imports import *
from ._constants import *
from ._optional_backends import *

def app_base_dir() -> Path:
    """Return the installed app directory, or source root during development."""
    try:
        if getattr(sys, "frozen", False):
            return Path(sys.executable).resolve().parent
    except Exception:
        pass
    try:
        return Path(__file__).resolve().parents[2]
    except Exception:
        return Path.cwd()


def native_layer_structural_engine_enabled() -> bool:
    mode = str(NATIVE_LAYER_STRUCTURAL_ENGINE_MODE or "auto").lower()
    return mode not in {"0", "false", "off", "disabled", "none", "pymupdf"}


def _quote_cmd_arg(value: str) -> str:
    # Minimal Windows-safe quoting for CreateProcessW command lines.
    text = str(value)
    if not text:
        return '""'
    if not any(ch.isspace() or ch in '"' for ch in text):
        return text
    return '"' + text.replace('\\', '\\\\').replace('\"', '\\"') + '"'


def find_qpdf_executable() -> str:
    """Find an optional qpdf.exe without requiring installation.

    Search order:
    1. SPE_QPDF_EXE explicit path
    2. installed/source tools/qpdf/qpdf.exe
    3. installed/source tools/qpdf/bin/qpdf.exe
    4. PATH
    """
    if not native_layer_structural_engine_enabled():
        return ""
    explicit = explicit_qpdf_executable()
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    base = app_base_dir()
    candidates.extend([
        base / "tools" / "qpdf" / NATIVE_LAYER_QPDF_EXE_NAME,
        base / "tools" / "qpdf" / "bin" / NATIVE_LAYER_QPDF_EXE_NAME,
        Path.cwd() / "tools" / "qpdf" / NATIVE_LAYER_QPDF_EXE_NAME,
        Path.cwd() / "tools" / "qpdf" / "bin" / NATIVE_LAYER_QPDF_EXE_NAME,
    ])
    for path in candidates:
        try:
            if path.exists() and path.is_file():
                return str(path.resolve())
        except Exception:
            pass
    try:
        found = shutil.which("qpdf") or shutil.which(NATIVE_LAYER_QPDF_EXE_NAME)
        return str(found or "")
    except Exception:
        return ""


def _run_native_process_wait_windows(args: list[str], timeout_seconds: int = 45) -> tuple[bool, int, str]:
    """Run a local native helper with WinAPI CreateProcessW.

    This uses WinAPI CreateProcessW so a packaged native helper such as qpdf.exe
    can be used as an optional structural PDF backend without shell scripts.
    Non-Windows platforms return False so development/sandbox builds keep using
    the built-in fallback path.
    """
    if os.name != "nt":
        return False, -1, "native process bridge is Windows-only"
    try:
        cmdline = " ".join(_quote_cmd_arg(a) for a in args)
        kernel32 = ctypes.windll.kernel32

        class STARTUPINFOW(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("lpReserved", ctypes.c_wchar_p),
                ("lpDesktop", ctypes.c_wchar_p),
                ("lpTitle", ctypes.c_wchar_p),
                ("dwX", ctypes.c_ulong),
                ("dwY", ctypes.c_ulong),
                ("dwXSize", ctypes.c_ulong),
                ("dwYSize", ctypes.c_ulong),
                ("dwXCountChars", ctypes.c_ulong),
                ("dwYCountChars", ctypes.c_ulong),
                ("dwFillAttribute", ctypes.c_ulong),
                ("dwFlags", ctypes.c_ulong),
                ("wShowWindow", ctypes.c_ushort),
                ("cbReserved2", ctypes.c_ushort),
                ("lpReserved2", ctypes.c_void_p),
                ("hStdInput", ctypes.c_void_p),
                ("hStdOutput", ctypes.c_void_p),
                ("hStdError", ctypes.c_void_p),
            ]

        class PROCESS_INFORMATION(ctypes.Structure):
            _fields_ = [("hProcess", ctypes.c_void_p), ("hThread", ctypes.c_void_p), ("dwProcessId", ctypes.c_ulong), ("dwThreadId", ctypes.c_ulong)]

        startup = STARTUPINFOW()
        startup.cb = ctypes.sizeof(STARTUPINFOW)
        startup.dwFlags = 0x00000001  # STARTF_USESHOWWINDOW
        startup.wShowWindow = 0       # SW_HIDE
        pi = PROCESS_INFORMATION()
        creation_flags = 0x08000000   # CREATE_NO_WINDOW
        ok = kernel32.CreateProcessW(None, ctypes.c_wchar_p(cmdline), None, None, False, creation_flags, None, None, ctypes.byref(startup), ctypes.byref(pi))
        if not ok:
            err = int(kernel32.GetLastError())
            return False, err, f"CreateProcessW failed: {err}"
        try:
            wait_ms = max(1, int(timeout_seconds)) * 1000
            status = kernel32.WaitForSingleObject(pi.hProcess, wait_ms)
            if status == 0x00000102:  # WAIT_TIMEOUT
                try:
                    kernel32.TerminateProcess(pi.hProcess, 1460)
                except Exception:
                    pass
                return False, 1460, "native helper timeout"
            exit_code = ctypes.c_ulong(9999)
            kernel32.GetExitCodeProcess(pi.hProcess, ctypes.byref(exit_code))
            return int(exit_code.value) == 0, int(exit_code.value), ""
        finally:
            try:
                kernel32.CloseHandle(pi.hThread)
                kernel32.CloseHandle(pi.hProcess)
            except Exception:
                pass
    except Exception as exc:
        return False, -1, str(exc)


def qpdf_native_rewrite_pdf(input_pdf: str | Path, output_pdf: str | Path, timeout_seconds: int | None = None) -> tuple[bool, str]:
    """Rewrite a PDF through QPDF structural backend.

    Preferred path for normal distribution: bundled pikepdf/libqpdf.
    Fallback path for developer/advanced deployments: local qpdf.exe via the
    existing WinAPI CreateProcessW bridge.

    Users should not have to install QPDF manually. If pikepdf is packaged by
    PyInstaller, this function uses QPDF in-process. If every structural path
    fails, the caller falls back to the normal preview/render path.
    """
    if not native_layer_structural_engine_enabled():
        return False, "native structural engine disabled"

    mode = str(NATIVE_LAYER_STRUCTURAL_ENGINE_MODE or "auto").strip().lower()

    # 1) Distribution-safe default: bundled pikepdf/libqpdf.
    if mode not in {"exe", "qpdfexe", "external"}:
        embedded_out = Path(output_pdf)
        ok, result = pikepdf_structural_rewrite_pdf(input_pdf, embedded_out)
        if ok:
            return True, result
        embedded_reason = result
    else:
        embedded_reason = "embedded qpdf skipped by mode"

    # 2) Optional advanced fallback: packaged/local qpdf.exe. This is no longer
    # required for normal users, but remains useful for diagnostics.
    if mode in {"pikepdf", "embedded", "inprocess"}:
        return False, embedded_reason

    qpdf = find_qpdf_executable()
    if not qpdf:
        return False, embedded_reason + "; qpdf.exe not found"
    src = Path(input_pdf)
    dst = Path(output_pdf)
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            dst.unlink(missing_ok=True)
    except Exception:
        pass
    args = [
        qpdf,
        "--deterministic-id",
        "--object-streams=preserve",
        "--stream-data=preserve",
        str(src),
        str(dst),
    ]
    ok, code, msg = _run_native_process_wait_windows(args, int(timeout_seconds or NATIVE_LAYER_QPDF_TIMEOUT_SECONDS))
    if ok and dst.exists() and dst.stat().st_size > 0:
        return True, str(dst)
    return False, embedded_reason + "; " + (msg or f"qpdf exit code {code}")

__all__ = [name for name in globals() if not name.startswith('_')]
