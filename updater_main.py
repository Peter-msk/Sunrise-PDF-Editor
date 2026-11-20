from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import sys
import threading
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from sunrise_group_paths import ensure_product_data_dir
from typing import Any

# Keep updater self-test executable even on non-GUI audit machines where PySide6 is not installed.
# Runtime/update GUI still requires PySide6, but --self-test checks policy/version/SHA gates without opening UI.
if "--self-test" in sys.argv:
    class _QtDummy:
        def __init__(self, *args, **kwargs):
            pass
        def __getattr__(self, name):
            return _QtDummy()
        def __call__(self, *args, **kwargs):
            return _QtDummy()
        def connect(self, *args, **kwargs):
            return None
        def emit(self, *args, **kwargs):
            return None
        def isNull(self):
            return True

    def Signal(*args, **kwargs):  # type: ignore[override]
        return _QtDummy()

    QObject = QTimer = QUrl = Qt = QDesktopServices = QIcon = QApplication = QDialog = QHBoxLayout = QLabel = QMessageBox = QPlainTextEdit = QProgressBar = QPushButton = QVBoxLayout = _QtDummy
else:
    from PySide6.QtCore import QObject, QTimer, QUrl, Signal, Qt
    from PySide6.QtGui import QDesktopServices, QIcon
    from PySide6.QtWidgets import (
        QApplication,
        QDialog,
        QHBoxLayout,
        QLabel,
        QMessageBox,
        QPlainTextEdit,
        QProgressBar,
        QPushButton,
        QVBoxLayout,
    )

APP_NAME = "Sunrise PDF Editor"
APP_INTERNAL_NAME = "Sunrise_PDF_Editor"
APP_VERSION = "4.6.3"
UPDATER_VERSION = "4.6.3"
APP_PRODUCT_ID = "SUNRISE-PDF-EDITOR-WIN-DESKTOP"
APP_SECURITY_PROFILE = "ENTERPRISE_SAFE_UPDATE_POLICY"
APP_RUNTIME_POLICY = "NO_POWERSHELL_NO_RUNTIME_REGISTRY"
APP_PUBLISHER = "Sunrise Group"
APP_UPDATER_EXE_NAME = "SunrisePDFEditorUpdater.exe"
LATEST_INSTALLER_NAME = "Sunrise_PDF_Editor_Setup_v4_6_3.exe"
GITHUB_PAGES_BASE_URL = "https://peter-msk.github.io/Sunrise-PDF-Editor"
GITHUB_RAW_BASE_URL = "https://raw.githubusercontent.com/Peter-msk/Sunrise-PDF-Editor/main"
UPDATE_MANIFEST_URL = os.environ.get("PDF_EDITOR_UPDATE_MANIFEST_URL", f"{GITHUB_PAGES_BASE_URL}/latest.json")
UPDATE_MANIFEST_FALLBACK_URLS = [f"{GITHUB_RAW_BASE_URL}/latest.json"]
NETWORK_TIMEOUT_SECONDS = 8
UPDATE_DOWNLOAD_TIMEOUT_SECONDS = 90
UPDATE_DOWNLOAD_CHUNK_BYTES = 256 * 1024
UPDATE_REQUEST_FILE_NAME = "update_request.json"
REQUEST_MAX_AGE_MINUTES = 30

MAX_RELEASE_MANIFEST_BYTES = 512 * 1024


def _is_official_manifest_url(url: str) -> bool:
    """Read metadata only from the product's two approved GitHub endpoints."""
    try:
        parsed = urllib.parse.urlsplit(url)
        return (parsed.scheme.lower() == "https" and parsed.username is None
                and parsed.password is None and parsed.port in (None, 443)
                and not parsed.query and not parsed.fragment
                and (str(parsed.hostname or "").lower(), parsed.path) in {
                    ("peter-msk.github.io", "/Sunrise-PDF-Editor/latest.json"),
                    ("raw.githubusercontent.com", "/Peter-msk/Sunrise-PDF-Editor/main/latest.json"),
                })
    except (ValueError, TypeError):
        return False


