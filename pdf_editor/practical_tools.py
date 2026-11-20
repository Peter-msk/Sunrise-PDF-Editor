"""Opt-in, offline practical PDF workflows (Sunrise v4.6.3 R06).

This module never modifies an input PDF and never replaces a destination.
Features that cannot guarantee preservation (signed, OCG, AcroForm, embedded
attachments) fail closed rather than silently flattening source information.
"""
from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Callable, Iterable
import json
import math
import os
import shutil
import subprocess
import tempfile
from xml.etree import ElementTree

import fitz


class WorkflowSafetyError(RuntimeError):
    pass


@dataclass(frozen=True)
class JobResult:
    output_paths: tuple[str, ...]
    message: str


def _paths(source: str | Path, destination: str | Path) -> tuple[Path, Path]:
    src = Path(source).resolve(strict=True)
    dst = Path(destination).resolve()
    if src == dst:
        raise WorkflowSafetyError('원본 PDF를 덮어쓸 수 없습니다. 다른 이름을 지정하세요.')
    if dst.exists():
        raise FileExistsError(f'이미 존재하는 결과 파일입니다: {dst}')
    if not dst.parent.is_dir():
        raise FileNotFoundError(f'결과 저장 폴더가 없습니다: {dst.parent}')
    return src, dst


def _new_output(destination: Path, content: bytes) -> None:
    """Exclusive create; do not follow symlinks or overwrite concurrent files."""
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, 'O_BINARY', 0)
    flags |= getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(destination, flags, 0o600)
    try:
        with os.fdopen(fd, 'wb') as fp:
            fp.write(content)
            fp.flush()
            os.fsync(fp.fileno())
    except BaseException:
        destination.unlink(missing_ok=True)
        raise


def _publish_temp(temp: Path, destination: Path) -> None:
    """Stream verified data to an exclusively-created output (bounded RAM)."""
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, 'O_BINARY', 0)
    flags |= getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(destination, flags, 0o600)
    try:
        with temp.open('rb') as source, os.fdopen(fd, 'wb') as output:
            shutil.copyfileobj(source, output, length=1024*1024)
            output.flush()
            os.fsync(output.fileno())
    except BaseException:
        destination.unlink(missing_ok=True)
        raise


def _has_signature(doc: fitz.Document) -> bool:
    for page in doc:
        for widget in page.widgets() or ():
            if getattr(widget, 'field_type_string', '') == 'Signature':
                return True
    # Prefer the PDF signature flags, avoiding whole-document serialization.
    try:
        if hasattr(doc, 'get_sigflags') and int(doc.get_sigflags()) > 0:
            return True
    except Exception:
        pass
    # Some malformed PDFs omit SigFlags; inspect raw objects when practical.
    try:
        for xref in range(1, min(doc.xref_length(), 5000)):
            if doc.xref_is_stream(xref):
                continue
            if '/ByteRange' in doc.xref_object(xref):
                return True
    except Exception:
        pass
    return False


def _has_special(doc: fitz.Document) -> list[str]:
    features = []
    if doc.get_ocgs(): features.append('OCG 레이어/온맵')
    if _has_signature(doc): features.append('전자서명')
    if doc.embfile_count(): features.append('내장 첨부파일')
    if any(next(iter(doc[i].widgets() or ()), None) is not None for i in range(doc.page_count)):
        features.append('양식 필드')
    return features


def _guard(doc: fitz.Document, action: str, *, allow_forms: bool = False) -> None:
    features = _has_special(doc)
    if allow_forms: features = [x for x in features if x != '양식 필드']
    if features:
        raise WorkflowSafetyError(f'{action}은 다음 구조가 있는 PDF에 안전하게 적용할 수 없습니다: ' + ', '.join(features))


def _validate_pdf(path: Path, pages: int) -> None:
    with fitz.open(path) as out:
        if out.needs_pass or out.page_count != pages:
            raise WorkflowSafetyError('결과 PDF의 페이지 수 또는 읽기 상태가 일치하지 않습니다.')
        for page in out:
            if page.rect.is_empty: raise WorkflowSafetyError('결과 PDF에 비정상 페이지가 있습니다.')


