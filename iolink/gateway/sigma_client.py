"""HTTP to SIGMA. Knows nothing about IO-Link.

Two things shape this module:

* **The token lifetime is undocumented.** Expiry is therefore detected, never
  predicted: any 401 triggers one re-login and one retry, and a second 401 gives
  up rather than looping against a server that is refusing us.
* **Credentials must not leak.** `detail` is surfaced in the UI and written to
  logs, and a server is free to echo a request back in an error body, so the
  password is scrubbed out of every message this module produces.
"""
import json
import logging
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

_TIMEOUT = 10.0
_LOGIN = "/api/login"
_MACHINES = "/api/production/machines"
_SIGNALS = "/api/production/machine-signals"
_VALUES = "/api/monitoring/signal-values"


@dataclass(frozen=True)
class SigmaConfig:
    base_url: str
    username: str
    password: str
    site: str = ""


class SigmaError(Exception):
    def __init__(self, status: str, detail: str = ""):
        super().__init__(f"{status}: {detail}" if detail else status)
        self.status = status
        self.detail = detail


def load_config(path="secrets/sigma.json") -> SigmaConfig | None:
    """The stored SIGMA credentials, or None.

    Returns None for absent, unreadable and malformed files alike: no
    credentials means the SIGMA feature is inert, which is a normal state for a
    box that only commissions hardware. Raising here would take the whole app
    down over an optional file.
    """
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    try:
        return SigmaConfig(base_url=str(data["base_url"]).rstrip("/"),
                           username=str(data["username"]),
                           password=str(data["password"]),
                           site=str(data.get("site", "")))
    except (KeyError, TypeError):
        # A half-filled file is a misconfiguration, not a working setup.
        logger.warning("sigma config at %s is missing required fields", path)
        return None


class SigmaClient:
    def __init__(self, config: SigmaConfig, transport=None):
        import httpx
        self._cfg = config
        self._httpx = httpx
        self._client = httpx.Client(base_url=config.base_url, timeout=_TIMEOUT,
                                    transport=transport)
        self.token: str | None = None

    def close(self):
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # --- plumbing -----------------------------------------------------------

    def _scrub(self, text: str) -> str:
        """A server may echo the request back in an error body."""
        if self._cfg.password and self._cfg.password in text:
            return text.replace(self._cfg.password, "***")
        return text

    def _detail(self, response) -> str:
        return self._scrub((response.text or "")[:300])

    def _send(self, method: str, path: str, payload=None):
        try:
            return self._client.request(
                method, path, json=payload,
                headers={"Authorization": f"Bearer {self.token}"}
                if self.token else {})
        except self._httpx.HTTPError as exc:
            raise SigmaError("unreachable", self._scrub(str(exc))) from exc

    def login(self) -> str:
        res = self._send("POST", _LOGIN,
                         {"username": self._cfg.username,
                          "password": self._cfg.password})
        if res.status_code == 401:
            raise SigmaError("auth_failed", self._detail(res))
        if res.status_code >= 400:
            raise SigmaError("sigma_error" if res.status_code >= 500
                             else "rejected", self._detail(res))
        try:
            token = res.json().get("token")
        except ValueError:
            token = None
        if not token:
            raise SigmaError("auth_failed", "no token in login response")
        self.token = token
        return token

    def _call(self, method: str, path: str, payload=None):
        if self.token is None:
            self.login()
        res = self._send(method, path, payload)
        if res.status_code == 401:
            # Detected expiry, not predicted. Exactly one more attempt: a second
            # 401 means the credentials are wrong, and retrying would spin.
            self.token = None
            self.login()
            res = self._send(method, path, payload)
            if res.status_code == 401:
                raise SigmaError("auth_failed", self._detail(res))
        if res.status_code >= 500:
            raise SigmaError("sigma_error", self._detail(res))
        if res.status_code >= 400:
            raise SigmaError("rejected", self._detail(res))
        try:
            return res.json()
        except ValueError:
            raise SigmaError("sigma_error", "response was not JSON") from None

    # --- the four calls we use ----------------------------------------------

    def machines(self) -> list:
        out = self._call("GET", _MACHINES)
        return out if isinstance(out, list) else out.get("data", [])

    def signals(self) -> list:
        """Every signal SIGMA already holds — the dedupe source of truth."""
        out = self._call("GET", _SIGNALS)
        return out if isinstance(out, list) else out.get("data", [])

    def create_signal(self, payload: dict) -> dict:
        return self._call("POST", _SIGNALS, payload)

    def send_value(self, payload: dict) -> dict:
        return self._call("POST", _VALUES, payload)
