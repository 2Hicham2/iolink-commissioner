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
import os
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

_TIMEOUT = 10.0
_LOGIN = "/api/login"
_MACHINES = "/api/production/machines"
_SIGNALS = "/api/production/machine-signals"
_VALUES = "/api/monitoring/signal-values"
_ALERTS = "/api/monitoring/alerts"
_PAIR = "/api/edge/pair"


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


def _harden(path: Path) -> None:
    """Restrict the credentials file to its owner.

    `chmod` is the whole story on POSIX. On Windows it is close to a no-op, so
    the ACL is narrowed instead: inheritance off, then full control granted back
    to just this user. Best-effort by design — a box that cannot tighten
    permissions must still be able to save credentials, so a failure is logged,
    not raised.
    """
    try:
        os.chmod(path, 0o600)
    except OSError:
        logger.warning("could not chmod %s", path)
    if os.name != "nt":
        return
    user = os.environ.get("USERNAME") or ""
    if not user:
        return
    try:
        subprocess.run(["icacls", str(path), "/inheritance:r",
                        "/grant:r", f"{user}:F"],
                       check=False, capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        logger.warning("could not set ACL on %s", path)


def save_config(config: SigmaConfig, path: str = "secrets/sigma.json") -> None:
    """Persist SIGMA credentials for this box.

    Written to a temp file and moved into place, so a crash mid-write cannot
    leave a half-written file that `load_config` would silently reject. The file
    holds a password, so it is hardened to owner-only after the move.

    `base_url` is stored already stripped of a trailing slash, matching what
    `load_config` does on the way in — so a save/load round trip is stable.
    """
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = {"base_url": config.base_url.rstrip("/"),
               "username": config.username,
               "password": config.password,
               "site": config.site}
    # A unique temp file per call, not a fixed name: two concurrent saves used
    # to share one ".tmp" path and could race on it, letting one os.replace
    # land a half-written file. mkstemp also opens it owner-only (0600) from
    # the moment it exists, not tightened afterwards — this file holds a
    # plaintext password, and a default-umask temp file would leave a window
    # where another local user could read it before _harden runs.
    fd, tmp_name = tempfile.mkstemp(dir=str(p.parent), prefix=p.name + ".",
                                    suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(payload))
        os.replace(tmp, p)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    _harden(p)


def redeem_code(base_url: str, code: str, agent_name: str = "",
                transport=None) -> SigmaConfig:
    """Exchange a one-time pairing code for this box's own SIGMA credentials.

    The only unauthenticated SIGMA call — the code IS the credential — so it
    deliberately bypasses SigmaClient, which assumes credentials already exist.

    The reply carries a password, so no branch here ever puts the response body
    in an error detail: statuses are machine-readable labels only.
    """
    import httpx
    url = base_url.rstrip("/")
    try:
        with httpx.Client(base_url=url, timeout=_TIMEOUT,
                          transport=transport) as client:
            res = client.post(_PAIR, json={"code": code,
                                           "agent_name": agent_name})
    except httpx.HTTPError as exc:
        # str(exc) is a connection message, never a body — safe to keep.
        raise SigmaError("unreachable", str(exc)[:200]) from exc

    if res.status_code == 404:
        # Expected until the SIGMA team ships the endpoint. Distinct status so
        # the UI can say "pairing not available yet" instead of "bad code".
        raise SigmaError("pairing_unsupported")

    try:
        body = res.json()
    except ValueError:
        raise SigmaError("sigma_error", "response was not JSON") from None

    failed = res.status_code >= 400 or (isinstance(body, dict)
                                        and body.get("success") is False)
    if failed:
        reason = ""
        if isinstance(body, dict):
            reason = str(body.get("reason") or "")
        if reason:
            raise SigmaError(reason)
        if res.status_code >= 500:
            # Matches SigmaClient._call's convention: 5xx is SIGMA's fault, 4xx
            # is the request's fault. The setup UI shows different messages.
            raise SigmaError("sigma_error")
        raise SigmaError("rejected")

    data = body.get("data") if isinstance(body, dict) else None
    if not isinstance(data, dict):
        raise SigmaError("sigma_error", "pair reply had no data")
    try:
        return SigmaConfig(
            base_url=str(data.get("base_url") or url).rstrip("/"),
            username=str(data["username"]),
            password=str(data["password"]),
            site=str(data.get("site", "")))
    except KeyError:
        raise SigmaError("sigma_error",
                         "pair reply was missing credentials") from None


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
            body = res.json()
        except ValueError:
            raise SigmaError("sigma_error", "response was not JSON") from None
        # SIGMA wraps every reply in {success, message, data, errors} and can
        # report a failure with HTTP 200 and success=false. Trusting the status
        # line alone would let the forwarder advance its watermark past a value
        # SIGMA rejected — a silent data loss. The envelope is the real verdict.
        if isinstance(body, dict) and "success" in body and "data" in body:
            if not body.get("success"):
                detail = body.get("message") or str(body.get("errors") or "")
                raise SigmaError("rejected", self._scrub(str(detail)[:300]))
            return body["data"]
        return body

    # --- the four calls we use ----------------------------------------------

    @staticmethod
    def _items(data) -> list:
        """The list inside a reply. `data` is paginated as {items:[...]}, but a
        bare list or an absent value are tolerated so a shape change degrades to
        empty rather than crashing."""
        if isinstance(data, list):
            return data
        if isinstance(data, dict) and isinstance(data.get("items"), list):
            return data["items"]
        return []

    def machines(self) -> list:
        return self._items(self._call("GET", _MACHINES))

    def signals(self) -> list:
        """Every signal SIGMA already holds — the dedupe source of truth."""
        return self._items(self._call("GET", _SIGNALS))

    def create_signal(self, payload: dict) -> dict:
        return self._call("POST", _SIGNALS, payload)

    def send_value(self, payload: dict) -> dict:
        return self._call("POST", _VALUES, payload)

    def create_alert(self, payload: dict) -> dict:
        """Raise a SIGMA alert. Unlike a signal, an alert has a lifecycle
        (open -> acknowledge -> resolve) and is not immutable."""
        return self._call("POST", _ALERTS, payload)

    def resolve_alert(self, alert_id: int) -> dict:
        return self._call("POST", f"{_ALERTS}/{int(alert_id)}/resolve")