def _read_official_manifest(url: str) -> dict[str, Any]:
    if not _is_official_manifest_url(url):
        raise ValueError("unapproved updater manifest URL")
    request = urllib.request.Request(url, headers={"User-Agent": f"{APP_NAME}Updater/{UPDATER_VERSION}"})
    with urllib.request.urlopen(request, timeout=NETWORK_TIMEOUT_SECONDS) as response:
        if not _is_official_manifest_url(response.geturl()):
            raise ValueError("unapproved updater manifest redirect")
        raw = response.read(MAX_RELEASE_MANIFEST_BYTES + 1)
    if len(raw) > MAX_RELEASE_MANIFEST_BYTES:
        raise ValueError("updater manifest size limit exceeded")
    data = json.loads(raw.decode("utf-8", errors="strict"))
    if not isinstance(data, dict):
        raise ValueError("updater manifest must be an object")
    return data


def _manifest_integer(value: Any) -> int:
    if value is None or value == "":
        return 0
    if isinstance(value, bool):
        raise ValueError("invalid manifest file size")
    if isinstance(value, int) and value >= 0:
        return value
    if isinstance(value, str) and value.strip().isascii() and value.strip().isdecimal():
        return int(value.strip())
    raise ValueError("invalid manifest file size")


def _manifest_flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str) and value.strip().lower() in ("true", "false", "0", "1"):
        return value.strip().lower() in ("true", "1")
    raise ValueError("invalid manifest boolean")


def app_data_dir() -> Path:
    return ensure_product_data_dir()


def resource_path(name: str) -> Path:
    try:
        base = Path(sys._MEIPASS)  # type: ignore[attr-defined]
    except Exception:
        base = Path(__file__).resolve().parent
    return base / name


def app_icon() -> QIcon:
    for name in ("official_spe_icon.ico", "official_spe_icon.png"):
        path = resource_path(name)
        if path.exists():
            icon = QIcon(str(path))
            if not icon.isNull():
                return icon
    return QIcon()


def normalize_version(version: str) -> tuple[int, ...]:
    parts = re.findall(r"\d+", str(version or ""))
    return tuple(int(p) for p in parts[:4]) if parts else (0,)


def is_newer_version(remote: str, current: str) -> bool:
    a = normalize_version(remote)
    b = normalize_version(current)
    length = max(len(a), len(b))
    a = a + (0,) * (length - len(a))
    b = b + (0,) * (length - len(b))
    return a > b


@dataclass(frozen=True)
class Manifest:
    version: str
    version_name: str
    release_url: str
    download_url: str
    sha256: str
    release_notes: str
    force: bool
    product_id: str
    channel: str
    security_profile: str
    update_policy: str = ""
    size_bytes: int = 0


class UpdaterSignals(QObject):
    progress = Signal(int, str)
    log = Signal(str)
    ready = Signal(str, dict)
    failed = Signal(str)
    installer_finished = Signal(int, str)


