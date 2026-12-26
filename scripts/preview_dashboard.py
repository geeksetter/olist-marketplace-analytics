"""Start a real Olist preview without touching existing PostgreSQL instances.

Run with the project's Python environment. Ctrl+C stops Streamlit and removes
the private temporary PostgreSQL cluster. No password is written to disk.
"""

import argparse
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from etl.config import Settings
from etl.load_data import run
from verify_analytics import install
from verify_etl import create_database, require, sandbox


def available_port(preferred):
    for port in range(preferred, preferred + 20):
        with socket.socket() as candidate:
            try:
                candidate.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("No local preview port is available")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8501)
    args = parser.parse_args()
    folder = PROJECT / "reports/preview"
    folder.mkdir(parents=True, exist_ok=True)
    runtime_path = folder / "runtime.json"
    runtime = {"status": "preparing"}
    child = None
    try:
        with sandbox() as (temporary, sock):
            create_database(sock, "dashboard_preview")
            settings = Settings(str(sock), 55433, "dashboard_preview", "etl_check", "", PROJECT / "data/raw", PROJECT / "reports/etl")
            print("Preparing a private PostgreSQL preview with original Olist data...", flush=True)
            code, receipt, _ = run(settings)
            require(code == 0, "Preview ETL failed; inspect its run report")
            install(settings)
            port = available_port(args.port)
            empty_env = temporary / "preview.env"
            empty_env.touch()
            environment = os.environ.copy()
            environment.update(PGHOST=str(sock), PGPORT="55433", PGDATABASE="dashboard_preview", PGUSER="etl_check", PGPASSWORD="",
                               DASHBOARD_ENV_FILE=str(empty_env), STREAMLIT_BROWSER_GATHER_USAGE_STATS="false")
            child = subprocess.Popen([sys.executable, "-m", "streamlit", "run", str(PROJECT / "dashboard/app.py"),
                "--server.address=127.0.0.1", f"--server.port={port}", "--server.headless=true"], cwd=PROJECT, env=environment)
            runtime = {"status": "starting", "url": f"http://127.0.0.1:{port}", "app_pid": child.pid,
                       "pg_host": str(sock), "pg_port": 55433, "pg_database": "dashboard_preview", "pg_user": "etl_check",
                       "env_file": str(empty_env), "source_rows_loaded": receipt["totals"]["loaded"]}
            for _ in range(80):
                if child.poll() is not None:
                    raise RuntimeError("Streamlit exited before becoming ready")
                try:
                    with urlopen(runtime["url"] + "/_stcore/health", timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    pass
                time.sleep(0.25)
            else:
                raise RuntimeError("Streamlit health check timed out")
            runtime["status"] = "running"
            runtime_path.write_text(json.dumps(runtime, indent=2) + "\n")
            print("Preview ready: " + runtime["url"], flush=True)
            print("Ctrl+C stops the preview and removes its temporary database.", flush=True)
            try:
                child.wait()
            except KeyboardInterrupt:
                pass
            finally:
                if child.poll() is None:
                    child.terminate()
                    child.wait(timeout=15)
    finally:
        if child is not None and child.poll() is None:
            child.terminate()
            child.wait(timeout=15)
        runtime["status"] = "stopped"
        runtime_path.write_text(json.dumps(runtime, indent=2) + "\n")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
