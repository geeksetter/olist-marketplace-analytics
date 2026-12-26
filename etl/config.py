"""Environment configuration. Passwords are never printed or interpolated into SQL."""

import getpass
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import URL, create_engine


PROJECT_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Settings:
    host: str
    port: int
    database: str
    user: str
    password: str = field(repr=False)
    raw_dir: Path
    report_dir: Path

    @classmethod
    def from_environment(cls, env_file=None, raw_dir=None, report_dir=None):
        load_dotenv(env_file or PROJECT_ROOT / ".env", override=False)
        try:
            port = int(os.getenv("PGPORT", "5432"))
            if not 1 <= port <= 65535:
                raise ValueError
        except ValueError:
            raise ValueError("PGPORT должен быть целым числом от 1 до 65535") from None

        def project_path(value):
            path = Path(value).expanduser()
            return (path if path.is_absolute() else PROJECT_ROOT / path).resolve()

        raw = project_path(raw_dir or os.getenv("ETL_RAW_DIR", "data/raw"))
        reports = project_path(report_dir or os.getenv("ETL_REPORT_DIR", "reports/etl"))
        if reports == raw or raw in reports.parents:
            raise ValueError("Папка отчётов должна находиться вне папки исходных CSV")
        return cls(os.getenv("PGHOST", "localhost"), port, os.getenv("PGDATABASE", "marketplace_db"),
                   os.getenv("PGUSER", getpass.getuser()), os.getenv("PGPASSWORD", ""), raw, reports)

    def engine(self):
        socket = self.host.startswith("/")
        url = URL.create("postgresql+psycopg2", username=self.user, password=self.password or None,
                         host=None if socket else self.host, port=self.port, database=self.database,
                         query={"host": self.host} if socket else {})
        return create_engine(url, pool_pre_ping=True, hide_parameters=True,
                             connect_args={"connect_timeout": 10, "application_name": "marketplace_etl"})
