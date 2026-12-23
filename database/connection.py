import logging
import threading
from contextlib import contextmanager
import mysql.connector
from mysql.connector import Error, pooling
from config import Config

logger = logging.getLogger(__name__)

_POOLS = {}
_POOL_LOCK = threading.Lock()


def _get_or_create_pool(cfg):
    """Return a cached MySQLConnectionPool for the given database configuration."""
    pool_key = (cfg.DB_HOST, int(cfg.DB_PORT), cfg.DB_USER, cfg.DB_NAME)
    with _POOL_LOCK:
        pool = _POOLS.get(pool_key)
        if pool is None:
            pool_size = int(getattr(cfg, "DB_POOL_SIZE", 8))
            pool_name = f"ld_pool_{abs(hash(pool_key)) % 100000}"
            pool = pooling.MySQLConnectionPool(
                pool_name=pool_name,
                pool_size=max(2, min(pool_size, 32)),
                pool_reset_session=True,
                host=cfg.DB_HOST,
                port=int(cfg.DB_PORT),
                user=cfg.DB_USER,
                password=cfg.DB_PASSWORD,
                database=cfg.DB_NAME,
                charset="utf8mb4",
                autocommit=False,
            )
            _POOLS[pool_key] = pool
        return pool


def get_db_connection(config_class=None):
    """
    Obtain a MySQL database connection from the connection pool,
    ensuring the connection is alive.
    """
    cfg = config_class or Config
    try:
        pool = _get_or_create_pool(cfg)
        connection = pool.get_connection()
        if not connection.is_connected():
            connection.reconnect(attempts=2, delay=0)
        return connection
    except Error as e:
        logger.error(f"Failed to acquire MySQL connection: {e}")
        raise


@contextmanager
def get_db_cursor(commit=False, dictionary=True, config_class=None):
    """
    Context manager providing a database cursor.
    Automatically handles commit/rollback and returns connections to the pool.
    """
    conn = get_db_connection(config_class)
    cursor = conn.cursor(dictionary=dictionary)
    try:
        yield cursor, conn
        if commit:
            conn.commit()
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        logger.error(f"Database transaction error: {e}")
        raise
    finally:
        try:
            cursor.close()
        except Exception:
            pass
        try:
            conn.close()
        except Exception:
            pass


def execute_query(query, params=None, fetch_all=True, config_class=None):
    """Execute a read-only SELECT query and return results."""
    with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
        cursor.execute(query, params or ())
        if fetch_all:
            return cursor.fetchall()
        return cursor.fetchone()


def execute_non_query(query, params=None, config_class=None):
    """Execute an INSERT, UPDATE, or DELETE query and return lastrowid and rowcount."""
    with get_db_cursor(commit=True, dictionary=True, config_class=config_class) as (cursor, _):
        cursor.execute(query, params or ())
        return {
            "lastrowid": cursor.lastrowid,
            "rowcount": cursor.rowcount
        }
