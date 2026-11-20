"""Unified practical document workbench for eight explicitly selected tasks.

File-based operations only: edits in an active tab must first be saved to a
separate PDF. Never auto-upload document bytes and never modify source paths.
"""
from __future__ import annotations

from pathlib import Path
from PySide6.QtCore import QThread, Signal, Qt
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QListWidget,
    QPushButton, QComboBox, QLineEdit, QDoubleSpinBox, QFileDialog,
    QPlainTextEdit, QMessageBox, QProgressBar, QAbstractItemView,
    QGroupBox, QGridLayout,
)
from .ui.theme import apply_dialog_light_palette
from . import practical_tools as engine


OPERATIONS = (
    ('일괄 Word 변환', 'word'),
    ('일괄 Excel 표 추출', 'excel'),
    ('여러 PDF 일괄 압축', 'compress'),
    ('여러 PDF 일괄 회전', 'rotate'),
    ('스캔 기울기 자동 보정', 'deskew'),
    ('서명 이미지 삽입 (전자서명 아님)', 'image_signature'),
    ('인증서 전자서명 (PKCS#12)', 'cert_signature'),
    ('PDF/A 적합성 변환', 'pdfa'),
    ('PDF 시각 비교 및 차이 위치 표시', 'compare'),
    ('첨부 용량 기준 PDF 분할', 'split'),
    ('주석·양식 평탄화', 'flatten'),
)


class _JobThread(QThread):
    finishedResult = Signal(object, object)
    progressed = Signal(int, int)

    def __init__(self, files: list[str], folder: str, operation: str, options: dict) -> None:
        super().__init__()
        self.files, self.folder, self.operation, self.options = files, folder, operation, options

    def run(self) -> None:
        results, errors = [], []
        if self.operation in {'word', 'excel', 'split', 'flatten', 'deskew', 'compress', 'rotate'}:
            try:
                results, errors = engine.run_batch(self.files, self.folder, self.operation,
                                                   target_mb=self.options['max_mb'], preset=self.options.get('preset', 'balanced'),
                                                   progress=self.progressed.emit)
            except Exception as exc:
                errors = [{'source': '*', 'error': str(exc)}]
        else:
            for index, source in enumerate(self.files, 1):
                try:
                    src = Path(source)
                    output_folder = Path(self.folder)
                    op = self.operation
                    if op == 'compare':
                        # A unique comparison subdirectory is mandatory.
                        folder = output_folder / (src.stem + '_diff')
                        if folder.exists(): raise FileExistsError(f'비교 결과 폴더가 이미 있습니다: {folder}')
                        folder.mkdir(parents=False)
                        try:
                            res = engine.compare_visual(src, self.options['other'], folder)
                        except Exception:
                            folder.rmdir()
                            raise
                    elif op == 'image_signature':
                        res = engine.add_image_signature(src, output_folder / (src.stem + '_sign_image.pdf'), self.options['extra'])
                    elif op == 'cert_signature':
                        res = engine.sign_with_certificate(src, output_folder / (src.stem + '_cert_signed.pdf'), self.options['extra'], self.options['password'])
                    elif op == 'pdfa':
                        res = engine.export_pdfa(src, output_folder / (src.stem + '_pdfa.pdf'))
                    else:
                        raise ValueError('지원하지 않는 작업입니다.')
                    results.append({'source': str(src), 'outputs': list(res.output_paths), 'message': res.message})
                except Exception as exc:
                    errors.append({'source': str(source), 'error': str(exc)})
                finally:
                    self.progressed.emit(index, len(self.files))
        self.options.pop('password', None)
        self.finishedResult.emit(results, errors)


