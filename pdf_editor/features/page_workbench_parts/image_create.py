from __future__ import annotations

from ._imports import *


class PageImageCreateMixin:
    def create_pdf_from_images(self) -> None:
        dialog = ImageToPdfDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        new_doc = None
        progress = None
        temp_path = None
        try:
            image_paths = [Path(p) for p in dialog.image_paths()]
            if not image_paths:
                raise RuntimeError("PDF로 변환할 이미지가 없습니다.")
            requested_out = Path(dialog.output_path()).with_suffix(".pdf")
            out_path = self._protected_pdf_output_path(
                requested_out,
                operation_name="이미지 PDF 만들기",
                source_paths=[],
                protect_open_documents=True,
            )
            if out_path is None:
                return
            out_path.parent.mkdir(parents=True, exist_ok=True)
            temp_path = out_path.with_name(f".{out_path.stem}.imagepdf_{uuid.uuid4().hex}.tmp.pdf")
            paper_mode = dialog.paper_mode()
            fit_mode = dialog.fit_mode()
            margin_pt = float(dialog.margin_mm()) * 72.0 / 25.4
            dpi = max(72, int(dialog.dpi()))

            new_doc = fitz.open()
            progress = QProgressDialog("이미지를 PDF로 변환 중...", "취소", 0, len(image_paths), self)
            progress.setWindowTitle(APP_NAME)
            progress.setMinimumDuration(500)
            progress.setAutoClose(False)
            progress.setAutoReset(False)
            canceled = False
            for pos, img_path in enumerate(image_paths):
                progress.setValue(pos)
                QApplication.processEvents()
                if progress.wasCanceled():
                    canceled = True
                    break
                webp_png = None
                if img_path.suffix.lower() == ".webp":
                    # Some Qt installations cannot decode WebP, and MuPDF
                    # cannot embed the native WebP stream. Use Pillow for this
                    # advertised input format and normalize it only in memory.
                    from io import BytesIO
                    from PIL import Image, ImageOps
                    with Image.open(img_path) as raw_image:
                        img_width, img_height = raw_image.size
                        if img_width * img_height > 60_000_000:
                            raise RuntimeError(f"이미지가 너무 큽니다(6천만 픽셀 초과): {img_path.name}")
                        normalized = ImageOps.exif_transpose(raw_image)
                        img_width, img_height = normalized.size
                        with BytesIO() as buffer:
                            rgba = "A" in normalized.getbands() or "transparency" in normalized.info
                            normalized.convert("RGBA" if rgba else "RGB").save(buffer, format="PNG")
                            webp_png = buffer.getvalue()
                else:
                    qimg = QImage(str(img_path))
                    if qimg.isNull():
                        raise RuntimeError(f"이미지를 읽을 수 없습니다: {img_path}")
                    img_width, img_height = qimg.width(), qimg.height()
                    if int(img_width) * int(img_height) > 60_000_000:
                        raise RuntimeError(f"이미지가 너무 큽니다(6천만 픽셀 초과): {img_path.name}")
                if paper_mode == "image":
                    page_w = max(1.0, float(img_width) * 72.0 / dpi)
                    page_h = max(1.0, float(img_height) * 72.0 / dpi)
                else:
                    page_w, page_h = self._pdf_page_size_from_mode(paper_mode)
                page = new_doc.new_page(width=page_w, height=page_h)
                content = fitz.Rect(margin_pt, margin_pt, page_w - margin_pt, page_h - margin_pt)
                if content.width <= 1 or content.height <= 1:
                    content = fitz.Rect(0, 0, page_w, page_h)
                img_w, img_h = float(img_width), float(img_height)
                if fit_mode == "stretch":
                    target = content
                else:
                    scale_x = content.width / max(1.0, img_w)
                    scale_y = content.height / max(1.0, img_h)
                    scale = max(scale_x, scale_y) if fit_mode == "cover" else min(scale_x, scale_y)
                    draw_w = img_w * scale
                    draw_h = img_h * scale
                    x0 = content.x0 + (content.width - draw_w) / 2.0
                    y0 = content.y0 + (content.height - draw_h) / 2.0
                    target = fitz.Rect(x0, y0, x0 + draw_w, y0 + draw_h)
                if webp_png is not None:
                    page.insert_image(target, stream=webp_png, keep_proportion=False)
                else:
                    page.insert_image(target, filename=str(img_path), keep_proportion=False)

            self._finish_progress_dialog(progress, final_value=len(image_paths))
            progress = None
            if canceled:
                QMessageBox.information(self, "이미지 PDF 생성 취소", "작업을 취소했습니다. 기존 결과 파일은 변경하지 않았습니다.")
                return
            if new_doc.page_count != len(image_paths):
                raise RuntimeError(
                    f"생성 페이지 수 검증 실패: 이미지 {len(image_paths)}개 / PDF {new_doc.page_count}쪽"
                )
            new_doc.save(temp_path, garbage=4, deflate=True)
            if not temp_path.exists() or temp_path.stat().st_size <= 0:
                raise RuntimeError("이미지 PDF 임시 결과가 생성되지 않았습니다.")
            with fitz.open(temp_path) as verified:
                if int(verified.page_count) != len(image_paths):
                    raise RuntimeError(
                        f"이미지 PDF 재검증 실패: 예상 {len(image_paths)}쪽 / 결과 {verified.page_count}쪽"
                    )
            # Publish only if no other process has created the destination.
            # A late collision must not replace an existing PDF or original.
            os.link(temp_path, out_path)
            QMessageBox.information(self, "이미지 PDF 생성 완료", f"PDF를 생성했습니다.\n\n{out_path}")
            if dialog.open_after_create():
                try:
                    self._open_one_pdf(out_path)
                    self.set_active_document(len(self.work_docs) - 1)
                except Exception as open_exc:
                    QMessageBox.warning(self, "PDF 열기 실패", f"PDF는 생성했지만 자동으로 열지 못했습니다.\n\n{open_exc}")
        except Exception as exc:
            logging.exception("create pdf from images failed: %s", exc)
            QMessageBox.critical(self, "이미지 PDF 생성 실패", str(exc))
        finally:
            self._finish_progress_dialog(progress)
            if new_doc is not None:
                try:
                    new_doc.close()
                except Exception:
                    pass
            if temp_path is not None:
                try:
                    if temp_path.exists():
                        temp_path.unlink()
                except Exception:
                    logging.exception("image pdf temp cleanup failed: %s", temp_path)
