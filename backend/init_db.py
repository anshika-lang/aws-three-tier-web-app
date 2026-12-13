"""Idempotent database schema initializer run during EC2 App Tier bootstrap."""

import logging
import os
import sys
import time
from pathlib import Path
from db import DBConnection

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("init_db")


def init_schema(schema_path: str, max_attempts: int = 12, delay_seconds: int = 5) -> None:
    """Apply schema.sql against Amazon RDS with retry logic and an advisory lock."""
    sql_file = Path(schema_path)
    if not sql_file.is_file():
        raise FileNotFoundError(f"Schema file not found at {schema_path}")

    sql_text = sql_file.read_text(encoding="utf-8")

    for attempt in range(1, max_attempts + 1):
        try:
            with DBConnection() as conn:
                with conn.cursor() as cur:
                    # Transaction-level advisory lock prevents parallel ASG instances racing on seed
                    cur.execute("SELECT pg_advisory_xact_lock(73829104);")
                    cur.execute(sql_text)
            logger.info("Database schema verified and seeded successfully.")
            return
        except Exception as exc:
            logger.warning(
                "Attempt %d/%d failed to initialize database: %s",
                attempt,
                max_attempts,
                exc,
            )
            if attempt == max_attempts:
                raise
            time.sleep(delay_seconds)


if __name__ == "__main__":
    default_schema = Path(__file__).resolve().parent.parent / "database" / "schema.sql"
    target_path = os.environ.get("SCHEMA_PATH", str(default_schema))
    try:
        init_schema(target_path)
    except Exception as err:
        logger.error("Fatal error initializing database schema: %s", err)
        sys.exit(1)
