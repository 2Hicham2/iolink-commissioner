import json
from contextlib import asynccontextmanager

from iolink.vendors.base import DriverError

_DEFAULTS = {"auth": "anonymous", "security": "Basic256Sha256/SignAndEncrypt", "port": 4843}


def load_opcua_config(path: str, ip: str) -> dict:
    cfg = dict(_DEFAULTS)
    try:
        with open(path, encoding="utf-8") as f:
            allc = json.load(f)
    except (OSError, ValueError):
        allc = {}
    entry = allc.get(ip) or {}
    cfg.update({k: v for k, v in entry.items() if v is not None})
    return cfg


@asynccontextmanager
async def opcua_session(ip: str, config: dict):
    from asyncua import Client, ua
    from asyncua.crypto.security_policies import SecurityPolicyBasic256Sha256
    policy_name = config.get("security", "Basic256Sha256/SignAndEncrypt").split("/")[0]
    if policy_name != "Basic256Sha256":
        raise DriverError(f"opcua_policy_unsupported_{policy_name}")
    port = config.get("port", 4843)
    client = Client(f"opc.tcp://{ip}:{port}", timeout=config.get("timeout", 12))
    if config.get("app_uri"):
        client.application_uri = config["app_uri"]
    if config.get("auth") == "userpass":
        client.set_user(config.get("username", ""))
        client.set_password(config.get("password", ""))
    try:
        await client.set_security(
            SecurityPolicyBasic256Sha256, config.get("cert"), config.get("key"),
            mode=ua.MessageSecurityMode.SignAndEncrypt)
        await client.connect()
    except Exception as exc:  # noqa: BLE001 - translate to DriverError taxonomy
        name = type(exc).__name__
        if "BadIdentityToken" in name or "BadUserAccessDenied" in name:
            raise DriverError("opcua_auth_failed") from exc
        if "BadSecurityChecksFailed" in name or "BadCertificate" in name:
            raise DriverError("opcua_cert_untrusted") from exc
        raise DriverError(f"unreachable_{name.lower()}") from exc
    try:
        yield client
    finally:
        try:
            await client.disconnect()
        except Exception:  # noqa: BLE001 - disconnect best-effort
            pass
