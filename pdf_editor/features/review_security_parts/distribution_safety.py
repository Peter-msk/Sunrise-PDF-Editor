"""Fail-closed, clone-only PDF distribution cleanup.

Never claim a document was cleaned if even one selected object survives or an
unexpected embedded file disappears. This is NOT a certified privacy scrubber.
"""
from __future__ import annotations


def _count_annotations(page) -> int:
    result = 0
    current = page.first_annot
    while current is not None:
        result += 1
        current = current.next
    return result


def _embedded_names(pdf) -> list[str]:
    return list(pdf.embfile_names()) if hasattr(pdf, 'embfile_names') else []


def cleanup_clone_pdf(pdf, *, metadata: bool, annotations: bool, links: bool, attachments: bool) -> dict[str, int]:
    """Mutate ONLY a separate PDF clone; validate every requested deletion."""
    if not any((metadata, annotations, links, attachments)):
        return dict(annotations=0, links=0, attachments=0)
    # A generic rewrite of signed/form/OCG documents is not safe to promise.
    if hasattr(pdf, 'get_ocgs') and pdf.get_ocgs():
        raise RuntimeError('온맵/OCG 레이어 문서는 구조 손실 방지를 위해 배포용 클린업을 제한합니다.')
    for page in pdf:
        for widget in list(page.widgets() or []):
            if getattr(widget, 'field_type_string', '') == 'Signature':
                raise RuntimeError('전자서명 필드가 있는 PDF의 배포용 클린업은 지원하지 않습니다.')
            raise RuntimeError('양식 필드가 있는 PDF의 배포용 클린업은 구조 보존을 보증할 수 없어 중단했습니다.')

    removed = dict(annotations=0, links=0, attachments=0)
    if metadata:
        pdf.set_metadata({})
        if any(pdf.metadata.get(key) for key in ('title','author','subject','keywords','creator','producer')):
            raise RuntimeError('메타데이터 제거 검증에 실패했습니다.')
    for page in pdf:
        if annotations:
            while page.first_annot is not None:
                before = _count_annotations(page)
                page.delete_annot(page.first_annot)
                after = _count_annotations(page)
                if after != before - 1:
                    raise RuntimeError('선택한 주석이 실제 삭제되지 않아 클린업을 중단했습니다.')
                removed['annotations'] += 1
        if links:
            while page.get_links():
                before = list(page.get_links())
                page.delete_link(before[0])
                after = list(page.get_links())
                if len(after) != len(before) - 1:
                    raise RuntimeError('링크가 실제 삭제되지 않아 클린업을 중단했습니다.')
                removed['links'] += 1
    if attachments:
        while _embedded_names(pdf):
            before = _embedded_names(pdf)
            pdf.embfile_del(before[0])
            after = _embedded_names(pdf)
            if after != before[1:]:
                raise RuntimeError('첨부파일 삭제 대상이 일치하지 않아 클린업을 중단했습니다.')
            removed['attachments'] += 1
    return removed


def verify_cleanup_output(pdf, *, metadata: bool, annotations: bool, links: bool, attachments: bool) -> None:
    """Verify output after serialization and reopening, not just in-memory."""
    if metadata and any((pdf.metadata or {}).get(key) for key in ('title','author','subject','keywords','creator','producer')):
        raise RuntimeError('저장된 PDF에 메타데이터가 남아 있습니다.')
    if annotations and any(p.first_annot is not None for p in pdf):
        raise RuntimeError('저장된 PDF에 제거 대상 주석이 남아 있습니다.')
    if links and any(p.get_links() for p in pdf):
        raise RuntimeError('저장된 PDF에 제거 대상 링크가 남아 있습니다.')
    if attachments and _embedded_names(pdf):
        raise RuntimeError('저장된 PDF에 제거 대상 첨부파일이 남아 있습니다.')
