import datetime as dt
import json
from pathlib import Path

import pandas as pd
import pytest

from edgefinder.tracking import suggested_record as sr
from game_log_helpers import complete_game

NOW = dt.datetime(2026, 11, 15, 20, tzinfo=dt.timezone.utc)


def offer(**changes):
    legs = [{"player_id": p, "tip": "2026-11-16T00:00:00Z", "game": "Philadelphia 76ers @ Detroit Pistons",
             "stat": "points", "side": "Over", "line": 9.5, "odds": -200} for p in [1, 2]]
    return {"day": "2026-11-15", "legs": legs, "payout": 2.25, "probability": .6,
            "market_probability": 1/2.25, "style": "Balanced"} | changes


def games(a=15, b=12):
    return pd.DataFrame({"player_id": [1, 2], "game_date": pd.to_datetime(["2026-11-15"]*2), "pts": [a,b]})


def test_identical_offers_deduplicate_and_preserve_the_first_timestamp():
    first = sr.archive(offer(), NOW)
    assert sr.archive(offer(), NOW + dt.timedelta(minutes=1)) == first
    with sr.connect() as db:
        rows = db.execute("SELECT payload FROM offers").fetchall()
    assert len(rows) == 1 and json.loads(rows[0][0])["recorded_at"] == NOW.isoformat()


def test_after_tip_is_never_backfilled():
    assert sr.archive(offer(), NOW + dt.timedelta(hours=5)) is None
    assert sr.summary()["offered"]["offered"] == 0


@pytest.mark.parametrize("values, units, wins", [((15,12),1.25,1), ((3,12),-1,0)])
def test_grade_payout_and_hits_from_the_actual_frozen_slip(values, units, wins):
    sr.archive(offer(), NOW)
    assert sr.grade(games(*values), dt.date(2026,11,16)) == 1
    assert sr.grade(games(*values), dt.date(2026,11,16)) == 0
    facts = sr.summary()["offered"]
    assert facts["units"] == units and facts["wins"] == wins and facts["graded"] == 1
    assert facts["brier"] == pytest.approx((.6-wins)**2)


def test_partial_logs_wait_and_voided_leg_reduces_payout_and_excludes_calibration():
    sr.archive(offer(), NOW)
    assert sr.grade(games().iloc[:1], dt.date(2026,11,16)) == 0
    full = pd.concat([complete_game("2026-11-15"), games().iloc[:1]],ignore_index=True)
    assert sr.grade(full, dt.date(2026,11,16)) == 1
    facts = sr.summary()["offered"]
    assert facts["units"] == .5 and facts["calibration_n"] == 0


def test_first_experiment_offer_of_the_day_cannot_be_replaced_by_later_prices():
    trial = offer(model="context-v2", book="fanduel", style="Higher hit rate")
    for index, leg in enumerate(trial["legs"]):
        leg.update(event_id=f"e{index}", evidence={"eligible": True})
    first = sr.archive(trial, NOW, experiment=True)
    assert first is not None
    sr.archive(trial | {"payout": 2.5}, NOW, experiment=True)
    with sr.connect() as db:
        assert db.execute("SELECT offer FROM experiment").fetchone()[0] == first


def test_trial_only_slip_is_counted_once_it_is_shown():
    trial = offer(model="context-v2", book="fanduel", style="Higher hit rate")
    for index, leg in enumerate(trial["legs"]):
        leg.update(event_id=f"e{index}", evidence={"eligible": True})
    first = sr.archive(trial, NOW, experiment=True, trial_only=True)
    assert first is not None
    assert sr.archive(trial | {"payout": 2.5}, NOW, experiment=True, trial_only=True) is None
    assert sr.archive(offer(), NOW, trial_only=True) is None
    assert sr.summary()["offered"]["offered"] == 0
    assert sr.summary()["experiment"]["offered"] == 1
    assert sr.archive(trial, NOW + dt.timedelta(minutes=1), experiment=True) == first
    assert sr.summary()["offered"]["offered"] == 1
    [entry] = sr.trial_offers(trial["day"])
    assert entry["payload"]["recorded_at"] == NOW.isoformat()
    with sr.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM offers").fetchone()[0] == 1


def test_protocol_change_blocks_new_trial_entries_but_not_reading_or_grading(monkeypatch):
    trial = offer(model="context-v2", book="fanduel", style="Higher hit rate")
    for index, leg in enumerate(trial["legs"]):
        leg.update(event_id=f"e{index}", evidence={"eligible": True})
    sr.archive(trial, NOW, experiment=True)
    monkeypatch.setitem(sr.EXPERIMENT, "min_joint_probability", .7)
    with pytest.raises(ValueError, match="rules changed"):
        sr.archive(trial | {"payout": 3.0}, NOW, experiment=True)
    assert sr.summary()["protocol"]["min_joint_probability"] == .6
    assert sr.grade(games(), dt.date(2026,11,16)) == 1
    assert sr.summary()["experiment"]["wins"] == 1


