"""Run with: python -m etl.load_data. See docs/etl.md for configuration and policies."""

import argparse
import json

from psycopg2 import Error as PsycopgError
from sqlalchemy.exc import SQLAlchemyError

from .audit import Audit
from .config import Settings
from .contracts import TABLES
from .database import ReconciliationError, SchemaMismatch, SnapshotConflict, load_frames, verify_schema
from .extract import read_csv
from .validate import check_relationships, check_warnings, transform


def run(settings):
    audit = Audit(settings.report_dir)
    engine = None
    try:
        audit.event("run_started")
        frames = {}
        for spec in TABLES:
            source = read_csv(spec, settings.raw_dir, audit)
            if source is not None:
                frames[spec.name] = transform(spec, source, audit)
        check_relationships(frames, audit)
        check_warnings(frames, audit)
        audit.validation_counts()
        if audit.has_errors:
            result = audit.finish("validation_failed", {"message": "Ошибки исходных данных; база не изменялась. Подробности в issues.jsonl"})
            return 2, result, audit.directory
        audit.event("validation_passed", accepted=sum(t["accepted"] for t in audit.data["tables"].values()))
        engine = settings.engine()
        # Detect a missing/incompatible schema before requesting table locks.
        with engine.connect() as connection:
            verify_schema(connection)
        load_frames(engine, frames, audit)
        result = audit.finish("success")
        return 0, result, audit.directory
    except (SchemaMismatch, SnapshotConflict, ReconciliationError) as exc:
        code = 4 if isinstance(exc, SnapshotConflict) else 3
        result = audit.finish("snapshot_conflict" if code == 4 else "database_failed",
                              {"type": type(exc).__name__, "message": str(exc)})
        return code, result, audit.directory
    except (SQLAlchemyError, PsycopgError) as exc:
        # Never render SQLAlchemy exceptions: they may contain row data/parameters.
        original = getattr(exc, "orig", exc)
        diag = getattr(original, "diag", None)
        result = audit.finish("database_failed", {"type": type(exc).__name__,
            "sqlstate": getattr(original, "pgcode", None), "constraint": getattr(diag, "constraint_name", None),
            "message": "Ошибка подключения, блокировки или записи PostgreSQL. Проверьте конфигурацию, структуру и ограничения."})
        return 3, result, audit.directory
    except Exception as exc:
        result = audit.finish("internal_failed", {"type": type(exc).__name__, "message": "Непредвиденная ошибка; детали данных и секреты не записываются в журнал"})
        return 5, result, audit.directory
    finally:
        if engine is not None:
            engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", help="CSV directory, relative to the project root or absolute")
    parser.add_argument("--report-dir", help="Run reports directory, relative to project root or absolute")
    parser.add_argument("--env-file", help="Optional .env file; exported environment variables take priority")
    args = parser.parse_args()
    try:
        settings = Settings.from_environment(args.env_file, args.raw_dir, args.report_dir)
    except ValueError as exc:
        print(json.dumps({"status": "configuration_failed", "message": str(exc)}, ensure_ascii=False))
        return 5
    code, report, directory = run(settings)
    print(json.dumps({"status": report["status"], "transaction": report["transaction"],
                      **report["totals"], "report": str(directory / "report.json")}, ensure_ascii=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
