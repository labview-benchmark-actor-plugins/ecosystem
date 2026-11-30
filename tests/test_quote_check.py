"""Unit tests for check_quote -- deterministic quote verification step 2."""

import io
import socket
import unittest
import urllib.error
from unittest.mock import patch, MagicMock

from verify.quote_check import check_quote


def _fake_response(html: str, status: int = 200, charset: str = "utf-8"):
    """A context-manager-compatible stand-in for urllib.request.urlopen's return value."""
    body = html.encode(charset)
    resp = MagicMock()
    resp.__enter__ = MagicMock(return_value=resp)
    resp.__exit__ = MagicMock(return_value=False)
    resp.status = status
    resp.getcode.return_value = status
    resp.read.return_value = body
    resp.headers = MagicMock()
    resp.headers.get_content_charset.return_value = charset
    return resp


class TestCheckQuote(unittest.TestCase):
    """Tests for the check_quote function covering all result branches."""

    @patch("verify.quote_check.urllib.request.urlopen")
    def test_supported_with_formatting_and_whitespace(self, mock_urlopen):
        """Supported: quote split across tags/whitespace that normalization bridges."""
        html = """<html><body>
            <p>The system architecture uses a <strong>deterministic verification loop</strong> to
               ensure accuracy.</p>
        </body></html>"""
        mock_urlopen.return_value = _fake_response(html)

        result = check_quote("https://example.com/docs", '"deterministic verification loop"')

        self.assertEqual(result["result"], "supported")
        self.assertIn("deterministic verification loop", result["paragraph"].lower())
        mock_urlopen.assert_called_once()

    @patch("verify.quote_check.urllib.request.urlopen")
    def test_dead_url_http_404(self, mock_urlopen):
        mock_urlopen.side_effect = urllib.error.HTTPError(
            "https://example.com/nonexistent", 404, "Not Found", None, io.BytesIO(b"")
        )

        result = check_quote("https://example.com/nonexistent", "some quote")

        self.assertEqual(result["result"], "dead_url")
        self.assertIn("404", result["reason"])

    @patch("verify.quote_check.urllib.request.urlopen")
    def test_dead_url_http_500(self, mock_urlopen):
        mock_urlopen.side_effect = urllib.error.HTTPError(
            "https://example.com/broken", 503, "Service Unavailable", None, io.BytesIO(b"")
        )

        result = check_quote("https://example.com/broken", "some quote")

        self.assertEqual(result["result"], "dead_url")
        self.assertIn("503", result["reason"])

    @patch("verify.quote_check.urllib.request.urlopen")
    def test_dead_url_timeout(self, mock_urlopen):
        mock_urlopen.side_effect = socket.timeout("timed out")

        result = check_quote("https://example.com/slow", "some quote")

        self.assertEqual(result["result"], "dead_url")
        self.assertIn("timed out", result["reason"].lower())

    @patch("verify.quote_check.urllib.request.urlopen")
    def test_dead_url_connection_error(self, mock_urlopen):
        mock_urlopen.side_effect = urllib.error.URLError("Failed to connect")

        result = check_quote("https://example.com/down", "some quote")

        self.assertEqual(result["result"], "dead_url")
        self.assertIn("connect", result["reason"].lower())

    @patch("verify.quote_check.urllib.request.urlopen")
    def test_quote_not_found(self, mock_urlopen):
        html = """<html><body>
            <p>This page is about something completely different.</p>
            <p>There is no mention of the topic in question here at all.</p>
        </body></html>"""
        mock_urlopen.return_value = _fake_response(html)

        result = check_quote("https://example.com/other-topic", "the definitive answer")

        self.assertEqual(result["result"], "quote_not_found")

    def test_empty_quote_blank_string(self):
        self.assertEqual(check_quote("https://example.com/docs", "")["result"], "empty_quote")

    def test_empty_quote_whitespace_only(self):
        self.assertEqual(check_quote("https://example.com/docs", "   \n\t  ")["result"], "empty_quote")

    @patch("verify.quote_check.urllib.request.urlopen")
    def test_supported_exact_match(self, mock_urlopen):
        html = "<html><body><p>The quick brown fox jumps over the lazy dog.</p></body></html>"
        mock_urlopen.return_value = _fake_response(html)

        result = check_quote("https://example.com", "quick brown fox")

        self.assertEqual(result["result"], "supported")
        self.assertIn("fox", result["paragraph"].lower())

    @patch("verify.quote_check.urllib.request.urlopen")
    def test_supported_curly_vs_straight_quotes(self, mock_urlopen):
        """A curly-quoted phrase on the page matches a straight-quoted search term."""
        html = '<html><body><p>Our goal is to achieve \u201czero downtime\u201d deployment.</p></body></html>'
        mock_urlopen.return_value = _fake_response(html)

        result = check_quote("https://example.com", "'zero downtime'")

        self.assertEqual(result["result"], "supported")

    @patch("verify.quote_check.urllib.request.urlopen")
    def test_script_and_style_content_is_excluded(self, mock_urlopen):
        """A quote that only appears inside <script>/<style> must not count as found."""
        html = """<html><head><style>.hidden { display: none; the target phrase is here }</style>
            <script>var x = "the target phrase is here too";</script></head>
            <body><p>Nothing relevant in the visible text.</p></body></html>"""
        mock_urlopen.return_value = _fake_response(html)

        result = check_quote("https://example.com/scripted", "the target phrase is here")

        self.assertEqual(result["result"], "quote_not_found")

    @patch("verify.quote_check.urllib.request.urlopen")
    def test_paragraph_extraction_finds_real_match_on_a_longer_page(self, mock_urlopen):
        """Regression guard for a position-mapping bug: the extracted paragraph must actually
        contain the matched text even when a lot of unrelated content precedes the match."""
        filler = " ".join(f"unrelated sentence number {i}." for i in range(80))
        html = f"<html><body><p>{filler} The target phrase appears right here in this sentence. More filler follows this point in the document.</p></body></html>"
        mock_urlopen.return_value = _fake_response(html)

        result = check_quote("https://example.com/long-page", "the target phrase appears right here")

        self.assertEqual(result["result"], "supported")
        self.assertIn("target phrase appears right here", result["paragraph"].lower())


if __name__ == "__main__":
    unittest.main()
