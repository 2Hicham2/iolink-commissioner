"""Edge-side pulse counter: rising-edge counting, per-port, persisted."""
from iolink.gateway.counters import CounterStore


def test_counts_only_rising_edges(tmp_path):
    c = CounterStore(str(tmp_path / "c.db"))
    assert c.bump("aa", "CH03", False) == 0      # starts Low, nothing
    assert c.bump("aa", "CH03", True) == 1       # Low -> High = one pulse
    assert c.bump("aa", "CH03", True) == 1       # held High, no new pulse
    assert c.bump("aa", "CH03", False) == 1      # falling edge, no pulse
    assert c.bump("aa", "CH03", True) == 2       # High again = second pulse


def test_first_observation_seeds_without_counting(tmp_path):
    """Publishing while the wire is already High must not phantom-count: the
    first sighting only records the baseline level."""
    c = CounterStore(str(tmp_path / "c.db"))
    assert c.bump("aa", "CH03", True) == 0       # first sighting, already High -> seed
    assert c.bump("aa", "CH03", True) == 0       # held High
    assert c.bump("aa", "CH03", False) == 0      # falls Low
    assert c.bump("aa", "CH03", True) == 1       # now a real Low->High


def test_counts_are_per_port(tmp_path):
    c = CounterStore(str(tmp_path / "c.db"))
    for v in (False, True, False, True, False, True):   # seed Low, then 3 edges
        c.bump("aa", "CH03", v)
    c.bump("aa", "CH07", False); c.bump("aa", "CH07", True)   # seed Low, 1 edge
    assert c.get("aa", "CH03") == 3
    assert c.get("aa", "CH07") == 1
    assert c.get("aa", "CH99") == 0               # unknown port -> 0


def test_the_tally_survives_a_reopen(tmp_path):
    """A restart must never lose the count or make SIGMA see it jump backwards."""
    db = str(tmp_path / "c.db")
    c = CounterStore(db)
    for v in (False, True, False, True):      # seed Low, then 2 rising edges
        c.bump("aa", "CH03", v)
    assert CounterStore(db).get("aa", "CH03") == 2


def test_reset_clears_a_counter(tmp_path):
    c = CounterStore(str(tmp_path / "c.db"))
    c.bump("aa", "CH03", True)
    c.reset("aa", "CH03")
    assert c.get("aa", "CH03") == 0
