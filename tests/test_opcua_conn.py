import asyncio
import json
import pytest
from iolink.vendors.opcua_conn import load_opcua_config, opcua_session
from iolink.vendors.base import DriverError

def test_load_config_defaults_when_missing(tmp_path):
    cfg = load_opcua_config(str(tmp_path / "nope.json"), "1.2.3.4")
    assert cfg["auth"] == "anonymous"
    assert cfg["port"] == 4843
    assert cfg["security"] == "Basic256Sha256/SignAndEncrypt"

def test_load_config_merges_per_ip(tmp_path):
    p = tmp_path / "opcua_config.json"
    p.write_text(json.dumps({"9.9.9.9": {"auth": "userpass", "username": "u", "password": "p"}}))
    cfg = load_opcua_config(str(p), "9.9.9.9")
    assert cfg["auth"] == "userpass" and cfg["username"] == "u" and cfg["password"] == "p"
    assert cfg["port"] == 4843  # default still filled
    # unknown ip falls back to defaults
    assert load_opcua_config(str(p), "8.8.8.8")["auth"] == "anonymous"

def test_opcua_session_missing_cert_raises_driver_error():
    """Missing cert config should raise DriverError, not raw KeyError or FileNotFoundError."""
    async def _test():
        config = {"security": "Basic256Sha256/SignAndEncrypt"}  # no cert/key
        async with opcua_session("192.0.2.1", config):
            pass

    with pytest.raises(DriverError):
        asyncio.run(_test())
