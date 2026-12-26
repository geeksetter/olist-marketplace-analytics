"""Explicit lossless conversions and checks matching the existing SQL schema."""

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

import pandas as pd

from .contracts import TABLES


PATTERNS = {"id": re.compile(r"[0-9a-f]{32}"), "zip": re.compile(r"[0-9]{5}"),
            "state": re.compile(r"[A-Z]{2}"), "date": re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}")}
CENT = Decimal("0.01")


class InvalidValue(ValueError):
    pass


def convert(value, field):
    if value == "":
        if not field.nullable:
            raise InvalidValue("required_value_missing")
        return None
    kind = field.kind
    if kind in PATTERNS and not PATTERNS[kind].fullmatch(value):
        raise InvalidValue(f"invalid_{kind}_format")
    if kind == "text":
        if not field.nullable and not value.strip():
            raise InvalidValue("required_text_blank")
        return value
    if kind == "date":
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            raise InvalidValue("invalid_calendar_date") from None
    if kind in {"id", "zip", "state"}:
        return value
    try:
        number = Decimal(value)
        if not number.is_finite():
            raise InvalidValue("non_finite_number")
        if kind == "money":
            if number < 0 or number > Decimal("9999999999.99"):
                raise InvalidValue("money_out_of_range")
            quantized = number.quantize(CENT)
            if number != quantized:
                raise InvalidValue("money_requires_rounding")
            return quantized
        if number != number.to_integral_value():
            raise InvalidValue("integer_required")
        minimum, maximum = (1, 5) if kind == "score" else (1 if kind == "positive_int" else 0, 2147483647)
        if not minimum <= number <= maximum:
            raise InvalidValue("integer_out_of_range")
        return int(number)
    except InvalidOperation:
        raise InvalidValue("invalid_number") from None


def transform(spec, source, audit):
    converted = {}
    stats = audit.data["tables"][spec.name]
    stats["empty_to_null"] = {}
    for field in spec.fields:
        values, failures = [], {}
        stats["empty_to_null"][field.name] = int(source[field.name].eq("").sum())
        for index, value in enumerate(source[field.name]):
            try:
                values.append(convert(value, field))
            except InvalidValue as exc:
                values.append(None)
                failures.setdefault(str(exc), []).append(index + 2)
        for rule, records in failures.items():
            audit.issue(spec.name, rule, "Значение не соответствует типу или ограничению столбца",
                        column=field.name, records=records)
        converted[field.name] = pd.Series(values, dtype=object)
    frame = pd.DataFrame(converted, dtype=object)
    stats["exact_duplicate_extra_rows"] = int(source.duplicated().sum())
    for key in (spec.key, *spec.unique):
        # Detect collisions after lossless normalization (e.g. item IDs '1' and '1.0').
        present = frame[list(key)].notna().all(axis=1)
        duplicate = frame.loc[present].duplicated(list(key), keep=False)
        if duplicate.any():
            audit.issue(spec.name, "duplicate_key", "Ключ повторяется; автоматическое удаление запрещено",
                        column=",".join(key), records=duplicate.index[duplicate] + 2)
    return frame


def check_relationships(frames, audit):
    for spec in TABLES:
        if spec.name not in frames:
            continue
        frame = frames[spec.name]
        for child_col, parent, parent_col in spec.foreign_keys:
            if parent not in frames:
                audit.issue(spec.name, "parent_unavailable", "Невозможно проверить связь: родительский CSV не прочитан",
                            column=child_col, fatal=True)
                continue
            values = frame[child_col]
            orphan = values.notna() & ~values.isin(frames[parent][parent_col].dropna())
            if orphan.any():
                audit.issue(spec.name, "orphan_foreign_key", "Ссылка не найдена в родительском CSV",
                            column=child_col, records=frame.index[orphan] + 2)


def check_warnings(frames, audit):
    orders = frames.get("orders")
    if orders is not None:
        for earlier, later in [("order_approved_at", "order_delivered_carrier_date"),
                               ("order_delivered_carrier_date", "order_delivered_customer_date")]:
            present = orders[earlier].notna() & orders[later].notna()
            part = orders.loc[present]
            bad = part[later] < part[earlier]
            if bad.any():
                audit.issue("orders", f"{later}_before_{earlier}", "Исходная последовательность дат подозрительна; запись сохранена",
                            records=part.index[bad] + 2, level="warning")
        bad = orders.order_status.eq("delivered") & orders.order_delivered_customer_date.isna()
        if bad.any():
            audit.issue("orders", "delivered_without_delivery_date", "Доставленный заказ без даты получения; NULL допустим, длительность неизвестна",
                        records=orders.index[bad] + 2, level="warning")
    for table, column in [("products", "product_weight_g"), ("order_payments", "payment_installments"),
                          ("order_payments", "payment_value")]:
        if table in frames:
            bad = frames[table][column].eq(0)
            if bad.any():
                audit.issue(table, f"zero_{column}", "Нулевое значение допустимо схемой и сохранено без исправления",
                            column=column, records=frames[table].index[bad] + 2, level="warning")
