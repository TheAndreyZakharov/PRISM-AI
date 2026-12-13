"""Bounded JSON HTTP requests for fixed integration endpoints."""

import json
import ssl
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import (
    HTTPRedirectHandler,
    HTTPSHandler,
    ProxyHandler,
    Request,
    build_opener,
)

import certifi


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


@dataclass(frozen=True)
class JsonReply:
    status: int
    data: dict | list | None
    retry_after: str | None = None
    cache_status: str | None = None


def request_json(
    url: str,
    *,
    query=None,
    headers=None,
    method="GET",
    body=None,
    limit=2_000_000,
    timeout=8,
):
    if query:
        url += "?" + urlencode(query, doseq=True)
    encoded = (
        body
        if isinstance(body, bytes)
        else (
            None
            if body is None
            else json.dumps(body, ensure_ascii=False).encode("utf-8")
        )
    )
    request = Request(
        url,
        data=encoded,
        method=method,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            **(headers or {}),
        },
    )
    context = ssl.create_default_context(cafile=certifi.where())
    opener = build_opener(ProxyHandler({}), NoRedirect(), HTTPSHandler(context=context))
    try:
        response = opener.open(request, timeout=timeout)
    except HTTPError as error:
        response = error
    except (OSError, URLError, TimeoutError):
        return JsonReply(0, None)
    try:
        with response:
            raw = response.read(limit + 1)
            status = response.code
            retry_after = response.headers.get("Retry-After")
            cache_status = response.headers.get("cf-aig-cache-status")
    except (OSError, TimeoutError):
        return JsonReply(0, None)
    if len(raw) > limit:
        return JsonReply(status, None, retry_after, cache_status)
    try:
        parsed = json.loads(raw) if raw else None
    except (UnicodeError, ValueError):
        parsed = None
    return JsonReply(
        status,
        parsed if isinstance(parsed, (dict, list)) else None,
        retry_after,
        cache_status,
    )
