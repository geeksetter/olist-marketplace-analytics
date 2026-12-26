"""Run receipts: counts, file hashes, reason codes and source record numbers, no row text."""

import json
import uuid
from collections import Counter
from datetime import datetime, timezone

from .contracts import TABLES


def now():
    return datetime.now(timezone.utc).isoformat()


class Audit:
    def __init__(self, report_dir):
        self.run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:10]
        self.directory = report_dir / self.run_id
        self.directory.mkdir(parents=True, exist_ok=False)
        self.events = (self.directory / "events.jsonl").open("w", encoding="utf-8", buffering=1)
        self.issues = (self.directory / "issues.jsonl").open("w", encoding="utf-8")
        self.invalid = {spec.name: set() for spec in TABLES}
        self.fatal = set()
        self.rules = Counter()
        self.data = {"run_id": self.run_id, "started_at_utc": now(), "status": "running",
                     "transaction": "not_started", "policy": "atomic_full_snapshot_insert_or_verify",
                     "tables": {spec.name: {"file": spec.filename, "read": 0, "read_complete": False,
                         "accepted": 0, "rejected": 0, "staged": 0, "insert_attempted": 0,
                         "loaded": 0, "unchanged": 0} for spec in TABLES}}

    def event(self, event, **details):
        self.events.write(json.dumps({"at_utc": now(), "event": event, **details}, ensure_ascii=False) + "\n")

    def issue(self, table, rule, message, *, column=None, records=(), level="error", fatal=False):
        records = [int(record) for record in records]
        if level == "error":
            self.invalid[table].update(records)
            if fatal:
                self.fatal.add(table)
        count = len(records) or 1
        self.rules[f"{level}:{table}:{rule}"] += count
        item = {"table": table, "level": level, "rule": rule, "column": column,
                "message": message, "count": count, "source_records": records if level == "error" else records[:20]}
        self.issues.write(json.dumps(item, ensure_ascii=False) + "\n")

    def validation_counts(self):
        for table, stats in self.data["tables"].items():
            stats["rejected"] = stats["read"] if table in self.fatal else len(self.invalid[table])
            stats["accepted"] = stats["read"] - stats["rejected"]

    @property
    def has_errors(self):
        return bool(self.fatal or any(self.invalid.values()))

    def finish(self, status, error=None):
        self.validation_counts()
        self.data.update(status=status, completed_at_utc=now(), issues_summary=dict(self.rules))
        if error:
            self.data["error"] = error
        self.data["totals"] = {key: sum(t[key] for t in self.data["tables"].values())
                               for key in ("read", "accepted", "rejected", "loaded", "unchanged")}
        self.event("run_finished", status=status, transaction=self.data["transaction"], **self.data["totals"])
        temporary = self.directory / "report.json.tmp"
        temporary.write_text(json.dumps(self.data, ensure_ascii=False, indent=2) + "\n")
        temporary.replace(self.directory / "report.json")
        self.events.close()
        self.issues.close()
        return self.data