def export_word(source: str | Path, destination: str | Path) -> JobResult:
    """Editable paragraphs/tables; PDF typography and layout are not guaranteed."""
    src, dst = _paths(source, destination)
    from docx import Document
    from .word_default_template import new_document_stream
    # Never require a bundled docx/templates/default.docx file on COMPANY PCs.
    # Feed the same python-docx default document as an in-memory binary stream.
    docx = Document(new_document_stream())
    extracted_lines = 0
    with fitz.open(src) as pdf:
        if pdf.needs_pass: raise WorkflowSafetyError('암호 보호 PDF는 먼저 별도 복사본에서 인증하세요.')
        for pnum, page in enumerate(pdf):
            if pnum: docx.add_page_break()
            docx.add_heading(f'페이지 {pnum + 1}', level=2)
            # Reading-order blocks are a best effort; complex columns need review.
            blocks = page.get_text('blocks', sort=True,
                                   flags=fitz.TEXTFLAGS_BLOCKS & ~fitz.TEXT_PRESERVE_IMAGES)
            for block in blocks:
                # A PDF image block can carry raw binary bytes at index 4.
                # It must never be serialized into editable Word paragraphs.
                if len(block) >= 7 and block[6] == 0 and isinstance(block[4], str):
                    for line in block[4].splitlines():
                        if line.strip():
                            docx.add_paragraph(line)
                            extracted_lines += 1
    if not extracted_lines:
        raise WorkflowSafetyError('선택 가능한 텍스트가 없어 Word 문서로 추출할 수 없습니다. 스캔 PDF는 별도 OCR이 필요합니다.')
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / 'export.docx'
        docx.save(path)
        _publish_temp(path, dst)
    return JobResult((str(dst),), 'Word 문서로 텍스트를 추출했습니다. 복잡한 표·서식·이미지 배치는 재검토가 필요합니다.')


def export_excel(source: str | Path, destination: str | Path) -> JobResult:
    """Export detected tables, not arbitrary PDF content as a fake spreadsheet."""
    src, dst = _paths(source, destination)
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook(); wb.remove(wb.active)
    count = 0
    with fitz.open(src) as pdf:
        if pdf.needs_pass: raise WorkflowSafetyError('암호 보호 PDF는 먼저 별도 복사본에서 인증하세요.')
        for page_num, page in enumerate(pdf, 1):
            for table in page.find_tables().tables:
                count += 1
                ws = wb.create_sheet(f'P{page_num}_T{count}'[:31])
                for row in table.extract():
                    # Export detected PDF text as *literal cell values*.
                    # Excel formula inference for strings beginning with '='
                    # must not turn document text into executable formulas.
                    ws.append(['' if cell is None else str(cell) for cell in row])
                    for cell in ws[ws.max_row]:
                        cell.data_type = 's'
                ws.freeze_panes = 'A2'
                for cell in ws[1]:
                    cell.font = Font(bold=True, color='FFFFFF')
                    cell.fill = PatternFill('solid', fgColor='1F6F9F')
                for column in ws.columns:
                    letter = column[0].column_letter
                    ws.column_dimensions[letter].width = min(45, max(12, max(len(str(c.value or '')) for c in column) + 2))
    if not count: raise WorkflowSafetyError('표로 인식된 영역이 없습니다. 임의의 텍스트를 Excel 표로 변환하지 않습니다.')
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / 'export.xlsx'
        wb.save(path)
        _publish_temp(path, dst)
    return JobResult((str(dst),), f'인식된 표 {count}개를 Excel 시트로 저장했습니다. 셀 병합·수식은 재검토해야 합니다.')



def _split_link_signature(page: fitz.Page, *, source_offset: int = 0) -> tuple:
    """Check copied link semantics, ignoring newly-assigned object xrefs."""
    result = []
    for link in page.get_links():
        kind = int(link['kind'])
        rect = tuple(round(float(value), 2) for value in link['from'])
        target = link.get('page')
        if kind == fitz.LINK_GOTO and isinstance(target, int):
            target -= source_offset
        pos = link.get('to')
        if isinstance(pos, fitz.Point):
            pos = tuple(round(float(value), 2) for value in pos)
        result.append((kind, rect, target, pos, link.get('uri'), link.get('file'), link.get('nameddest')))
    return tuple(sorted(result, key=repr))


