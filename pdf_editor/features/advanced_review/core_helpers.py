from __future__ import annotations

from ...common import *
from ...diagnostics.runtime_health import collect_runtime_health, format_runtime_health_report
from ...dialogs import *
from ...ui.theme import apply_dialog_light_palette
from ...widgets import *


class AdvancedReviewCoreHelpersMixin:
    """Split section for AdvancedReviewOpsMixin: core_helpers."""

    def add_history(self, message: str) -> None:
        try:
            state_index = None
            if hasattr(self, "record_history_state"):
                try:
                    state_index = self.record_history_state(str(message))
                except Exception:
                    logging.exception("history state record failed")
            panel = getattr(self, "history_panel", None)
            if panel is not None:
                if hasattr(panel, "populate_from_states") and hasattr(self, "active_doc") and self.active_doc() is not None:
                    self.refresh_history_panel_from_doc()
                else:
                    panel.add_history(str(message), state_index)
            if hasattr(self, "_update_actions"):
                self._update_actions()
        except Exception:
            logging.exception("history add failed")

    def _show_text_report_dialog(self, title: str, report: str, default_name: str) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.resize(860, 660)
        apply_dialog_light_palette(dialog)
        header = QLabel(title)
        header.setProperty("dialogTitle", "1")
        edit = QPlainTextEdit()
        edit.setReadOnly(True)
        edit.setPlainText(report)
        save_btn = QPushButton("TXT 저장")
        save_btn.setProperty("dialogPrimary", "1")
        close_btn = QPushButton("닫기")

        def save_report() -> None:
            out, _ = QFileDialog.getSaveFileName(self, f"{title} 저장", default_name, "텍스트 파일 (*.txt)")
            if out:
                try:
                    from ..review_security_parts.output_integrity import write_new_report
                    write_new_report(Path(out), report)
                    QMessageBox.information(self, "보고서 저장", f"저장 완료:\n{out}")
                except Exception as exc:
                    QMessageBox.critical(self, "보고서 저장 실패", str(exc))

        save_btn.clicked.connect(save_report)
        close_btn.clicked.connect(dialog.accept)
        btns = QHBoxLayout()
        btns.addStretch(1)
        btns.addWidget(save_btn)
        btns.addWidget(close_btn)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        layout.addWidget(header)
        layout.addWidget(edit, 1)
        layout.addLayout(btns)
        apply_dialog_light_palette(dialog)
        dialog.exec()

    def _page_indexes_default(self) -> list[int] | None:
        doc = self.active_doc()
        if doc is None:
            return None
        if hasattr(self, "_choose_page_indexes"):
            return self._choose_page_indexes("적용 페이지 범위", default=f"1-{doc.page_count}")
        return list(range(doc.page_count))
