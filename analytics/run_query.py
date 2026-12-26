"""Example: python -m analytics.run_query sales --start 2017-01-01 --end 2018-01-01"""

import argparse
import json
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from etl.config import Settings
from .queries import DIRECTIONS, execute, json_value, parameters


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("direction", choices=DIRECTIONS)
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True, help="Exclusive end; e.g. 2018-01-01 includes all of 2017")
    parser.add_argument("--category", default=None, help="One category key, __unknown__, or omit for all")
    parser.add_argument("--state", default=None, help="Customer state, e.g. SP")
    parser.add_argument("--env-file", default=None)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    engine = None
    try:
        params = parameters(args.start, args.end, args.category, args.state)
        settings = Settings.from_environment(args.env_file)
        engine = settings.engine()
        with engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection:
            with connection.begin():
                connection.exec_driver_sql("SET TRANSACTION READ ONLY")
                connection.exec_driver_sql("SET LOCAL statement_timeout = '60s'")
                payload = {"direction": args.direction, "parameters": params,
                           "results": execute(connection, args.direction, params)}
        content = json.dumps(payload, ensure_ascii=False, indent=2, default=json_value) + "\n"
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(content)
            print(json.dumps({"status": "success", "output": str(args.output)}, ensure_ascii=False))
        else:
            print(content, end="")
        return 0
    except (ValueError, OSError) as exc:
        print(json.dumps({"status": "failed", "message": str(exc)}, ensure_ascii=False))
        return 2
    except SQLAlchemyError:
        print(json.dumps({"status": "failed", "message": "Проверьте подключение и применение analytics/views.sql"}, ensure_ascii=False))
        return 3
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
