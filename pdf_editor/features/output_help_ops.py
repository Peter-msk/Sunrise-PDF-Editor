from __future__ import annotations

from ..common import *
from ..widgets import *
from ..ribbon import *
from ..dialogs import *
import math


class OutputHelpOpsMixin:
    def print_current_pdf(self) -> None:
        """Send only verified raster pages to the selected printer.

        A spool job is not an atomic file write. Cancel/failed render must
        abort the job rather than claim that all pages were printed.
        """
        doc = self.active_doc()
        if doc is None:
            return

        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setDocName(doc.file_name)
        dialog = QPrintDialog(printer, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        indexes = self._choose_page_indexes("인쇄 페이지 범위", default=f"1-{doc.page_count}")
        if indexes is None:
            return
        # Validate the whole job before opening the physical device, not after
        # a few pages have already been sent to the spooler.
        if not indexes or any(type(i) is not int or i < 0 or i >= doc.page_count for i in indexes):
            QMessageBox.critical(self, "인쇄 실패", "인쇄할 페이지 범위가 올바르지 않습니다.")
            return
        if len(indexes) > 100:
            result = QMessageBox.question(self, "대량 인쇄 확인", f"{len(indexes)}페이지를 이미지 렌더링 방식으로 인쇄합니다. 시간이 걸릴 수 있습니다. 계속할까요?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if result != QMessageBox.StandardButton.Yes:
                return

        painter = QPainter()
        started = False
        completed = False
        cancelled = False
        progress = None
        try:
            rect = printer.pageRect(QPrinter.Unit.DevicePixel)
            target_width = int(rect.width())
            target_height = int(rect.height())
            if target_width <= 0 or target_height <= 0:
                raise RuntimeError("프린터 인쇄영역의 크기가 올바르지 않습니다.")
            if not painter.begin(printer):
                raise RuntimeError("프린터 출력을 시작하지 못했습니다.")
            started = True
            progress = QProgressDialog("인쇄 렌더링 중...", "취소", 0, len(indexes), self)
            progress.setWindowTitle(APP_NAME)
            progress.setMinimumDuration(500)
            # Draw the raster into a fitted printer rectangle. A 4x raster
            # drawn at its own pixel size would be tiny on a 600+ DPI printer.
            if hasattr(painter, "setRenderHint") and hasattr(QPainter, "RenderHint"):
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            for pos, page_index in enumerate(indexes):
                progress.setValue(pos)
                QApplication.processEvents()
                if progress.wasCanceled():
                    cancelled = True
                    break

                page = doc.doc.load_page(page_index)
                width = float(page.rect.width)
                height = float(page.rect.height)
                if not (math.isfinite(width) and math.isfinite(height)) or width <= 0 or height <= 0:
                    raise RuntimeError(f"{page_index + 1}쪽의 인쇄 크기가 올바르지 않습니다.")
                fit_scale = min(target_width / width, target_height / height)
                # Limit the temporary raster to 16 megapixels to avoid OOM
                # while still using Qt's image scaling to fill print bounds.
                pixel_budget = math.sqrt(16_000_000 / (width * height))
                scale = min(fit_scale, pixel_budget)
                if not math.isfinite(scale) or scale <= 0:
                    raise RuntimeError("인쇄 이미지 배율을 계산할 수 없습니다.")
                pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
                if pix.width <= 0 or pix.height <= 0 or pix.width * pix.height > 17_000_000:
                    raise RuntimeError(f"{page_index + 1}쪽의 인쇄 이미지가 너무 큽니다.")
                image = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
                if image.isNull():
                    raise RuntimeError(f"{page_index + 1}쪽의 인쇄 이미지를 만들지 못했습니다.")
                draw_scale = min(target_width / pix.width, target_height / pix.height)
                draw_w = max(1, min(target_width, int(round(pix.width * draw_scale))))
                draw_h = max(1, min(target_height, int(round(pix.height * draw_scale))))
                x = int(rect.x() + (target_width - draw_w) / 2)
                y = int(rect.y() + (target_height - draw_h) / 2)

                if pos > 0 and not printer.newPage():
                    raise RuntimeError("프린터에서 새 페이지를 시작하지 못했습니다.")
                painter.drawImage(QRect(x, y, draw_w, draw_h), image)

            if cancelled or progress.wasCanceled():
                self.statusBar().showMessage("인쇄 작업을 취소했습니다.", 5000)
                return
            # A successful renderer is not a completed spool job until the
            # QPainter device has been closed successfully.
            if painter.end() is False:
                raise RuntimeError("프린터 작업을 정상적으로 마무리하지 못했습니다.")
            completed = True
            progress.setValue(len(indexes))
            QMessageBox.information(self, "인쇄 전송 완료", "선택한 페이지를 프린터로 전송했습니다. 실제 출력 완료 여부는 프린터에서 확인하세요.")
        except Exception as exc:
            QMessageBox.critical(self, "인쇄 실패", str(exc))
        finally:
            if started and not completed:
                try:
                    printer.abort()
                except Exception:
                    logging.exception("print spool abort failed")
            if painter.isActive():
                try:
                    painter.end()
                except Exception:
                    logging.exception("print painter cleanup failed")
            if progress is not None and hasattr(progress, "close"):
                progress.close()


    # ------------------------------------------------------------------
    # Help / close
    # ------------------------------------------------------------------

    def help_text(self) -> str:
        return f"""
{APP_NAME} 기능 설명서

1. 파일 작업
⦁ PDF 열기(Ctrl+O): PDF를 하나 또는 여러 개 동시에 엽니다. PDF 파일을 창에 끌어다 놓아 열 수도 있습니다. 열린 파일은 중앙 미리보기 상단에 탭으로 표시됩니다.
⦁ 현재 PDF 닫기(Ctrl+W): 현재 탭의 PDF만 닫습니다.
⦁ 다른 이름으로 저장(Ctrl+Shift+S): 현재 PDF를 새 파일로 저장합니다.
⦁ PDF 병합(Ctrl+M): 파일 추가 또는 탐색기 드래그로 PDF를 넣고, 목록 항목을 마우스로 끌거나 위/아래 버튼으로 순서를 조정한 뒤 하나의 PDF로 저장합니다.
⦁ 문서 검색(Ctrl+F): PDF를 수정하지 않고 검색 결과와 쪽별 히트 수를 확인합니다.
⦁ PDF 용량 압축(Ctrl+Alt+S): 압축 강도(화질 유지/균형/높은 압축)와 첨부 제한 용량을 선택해 별도 PDF 사본으로 저장합니다. 목표 용량은 보장되지 않으며 원본과 온맵 레이어를 보호합니다.
⦁ 메타데이터 편집(Ctrl+Alt+D): 제목/작성자/키워드 등 문서 속성을 수정합니다.
⦁ 문서 보안 검사(Ctrl+Alt+K): 암호, 주석, 링크, JavaScript/OpenAction/EmbeddedFile 패턴을 점검합니다.
⦁ PDF 비교(Ctrl+Alt+V): 다른 PDF와 페이지 수, 텍스트, 크기, 회전 차이를 기본 비교합니다.
⦁ 암호 저장(Ctrl+Alt+P): 현재 PDF를 암호화된 PDF로 저장합니다.

2. 편집 상태 되돌리기 (Undo 기능 추가)
⦁ 실행 취소(Ctrl+Z): 표 삽입, 텍스트 삽입, 페이지 삭제, 회전 등 문서에 변형을 가한 직후 이전 상태로 되돌립니다. 대용량 PDF에서는 메모리 보호를 위해 스냅샷이 제한될 수 있습니다.

3. 다중 PDF 작업
⦁ 여러 PDF를 열면 중앙 미리보기 상단에 파일명 탭이 생성됩니다.
⦁ 탭을 클릭하면 해당 PDF로 이동합니다.
⦁ 좌측 페이지/레이어/작업이력 패널은 닫았다가 보기 탭 또는 관련 리본 그룹의 패널 버튼으로 다시 열 수 있습니다.
⦁ 좌측 페이지 패널은 창 폭에 따라 썸네일이 1열, 2열, 3열 이상으로 자동 재배치됩니다.

4. 페이지 보기
⦁ 일반 마우스 휠: 확대된 페이지 안에서는 위/아래로 스크롤하고, 페이지 상단/하단 끝에서 계속 휠을 움직이면 이전/다음 페이지로 넘어갑니다. (렌더링 최적화 적용)
⦁ Ctrl + 마우스 휠: 화면을 확대/축소합니다.
⦁ 폭맞춤(Ctrl+0) / 쪽맞춤(Ctrl+1) / 한쪽 보기(Ctrl+2)를 지원합니다.
⦁ 기본은 한쪽 보기이며, 사용자가 수동으로 축소하면 화면 크기와 배율에 따라 2열·3열·4열 이상의 자동 격자로 모아보기가 조정됩니다.

5. 페이지 편집
⦁ 이전/다음 페이지(PgUp/PgDown): 페이지를 이동합니다.
⦁ 페이지 이동(Ctrl+G): 원하는 페이지 번호를 입력해 바로 이동합니다.
⦁ 페이지 추출(Ctrl+E): 선택 페이지 또는 입력 범위를 별도 PDF로 저장합니다.
⦁ 선택 페이지 바로 추출: 좌측 페이지 패널에서 선택한 페이지만 바로 저장합니다.
⦁ 페이지별 분할(Ctrl+Shift+D): 현재 PDF를 페이지별 개별 PDF로 저장합니다.
⦁ 페이지 순서 변경(Ctrl+Shift+R): 예: 3,1,2,4-6 형식으로 페이지 순서를 변경합니다.
⦁ 페이지 크롭(Ctrl+Shift+C): 선택 페이지에 좌/상/우/하 여백 값을 적용하여 크롭합니다.

6. 이미지 기능
⦁ 현재 페이지 이미지 저장(Ctrl+I): 일반 PDF 이미지 저장 기능입니다. 온맵 추출창으로 전환되지 않으며 PNG/JPG와 DPI를 직접 지정합니다.
⦁ 페이지 이미지 일괄 변환(Ctrl+Shift+I): 일반 PDF의 페이지 범위, 저장 경로, 형식, DPI를 지정하여 변환합니다.
⦁ 일반 이미지 저장 경로·형식·DPI는 한 번 사용하면 사용자가 다시 바꿀 때까지 유지됩니다.
⦁ 내장 이미지 추출(Ctrl+Alt+I): PDF 내부 이미지 객체를 PNG로 추출합니다.

7. 삽입/주석
⦁ 텍스트 / 주석 / 스탬프 삽입 가능.
⦁ 워터마크(Ctrl+Alt+W): 페이지 범위, 위치, 회전 각도를 지정해 반투명 텍스트 워터마크를 삽입합니다.
⦁ 표 삽입(Ctrl+Alt+B): 실시간 미리보기 기능을 제공하는 결재/서명란 삽입 기능입니다.
⦁ 삽입 항목 수정(Ctrl+Alt+E): 텍스트·주석·스탬프·워터마크·표를 삭제하지 않고 수정하며, 저장 후 다시 연 표도 편집합니다.
⦁ 삽입 항목 이동(Ctrl+Alt+M): 항목을 클릭한 뒤 마우스로 드래그하거나 방향키로 부드럽게 이동합니다. Alt+방향키는 0.25pt 정밀 이동, Shift+방향키는 8pt 빠른 이동이며 페이지 밖으로 벗어나지 않습니다.

8. 문서 정리
⦁ 텍스트 추출(Ctrl+Shift+X): 전체 PDF 텍스트를 TXT 파일로 저장합니다.
⦁ 문서 정리(Ctrl+Alt+C): 메타데이터 제거 및 정리 저장을 수행합니다.

9. 인쇄
⦁ 인쇄(Ctrl+P): 시스템 인쇄 대화상자에서 선택한 프린터로 출력합니다.

10. 탐색/검토 패널
⦁ 좌측 패널에서 페이지, 북마크, 주석, 첨부파일, 링크, 검색결과, 최근파일, 작업이력, 레이어를 전환할 수 있습니다.
⦁ 북마크 패널: 현재 쪽 북마크 추가, 이름 변경, 삭제, 더블클릭 이동을 지원합니다.
⦁ 주석 패널: 문서 내 주석 목록, 더블클릭 이동, CSV 저장, 선택 삭제를 지원합니다.
⦁ 첨부파일 패널: PDF 내장 첨부파일 목록 확인과 선택 저장을 지원합니다.
⦁ 검색결과 패널: 문서 검색 결과를 쪽별로 표시하고 더블클릭으로 이동합니다.

11. 온맵 / 레이어 작업
⦁ 좌측 레이어 패널에서 PDF OCG 레이어를 눈 모양 상태로 켜고 끌 수 있습니다.
⦁ 온맵 탭의 자동OFF 설정에서 반복적으로 끌 레이어명을 저장하고, 자동OFF 적용으로 현재 온맵에 즉시 반영할 수 있습니다.
⦁ 온맵 이미지 추출은 온맵으로 확인된 문서에서만 활성화되며, 현재 보이는 레이어 상태 그대로 PNG/JPG 이미지로 저장합니다. 일반 PDF 이미지 저장과 별도 기능입니다.
⦁ 여러 온맵 일괄 추출은 열려 있는 레이어 PDF 전체에 자동OFF 프리셋을 적용한 뒤 PNG로 저장합니다.
⦁ 온맵 감지 시 대용량 지도 성능 보호를 위해 썸네일 생성을 줄이고, 미리보기 렌더링 캐시와 픽셀 제한을 적용합니다.

12. 업데이트/공지/설정/세션
⦁ 하단 공지사항 바: 새 공지사항이나 업데이트 안내가 있을 때 간단한 문구로 표시합니다.
⦁ 업데이트 확인: 사용자가 직접 업데이트 조회를 누른 경우에만 업데이트 진행 창을 표시합니다.
⦁ 설정(Ctrl+,): 기능별 단축키를 사용자가 직접 수정하고 저장할 수 있습니다.
⦁ 설정 내보내기/가져오기: 단축키 등 사용자 설정을 JSON으로 백업하고 복원합니다.
⦁ 세션 저장/복원: 열린 PDF, 현재 페이지, 배율, 보기 상태를 저장하고 다음 작업에 복원합니다.

13. 문의사항 및 피드백
⦁ {TECH_ADVISORY}
""".strip()



    def show_help_dialog(self) -> None:
        dialog = HelpDialog(self.help_text(), self)
        dialog.exec()


    def show_about(self) -> None:
        box = QMessageBox(self)
        box.setWindowTitle("프로그램 정보")
        box.setWindowIcon(official_app_icon())
        pix = official_app_icon_pixmap(96)
        if not pix.isNull():
            box.setIconPixmap(pix)
        else:
            box.setIcon(QMessageBox.Icon.Information)
        box.setText(APP_NAME)
        box.setInformativeText(f"Publisher: {APP_PUBLISHER}\nAuthenticode Publisher: Sunrise Group\n\n{TECH_ADVISORY}")
        box.exec()


    def closeEvent(self, event):  # type: ignore[override]
        dirty_docs = [doc for doc in self.work_docs if doc.dirty]
        if dirty_docs:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle("종료 확인")
            box.setText("저장되지 않은 문서가 있습니다. 종료 전에 처리 방법을 선택하세요.\n\n" + "\n".join(doc.file_name for doc in dirty_docs))
            save_all_btn = box.addButton("모두 저장", QMessageBox.ButtonRole.AcceptRole)
            discard_btn = box.addButton("저장하지 않고 종료", QMessageBox.ButtonRole.DestructiveRole)
            cancel_btn = box.addButton("취소", QMessageBox.ButtonRole.RejectRole)
            box.exec()
            clicked = box.clickedButton()
            # X/Esc or an unknown result is CANCEL, never implicit discard.
            if clicked is None or clicked not in (save_all_btn, discard_btn):
                event.ignore()
                return
            if clicked == save_all_btn:
                for doc in list(dirty_docs):
                    if not self._save_work_doc_as(doc):
                        event.ignore()
                        return
        if hasattr(self, "save_session_state"):
            self.save_session_state(silent=True)
        if hasattr(self, "_save_ui_state"):
            self._save_ui_state()
        if hasattr(self, "mark_clean_shutdown"):
            self.mark_clean_shutdown()
        try:
            if hasattr(self, "onmapRenderShutdownRequested"):
                self.onmapRenderShutdownRequested.emit()
            worker = getattr(self, "_onmap_render_worker", None)
            if worker is not None and hasattr(worker, "shutdown"):
                worker.shutdown()
        except Exception as exc:
            logging.exception("onmap render worker shutdown failed: %s", exc)
        try:
            if hasattr(self, "_shutdown_snapshot_write_threads"):
                self._shutdown_snapshot_write_threads(None)
        except Exception as exc:
            logging.exception("snapshot write thread shutdown on exit failed: %s", exc)
        try:
            if hasattr(self, "_shutdown_layer_atlas_threads"):
                self._shutdown_layer_atlas_threads(None)
        except Exception as exc:
            logging.exception("layer atlas thread shutdown on exit failed: %s", exc)
        for doc in self.work_docs:
            try:
                doc.doc.close()
            except Exception as exc:
                logging.exception("document close on app exit failed: %s", exc)
        try:
            from ..diagnostics.trace import flush_diagnostics
            flush_diagnostics(0.35)
        except Exception:
            pass
        event.accept()
