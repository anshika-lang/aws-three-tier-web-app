"""PostgreSQL connection pooling backed by AWS Secrets Manager."""

import json
import os
import threading
import boto3
import psycopg2
from psycopg2.extras import RealDictCursor
from psycopg2.pool import ThreadedConnectionPool

_pool_lock = threading.Lock()
_db_pool = None
_cached_config = None


def _load_db_config(force_refresh=False):
    """Load DB credentials from AWS Secrets Manager or environment variables."""
    global _cached_config
    if _cached_config is not None and not force_refresh:
        return _cached_config

    secret_arn = os.environ.get("DB_SECRET_ARN", "").strip()
    if secret_arn:
        region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1"
        client = boto3.client("secretsmanager", region_name=region)
        response = client.get_secret_value(SecretId=secret_arn)
        secret_data = json.loads(response["SecretString"])
        _cached_config = {
            "host": secret_data.get("host") or os.environ["DB_HOST"],
            "port": int(secret_data.get("port") or os.environ.get("DB_PORT", 5432)),
            "dbname": secret_data.get("dbname") or os.environ.get("DB_NAME", "appdb"),
            "user": secret_data["username"],
            "password": secret_data["password"],
            "sslmode": os.environ.get("DB_SSLMODE", "require"),
        }
        return _cached_config

    _cached_config = {
        "host": os.environ.get("DB_HOST", "localhost"),
        "port": int(os.environ.get("DB_PORT", 5432)),
        "dbname": os.environ.get("DB_NAME", "appdb"),
        "user": os.environ.get("DB_USER", "postgres"),
        "password": os.environ.get("DB_PASSWORD", "postgres"),
        "sslmode": os.environ.get("DB_SSLMODE", "prefer"),
    }
    return _cached_config


def _get_pool(force_refresh=False):
    global _db_pool
    if _db_pool is not None and not force_refresh:
        return _db_pool

    with _pool_lock:
        if _db_pool is not None and not force_refresh:
            return _db_pool
        if _db_pool is not None:
            _db_pool.closeall()
            _db_pool = None

        cfg = _load_db_config(force_refresh=force_refresh)
        _db_pool = ThreadedConnectionPool(
            minconn=1,
            maxconn=int(os.environ.get("DB_POOL_MAX", 10)),
            host=cfg["host"],
            port=cfg["port"],
            dbname=cfg["dbname"],
            user=cfg["user"],
            password=cfg["password"],
            sslmode=cfg["sslmode"],
            connect_timeout=5,
        )
        return _db_pool


class DBConnection:
    """Context manager checking out a pooled psycopg2 connection with Dict cursor support."""

    def __init__(self):
        self.conn = None
        self.pool = None

    def __enter__(self):
        try:
            self.pool = _get_pool()
            self.conn = self.pool.getconn()
            # Validate connection is alive before returning
            with self.conn.cursor() as cur:
                cur.execute("SELECT 1;")
            return self.conn
        except psycopg2.OperationalError:
            if self.conn is not None and self.pool is not None:
                self.pool.putconn(self.conn, close=True)
                self.conn = None
            # Refresh credentials/pool once in case password rotated or DB restarted
            self.pool = _get_pool(force_refresh=True)
            self.conn = self.pool.getconn()
            return self.conn

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.conn is not None and self.pool is not None:
            if exc_type is not None:
                self.conn.rollback()
            else:
                self.conn.commit()
            self.pool.putconn(self.conn)


def dict_cursor(conn):
    """Return a RealDictCursor for the given connection."""
    return conn.cursor(cursor_factory=RealDictCursor)
