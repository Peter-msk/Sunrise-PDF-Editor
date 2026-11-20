from __future__ import annotations

import os
import re

from ..secure_io import close_document_source, open_secure_pdf, secure_path_key
from ..ui.theme import apply_dialog_light_palette
from .merge_list import PdfMergeListWidget
from .shared import *
from .shared import _parent_settings, _settings_values


class MergePdfDialog(QDialog):
    def __init__(self, parent: QWidget | None = None, initial_files: list[str] | None = None) -> None:
        if isinstance(parent, (list, tuple, set)) and initial_files is None:
            initial_files, parent = list(parent), None
        super().__init__(parent)
        self.settings = _parent_settings(parent)
        self._known_paths_by_label: dict[str, str] = {}
        self._known_paths_by_name: dict[str, str] = {}
        self._auto_output_path: str = ""
        self.setWindowTitle("PDF 병합")
        self.resize(760, 540)
        self.setMinimumSize(600, 400)
        self.setAcceptDrops(True)
        apply_dialog_light_palette(self)

        self.file_list = PdfMergeListWidget(self)
        self.file_list.pdfFilesDropped.connect(self._add_paths)
        self.file_list.orderChanged.connect(self._refresh_summary)
        self.list_widget = self.file_list

        button_col = QVBoxLayout()
        button_col.setSpacing(6)
        specs = [
            ("파일 추가", self.add_files, True),
            ("폴더 추가", self.add_folder, False),
            ("열린 문서 추가", self.add_open_files, False),
            ("선택 제거", self.remove_selected, False),
            ("위로", self.move_up, False),
            ("아래로", self.move_down, False),
            ("이름순 정렬", self.sort_by_name, False),
            ("전체 비우기", self.clear_all, False),
        ]
        for label, slot, is_primary in specs:
            btn = QPushButton(label)
            if is_primary:
                btn.setProperty("dialogPrimary", "1")
            btn.clicked.connect(slot)
            button_col.addWidget(btn)
        button_col.addStretch(1)

        self.summary_label = QLabel("병합 대상: 0개 파일 (총 0쪽)")
        self.summary_label.setProperty("dialogSection", "1")
        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText("병합 결과 PDF 저장 경로 (.pdf) — 미입력 시 자동 지정")
        browse_btn = QPushButton("저장 위치")
        browse_btn.clicked.connect(self.choose_output)

        output_layout = QHBoxLayout()
        output_layout.setSpacing(8)
        output_layout.addWidget(QLabel("결과 파일:"))
        output_layout.addWidget(self.output_edit, 1)
        output_layout.addWidget(browse_btn)

        self.open_after_check = QCheckBox("병합 완료 후 결과 PDF를 편집기에서 바로 열기")
        self.open_after_check.setChecked(True)
        ok_btn = QPushButton("병합 실행")
        ok_btn.setProperty("dialogPrimary", "1")
        cancel_btn = QPushButton("취소")
        ok_btn.clicked.connect(self.accept)
        cancel_btn.clicked.connect(self.reject)

        bottom = QHBoxLayout()
        bottom.addWidget(self.open_after_check)
        bottom.addStretch(1)
        bottom.addWidget(ok_btn)
        bottom.addWidget(cancel_btn)

        main = QVBoxLayout(self)
        main.setContentsMargins(16, 14, 16, 14)
        main.setSpacing(10)
        info = QLabel("병합할 PDF를 2개 이상 추가하거나 이 창으로 드래그하세요. 목록 항목을 마우스로 끌어 병합 순서를 바꿀 수 있습니다.")
        info.setProperty("dialogInfoBox", "1")
        info.setWordWrap(True)
        main.addWidget(info)
        main.addWidget(self.summary_label)

        center = QHBoxLayout()
        center.setSpacing(10)
        center.addWidget(self.file_list, 1)
        center.addLayout(button_col)
        main.addLayout(center, 1)
        main.addLayout(output_layout)
        main.addLayout(bottom)

        try:
            geometry = self.settings.value("merge/dialog_geometry") if self.settings is not None else None
            if geometry:
                self.restoreGeometry(geometry)
        except Exception:
            pass

        seed_files = list(initial_files) if initial_files else (self._collect_parent_open_files() if parent is not None else [])
        if seed_files:
            self._add_paths(seed_files)
        apply_dialog_light_palette(self)

    def dragEnterEvent(self, event) -> None:  # type: ignore[override]
        if PdfMergeListWidget._has_droppable_urls(event):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:  # type: ignore[override]
        if PdfMergeListWidget._has_droppable_urls(event):
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:  # type: ignore[override]
        paths = PdfMergeListWidget._pdf_paths_from_event(event)
        if paths:
            self._add_paths(paths, self.file_list.count())
            event.acceptProposedAction()
            return
        super().dropEvent(event)

    @staticmethod
    def _normalize_key(path_str: str) -> str:
        raw = str(path_str or "").strip()
        if not raw:
            return ""
        try:
            return secure_path_key(raw)
        except Exception:
            return os.path.normcase(os.path.abspath(raw))

    def _collect_parent_open_files(self) -> list[str]:
        parent = self.parentWidget()
        if parent is None:
            return []
        out: list[str] = []
        for doc in getattr(parent, "work_docs", []) or []:
            p = getattr(doc, "raw_source_path", None) or getattr(doc, "path", None) or getattr(doc, "file_path", None)
            if p and str(p).strip():
                out.append(str(p))
        return out

    def _probe_page_count(self, path_str: str) -> int:
        parent = self.parentWidget()
        key = self._normalize_key(path_str)
        if parent is not None:
            for doc in getattr(parent, "work_docs", []) or []:
                p = getattr(doc, "raw_source_path", None) or getattr(doc, "path", None) or getattr(doc, "file_path", None)
                if p and self._normalize_key(str(p)) == key:
                    try:
                        return int(getattr(doc, "page_count", 0) or len(doc.doc))
                    except Exception:
                        pass
        try:
            with fitz.open(path_str) as src:
                return -1 if getattr(src, "needs_pass", False) else int(src.page_count)
        except Exception as first_exc:
            try:
                res = open_secure_pdf(path_str, normal_error=first_exc)
                try:
                    return -1 if getattr(res.document, "needs_pass", False) else int(res.document.page_count)
                finally:
                    try:
                        res.document.close()
                    except Exception:
                        pass
                    close_document_source(res.source)
            except Exception:
                return 0

    def _suggest_safe_output_path(self, out_dir: Path, first_stem: str = "") -> str:
        forbidden = set(self._existing_paths()) | {self._normalize_key(p) for p in self._collect_parent_open_files()}
        base_stem = f"{first_stem}_merged" if first_stem else "merged"
        candidate = out_dir / f"{base_stem}.pdf"
        idx = 1
        while True:
            try:
                cand_exists = candidate.exists()
            except Exception:
                cand_exists = False
            if self._normalize_key(str(candidate)) not in forbidden and not cand_exists:
                return str(candidate)
            candidate = out_dir / f"{base_stem}_{idx:02d}.pdf"
            idx += 1

    def _resolve_item_path(self, item: QListWidgetItem | None) -> str:
        if item is None:
            return ""
        raw = str(item.data(Qt.ItemDataRole.UserRole) or item.toolTip() or "").strip()
        if raw:
            return raw
        label = str(item.text() or "").strip()
        if label in self._known_paths_by_label:
            return self._known_paths_by_label[label]
        cleaned = re.sub(r"\s*\((?:\d+쪽|암호문서)\)\s*$", "", re.sub(r"^\d+\.\s*", "", label)).strip()
        return self._known_paths_by_name.get(cleaned, "")

    def _refresh_summary(self) -> None:
        total_pages = 0
        count = self.file_list.count()
        for idx in range(count):
            item = self.file_list.item(idx)
            if item is None:
                continue
            raw = self._resolve_item_path(item)
            if raw:
                item.setData(Qt.ItemDataRole.UserRole, raw)
                item.setToolTip(raw)
                self._known_paths_by_name[Path(raw).name] = raw
            pages = item.data(Qt.ItemDataRole.UserRole + 1)
            if pages is None and raw:
                pages = self._probe_page_count(raw)
                item.setData(Qt.ItemDataRole.UserRole + 1, pages)
            name = Path(raw).name if raw else item.text()
            badge = f" ({pages}쪽)" if isinstance(pages, int) and pages > 0 else (" (암호문서)" if isinstance(pages, int) and pages < 0 else "")
            if isinstance(pages, int) and pages > 0:
                total_pages += pages
            label = f"{idx + 1:02d}. {name}{badge}"
            item.setText(label)
            if raw:
                self._known_paths_by_label[label] = raw
        self.summary_label.setText(f"병합 대상: {count}개 파일 (총 {total_pages}쪽)")

    def _existing_paths(self) -> set[str]:
        return {
            self._normalize_key(val)
            for i in range(self.file_list.count())
            if (val := self._resolve_item_path(self.file_list.item(i)))
        }

    def _add_paths(self, paths: list[str], insert_row: int = -1, *, allow_existing: bool = False) -> None:
        existing = self._existing_paths()
        seen_in_batch: set[str] = set()
        row = self.file_list.count() if int(insert_row) < 0 else max(0, min(int(insert_row), self.file_list.count()))
        added: list[Path] = []
        for raw in paths:
            raw_str = str(raw or "").strip()
            path = Path(raw_str) if raw_str else None
            if path is None or path.suffix.lower() != ".pdf":
                continue
            key = self._normalize_key(raw_str)
            if not key or (not allow_existing and (key in existing or key in seen_in_batch)):
                continue
            pages = self._probe_page_count(raw_str)
            item = QListWidgetItem(path.name)
            item.setToolTip(raw_str)
            item.setData(Qt.ItemDataRole.UserRole, raw_str)
            item.setData(Qt.ItemDataRole.UserRole + 1, pages)
            self._known_paths_by_name[path.name] = raw_str
            self.file_list.insertItem(row, item)
            row += 1
            existing.add(key)
            seen_in_batch.add(key)
            added.append(path)
        self._refresh_summary()
        if added:
            _settings_values(self.settings, {MERGE_INPUT_DIR_KEY: str(added[-1].parent)})
            current_out = self.output_edit.text().strip()
            input_keys = {self._normalize_key(p) for p in self.merge_paths()}
            if not current_out or (current_out == self._auto_output_path and self._normalize_key(current_out) in input_keys):
                all_paths = self.merge_paths()
                first_path = Path(all_paths[0]) if all_paths else added[0]
                self._auto_output_path = self._suggest_safe_output_path(first_path.parent, first_path.stem)
                self.output_edit.setText(self._auto_output_path)

    def _default_input_dir(self) -> str:
        if self.settings is not None:
            for key in (MERGE_INPUT_DIR_KEY, "file/open_last_dir"):
                val = str(self.settings.value(key, "", str) or "").strip()
                if val:
                    return val
        open_files = self._collect_parent_open_files()
        return str(Path(open_files[-1]).parent) if open_files else ""

    def add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "병합할 PDF 추가", self._default_input_dir(), "PDF 파일 (*.pdf)")
        if not paths:
            return
        existing = self._existing_paths()
        normalized = [self._normalize_key(p) for p in paths if str(p).strip()]
        self._add_paths(paths, self.file_list.count(), allow_existing=bool(normalized and all(k in existing for k in normalized)))

    def add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "PDF가 들어있는 폴더 선택", self._default_input_dir())
        if not folder:
            return
        paths = [str(p) for p in sorted(Path(folder).rglob("*.pdf"))]
        if not paths:
            QMessageBox.information(self, "PDF 병합", "선택한 폴더에서 PDF 파일을 찾지 못했습니다.")
            return
        self._add_paths(paths, self.file_list.count())

    def add_open_files(self) -> None:
        open_files = self._collect_parent_open_files()
        if not open_files:
            QMessageBox.information(self, "PDF 병합", "현재 편집기에 열려 있는 PDF 문서가 없습니다.")
            return
        before = self.file_list.count()
        self._add_paths(open_files, self.file_list.count())
        if self.file_list.count() == before:
            QMessageBox.information(self, "PDF 병합", "열려 있는 PDF 문서가 이미 병합 목록에 모두 포함되어 있습니다.")

    def remove_selected(self) -> None:
        for item in sorted(self.file_list.selectedItems(), key=lambda it: self.file_list.row(it), reverse=True):
            self.file_list.takeItem(self.file_list.row(item))
        self._refresh_summary()

    def clear_all(self) -> None:
        self.file_list.clear()
        self._refresh_summary()

    def move_up(self) -> None:
        rows = sorted({self.file_list.row(item) for item in self.file_list.selectedItems()})
        for row in rows:
            if row > 0:
                item = self.file_list.takeItem(row)
                self.file_list.insertItem(row - 1, item)
                item.setSelected(True)
        if rows:
            self.file_list.setCurrentRow(max(0, rows[0] - 1))
        self._refresh_summary()

    def move_down(self) -> None:
        rows = sorted({self.file_list.row(item) for item in self.file_list.selectedItems()}, reverse=True)
        for row in rows:
            if row < self.file_list.count() - 1:
                item = self.file_list.takeItem(row)
                self.file_list.insertItem(row + 1, item)
                item.setSelected(True)
        if rows:
            self.file_list.setCurrentRow(min(self.file_list.count() - 1, rows[0] + 1))
        self._refresh_summary()

    def sort_by_name(self) -> None:
        paths = sorted(self.merge_paths(), key=lambda p: Path(p).name.casefold())
        self.file_list.clear()
        self._add_paths(paths, allow_existing=True)

    def choose_output(self) -> None:
        last_dir = str(self.settings.value(MERGE_OUTPUT_DIR_KEY, "", str) or "") if self.settings is not None else ""
        current = self.output_edit.text().strip()
        if not current:
            paths = self.merge_paths()
            current = (
                self._suggest_safe_output_path(Path(last_dir) if last_dir else Path(paths[0]).parent, Path(paths[0]).stem)
                if paths
                else (str(Path(last_dir) / "merged.pdf") if last_dir else "merged.pdf")
            )
        path, _ = QFileDialog.getSaveFileName(self, "병합 결과 저장", current, "PDF 파일 (*.pdf)")
        if path:
            if not path.lower().endswith(".pdf"):
                path += ".pdf"
            self.output_edit.setText(path)
            _settings_values(self.settings, {MERGE_OUTPUT_DIR_KEY: str(Path(path).parent)})

    def merge_paths(self) -> list[str]:
        return [raw for i in range(self.file_list.count()) if (raw := self._resolve_item_path(self.file_list.item(i)))]

    def files(self) -> list[str]:
        return self.merge_paths()

    def output_path(self) -> str:
        raw = self.output_edit.text().strip()
        if not raw:
            paths = self.merge_paths()
            return self._suggest_safe_output_path(Path(paths[0]).parent, Path(paths[0]).stem) if paths else ""
        if not raw.lower().endswith(".pdf"):
            raw += ".pdf"
        p = Path(raw)
        if not p.is_absolute():
            paths = self.merge_paths()
            p = (Path(paths[0]).parent if paths else Path.home()) / p
        return str(p)

    def open_after_create(self) -> bool:
        return bool(self.open_after_check.isChecked())

    def done(self, result: int) -> None:  # type: ignore[override]
        try:
            _settings_values(self.settings, {"merge/dialog_geometry": self.saveGeometry()})
        except Exception:
            pass
        super().done(result)

    def accept(self) -> None:
        if len(self.merge_paths()) < 2:
            self.add_files()
        if len(self.merge_paths()) < 2:
            QMessageBox.warning(self, "PDF 병합", "병합할 PDF를 2개 이상 추가하세요.")
            return
        out = self.output_path()
        if not out:
            self.choose_output()
            out = self.output_path()
        if not out:
            QMessageBox.warning(self, "PDF 병합", "병합 결과 저장 위치를 지정하세요.")
            return
        output_key = self._normalize_key(out)
        forbidden_keys = {self._normalize_key(p) for p in self.merge_paths()} | {self._normalize_key(p) for p in self._collect_parent_open_files()}
        if output_key in forbidden_keys:
            out_path = Path(out)
            out = self._suggest_safe_output_path(out_path.parent, out_path.stem)
        self.output_edit.setText(out)
        _settings_values(self.settings, {MERGE_OUTPUT_DIR_KEY: str(Path(out).parent)})
        super().accept()
