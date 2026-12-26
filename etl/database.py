"""SQLAlchemy owns one transaction; COPY uses its very same psycopg2 connection."""

import csv
import io
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy.exc import DBAPIError

from .contracts import TABLES


class SchemaMismatch(Exception):
    pass


class SnapshotConflict(Exception):
    pass


class ReconciliationError(Exception):
    pass


def matches_type(field, actual):
    if field.kind in {"id", "zip", "state"}:
        return isinstance(actual, sa.String) and actual.length == {"id": 32, "zip": 5, "state": 2}[field.kind]
    if field.kind == "text":
        return isinstance(actual, sa.Text)
    if field.kind == "money":
        return isinstance(actual, sa.Numeric) and actual.precision == 12 and actual.scale == 2
    if field.kind == "date":
        return isinstance(actual, sa.DateTime) and not actual.timezone
    if field.kind == "score":
        return isinstance(actual, sa.SmallInteger)
    return isinstance(actual, sa.Integer) and not isinstance(actual, (sa.SmallInteger, sa.BigInteger))


def verify_schema(connection):
    inspector = sa.inspect(connection)
    for spec in TABLES:
        if not inspector.has_table(spec.name, schema="core"):
            raise SchemaMismatch(f"Нет таблицы core.{spec.name}; сначала выполните database/schema.sql")
        columns = inspector.get_columns(spec.name, schema="core")
        if [col["name"] for col in columns] != spec.columns:
            raise SchemaMismatch(f"Столбцы core.{spec.name} не соответствуют контракту CSV")
        for field, actual in zip(spec.fields, columns):
            if actual["nullable"] != field.nullable or not matches_type(field, actual["type"]):
                raise SchemaMismatch(f"Тип или NULL-ограничение core.{spec.name}.{field.name} отличаются от schema.sql")
        if tuple(inspector.get_pk_constraint(spec.name, schema="core")["constrained_columns"]) != spec.key:
            raise SchemaMismatch(f"Первичный ключ core.{spec.name} отличается от schema.sql")
        actual_unique = {tuple(c["column_names"]) for c in inspector.get_unique_constraints(spec.name, schema="core")}
        if actual_unique != set(spec.unique):
            raise SchemaMismatch(f"Уникальные ограничения core.{spec.name} отличаются от schema.sql")
        actual_fk = {(tuple(c["constrained_columns"]), c["referred_schema"], c["referred_table"], tuple(c["referred_columns"]))
                     for c in inspector.get_foreign_keys(spec.name, schema="core")}
        expected_fk = {((col,), "core", parent, (parent_col,)) for col, parent, parent_col in spec.foreign_keys}
        if actual_fk != expected_fk:
            raise SchemaMismatch(f"Внешние ключи core.{spec.name} отличаются от schema.sql")


def summary(connection, spec):
    # All identifiers below are fixed in contracts.py, never accepted from CSV/config.
    expressions = ["count(*)"] + [f"coalesce(sum({col}), 0)" for col in spec.money_columns]
    row = connection.exec_driver_sql(f"SELECT {', '.join(expressions)} FROM core.{spec.name}").one()
    return {"rows": row[0], "money": {col: format(value, ".2f") for col, value in zip(spec.money_columns, row[1:])}}


def source_summary(frame, spec):
    return {"rows": len(frame), "money": {col: format(sum(frame[col], Decimal(0)), ".2f") for col in spec.money_columns}}


def stage_frame(connection, spec, frame):
    name = f"etl_stage_{spec.name}"
    connection.exec_driver_sql(f"CREATE TEMP TABLE {name} (LIKE core.{spec.name} INCLUDING CONSTRAINTS) ON COMMIT DROP")
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerows(frame.itertuples(index=False, name=None))
    buffer.seek(0)
    columns = ", ".join(spec.columns)
    with connection.connection.driver_connection.cursor() as cursor:
        cursor.copy_expert(f"COPY pg_temp.{name} ({columns}) FROM STDIN WITH (FORMAT CSV, NULL '', FORCE_NULL ({columns}))", buffer)


