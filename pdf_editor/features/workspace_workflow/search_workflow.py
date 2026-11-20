from __future__ import annotations

from ...common import *
from ...widgets import *
from ...dialogs import *

class WorkspaceSearchWorkflowMixin:
    """Workspace workflow responsibility: search_workflow."""

    def _recent_search_terms_key(self) -> str:
        return "workflow/recent_search_terms_v300"

    def recent_search_terms(self) -> list[str]:
        try:
            raw = self.settings.value(self._recent_search_terms_key(), "[]", str)
            data = json.loads(raw) if isinstance(raw, str) else []
            return [str(v) for v in data if str(v).strip()][:50]
        except Exception:
            return []

    def _save_recent_search_terms(self, terms: list[str]) -> None:
        existing = self.recent_search_terms()
        merged: list[str] = []
        for term in terms + existing:
            term = str(term).strip()
            if term and term not in merged:
                merged.append(term)
        self.settings.setValue(self._recent_search_terms_key(), json.dumps(merged[:50], ensure_ascii=False))

    def clear_recent_search_terms(self) -> None:
        self.settings.setValue(self._recent_search_terms_key(), "[]")
        self.add_history("최근 검색어 초기화")
        QMessageBox.information(self, "최근 검색어", "최근 검색어를 초기화했습니다.")

    def _search_options_dialog(self, title: str = "고급 검색") -> dict | None:
        recent = self.recent_search_terms()
        from ...ui.theme import apply_dialog_light_palette
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.resize(620, 520)
        apply_dialog_light_palette(dialog)
        terms_edit = QPlainTextEdit()
        terms_edit.setPlaceholderText("검색어를 줄마다 입력하세요.")
        if recent:
            terms_edit.setPlainText("\n".join(recent[:5]))
        exclude_edit = QLineEdit()
        exclude_edit.setPlaceholderText("제외어를 쉼표로 입력. 예: 임시, 예시")
        case_cb = QCheckBox("대소문자 구분")
        exact_cb = QCheckBox("정확히 일치 검색")
        highlight_cb = QCheckBox("검색 결과를 PDF 하이라이트 주석으로 표시")
        range_edit = QLineEdit(f"1-{self.active_doc().page_count if self.active_doc() else 1}")
        recent_label = QLabel("최근 검색어: " + (", ".join(recent[:8]) if recent else "없음"))
        recent_label.setWordWrap(True)
        ok_btn = QPushButton("실행")
        ok_btn.setProperty("dialogPrimary", "1")
        cancel_btn = QPushButton("취소")
        ok_btn.clicked.connect(dialog.accept)
        cancel_btn.clicked.connect(dialog.reject)
        grid = QGridLayout()
        grid.addWidget(QLabel("페이지 범위"), 0, 0)
        grid.addWidget(range_edit, 0, 1)
        grid.addWidget(QLabel("제외어"), 1, 0)
        grid.addWidget(exclude_edit, 1, 1)
        grid.addWidget(case_cb, 2, 0)
        grid.addWidget(exact_cb, 2, 1)
        grid.addWidget(highlight_cb, 3, 0, 1, 2)
        btns = QHBoxLayout(); btns.addStretch(1); btns.addWidget(ok_btn); btns.addWidget(cancel_btn)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("검색어"))
        layout.addWidget(terms_edit, 1)
        layout.addWidget(recent_label)
        layout.addLayout(grid)
        layout.addLayout(btns)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        doc = self.active_doc()
        if doc is None:
            return None
        terms = [line.strip() for line in terms_edit.toPlainText().splitlines() if line.strip()]
        excludes = [v.strip() for v in re.split(r"[,;\n]+", exclude_edit.text()) if v.strip()]
        indexes = self._parse_page_range_text(range_edit.text(), doc.page_count)
        if not terms or not indexes:
            QMessageBox.warning(self, title, "검색어와 페이지 범위를 확인하세요.")
            return None
        return {"terms": terms, "excludes": excludes, "indexes": indexes, "case_sensitive": case_cb.isChecked(), "exact": exact_cb.isChecked(), "highlight": highlight_cb.isChecked()}

    def _match_count_and_snippet(self, page_text: str, term: str, case_sensitive: bool, exact: bool, excludes: list[str]) -> tuple[int, str]:
        flags = 0 if case_sensitive else re.IGNORECASE
        for ex in excludes:
            if not ex:
                continue
            if re.search(re.escape(ex), page_text, flags):
                return 0, ""
        pattern = re.escape(term)
        if exact:
            # 영문/숫자는 단어 경계를 적용하고, 한글/기호 검색어는 부분 일치를 유지한다.
            if re.fullmatch(r"[A-Za-z0-9_ -]+", term):
                pattern = r"(?<!\w)" + re.escape(term) + r"(?!\w)"
        matches = list(re.finditer(pattern, page_text, flags))
        if not matches:
            return 0, ""
        first = matches[0]
        compact = page_text.replace("\r", " ").replace("\n", " ")
        start = max(0, first.start() - 70)
        end = min(len(compact), first.end() + 70)
        return len(matches), compact[start:end].strip()

    def _collect_search_rows(self, options: dict) -> list[dict]:
        doc = self.active_doc()
        if doc is None:
            return []
        rows: list[dict] = []
        terms = list(options.get("terms") or [])
        indexes = list(options.get("indexes") or [])
        excludes = list(options.get("excludes") or [])
        case_sensitive = bool(options.get("case_sensitive"))
        exact = bool(options.get("exact"))
        total = max(1, len(terms) * len(indexes))
        progress = QProgressDialog("고급 검색 중...", "취소", 0, total, self)
        progress.setWindowTitle(APP_NAME)
        progress.setMinimumDuration(500)
        step = 0
        # A TextPage is expensive to create. Build one per page and reuse it
        # across all terms, instead of rebuilding for each (term, page) pair.
        # Keep only one page in memory, and restore historical term-major
        # ordering for the UI, exports, and early-cancel partial results.
        ordered_rows: list[tuple[int, int, dict]] = []
        for page_order, page_index in enumerate(indexes):
            page = doc.doc.load_page(page_index)
            text_page = page.get_textpage()
            text = page.get_text("text", textpage=text_page) or ""
            for term_order, term in enumerate(terms):
                # QProgressDialog.setValue() may dispatch UI events itself.
                # Large PDFs with many terms previously pumped the event loop
                # once per (page, term), flooding the GUI and slowing search.
                # Bound input responsiveness to at most eight search operations,
                # while keeping all match results and cancellation semantics.
                if step % 8 == 0:
                    progress.setValue(step)
                    QApplication.processEvents()
                step += 1
                if progress.wasCanceled():
                    rows = [item[2] for item in sorted(ordered_rows, key=lambda item: (item[0], item[1]))]
                    return rows
                count, snippet = self._match_count_and_snippet(text, term, case_sensitive, exact, excludes)
                if count <= 0:
                    continue
                rects = []
                try:
                    from pdf_editor.search_match_geometry import matching_text_rectangles
                    rects = matching_text_rectangles(
                        page, term, case_sensitive=case_sensitive, exact=exact,
                        textpage=text_page,
                    )
                except Exception:
                    # Never point an exact/case-sensitive result at an
                    # unverified native substring rectangle.
                    rects = []
                rect_text = ""
                if rects:
                    r = fitz.Rect(rects[0])
                    rect_text = f"{r.x0:.1f},{r.y0:.1f},{r.x1:.1f},{r.y1:.1f}"
                ordered_rows.append((term_order, page_order, {
                    "term": term,
                    "page_index": page_index,
                    "page": page_index + 1,
                    "count": count,
                    "snippet": snippet,
                    "rect": rect_text,
                    "case_sensitive": "Y" if case_sensitive else "N",
                    "exact": "Y" if exact else "N",
                    "excludes": ", ".join(excludes),
                }))
        rows = [item[2] for item in sorted(ordered_rows, key=lambda item: (item[0], item[1]))]
        progress.setValue(total)
        self._last_search_results = rows
        self._save_recent_search_terms(terms)
        return rows

    def advanced_search_report(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        options = self._search_options_dialog("고급 검색")
        if not options:
            return
        rows = self._collect_search_rows(options)
        panel_results = [{"page_index": int(r["page_index"]), "count": int(r["count"]), "snippet": f"[{r['term']}] {r['snippet']}", "term": r["term"], "rect": r.get("rect", "")} for r in rows]
        if hasattr(self, "search_results_panel"):
            self.search_results_panel.set_results("고급 검색", panel_results)
        if panel_results and hasattr(self, "show_left_panel"):
            self.show_left_panel("search")
        if options.get("highlight") and rows:
            self._highlight_search_rows(rows)
        lines = ["Sunrise PDF Editor 고급 검색 리포트", f"문서: {doc.file_name}", f"생성 시각: {datetime.now().isoformat(timespec='seconds')}", f"검색 결과: {len(rows)}쪽", ""]
        for row in rows[:1200]:
            lines.append(f"{row['page']}쪽 | {row['term']} | {row['count']}건 | {row['snippet']}")
        if len(rows) > 1200:
            lines.append(f"... {len(rows)-1200}개 결과 생략")
        self._show_text_report_dialog("고급 검색 결과", "\n".join(lines), f"{doc.path.stem}_advanced_search.txt")
        self.add_history(f"고급 검색 실행: {len(options.get('terms') or [])}개 검색어")

    def batch_search_report(self) -> None:
        # 기존 일괄 검색 버튼도 현재 고급 검색 엔진으로 연결한다.
        self.advanced_search_report()

    def _highlight_search_rows(self, rows: list[dict]) -> None:
        doc = self.active_doc()
        if doc is None or not rows:
            return
        from pdf_editor.features.insert.edit_transaction import (
            begin_insert_edit_transaction,
            rollback_insert_edit_transaction,
            discard_empty_insert_edit_transaction,
        )
        from pdf_editor.search_match_geometry import matching_text_rectangles
        # Searching must not mutate a document when an Undo checkpoint cannot
        # be created (e.g. a document exceeding the snapshot memory cap).
        try:
            transaction = begin_insert_edit_transaction(self)
        except Exception as exc:
            QMessageBox.warning(self, "검색 하이라이트 중단", str(exc))
            return
        added = 0
        try:
            by_page: dict[int, set[tuple[str, bool, bool]]] = {}
            for row in rows:
                by_page.setdefault(int(row.get("page_index", 0)), set()).add((
                    str(row.get("term", "")),
                    str(row.get("case_sensitive", "N")).upper() == "Y",
                    str(row.get("exact", "N")).upper() == "Y",
                ))
            for page_index, terms in by_page.items():
                page = doc.doc.load_page(page_index)
                textpage = page.get_textpage()
                for term, case_sensitive, exact in sorted(terms):
                    for rect in matching_text_rectangles(
                        page, term, case_sensitive=case_sensitive, exact=exact,
                        textpage=textpage,
                    ):
                        annot = page.add_highlight_annot(rect)
                        if annot is None:
                            raise RuntimeError("검색 하이라이트 주석을 생성하지 못했습니다.")
                        annot.set_info(content=f"Sunrise 검색 하이라이트: {term}")
                        annot.update()
                        added += 1
                if hasattr(self, "_refresh_vector_text_appearances"):
                    self._refresh_vector_text_appearances(page)
            if not added:
                discard_empty_insert_edit_transaction(self, transaction)
                return
            self._set_dirty(True)
            self._refresh_tabs()
            self.render_current_page(immediate=True)
            self.add_history(f"검색 결과 하이라이트 표시: {added}건")
            QMessageBox.information(self, "검색 결과 하이라이트", f"하이라이트 {added}건을 추가했습니다.")
        except Exception as exc:
            if not rollback_insert_edit_transaction(self, transaction, "검색 하이라이트 실패 안전 복원"):
                logging.critical("search highlight rollback unavailable")
            QMessageBox.critical(self, "검색 결과 하이라이트 실패", str(exc))

    def highlight_search_results(self) -> None:
        doc = self.active_doc()
        if doc is None:
            return
        options = self._search_options_dialog("검색 결과 하이라이트 표시")
        if not options:
            return
        options["highlight"] = False
        rows = self._collect_search_rows(options)
        if not rows:
            QMessageBox.information(self, "검색 결과 하이라이트", "검색 결과가 없습니다.")
            return
        self._highlight_search_rows(rows)

    def export_search_results_csv(self) -> None:
        rows = getattr(self, "_last_search_results", None)
        if not rows and hasattr(self, "search_results_panel") and hasattr(self.search_results_panel, "all_results"):
            rows = self.search_results_panel.all_results()
        headers = ["term", "page", "count", "snippet", "rect", "case_sensitive", "exact", "excludes"]
        self._save_rows_csv_or_xlsx("검색 결과 CSV 저장", "Sunrise_PDF_Editor_search_results.csv", list(rows or []), headers, sheet_name="검색결과")

    def export_search_results_xlsx(self) -> None:
        rows = getattr(self, "_last_search_results", None)
        if not rows and hasattr(self, "search_results_panel") and hasattr(self.search_results_panel, "all_results"):
            rows = self.search_results_panel.all_results()
        if not rows:
            QMessageBox.information(self, "검색 결과 XLSX 저장", "저장할 검색 결과가 없습니다.")
            return
        out, _ = QFileDialog.getSaveFileName(self, "검색 결과 XLSX 저장", "Sunrise_PDF_Editor_search_results.xlsx", "Excel 통합 문서 (*.xlsx)")
        if not out:
            return
        if not str(out).lower().endswith(".xlsx"):
            out = str(out) + ".xlsx"
        headers = ["term", "page", "count", "snippet", "rect", "case_sensitive", "exact", "excludes"]
        try:
            self._write_dict_rows_xlsx(out, list(rows), headers, sheet_name="검색결과")
            QMessageBox.information(self, "검색 결과 XLSX 저장", f"저장 완료:\n{out}")
        except Exception as exc:
            QMessageBox.critical(self, "검색 결과 XLSX 저장 실패", str(exc))

    def goto_search_result_detail(self, data: dict) -> None:
        try:
            page_index = int(data.get("page_index", 0))
        except Exception:
            return
        doc = self.active_doc()
        if doc is None:
            return
        doc.current_page = max(0, min(page_index, doc.page_count - 1))
        doc.fit_width = False
        doc.fit_page = False
        doc.zoom = max(float(getattr(doc, "zoom", DEFAULT_ZOOM)), 2.0)
        self.render_current_page(immediate=True)
        rect = str(data.get("rect") or "")
        self.statusBar().showMessage(f"검색 결과 위치로 이동: {page_index+1}쪽 {rect}", 5000)

