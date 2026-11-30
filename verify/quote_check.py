"""Deterministic quote verification step 2: fetch a URL and confirm a quote appears on the page.

Step 1 (a writer model) answers with claim | URL | verbatim quote triples. This module is step 2,
a deterministic, no-model check that the quote actually appears on the cited page. Step 3 (a
separate local verifier model, judging the claim against the page paragraph this module extracts)
is not this module's job.

Standard library only (this project runs on one pinned CPython with no third-party dependencies;
see pyproject.toml): fetching uses `urllib.request`, HTML-to-text extraction uses `html.parser`.
"""

import re
import urllib.error
import urllib.request
from html.parser import HTMLParser


class _TextExtractor(HTMLParser):
    """Collects visible text, dropping <script>/<style>/<noscript> content entirely."""

    _SKIP_TAGS = {"script", "style", "noscript"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._chunks: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self._SKIP_TAGS:
            self._skip_depth += 1

    def handle_startendtag(self, tag, attrs):
        pass  # self-closing tags (e.g. <br/>) carry no text of their own

    def handle_endtag(self, tag):
        if tag in self._SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data):
        if self._skip_depth == 0 and data.strip():
            self._chunks.append(data)

    def text(self) -> str:
        return "\n".join(self._chunks)


def _extract_text(html: str) -> str:
    """Strip HTML tags, scripts and style blocks; keep only the visible text content."""
    parser = _TextExtractor()
    parser.feed(html)
    parser.close()
    return parser.text()


def _quote_pattern(quote: str) -> "re.Pattern[str] | None":
    """Build a case-insensitive regex that matches `quote`'s words, in order, directly against
    the ORIGINAL (non-normalized) page text -- any run of whitespace or punctuation between words
    is treated as equivalent, so curly vs straight quotes, line wraps, or an extra trailing period
    the writer added do not cause a false "not found". Matching directly against the original text
    (rather than normalizing both sides and mapping a match position back) keeps the match's real
    character offsets, which the paragraph extraction below depends on.
    """
    words = re.findall(r"[A-Za-z0-9]+", quote)
    if not words:
        return None
    pattern = r"[\W_]+".join(re.escape(w) for w in words)
    return re.compile(pattern, re.IGNORECASE)


def _extract_paragraph(text: str, start: int, end: int, window: int = 600) -> str:
    """~`window` characters of `text` before `start` and after `end`, trimmed to whole words."""
    before = text[max(0, start - window):start]
    after = text[end:end + window]
    # Trim to a whole-word boundary at each outer edge (drop a partial leading/trailing word).
    before = re.sub(r"^\S*\s*", "", before, count=1) if (start - window) > 0 else before
    after = re.sub(r"\s*\S*$", "", after, count=1) if (end + window) < len(text) else after
    paragraph = (before + text[start:end] + after).strip()
    return re.sub(r"\s+", " ", paragraph)


def check_quote(url: str, quote: str, timeout_s: float = 10.0) -> dict:
    """Fetch `url` and check whether `quote` appears on the page.

    Returns one of:
      {"result": "supported", "paragraph": "<~1200 chars of page text around the match>"}
      {"result": "dead_url", "reason": "<http status or exception text>"}
      {"result": "quote_not_found"}
      {"result": "empty_quote"}  # quote is "" or whitespace-only: nothing to check

    Matching rule: the quote's words must appear, in order, as a run in the page's visible text,
    case-insensitively, with any amount of whitespace or punctuation allowed between them (so
    curly vs straight quotes, extra newlines, or a trailing period the writer added do not cause a
    false "not found"). This is a structural match, not a fuzzy/approximate one: every word in the
    quote must be present, in the same order, with nothing else in between.

    The "paragraph" field, when found, is extracted from the page's visible text: up to 600
    characters before the match and up to 600 after, trimmed to whole words at each end, so it
    reads naturally.

    Page text extraction: strip HTML tags, scripts and style blocks; keep the visible text content
    only (this will usually run against documentation pages, GitHub-rendered markdown, and similar
    simple content pages, not JS-rendered single-page apps).

    Network: a GET request with a reasonable browser-like User-Agent header, the given timeout,
    and this function does not raise -- a connection error, timeout, or non-2xx status becomes a
    "dead_url" result with a short reason, never an uncaught exception.
    """
    if not quote or not quote.strip():
        return {"result": "empty_quote"}

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            )
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_s) as response:
            status = getattr(response, "status", response.getcode())
            if status != 200:
                return {"result": "dead_url", "reason": f"HTTP {status}"}
            raw = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        reason = f"HTTP {exc.code}"
        if exc.reason:
            reason += f" ({exc.reason})"
        exc.close()  # HTTPError is also a file-like object (addinfourl); avoid a ResourceWarning
        return {"result": "dead_url", "reason": reason}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {"result": "dead_url", "reason": str(exc)[:200]}

    html = raw.decode(charset, errors="replace")
    page_text = _extract_text(html)

    pattern = _quote_pattern(quote)
    if pattern is None:
        return {"result": "empty_quote"}

    match = pattern.search(page_text)
    if match is None:
        return {"result": "quote_not_found"}

    paragraph = _extract_paragraph(page_text, match.start(), match.end())
    if len(paragraph) > 1200:
        paragraph = paragraph[:1200]
    return {"result": "supported", "paragraph": paragraph}
