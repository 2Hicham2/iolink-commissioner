"""Pairing-code redemption. httpx.MockTransport — no network, no real SIGMA."""
import httpx
import pytest

from iolink.gateway.sigma_client import SigmaError, redeem_code

OK_BODY = {"success": True,
           "data": {"base_url": "https://sigma.example",
                    "username": "edge-usine-casa",
                    "password": "generated-secret",
                    "site": "Usine Casablanca",
                    "agent_id": 42}}


def _t(handler):
    return httpx.MockTransport(handler)


def test_returns_the_credentials_sigma_hands_back():
    cfg = redeem_code("https://sigma.example", "K7M2-9QXP",
                      transport=_t(lambda r: httpx.Response(200, json=OK_BODY)))
    assert cfg.username == "edge-usine-casa"
    assert cfg.password == "generated-secret"
    assert cfg.site == "Usine Casablanca"
    assert cfg.base_url == "https://sigma.example"


def test_posts_the_code_and_agent_name_to_the_pair_endpoint():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["body"] = request.content
        return httpx.Response(200, json=OK_BODY)

    redeem_code("https://sigma.example", "K7M2-9QXP", "Edge-1",
                transport=_t(handler))
    assert seen["path"] == "/api/edge/pair"
    assert b"K7M2-9QXP" in seen["body"] and b"Edge-1" in seen["body"]


@pytest.mark.parametrize("reason", ["code_invalid", "code_expired",
                                    "code_already_used"])
def test_surfaces_the_machine_readable_reason(reason):
    body = {"success": False, "reason": reason}
    with pytest.raises(SigmaError) as e:
        redeem_code("https://sigma.example", "BAD",
                    transport=_t(lambda r: httpx.Response(400, json=body)))
    assert e.value.status == reason


def test_a_400_with_no_reason_falls_back_to_rejected():
    body = {"success": False}
    with pytest.raises(SigmaError) as e:
        redeem_code("https://sigma.example", "BAD",
                    transport=_t(lambda r: httpx.Response(400, json=body)))
    assert e.value.status == "rejected"


def test_success_false_with_http_200_and_no_reason_is_also_rejected():
    # SIGMA reports failures with HTTP 200 + success: false, so this path
    # matters as much as the 4xx one.
    body = {"success": False}
    with pytest.raises(SigmaError) as e:
        redeem_code("https://sigma.example", "BAD",
                    transport=_t(lambda r: httpx.Response(200, json=body)))
    assert e.value.status == "rejected"


def test_a_5xx_is_sigmas_fault_not_the_requests():
    with pytest.raises(SigmaError) as e:
        redeem_code("https://sigma.example", "K7M2-9QXP",
                    transport=_t(lambda r: httpx.Response(500, text="boom")))
    assert e.value.status == "sigma_error"


def test_a_404_means_sigma_has_not_shipped_the_endpoint_yet():
    # Until the SIGMA team ships /api/edge/pair this is the expected answer —
    # it must be a clean error, never a crash.
    with pytest.raises(SigmaError) as e:
        redeem_code("https://sigma.example", "K7M2-9QXP",
                    transport=_t(lambda r: httpx.Response(404, text="nope")))
    assert e.value.status == "pairing_unsupported"


def test_unreachable_server_is_its_own_status():
    def boom(request):
        raise httpx.ConnectError("no route")

    with pytest.raises(SigmaError) as e:
        redeem_code("https://sigma.example", "K7M2-9QXP", transport=_t(boom))
    assert e.value.status == "unreachable"


def test_non_json_response_is_reported_not_raised_raw():
    with pytest.raises(SigmaError) as e:
        redeem_code("https://sigma.example", "K7M2-9QXP",
                    transport=_t(lambda r: httpx.Response(200, text="<html>")))
    assert e.value.status == "sigma_error"


def test_missing_credentials_in_the_reply_is_an_error():
    body = {"success": True, "data": {"site": "Usine A"}}
    with pytest.raises(SigmaError) as e:
        redeem_code("https://sigma.example", "K7M2-9QXP",
                    transport=_t(lambda r: httpx.Response(200, json=body)))
    assert e.value.status == "sigma_error"


def test_the_password_never_appears_in_an_error_detail():
    # The reply carries a password; an error path must not echo the body.
    body = {"success": True, "data": {"password": "generated-secret"}}
    with pytest.raises(SigmaError) as e:
        redeem_code("https://sigma.example", "K7M2-9QXP",
                    transport=_t(lambda r: httpx.Response(200, json=body)))
    assert "generated-secret" not in str(e.value)
