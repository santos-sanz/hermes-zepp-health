from __future__ import annotations

import json
import os
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlencode, urlparse

import requests

from .paths import Paths
from .secrets import credentials

TOKEN_URL = "https://api-user-us2.zepp.com/v2/registrations/tokens"
LOGIN_URL = "https://api-mifit-us2.zepp.com/v2/client/login"
KEY = b"xeNtBVqzDc6tuNTh"
IV = b"MAAAYAAAAAAAAABg"

TOKEN_HEADERS = {
    "app_name": "com.huami.midong",
    "appname": "com.huami.midong",
    "cv": "151689_9.12.5",
    "v": "2.0",
    "appplatform": "android_phone",
    "vb": "202509151347",
    "vn": "9.12.5",
    "User-Agent": "Zepp/9.12.5 (Pixel 4; Android 12; Density/2.75)",
    "x-hm-ekv": "1",
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "Accept-Encoding": "gzip",
}

LOGIN_HEADERS = {
    "app_name": "com.huami.webapp",
    "appname": "com.huami.webapp",
    "Origin": "https://user.zepp.com",
    "Referer": "https://user.zepp.com/",
    "User-Agent": "Mozilla/5.0 Firefox/128.0",
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "Accept": "application/json",
}


class AuthenticationError(RuntimeError):
    pass


@dataclass
class SessionData:
    app_token: str
    login_token: str
    user_id: str
    access_token: str
    refresh_token: str
    region: str = "us2"
    api_host: str = "api-mifit-us2.zepp.com"
    created_at: str = ""

    def __post_init__(self) -> None:
        if not self.created_at:
            self.created_at = datetime.now(timezone.utc).isoformat()


class ZeppAuthenticator:
    def __init__(self, paths: Paths | None = None, http: requests.Session | None = None, timeout: int = 30):
        self.paths = paths or Paths.discover()
        self.http = http or requests.Session()
        self.timeout = timeout

    def load(self) -> SessionData | None:
        if not self.paths.session.exists():
            return None
        try:
            payload = json.loads(self.paths.session.read_text(encoding="utf-8"))
            self.paths.session.chmod(0o600)
            return SessionData(**payload)
        except (OSError, ValueError, TypeError):
            return None

    def authenticate(self) -> SessionData:
        email, password = credentials(self.paths)
        access, refresh = self._get_tokens(email, password)
        session = self._login(access, refresh)
        self.save(session)
        return session

    def save(self, session: SessionData) -> None:
        self.paths.ensure()
        temporary = self.paths.session.with_suffix(".tmp")
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
        descriptor = os.open(temporary, flags, 0o600)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(asdict(session), handle, indent=2, sort_keys=True)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.paths.session)
            self.paths.session.chmod(0o600)
        finally:
            if temporary.exists():
                temporary.unlink()

    def _get_tokens(self, email: str, password: str) -> tuple[str, str]:
        form = {
            "emailOrPhone": email,
            "state": "REDIRECTION",
            "client_id": "HuaMi",
            "password": password,
            "redirect_uri": "https://s3-us-west-2.amazonaws.com/hm-registration/successsignin.html",
            "region": "us-west-2",
            "token": ["access", "refresh"],
            "country_code": "US",
        }
        encrypted = _encrypt(urlencode(form, doseq=True).encode())
        try:
            response = self.http.post(
                TOKEN_URL,
                headers=TOKEN_HEADERS,
                data=encrypted,
                allow_redirects=False,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise AuthenticationError("Zepp token service is unreachable") from exc
        if response.status_code != 303:
            if response.status_code == 400:
                raise AuthenticationError(
                    "Zepp rejected the authentication request (HTTP 400); "
                    "verify that the account uses a Zepp-native email and password"
                )
            if response.status_code in (401, 403):
                raise AuthenticationError("Zepp rejected the email or password")
            raise AuthenticationError(f"Zepp authentication failed (HTTP {response.status_code})")
        redirect = urlparse(response.headers.get("Location", ""))
        query = parse_qs("&".join(value for value in (redirect.query, redirect.fragment) if value))
        access = _first(query, "access")
        refresh = _first(query, "refresh")
        if not access or not refresh:
            raise AuthenticationError("Zepp did not return access and refresh tokens")
        return access, refresh

    def _login(self, access: str, refresh: str) -> SessionData:
        payload = {
            "code": access,
            "device_id": str(uuid.uuid4()),
            "device_model": "android_phone",
            "app_version": "9.12.5",
            "dn": "api-mifit.zepp.com,api-user.zepp.com,api-watch.zepp.com,auth.zepp.com",
            "third_name": "huami",
            "source": "com.huami.watch.hmwatchmanager:9.12.5:151689",
            "app_name": "com.huami.midong",
            "country_code": "US",
            "grant_type": "access_token",
            "allow_registration": "false",
            "lang": "en",
            "countryState": "US-NY",
        }
        try:
            response = self.http.post(LOGIN_URL, headers=LOGIN_HEADERS, data=payload, timeout=self.timeout)
            response.raise_for_status()
            body = response.json()
        except (requests.RequestException, ValueError) as exc:
            raise AuthenticationError("Zepp login failed after token exchange") from exc
        token_info = body.get("token_info") or body.get("data", {}).get("token_info") or body
        app_token = token_info.get("app_token") or token_info.get("apptoken")
        login_token = token_info.get("login_token") or token_info.get("loginToken")
        user_id = token_info.get("user_id") or token_info.get("userid")
        if not all((app_token, login_token, user_id)):
            raise AuthenticationError("Zepp login response is missing required session fields")
        return SessionData(
            app_token=str(app_token),
            login_token=str(login_token),
            user_id=str(user_id),
            access_token=access,
            refresh_token=refresh,
        )


def _first(query: dict[str, list[str]], name: str) -> str | None:
    values = query.get(name) or []
    return values[0] if values else None


def _encrypt(plaintext: bytes) -> bytes:
    try:
        from Crypto.Cipher import AES
        from Crypto.Util.Padding import pad

        return AES.new(KEY, AES.MODE_CBC, IV).encrypt(pad(plaintext, AES.block_size))
    except ImportError:
        try:
            from cryptography.hazmat.primitives import padding
            from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        except ImportError as exc:
            raise AuthenticationError("AES support is unavailable; install pycryptodome or cryptography") from exc
        padder = padding.PKCS7(128).padder()
        padded = padder.update(plaintext) + padder.finalize()
        encryptor = Cipher(algorithms.AES(KEY), modes.CBC(IV)).encryptor()
        return encryptor.update(padded) + encryptor.finalize()
