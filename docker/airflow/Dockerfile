FROM apache/airflow:2.9.3-python3.12

USER root
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

USER airflow
RUN pip install --no-cache-dir \
    "apache-airflow==2.9.3" \
    "psycopg[binary]==3.2.3" \
    "duckdb==1.1.3" \
    "pyiceberg[s3fs]==0.8.1" \
    "pyarrow==18.1.0" \
    "boto3==1.35.76" \
    "kafka-python-ng==2.2.3" \
    "jsonschema==4.23.0" \
    "pyyaml==6.0.2" \
    "redis==5.2.1" \
    "httpx==0.28.1" \
    "pytest==8.3.4" \
    "great-expectations==1.3.14"

# Airflow's OpenTelemetry/protobuf pins conflict with dbt 1.9; isolate its CLI.
RUN python -m venv /opt/airflow/dbt-venv \
    && /opt/airflow/dbt-venv/bin/pip install --no-cache-dir \
       "dbt-core==1.9.1" "dbt-duckdb==1.9.1" "duckdb==1.1.3"

ENV GX_ANALYTICS_ENABLED=false
ENV TRIPMIND_DBT_EXECUTABLE=/opt/airflow/dbt-venv/bin/dbt
ENV DUCKDB_EXTENSION_DIRECTORY=/opt/airflow/duckdb_extensions

COPY --chown=airflow:root pipelines /opt/tripmind/pipelines
COPY --chown=airflow:root services/api/app/core/pii.py /opt/tripmind/services/api/app/core/pii.py
COPY --chown=airflow:root scripts/install_duckdb_extensions.py /opt/tripmind/scripts/install_duckdb_extensions.py
RUN python /opt/tripmind/scripts/install_duckdb_extensions.py

# Keep the preinstalled GCS provider compatible with the S3 filesystem stack.
RUN python -m pip install --no-cache-dir "fsspec==2023.12.2" "s3fs==2023.12.2" \
    && python -m pip check

RUN python -m pip install --no-cache-dir "pypdf==7.4.0" && python -m pip check

CMD ["standalone"]
