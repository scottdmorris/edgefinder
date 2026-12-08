"""Serve the Ball Knowledge app on this PC, for the EdgeFinderNbaWeb scheduled task.

Run windowless (pythonw) there, so the server's output goes to data/web_server.log:
uvicorn's default logging needs a console and stops at startup without one.

Usage:  pythonw scripts/serve_app.py [--port 8000]
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / "data" / "web_server.log"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if sys.stdout is None or sys.stderr is None:
        log = open(LOG, "a", encoding="utf-8", buffering=1)  # noqa: SIM115 - open for the process's life
        sys.stdout = sys.stderr = log
    sys.path.insert(0, str(ROOT / "src"))
    import uvicorn

    uvicorn.run("edgefinder.api.app:app", host="127.0.0.1", port=args.port, use_colors=False)


if __name__ == "__main__":
    main()
