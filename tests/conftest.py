"""Never let tests write to the live offered-slip database."""
import pytest

from edgefinder.tracking import spread_trial, suggested_record


@pytest.fixture(autouse=True)
def no_real_propline(tmp_path, monkeypatch):
    """No test may spend the real PropLine key or write the real PropLine archive."""
    from edgefinder.data import propline
    monkeypatch.delenv("PROPLINE_API_KEY", raising=False)
    monkeypatch.setattr(propline, "KEY_PATH", tmp_path / "propline_key.txt")
    monkeypatch.setattr(propline, "LINES_PATH", tmp_path / "nba_propline_lines.csv")
    monkeypatch.setattr(propline, "POINTS_SOURCE_PATH", tmp_path / "nba_propline_points_events.csv")
    from edgefinder.data import price_refresh
    monkeypatch.setattr(price_refresh, "MILESTONES_PATH", tmp_path / "nba_propline_milestones.csv")
    from edgefinder.tracking import nba_paper
    monkeypatch.setattr(nba_paper, "BLEND_WEIGHTS_PATH", tmp_path / "blend_weights.json")  # 30% unless a test fits one
    monkeypatch.setattr(nba_paper, "PREVIEW_PATH", tmp_path / "nba_preview_log.csv")   # the board never reads the real preview
    from edgefinder.api import service
    monkeypatch.setattr(service, "injury_report", dict)   # boards never call ESPN in tests
    from edgefinder.tracking import nba_kalshi_ledger
    monkeypatch.setattr(nba_kalshi_ledger, "SNAPSHOT_PATH", tmp_path / "kalshi_snapshots.csv")
    from edgefinder.data import nba_game_lines, nba_moneylines
    monkeypatch.setattr(nba_moneylines, "MONEYLINES_PATH", tmp_path / "nba_moneylines.csv")
    monkeypatch.setattr(nba_game_lines, "LINES_PATH", tmp_path / "nba_game_lines.csv")
    from edgefinder.tracking import nba_alt_stats
    monkeypatch.setattr(nba_alt_stats, "LEDGER_PATH", tmp_path / "nba_alt_stats_log.csv")
    monkeypatch.setattr(nba_alt_stats, "PREVIEW_PATH", tmp_path / "nba_alt_stats_preview.csv")
    from edgefinder.tracking import nba_alt
    monkeypatch.setattr(nba_alt, "PREVIEW_PATH", tmp_path / "nba_alt_preview.csv")
    from edgefinder.tracking import ev_log
    monkeypatch.setattr(ev_log, "LOG_PATH", tmp_path / "ev_log.csv")


@pytest.fixture(autouse=True)
def isolated_suggestion_archive(tmp_path, monkeypatch):
    monkeypatch.setattr(suggested_record, "DB_PATH", tmp_path / "suggestions.sqlite3")
    monkeypatch.setattr(spread_trial, "LOG_PATH", tmp_path / "spread_trial.csv")
