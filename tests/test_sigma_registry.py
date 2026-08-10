"""Registry tests — SQLite round-trips, no network."""
from iolink.gateway.registry import SigmaRegistry, SigmaSignal


def _sig(**kw):
    base = dict(master_mac="aa", port="X02", signal_id=42,
                published_name="temp_four", published_unit="bar",
                machine_id=7, published_at="2026-07-31T00:00:00Z")
    base.update(kw)
    return SigmaSignal(**base)


def test_a_published_signal_survives_a_reopen(tmp_path):
    """The whole point: the port->signalId link outlives the process, or a
    value read tomorrow has nowhere to go."""
    db = str(tmp_path / "t.db")
    SigmaRegistry(db).upsert(_sig())
    got = SigmaRegistry(db).get("aa", "X02")
    assert got.signal_id == 42
    assert got.published_name == "temp_four"
    assert got.published_unit == "bar"


def test_republishing_a_port_updates_rather_than_duplicates(tmp_path):
    """A port has exactly one signal; a second row would be a second signal in
    SIGMA, which cannot be deleted."""
    db = str(tmp_path / "t.db")
    reg = SigmaRegistry(db)
    reg.upsert(_sig())
    reg.upsert(_sig(published_name="renamed"))
    rows = reg.list_for("aa")
    assert len(rows) == 1
    assert rows[0].published_name == "renamed"


def test_a_missing_signal_is_none(tmp_path):
    assert SigmaRegistry(str(tmp_path / "t.db")).get("aa", "X02") is None


def test_the_chosen_machine_is_remembered_per_master(tmp_path):
    db = str(tmp_path / "t.db")
    SigmaRegistry(db).set_machine("aa", 7)
    assert SigmaRegistry(db).machine_for("aa") == 7


def test_choosing_a_machine_again_replaces_the_choice(tmp_path):
    db = str(tmp_path / "t.db")
    reg = SigmaRegistry(db)
    reg.set_machine("aa", 7)
    reg.set_machine("aa", 9)
    assert reg.machine_for("aa") == 9


def test_an_unset_machine_is_none_not_zero(tmp_path):
    """0 is a plausible machineId; None is the only honest 'not chosen'."""
    assert SigmaRegistry(str(tmp_path / "t.db")).machine_for("aa") is None


def test_machine_zero_is_a_real_choice_not_a_blank(tmp_path):
    db = str(tmp_path / "t.db")
    SigmaRegistry(db).set_machine("aa", 0)
    assert SigmaRegistry(db).machine_for("aa") == 0


def test_ports_of_other_masters_are_not_returned(tmp_path):
    reg = SigmaRegistry(str(tmp_path / "t.db"))
    reg.upsert(_sig())
    reg.upsert(_sig(master_mac="bb", port="X01"))
    assert [s.port for s in reg.list_for("aa")] == ["X02"]


def test_a_master_can_hold_several_signals_in_port_order(tmp_path):
    reg = SigmaRegistry(str(tmp_path / "t.db"))
    reg.upsert(_sig(port="X05", signal_id=43))
    reg.upsert(_sig(port="X02", signal_id=42))
    assert [(s.port, s.signal_id) for s in reg.list_for("aa")] == [
        ("X02", 42), ("X05", 43)]


# --- forwarding watermark ----------------------------------------------------

def test_a_fresh_signal_has_a_zero_watermark(tmp_path):
    assert SigmaRegistry(str(tmp_path / "t.db")).forwarded_upto(42) == 0


def test_the_watermark_persists(tmp_path):
    db = str(tmp_path / "t.db")
    SigmaRegistry(db).set_forwarded_upto(42, 12345)
    assert SigmaRegistry(db).forwarded_upto(42) == 12345


def test_min_watermark_counts_a_published_signal_never_forwarded_as_zero(tmp_path):
    """A newly published signal (no forward row) must pull the query back to 0,
    or its backlog would be skipped."""
    reg = SigmaRegistry(str(tmp_path / "t.db"))
    reg.upsert(_sig(port="X02", signal_id=42))
    reg.upsert(_sig(port="X05", signal_id=43))
    reg.set_forwarded_upto(42, 9999)         # 43 has none -> min must be 0
    assert reg.min_forwarded_upto() == 0