def split_by_size(source: str | Path, output_dir: str | Path, max_mb: float, *, name_prefix: str | None = None) -> JobResult:
    """Split under an attachment-size limit with bounded memory and verification.

    A bounded binary search finds the largest page range under the size budget;
    unlike repeated 1, 2, 3 ... page serialization this scales to long PDFs.
    Candidates are staged on disk; no destination is published until every
    page can be assigned. The result files are then created exclusively, with
    rollback of files created by *this* invocation on failure.
    """
    src = Path(source).resolve(strict=True)
    folder = Path(output_dir).resolve()
    if not folder.is_dir():
        raise FileNotFoundError(str(folder))
    if isinstance(max_mb, bool) or not isinstance(max_mb, (int, float)) or not math.isfinite(max_mb) or not 0.05 <= max_mb <= 4096:
        raise ValueError('목표 용량은 0.05~4096 MB 사이의 숫자여야 합니다.')
    budget = int(max_mb * 1024 * 1024)
    prefix = str(name_prefix if name_prefix is not None else src.stem)
    if (not prefix or prefix in ('.', '..') or Path(prefix).name != prefix
            or any(ch in prefix for ch in '/\\<>:"|?*') or prefix.endswith((' ', '.'))):
        raise ValueError('결과 파일 이름에 경로 또는 Windows 금지 문자를 넣을 수 없습니다.')

    with tempfile.TemporaryDirectory(prefix='spe_split_') as tmp:
        staging = Path(tmp)
        parts: list[tuple[Path, int]] = []
        with fitz.open(src) as original:
            if original.needs_pass:
                raise WorkflowSafetyError('암호 보호 PDF는 분할할 수 없습니다.')
            _guard(original, '용량 기준 분할')
            if original.get_toc():
                raise WorkflowSafetyError('북마크가 있는 PDF는 문서 목차 손실을 막기 위해 자동 분할을 제한합니다.')
            if original.page_count < 1:
                raise WorkflowSafetyError('분할할 페이지가 없습니다.')

            cursor = 0
            while cursor < original.page_count:
                low, high = cursor, original.page_count - 1
                best_end = -1
                best_data: bytes | None = None
                while low <= high:
                    mid = (low + high) // 2
                    with fitz.open() as part:
                        part.insert_pdf(original, from_page=cursor, to_page=mid, links=True, annots=True)
                        candidate = part.tobytes(garbage=4, deflate=True)
                    if len(candidate) <= budget:
                        best_end, best_data = mid, candidate
                        low = mid + 1
                    else:
                        high = mid - 1
                if best_data is None:
                    raise WorkflowSafetyError(
                        f'{cursor + 1}쪽 한 장이 목표 용량을 초과합니다. 먼저 PDF 압축 기능을 사용하세요.'
                    )
                # insert_pdf drops internal GoTo links to pages omitted from
                # the selected range. Reject rather than silently lose them.
                for source_index in range(cursor, best_end + 1):
                    for link in original[source_index].get_links():
                        if link.get('kind') == fitz.LINK_GOTO:
                            target = link.get('page', -1)
                            if not isinstance(target, int) or not cursor <= target <= best_end:
                                raise WorkflowSafetyError(
                                    f'{source_index + 1}쪽의 내부 링크가 다른 분할 파일을 가리켜 링크 손실이 발생합니다.'
                                )
                staged = staging / f'part_{len(parts) + 1:03d}.pdf'
                staged.write_bytes(best_data)
                # Validate the staged PDF and preserved link meaning before
                # any result becomes visible in the user's output folder.
                _validate_pdf(staged, best_end - cursor + 1)
                with fitz.open(staged) as staged_doc:
                    for source_index in range(cursor, best_end + 1):
                        expected_links = _split_link_signature(original[source_index], source_offset=cursor)
                        actual_links = _split_link_signature(staged_doc[source_index - cursor])
                        if expected_links != actual_links:
                            raise WorkflowSafetyError(
                                f'{source_index + 1}쪽 분할 결과에서 링크 구조가 달라졌습니다.'
                            )
                parts.append((staged, best_end - cursor + 1))
                best_data = None
                cursor = best_end + 1

        destinations = [folder / f'{prefix}_part{i:03d}.pdf' for i in range(1, len(parts) + 1)]
        if any(path.exists() or path.resolve() == src for path in destinations):
            raise FileExistsError('분할 결과 파일 중 이미 존재하는 파일이 있습니다. 별도 폴더나 이름을 사용하세요.')
        created: list[Path] = []
        try:
            for (staged, pages), path in zip(parts, destinations):
                _publish_temp(staged, path)
                created.append(path)
                if path.stat().st_size > budget:
                    raise WorkflowSafetyError('분할 결과가 용량 검증을 통과하지 못했습니다.')
                _validate_pdf(path, pages)
        except BaseException:
            for path in created:
                path.unlink(missing_ok=True)
            raise

    return JobResult(tuple(map(str, destinations)), f'{len(destinations)}개 파일로 나누었습니다. 파일별 제한 {max_mb:g}MB')

def flatten_copy(source: str | Path, destination: str | Path) -> JobResult:
    src, dst = _paths(source, destination)
    with fitz.open(src) as original:
        if original.needs_pass: raise WorkflowSafetyError('암호 보호 PDF는 평탄화할 수 없습니다.')
        _guard(original, '평탄화', allow_forms=True)
        pages = original.page_count
        with fitz.open(stream=original.tobytes(), filetype='pdf') as work:
            if not hasattr(work, 'bake'):
                raise WorkflowSafetyError('현재 PyMuPDF 버전은 주석·양식 평탄화(bake)를 지원하지 않습니다.')
            work.bake(annots=True, widgets=True)
            payload = work.tobytes(garbage=4, deflate=True)
    with tempfile.TemporaryDirectory() as temp:
        p = Path(temp) / 'flatten.pdf'
        p.write_bytes(payload)
        _validate_pdf(p, pages)
        with fitz.open(p) as check:
            if any(next(iter(page.annots() or ()), None) is not None or next(iter(page.widgets() or ()), None) is not None for page in check):
                raise WorkflowSafetyError('평탄화 후 주석 또는 양식 필드가 남았습니다.')
        _publish_temp(p, dst)
    return JobResult((str(dst),), '주석·양식 외관을 새 PDF에 고정했습니다. 원래의 수정 가능 필드는 보존되지 않습니다.')


