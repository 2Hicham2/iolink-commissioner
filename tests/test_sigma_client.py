"""SIGMA client tests.

httpx.MockTransport, the same seam the vendor-driver tests use — no network, no
credentials, no real account needed.
"""
import httpx
import pytest

from iolink.gateway.sigma_client import (SigmaClient, SigmaConfig, SigmaError,
                                         load_config)

CFG = SigmaConfig(base_url="https://sigma.example", username="u",
                  password="hunter2")


def _client(handler):
    return SigmaClient(CFG, transport=httpx.MockTransport(handler))


def _logged_in(then):
    """A handler that answers login, then delegates everything else."""
    def handler(request):
        if request.url.path == "/api/login":
            return httpx.Response(200, json={"token": "jwt-1"})
        return then(request)
    return handler


# --- auth --------------------------------------------------------------------

def test_login_sends_credentials_and_keeps_the_token():
    seen = []

    def handler(request):
        seen.append(request.url.path)
        return httpx.Response(200, json={"token": "jwt-1"})

    c = _client(handler)
    c.login()
    assert seen == ["/api/login"]
    assert c.token == "jwt-1"


def test_calls_carry_the_bearer_token():
    auth = []
    c = _client(_logged_in(lambda r: (auth.append(r.headers.get("authorization")),
                                      httpx.Response(200, json=[]))[1]))
    c.machines()
    assert auth == ["Bearer jwt-1"]


def test_a_401_refreshes_the_token_once_and_retries():
    """Token lifetime is undocumented, so expiry is detected, not predicted."""
    calls = {"login": 0, "machines": 0}

    def handler(request):
        if request.url.path == "/api/login":
            calls["login"] += 1
            return httpx.Response(200, json={"token": f"jwt-{calls['login']}"})
        calls["machines"] += 1
        if calls["machines"] == 1:
            return httpx.Response(401, json={"message": "expired"})
        return httpx.Response(200, json=[{"id": 7}])

    assert _client(handler).machines() == [{"id": 7}]
    assert calls == {"login": 2, "machines": 2}


def test_a_second_401_gives_up_rather_than_looping():
    def handler(request):
        if request.url.path == "/api/login":
            return httpx.Response(200, json={"token": "jwt"})
        return httpx.Response(401, json={})

    with pytest.raises(SigmaError) as exc:
        _client(handler).machines()
    assert exc.value.status == "auth_failed"


def test_bad_credentials_are_auth_failed_not_rejected():
    with pytest.raises(SigmaError) as exc:
        _client(lambda r: httpx.Response(401, text="bad")).login()
    assert exc.value.status == "auth_failed"


def test_a_login_response_without_a_token_is_an_auth_failure():
    with pytest.raises(SigmaError) as exc:
        _client(lambda r: httpx.Response(200, json={"ok": True})).login()
    assert exc.value.status == "auth_failed"


# --- failure mapping ---------------------------------------------------------

def test_an_unreachable_sigma_is_reported_as_such():
    def handler(request):
        raise httpx.ConnectError("no route")

    with pytest.raises(SigmaError) as exc:
        _client(handler).machines()
    assert exc.value.status == "unreachable"


def test_a_server_error_is_distinct_from_a_rejection():
    with pytest.raises(SigmaError) as exc:
        _client(_logged_in(lambda r: httpx.Response(500, text="boom"))).machines()
    assert exc.value.status == "sigma_error"


def test_a_rejected_payload_is_reported_as_rejected():
    with pytest.raises(SigmaError) as exc:
        _client(_logged_in(lambda r: httpx.Response(422, text="bad unit"))
                ).create_signal({})
    assert exc.value.status == "rejected"
    assert "bad unit" in exc.value.detail


def test_a_non_json_success_is_an_error_not_a_crash():
    with pytest.raises(SigmaError) as exc:
        _client(_logged_in(lambda r: httpx.Response(200, text="<html/>"))).machines()
    assert exc.value.status == "sigma_error"


# --- credentials -------------------------------------------------------------

def test_the_password_never_reaches_an_error_message():
    """`detail` is shown in the UI and written to logs, and a server is free to
    echo the request back in an error body."""
    def handler(request):
        return httpx.Response(500, text=f"rejected login for {CFG.password}")

    with pytest.raises(SigmaError) as exc:
        _client(handler).login()
    assert CFG.password not in exc.value.detail
    assert CFG.password not in str(exc.value)


def test_the_password_is_scrubbed_from_transport_errors_too():
    def handler(request):
        raise httpx.ConnectError(f"failed auth {CFG.password}")

    with pytest.raises(SigmaError) as exc:
        _client(handler).login()
    assert CFG.password not in str(exc.value)


