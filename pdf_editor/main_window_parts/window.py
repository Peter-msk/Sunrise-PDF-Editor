from __future__ import annotations

from ._imports import *
from .lifecycle import MainWindowLifecycleMixin
from .actions import MainWindowActionsMixin
from .layout import MainWindowLayoutMixin
from .left_panels import MainWindowLeftPanelsMixin
from .document_state import MainWindowDocumentStateMixin
from .settings_dialog import MainWindowSettingsDialogMixin
from ..features.practical_workflows_ops import PracticalWorkflowsOpsMixin


class MainWindow(
    MainWindowLifecycleMixin,
    MainWindowActionsMixin,
    MainWindowLayoutMixin,
    MainWindowLeftPanelsMixin,
    MainWindowDocumentStateMixin,
    MainWindowSettingsDialogMixin,
    PracticalWorkflowsOpsMixin,
    UndoOpsMixin,
    UpdateOpsMixin,
    FileOpsMixin,
    PageOpsMixin,
    InsertOpsMixin,
    ReviewSecurityOpsMixin,
    OutputHelpOpsMixin,
    WorkspaceWorkflowOpsMixin,
    NavigationOpsMixin,
    SettingsSessionOpsMixin,
    AdvancedReviewOpsMixin,
    ReportMarkupOpsMixin,
    ReportExportHubOpsMixin,
    OnMapOpsMixin,
    ReviewWorkflowOpsMixin,
    QMainWindow,
):
    noticeFetched = Signal(str)
    updateFetched = Signal(dict)
    networkError = Signal(str)
    onmapRenderRequested = Signal(dict)
    onmapRenderClearRequested = Signal()
    onmapRenderShutdownRequested = Signal()

    def __init__(self, control_decision=None) -> None:
        super().__init__()
        self._control_decision = control_decision
        self.setObjectName("sunriseMainWindow")
        self.setWindowTitle(f"{APP_NAME} - {APP_VERSION}")
        self.setWindowIcon(official_app_icon())
        self.resize(1440, 900)
        self.setMinimumSize(1180, 720)
        self.setAcceptDrops(True)
        self.work_docs: list[PdfWorkDocument] = []
        self.active_index: int = -1
        self._rendered_pixmap: Optional[QPixmap] = None
        self._render_layout: list[dict] = []
        self._insert_move_mode = False
        self._drag_annot: Optional[dict] = None
        self._selected_insert_highlight: Optional[dict] = None
        self._selected_insert_item: Optional[dict] = None
        self._table_models: dict[str, dict] = {}
        self.settings = JsonSettings()
        self._shortcut_actions: list[QAction] = []
        self._all_actions: list[QAction] = []
        self._notice_text = ""
        self._notice_changed = False
        self._update_available = False
        self._latest_update_version = APP_VERSION
        self._page_clipboard: PdfPageClipboard | None = None

        self._render_timer = QTimer()
        self._render_timer.setSingleShot(True)
        self._render_timer.timeout.connect(self._do_render_current_page)
        self._rendering = False
        self._render_pending = False
        self._layer_panel_refresh_scheduled = False
        self._layer_batch_commit_scheduled = False
        self._layer_batch_commit_in_progress = False
        self._viewport_render_timer = QTimer()
        self._viewport_render_timer.setSingleShot(True)
        self._viewport_render_timer.timeout.connect(self._do_render_current_page)
        self._continuous_zoom_timer = QTimer()
        self._continuous_zoom_timer.setInterval(max(8, int(PDF_CONTINUOUS_ZOOM_FRAME_MS)))
        self._continuous_zoom_timer.timeout.connect(self._step_continuous_zoom)
        self._continuous_zoom_doc_id = 0
        self._continuous_zoom_start_zoom = 0.0
        self._continuous_zoom_target_zoom = 0.0
        self._continuous_zoom_current_zoom = 0.0
        self._continuous_zoom_started_at = 0.0
        self._continuous_zoom_anchor_doc_x = 0.0
        self._continuous_zoom_anchor_doc_y = 0.0
        self._continuous_zoom_anchor_view_x = 0.0
        self._continuous_zoom_anchor_view_y = 0.0
        self._continuous_zoom_anchor_restore_zoom = 0.0
        self._continuous_zoom_anchor_restore_timer = QTimer(self)
        self._continuous_zoom_anchor_restore_timer.setSingleShot(True)
        self._continuous_zoom_anchor_restore_timer.timeout.connect(self._flush_continuous_zoom_anchor_restore)

        self._onmap_render_thread = None
        self._onmap_render_worker = None
        self._onmap_tile_cache = None
        self._onmap_disk_tile_cache = None

        self._create_actions()
        self._create_menu_and_toolbar()
        self._create_layout()
        if hasattr(self, "_apply_control_update_ui_policy"):
            self._apply_control_update_ui_policy()
        if hasattr(self, "_restore_ui_state"):
            self._restore_ui_state()
        try:
            saved_theme = str(self.settings.value("ui/theme_mode", "light") or "light").strip().lower()
            if saved_theme in {"light", "dark"}:
                self.apply_ui_theme_mode(saved_theme, persist=False, announce=False)
        except Exception:
            pass
        self._update_actions()
        self._install_statusbar()
        self._setup_autosave_recovery()
        self.noticeFetched.connect(self._apply_notice_text)
        self.updateFetched.connect(self._handle_update_manifest)
        self.networkError.connect(lambda msg: logging.info("network notice/update: %s", msg))
        self._release_certify_mode = os.environ.get("SPE_RELEASE_CERTIFY_SMOKE", "").strip() == "1"
        self.notice_timer = QTimer(self)
        self.notice_timer.setInterval(NOTICE_CHECK_INTERVAL_MS)
        self.notice_timer.timeout.connect(self.check_notice_async)
        self.update_timer = QTimer(self)
        self.update_timer.setInterval(UPDATE_CHECK_INTERVAL_MS)
        self.update_timer.timeout.connect(lambda: self.check_update_async(silent=True))
        control_update = str(getattr(self._control_decision, "update", "allow") or "allow")
        control_update_required = bool(getattr(self._control_decision, "update_required_now", False))
        if not self._release_certify_mode:
            self.notice_timer.start()
            QTimer.singleShot(1200, self.check_notice_async)
            if control_update != "block":
                self.update_timer.start()
                first_update_delay = 150 if control_update_required else 2200
                QTimer.singleShot(first_update_delay, lambda: self.check_update_async(silent=True))
            else:
                diag_event("sunrise_control_update_blocked")
            QTimer.singleShot(650, self.restore_session_prompt)
        else:
            diag_event("release_certification_network_and_session_tasks_suppressed")
        self.statusBar().showMessage(f"{APP_NAME} 준비")

    def _apply_native_window_theme(self) -> None:
        apply_windows_light_title_bar(self)

    def showEvent(self, event):  # type: ignore[override]
        super().showEvent(event)
        # Apply once after the HWND exists. The helper is HWND-idempotent, so a
        # later show caused by restore cannot create a palette/DWM event loop.
        QTimer.singleShot(0, self._apply_native_window_theme)


