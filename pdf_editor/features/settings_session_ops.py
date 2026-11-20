from __future__ import annotations

from ..common import *
import math
import os
import tempfile


_G17_JSON_LIMIT = 1024 * 1024
_G17_MAX_SESSION_DOCUMENTS = 100
_G17_SETTINGS_MAX_KEYS = 1024
_G17_PROTECTED_SETTINGS_PREFIXES = (
    "control/", "update/", "notice/", "security/", "secure/",
    "auth/", "credentials/",
)


def _g17_safe_settings_key(key: Any) -> bool:
    """Imported preferences must never alter policy, update or credential state."""
    if not isinstance(key, str) or not (1 <= len(key) <= 160):
        return False
    lowered = key.casefold()
    if any(ord(ch) < 32 for ch in key) or ".." in key or "\\" in key:
        return False
    if lowered.startswith(_G17_PROTECTED_SETTINGS_PREFIXES) or lowered in {
        "control", "update", "notice", "security", "secure", "auth", "credentials",
        "runtime_policy", "security_profile", "product_id", "settings_backend",
    }:
        return False
    return not any(secret in lowered for secret in (
        "password", "passwd", "secret", "api_key", "apikey", "access_token", "private_key",
    ))


def _g17_validate_import_settings(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("설정 파일은 JSON 객체여야 합니다.")
    app = payload.get("app")
    if app is not None and app != APP_NAME:
        raise ValueError("다른 프로그램에서 만든 설정 파일은 가져올 수 없습니다.")
    values = payload.get("settings")
    if not isinstance(values, dict) or len(values) > _G17_SETTINGS_MAX_KEYS:
        raise ValueError("설정 항목 형식 또는 개수가 올바르지 않습니다.")
    for key, value in values.items():
        if not _g17_safe_settings_key(key):
            raise ValueError("설정 파일에 정책·인증 또는 허용되지 않은 항목이 포함되어 있습니다.")
        if not (value is None or isinstance(value, (str, int, float, bool))):
            raise ValueError(f"설정값 형식이 올바르지 않습니다: {key}")
        if isinstance(value, str) and len(value) > 16384:
            raise ValueError(f"설정값이 너무 깁니다: {key}")
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(f"설정 숫자가 올바르지 않습니다: {key}")
    return values


def _g17_read_json(path: Path) -> dict[str, Any]:
    with path.open("rb") as handle:
        data = handle.read(_G17_JSON_LIMIT + 1)
    if len(data) > _G17_JSON_LIMIT:
        raise ValueError("설정/세션 파일이 1MiB 제한을 초과했습니다.")
    payload = json.loads(data.decode("utf-8", errors="strict"))
    if not isinstance(payload, dict):
        raise ValueError("설정/세션 파일의 JSON 형식이 잘못되었습니다.")
    return payload


def _g17_write_json(path: Path, payload: dict[str, Any], *, replace: bool) -> None:
    """Fsync a private sibling then publish atomically; export never overwrites."""
    data = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
    if len(data) > _G17_JSON_LIMIT:
        raise ValueError("설정/세션 기록이 1MiB 제한을 초과했습니다.")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.g17_", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        if replace:
            os.replace(tmp_name, path)
        else:
            # A hard link promotes the completely written sibling with O_EXCL
            # semantics.  Unsupported filesystems fail closed (no clobber).
            os.link(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def _g17_session_key(path: Path | str) -> str:
    # Do not resolve symlinks or canonicalize protected virtual-drive sources.
    return os.path.normcase(os.path.abspath(os.fspath(path)))


def _g17_session_documents(payload: dict[str, Any]) -> list[dict[str, Any]]:
    if payload.get("app") not in (None, APP_NAME):
        raise ValueError("다른 프로그램의 세션은 복원할 수 없습니다.")
    docs = payload.get("documents", [])
    if not isinstance(docs, list) or len(docs) > _G17_MAX_SESSION_DOCUMENTS:
        raise ValueError("세션 문서 목록 형식 또는 개수가 올바르지 않습니다.")
    found: set[str] = set()
    result: list[dict[str, Any]] = []
    for item in docs:
        if not isinstance(item, dict):
            continue
        raw_path = item.get("path")
        if not isinstance(raw_path, str) or not (1 <= len(raw_path) <= 32767):
            continue
        path = Path(raw_path)
        try:
            if path.suffix.lower() != ".pdf" or not path.is_file():
                continue
        except OSError:
            continue
        key = _g17_session_key(path)
        if key not in found:
            found.add(key)
            result.append(item)
    return result


class SettingsSessionOpsMixin:
    """Settings export/import and last-session persistence (G17 safety owner)."""

    def _session_file_path(self) -> Path:
        return app_data_dir() / "Sunrise_PDF_Editor_session.json"

    def _collect_json_settings(self) -> dict[str, Any]:
        data: dict[str, Any] = {}
        try:
            for key in self.settings.allKeys():
                if not _g17_safe_settings_key(key):
                    continue
                value = self.settings.value(key)
                if isinstance(value, (str, int, float, bool)) or value is None:
                    data[str(key)] = value
                else:
                    data[str(key)] = str(value)
        except Exception as exc:
            logging.exception("collect json settings failed: %s", exc)
            raise
        return data

    def export_settings(self) -> None:
        out, _ = QFileDialog.getSaveFileName(self, "설정 내보내기", "Sunrise_PDF_Editor_Settings.json", "JSON 파일 (*.json)")
        if not out:
            return
        try:
            payload = {
                "app": APP_NAME,
                "version": APP_VERSION,
                "exported_at": datetime.now().isoformat(timespec="seconds"),
                "settings": _g17_validate_import_settings({"app": APP_NAME, "settings": self._collect_json_settings()}),
                "session": self._build_session_payload(),
            }
            _g17_write_json(Path(out), payload, replace=False)
            QMessageBox.information(self, "설정 내보내기", f"저장 완료:\n{out}")
        except FileExistsError:
            QMessageBox.warning(self, "설정 내보내기", "기존 설정 파일을 덮어쓰지 않습니다. 다른 파일명을 선택하세요.")
        except Exception as exc:
            logging.exception("export settings failed: %s", exc)
            QMessageBox.critical(self, "설정 내보내기 실패", str(exc))

    def import_settings(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "설정 가져오기", "", "JSON 파일 (*.json)")
        if not path:
            return
        try:
            values = _g17_validate_import_settings(_g17_read_json(Path(path)))
            # JsonSettings is a single-file store.  Restore its prior snapshot
            # if the write/fsync fails; never leave a half-applied import.
            existing = {str(k): self.settings.value(k) for k in self.settings.allKeys()}
            raw_backup = dict(self.settings._data) if isinstance(getattr(self.settings, "_data", None), dict) else None
            try:
                if hasattr(self.settings, "setValues"):
                    self.settings.setValues(values)
                else:
                    for key, value in values.items():
                        self.settings.setValue(key, value)
                    self.settings.sync()
            except Exception:
                try:
                    if raw_backup is not None and isinstance(getattr(self.settings, "_data", None), dict):
                        # Original serialized JsonSettings data may contain
                        # QByteArray encodings: retain it exactly in memory.
                        self.settings._data.clear()
                        self.settings._data.update(raw_backup)
                        self.settings.sync()
                    else:
                        for key, value in existing.items():
                            self.settings.setValue(key, value)
                        self.settings.sync()
                except Exception:
                    logging.exception("settings import rollback failed")
                raise
            self._apply_shortcuts_from_settings()
            QMessageBox.information(self, "설정 가져오기", "설정을 가져왔습니다. 일부 화면 배치 설정은 프로그램 재시작 후 완전히 반영됩니다.")
        except Exception as exc:
            logging.exception("import settings failed: %s", exc)
            QMessageBox.critical(self, "설정 가져오기 실패", str(exc))

    def _apply_shortcuts_from_settings(self) -> None:
        for action in getattr(self, "_shortcut_actions", []):
            action_id = str(action.property("actionId") or "")
            stored = self.settings.value(f"shortcuts/{action_id}", action.property("defaultShortcut") or "", str)
            if stored:
                action.setShortcut(QKeySequence(stored))
                action.setToolTip(f"{action.text()} ({stored})")
            else:
                action.setShortcut(QKeySequence())
                action.setToolTip(action.text())

    def _build_session_payload(self) -> dict[str, Any]:
        docs = []
        active_saved = -1
        active_doc = None
        original_docs = list(getattr(self, "work_docs", []))
        original_index = int(getattr(self, "active_index", -1))
        if 0 <= original_index < len(original_docs):
            active_doc = original_docs[original_index]
        for doc in original_docs:
            try:
                # Never persist a secure direct-read path in the session file.
                if bool(getattr(doc, "is_secure_direct", False)) or bool(getattr(doc, "secure_read_only", False)):
                    continue
                path = Path(doc.path)
                if path.suffix.lower() != ".pdf" or not path.is_file():
                    continue
                zoom = float(doc.zoom)
                if not math.isfinite(zoom):
                    zoom = 1.0
                if doc is active_doc:
                    active_saved = len(docs)
                docs.append({
                    "path": str(path),
                    "current_page": int(doc.current_page),
                    "zoom": max(0.05, min(8.0, zoom)),
                    "fit_width": bool(doc.fit_width),
                    "fit_page": bool(doc.fit_page),
                    "pages_per_view": int(doc.pages_per_view),
                })
                if len(docs) >= _G17_MAX_SESSION_DOCUMENTS:
                    break
            except Exception:
                logging.exception("session document capture failed")
        return {
            "app": APP_NAME,
            "version": APP_VERSION,
            "saved_at": datetime.now().isoformat(timespec="seconds"),
            "active_index": active_saved,
            "documents": docs,
        }

    def save_session_state(self, silent: bool = False) -> None:
        try:
            _g17_write_json(self._session_file_path(), self._build_session_payload(), replace=True)
            if not silent:
                QMessageBox.information(self, "세션 저장", "현재 열린 문서 세션을 저장했습니다.")
        except Exception as exc:
            logging.exception("save session failed: %s", exc)
            if not silent:
                QMessageBox.critical(self, "세션 저장 실패", str(exc))

    def restore_session_prompt(self) -> None:
        if getattr(self, "work_docs", None):
            return
        session_path = self._session_file_path()
        if not session_path.exists():
            return
        try:
            existing = _g17_session_documents(_g17_read_json(session_path))
            if not existing:
                return
            result = QMessageBox.question(
                self, "이전 세션 복원",
                f"이전 작업 세션에 PDF {len(existing)}개가 있습니다. 다시 열까요?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if result == QMessageBox.StandardButton.Yes:
                self.restore_last_session(silent=True)
        except Exception as exc:
            logging.exception("restore session prompt failed: %s", exc)

    def restore_last_session(self, silent: bool = False) -> None:
        session_path = self._session_file_path()
        if not session_path.exists():
            if not silent:
                QMessageBox.information(self, "세션 복원", "저장된 세션이 없습니다.")
            return
        try:
            payload = _g17_read_json(session_path)
            docs = _g17_session_documents(payload)
            before_keys = {_g17_session_key(doc.path) for doc in self.work_docs}
            target_states: dict[str, dict] = {}
            opened = 0
            for item in docs:
                path = Path(item["path"])
                key = _g17_session_key(path)
                if key in before_keys:
                    continue  # Never change an already-open/possibly edited doc.
                size_before = len(self.work_docs)
                self._open_one_pdf(path)
                if len(self.work_docs) > size_before:
                    opened += 1
                    target_states[key] = item
            for doc in self.work_docs:
                try:
                    state = target_states.get(_g17_session_key(doc.path))
                    if state is None:
                        continue
                    page_count = max(1, int(doc.page_count))
                    doc.current_page = max(0, min(int(state.get("current_page", 0)), page_count - 1))
                    zoom = float(state.get("zoom", doc.zoom))
                    if math.isfinite(zoom):
                        doc.zoom = max(0.05, min(8.0, zoom))
                    doc.fit_width = bool(state.get("fit_width", doc.fit_width))
                    doc.fit_page = bool(state.get("fit_page", doc.fit_page))
                    doc.pages_per_view = max(1, min(16, int(state.get("pages_per_view", doc.pages_per_view))))
                except Exception:
                    logging.exception("apply session state failed")
            # Active index belongs to the saved document list, not to a
            # potentially shorter list of successfully reopened documents.
            try:
                saved_index = int(payload.get("active_index", -1))
            except (ValueError, TypeError, OverflowError):
                saved_index = -1
            original_items = payload.get("documents", [])
            active_key = None
            if isinstance(original_items, list) and 0 <= saved_index < len(original_items):
                active_item = original_items[saved_index]
                if isinstance(active_item, dict) and isinstance(active_item.get("path"), str):
                    key = _g17_session_key(active_item["path"])
                    if any(_g17_session_key(item["path"]) == key for item in docs):
                        active_key = key
            active_found = False
            if active_key is not None:
                for idx, doc in enumerate(self.work_docs):
                    if _g17_session_key(doc.path) == active_key:
                        self.set_active_document(idx)
                        active_found = True
                        break
            if not active_found and opened and self.work_docs:
                self.set_active_document(len(self.work_docs) - 1)
            if not silent:
                QMessageBox.information(self, "세션 복원", f"복원 완료: {opened}개 PDF")
        except Exception as exc:
            logging.exception("restore session failed: %s", exc)
            if not silent:
                QMessageBox.critical(self, "세션 복원 실패", str(exc))