def add_image_signature(source: str | Path, destination: str | Path, image_file: str | Path, *, page_number: int = -1, rect: tuple[float, float, float, float] | None = None) -> JobResult:
    src, dst = _paths(source, destination)
    picture = Path(image_file).resolve(strict=True)
    if picture.suffix.lower() not in {'.png', '.jpg', '.jpeg'}: raise ValueError('서명 이미지는 PNG/JPG만 지원합니다.')
    with fitz.open(src) as original:
        _guard(original, '서명 이미지 삽입')
        if original.needs_pass: raise WorkflowSafetyError('암호 보호 PDF는 서명 이미지를 삽입할 수 없습니다.')
        with fitz.open(stream=original.tobytes(), filetype='pdf') as work:
            index = page_number - 1 if page_number > 0 else work.page_count - 1
            if index < 0 or index >= work.page_count: raise ValueError('페이지 번호가 유효하지 않습니다.')
            page = work[index]
            target = fitz.Rect(rect) if rect else fitz.Rect(page.rect.width-180, page.rect.height-105, page.rect.width-35, page.rect.height-45)
            if not page.rect.contains(target) or target.is_empty: raise ValueError('서명 영역이 페이지 밖에 있습니다.')
            page.insert_image(target, filename=str(picture), keep_proportion=True, overlay=True)
            payload = work.tobytes(garbage=4, deflate=True)
            count = work.page_count
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / 'signed_image.pdf'; path.write_bytes(payload)
        _validate_pdf(path, count)
        _publish_temp(path, dst)
    return JobResult((str(dst),), '서명 이미지를 삽입했습니다. 인증서 기반 전자서명은 아니며 법적 신원 인증을 제공하지 않습니다.')


def sign_with_certificate(source: str | Path, destination: str | Path, pfx_path: str | Path, password: str) -> JobResult:
    """Cryptographic PKCS#12 signing; requires optional pyHanko locally."""
    src, dst = _paths(source, destination)
    cert = Path(pfx_path).resolve(strict=True)
    if cert.suffix.lower() not in {'.p12', '.pfx'}: raise ValueError('인증서는 .p12 또는 .pfx 파일을 선택하세요.')
    try:
        from pyhanko.sign import signers
        from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    except ImportError as exc:
        raise WorkflowSafetyError('인증서 서명에는 별도 검증된 pyHanko 설치가 필요합니다. 미설치 상태에서 서명 성공으로 처리하지 않습니다.') from exc
    with fitz.open(src) as opened:
        if opened.needs_pass: raise WorkflowSafetyError('암호 보호 PDF 인증이 필요합니다.')
        if _has_signature(opened): raise WorkflowSafetyError('이미 서명된 PDF에 추가 서명은 별도의 증분 서명 정책이 필요합니다.')
    signer = signers.SimpleSigner.load_pkcs12(str(cert), passphrase=password.encode('utf-8'))
    if signer is None: raise WorkflowSafetyError('인증서 또는 비밀번호를 확인할 수 없습니다.')
    with src.open('rb') as stream:
        writer = IncrementalPdfFileWriter(stream)
        result = signers.sign_pdf(writer, signature_meta=signers.PdfSignatureMetadata(field_name='SunriseSignature'), signer=signer)
        payload = result.getvalue() if hasattr(result, 'getvalue') else bytes(result)
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp)/'signed.pdf'; path.write_bytes(payload)
        with fitz.open(path) as check:
            if check.page_count < 1 or not _has_signature(check):
                raise WorkflowSafetyError('전자서명 결과의 서명 필드를 확인할 수 없습니다.')
        _publish_temp(path, dst)
    return JobResult((str(dst),), 'PKCS#12 인증서 서명 파일을 생성했습니다. 최종 서명 신뢰성/유효기간은 공인 검증기로 확인하세요.')


def _verapdf_2b_compliant(xml_report: str) -> bool:
    """Accept one explicit, successful PDF/A-2b validation result only.

    stderr, textual summaries, multiple reports and unrelated profile results
    must never satisfy the publication gate.
    """
    if not isinstance(xml_report, str) or not xml_report or len(xml_report) > 2_000_000:
        return False
    try:
        root = ElementTree.fromstring(xml_report)
    except ElementTree.ParseError:
        return False
    results = [element for element in root.iter()
               if element.tag.rsplit('}', 1)[-1] == 'validationReport']
    if len(results) != 1 or results[0].get('isCompliant') != 'true':
        return False
    profile = results[0].get('profileName', '')
    if not profile:
        # veraPDF versions can omit the profile name. The --flavour 2b
        # invocation above still enforces the requested profile.
        return True
    normalized = ''.join(profile.lower().split()).replace('-', '')
    return normalized.startswith('pdf/a2b') or normalized.startswith('pdfa2b')


