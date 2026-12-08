"""Session tokens: what a front end shows to connect to one agent session.

Your backend creates the session (POST /sessions) and passes the returned
`session_token` to the browser, which sends it as `Authorization: Bearer <token>`
when it connects (the offer and ICE requests) or hangs up. A token is good for one
session only and must be used to connect before it expires.

Tokens are signed (HMAC-SHA256), not stored, so every worker can check them as
long as all share SESSION_TOKEN_SECRET.

    v1.<base64url {"sid": session_id, "exp": unix_time}>.<base64url signature>
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Optional


class TokenError(Exception):
    """The token is missing, malformed, forged, for another session, or expired."""


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class SessionTokens:
    VERSION = "v1"

    def __init__(self, secret: Optional[str], *, ttl_secs: float = 600):
        self.generated = not secret
        self._key = secret.encode() if secret else secrets.token_bytes(32)
        self.ttl_secs = ttl_secs

    def _sign(self, body: str) -> str:
        return _b64(hmac.new(self._key, f"{self.VERSION}.{body}".encode(), hashlib.sha256).digest())

    def issue(self, session_id: str, *, now: Optional[float] = None) -> tuple[str, float]:
        """A token for `session_id` and when it expires (unix time)."""
        exp = int((now if now is not None else time.time()) + self.ttl_secs)
        body = _b64(json.dumps({"sid": session_id, "exp": exp}, separators=(",", ":")).encode())
        return f"{self.VERSION}.{body}.{self._sign(body)}", float(exp)

    def verify(self, token: Optional[str], session_id: str, *, allow_expired: bool = False) -> None:
        """Raise TokenError unless `token` was issued here for `session_id` (and is unexpired)."""
        if not token:
            raise TokenError("A session token is required")
        try:
            version, body, sig = token.split(".")
        except ValueError:
            raise TokenError("Malformed session token") from None
        if version != self.VERSION or not hmac.compare_digest(sig, self._sign(body)):
            raise TokenError("Invalid session token")
        try:
            claims = json.loads(_unb64(body))
        except ValueError:
            raise TokenError("Malformed session token") from None
        if claims.get("sid") != session_id:
            raise TokenError("This token is for another session")
        if not allow_expired and float(claims.get("exp", 0)) < time.time():
            raise TokenError("Session token expired")
