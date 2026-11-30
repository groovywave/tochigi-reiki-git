"""Verify official-host TLS compatibility without weakening other requests."""
import ssl
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError
from urllib.request import Request

from tochigi_reiki.fetcher import PoliteFetcher, _OfficialRedirects


class TlsCompatibilityTest(unittest.TestCase):
    def test_wrong_signature_retries_only_the_official_host(self):
        fetcher = PoliteFetcher(cache_dir=Path("."), delay=0)
        request = Request("https://pref.tochigi.g-reiki.net/tochigi/reiki_menu.html")
        signature_error = ssl.SSLError("wrong signature type")
        signature_error.reason = "WRONG_SIGNATURE_TYPE"
        with patch("tochigi_reiki.fetcher.urlopen", side_effect=URLError(signature_error)) as default, \
             patch("tochigi_reiki.fetcher._official_tls_opener") as fallback:
            result = fallback.return_value.open.return_value
            self.assertIs(fetcher._open(request), result)
            self.assertIs(fetcher._open(request), result)
            default.assert_called_once_with(request, timeout=30.0)
            fallback.assert_called_once_with()
            with self.assertRaises(URLError):
                fetcher._open(Request("https://elsewhere.example/"))
            self.assertEqual(fallback.return_value.open.call_count, 2)

    def test_fallback_is_not_used_for_certificate_errors(self):
        fetcher = PoliteFetcher(cache_dir=Path("."), delay=0)
        request = Request("https://pref.tochigi.g-reiki.net/")
        certificate_error = ssl.SSLCertVerificationError("invalid certificate")
        certificate_error.reason = "CERTIFICATE_VERIFY_FAILED"
        with patch("tochigi_reiki.fetcher.urlopen", side_effect=URLError(certificate_error)), \
             patch("tochigi_reiki.fetcher._official_tls_opener") as fallback:
            with self.assertRaises(URLError):
                fetcher._open(request)
            fallback.assert_not_called()
        self.assertIsNone(_OfficialRedirects().redirect_request(
            request, None, 302, "", {}, "https://elsewhere.example/"))
