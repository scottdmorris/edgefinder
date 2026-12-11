"""The web app's API, and the built front end.

Run with:  .venv\\Scripts\\uvicorn edgefinder.api.app:app --app-dir src --port 8000

Routes read what the scheduled jobs recorded; none spends Odds API requests or writes model
picks to the ledger. The one exception to "read only" is POST /api/refresh, which spends one
PropLine request (at most every 5 minutes) to archive fresh sportsbook prices. Suggested slips returned to visitors have a separate paper archive. When web/dist exists (after `npm run build` in web/), the same server also
serves the app itself at "/", so one address works on a PC or a phone.
"""

import datetime as dt
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Thread
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ..data import nba_live, propline
from ..tracking import nba_parlay
from . import ev, live, players, record, review, service, showcase, teams

WEB_DIST = Path(__file__).resolve().parents[3] / "web" / "dist"
MAX_LEGS = 12
MAX_STAKE = 100_000

WARM_BOOKS = ("fanduel", "kalshi")
WARM_STYLES = tuple(nba_parlay.STYLES)     # every style, so tapping one never waits on a build


def warm_up() -> None:
    """Build the opening boards, their suggested slips and the record in the background as the server starts, so the
    first visitor doesn't wait for them."""
    # the boards first, the default book's first of all: they are what a visitor opens on
    steps = [(f"{book} board", lambda book=book: service.board(None, book)) for book in WARM_BOOKS]
    steps += [(f"{book} {style}", lambda book=book, style=style: service.ideas(None, book, None, style))
              for book in WARM_BOOKS for style in WARM_STYLES]
    steps.append(("record", record.record))

    def build() -> None:
        for name, step in steps:
            try:
                step()
            except Exception:                     # a missing ledger is the page's to report
                service.log.exception("warm-up of %s failed", name)
    Thread(target=build, daemon=True).start()


@asynccontextmanager
async def lifespan(_: FastAPI):
    warm_up()
    yield


app = FastAPI(title="Ball Knowledge", docs_url="/api/docs", openapi_url="/api/openapi.json",
              lifespan=lifespan)
# the board is ~2 MB of JSON; compressed it is a small fraction of that over a phone connection
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=5)


class SlipRequest(BaseModel):
    date: str | None = None
    book: str | None = None
    model: str | None = None
    legs: list[int] = Field(default_factory=list, max_length=MAX_LEGS)
    stake: float = Field(default=10.0, ge=0, le=MAX_STAKE)


def _guard(call):
    try:
        return call()
    except service.NotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:          # e.g. the same player twice on one stat
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.get("/api/health")
def health() -> dict:
    return service.health()


@app.get("/api/days")
def days() -> list[dict]:
    return service.days()


@app.get("/api/board")
def board(date: str | None = None, book: str | None = None, model: str | None = None) -> dict:
    return _guard(lambda: service.board(date, book, model))


@app.get("/api/ideas")
def ideas(style: str, date: str | None = None, book: str | None = None,
          model: str | None = None, game: str | None = None) -> list[dict]:
    return _guard(lambda: service.ideas(date, book, model, style, game))


@app.get("/api/simulate")
def simulate_game(game: str = Query(max_length=120), date: str | None = None, book: str | None = None,
                  model: str | None = None) -> dict:
    return _guard(lambda: showcase.simulation(date, book, model, game))


@app.get("/api/game-breakdown")
def game_breakdown(game: Annotated[str, Query(max_length=120)], date: str | None = None,
                   book: str | None = None, model: str | None = None) -> dict:
    return _guard(lambda: showcase.breakdown(date, book, model, game))


@app.post("/api/slip")
def slip(request: SlipRequest) -> dict:
    return _guard(lambda: service.price_slip(request.date, request.book, request.model,
                                             request.legs, request.stake))


class TrackRequest(BaseModel):
    date: str | None = None
    book: str | None = None
    model: str | None = None
    legs: list[int] = Field(default_factory=list, max_length=MAX_LEGS)


