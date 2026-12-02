"""Serve a disposable fixture workspace for the browser regression test."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn


if __name__ == "__main__":
    with TemporaryDirectory(prefix="opspilot-browser-") as temporary_dir:
        os.environ["OPSPILOT_DB_BACKEND"] = "fixture"
        os.environ["OPSPILOT_INTENT_MODE"] = "fixture"
        os.environ["OPSPILOT_POLICY_MODE"] = "fixture"
        os.environ.pop("OPSPILOT_METRICS_FILE", None)
        os.environ["OPSPILOT_RUN_DB"] = str(Path(temporary_dir) / "runs.sqlite3")
        uvicorn.run("opspilot.api:app", host="127.0.0.1", port=18000)
