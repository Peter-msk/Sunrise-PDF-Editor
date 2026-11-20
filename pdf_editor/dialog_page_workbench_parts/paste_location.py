from __future__ import annotations

from ..common import *
from ..ui.theme import apply_dialog_light_palette


class PagePasteLocationDialog(QDialog):
    """Choose the insertion position for Ctrl+V page clipboard paste."""

    _OPTIONS = [
        ("선택/현재 페이지 앞", "before"),
        ("선택/현재 페이지 뒤", "after"),
        ("PDF 맨 앞", "start"),
        ("PDF 맨 끝", "end"),
    ]

    def __init__(self, clipboard_label: str, target_label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("페이지 붙여넣기 위치 선택")
        self.resize(560, 330)
        self.setMinimumWidth(500)
        apply_dialog_light_palette(self)

        info = QLabel("복사한 PDF 페이지를 어디에 붙여넣을지 선택하세요.")
        info.setProperty("dialogTitle", "1")
        info.setWordWrap(True)

        clip_title = QLabel("복사본")
        clip_title.setProperty("dialogSection", "1")
        clip = QLabel(str(clipboard_label or "복사된 페이지 있음"))
        clip.setProperty("dialogPreviewBox", "1")
        clip.setWordWrap(True)
        clip.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        target_title = QLabel("대상 PDF")
        target_title.setProperty("dialogSection", "1")
        target = QLabel(str(target_label or "대상 PDF"))
        target.setProperty("dialogPreviewBox", "1")
        target.setWordWrap(True)
        target.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self.location_combo = QComboBox()
        for label, value in self._OPTIONS:
            self.location_combo.addItem(label, value)
        self.location_combo.setCurrentIndex(1)

        guide = QLabel(
            "대상 PDF에서 여러 페이지가 선택되어 있으면, 앞 삽입은 첫 선택 페이지 앞에 들어가고 "
            "뒤 삽입은 마지막 선택 페이지 뒤에 들어갑니다.\n원본 PDF 파일은 훼손되지 않고 현재 작업본에만 반영됩니다."
        )
        guide.setWordWrap(True)
        guide.setProperty("dialogInfoBox", "1")

        ok_btn = QPushButton("붙여넣기")
        ok_btn.setProperty("dialogPrimary", "1")
        cancel_btn = QPushButton("취소")
        ok_btn.clicked.connect(self.accept)
        cancel_btn.clicked.connect(self.reject)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(ok_btn)
        buttons.addWidget(cancel_btn)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        layout.addWidget(info)
        layout.addWidget(clip_title)
        layout.addWidget(clip)
        layout.addWidget(target_title)
        layout.addWidget(target)
        layout.addWidget(self.location_combo)
        layout.addWidget(guide)
        layout.addLayout(buttons)
        apply_dialog_light_palette(self)

    def location(self) -> str:
        value = self.location_combo.currentData()
        return str(value or "after")
