import os


async def ensure_client_cert(cert_dir: str, app_uri: str, host: str) -> tuple[str, str]:
    os.makedirs(cert_dir, exist_ok=True)
    cert = os.path.join(cert_dir, "client_cert.der")
    key = os.path.join(cert_dir, "client_key.pem")
    if os.path.exists(cert) and os.path.exists(key):
        return cert, key
    from pathlib import Path
    from asyncua.crypto.cert_gen import setup_self_signed_certificate
    from cryptography.x509.oid import ExtendedKeyUsageOID
    await setup_self_signed_certificate(
        Path(key), Path(cert), app_uri, host,
        [ExtendedKeyUsageOID.CLIENT_AUTH],
        {"countryName": "MA", "organizationName": "SIGMA"})
    return cert, key
