import logging
from contextlib import contextmanager
import mysql.connector
from mysql.connector import Error
from config import Config

logger = logging.getLogger(__name__)

def get_db_connection(config_class=None):
    """
    Establish and return a new MySQL database connection using the provided or default configuration.
    """
    cfg = config_class or Config
    try:
        connection = mysql.connector.connect(
            host=cfg.DB_HOST,
            port=cfg.DB_PORT,
            user=cfg.DB_USER,
            password=cfg.DB_PASSWORD,
            database=cfg.DB_NAME,
            charset="utf8mb4",
            autocommit=False
        )
        return connection
    except Error as e:
        logger.error(f"Failed to connect to MySQL database: {e}")
        raise

@contextmanager
def get_db_cursor(commit=False, dictionary=True, config_class=None):
    """
    Context manager providing a database cursor.
    Automatically handles commit/rollback and ensures connections and cursors are properly closed.
    """
    conn = get_db_connection(config_class)
    cursor = conn.cursor(dictionary=dictionary)
    try:
        yield cursor, conn
        if commit:
            conn.commit()
    except Exception as e:
        conn.rollback()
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
    """
    Execute a read-only SELECT query and return results.
    """
    with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
        cursor.execute(query, params or ())
        if fetch_all:
            return cursor.fetchall()
        return cursor.fetchone()

def execute_non_query(query, params=None, config_class=None):
    """
    Execute an INSERT, UPDATE, or DELETE query and return lastrowid and rowcount.
    """
    with get_db_cursor(commit=True, dictionary=True, config_class=config_class) as (cursor, _):
        cursor.execute(query, params or ())
        return {
            "lastrowid": cursor.lastrowid,
            "rowcount": cursor.rowcount
        }
