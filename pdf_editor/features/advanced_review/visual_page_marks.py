from __future__ import annotations

import string

from ...common import *
from ...diagnostics.runtime_health import collect_runtime_health, format_runtime_health_report
from ...dialogs import *
from ...ui.theme import apply_dialog_light_palette
from ...widgets import *


class AdvancedReviewVisualPageMarksMixin:
    """Split section for AdvancedReviewOpsMixin: visual_page_marks."""

    def compare_pdf_visual_report(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        other_path_str, _ = QFileDialog.getOpenFileName(self, "시각 비교할 PDF 선택", "", "PDF 파일 (*.pdf)")
        if not other_path_str:
            return
        try:
            other_path = Path(other_path_str)
            with fitz.open(other_path) as other:
                max_pages = max(doc.page_count, other.page_count)
                diff_lines = []
                progress = QProgressDialog("페이지별 이미지 비교 중...", "취소", 0, max_pages, self)
                progress.setWindowTitle(APP_NAME); progress.setMinimumDuration(500)
                for i in range(max_pages):
                    progress.setValue(i); QApplication.processEvents()
                    if progress.wasCanceled(): break
                    if i >= doc.page_count or i >= other.page_count:
                        diff_lines.append(f"{i+1}쪽: 한쪽 문서에만 존재")
                        continue
                    p1 = doc.doc.load_page(i); p2 = other.load_page(i)
                    zoom = 0.35
                    pix1 = p1.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
                    pix2 = p2.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
                    if pix1.width != pix2.width or pix1.height != pix2.height:
                        diff_lines.append(f"{i+1}쪽: 렌더링 크기 차이")
                        continue
                    b1 = pix1.samples; b2 = pix2.samples
                    if hashlib.sha256(b1).digest() != hashlib.sha256(b2).digest():
                        step = max(1, len(b1)//50000)
                        sample_len = max(1, len(range(0, len(b1), step)))
                        diff = sum(1 for j in range(0, len(b1), step) if b1[j] != b2[j])
                        pct = diff / sample_len * 100.0
                        diff_lines.append(f"{i+1}쪽: 이미지 차이 의심(sample {pct:.2f}%)")
                progress.setValue(max_pages)
            lines = ["Sunrise PDF Editor 페이지별 이미지 비교 리포트", f"기준 PDF: {doc.file_name}", f"비교 PDF: {Path(other_path_str).name}", f"생성 시각: {datetime.now().isoformat(timespec='seconds')}", "", f"차이 의심 페이지: {len(diff_lines)}개"]
            lines.extend(diff_lines or ["시각 렌더링 해시 기준 차이가 발견되지 않았습니다."])
            lines.append("")
            lines.append("주의: 저해상도 렌더링 기반 보조 비교입니다. 최종 제출 전 중요 페이지는 육안 확인이 필요합니다.")
            self._show_text_report_dialog("페이지별 이미지 비교", "\n".join(lines), f"{doc.path.stem}_visual_compare.txt")
            self.add_history("페이지별 이미지 비교")
        except Exception as exc:
            QMessageBox.critical(self, "페이지별 이미지 비교 실패", str(exc))

    @staticmethod
    def _visual_mark_alignment(position: str) -> int:
        if "우측" in position:
            return 2
        if "중앙" in position:
            return 1
        return 0

    @staticmethod
    def _visual_mark_band(rect: fitz.Rect, position: str, font_size: float, margin: float = 30.0) -> fitz.Rect:
        horizontal_margin = max(18.0, float(margin))
        band_height = max(24.0, float(font_size) * 2.4)
        if "상단" in position:
            y0 = rect.y0 + 12.0
            y1 = min(rect.y1, y0 + band_height)
        else:
            y1 = rect.y1 - 12.0
            y0 = max(rect.y0, y1 - band_height)
        return fitz.Rect(rect.x0 + horizontal_margin, y0, rect.x1 - horizontal_margin, y1)

    @staticmethod
    def _format_visual_mark_template(template: str, values: dict[str, object], allowed: set[str]) -> str:
        formatter = string.Formatter()
        for _literal, field_name, _format_spec, _conversion in formatter.parse(template):
            if field_name is None:
                continue
            root_name = field_name.split(".", 1)[0].split("[", 1)[0]
            if root_name not in allowed:
                raise ValueError(
                    f"지원하지 않는 변수입니다: {{{field_name}}}. 사용 가능 변수: "
                    + ", ".join(f"{{{name}}}" for name in sorted(allowed))
                )
        return template.format(**values)

    def insert_page_numbers(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        dialog = QDialog(self); dialog.setWindowTitle("페이지 번호 삽입"); dialog.resize(520, 350)
        apply_dialog_light_palette(dialog)
        pattern_edit = QLineEdit("{page} / {total}")
        start_spin = QSpinBox(); start_spin.setRange(0, 999999); start_spin.setValue(1)
        size_spin = QDoubleSpinBox(); size_spin.setRange(6, 72); size_spin.setValue(10)
        pos_combo = QComboBox(); pos_combo.addItems(["하단 중앙", "하단 우측", "하단 좌측", "상단 중앙", "상단 우측", "상단 좌측"])
        preview = QLabel(); preview.setWordWrap(True); preview.setMinimumHeight(62); preview.setProperty("dialogPreviewBox", "1")
        def refresh_preview(*_args) -> None:
            try:
                value = self._format_visual_mark_template(
                    pattern_edit.text(),
                    {"page": int(start_spin.value()), "total": max(1, doc.page_count), "real_page": 1, "real_total": doc.page_count},
                    {"page", "total", "real_page", "real_total"},
                )
                preview.setText(f"미리보기: {value.replace(' ', '·')}")
            except Exception as exc:
                preview.setText(f"형식 오류: {exc}")
        pattern_edit.textChanged.connect(refresh_preview); start_spin.valueChanged.connect(refresh_preview); pos_combo.currentTextChanged.connect(refresh_preview); size_spin.valueChanged.connect(refresh_preview)
        ok_btn = QPushButton("미리보기대로 삽입"); ok_btn.setProperty("dialogPrimary", "1")
        cancel_btn = QPushButton("취소"); ok_btn.clicked.connect(dialog.accept); cancel_btn.clicked.connect(dialog.reject)
        form = QGridLayout(); form.setHorizontalSpacing(10); form.setVerticalSpacing(8)
        form.addWidget(QLabel("번호 형식"),0,0); form.addWidget(pattern_edit,0,1); form.addWidget(QLabel("시작 번호"),1,0); form.addWidget(start_spin,1,1); form.addWidget(QLabel("글자 크기"),2,0); form.addWidget(size_spin,2,1); form.addWidget(QLabel("위치"),3,0); form.addWidget(pos_combo,3,1)
        btns = QHBoxLayout(); btns.addStretch(1); btns.addWidget(ok_btn); btns.addWidget(cancel_btn)
        guide_lbl = QLabel("사용 가능 변수: {page}, {total}, {real_page}, {real_total}")
        guide_lbl.setProperty("dialogInfoBox", "1")
        layout = QVBoxLayout(dialog); layout.setContentsMargins(16, 14, 16, 14); layout.setSpacing(10)
        layout.addWidget(guide_lbl); layout.addLayout(form); layout.addWidget(preview); layout.addLayout(btns)
        refresh_preview()
        apply_dialog_light_palette(dialog)
        if dialog.exec() != QDialog.DialogCode.Accepted: return
        indexes = self._page_indexes_default()
        if indexes is None: return
        try:
            total = len(indexes)
            size = float(size_spin.value())
            position = pos_combo.currentText()
            prepared: list[tuple[int, fitz.Rect, str]] = []
            for order, page_index in enumerate(indexes):
                page = doc.doc.load_page(page_index)
                num = int(start_spin.value()) + order
                text = self._format_visual_mark_template(
                    pattern_edit.text(),
                    {"page": num, "total": total, "real_page": page_index + 1, "real_total": doc.page_count},
                    {"page", "total", "real_page", "real_total"},
                )
                prepared.append((page_index, self._visual_mark_band(page.rect, position, size), text))
            self.save_snapshot()
            try:
                for page_index, band, text in prepared:
                    insert_pdf_textbox(
                        doc.doc.load_page(page_index), band, text, fontsize=size, color=(0, 0, 0),
                        align=self._visual_mark_alignment(position), overlay=True,
                    )
            except Exception:
                if hasattr(self, "restore_last_snapshot_for_safety"):
                    self.restore_last_snapshot_for_safety("페이지 번호 삽입 실패 안전 복원")
                raise
            self._set_dirty(True); self.render_current_page(immediate=True); self.add_history("페이지 번호 삽입")
        except Exception as exc:
            QMessageBox.critical(self, "페이지 번호 삽입 실패", str(exc))

    def insert_header_footer(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        dialog = QDialog(self); dialog.setWindowTitle("머리말/꼬리말 삽입"); dialog.resize(560, 370)
        apply_dialog_light_palette(dialog)
        text_edit = QLineEdit("{filename} | {date} | {page}/{total}")
        size_spin = QDoubleSpinBox(); size_spin.setRange(6,72); size_spin.setValue(9)
        pos_combo = QComboBox(); pos_combo.addItems(["상단 좌측", "상단 중앙", "상단 우측", "하단 좌측", "하단 중앙", "하단 우측"])
        preview = QLabel(); preview.setWordWrap(True); preview.setMinimumHeight(70); preview.setProperty("dialogPreviewBox", "1")
        def refresh_preview(*_args) -> None:
            try:
                sample = self._format_visual_mark_template(
                    text_edit.text(),
                    {"filename": doc.file_name, "date": datetime.now().strftime("%Y-%m-%d"), "page": 1, "total": doc.page_count},
                    {"filename", "date", "page", "total"},
                )
                preview.setText(f"미리보기: {sample.replace(' ', '·')}")
            except Exception as exc:
                preview.setText(f"형식 오류: {exc}")
        text_edit.textChanged.connect(refresh_preview); size_spin.valueChanged.connect(refresh_preview); pos_combo.currentTextChanged.connect(refresh_preview)
        ok_btn = QPushButton("미리보기대로 삽입"); ok_btn.setProperty("dialogPrimary", "1")
        cancel_btn = QPushButton("취소"); ok_btn.clicked.connect(dialog.accept); cancel_btn.clicked.connect(dialog.reject)
        form = QGridLayout(); form.setHorizontalSpacing(10); form.setVerticalSpacing(8)
        form.addWidget(QLabel("문구"),0,0); form.addWidget(text_edit,0,1); form.addWidget(QLabel("글자 크기"),1,0); form.addWidget(size_spin,1,1); form.addWidget(QLabel("위치"),2,0); form.addWidget(pos_combo,2,1)
        guide_lbl = QLabel("사용 가능 변수: {filename}, {date}, {page}, {total}")
        guide_lbl.setProperty("dialogInfoBox", "1")
        layout = QVBoxLayout(dialog); layout.setContentsMargins(16, 14, 16, 14); layout.setSpacing(10)
        layout.addWidget(guide_lbl); layout.addLayout(form); layout.addWidget(preview); btns=QHBoxLayout(); btns.addStretch(1); btns.addWidget(ok_btn); btns.addWidget(cancel_btn); layout.addLayout(btns)
        refresh_preview()
        apply_dialog_light_palette(dialog)
        if dialog.exec() != QDialog.DialogCode.Accepted: return
        indexes = self._page_indexes_default()
        if indexes is None: return
        try:
            today = datetime.now().strftime("%Y-%m-%d")
            size = float(size_spin.value())
            position = pos_combo.currentText()
            prepared: list[tuple[int, fitz.Rect, str]] = []
            for page_index in indexes:
                page = doc.doc.load_page(page_index)
                text = self._format_visual_mark_template(
                    text_edit.text(),
                    {"filename": doc.file_name, "date": today, "page": page_index + 1, "total": doc.page_count},
                    {"filename", "date", "page", "total"},
                )
                prepared.append((page_index, self._visual_mark_band(page.rect, position, size), text))
            self.save_snapshot()
            try:
                for page_index, band, text in prepared:
                    insert_pdf_textbox(
                        doc.doc.load_page(page_index), band, text, fontsize=size, color=(0, 0, 0),
                        align=self._visual_mark_alignment(position), overlay=True,
                    )
            except Exception:
                if hasattr(self, "restore_last_snapshot_for_safety"):
                    self.restore_last_snapshot_for_safety("머리말/꼬리말 삽입 실패 안전 복원")
                raise
            self._set_dirty(True); self.render_current_page(immediate=True); self.add_history("머리말/꼬리말 삽입")
        except Exception as exc:
            QMessageBox.critical(self, "머리말/꼬리말 삽입 실패", str(exc))