def main() -> int:
    """Launch Sunrise PDF Editor.

    The official launcher imports this stable entry point.
    """
    try:
        import multiprocessing as _mp
        _mp.freeze_support()
    except Exception:
        pass
    from ..release_certification import (
        CERTIFY_ENV,
        certification_report_from_argv,
        document_certification_report_from_argv,
        soak_report_from_argv,
        run_main_window_release_smoke,
        run_main_window_document_smoke,
        run_main_window_release_soak,
    )
    certification_report = certification_report_from_argv(sys.argv)
    document_certification_report = document_certification_report_from_argv(sys.argv)
    soak_spec = soak_report_from_argv(sys.argv)
    if certification_report is not None or document_certification_report is not None or soak_spec is not None:
        os.environ[CERTIFY_ENV] = "1"
    from ..diagnostics.field_stability import start_field_session, finish_field_session
    field_session = start_field_session(
        app_version=APP_VERSION,
        enabled=certification_report is None and document_certification_report is None and soak_spec is None,
    )
    install_diagnostics()
    try:
        configure_onmap_opengl_surface_format()
    except Exception:
        pass
    diag_event("app_main_start", argv=sys.argv[1:], opengl_compositor=bool(onmap_opengl_compositor_enabled()), compositor=str(ONMAP_PREVIEW_COMPOSITOR_MODE))
    try:
        from ..ui import configure_qt_before_application
        configure_qt_before_application()
    except Exception:
        logging.exception("pre-QApplication UI configuration failed")
    control_decision = None
    control_thread = None
    control_result: dict[str, object] = {}
    if certification_report is None and document_certification_report is None and soak_spec is None:
        try:
            import threading as _threading
            from ..control import resolve_control

            def _resolve_startup_control() -> None:
                try:
                    control_result["decision"] = resolve_control(current_version=APP_VERSION)
                except Exception as exc:
                    logging.info("Sunrise Control startup resolution failed: %s", exc)

            control_thread = _threading.Thread(target=_resolve_startup_control, daemon=True, name="SunriseControlStartup")
            control_thread.start()
        except Exception:
            logging.exception("Sunrise Control startup worker could not start")

    app = QApplication(sys.argv)
    try:
        app.setStyle("Fusion")
        from ..ui import apply_professional_theme
        apply_professional_theme(app)
    except Exception:
        logging.exception("professional UI theme setup failed")
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(APP_BRAND_GROUP)
    try:
        app.setWindowIcon(official_app_icon())
    except Exception:
        logging.exception("application icon setup failed")

    if control_thread is not None:
        control_thread.join(3.25)
        control_decision = control_result.get("decision")
        if control_decision is None:
            try:
                from ..control import fallback_decision
                control_decision = fallback_decision(current_version=APP_VERSION, source="fallback-timeout")
            except Exception:
                control_decision = None
    if control_decision is not None:
        diag_event(
            "sunrise_control_decision",
            source=str(getattr(control_decision, "source", "")),
            operation=str(getattr(control_decision, "operation", "")),
            update=str(getattr(control_decision, "update", "")),
            update_required_now=bool(getattr(control_decision, "update_required_now", False)),
            control_revision=int(getattr(control_decision, "control_revision", 0) or 0),
        )
        if str(getattr(control_decision, "operation", "allow")) in {"maintenance", "block"}:
            try:
                from ..control import show_operation_block_dialog
                show_operation_block_dialog(control_decision)
            finally:
                finish_field_session(field_session, clean=True)
            return 0

    window = MainWindow(control_decision=control_decision)
    if certification_report is None and document_certification_report is None and soak_spec is None:
        for arg in sys.argv[1:]:
            try:
                path = Path(arg)
                if path.exists() and path.suffix.lower() == ".pdf":
                    window._open_one_pdf(path)
            except Exception as exc:
                logging.exception("startup file open failed: %s", exc)
        if window.work_docs:
            window.set_active_document(len(window.work_docs) - 1)
    window.show()
    if certification_report is not None:
        def _run_release_certification() -> None:
            rc = 3
            try:
                rc = int(run_main_window_release_smoke(window, app, certification_report))
            except Exception:
                logging.exception("release certification callback failed")
            finally:
                app.exit(int(rc))
        QTimer.singleShot(80, _run_release_certification)
    elif document_certification_report is not None:
        def _run_document_release_certification() -> None:
            rc = 3
            try:
                rc = int(run_main_window_document_smoke(window, app, document_certification_report))
            except Exception:
                logging.exception("document release certification callback failed")
            finally:
                app.exit(int(rc))
        QTimer.singleShot(80, _run_document_release_certification)
    elif soak_spec is not None:
        soak_report, soak_seconds = soak_spec
        def _run_release_soak() -> None:
            rc = 3
            try:
                rc = int(run_main_window_release_soak(window, app, soak_report, soak_seconds))
            except Exception:
                logging.exception("release soak callback failed")
            finally:
                app.exit(int(rc))
        QTimer.singleShot(80, _run_release_soak)
    exit_code = app.exec()
    finish_field_session(field_session, clean=True)
    return exit_code


__all__ = ["MainWindow", "main"]
