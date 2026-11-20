from __future__ import annotations

from ._imports import *
import urllib.parse


# G16: These are product-owned, read-only public release endpoints.  A redirect
# must not turn an update/notice lookup into a request to an arbitrary server.
_MAX_RELEASE_TEXT_BYTES = 512 * 1024
_RELEASE_TEXT_ENDPOINTS = {
    ("peter-msk.github.io", "/Sunrise-PDF-Editor/latest.json"),
    ("peter-msk.github.io", "/Sunrise-PDF-Editor/notice.txt"),
    ("raw.githubusercontent.com", "/Peter-msk/Sunrise-PDF-Editor/main/latest.json"),
    ("raw.githubusercontent.com", "/Peter-msk/Sunrise-PDF-Editor/main/notice.txt"),
}


def _is_official_release_text_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlsplit(str(url))
        if (parsed.scheme.lower() != "https" or parsed.username is not None
                or parsed.password is not None or parsed.port not in (None, 443)
                or parsed.query or parsed.fragment):
            return False
        return (str(parsed.hostname or "").lower(), parsed.path) in _RELEASE_TEXT_ENDPOINTS
    except (ValueError, TypeError):
        return False


def _read_official_release_text(url: str) -> str:
    if not _is_official_release_text_url(url):
        raise ValueError("unapproved release metadata endpoint")
    request = urllib.request.Request(url, headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"})
    with urllib.request.urlopen(request, timeout=NETWORK_TIMEOUT_SECONDS) as response:
        final_url = response.geturl()
        if not _is_official_release_text_url(final_url):
            raise ValueError("unapproved release metadata redirect")
        raw = response.read(_MAX_RELEASE_TEXT_BYTES + 1)
    if len(raw) > _MAX_RELEASE_TEXT_BYTES:
        raise ValueError("release metadata size limit exceeded")
    return raw.decode("utf-8", errors="strict").strip()


class UpdateNetworkMixin:
    def _fetch_text_thread(self, url_or_urls, callback: str) -> None:
        urls = [url_or_urls] if isinstance(url_or_urls, str) else list(url_or_urls or [])

        def worker() -> None:
            last_error = None
            for url in urls:
                try:
                    text = _read_official_release_text(url)
                    if callback == "notice":
                        self.noticeFetched.emit(text)
                        return
                    if callback == "update":
                        if not text:
                            raise ValueError("empty release manifest")
                        data = json.loads(text)
                        if not isinstance(data, dict):
                            raise ValueError("release manifest is not an object")
                        self.updateFetched.emit(data)
                        return
                    raise ValueError("unsupported release metadata callback")
                except Exception as exc:
                    last_error = exc
                    # Do not echo the source URL (may contain a private endpoint).
                    self.networkError.emit(f"{callback} metadata fetch failed: {type(exc).__name__}")
            if callback == "update":
                must_report = (
                    not bool(getattr(self, "_update_check_silent", False))
                    or bool(getattr(getattr(self, "_control_decision", None), "update_required_now", False))
                )
                if must_report:
                    self.updateFetched.emit({"_error": "업데이트 정보를 가져오지 못했거나 형식이 올바르지 않습니다."})
            elif callback == "notice":
                self.noticeFetched.emit("")

        threading.Thread(target=worker, daemon=True).start()
