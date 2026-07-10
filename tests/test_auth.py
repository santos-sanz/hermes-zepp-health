from __future__ import annotations

import json

import pytest

from hermes_zepp_health.auth import AuthenticationError, SessionData, ZeppAuthenticator
from hermes_zepp_health.client import ZeppClient
from hermes_zepp_health.secrets import redact


class Response:
    def __init__(self, status: int, payload=None, headers=None):
        self.status_code = status
        self._payload = payload or {}
        self.headers = headers or {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests

            raise requests.HTTPError(str(self.status_code))


class AuthHTTP:
    def __init__(self, token_status=303):
        self.token_status = token_status

    def post(self, url, **kwargs):
        if "registrations/tokens" in url:
            return Response(self.token_status, headers={"Location": "https://example.test/?access=access&refresh=refresh"})
        return Response(200, {"token_info": {"app_token": "app", "login_token": "login", "user_id": "42"}})


def test_authentication_and_secure_session(paths):
    session = ZeppAuthenticator(paths, AuthHTTP()).authenticate()
    assert session.user_id == "42"
    assert paths.session.stat().st_mode & 0o777 == 0o600
    payload = json.loads(paths.session.read_text())
    assert payload["app_token"] == "app"


def test_invalid_credentials_are_generic(paths):
    with pytest.raises(AuthenticationError, match="rejected") as error:
        ZeppAuthenticator(paths, AuthHTTP(401)).authenticate()
    assert "synthetic-password" not in str(error.value)


def test_redaction_removes_sensitive_values():
    output = redact({"password": "visible", "token": "secret", "message": "mail me at alice@example.com"})
    assert output["password"] == "[REDACTED]"
    assert output["token"] == "[REDACTED]"
    assert "alice@example.com" not in output["message"]


class RefreshHTTP:
    def __init__(self):
        self.calls = 0

    def request(self, *args, **kwargs):
        self.calls += 1
        return Response(401 if self.calls == 1 else 200, {"data": []})


def test_401_renews_session_once(paths, monkeypatch):
    http = RefreshHTTP()
    client = ZeppClient(paths, http=http)
    client.session = SessionData("old", "old", "42", "a", "r")
    renewed = SessionData("new", "new", "42", "a2", "r2")
    monkeypatch.setattr(client.auth, "authenticate", lambda: renewed)
    assert client.request_json("GET", "/test") == {"data": []}
    assert client.session.app_token == "new"
    assert http.calls == 2


class RateHTTP:
    def __init__(self):
        self.calls = 0

    def request(self, *args, **kwargs):
        self.calls += 1
        return Response(429 if self.calls < 3 else 200, {"ok": True})


def test_rate_limit_retries(paths, monkeypatch):
    http = RateHTTP()
    client = ZeppClient(paths, http=http, max_attempts=3)
    client.session = SessionData("app", "login", "42", "a", "r")
    monkeypatch.setattr(client, "_backoff", lambda attempt: None)
    assert client.request_json("GET", "/test") == {"ok": True}
    assert http.calls == 3


def test_pagination_advances_timestamp_cursor(paths, monkeypatch):
    client = ZeppClient(paths, http=RateHTTP())
    client.session = SessionData("app", "login", "42", "a", "r")
    pages = [
        [{"timestamp": 100}, {"timestamp": 101}],
        [{"timestamp": 102}],
    ]
    calls = []

    def request(method, path, params=None):
        calls.append(dict(params))
        return pages.pop(0)

    monkeypatch.setattr(client, "request_json", request)
    result = client._paged("/events", {"from": 99, "to": 999, "limit": 2}, cursor_field="from", millisecond_cursor=False)
    assert [item["timestamp"] for item in result] == [100, 101, 102]
    assert calls[1]["from"] == 102