def export_pdfa(source: str | Path, destination: str | Path, *, ghostscript: str = '', verifier: str = '') -> JobResult:
    """Do not label a PDF PDF/A unless a real conformance validator passes."""
    src, dst = _paths(source, destination)
    gs = shutil.which(ghostscript) if ghostscript else (shutil.which('gswin64c') or shutil.which('gs'))
    vera = shutil.which(verifier) if verifier else shutil.which('verapdf')
    if not gs or not vera:
        raise WorkflowSafetyError('PDF/A-2b 생성에는 Ghostscript와 veraPDF 검증기가 모두 필요합니다. 검증기가 없으면 완료 처리하지 않습니다.')
    with fitz.open(src) as pdf:
        _guard(pdf, 'PDF/A 변환')
        if pdf.needs_pass: raise WorkflowSafetyError('암호 보호 PDF는 PDF/A로 자동 변환할 수 없습니다.')
        pages = pdf.page_count
    with tempfile.TemporaryDirectory() as temp:
        output = Path(temp)/'converted.pdf'
        command = [gs, '-dBATCH', '-dNOPAUSE', '-dSAFER', '-sDEVICE=pdfwrite', '-dPDFA=2', '-dPDFACompatibilityPolicy=1', '-sColorConversionStrategy=RGB', f'-sOutputFile={output}', str(src)]
        run = subprocess.run(command, capture_output=True, text=True, timeout=240, check=False)
        if run.returncode != 0 or not output.exists():
            raise WorkflowSafetyError('Ghostscript PDF/A 변환 실패: ' + run.stderr[-500:])
        _validate_pdf(output, pages)
        # Match the requested PDF/A-2b profile, then parse the actual veraPDF
        # validation report. Searching a combined stdout/stderr substring would
        # accept an unrelated log line or a different profile as success.
        verify = subprocess.run([vera, '--format', 'xml', '--flavour', '2b', str(output)],
                                capture_output=True, text=True, timeout=120, check=False)
        if verify.returncode != 0 or not _verapdf_2b_compliant(verify.stdout):
            raise WorkflowSafetyError('PDF/A-2b 적합성 검증 실패 또는 검증 결과를 확인할 수 없습니다. 결과를 배포하지 않습니다.')
        _publish_temp(output, dst)
    return JobResult((str(dst),), 'veraPDF 적합성 검사를 통과한 PDF/A 사본을 생성했습니다.')


