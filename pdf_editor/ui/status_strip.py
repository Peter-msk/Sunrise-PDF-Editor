from __future__ import annotations

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget


class RenderStatusStrip(QFrame):
    """Small operational strip using real document/backend state only."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("renderStatusStrip")
        self.setFixedHeight(28)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 1, 6, 1)
        layout.setSpacing(0)
        self._labels: dict[str, QLabel] = {}
        for key, text, emphasis in (
            ("backend", "렌더 대기", True),
            ("security", "일반 문서", False),
            ("page", "페이지 - / -", False),
            ("zoom", "배율 -", False),
            ("profile", "프로파일 -", False),
            ("generation", "세대 -", False),
        ):
            label = QLabel(text, self)
            label.setProperty("statusMetric", "1")
            label.setProperty("emphasis", "1" if emphasis else "0")
            self._labels[key] = label
            layout.addWidget(label, 0)
        layout.addStretch(1)

    def set_backend(self, backend: str) -> None:
        labels = {"inprocess": "내부 렌더 (Core)", "outprocess": "격리 렌더 (Host)", "error": "렌더 오류"}
        self._labels["backend"].setText(labels.get(str(backend or ""), "렌더 대기"))

    def set_document(self, doc=None) -> None:
        if doc is None:
            self._labels["security"].setText("일반 문서")
            self._labels["page"].setText("페이지 - / -")
            self._labels["zoom"].setText("배율 -")
            self._labels["profile"].setText("프로파일 -")
            self._labels["generation"].setText("세대 -")
            return
        secure = bool(getattr(doc, "is_secure_direct", False))
        self._labels["security"].setText("시큐어 직접 읽기" if secure else "일반 문서")
        self._labels["page"].setText(f"페이지 {int(getattr(doc, 'current_page', 0)) + 1} / {int(getattr(doc, 'page_count', 0))}")
        self._labels["zoom"].setText(f"배율 {int(float(getattr(doc, 'zoom', 1.0)) * 100)}%")
        self._labels["profile"].setText(f"프로파일 {str(getattr(doc, 'document_profile', 'standard') or 'standard')}")
        self._labels["generation"].setText(f"세대 {int(getattr(doc, 'render_generation', 0) or 0)}")