def test_min_watermark_is_the_earliest_once_all_have_forwarded(tmp_path):
    reg = SigmaRegistry(str(tmp_path / "t.db"))
    reg.upsert(_sig(port="X02", signal_id=42))
    reg.upsert(_sig(port="X05", signal_id=43))
    reg.set_forwarded_upto(42, 9999)
    reg.set_forwarded_upto(43, 5000)
    assert reg.min_forwarded_upto() == 5000


def test_min_watermark_with_no_signals_is_zero(tmp_path):
    assert SigmaRegistry(str(tmp_path / "t.db")).min_forwarded_upto() == 0


# --- drafts vs published signals ---------------------------------------------

def test_a_draft_round_trips_without_a_signal_id(tmp_path):
    reg = SigmaRegistry(str(tmp_path / "s.db"))
    reg.save_draft("aa", "X02", type="Pression", name="Pression pâte",
                   unit="bar", iot_number="IOT-aa-X02", machine_id=40)
    got = reg.get("aa", "X02")
    assert got.signal_id is None
    assert got.type == "Pression"
    assert got.iot_number == "IOT-aa-X02"
    assert got.published_name == "Pression pâte"
    assert got.published_unit == "bar"
    assert got.machine_id == 40


def test_mark_published_sets_the_signal_id(tmp_path):
    reg = SigmaRegistry(str(tmp_path / "s.db"))
    reg.save_draft("aa", "X02", type="Pression", name="n", unit="bar",
                   iot_number="i", machine_id=40)
    reg.mark_published("aa", "X02", 99, "2026-08-05T00:00:00Z")
    got = reg.get("aa", "X02")
    assert got.signal_id == 99
    assert got.published_at == "2026-08-05T00:00:00Z"


def test_save_draft_does_not_overwrite_a_published_row(tmp_path):
    reg = SigmaRegistry(str(tmp_path / "s.db"))
    reg.save_draft("aa", "X02", type="Pression", name="n", unit="bar",
                   iot_number="i", machine_id=40)
    reg.mark_published("aa", "X02", 99, "2026-08-05T00:00:00Z")
    reg.save_draft("aa", "X02", type="Vitesse", name="changed", unit="rpm",
                   iot_number="i2", machine_id=41)
    got = reg.get("aa", "X02")
    assert got.signal_id == 99            # still published
    assert got.published_name == "n"      # untouched
    assert got.type == "Pression"


def test_min_forwarded_upto_ignores_drafts(tmp_path):
    reg = SigmaRegistry(str(tmp_path / "s.db"))
    # a published signal with a watermark
    reg.save_draft("aa", "X02", type="Pression", name="n", unit="bar",
                   iot_number="i", machine_id=40)
    reg.mark_published("aa", "X02", 99, "t")
    reg.set_forwarded_upto(99, 500)
    # a draft on another port — must not drag the floor back to 0
    reg.save_draft("aa", "X03", type="Vitesse", name="n2", unit="rpm",
                   iot_number="i3", machine_id=40)
    assert reg.min_forwarded_upto() == 500


def test_concurrent_threads_do_not_raise_interface_error(tmp_path):
    """The forward + collect telemetry loops share ONE SigmaRegistry connection.
    Without a lock, concurrent cursor use throws sqlite3.InterfaceError (seen live
    as last_error='InterfaceError'). Hammer it from many threads and assert it
    stays clean."""
    import threading
    reg = SigmaRegistry(str(tmp_path / "c.db"))
    reg.upsert(_sig(signal_id=1))
    reg.upsert(_sig(port="X03", signal_id=2))
    errors = []

    def hammer(sid):
        try:
            for i in range(200):
                reg.set_forwarded_upto(sid, i)          # forward loop
                reg.forwarded_upto(sid)
                reg.min_forwarded_upto()
                reg.list_for("aa")                      # collect loop
                reg.get("aa", "X02")
        except Exception as exc:                        # any DB-API error fails
            errors.append(exc)

    threads = [threading.Thread(target=hammer, args=(s,))
               for s in (1, 2) for _ in range(4)]
    for t in threads: t.start()
    for t in threads: t.join()
    assert errors == []
    assert reg.forwarded_upto(1) == 199
