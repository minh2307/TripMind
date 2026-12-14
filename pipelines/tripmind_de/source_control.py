"""Serialize source writes across CLI and Airflow processes."""

from contextlib import contextmanager


@contextmanager
def source_lock(db_conn, source_id):
    with db_conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", (source_id,))
    db_conn.commit()
    try:
        yield
    finally:
        db_conn.rollback()
        with db_conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (source_id,))
        db_conn.commit()