def comparison_sql(spec):
    join = " AND ".join(f"t.{key} = s.{key}" for key in spec.key)
    different = "ROW(" + ", ".join(f"t.{col}" for col in spec.columns) + ") IS DISTINCT FROM ROW(" + ", ".join(f"s.{col}" for col in spec.columns) + ")"
    return join, different


def load_frames(engine, frames, audit):
    commit_requested = False
    try:
        with engine.begin() as connection:
            audit.data["transaction"] = "in_progress"
            connection.exec_driver_sql("SET LOCAL lock_timeout = '10s'")
            connection.exec_driver_sql("SET LOCAL statement_timeout = '120s'")
            # Lock in one canonical order. Readers remain allowed, other writers wait.
            connection.exec_driver_sql("LOCK TABLE " + ", ".join(f"core.{spec.name}" for spec in TABLES) + " IN SHARE ROW EXCLUSIVE MODE")
            verify_schema(connection)
            audit.event("schema_verified", tables=len(TABLES))
            for spec in TABLES:
                stats = audit.data["tables"][spec.name]
                stats["source"] = source_summary(frames[spec.name], spec)
                stats["database_before"] = summary(connection, spec)
                stage_frame(connection, spec, frames[spec.name])
                stats["staged"] = len(frames[spec.name])
            # Inspect the entire snapshot before inserting even a single permanent row.
            conflicts = []
            for spec in TABLES:
                join, different = comparison_sql(spec)
                changed = connection.exec_driver_sql(f"SELECT count(*) FROM core.{spec.name} t JOIN pg_temp.etl_stage_{spec.name} s ON {join} WHERE {different}").scalar_one()
                extra = connection.exec_driver_sql(f"SELECT count(*) FROM core.{spec.name} t WHERE NOT EXISTS (SELECT 1 FROM pg_temp.etl_stage_{spec.name} s WHERE {join})").scalar_one()
                if changed or extra:
                    conflicts.append({"table": spec.name, "changed_keys": changed, "target_rows_missing_from_source": extra})
            if conflicts:
                audit.data["snapshot_conflicts"] = conflicts
                raise SnapshotConflict("Существующие строки отличаются от снимка или отсутствуют в нём; автоматическая перезапись и удаление запрещены")
            for spec in TABLES:
                columns = ", ".join(spec.columns)
                keys = ", ".join(spec.key)
                result = connection.exec_driver_sql(f"INSERT INTO core.{spec.name} ({columns}) SELECT {columns} FROM pg_temp.etl_stage_{spec.name} WHERE true ON CONFLICT ({keys}) DO NOTHING")
                stats = audit.data["tables"][spec.name]
                stats["insert_attempted"] = result.rowcount
                stats["unchanged"] = len(frames[spec.name]) - result.rowcount
                audit.event("table_inserted_uncommitted", table=spec.name, inserted=result.rowcount, unchanged=stats["unchanged"])
            for spec in TABLES:
                stats = audit.data["tables"][spec.name]
                after = summary(connection, spec)
                join, different = comparison_sql(spec)
                mismatch = connection.exec_driver_sql(f"SELECT count(*) FROM pg_temp.etl_stage_{spec.name} s LEFT JOIN core.{spec.name} t ON {join} WHERE t.{spec.key[0]} IS NULL OR {different}").scalar_one()
                if after != stats["source"] or mismatch:
                    raise ReconciliationError(f"Не прошла сверка строк и сумм core.{spec.name}")
                stats["database_after"] = after
                stats["all_values_match_source"] = True
            audit.event("reconciliation_passed_uncommitted")
            commit_requested = True
        audit.data["transaction"] = "committed"
        for stats in audit.data["tables"].values():
            stats["loaded"] = stats["insert_attempted"]
        audit.event("transaction_committed")
    except Exception as exc:
        if audit.data["transaction"] == "in_progress":
            uncertain = commit_requested and isinstance(exc, DBAPIError) and (
                exc.connection_invalidated or getattr(exc.orig, "pgcode", None) is None)
            audit.data["transaction"] = "commit_unknown" if uncertain else "rolled_back"
        audit.event("transaction_failed", outcome=audit.data["transaction"])
        raise
