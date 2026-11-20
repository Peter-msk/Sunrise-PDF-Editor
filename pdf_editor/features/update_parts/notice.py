from __future__ import annotations

from ._imports import *
from ...ui.theme import apply_dialog_light_palette


class NoticeOpsMixin:
    def check_notice_async(self, show_dialog: bool = False) -> None:
        self._notice_dialog_requested = bool(show_dialog)
        self._fetch_text_thread([NOTICE_URL, *NOTICE_FALLBACK_URLS], "notice")

    def _apply_notice_text(self, text: str) -> None:
        show_dialog = bool(getattr(self, "_notice_dialog_requested", False))
        self._notice_dialog_requested = False

        if not text:
            if show_dialog:
                QMessageBox.warning(
                    self,
                    "공지사항 조회",
                    "공지사항을 가져오지 못했습니다.\n\n"
                    "잠시 후 다시 시도해 주세요."
                )
            self._refresh_notice_status_bar()
            return

        self._notice_text = text
        new_hash = text_sha256(text)
        seen_hash = self.settings.value("notice/seen_hash", "", str) or self.settings.value("notice/last_hash", "", str)
        values = {
            "notice/last_checked_hash": new_hash,
            "notice/last_hash": new_hash,
            "notice/last_checked": datetime.now().isoformat(timespec="seconds"),
        }
        if not seen_hash:
            values["notice/seen_hash"] = new_hash
            seen_hash = new_hash

        self._notice_changed = bool(seen_hash and seen_hash != new_hash)

        if show_dialog:
            self.show_notice_dialog(text)
            values["notice/seen_hash"] = new_hash
            values["notice/seen_at"] = datetime.now().isoformat(timespec="seconds")
            self._notice_changed = False

        if hasattr(self.settings, "setValues"):
            self.settings.setValues(values)
        else:
            for key, value in values.items():
                self.settings.setValue(key, value)

        self._refresh_notice_status_bar()

    def _refresh_notice_status_bar(self) -> None:
        latest = str(getattr(self, "_latest_update_version", "") or self.settings.value("update/last_known_version", APP_VERSION, str) or APP_VERSION)
        has_notice_or_update = bool(getattr(self, "_notice_changed", False) or getattr(self, "_update_available", False))
        if not hasattr(self, "notice_label"):
            return
        if has_notice_or_update:
            text = "공지사항 및 업데이트 내역이 있습니다."
            self.notice_label.setText(text)
            self.notice_label.setToolTip((getattr(self, "_notice_text", "") or "")[:4000])
        else:
            text = f"현재버전 {APP_VERSION} / 최신버전 {latest}"
            self.notice_label.setText(text)
            self.notice_label.setToolTip(text)

    def show_notice_dialog(self, text: str | None = None) -> None:
        notice = (text if text is not None else getattr(self, "_notice_text", "")) or "표시할 공지사항이 없습니다."

        dialog = QDialog(self)
        dialog.setWindowTitle("공지사항")
        dialog.resize(640, 460)
        dialog.setWindowIcon(official_app_icon())
        apply_dialog_light_palette(dialog)

        title = QLabel("Sunrise PDF Editor 공지사항")
        title.setProperty("dialogTitle", "1")

        edit = QPlainTextEdit()
        edit.setReadOnly(True)
        edit.setPlainText(notice)

        close_btn = QPushButton("닫기")
        close_btn.setProperty("dialogPrimary", "1")
        close_btn.clicked.connect(dialog.accept)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(close_btn)

        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        layout.addWidget(title)
        layout.addWidget(edit, 1)
        layout.addLayout(buttons)
        apply_dialog_light_palette(dialog)
        dialog.exec()
