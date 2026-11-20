from __future__ import annotations

from .common import *
from .ui.theme import is_dark_theme_active


class LayerPanel(QWidget):
    layerToggled = Signal(int, bool)
    allOnRequested = Signal()
    allOffRequested = Signal()
    refreshRequested = Signal()
    presetApplyRequested = Signal()
    presetSaveRequested = Signal()
    onmapDefaultRequested = Signal()
    onmapExportRequested = Signal()
    onmapBatchRequested = Signal()
    previewRefreshRequested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("inspectorPanelSurface")
        self._updating = False
        self._handling_change = False
        self._last_tree_fingerprint = None

        self.summary = QLabel("PDF를 열면 레이어 정보가 표시됩니다.")
        self.summary.setObjectName("inspectorSectionSummary")
        self.summary.setWordWrap(True)
        self.summary.setStyleSheet("color: #263746; font-weight: 600; padding: 3px;")

        self.tree = QTreeWidget()
        self.tree.setObjectName("layerTree")
        self.tree.setHeaderLabels(["표시", "레이어"])
        self.tree.setRootIsDecorated(True)
        self.tree.setAlternatingRowColors(True)
        self.tree.header().setStretchLastSection(True)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tree.itemChanged.connect(self._on_item_changed)

        self.all_on_btn = QPushButton("모두 켜기")
        self.all_off_btn = QPushButton("모두 끄기")
        self.refresh_btn = QPushButton("새로고침")
        self.preset_save_btn = QPushButton("자동OFF 설정")
        self.preset_apply_btn = QPushButton("자동OFF 적용")
        self.preview_refresh_btn = QPushButton("미리보기 갱신")
        self.onmap_export_btn = QPushButton("현재 상태 이미지")
        self.onmap_batch_btn = QPushButton("여러 온맵 일괄")

        for _btn in (
            self.all_on_btn, self.all_off_btn, self.refresh_btn,
            self.preset_save_btn, self.preset_apply_btn, self.preview_refresh_btn,
            self.onmap_export_btn, self.onmap_batch_btn,
        ):
            _btn.setMinimumHeight(28)
            _btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            _btn.setToolTip(_btn.text())

        self.all_on_btn.clicked.connect(self.allOnRequested.emit)
        self.all_off_btn.clicked.connect(self.allOffRequested.emit)
        self.refresh_btn.clicked.connect(self.refreshRequested.emit)
        self.preset_save_btn.clicked.connect(self.presetSaveRequested.emit)
        self.preset_apply_btn.clicked.connect(self.presetApplyRequested.emit)
        self.preview_refresh_btn.clicked.connect(self.previewRefreshRequested.emit)
        self.onmap_export_btn.clicked.connect(self.onmapExportRequested.emit)
        self.onmap_batch_btn.clicked.connect(self.onmapBatchRequested.emit)

        top_buttons = QGridLayout()
        top_buttons.setContentsMargins(0, 0, 0, 0)
        top_buttons.setHorizontalSpacing(4)
        top_buttons.setVerticalSpacing(4)
        top_buttons.addWidget(self.all_on_btn, 0, 0)
        top_buttons.addWidget(self.all_off_btn, 0, 1)
        top_buttons.addWidget(self.refresh_btn, 0, 2)
        top_buttons.addWidget(self.preset_save_btn, 1, 0)
        top_buttons.addWidget(self.preset_apply_btn, 1, 1)
        top_buttons.addWidget(self.preview_refresh_btn, 1, 2)
        top_buttons.addWidget(self.onmap_export_btn, 2, 0)
        top_buttons.addWidget(self.onmap_batch_btn, 2, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(5)
        layout.addWidget(self.summary)
        layout.addWidget(self.tree, 1)
        layout.addLayout(top_buttons)
        self.refresh_theme()
        self._set_controls_enabled(False)

    def refresh_theme(self, _mode: str | None = None) -> None:
        if is_dark_theme_active():
            self.summary.setStyleSheet("color: #E6EEF6; font-weight: 600; padding: 3px;")
        else:
            self.summary.setStyleSheet("color: #263746; font-weight: 600; padding: 3px;")

    def _set_controls_enabled(self, enabled: bool) -> None:
        for btn in (
            self.all_on_btn, self.all_off_btn, self.refresh_btn,
            self.preset_save_btn, self.preset_apply_btn, self.preview_refresh_btn,
        ):
            btn.setEnabled(enabled)
        if not enabled:
            self._set_onmap_controls_enabled(False)

    def _set_onmap_controls_enabled(self, enabled: bool) -> None:
        """Keep ordinary layered-PDF controls separate from On-Map export."""
        self.onmap_export_btn.setEnabled(bool(enabled))
        self.onmap_export_btn.setVisible(bool(enabled))
        self.onmap_batch_btn.setEnabled(bool(enabled))
        self.onmap_batch_btn.setVisible(bool(enabled))

    def _add_message(self, text: str) -> None:
        self.tree.clear()
        item = QTreeWidgetItem(["", text])
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
        self.tree.addTopLevelItem(item)

    def _on_item_changed(self, item: QTreeWidgetItem, column: int = 0) -> None:
        if self._updating or self._handling_change:
            return
        data = item.data(1, Qt.ItemDataRole.UserRole) or {}
        if not isinstance(data, dict):
            return
        number = data.get("number")
        if not isinstance(number, int):
            return
        visible = item.checkState(0) == Qt.CheckState.Checked
        text = str(data.get("text") or "")
        self._handling_change = True
        try:
            try:
                diag_event("layer_panel_item_changed", number=int(number), visible=bool(visible), text=text)
            except Exception:
                pass
            old_block = self.tree.blockSignals(True)
            try:
                item.setText(0, "👁" if visible else "숨김")
            finally:
                self.tree.blockSignals(old_block)
            QTimer.singleShot(0, lambda n=int(number), v=bool(visible): self.layerToggled.emit(n, v))
        finally:
            self._handling_change = False

    def _tree_fingerprint(self, work_doc: Optional[PdfWorkDocument]) -> tuple:
        if work_doc is None:
            return (None,)
        pending = dict(getattr(work_doc, "onmap_pending_layer_states", {}) or {})
        pending.update(dict(getattr(work_doc, "pending_layer_states", {}) or {}))
        return (
            id(work_doc),
            int(getattr(work_doc, "render_generation", 0) or 0),
            str(getattr(work_doc, "layer_state_hash", "") or ""),
            int(len(getattr(work_doc, "layer_configs_cache", []) or [])),
            tuple(sorted((int(number), bool(visible)) for number, visible in pending.items())),
            bool(getattr(work_doc, "layer_scan_deferred", False)),
            bool(getattr(work_doc, "onmap_mode", False)),
            bool(getattr(work_doc, "heavy_layer_mode", False)),
        )

    def update_for_doc(self, work_doc: Optional[PdfWorkDocument], *, force: bool = False) -> None:
        current_fingerprint = self._tree_fingerprint(work_doc)
        if not force and current_fingerprint == self._last_tree_fingerprint:
            return
        self._updating = True
        old_block = self.tree.blockSignals(True)
        try:
            try:
                diag_event("layer_panel_update_begin", doc=getattr(work_doc, "file_name", None), onmap=bool(getattr(work_doc, "onmap_mode", False)) if work_doc else False)
            except Exception:
                pass
            self.tree.clear()
            if work_doc is None:
                self.preview_refresh_btn.setText("미리보기 갱신")
                self.preview_refresh_btn.setToolTip("대기 중인 레이어 상태를 즉시 반영합니다.")
                self.summary.setText("PDF를 열면 레이어 정보가 표시됩니다.")
                self._add_message("열려 있는 PDF가 없습니다.")
                self._set_controls_enabled(False)
                return

            if bool(getattr(work_doc, "layer_scan_deferred", False)):
                self.summary.setText("대용량 온맵 레이어 정보를 백그라운드로 준비 중입니다...")
                self._add_message("레이어 정보 준비 중")
                self._set_controls_enabled(False)
                return

            if bool(
                STANDARD_PDF_REGRESSION_GUARD_ENABLED
                and getattr(work_doc, "standard_pdf_guard", False)
                and not (getattr(work_doc, "onmap_mode", False) or getattr(work_doc, "heavy_layer_mode", False))
                and not getattr(work_doc, "layer_configs_cache", None)
                and not STANDARD_PDF_FORCE_LAYER_SCAN
            ):
                self.summary.setText("일반 PDF 보호 모드: 온맵 레이어 스캔을 생략했습니다.")
                self._add_message("일반 문서 PDF는 기본 렌더링 경로로 표시됩니다.")
                self._set_controls_enabled(False)
                return

            layer_ui_configs = getattr(work_doc.doc, "layer_ui_configs", None)
            configs = []
            cache = list(getattr(work_doc, "layer_configs_cache", []) or [])
            pending_any = bool(getattr(work_doc, "onmap_pending_layer_states", {}) or getattr(work_doc, "pending_layer_states", {}) or getattr(work_doc, "layer_apply_in_progress", False) or getattr(work_doc, "onmap_layer_change_in_progress", False))
            manual_dirty = bool(getattr(work_doc, "onmap_preview_dirty", False) or getattr(work_doc, "layer_preview_dirty", False))
            cache_generation = int(getattr(work_doc, "layer_configs_cache_generation", -1) or -1)
            generation = int(getattr(work_doc, "render_generation", 0) or 0)
            if cache and not force and (cache_generation == generation or pending_any or manual_dirty):
                configs = [dict(x) for x in cache]
            elif callable(layer_ui_configs):
                try:
                    configs = [dict(x) for x in list(layer_ui_configs() or [])]
                    try:
                        work_doc.layer_configs_cache = configs
                        work_doc.layer_count = len(configs)
                        work_doc.layer_configs_cache_generation = generation
                    except Exception:
                        pass
                except Exception:
                    configs = [dict(x) for x in cache]

            if not configs:
                get_ocgs = getattr(work_doc.doc, "get_ocgs", None)
                ocgs = get_ocgs() if callable(get_ocgs) else {}
                if not ocgs:
                    self.summary.setText("이 PDF에는 켜고 끌 수 있는 레이어 정보가 없습니다.")
                    self._add_message("레이어 없음")
                    self._set_controls_enabled(False)
                    return
                self.summary.setText(f"레이어 수: {len(ocgs)}개 / 현재 PyMuPDF UI 설정 API 없음")
                for xref, data in ocgs.items():
                    name = data.get("name", f"OCG {xref}") if isinstance(data, dict) else str(data)
                    item = QTreeWidgetItem(["정보", f"{name} (xref {xref})"])
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
                    self.tree.addTopLevelItem(item)
                self._set_controls_enabled(False)
                return

            try:
                is_onmap = bool(is_onmap_document(work_doc))
            except Exception:
                is_onmap = bool(getattr(work_doc, "onmap_mode", False))
            pending_states = dict(
                getattr(work_doc, "onmap_pending_layer_states", {}) if is_onmap else getattr(work_doc, "pending_layer_states", {})
                or {}
            )
            on_count = 0
            for cfg in configs:
                number_for_count = int(cfg.get("number", -1))
                effective_on = pending_states.get(number_for_count, int(cfg.get("on", 0)) == 1)
                if effective_on:
                    on_count += 1
            dirty = bool(getattr(work_doc, "onmap_preview_dirty", False))
            if is_onmap:
                auto_preview = bool(ONMAP_AUTO_LAYER_PREVIEW_ENABLED)
                self.preview_refresh_btn.setText("즉시 반영" if auto_preview else "미리보기 갱신")
                self.preview_refresh_btn.setToolTip(
                    "자동 반영 대기시간을 건너뛰고 현재 레이어 상태를 즉시 적용합니다."
                    if auto_preview
                    else "대기 중인 레이어 상태를 화면에 반영합니다."
                )
                pending_suffix = f" / 대기 변경 {len(pending_states)}개" if pending_states else ""
                mode_suffix = "온맵 자동갱신 모드" if auto_preview else "온맵 수동 갱신 모드"
                if dirty:
                    suffix = " / 자동 반영 대기" if auto_preview else " / 미리보기 갱신 필요"
                else:
                    suffix = f" / {mode_suffix}"
                fast_status = onmap_fast_mode_status_text(work_doc) if bool(ONMAP_LAYER_ATLAS_ENABLED) else ""
                fast_suffix = f" / {fast_status}" if fast_status else ""
                self.summary.setText(f"레이어 수: {len(configs)}개 / 표시 중: {on_count}개{suffix}{pending_suffix}{fast_suffix}")
            else:
                self.preview_refresh_btn.setText("미리보기 갱신")
                self.preview_refresh_btn.setToolTip("대기 중인 레이어 상태를 화면에 반영합니다.")
                pending_suffix = f" / 일괄 반영 대기 {len(pending_states)}개" if pending_states else ""
                self.summary.setText(f"레이어 수: {len(configs)}개 / 표시 중: {on_count}개{pending_suffix}")
            self._set_controls_enabled(True)
            self._set_onmap_controls_enabled(is_onmap)

            stack: dict[int, QTreeWidgetItem] = {}
            for cfg in configs:
                text = str(cfg.get("text") or f"Layer {cfg.get('number', '')}")
                number = int(cfg.get("number", -1))
                depth = max(0, int(cfg.get("depth", 0) or 0))
                layer_type = str(cfg.get("type", "checkbox") or "checkbox")
                is_on = int(cfg.get("on", 0)) == 1
                if number in pending_states:
                    is_on = bool(pending_states[number])
                locked = int(cfg.get("locked", 0) or 0) == 1

                status = "🔒" if locked else ("👁" if is_on else "숨김")
                item = QTreeWidgetItem([status, text])
                item.setData(1, Qt.ItemDataRole.UserRole, {"number": number, "text": text, "locked": locked, "type": layer_type})
                item.setToolTip(1, "잠긴 레이어" if locked else "체크하면 표시, 해제하면 숨김")
                if layer_type == "checkbox" and number >= 0:
                    flags = item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                    if locked:
                        flags = flags & ~Qt.ItemFlag.ItemIsUserCheckable
                    item.setFlags(flags)
                    item.setCheckState(0, Qt.CheckState.Checked if is_on else Qt.CheckState.Unchecked)
                else:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)

                parent = stack.get(depth - 1) if depth > 0 else None
                if parent is not None:
                    parent.addChild(item)
                else:
                    self.tree.addTopLevelItem(item)
                stack[depth] = item
                for old_depth in list(stack.keys()):
                    if old_depth > depth:
                        stack.pop(old_depth, None)
            self.tree.expandAll()
            self._last_tree_fingerprint = self._tree_fingerprint(work_doc)
        except Exception as exc:
            self.summary.setText("레이어 정보를 읽지 못했습니다.")
            self._add_message(str(exc))
            self._set_controls_enabled(False)
        finally:
            try:
                self.tree.blockSignals(old_block)
            except Exception:
                pass
            self._updating = False
            try:
                diag_event("layer_panel_update_done", doc=getattr(work_doc, "file_name", None), onmap=bool(getattr(work_doc, "onmap_mode", False)) if work_doc else False)
            except Exception:
                pass