# --- the calls ---------------------------------------------------------------

def test_create_signal_posts_to_machine_signals():
    seen = {}

    def then(request):
        seen["path"] = request.url.path
        return httpx.Response(200, json={"signalId": 42})

    assert _client(_logged_in(then)).create_signal({"name": "x"})["signalId"] == 42
    assert seen["path"] == "/api/production/machine-signals"


def test_send_value_posts_to_signal_values():
    seen = {}

    def then(request):
        seen["path"] = request.url.path
        return httpx.Response(200, json={"ok": True})

    _client(_logged_in(then)).send_value({"signalId": 1, "value": 2})
    assert seen["path"] == "/api/monitoring/signal-values"


def test_create_alert_posts_to_the_alerts_endpoint():
    seen = {}

    def then(request):
        seen["path"] = request.url.path
        return httpx.Response(200, json={"id": 7})

    assert _client(_logged_in(then)).create_alert({"message": "hot"})["id"] == 7
    assert seen["path"] == "/api/monitoring/alerts"


def test_resolve_alert_posts_to_the_resolve_path():
    seen = {}

    def then(request):
        seen["path"] = request.url.path
        return httpx.Response(200, json={"ok": True})

    _client(_logged_in(then)).resolve_alert(42)
    assert seen["path"] == "/api/monitoring/alerts/42/resolve"


def test_create_alert_unwraps_the_data_envelope():
    env = {"success": True, "message": "", "data": {"id": 99}, "errors": None}
    c = _client(_logged_in(lambda r: httpx.Response(200, json=env)))
    assert c.create_alert({"message": "x"})["id"] == 99


def test_a_rejected_alert_is_reported_as_rejected():
    with pytest.raises(SigmaError) as exc:
        _client(_logged_in(lambda r: httpx.Response(422, text="bad severity"))
                ).create_alert({})
    assert exc.value.status == "rejected"
    assert "bad severity" in exc.value.detail


def test_a_bare_list_response_is_tolerated():
    """Defensive: a reply without the envelope degrades to the list itself
    rather than crashing, in case a future endpoint answers plainly."""
    c = _client(_logged_in(lambda r: httpx.Response(200, json=[{"id": 1}])))
    assert c.signals() == [{"id": 1}]


# --- config ------------------------------------------------------------------

def test_a_missing_config_file_is_not_an_error(tmp_path):
    """No secrets file means the feature is inert, not broken."""
    assert load_config(tmp_path / "nope.json") is None


def test_a_malformed_config_file_is_not_an_error(tmp_path):
    path = tmp_path / "sigma.json"
    path.write_text("{ not json")
    assert load_config(path) is None


def test_a_config_missing_a_field_is_rejected(tmp_path):
    path = tmp_path / "sigma.json"
    path.write_text('{"base_url": "https://x", "username": "u"}')
    assert load_config(path) is None


def test_a_complete_config_loads(tmp_path):
    path = tmp_path / "sigma.json"
    path.write_text('{"base_url": "https://x/", "username": "u",'
                    ' "password": "p", "site": "usine-1"}')
    cfg = load_config(path)
    assert cfg.base_url == "https://x"        # trailing slash trimmed
    assert cfg.site == "usine-1"


# --- the {success, message, data, errors} envelope (found in live testing) ---

def test_machines_are_unwrapped_from_the_data_items_envelope():
    """The real API nests the list two deep: {data: {items: [...]}}."""
    env = {"success": True, "message": "ok",
           "data": {"items": [{"id": 40}, {"id": 41}]}, "errors": None}
    c = _client(_logged_in(lambda r: httpx.Response(200, json=env)))
    assert [m["id"] for m in c.machines()] == [40, 41]


def test_a_success_false_body_is_rejected_even_on_http_200():
    """SIGMA can report failure with a 200; the forwarder must not treat that as
    delivered and advance its watermark past a value SIGMA refused."""
    env = {"success": False, "message": "bad unit", "data": None, "errors": []}
    c = _client(_logged_in(lambda r: httpx.Response(200, json=env)))
    with pytest.raises(SigmaError) as exc:
        c.create_signal({})
    assert exc.value.status == "rejected"
    assert "bad unit" in exc.value.detail


def test_create_signal_returns_the_data_payload():
    env = {"success": True, "message": "", "data": {"id": 99}, "errors": None}
    c = _client(_logged_in(lambda r: httpx.Response(200, json=env)))
    assert c.create_signal({"name": "x"})["id"] == 99