class UpdaterDialog(QDialog):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} Updater")
        self.setWindowIcon(app_icon())
        self.resize(660, 430)
        self._started = False
        self._cancel_requested = False
        self._signals = UpdaterSignals()
        self._signals.progress.connect(self._on_progress)
        self._signals.log.connect(self._append_log)
        self._signals.ready.connect(self._on_installer_ready)
        self._signals.failed.connect(self._on_failed)
        self._signals.installer_finished.connect(self._on_installer_finished)
        self._installing = False

        self.title_label = QLabel("Sunrise PDF Editor 업데이트")
        self.title_label.setStyleSheet("font-size: 13pt; font-weight: 700; color: #0b2d4d;")
        self.status_label = QLabel("업데이트 준비 중입니다.")
        self.status_label.setWordWrap(True)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.log_edit = QPlainTextEdit()
        self.log_edit.setReadOnly(True)
        self.log_edit.setMinimumHeight(180)
        self.log_edit.setStyleSheet("QPlainTextEdit { background: #ffffff; border: 1px solid #b7c9dc; }")
        self.start_button = QPushButton("업데이트 진행 중")
        self.cancel_button = QPushButton("닫기")
        self.start_button.clicked.connect(self.start_update)
        self.cancel_button.clicked.connect(self._request_cancel_or_close)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.start_button)
        buttons.addWidget(self.cancel_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(9)
        layout.addWidget(self.title_label)
        layout.addWidget(self.status_label)
        layout.addWidget(self.progress_bar)
        layout.addWidget(self.log_edit, 1)
        layout.addLayout(buttons)

        self._append_log("업데이트 준비를 시작합니다.")
        request = self._read_update_request()
        self._approved_request = request
        if request:
            self._append_log("업데이트 진행이 승인되었습니다.")
            self.start_button.setEnabled(False)
            self.start_button.setText("자동 진행 중")
            QTimer.singleShot(100, self.start_update)
        else:
            self.start_button.setText("업데이트 시작")
            self._append_log("업데이트 진행 정보가 없거나 만료되었습니다. 업데이트 시작 버튼을 누르면 다시 확인합니다.")

    def _append_log(self, text: str) -> None:
        self.log_edit.appendPlainText(f"[{datetime.now().strftime('%H:%M:%S')}] {text}")

    def _on_progress(self, value: int, message: str) -> None:
        self.progress_bar.setValue(max(0, min(100, int(value))))
        self.status_label.setText(message)
        self._append_log(message)

    def _on_failed(self, message: str) -> None:
        self._started = False
        self.start_button.setEnabled(True)
        self.cancel_button.setText("닫기")
        self.status_label.setText("업데이트가 중단되었습니다.")
        self._append_log(f"실패: {message}")
        QMessageBox.warning(self, "업데이트 실패", message)

    def _on_installer_ready(self, installer_path: str, manifest: dict) -> None:
        """A successful installer launch is NOT a successful installation."""
        self.progress_bar.setValue(100)
        self.status_label.setText("설치파일 확인 완료. Windows 설치 결과를 기다리는 중입니다.")
        self._append_log("다운로드 SHA-256 검증 완료. 설치창을 열고 완료 결과를 확인합니다.")
        path = Path(installer_path)
        if not path.is_file():
            self._on_failed("검증된 설치파일을 찾을 수 없습니다.")
            return
        self._installing = True
        self.cancel_button.setEnabled(False)
        self.cancel_button.setText("설치 중")
        thread = threading.Thread(target=self._monitor_installer, args=(path, manifest), daemon=True)
        thread.start()

    def _installer_log_path(self) -> Path:
        root = app_data_dir() / "updates" / "install_logs"
        root.mkdir(parents=True, exist_ok=True)
        return root / f"install_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.log"

    def _installer_launch_params(self, log_path: Path) -> str:
        # Visible installer: never use silent mode or force-close flags.
        # Let Windows/Inno show actual errors and preserve the previous installation.
        return f'/NORESTART /CLOSEAPPLICATIONS /LOG="{log_path}"'

    def _shell_execute_and_wait(self, file_path: Path, params: str) -> tuple[int, str]:
        """Use ShellExecuteExW with a process handle; report REAL Inno exit status.

        Never treat ShellExecuteW return >32 as successful installation.  We do
        not invoke another installer automatically after a launch was accepted.
        """
        if sys.platform != "win32":
            return -1, "Windows 설치 결과 확인은 Windows에서만 가능합니다."
        from ctypes import wintypes

        class SHELLEXECUTEINFOW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD), ("fMask", wintypes.ULONG),
                ("hwnd", wintypes.HWND), ("lpVerb", wintypes.LPCWSTR),
                ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int),
                ("hInstApp", wintypes.HINSTANCE), ("lpIDList", wintypes.LPVOID),
                ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE),
                ("hProcess", wintypes.HANDLE),
            ]

        shell = ctypes.WinDLL("shell32", use_last_error=True)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        shell.ShellExecuteExW.argtypes = [ctypes.POINTER(SHELLEXECUTEINFOW)]
        shell.ShellExecuteExW.restype = wintypes.BOOL
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel.GetExitCodeProcess.restype = wintypes.BOOL
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle.restype = wintypes.BOOL

        info = SHELLEXECUTEINFOW()
        info.cbSize = ctypes.sizeof(info)
        info.fMask = 0x00000040  # SEE_MASK_NOCLOSEPROCESS
        info.lpVerb = "runas"
        info.lpFile = str(file_path.resolve())
        info.lpParameters = params
        info.lpDirectory = str(file_path.parent.resolve())
        info.nShow = 1  # SW_SHOWNORMAL, visible wizard
        if not shell.ShellExecuteExW(ctypes.byref(info)):
            err = ctypes.get_last_error()
            return -1, f"설치파일 실행 실패 또는 UAC 취소 (WinError {err})"
        if not info.hProcess:
            return -1, "Windows가 설치 프로세스 핸들을 제공하지 않았습니다."
        try:
            wait = kernel.WaitForSingleObject(info.hProcess, 30 * 60 * 1000)
            if wait == 0x102:
                return -1, "설치가 30분 이내에 종료되지 않았습니다. 실행 중인 설치창을 확인해 주세요."
            if wait != 0:
                return -1, f"설치 프로세스 대기 실패 (Windows status {int(wait)})"
            code = wintypes.DWORD()
            if not kernel.GetExitCodeProcess(info.hProcess, ctypes.byref(code)):
                return -1, f"설치 결과 코드 조회 실패 (WinError {ctypes.get_last_error()})"
            return int(code.value), f"Inno Setup process exit code={int(code.value)}"
        finally:
            kernel.CloseHandle(info.hProcess)

    def _installed_exe_version(self, executable: Path) -> str:
        """Read the Windows file-version resource without launching the program."""
        if sys.platform != "win32":
            raise RuntimeError("Windows 설치 버전 확인은 Windows에서만 지원됩니다.")
        from ctypes import wintypes
        if executable.name.lower() != "sunrise_pdf_editor.exe" or not executable.is_file():
            raise RuntimeError("설치된 PDF Editor 실행파일을 찾지 못했습니다.")
        ver = ctypes.WinDLL("version", use_last_error=True)
        ver.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
        ver.GetFileVersionInfoSizeW.restype = wintypes.DWORD
        ver.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID]
        ver.GetFileVersionInfoW.restype = wintypes.BOOL
        ver.VerQueryValueW.argtypes = [wintypes.LPCVOID, wintypes.LPCWSTR,
                                       ctypes.POINTER(wintypes.LPVOID), ctypes.POINTER(wintypes.UINT)]
        ver.VerQueryValueW.restype = wintypes.BOOL
        dummy = wintypes.DWORD()
        size = ver.GetFileVersionInfoSizeW(str(executable), ctypes.byref(dummy))
        if not size:
            raise RuntimeError("설치된 실행파일의 버전 정보를 읽을 수 없습니다.")
        buf = ctypes.create_string_buffer(size)
        if not ver.GetFileVersionInfoW(str(executable), 0, size, buf):
            raise RuntimeError("설치된 실행파일의 버전 정보 읽기에 실패했습니다.")
        pointer, length = wintypes.LPVOID(), wintypes.UINT()
        if not ver.VerQueryValueW(buf, "\\", ctypes.byref(pointer), ctypes.byref(length)) or length.value < 16:
            raise RuntimeError("설치된 실행파일의 버전 리소스를 찾지 못했습니다.")

        class VS_FIXEDFILEINFO(ctypes.Structure):
            _fields_ = [(n, wintypes.DWORD) for n in (
                "dwSignature", "dwStrucVersion", "dwFileVersionMS", "dwFileVersionLS",
                "dwProductVersionMS", "dwProductVersionLS", "dwFileFlagsMask", "dwFileFlags",
                "dwFileOS", "dwFileType", "dwFileSubtype", "dwFileDateMS", "dwFileDateLS")]
        fixed = ctypes.cast(pointer, ctypes.POINTER(VS_FIXEDFILEINFO)).contents
        if fixed.dwSignature != 0xFEEF04BD:
            raise RuntimeError("실행파일 버전 리소스의 서명이 올바르지 않습니다.")
        return (f"{fixed.dwFileVersionMS >> 16}.{fixed.dwFileVersionMS & 65535}."
                f"{fixed.dwFileVersionLS >> 16}.{fixed.dwFileVersionLS & 65535}")

    def _verify_installed_version(self, expected_version: str) -> str:
        request = getattr(self, "_approved_request", {})
        raw = str(request.get("installed_exe_path") or "") if isinstance(request, dict) else ""
        if not raw:
            raise RuntimeError("원래 설치 위치 정보가 없어 설치된 제품 버전을 확인할 수 없습니다.")
        installed = self._installed_exe_version(Path(raw))
        if normalize_version(installed) != normalize_version(expected_version):
            raise RuntimeError(f"설치 후 버전 불일치: 확인된 버전 {installed} / 목표 버전 {expected_version}")
        return installed

    def _monitor_installer(self, path: Path, manifest: dict) -> None:
        log_path = self._installer_log_path()
        params = self._installer_launch_params(log_path)
        try:
            code, detail = self._shell_execute_and_wait(path, params)
            if code == 0:
                try:
                    installed_version = self._verify_installed_version(str(manifest.get("version") or ""))
                    detail += f"; installed EXE version={installed_version} verified"
                except Exception as exc:
                    code = -2
                    detail += f"; 설치 후 실행파일 검증 실패: {exc}"
        except Exception as exc:
            code, detail = -1, f"설치 실행 예외: {type(exc).__name__}: {exc}"
        self._write_launch_audit(path, code == 0, detail, code=code, log_path=log_path,
                                 target_version=str(manifest.get("version") or ""))
        self._signals.installer_finished.emit(code, f"{detail}\n설치 기록: {log_path}")

    def _on_installer_finished(self, code: int, detail: str) -> None:
        self._installing = False
        self._started = False
        self._append_log(detail)
        if code != 0:
            self.cancel_button.setEnabled(True)
            self.cancel_button.setText("닫기")
            self.status_label.setText("설치가 완료되지 않았습니다. 기존 설치를 확인해 주세요.")
            QMessageBox.warning(self, "업데이트 미완료", "설치 프로그램이 정상 완료를 보고하지 않았습니다.\n\n" + detail)
            return
        self.status_label.setText("업데이트 설치 및 실행파일 버전 확인을 완료했습니다.")
        self._append_log("Inno Setup 종료 코드 0 및 설치된 프로그램 버전 일치 확인. 실제 GUI 실행은 별도 확인합니다.")
        self.cancel_button.setEnabled(True)
        self.cancel_button.setText("닫기")
        QMessageBox.information(self, "설치 완료", "설치파일 실행과 프로그램 버전 확인을 완료했습니다.\n프로그램을 다시 실행해 주세요.")

    def _write_launch_audit(self, installer_path: Path, ok: bool, detail: str,
                            *, code: int = -1, log_path: Path | None = None,
                            target_version: str = "") -> None:
        try:
            audit = {
                "launched_at": datetime.now().isoformat(timespec="seconds"),
                "app_version": APP_VERSION,
                "updater_version": UPDATER_VERSION,
                "installer_path": str(installer_path),
                "installer_exists": installer_path.exists(),
                "installer_size_bytes": installer_path.stat().st_size if installer_path.exists() else 0,
                "platform": sys.platform,
                "launch_ok": bool(ok),
                "launch_detail": detail,
                "installer_exit_code": code,
                "target_version": target_version,
                "installer_log_path": str(log_path) if log_path else "",
                "install_completed": bool(ok and code == 0),
            }
            (app_data_dir() / "last_update_launch.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _request_cancel_or_close(self) -> None:
        if self._installing:
            self._append_log("설치가 진행 중입니다. 설치창에서 진행 상황을 확인해 주세요.")
            return
        if self._started:
            self._cancel_requested = True
            self.cancel_button.setEnabled(False)
            self.status_label.setText("업데이트 취소 요청 중입니다.")
            self._append_log("사용자가 업데이트 취소를 요청했습니다.")
        else:
            self.accept()

    def closeEvent(self, event) -> None:
        if self._installing:
            event.ignore()
            self.status_label.setText("설치가 실행 중입니다. 설치 결과 확인 후 닫을 수 있습니다.")
            return
        super().closeEvent(event)

    def _read_update_request(self) -> dict[str, Any]:
        path = app_data_dir() / UPDATE_REQUEST_FILE_NAME
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or not data.get("approved"):
                return {}
            approved_at = str(data.get("approved_at") or "")
            if approved_at:
                dt = datetime.fromisoformat(approved_at)
                if datetime.now() - dt > timedelta(minutes=REQUEST_MAX_AGE_MINUTES):
                    return {}
            if data.get("product_id") and data.get("product_id") != APP_PRODUCT_ID:
                return {}
            return data
        except Exception:
            return {}

    def start_update(self) -> None:
        if self._started:
            return
        self._started = True
        self._cancel_requested = False
        self.start_button.setEnabled(False)
        self.cancel_button.setText("취소")
        self.status_label.setText("업데이트 정보를 확인하는 중입니다.")
        thread = threading.Thread(target=self._worker, daemon=True)
        thread.start()

    def _worker(self) -> None:
        try:
            manifest = self._fetch_manifest()
            self._validate_manifest(manifest)
            if not is_newer_version(manifest.version, APP_VERSION):
                self._signals.failed.emit(f"현재 최신 버전입니다.\n현재 버전: {APP_VERSION}\n최신 버전: {manifest.version}")
                return
            installer_path = self._download_and_verify(manifest)
            self._write_update_audit(manifest, installer_path)
            self._signals.ready.emit(str(installer_path), manifest.__dict__)
        except Exception as exc:
            self._signals.failed.emit(str(exc))

    def _fetch_manifest(self) -> Manifest:
        last_error: Exception | None = None
        for url in [UPDATE_MANIFEST_URL, *UPDATE_MANIFEST_FALLBACK_URLS]:
            if self._cancel_requested:
                raise RuntimeError("업데이트가 취소되었습니다.")
            try:
                self._signals.log.emit("업데이트 정보를 확인하는 중입니다.")
                data = _read_official_manifest(url)
                return Manifest(
                    version=str(data.get("version") or data.get("latest_version") or "").strip(),
                    version_name=str(data.get("version_name") or data.get("name") or "").strip(),
                    release_url=str(data.get("release_url") or data.get("url") or "").strip(),
                    download_url=str(data.get("download_url") or "").strip(),
                    sha256=str(data.get("sha256") or data.get("installer_sha256") or "").strip(),
                    release_notes=str(data.get("release_notes") or data.get("notes") or data.get("message") or "").strip(),
                    force=(_manifest_flag(data.get("force")) or _manifest_flag(data.get("required"))),
                    product_id=str(data.get("product_id") or "").strip(),
                    channel=str(data.get("channel") or "").strip(),
                    security_profile=str(data.get("security_profile") or "").strip(),
                    update_policy=str(data.get("update_policy") or data.get("runtime_policy") or "").strip(),
                    size_bytes=_manifest_integer(data.get("size_bytes") or data.get("installer_size", 0)),
                )
            except Exception as exc:
                last_error = exc
                self._signals.log.emit("업데이트 정보 확인에 실패했습니다.")
        raise RuntimeError("업데이트 정보를 가져오지 못했습니다.\n잠시 후 다시 시도해 주세요.")

    def _validate_manifest(self, manifest: Manifest) -> None:
        generic_error = "업데이트 정보가 올바르지 않아 진행을 중단합니다.\n잠시 후 다시 시도해 주세요."
        if not manifest.version:
            raise RuntimeError(generic_error)
        if manifest.product_id != APP_PRODUCT_ID:
            raise RuntimeError(generic_error)
        if manifest.security_profile != APP_SECURITY_PROFILE:
            raise RuntimeError(generic_error)
        if (manifest.channel or "").lower() != "stable":
            raise RuntimeError(generic_error)
        if manifest.update_policy != APP_RUNTIME_POLICY:
            raise RuntimeError(generic_error)
        if not manifest.download_url:
            raise RuntimeError(generic_error)
        if not self._is_allowed_download_url(manifest.download_url):
            raise RuntimeError(generic_error)
        if not re.fullmatch(r"[A-Fa-f0-9]{64}", manifest.sha256 or ""):
            raise RuntimeError(generic_error)
        self._signals.log.emit("업데이트 정보 확인 완료")


    def _is_allowed_download_url(self, url: str) -> bool:
        try:
            parsed = urllib.parse.urlsplit(url)
            if parsed.scheme.lower() != "https":
                return False
            if parsed.netloc.lower() != "github.com":
                return False
            path = parsed.path.lower()
            prefix = "/peter-msk/sunrise-pdf-editor/releases/download/"
            rest = path[len(prefix):] if path.startswith(prefix) else ""
            return bool(rest and len(rest.split("/")) == 2 and rest.endswith(".exe")
                        and not parsed.query and not parsed.fragment)
        except Exception:
            return False

    def _installer_name(self, manifest: Manifest) -> str:
        try:
            parsed = urllib.parse.urlsplit(manifest.download_url)
            name = Path(urllib.parse.unquote(parsed.path)).name
        except Exception:
            name = ""
        if not name.lower().endswith(".exe"):
            name = LATEST_INSTALLER_NAME
        return name

    def _download_and_verify(self, manifest: Manifest) -> Path:
        updates_dir = app_data_dir() / "updates" / f"v{manifest.version}"
        updates_dir.mkdir(parents=True, exist_ok=True)
        installer_path = updates_dir / self._installer_name(manifest)
        tmp_path = installer_path.with_suffix(installer_path.suffix + ".download")
        if tmp_path.exists():
            tmp_path.unlink()
        self._signals.progress.emit(0, "설치파일 다운로드를 시작합니다.")
        req = urllib.request.Request(manifest.download_url, headers={"User-Agent": f"{APP_NAME}Updater/{UPDATER_VERSION}"})
        digest = hashlib.sha256()
        downloaded = 0
        with urllib.request.urlopen(req, timeout=UPDATE_DOWNLOAD_TIMEOUT_SECONDS) as resp:
            total = int(resp.headers.get("Content-Length") or manifest.size_bytes or 0)
            with open(tmp_path, "wb") as fh:
                while True:
                    if self._cancel_requested:
                        raise RuntimeError("업데이트가 취소되었습니다.")
                    chunk = resp.read(UPDATE_DOWNLOAD_CHUNK_BYTES)
                    if not chunk:
                        break
                    fh.write(chunk)
                    digest.update(chunk)
                    downloaded += len(chunk)
                    if total > 0:
                        percent = max(0, min(99, int(downloaded * 100 / total)))
                        mb = f"{downloaded // 1024 // 1024}MB / {total // 1024 // 1024}MB"
                    else:
                        percent = 0
                        mb = f"{downloaded // 1024 // 1024}MB"
                    self._signals.progress.emit(percent, f"설치파일 다운로드 중... {mb}")
        actual = digest.hexdigest().lower()
        expected = manifest.sha256.lower()
        
        if actual != expected:
            try:
                tmp_path.unlink()
            except Exception:
                pass
            raise RuntimeError("다운로드한 설치파일을 확인할 수 없어 업데이트를 중단합니다.")
        os.replace(tmp_path, installer_path)
        self._signals.progress.emit(100, "다운로드 및 파일 확인 완료")
        return installer_path

    def _write_update_audit(self, manifest: Manifest, installer_path: Path) -> None:
        audit = {
            "updated_at": datetime.now().isoformat(timespec="seconds"),
            "app_version": APP_VERSION,
            "updater_version": UPDATER_VERSION,
            "target_version": manifest.version,
            "download_url": manifest.download_url,
            "sha256": manifest.sha256,
            "installer_path": str(installer_path),
            "product_id": manifest.product_id,
            "channel": manifest.channel,
            "security_profile": manifest.security_profile,
            "update_policy": manifest.update_policy or APP_RUNTIME_POLICY,
        }
        (app_data_dir() / "last_update_download.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")




def _self_test_manifest() -> Manifest:
    return Manifest(
        version="9.9.9",
        version_name="Sunrise PDF Editor v9.9.9",
        release_url="https://github.com/Peter-msk/Sunrise-PDF-Editor/releases/tag/v9.9.9",
        download_url="https://github.com/Peter-msk/Sunrise-PDF-Editor/releases/download/v9.9.9/Sunrise_PDF_Editor_Setup_v9_9_9.exe",
        sha256="a" * 64,
        release_notes="Updater self-test manifest",
        force=False,
        product_id=APP_PRODUCT_ID,
        channel="stable",
        security_profile=APP_SECURITY_PROFILE,
        update_policy=APP_RUNTIME_POLICY,
        size_bytes=123,
    )


def run_self_test() -> int:
    """Build-time updater policy self-test. Does not download or execute installers."""
    errors: list[str] = []
    if APP_VERSION != UPDATER_VERSION:
        errors.append(f"APP_VERSION/UPDATER_VERSION mismatch: {APP_VERSION} / {UPDATER_VERSION}")
    if APP_PRODUCT_ID != "SUNRISE-PDF-EDITOR-WIN-DESKTOP":
        errors.append(f"Unexpected Product ID: {APP_PRODUCT_ID}")
    if APP_SECURITY_PROFILE != "ENTERPRISE_SAFE_UPDATE_POLICY":
        errors.append(f"Unexpected Security Profile: {APP_SECURITY_PROFILE}")
    if APP_RUNTIME_POLICY != "NO_POWERSHELL_NO_RUNTIME_REGISTRY":
        errors.append(f"Unexpected Runtime Policy: {APP_RUNTIME_POLICY}")
    if not is_newer_version("9.9.9", APP_VERSION):
        errors.append("Version comparison failed")
    manifest = _self_test_manifest()
    # Validate URL gate without creating the dialog or touching the network.
    parsed = urllib.parse.urlsplit(manifest.download_url)
    if parsed.scheme.lower() != "https" or parsed.netloc.lower() != "github.com" or not parsed.path.lower().endswith(".exe"):
        errors.append("GitHub Releases HTTPS .exe URL gate failed")
    if not re.fullmatch(r"[A-Fa-f0-9]{64}", manifest.sha256):
        errors.append("SHA256 format validation failed")
    if manifest.update_policy != APP_RUNTIME_POLICY:
        errors.append("Update policy validation failed")
    if errors:
        print("[UPDATER SELFTEST FAILED]")
        for error in errors:
            print(f"- {error}")
        return 1
    print("[UPDATER SELFTEST OK]")
    print(f"Updater version: {UPDATER_VERSION}")
    print(f"Product ID: {APP_PRODUCT_ID}")
    print(f"Security Profile: {APP_SECURITY_PROFILE}")
    print(f"Runtime Policy: {APP_RUNTIME_POLICY}")
    return 0

def main() -> int:
    if "--self-test" in sys.argv:
        return run_self_test()
    app = QApplication(sys.argv)
    app.setApplicationName(f"{APP_NAME} Updater")
    app.setWindowIcon(app_icon())
    dialog = UpdaterDialog()
    dialog.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
