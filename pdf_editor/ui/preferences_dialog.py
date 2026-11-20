from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .theme import apply_dialog_light_palette, get_current_theme_mode


class ProfessionalSettingsDialog(QDialog):
    def __init__(self, values: dict, parent=None) -> None:
        super().__init__(parent)
        apply_dialog_light_palette(self)
        self.setWindowTitle("Sunrise PDF Editor 설정")
        self.resize(680, 500)
        self._open_shortcuts = False

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)
        intro = QLabel("문서 편집 환경, 화면 테마(라이트/다크 모드), 온맵 렌더링 방식을 설정합니다.")
        intro.setProperty("dialogTitle", "1")
        intro.setWordWrap(True)
        root.addWidget(intro)

        tabs = QTabWidget(self)
        root.addWidget(tabs, 1)

        general = QWidget()
        general_form = QFormLayout(general)
        general_form.setContentsMargins(14, 14, 14, 14)
        general_form.setSpacing(10)
        general_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)

        self.theme_combo = QComboBox()
        self.theme_combo.addItem("라이트 모드 (Professional Blue Light)", "light")
        self.theme_combo.addItem("다크 모드 (Professional Blue Dark)", "dark")
        current_theme = str(values.get("theme_mode") or get_current_theme_mode() or "light").strip().lower()
        self.theme_combo.setCurrentIndex(max(0, self.theme_combo.findData(current_theme)))

        self.mode_combo = QComboBox()
        self.mode_combo.addItem("전문가 모드 (모든 탭 표시)", "expert")
        self.mode_combo.addItem("초보자 모드 (핵심 편집 탭 중심)", "beginner")
        self.mode_combo.setCurrentIndex(max(0, self.mode_combo.findData(values.get("ui_mode", "expert"))))

        self.ribbon_check = QCheckBox("프로그램 시작 시 상단 리본 메뉴 펼치기")
        self.ribbon_check.setChecked(bool(values.get("ribbon_visible", True)))
        self.restore_layout_check = QCheckBox("마지막 패널 폭과 좌측 탐색 탭 구성을 복원")
        self.restore_layout_check.setChecked(bool(values.get("restore_layout", True)))

        general_form.addRow("화면 테마", self.theme_combo)
        general_form.addRow("사용 모드", self.mode_combo)
        general_form.addRow("리본 메뉴", self.ribbon_check)
        general_form.addRow("작업공간", self.restore_layout_check)
        tabs.addTab(general, "일반 및 테마")

        render = QWidget()
        render_layout = QVBoxLayout(render)
        render_layout.setContentsMargins(12, 12, 12, 12)
        render_layout.setSpacing(10)
        render_group = QGroupBox("PDFium 네이티브 렌더 백엔드")
        render_form = QFormLayout(render_group)
        render_form.setSpacing(8)
        self.backend_combo = QComboBox()
        self.backend_combo.addItem("자동 권장 — 일반 온맵은 격리 Host, 시큐어 온맵은 내부 DLL", "auto")
        self.backend_combo.addItem("내부 DLL 우선 — 단일 프로세스", "inprocess")
        self.backend_combo.addItem("격리 Host 우선 — 장애 격리", "outprocess")
        self.backend_combo.setCurrentIndex(max(0, self.backend_combo.findData(values.get("native_backend", "auto"))))
        self.secure_inprocess_check = QCheckBox("시큐어디스크 문서는 내부 DLL을 우선 사용")
        self.secure_inprocess_check.setChecked(bool(values.get("secure_prefer_inprocess", True)))
        self.fallback_check = QCheckBox("선택한 네이티브 백엔드 실패 시 다른 백엔드로 1회 폴백")
        self.fallback_check.setChecked(True)
        self.fallback_check.setEnabled(False)
        render_form.addRow("렌더 방식", self.backend_combo)
        render_form.addRow("시큐어 문서", self.secure_inprocess_check)
        render_form.addRow("장애 복구", self.fallback_check)
        render_layout.addWidget(render_group)
        caution = QLabel(
            "자동 권장 모드는 기존 온맵 성능과 장애 격리를 유지하면서, 시큐어디스크에서는 "
            "Sunrise_PDF_Editor.exe 내부의 SunriseRenderCore.dll을 우선 사용합니다."
        )
        caution.setWordWrap(True)
        caution.setObjectName("settingsHint")
        render_layout.addWidget(caution)
        render_layout.addStretch(1)
        tabs.addTab(render, "렌더링")

        shortcuts = QWidget()
        shortcuts_layout = QVBoxLayout(shortcuts)
        shortcuts_layout.setContentsMargins(14, 14, 14, 14)
        shortcuts_layout.setSpacing(10)
        shortcuts_layout.addWidget(QLabel("단축키 편집기에서 명령별 단축키를 검색하고 변경할 수 있습니다."))
        shortcut_button = QPushButton("단축키 편집기 열기")
        shortcut_button.clicked.connect(self._request_shortcuts)
        shortcuts_layout.addWidget(shortcut_button, 0, Qt.AlignmentFlag.AlignLeft)
        shortcuts_layout.addStretch(1)
        tabs.addTab(shortcuts, "단축키")

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        ok_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        cancel_btn = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        if ok_btn is not None:
            ok_btn.setText("저장")
            ok_btn.setProperty("dialogPrimary", "1")
        if cancel_btn is not None:
            cancel_btn.setText("취소")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        apply_dialog_light_palette(self)

    def _request_shortcuts(self) -> None:
        self._open_shortcuts = True
        self.accept()

    @property
    def open_shortcuts_requested(self) -> bool:
        return bool(self._open_shortcuts)

    def values(self) -> dict:
        return {
            "theme_mode": str(self.theme_combo.currentData() or "light"),
            "ui_mode": str(self.mode_combo.currentData() or "expert"),
            "ribbon_visible": bool(self.ribbon_check.isChecked()),
            "restore_layout": bool(self.restore_layout_check.isChecked()),
            "native_backend": str(self.backend_combo.currentData() or "auto"),
            "secure_prefer_inprocess": bool(self.secure_inprocess_check.isChecked()),
        }
