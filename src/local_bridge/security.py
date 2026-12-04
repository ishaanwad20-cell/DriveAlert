"""Ephemeral cryptographic pairing authentication for the local camera bridge."""

from __future__ import annotations

import hmac
import secrets
import threading
import time
from typing import Optional


class EphemeralPairingManager:
    """Issues and verifies short-lived random pairing tokens without persistence."""

    def __init__(self, *, token_ttl_sec: float = 300.0) -> None:
        self._ttl_sec = max(10.0, float(token_ttl_sec))
        self._lock = threading.Lock()
        self._token: str = ""
        self._expires_mono: float = 0.0
        self.rotate_token()

    def rotate_token(self) -> str:
        """Generate a fresh random pairing secret and reset expiry window."""
        with self._lock:
            self._token = secrets.token_urlsafe(18)
            self._expires_mono = time.monotonic() + self._ttl_sec
            return self._token

    def current_token(self) -> str:
        """Return active token, rotating automatically if expired."""
        with self._lock:
            if not self._token or time.monotonic() > self._expires_mono:
                self._token = secrets.token_urlsafe(18)
                self._expires_mono = time.monotonic() + self._ttl_sec
            return self._token

    def verify_token(self, candidate: Optional[str]) -> bool:
        """Constant-time validation ensuring token matches and has not expired."""
        if not candidate or not isinstance(candidate, str):
            return False
        with self._lock:
            if not self._token or time.monotonic() > self._expires_mono:
                return False
            return hmac.compare_digest(candidate.strip(), self._token)
