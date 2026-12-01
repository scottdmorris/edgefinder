"""Three ways a leg can be suggested, tracked side by side.

* **Model**: the chosen model's projection likes the side (its tracked pick in `nba_paper`).
* **Price**: the book pays at least `ev_screen.MIN_EDGE` more than the other books' no-vig
  consensus says the side is worth (a flag in `ev_log`).
* **Both**: the same side passes both tests.

The app stars Both. All three are graded at a flat unit over the same days (from the first day
the price screen logged anything), so Record can show which one actually wins. Nothing new is
logged here: Both is the overlap of the two ledgers that already exist.
"""

import pandas as pd

from . import ev_log

SIGNALS = ("both", "price", "model")
KEY = ["event_id", "player_id", "stat", "line", "side"]


def _keys(frame: pd.DataFrame) -> pd.DataFrame:
    """KEY columns, normalized so the board, the paper ledger and the price ledger compare."""
    out = pd.DataFrame(index=frame.index)
    out["event_id"] = frame["event_id"].astype(str)
    out["player_id"] = frame["player_id"].map(ev_log._player_id)
    out["stat"] = frame["stat"].astype(str)
    out["line"] = pd.to_numeric(frame["line"], errors="coerce").round(2)
    out["side"] = frame["side"].astype(str).str.lower()
    return out


def tag(table: pd.DataFrame, flags: pd.DataFrame, book: str) -> pd.DataFrame:
    """A copy of the board's candidate rows with `price_edge` (% over fair, None when the
    price screen didn't flag this side at this book), `fair_pct` and `signal`
    ("both", "price", "model" or None)."""
    out = table.copy()
    out["price_edge"] = None
    out["fair_pct"] = None
    if not out.empty and flags is not None and not flags.empty:
        mine = flags[flags["book"] == book]
        if not mine.empty:
            found = _keys(mine).assign(edge=mine["edge_pct"].astype(float),
                                       fair=mine["fair_p"].astype(float) * 100)
            lookup = {tuple(r[:5]): (r[5], r[6]) for r in found.itertuples(index=False)}
            rows = _keys(out.rename(columns={"stat_key": "stat", "Side": "side"}))
            for index, key in zip(out.index, rows.itertuples(index=False)):
                hit = lookup.get(tuple(key))
                if hit:
                    out.at[index, "price_edge"] = round(hit[0], 1)
                    out.at[index, "fair_pct"] = round(hit[1], 1)
    model = out["model_pick"].fillna(False).astype(bool) if "model_pick" in out.columns \
        else pd.Series(False, index=out.index)
    price = out["price_edge"].notna()
    out["signal"] = pd.Series([("both" if m and p else "model" if m else "price" if p else None)
                               for m, p in zip(model, price)], index=out.index, dtype=object)
    return out


def _facts(results: pd.Series, units: pd.Series) -> dict:
    wins = int((results == "win").sum())
    losses = int((results == "loss").sum())
    total = float(pd.to_numeric(units, errors="coerce").fillna(0).sum())
    graded = wins + losses
    return {"wins": wins, "losses": losses, "units": round(total, 2),
            "roi_pct": round(100 * total / graded, 1) if graded else None}


def records(ledger: pd.DataFrame, flags: pd.DataFrame, model: str, book: str) -> dict:
    """Each signal's settled record at `book` since the price screen's first logged day:
    {"since": date or None, "model": {...}, "price": {...}, "both": {...}}, each with wins,
    losses, units and roi_pct, plus "pending" for the bets not graded yet."""
    empty = {"since": None, **{s: None for s in SIGNALS}}
    priced = flags[flags["book"] == book] if flags is not None and not flags.empty else flags
    if priced is None or priced.empty:
        return empty
    since = str(priced["game_date"].min())
    picks = ledger
    if not picks.empty:
        picks = picks[(picks["book"] == book) & (picks["model_version"] == model)
                      & picks["pick_side"].notna() & (picks["game_date"].astype(str) >= since)]
    picks = picks.rename(columns={"pick_side": "side"}) if not picks.empty else picks
    model_keys = set(map(tuple, _keys(picks).itertuples(index=False))) if not picks.empty else set()
    price_keys = _keys(priced)
    both = priced[[tuple(k) in model_keys for k in price_keys.itertuples(index=False)]]

    def grade(frame: pd.DataFrame) -> dict:
        settled = frame[frame["status"] == "settled"] if not frame.empty else frame
        facts = _facts(settled.get("result", pd.Series(dtype=object)),
                       settled.get("pnl_units", pd.Series(dtype=float)))
        return facts | {"pending": int(len(frame) - len(settled))}

    return {"since": since, "model": grade(picks), "price": grade(priced), "both": grade(both)}