def _feed(call):
    """A live-feed route: NBA's feed being down is a 503 the page retries, not a crash."""
    try:
        return _guard(call)
    except nba_live.LiveDataError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


class RefreshRequest(BaseModel):
    date: str | None = None
    book: str | None = None


@app.post("/api/refresh")
def refresh(request: RefreshRequest) -> dict:
    """Fresh prices for every game still to start: Kalshi's from Kalshi (free), a
    sportsbook's from PropLine (one request)."""
    try:
        return _guard(lambda: service.refresh_prices(request.date, request.book))
    except service.TooSoon as error:
        raise HTTPException(status_code=429, detail=str(error)) from error
    except propline.PropLineError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@app.get("/api/live")
def live_games() -> list[dict]:
    return _feed(live.board)


@app.get("/api/live/suggested")
def live_suggested() -> list[dict]:
    return _feed(live.suggested)


@app.get("/api/live/{game_id}")
def live_game(game_id: str) -> dict:
    return _feed(lambda: live.game_detail(game_id))


@app.post("/api/live/track")
def live_track(request: TrackRequest) -> dict:
    return _feed(lambda: live.track(request.date, request.book, request.model, request.legs))


class SlipLeg(BaseModel):
    player_id: int
    stat: str = Field(max_length=20)
    side: str = Field(max_length=10)
    line: float


class GradeRequest(BaseModel):
    date: str = Field(max_length=10)
    legs: list[SlipLeg] = Field(max_length=25)


@app.get("/api/review")
def last_night(date: str | None = None) -> dict:
    return _guard(lambda: review.review(date))


@app.post("/api/review/slip")
def grade_slip(request: GradeRequest) -> dict:
    return _guard(lambda: review.grade_slip(request.date, [leg.model_dump() for leg in request.legs]))


@app.get("/api/record")
def our_record() -> dict:
    return record.record()


@app.get("/api/signals")
def signal_record(book: str = "fanduel") -> dict:
    """Model, Price and Both picks graded over the same days, for the recommended model."""
    return _guard(lambda: service.signal_record_for(book))


@app.get("/api/ev")
def ev_lines(date: str | None = None) -> dict:
    """Lines one book prices better than the other books' fair consensus (paper experiment)."""
    return _guard(lambda: ev.ev(date))


@app.get("/api/players")
def player_list() -> list[dict]:
    return players.players()


@app.get("/api/players/{player_id}")
def player_profile(player_id: int) -> dict:
    return _guard(lambda: players.profile(player_id))


@app.get("/api/players/{player_id}/prop-history")
def player_prop_history(player_id: int, date: dt.date,
                        stat: Literal["points", "rebounds", "assists", "threes"],
                        line: Annotated[float, Query(ge=0, allow_inf_nan=False)]) -> dict:
    return players.line_history(player_id, date, stat, line)


@app.get("/api/teams")
def team_list() -> list[dict]:
    return teams.options()


@app.get("/api/teams/{code}")
def team_profile(code: str) -> dict:
    if not code.isalpha() or len(code) > 4:
        raise HTTPException(status_code=404, detail="no such team")
    return _guard(lambda: teams.profile(code))


def web_file(root: Path, path: str) -> Path | None:
    """The built file at `path`, or None when there is none or it would sit outside `root`."""
    if not path:
        return None
    base = root.resolve()
    target = (base / path).resolve()
    return target if target.is_file() and base in target.parents else None


class ImmutableAssets(StaticFiles):
    """The build's files are named by their content hash, so a browser may keep them for a year:
    a new build gives new names, and index.html (never cached) points at them."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


if WEB_DIST.exists():
    app.mount("/assets", ImmutableAssets(directory=WEB_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        """The app itself; any path that is not an API route or a file opens the app."""
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404, detail="no such API route")
        target = web_file(WEB_DIST, path)
        if target:
            return FileResponse(target)
        # the page must be re-checked each visit so a new build shows up; its scripts have
        # hashed names, so those can be cached for good
        return FileResponse(WEB_DIST / "index.html", headers={"Cache-Control": "no-cache"})
