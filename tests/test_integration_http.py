from io import BytesIO
from urllib.error import HTTPError
from urllib.request import HTTPSHandler, ProxyHandler

from services.api.integrations import http


def test_connector_has_a_fixed_trust_bundle_no_proxy_and_no_redirect(monkeypatch):
    class RedirectResponse:
        def open(self, request, timeout):
            assert request.full_url == "https://example.test/diagnostic"
            assert timeout == 8
            raise HTTPError(
                request.full_url,
                307,
                "Redirect",
                {"Location": "https://redirect.example.test/"},
                BytesIO(b""),
            )

    def opener(proxy, redirection, tls):
        assert isinstance(proxy, ProxyHandler) and proxy.proxies == {}
        assert isinstance(tls, HTTPSHandler)
        assert redirection.redirect_request(None, None, 307, "", {}, "") is None
        return RedirectResponse()

    monkeypatch.setenv("HTTPS_PROXY", "https://proxy.example.test")
    monkeypatch.setattr(http, "build_opener", opener)
    reply = http.request_json("https://example.test/diagnostic")
    assert reply.status == 307 and reply.data is None


def test_response_limit_rejects_oversized_provider_payload(monkeypatch):
    class HugeResponse(BytesIO):
        code = 200
        headers = {"cf-aig-cache-status": "HIT"}

    class Opener:
        def open(self, request, timeout):
            return HugeResponse(b'{"field":"oversized"}')

    monkeypatch.setattr(http, "build_opener", lambda *handlers: Opener())
    result = http.request_json("https://example.test/diagnostic", limit=12)
    assert result.data is None
    assert result.cache_status == "HIT"
