"""Register and verify TripMind's Airflow Connections from environment values."""

from __future__ import annotations

import json
from urllib.parse import unquote, urlsplit

from pipelines.tripmind_de.settings import get_pipeline_settings


def main() -> None:
    from airflow.models import Connection
    from airflow.utils.session import create_session

    settings = get_pipeline_settings()
    database = urlsplit(settings.database_url)
    redis = urlsplit(settings.redis_url)
    connections = [
        Connection(
            conn_id="tripmind_postgres",
            conn_type="postgres",
            host=database.hostname,
            port=database.port or 5432,
            login=unquote(database.username or ""),
            password=unquote(database.password or ""),
            schema=database.path.lstrip("/"),
        ),
        Connection(
            conn_id="tripmind_redis",
            conn_type="redis",
            host=redis.hostname,
            port=redis.port or 6379,
            password=unquote(redis.password or ""),
            extra=json.dumps({"db": int(redis.path.lstrip("/") or "0")}),
        ),
        Connection(
            conn_id="tripmind_minio",
            conn_type="aws",
            login=settings.minio_root_user,
            password=settings.minio_root_password,
            extra=json.dumps({"endpoint_url": settings.minio_endpoint, "region_name": "us-east-1"}),
        ),
        Connection(conn_id="tripmind_iceberg", conn_type="http", host=settings.iceberg_rest_uri),
        Connection(
            conn_id="tripmind_kafka",
            conn_type="generic",
            extra=json.dumps({"bootstrap_servers": settings.kafka_bootstrap_servers}),
        ),
    ]
    with create_session() as session:
        for connection in connections:
            existing = session.query(Connection).filter_by(conn_id=connection.conn_id).one_or_none()
            if existing:
                for field in ("conn_type", "host", "port", "login", "password", "schema", "extra"):
                    setattr(existing, field, getattr(connection, field))
            else:
                session.add(connection)
    # Verify through Airflow's connection lookup, then real service clients.
    from airflow.hooks.base import BaseHook
    import boto3
    import psycopg
    import redis as redis_client
    from kafka.admin import KafkaAdminClient
    from pipelines.tripmind_de.lakehouse import get_iceberg_catalog

    for connection in connections:
        BaseHook.get_connection(connection.conn_id)
    with psycopg.connect(settings.database_url) as conn:
        assert conn.execute("SELECT PostGIS_Version()").fetchone()[0]
    assert redis_client.Redis.from_url(settings.redis_url).ping()
    boto3.client(
        "s3",
        endpoint_url=settings.minio_endpoint,
        aws_access_key_id=settings.minio_root_user,
        aws_secret_access_key=settings.minio_root_password,
    ).head_bucket(Bucket=settings.minio_bucket)
    assert get_iceberg_catalog(settings).list_namespaces()
    kafka = KafkaAdminClient(bootstrap_servers=settings.kafka_bootstrap_servers, request_timeout_ms=5000)
    try:
        assert kafka.describe_cluster()["brokers"]
    finally:
        kafka.close()
    print("Verified Airflow Connections: postgres, redis, minio, iceberg, kafka")


if __name__ == "__main__":
    main()
