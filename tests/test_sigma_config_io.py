"""Writing SIGMA credentials to disk: round-trip, atomicity, permissions."""
import json
import os
import stat

import pytest

from iolink.gateway.sigma_client import SigmaConfig, load_config, save_config

CFG = SigmaConfig(base_url="https://sigma.example", username="edge-1",
                  password="hunter2", site="Usine A")


def test_saved_config_reloads_identically(tmp_path):
    p = tmp_path / "secrets" / "sigma.json"
    save_config(CFG, str(p))
    assert load_config(str(p)) == CFG


def test_save_creates_missing_parent_directory(tmp_path):
    p = tmp_path / "nested" / "deeper" / "sigma.json"
    save_config(CFG, str(p))
    assert p.is_file()


def test_save_leaves_no_temp_file_behind(tmp_path):
    # The write is atomic (temp + replace); a leftover .tmp would mean a
    # half-written file could be picked up or clutter the secrets dir.
    p = tmp_path / "sigma.json"
    save_config(CFG, str(p))
    assert [f.name for f in tmp_path.iterdir()] == ["sigma.json"]


def test_overwrites_an_existing_config(tmp_path):
    p = tmp_path / "sigma.json"
    save_config(CFG, str(p))
    other = SigmaConfig(base_url="https://other.example", username="edge-2",
                        password="s3cret", site="Usine B")
    save_config(other, str(p))
    assert load_config(str(p)) == other


def test_trailing_slash_is_not_reintroduced(tmp_path):
    p = tmp_path / "sigma.json"
    save_config(SigmaConfig(base_url="https://sigma.example/", username="u",
                            password="p"), str(p))
    assert json.loads(p.read_text(encoding="utf-8"))["base_url"] == \
        "https://sigma.example"


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
def test_saved_config_is_owner_only(tmp_path):
    p = tmp_path / "sigma.json"
    save_config(CFG, str(p))
    assert stat.S_IMODE(p.stat().st_mode) == 0o600
