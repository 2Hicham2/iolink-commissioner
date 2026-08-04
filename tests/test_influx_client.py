"""InfluxDB client tests — MockTransport, no network, no real InfluxDB."""
import httpx
import pytest

from iolink.gateway.influx_client import (InfluxClient, InfluxConfig, InfluxError,
                                          Point, line_protocol, load_config)

CFG = InfluxConfig(url="http://localhost:8086", token="secret-tok",
                   org="acme", bucket="telemetry")


def _client(handler):
    return InfluxClient(CFG, transport=httpx.MockTransport(handler))


def _pt(**kw):
    base = dict(measurement="reading",
                tags={"master_mac": "aa", "port": "X02", "unit": "bar",
                      "kind": "analog"},
                value=3.0, time_ns=1_700_000_000_000_000_000)
    base.update(kw)
    return Point(**base)


# --- line protocol -----------------------------------------------------------

def test_line_protocol_orders_measurement_tags_value_time():
    line = line_protocol(_pt())
    assert line.startswith("reading,")
    assert " value=3.0 1700000000000000000" in line
    assert "port=X02" in line and "unit=bar" in line


def test_an_empty_tag_is_omitted_not_written_blank():
    """A digital channel has no unit; a bare unit= is malformed line protocol."""
    line = line_protocol(_pt(tags={"master_mac": "aa", "port": "CH03",
                                   "unit": "", "kind": "digital"}))
    assert "unit=" not in line
    assert "kind=digital" in line


def test_structural_characters_in_a_tag_are_escaped():
    line = line_protocol(_pt(tags={"port": "A B,C=D"}))
    assert "port=A\\ B\\,C\\=D" in line


def test_an_integer_value_is_written_as_a_float():
    assert " value=1.0 " in line_protocol(_pt(value=1))


# --- write -------------------------------------------------------------------

def test_write_posts_line_protocol_to_the_bucket():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["query"] = dict(request.url.params)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = request.content.decode()
        return httpx.Response(204)

    _client(handler).write([_pt()])
    assert seen["path"] == "/api/v2/write"
    assert seen["query"]["bucket"] == "telemetry"
    assert seen["query"]["org"] == "acme"
    assert seen["query"]["precision"] == "ns"
    assert seen["auth"] == "Token secret-tok"
    assert seen["body"].startswith("reading,")


def test_several_points_are_one_request_of_newline_joined_lines():
    seen = {}

    def handler(request):
        seen["body"] = request.content.decode()
        return httpx.Response(204)

    _client(handler).write([_pt(), _pt(tags={"port": "X05"})])
    assert len(seen["body"].splitlines()) == 2


def test_writing_nothing_sends_nothing():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(204)

    _client(handler).write([])
    assert calls["n"] == 0


# --- failure mapping ---------------------------------------------------------

def test_an_unreachable_influx_is_reported_as_such():
    def handler(request):
        raise httpx.ConnectError("no route")

    with pytest.raises(InfluxError) as exc:
        _client(handler).write([_pt()])
    assert exc.value.status == "unreachable"


def test_a_rejected_write_is_reported_as_rejected():
    with pytest.raises(InfluxError) as exc:
        _client(lambda r: httpx.Response(422, text="bad line")).write([_pt()])
    assert exc.value.status == "rejected"
    assert "bad line" in exc.value.detail


def test_a_server_error_is_distinct_from_a_rejection():
    with pytest.raises(InfluxError) as exc:
        _client(lambda r: httpx.Response(503, text="down")).write([_pt()])
    assert exc.value.status == "influx_error"


# --- token safety ------------------------------------------------------------

def test_the_token_never_reaches_an_error_message():
    def handler(request):
        return httpx.Response(500, text=f"denied for {CFG.token}")

    with pytest.raises(InfluxError) as exc:
        _client(handler).write([_pt()])
    assert CFG.token not in exc.value.detail
    assert CFG.token not in str(exc.value)


def test_the_token_is_scrubbed_from_transport_errors_too():
    def handler(request):
        raise httpx.ConnectError(f"tls handshake for {CFG.token}")

    with pytest.raises(InfluxError) as exc:
        _client(handler).write([_pt()])
    assert CFG.token not in str(exc.value)


# --- config ------------------------------------------------------------------

def test_a_missing_config_is_not_an_error(tmp_path):
    assert load_config(tmp_path / "nope.json") is None


def test_a_malformed_config_is_not_an_error(tmp_path):
    p = tmp_path / "influx.json"
    p.write_text("{ not json")
    assert load_config(p) is None


def test_a_config_missing_a_field_is_rejected(tmp_path):
    p = tmp_path / "influx.json"
    p.write_text('{"url": "http://x", "token": "t"}')
    assert load_config(p) is None


def test_a_complete_config_loads(tmp_path):
    p = tmp_path / "influx.json"
    p.write_text('{"url": "http://x:8086/", "token": "t", "org": "o",'
                 ' "bucket": "b"}')
    cfg = load_config(p)
    assert cfg.bucket == "b"
    assert cfg.url == "http://x:8086"      # trailing slash trimmed
