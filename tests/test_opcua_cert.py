# tests/test_opcua_cert.py
import asyncio
from pathlib import Path
from iolink.vendors.opcua_cert import ensure_client_cert

def test_ensure_client_cert_creates_and_reuses(tmp_path):
    d = str(tmp_path / "opcua")
    cert, key = asyncio.run(ensure_client_cert(d, "urn:test:sigma", "testhost"))
    assert Path(cert).exists() and Path(key).exists()
    mtime = Path(cert).stat().st_mtime
    cert2, key2 = asyncio.run(ensure_client_cert(d, "urn:test:sigma", "testhost"))
    assert cert2 == cert and Path(cert).stat().st_mtime == mtime  # reused, not regenerated
