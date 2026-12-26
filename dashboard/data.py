"""The only dashboard database access: bound parameters and one read-only snapshot per page."""

import os
import re
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import streamlit as st
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from analytics.queries import parameters, sections
from etl.config import Settings


ROOT = Path(__file__).resolve().parents[1]
PAGE_QUERIES = {
    "overview": (("summary", "sales", "summary"), ("monthly", "sales", "monthly"), ("categories", "products", "by_category")),
    "customers": (("summary", "customers", "summary"), ("regions", "customers", "by_region"), ("frequency", "dashboard", "customer_frequency")),
    "products": (("summary", "dashboard", "product_summary"), ("categories", "products", "by_category"), ("monthly", "products", "monthly")),
    "delivery": (("summary", "delivery", "summary"), ("regions", "delivery", "by_region"), ("reviews", "delivery", "reviews_by_delivery_status")),
}


class DataUnavailable(Exception):
    def __init__(self, kind="unavailable"):
        self.kind = kind
        super().__init__(kind)


def query_text(direction, section):
    if direction == "dashboard":
        parts = re.split(r"^-- name: ([a-z_]+)\s*\n", (ROOT / "analytics/dashboard.sql").read_text(), flags=re.MULTILINE)
        queries = dict(zip(parts[1::2], parts[2::2]))
    else:
        queries = sections(direction)
    return text(queries[section])


class Repository:
    def __init__(self, engine):
        self.engine = engine

    @contextmanager
    def snapshot(self):
        try:
            with self.engine.connect().execution_options(isolation_level="REPEATABLE READ") as conn:
                with conn.begin():
                    conn.exec_driver_sql("SET TRANSACTION READ ONLY")
                    conn.exec_driver_sql("SET LOCAL statement_timeout = '60s'")
                    yield conn
        except SQLAlchemyError as exc:
            code = getattr(getattr(exc, "orig", None), "pgcode", None)
            raise DataUnavailable("not_prepared" if code in {"42P01", "42883", "3F000"} else "unavailable") from None

    @staticmethod
    def rows(conn, direction, section, params=None):
        return [dict(row._mapping) for row in conn.execute(query_text(direction, section), params or {})]

    def options(self):
        with self.snapshot() as conn:
            return {name: self.rows(conn, "dashboard", name) for name in ("metadata", "categories", "states")}

    def page(self, page, start, end, category=None, state=None):
        params = parameters(start, end, category, state)
        with self.snapshot() as conn:
            result = {alias: self.rows(conn, direction, section, params)
                      for alias, direction, section in PAGE_QUERIES[page]}
        return {"results": result, "parameters": params, "fetched_at_utc": datetime.now(timezone.utc).isoformat()}


@st.cache_resource(show_spinner=False)
def repository():
    try:
        settings = Settings.from_environment(os.getenv("DASHBOARD_ENV_FILE"))
        return Repository(settings.engine())
    except ValueError:
        raise DataUnavailable("configuration") from None


@st.cache_data(ttl=300, max_entries=1, show_spinner=False)
def load_options():
    return repository().options()


@st.cache_data(ttl=300, max_entries=96, show_spinner=False)
def load_page(page, start, end, category=None, state=None):
    return repository().page(page, start, end, category, state)


def refresh_data():
    load_options.clear()
    load_page.clear()
