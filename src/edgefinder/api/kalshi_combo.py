"""Create a standard Kalshi combo market using exact, server-resolved selections."""

import base64
import os
import re
import time
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import requests
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, padding, rsa
from fastapi import Request

from . import service, slip_handoff

HOST = "https://external-api.kalshi.com"
COLLECTION = "KXMVESPORTSMULTIGAMEEXTENDED-R"
PATH = f"/trade-api/v2/multivariate_event_collections/{COLLECTION}"
COMBO_TICKERS = re.compile(r"(KXMVESPORTSMULTIGAMEEXTENDED-[A-Z0-9]+)-[A-Z0-9]+")
LOCAL = {"127.0.0.1", "localhost", "::1"}
FORWARDED = ("forwarded", "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto")


class ComboError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status


def configured() -> bool:
    return bool(os.getenv("KALSHI_API_KEY_ID") and os.getenv("KALSHI_PRIVATE_KEY_PATH"))


def local_request(request: Request) -> bool:
    if request.app.state.public_preview or any(header in request.headers for header in FORWARDED):
        return False
    try:
        if not request.client or request.client.host not in LOCAL or request.url.hostname not in LOCAL:
            return False
        origin = request.headers.get("origin")
        if origin:
            origin_url = urlsplit(origin)
            return origin_url.scheme == request.url.scheme and origin_url.netloc == request.url.netloc
        return request.method == "GET"
    except ValueError:
        return False


def _headers() -> dict:
    key_id, key_path = os.getenv("KALSHI_API_KEY_ID"), os.getenv("KALSHI_PRIVATE_KEY_PATH")
    if not key_id or not key_path:
        raise ComboError(503, "Kalshi combo creation needs local API credentials.")
    try:
        key = serialization.load_pem_private_key(Path(key_path).read_bytes(), password=None)
    except (OSError, ValueError, TypeError, UnsupportedAlgorithm) as exc:
        raise ComboError(503, "The local Kalshi private key could not be read.") from exc
    timestamp = str(time.time_ns() // 1_000_000)
    message = f"{timestamp}POST{PATH}".encode()
    if isinstance(key, rsa.RSAPrivateKey):
        algorithm = hashes.SHA256()
        signature = key.sign(message, padding.PSS(mgf=padding.MGF1(algorithm),
                                                   salt_length=padding.PSS.DIGEST_LENGTH), algorithm)
    elif isinstance(key, ed25519.Ed25519PrivateKey):
        signature = key.sign(message)
    else:
        raise ComboError(503, "The Kalshi private key must be RSA or Ed25519.")
    return {"KALSHI-ACCESS-KEY": key_id, "KALSHI-ACCESS-TIMESTAMP": timestamp,
            "KALSHI-ACCESS-SIGNATURE": base64.b64encode(signature).decode()}


def _create_market(legs: list[dict]) -> dict:
    try:
        response = requests.post(HOST + PATH, headers=_headers(),
                                 json={"selected_markets": legs, "with_market_payload": True},
                                 timeout=12, allow_redirects=False)
    except requests.RequestException as exc:
        raise ComboError(502, "Kalshi did not confirm the combo market. Try again shortly.") from exc
    if response.status_code == 400:
        raise ComboError(422, "Kalshi cannot combine those exact legs in this market.")
    if response.status_code in (401, 403):
        raise ComboError(503, "Kalshi rejected the local credentials or the key lacks combo permissions.")
    if response.status_code == 429:
        raise ComboError(429, "Kalshi’s combo creation limit was reached. Try again later.")
    if response.status_code != 200:
        raise ComboError(502, "Kalshi did not return a combo market.")
    try:
        payload = response.json()
    except ValueError as exc:
        raise ComboError(502, "Kalshi returned an unreadable combo market.") from exc
    if not isinstance(payload, dict):
        raise ComboError(502, "Kalshi returned an unreadable combo market.")
    return payload


def _leg_keys(legs: list[dict]) -> set[tuple[str, str, str]]:
    return {(str(leg.get("event_ticker")), str(leg.get("market_ticker")), str(leg.get("side"))) for leg in legs}


def create(date: str | None, book: str | None, model: str | None, ids: list[int]) -> dict:
    if not configured():
        raise ComboError(503, "Kalshi combo creation needs local API credentials.")
    if len(set(ids)) != len(ids):
        raise ComboError(422, "Each selection must appear only once in the combo.")
    matches = slip_handoff.resolve(date, book, model, ids, "kalshi")["markets"]
    if len(matches) != len(ids):
        raise ComboError(422, "Every leg needs an exact open Kalshi market. Some legs could not be matched.")
    legs = [{"event_ticker": matches[leg_id]["event_ticker"], "market_ticker": matches[leg_id]["ticker"],
             "side": matches[leg_id]["outcome"].lower()} for leg_id in ids]
    if len({leg["market_ticker"] for leg in legs}) != len(legs):
        raise ComboError(422, "The combo contains more than one selection from the same Kalshi contract.")

    def build() -> dict:
        payload = _create_market(legs)
        market = payload.get("market")
        ticker, event = payload.get("market_ticker"), payload.get("event_ticker")
        match = COMBO_TICKERS.fullmatch(ticker) if isinstance(ticker, str) else None
        actual = market.get("mve_selected_legs") if isinstance(market, dict) else None
        if (not match or match[1] != event or not isinstance(actual, list)
                or market.get("ticker") != ticker or market.get("event_ticker") != event
                or market.get("allowed_leg_misses") != 0 or len(actual) != len(legs)
                or not all(isinstance(leg, dict) for leg in actual) or _leg_keys(actual) != _leg_keys(legs)):
            raise ComboError(502, "Kalshi returned a combo that could not be verified against every selection.")
        query = urlencode({"marketTicker": ticker})
        return {"ticker": ticker, "legs": len(actual),
                "url": f"https://kalshi.com/markets/kx/test/{event.lower()}?{query}"}

    return service.cached(("kalshi-combo", os.getenv("KALSHI_API_KEY_ID"), tuple(sorted(_leg_keys(legs)))), build, 30)