def test_ineligible_trial_cannot_be_recorded_by_bypassing_the_search():
    assert sr.archive(offer(), NOW, experiment=True) is None


def test_reordered_legs_are_the_same_offer_not_an_extra_win_opportunity():
    payload = offer()
    first = sr.archive(payload, NOW)
    assert sr.archive(payload | {"legs": list(reversed(payload["legs"]))}, NOW) == first
    assert sr.summary()["offered"]["offered"] == 1


def test_steady_stack_trials_take_one_stack_per_book_size_and_day():
    spec = sr.STEADY_STACK_TRIALS[("kalshi", 3)]
    trial = offer(model="context-v2", book="kalshi", style="Steady stack")
    trial["legs"] = [dict(trial["legs"][0], player_id=p, event_id=f"e{p}", evidence={"eligible": True})
                     for p in (1, 2, 3)]
    assert sr.archive(trial, NOW, experiment=spec["id"]) is not None
    two_legs = trial | {"legs": trial["legs"][:2]}           # the 3-leg trial needs exactly 3
    assert sr.archive(two_legs, NOW, experiment=spec["id"]) is None
    stale = trial | {"legs": [dict(leg, evidence={"eligible": False}) for leg in trial["legs"]]}
    assert sr.archive(stale, NOW, experiment=spec["id"]) is None
    steady = {row["id"]: row for row in sr.summary()["steady"]}
    assert steady[spec["id"]]["offered"] == 1 and steady["steady-fanduel-3-v5"]["offered"] == 0


# ---- the trial lock covers the rules only --------------------------------------------------------

def test_a_speed_or_display_setting_leaves_the_lock_alone_but_a_rule_change_trips_it(monkeypatch):
    from edgefinder.api import service
    from edgefinder.tracking import nba_parlay
    spec = sr.STEADY_STACK_TRIALS[("kalshi", 3)]
    with sr.connect() as db:
        sr.freeze_protocol(db, spec)
    monkeypatch.setattr(nba_parlay, "LIKELY_POOL", 99)           # not a trial rule
    monkeypatch.setattr(service, "CACHE_SECONDS", 1)
    with sr.connect() as db:
        sr.freeze_protocol(db, spec)
    monkeypatch.setattr(service, "STEADY_MIN_RATE", 0.8)         # a trial rule
    with sr.connect() as db, pytest.raises(ValueError, match="rules changed"):
        sr.freeze_protocol(db, spec)


def test_the_fingerprint_covers_every_listed_rule_and_is_stable():
    first = sr.rules_fingerprint()
    assert first == sr.rules_fingerprint()
    assert "api.service.slip_pool" in first and "betting/correlated.py" in first
    assert len(first) == sum(map(len, sr.RULE_FUNCTIONS.values())) + sum(
        map(len, sr.RULE_CONSTANTS.values())) + len(sr.RULE_FILES)


def test_a_lock_taken_on_older_rules_is_refused_and_never_rewritten():
    old_rules = sr.rules_fingerprint()
    del old_rules["api.service._value_slips"]                 # what an older version covered
    spec = sr.EXPERIMENT
    stored = json.dumps(spec | {"rules_sha256": old_rules})
    with sr.connect() as db:
        db.execute("INSERT INTO protocol VALUES (?, ?)", (spec["id"], stored))
    with sr.connect() as db, pytest.raises(ValueError, match="rules changed"):
        sr.freeze_protocol(db, spec)
    with sr.connect() as db:
        assert db.execute("SELECT payload FROM protocol WHERE id=?", (spec["id"],)).fetchone()[0] == stored


def test_a_legacy_lock_moves_only_when_its_file_hashes_match():
    import hashlib
    spec = sr.STEADY_STACK_TRIALS[("fanduel", 5)]
    texts = {name: f"text of {name}" for name in sr.LEGACY_RECIPE_FILES}
    legacy = {Path(name).name: hashlib.sha256(text.encode()).hexdigest() for name, text in texts.items()}
    other = sr.STEADY_STACK_TRIALS[("fanduel", 8)]
    with sr.connect() as db:
        db.execute("INSERT INTO protocol VALUES (?, ?)", (spec["id"], json.dumps(spec | {"recipe_sha256": legacy})))
        db.execute("INSERT INTO protocol VALUES (?, ?)", (other["id"], json.dumps(
            other | {"recipe_sha256": legacy | {"service.py": "different"}})))
    assert sr.upgrade_legacy_locks(texts) == [spec["id"]]
    with sr.connect() as db:
        sr.freeze_protocol(db, spec)                              # now on the rules fingerprint
        with pytest.raises(ValueError):
            sr.freeze_protocol(db, other)                         # never moved: still rejects