def compare_visual(source: str | Path, other: str | Path, output_dir: str | Path, *, dpi: int = 90) -> JobResult:
    """Create before/after/difference PNGs, including newly added/removed pages."""
    from PIL import Image, ImageChops, ImageDraw
    left = Path(source).resolve(strict=True)
    right = Path(other).resolve(strict=True)
    output = Path(output_dir).resolve()
    if not output.is_dir():
        raise FileNotFoundError(str(output))
    if not 60 <= dpi <= 180:
        raise ValueError('화면 비교 DPI는 60~180을 권장합니다.')
    changes: list[tuple[str, Path]] = []
    summary: list[str] = []
    added_pages: list[int] = []
    removed_pages: list[int] = []
    with tempfile.TemporaryDirectory(prefix='spe_compare_') as work:
        with fitz.open(left) as a, fitz.open(right) as b:
            if a.needs_pass or b.needs_pass:
                raise WorkflowSafetyError('암호 보호 문서는 별도 인증 후 비교하세요.')
            for index in range(max(a.page_count, b.page_count)):
                a_exists = index < a.page_count
                b_exists = index < b.page_count
                for exists, pdf in ((a_exists, a), (b_exists, b)):
                    if exists:
                        bounds = pdf[index].rect
                        if bounds.width * bounds.height * (dpi / 72.0) ** 2 > 11_000_000:
                            raise WorkflowSafetyError('비교 페이지가 너무 커 메모리 보호를 위해 중단했습니다. DPI를 낮추세요.')
                if a_exists:
                    image_a = _render_pil(a[index], dpi)
                if b_exists:
                    image_b = _render_pil(b[index], dpi)
                if not a_exists:
                    added_pages.append(index + 1)
                    summary.append(f'{index + 1}: 비교 PDF에만 존재하는 추가 페이지')
                elif not b_exists:
                    removed_pages.append(index + 1)
                    summary.append(f'{index + 1}: 기준 PDF에만 존재하는 제거 페이지')
                if not a_exists or not b_exists:
                    image = image_a if a_exists else image_b
                    if image.width * image.height > 11_000_000:
                        raise WorkflowSafetyError('비교 페이지가 너무 커 메모리 보호를 위해 중단했습니다. DPI를 낮추세요.')
                    blank = Image.new('RGB', image.size, 'white')
                    if not a_exists:
                        image_a = blank
                    else:
                        image_b = blank
                else:
                    if image_a.size != image_b.size:
                        summary.append(f'{index + 1}: 페이지 크기 차이')
                width = max(image_a.width, image_b.width)
                height = max(image_a.height, image_b.height)
                if width * height > 11_000_000:
                    raise WorkflowSafetyError('비교 페이지가 너무 커 메모리 보호를 위해 중단했습니다. DPI를 낮추세요.')
                canvas_a = Image.new('RGB', (width, height), 'white')
                canvas_b = Image.new('RGB', (width, height), 'white')
                canvas_a.paste(image_a, (0, 0))
                canvas_b.paste(image_b, (0, 0))
                # A channel-aware bounding box catches faint watermarks and
                # one-level RGB changes; greyscale conversion/thresholding
                # would silently miss some differences.
                region = ImageChops.difference(canvas_a, canvas_b).getbbox()
                if region is None and a_exists and b_exists and image_a.size == image_b.size:
                    continue
                overlay = canvas_b.copy()
                draw = ImageDraw.Draw(overlay)
                draw.rectangle(region or (0, 0, width - 1, height - 1), outline=(230, 45, 45), width=max(2, dpi // 30))
                combined = Image.new('RGB', (width * 3, height + 32), '#DFE7ED')
                combined.paste(canvas_a, (0, 32))
                combined.paste(canvas_b, (width, 32))
                combined.paste(overlay, (width * 2, 32))
                titles = ImageDraw.Draw(combined)
                for pos, label in enumerate(('BEFORE', 'AFTER', 'DIFFERENCE')):
                    titles.text((pos * width + 8, 8), label, fill=(20, 50, 80))
                if not a_exists:
                    titles.text((8, 18), 'PAGE MISSING', fill=(190, 35, 35))
                elif not b_exists:
                    titles.text((width + 8, 18), 'PAGE MISSING', fill=(190, 35, 35))
                buf = BytesIO()
                combined.save(buf, format='PNG')
                name = f'compare_page_{index + 1:04d}.png'
                staged_path = Path(work) / name
                staged_path.write_bytes(buf.getvalue())
                changes.append((name, staged_path))
                if a_exists and b_exists:
                    summary.append(f'{index + 1}: 차이 영역 {region}')
        names = [name for name, _ in changes] + ['compare_report.json']
        if any((output / name).exists() for name in names):
            raise FileExistsError('비교 결과 이름이 이미 존재합니다. 다른 출력 폴더를 사용하세요.')
        report = json.dumps({
            'source': str(left), 'other': str(right), 'changed_pages': len(changes),
            'added_pages': added_pages, 'removed_pages': removed_pages,
            'details': summary,
        }, ensure_ascii=False, indent=2).encode('utf-8')
        report_staged = Path(work) / 'compare_report.json'
        report_staged.write_bytes(report)
        created: list[Path] = []
        try:
            for name, staged in [*changes, ('compare_report.json', report_staged)]:
                path = output / name
                _publish_temp(staged, path)
                created.append(path)
        except BaseException:
            for path in created:
                path.unlink(missing_ok=True)
            raise
        return JobResult(tuple(map(str, created)), f'{len(changes)}개 변경 페이지에 차이 위치를 표시했습니다.')

def _render_pil(page: fitz.Page, dpi: int):
    from PIL import Image
    pix = page.get_pixmap(matrix=fitz.Matrix(dpi/72.0, dpi/72.0), colorspace=fitz.csRGB, alpha=False)
    return Image.frombytes('RGB', (pix.width, pix.height), pix.samples)


def _deskew_angle(image) -> float:
    """Determine +/-3 degree correction from projection sharpness (scan-only)."""
    from PIL import Image, ImageOps
    import numpy as np
    preview = image.convert('L')
    preview.thumbnail((600,600))
    # Scanned text produces more horizontal-row contrast when aligned.
    gray = np.array(ImageOps.autocontrast(preview), dtype=np.uint8)
    ink = (gray < 165).astype('uint8')
    if ink.sum() < 40: return 0.0
    normalized = Image.fromarray(ink*255, 'L')
    best_score = -1.0
    best_angle = 0.0
    for tick in range(-12, 13):
        angle = tick / 4.0
        rotated = normalized.rotate(angle, expand=False, fillcolor=0)
        rows = np.array(rotated, dtype=np.float32).sum(axis=1)
        score = float(((rows[1:]-rows[:-1])**2).mean())
        if score > best_score: best_score, best_angle = score, angle
    return best_angle if abs(best_angle) >= 0.25 else 0.0


def deskew_scanned_copy(source: str | Path, destination: str | Path, *, dpi: int = 160) -> JobResult:
    """Opt-in rasterization only for plain image-based scans. Never alter OCG/vector.

    This intentionally refuses selectable text, annotations, forms, bookmarks,
    attachments, signatures and layered PDFs, because rasterization would
    destroy those features. Even an image-only scan gets a separate file.
    """
    from PIL import Image
    src, dst = _paths(source, destination)
    if not 100 <= dpi <= 300: raise ValueError('스캔 보정은 100~300 DPI만 지원합니다.')
    with fitz.open(src) as original:
        if original.needs_pass: raise WorkflowSafetyError('암호 보호 PDF는 스캔 보정을 할 수 없습니다.')
        _guard(original, '스캔 보정')
        if original.get_toc(): raise WorkflowSafetyError('목차가 있는 문서는 스캔 이미지 재구성을 제한합니다.')
        with fitz.open() as out:
            angles = []
            for index, page in enumerate(original):
                if page.get_text().strip():
                    raise WorkflowSafetyError(f'{index+1}쪽에 선택 가능한 텍스트가 있어 원본 구조 손상 방지를 위해 중단했습니다.')
                # Strictly image-only pages: do not rasterize vector drawing content.
                if page.get_drawings():
                    raise WorkflowSafetyError(f'{index+1}쪽에 벡터 도형이 있어 스캔 보정에서 제외합니다.')
                if next(iter(page.annots() or ()), None) is not None:
                    raise WorkflowSafetyError('주석이 있는 페이지는 스캔 보정을 제한합니다.')
                if page.get_links():
                    raise WorkflowSafetyError(f'{index+1}쪽에 링크가 있어 스캔 보정에서 데이터가 손실될 수 있습니다.')
                if not page.get_image_info():
                    raise WorkflowSafetyError(f'{index+1}쪽에 래스터 이미지가 없어 이미지 스캔으로 판정할 수 없습니다.')
                estimate = page.rect.width * page.rect.height * (dpi / 72.0) ** 2
                if estimate > 12_000_000:
                    raise WorkflowSafetyError(
                        f'{index + 1}쪽 스캔이 너무 커 메모리 보호를 위해 중단했습니다. DPI를 낮추세요.'
                    )
                picture = _render_pil(page, dpi)
                angle = _deskew_angle(picture)
                if angle: picture = picture.rotate(angle, Image.Resampling.BICUBIC, expand=False, fillcolor='white')
                buffer = BytesIO(); picture.save(buffer, format='JPEG', quality=92)
                out_page = out.new_page(width=page.rect.width, height=page.rect.height)
                out_page.insert_image(out_page.rect, stream=buffer.getvalue())
                angles.append(round(angle, 2))
            # Reconstructing image-only pages must not silently discard
            # document metadata or explicit page-label numbering.
            preserved = {key: original.metadata.get(key, '') for key in (
                'title', 'author', 'subject', 'keywords', 'creator', 'producer',
                'creationDate', 'modDate', 'trapped') if original.metadata.get(key)}
            if preserved:
                out.set_metadata(preserved)
            labels = original.get_page_labels() if hasattr(original, 'get_page_labels') else []
            if labels:
                if not hasattr(out, 'set_page_labels'):
                    raise WorkflowSafetyError('페이지 번호 레이블을 보존할 수 없어 스캔 보정을 제한합니다.')
                out.set_page_labels(labels)
            payload = out.tobytes(garbage=4, deflate=True)
            pages = out.page_count
    with tempfile.TemporaryDirectory() as temp:
        p = Path(temp)/'deskew.pdf'; p.write_bytes(payload)
        _validate_pdf(p, pages)
        with fitz.open(p) as check:
            if any(check.metadata.get(key) != value for key, value in preserved.items()):
                raise WorkflowSafetyError('스캔 보정 결과의 문서 메타데이터가 달라졌습니다.')
            if labels and check.get_page_labels() != labels:
                raise WorkflowSafetyError('스캔 보정 결과의 페이지 레이블이 달라졌습니다.')
        _publish_temp(p, dst)
    return JobResult((str(dst),), f'스캔 페이지 {pages}쪽 보정 완료. 각 페이지 회전 각도: {angles}도. 새 PDF는 이미지 기반입니다.')


def rotate_copy(source: str | Path, destination: str | Path, *, clockwise_degrees: int = 90) -> JobResult:
    """Batch-friendly page rotation, never changing the input file."""
    if clockwise_degrees not in (90, 180, 270):
        raise ValueError('90, 180, 270도 회전만 지원합니다.')
    src, dst = _paths(source, destination)
    with fitz.open(src) as original:
        if original.needs_pass: raise WorkflowSafetyError('암호 보호 PDF는 별도 인증 후 처리하세요.')
        _guard(original, '일괄 회전')
        with fitz.open(stream=original.tobytes(), filetype='pdf') as work:
            for page in work:
                page.set_rotation((page.rotation + clockwise_degrees) % 360)
            payload = work.tobytes(garbage=4, deflate=True)
            expected = work.page_count
    with tempfile.TemporaryDirectory() as tmp:
        candidate = Path(tmp) / 'rotated.pdf'; candidate.write_bytes(payload)
        _validate_pdf(candidate, expected)
        _publish_temp(candidate, dst)
    return JobResult((str(dst),), f'전체 페이지를 {clockwise_degrees}도 회전한 새 PDF를 저장했습니다.')


def batch_compress(source: str | Path, destination: str | Path, *, target_mb: float = 10.0,
                   preset: str = 'balanced') -> JobResult:
    """Reuse R05's verified compression engine, including OCG lossless safety."""
    src, dst = _paths(source, destination)
    from .pdf_compression import compress_pdf_copy
    with fitz.open(src) as pdf:
        result = compress_pdf_copy(pdf, dst, preset=preset, target_mb=target_mb,
                                   protected_paths=(src,), reference_bytes=src.stat().st_size)
    return JobResult((str(result.output_path),),
                     f'압축 검증 완료: {result.initial_bytes / 1048576:.2f}MB → '
                     f'{result.output_bytes / 1048576:.2f}MB ({result.reduction_pct:.1f}% 감소). '
                     + ('목표 용량 충족.' if result.target_met else '목표 용량은 충족하지 못했습니다.'))


def _unused_batch_destination(base: Path) -> Path:
    """Select a free name; actual writing still uses exclusive creation."""
    candidate = base
    suffix = 2
    while candidate.exists():
        candidate = base.with_name(f'{base.stem}_{suffix}{base.suffix}')
        suffix += 1
    return candidate


def _unused_split_prefix(folder: Path, original: str) -> str:
    """Avoid colliding with any previous split part for the same prefix."""
    candidate = original
    suffix = 2
    while any(folder.glob(f'{candidate}_part[0-9][0-9][0-9].pdf')):
        candidate = f'{original}_{suffix}'
        suffix += 1
    return candidate


def run_batch(inputs: Iterable[str | Path], output_folder: str | Path, operation: str, *,
              target_mb: float = 10.0, preset: str = 'balanced',
              progress: Callable[[int, int], None] | None = None) -> tuple[list[dict], list[dict]]:
    """Independent per-file jobs; errors never block subsequent items.

    For split operations one input produces many PDFs. Other supported jobs
    produce one output each. No network calls or external document upload.
    """
    paths = list(inputs)
    if not paths: raise ValueError('작업할 PDF가 없습니다.')
    if len(paths) > 500: raise ValueError('한 번에 최대 500개 PDF를 처리할 수 있습니다.')
    folder = Path(output_folder).resolve()
    if not folder.is_dir(): raise FileNotFoundError(str(folder))
    supported = {'word', 'excel', 'split', 'flatten', 'deskew', 'compress', 'rotate'}
    if operation not in supported: raise ValueError(f'지원되지 않는 일괄 작업: {operation}')
    results: list[dict] = []; errors: list[dict] = []
    for index, input_path in enumerate(paths, 1):
        src = Path(input_path).resolve()
        try:
            if src.suffix.lower() != '.pdf': raise ValueError('PDF 파일만 처리합니다.')
            if operation == 'word': result = export_word(src, _unused_batch_destination(folder/(src.stem+'.docx')))
            elif operation == 'excel': result = export_excel(src, _unused_batch_destination(folder/(src.stem+'.xlsx')))
            elif operation == 'split': result = split_by_size(src, folder, target_mb, name_prefix=_unused_split_prefix(folder, src.stem))
            elif operation == 'flatten': result = flatten_copy(src, _unused_batch_destination(folder/(src.stem+'_flat.pdf')))
            elif operation == 'deskew': result = deskew_scanned_copy(src, _unused_batch_destination(folder/(src.stem+'_straightened.pdf')))
            elif operation == 'compress':
                # Two input folders can contain the same name. Keep previous
                # outputs intact, including results of earlier batch items.
                base = folder / (src.stem + '_compressed.pdf')
                result = batch_compress(src, _unused_batch_destination(base), target_mb=target_mb, preset=preset)
            elif operation == 'rotate': result = rotate_copy(src, _unused_batch_destination(folder/(src.stem+'_rotated.pdf')))
            results.append({'source':str(src), 'outputs':list(result.output_paths), 'message':result.message})
        except Exception as exc:
            errors.append({'source':str(src), 'error':str(exc)})
        finally:
            if progress is not None:
                progress(index, len(paths))
    return results, errors
