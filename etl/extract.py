"""Freeze file bytes once, validate CSV structure, then read all values as text."""

import csv
import hashlib
import io

import pandas as pd


def read_csv(spec, raw_dir, audit):
    stats = audit.data["tables"][spec.name]
    try:
        content = (raw_dir / spec.filename).read_bytes()
        stats["sha256"] = hashlib.sha256(content).hexdigest()
        text = content.decode("utf-8-sig")
        if "\x00" in text:
            audit.issue(spec.name, "nul_byte", "CSV содержит недопустимый нулевой байт", fatal=True)
            return None
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        header = next(reader, [])
        if header != spec.columns:
            audit.issue(spec.name, "header_mismatch", "Названия или порядок столбцов не соответствуют schema.sql", fatal=True)
            stats["expected_columns"] = spec.columns
            stats["actual_columns"] = header
        for record, row in enumerate(reader, start=2):
            stats["read"] += 1
            if len(row) != len(spec.columns):
                audit.issue(spec.name, "ragged_record", "Неверное количество полей в записи CSV", records=[record], fatal=True)
        stats["read_complete"] = True
        if not stats["read"]:
            audit.issue(spec.name, "empty_file", "Обязательная исходная таблица пуста", fatal=True)
        if spec.name in audit.fatal:
            return None
        frame = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False,
                            na_filter=False, skip_blank_lines=False, on_bad_lines="error")
        if len(frame) != stats["read"] or list(frame.columns) != spec.columns:
            audit.issue(spec.name, "parser_disagreement", "Проверка CSV и Pandas дали разные строки или столбцы", fatal=True)
            return None
        audit.event("file_read", table=spec.name, read=stats["read"], sha256=stats["sha256"])
        return frame
    except (OSError, UnicodeError, csv.Error, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        audit.issue(spec.name, "file_read_error", f"Файл не прочитан: {type(exc).__name__}", fatal=True)
        return None
