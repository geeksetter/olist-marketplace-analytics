"""Load named SQL sections and bind filters. SQL files remain directly inspectable."""

import re
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import text


DIRECTIONS = ("sales", "customers", "products", "delivery")
ROOT = Path(__file__).resolve().parent


def parameters(start, end, category=None, state=None):
    def timestamp(value):
        if isinstance(value, datetime):
            result = value
        elif isinstance(value, date):
            result = datetime.combine(value, datetime.min.time())
        else:
            result = datetime.fromisoformat(value)
        if result.tzinfo is not None:
            raise ValueError("Часовой пояс источника неизвестен: используйте время без смещения")
        return result

    start_at, end_at = timestamp(start), timestamp(end)
    if start_at >= end_at:
        raise ValueError("Ожидается start < end; конец периода не включается")
    return {"start_at": start_at, "end_at": end_at, "category": category, "state": state}


def sections(direction):
    if direction not in DIRECTIONS:
        raise ValueError("Неизвестное направление аналитики")
    pieces = re.split(r"^-- name: ([a-z_]+)\s*\n", (ROOT / f"{direction}.sql").read_text(), flags=re.MULTILINE)
    queries = dict(zip(pieces[1::2], pieces[2::2]))
    if not queries:
        raise ValueError("SQL-файл не содержит именованных запросов")
    return queries


def execute(connection, direction, params):
    return {name: [dict(row._mapping) for row in connection.execute(text(query), params)]
            for name, query in sections(direction).items()}


def json_value(value):
    # Decimal stays a decimal string in exports; no conversion through binary float.
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError(type(value).__name__)
