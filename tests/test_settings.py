import json
from pathlib import Path

import pytest

from igcleanup.settings import Settings, load_settings, save_settings


def test_load_creates_defaults_when_missing(tmp_path: Path):
    path = tmp_path / "settings.json"
    s = load_settings(path)
    assert s == Settings()
    assert path.exists()
    assert json.loads(path.read_text())["daily_action_cap"] == 100


def test_defaults_match_spec():
    s = Settings()
    assert s.daily_action_cap == 100
    assert s.inactivity_months == 12
    assert s.scan_delay_seconds == (3, 7)
    assert s.scan_rest_every == 50
    assert s.scan_rest_seconds == (120, 240)
    assert s.action_delay_seconds == (30, 90)


def test_round_trip(tmp_path: Path):
    path = tmp_path / "settings.json"
    s = Settings(daily_action_cap=42, inactivity_months=6)
    save_settings(path, s)
    assert load_settings(path) == s


def test_unknown_keys_ignored_and_missing_keys_defaulted(tmp_path: Path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"daily_action_cap": 5, "bogus": 1}))
    s = load_settings(path)
    assert s.daily_action_cap == 5
    assert s.inactivity_months == 12


def test_corrupt_settings_file_falls_back_to_defaults(tmp_path: Path):
    path = tmp_path / "settings.json"
    path.write_text("{not json", encoding="utf-8")
    assert load_settings(path) == Settings()
    assert json.loads(path.read_text())["daily_action_cap"] == 100


@pytest.mark.parametrize(
    "key, bad",
    [
        ("scan_delay_seconds", 5),
        ("scan_delay_seconds", [7, 3]),
        ("scan_rest_seconds", ["1", "2"]),
        ("action_delay_seconds", [30]),
        ("action_delay_seconds", [-1, 5]),
        ("action_delay_seconds", [30, float("inf")]),
        ("daily_action_cap", "fifty"),
        ("daily_action_cap", -1),
        ("daily_action_cap", 20.5),
        ("daily_action_cap", None),
        ("inactivity_months", 0),
        ("rescan_after_days", True),
        ("inactivity_months", 1201),
        ("rescan_after_days", 36501),
        ("scan_rest_every", float("inf")),
        ("welcome_seen", "no"),
        ("speed", ["fastest"]),
    ],
)
def test_bad_value_falls_back_to_that_default(tmp_path: Path, key, bad):
    path = tmp_path / "settings.json"
    other = "rescan_after_days" if key != "rescan_after_days" else "inactivity_months"
    path.write_text(json.dumps({key: bad, other: 9}), encoding="utf-8")
    s = load_settings(path)
    assert getattr(s, key) == getattr(Settings(), key)
    assert getattr(s, other) == 9


@pytest.mark.parametrize("written", ["20", 20.0])
def test_whole_number_written_another_way_is_kept(tmp_path: Path, written):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"daily_action_cap": written}), encoding="utf-8")
    cap = load_settings(path).daily_action_cap
    assert cap == 20 and type(cap) is int


def test_speed_presets_apply_and_round_trip(tmp_path: Path):
    from igcleanup.settings import with_speed

    s = with_speed(Settings(), "fastest")
    assert s.speed == "fastest" and s.action_delay_seconds == (8, 20) and s.scan_rest_every == 80
    path = tmp_path / "settings.json"
    save_settings(path, s)
    assert load_settings(path) == s
    with pytest.raises(ValueError):
        with_speed(Settings(), "ludicrous")