class PracticalWorkflowsDialog(QDialog):
    def __init__(self, parent=None, *, initial_operation: str = 'word') -> None:
        super().__init__(parent)
        self.setWindowTitle('Sunrise PDF 실무 작업센터')
        # A recognizable document-workflow icon, shared with the ribbon action.
        from .common_resources import make_qtawesome_icon
        work_icon = make_qtawesome_icon('fa5s.tasks')
        if not work_icon.isNull():
            self.setWindowIcon(work_icon)
        # The Windows title bar already identifies this dialog. Do not insert
        # the extra Web-modal heading a second time.
        self.setProperty('sunriseDialogShellOptOut', True)
        self.resize(780, 680)
        self.setMinimumSize(640, 560)
        self._thread = None
        self._pending_result = None

        self.operation = QComboBox(self)
        self.operation.setAccessibleName('작업 종류')
        # Every work-center operation has an icon from the *packaged* Office
        # Compact Solid family (not OS font glyphs or external icon packs).
        icon_by_operation = {
            'word': 'file-alt', 'excel': 'table', 'compress': 'compress-alt',
            'rotate': 'sync-alt', 'deskew': 'crop-alt',
            'image_signature': 'stamp', 'cert_signature': 'lock',
            'pdfa': 'file', 'compare': 'search', 'split': 'cut',
            'flatten': 'object-group',
        }
        for text, key in OPERATIONS:
            icon = make_qtawesome_icon('fa5s.' + icon_by_operation[key])
            if icon.isNull():
                self.operation.addItem(text, key)
            else:
                self.operation.addItem(icon, text, key)
        matching = self.operation.findData(initial_operation)
        if matching >= 0:
            self.operation.setCurrentIndex(matching)
        self.operation.currentIndexChanged.connect(self._sync_description)

        self.info = QLabel(self)
        self.info.setWordWrap(True)
        self.info.setProperty('dialogInfoBox', '1')

        self.file_list = QListWidget(self)
        self.file_list.setMinimumHeight(98)
        self.file_list.setMaximumHeight(160)
        self.file_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.file_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.file_count_label = QLabel('선택된 PDF 0개')
        self.file_count_label.setProperty('dialogHint', '1')
        self.file_list.model().rowsInserted.connect(self._sync_file_count)
        self.file_list.model().rowsRemoved.connect(self._sync_file_count)
        self.file_list.model().modelReset.connect(self._sync_file_count)

        add_files = QPushButton('PDF 추가')
        add_files.clicked.connect(self._add_files)
        remove_files = QPushButton('선택 삭제')
        remove_files.clicked.connect(self._remove_selected_files)
        clear_files = QPushButton('목록 비우기')
        clear_files.clicked.connect(self.file_list.clear)
        files_buttons = QHBoxLayout()
        files_buttons.setSpacing(7)
        files_buttons.addWidget(add_files)
        files_buttons.addWidget(remove_files)
        files_buttons.addWidget(clear_files)
        files_buttons.addStretch(1)
        files_buttons.addWidget(self.file_count_label)

        self.dest = QLineEdit(self)
        self.dest.setPlaceholderText('원본과 다른 폴더에 저장합니다')
        self.dest.setClearButtonEnabled(True)
        self.dest.textChanged.connect(self.dest.setToolTip)
        choose_dest = QPushButton('폴더 선택')
        choose_dest.clicked.connect(self._choose_dest)

        self.extra = QLineEdit(self)
        self.extra.setClearButtonEnabled(True)
        self.extra.textChanged.connect(self.extra.setToolTip)
        self.extra.setPlaceholderText('비교 PDF, 서명 이미지 또는 PKCS#12 인증서')
        extra_button = QPushButton('파일 선택')
        self.extra_button = extra_button
        extra_button.clicked.connect(self._choose_extra)
        self.password = QLineEdit(self)
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setPlaceholderText('인증서 비밀번호 (저장하지 않음)')
        self.extra_label = QLabel('추가 파일')
        self.password_label = QLabel('인증서 암호')

        self.max_mb = QDoubleSpinBox(self)
        self.max_mb.setRange(0.05, 4096)
        self.max_mb.setDecimals(2)
        self.max_mb.setSuffix(' MB')
        self.max_mb.setValue(10)
        self.max_mb.setKeyboardTracking(False)
        self.max_mb.setFixedWidth(150)
        self.limit_label = QLabel('목표 용량')

        self.compression_label = QLabel('압축 품질')
        self.compression_preset = QComboBox(self)
        self.compression_preset.addItem('균형 · 일반 문서 권장', 'balanced')
        self.compression_preset.addItem('화질 유지 · 무손실', 'lossless')
        self.compression_preset.addItem('높은 압축 · 사진 품질 저하 가능', 'strong')
        self.compression_preset.setMinimumWidth(230)

        self.report = QPlainTextEdit(self)
        self.report.setReadOnly(True)
        self.report.setPlaceholderText('파일별 처리 결과, 원본 대비 용량, 실패 사유가 표시됩니다.')
        self.report.setMinimumHeight(85)
        self.progress = QProgressBar(self)
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.progress.setVisible(False)
        self.start_btn = QPushButton('작업 실행')
        self.start_btn.setProperty('dialogPrimary', '1')
        self.start_btn.clicked.connect(self._start)
        self.close_btn = QPushButton('닫기')
        self.close_btn.clicked.connect(self.reject)
        self._job_input_controls = [self.operation, self.file_list, add_files,
            remove_files, clear_files, self.dest, choose_dest, self.extra,
            extra_button, self.password, self.max_mb, self.compression_preset]

        operation_group = QGroupBox('01  작업 설정')
        operation_layout = QVBoxLayout(operation_group)
        operation_layout.setContentsMargins(12, 17, 12, 10)
        operation_layout.setSpacing(7)
        operation_layout.addWidget(self.operation)
        operation_layout.addWidget(self.info)

        files_group = QGroupBox('02  입력 파일')
        files_layout = QVBoxLayout(files_group)
        files_layout.setContentsMargins(12, 17, 12, 10)
        files_layout.setSpacing(7)
        files_layout.addWidget(self.file_list)
        files_layout.addLayout(files_buttons)

        output_group = QGroupBox('03  출력 및 옵션')
        output_layout = QGridLayout(output_group)
        output_layout.setContentsMargins(12, 17, 12, 10)
        output_layout.setHorizontalSpacing(9)
        output_layout.setVerticalSpacing(8)
        output_layout.setColumnStretch(1, 1)
        output_layout.addWidget(QLabel('출력 폴더'), 0, 0)
        output_layout.addWidget(self.dest, 0, 1)
        output_layout.addWidget(choose_dest, 0, 2)
        output_layout.addWidget(self.limit_label, 1, 0)
        output_layout.addWidget(self.max_mb, 1, 1)
        output_layout.addWidget(self.compression_label, 2, 0)
        output_layout.addWidget(self.compression_preset, 2, 1, 1, 2)
        output_layout.addWidget(self.extra_label, 3, 0)
        output_layout.addWidget(self.extra, 3, 1)
        output_layout.addWidget(extra_button, 3, 2)
        output_layout.addWidget(self.password_label, 4, 0)
        output_layout.addWidget(self.password, 4, 1, 1, 2)

        result_group = QGroupBox('04  작업 결과')
        result_layout = QVBoxLayout(result_group)
        result_layout.setContentsMargins(12, 17, 12, 10)
        result_layout.setSpacing(6)
        result_layout.addWidget(self.report, 1)
        result_layout.addWidget(self.progress)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        actions.addStretch(1)
        actions.addWidget(self.start_btn)
        actions.addWidget(self.close_btn)
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(7)
        root.addWidget(operation_group)
        root.addWidget(files_group)
        root.addWidget(output_group)
        root.addWidget(result_group, 1)
        root.addLayout(actions)
        self._sync_description()
        apply_dialog_light_palette(self)

    def _sync_file_count(self, *_args) -> None:
        self.file_count_label.setText(f'선택된 PDF {self.file_list.count()}개')

    def _sync_description(self) -> None:
        op = self.operation.currentData()
        explanations = {
            'word': 'PDF 텍스트를 편집 가능한 Word로 내보냅니다. 원래 배치·이미지·표를 완전히 복구하지는 못합니다.',
            'excel': '인식 가능한 PDF 표를 Excel 시트로 내보냅니다. 계산식·병합 셀은 복원되지 않을 수 있습니다.',
            'compress': '원본 보존·한글/글꼴 검증을 통과한 사본만 저장합니다. 목표 MB는 보장되지 않으며 스캔 사진 화질은 달라질 수 있습니다.',
            'rotate': '여러 PDF의 페이지를 모두 시계방향 90도 회전해 새 PDF를 만듭니다.',
            'deskew': '스캔 이미지로만 구성된 PDF의 기울기를 보정한 사본을 생성합니다. 온맵·레이어·텍스트 문서는 거부합니다.',
            'image_signature': 'PNG/JPG 서명 이미지를 마지막 페이지에 배치합니다. 인증서 전자서명과 다릅니다.',
            'cert_signature': '별도의 PKCS#12 인증서와 pyHanko가 필요합니다. 비밀번호는 저장하지 않습니다.',
            'pdfa': 'Ghostscript와 veraPDF 적합성 검사를 모두 통과한 경우에만 PDF/A 결과를 저장합니다.',
            'compare': '차이가 있는 페이지의 원본·비교·차이 영역 이미지를 나란히 저장합니다.',
            'split': '각 PDF를 지정한 최대 MB 이하의 여러 파일로 분할합니다. 한 장이 한도를 넘으면 실패합니다.',
            'flatten': '주석·양식의 보이는 모양을 고정된 PDF 내용으로 변환합니다. 입력 필드는 편집할 수 없게 됩니다.',
        }
        self.info.setText('원본은 변경하지 않습니다. ' + explanations.get(op, ''))
        extra = op in {'image_signature', 'cert_signature', 'compare'}
        self.extra_label.setVisible(extra); self.extra.setVisible(extra)
        self.extra_button.setVisible(extra)
        self.password_label.setVisible(op == 'cert_signature')
        self.password.setVisible(op == 'cert_signature')
        self.limit_label.setVisible(op in {'split', 'compress'})
        self.max_mb.setVisible(op in {'split', 'compress'})
        self.limit_label.setText('압축 목표 (권장)' if op == 'compress' else '분할 최대 용량')
        self.compression_label.setVisible(op == 'compress')
        self.compression_preset.setVisible(op == 'compress')

    def _add_files(self) -> None:
        choices, _ = QFileDialog.getOpenFileNames(self, '작업할 PDF 선택', '', 'PDF (*.pdf)')
        current = {self.file_list.item(i).text() for i in range(self.file_list.count())}
        for path in choices:
            if path not in current:
                self.file_list.addItem(path)
                self.file_list.item(self.file_list.count() - 1).setToolTip(path)
                current.add(path)

    def _remove_selected_files(self) -> None:
        for item in self.file_list.selectedItems():
            self.file_list.takeItem(self.file_list.row(item))

    def _choose_dest(self) -> None:
        path = QFileDialog.getExistingDirectory(self, '결과 폴더 선택', self.dest.text())
        if path: self.dest.setText(path)

    def _choose_extra(self) -> None:
        op = self.operation.currentData()
        mask = 'PDF (*.pdf)' if op == 'compare' else '이미지 (*.png *.jpg *.jpeg)' if op == 'image_signature' else 'PKCS#12 (*.pfx *.p12)'
        path, _ = QFileDialog.getOpenFileName(self, '추가 파일 선택', '', mask)
        if path: self.extra.setText(path)

    def _start(self) -> None:
        files = [self.file_list.item(i).text() for i in range(self.file_list.count())]
        folder = self.dest.text().strip()
        op = self.operation.currentData()
        if not files or not Path(folder).is_dir():
            QMessageBox.warning(self, '작업 준비', 'PDF 파일과 유효한 출력 폴더를 지정하세요.')
            return
        if op in {'compare', 'image_signature', 'cert_signature'} and not Path(self.extra.text()).is_file():
            QMessageBox.warning(self, '추가 입력', '비교 PDF, 서명 이미지 또는 인증서 파일을 선택하세요.')
            return
        options = {'max_mb': self.max_mb.value(), 'preset': self.compression_preset.currentData(),
                   'other': self.extra.text(), 'extra': self.extra.text(), 'password': self.password.text()}
        if self._thread is not None:
            return
        self._pending_result = None
        self._thread = _JobThread(files, folder, op, options)
        self._thread.finishedResult.connect(self._finished)
        self._thread.progressed.connect(self._progress_changed)
        self._thread.finished.connect(self._thread_ended)
        self.start_btn.setEnabled(False)
        self.close_btn.setEnabled(False)
        for control in self._job_input_controls:
            control.setEnabled(False)
        self.progress.setRange(0, len(files))
        self.progress.setValue(0)
        self.progress.show()
        self.report.setPlainText('작업 중입니다. PDF 크기에 따라 시간이 걸릴 수 있습니다.')
        self._thread.start()

    def _progress_changed(self, completed: int, total: int) -> None:
        self.progress.setRange(0, max(1, total))
        self.progress.setValue(min(completed, total))

    def _finished(self, results, errors) -> None:
        self._pending_result = (results, errors)

    def _display_completed_result(self, results, errors) -> None:
        lines = [f'완료 {len(results)}건 · 실패 {len(errors)}건', '']
        for row in results: lines.append('성공: ' + row['source'] + '\n  ' + row['message'] + '\n  ' + '\n  '.join(row['outputs']))
        for row in errors: lines.append('실패: ' + row['source'] + '\n  ' + row['error'])
        self.report.setPlainText('\n\n'.join(lines))
        self.progress.hide()
        self.start_btn.setEnabled(True); self.close_btn.setEnabled(True)
        for control in self._job_input_controls:
            control.setEnabled(True)
        self.password.clear()

    def _thread_ended(self) -> None:
        # Never enable a new run while the old QThread is still active.
        self._thread = None
        if self._pending_result is not None:
            result = self._pending_result
            self._pending_result = None
            self._display_completed_result(*result)

    def reject(self) -> None:
        if self._thread is not None:
            QMessageBox.information(self, '작업 진행 중', '현재 파일 작업이 끝난 뒤 창을 닫을 수 있습니다.')
            return
        super().reject()

    def closeEvent(self, event) -> None:
        if self._thread is not None: event.ignore()
        else: super().closeEvent(event)
