FROM apache/airflow:2.9.3-python3.12

USER root
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

USER airflow
RUN pip install --no-cache-dir \
    "psycopg[binary]==3.2.3" \
    "duckdb==1.1.3" \
    "dbt-duckdb==1.9.1" \
    "pyiceberg[s3fs]==0.8.1" \
    "pyarrow==18.1.0" \
    "boto3==1.35.76" \
    "kafka-python-ng==2.2.3" \
    "jsonschema==4.23.0" \
    "pyyaml==6.0.2" \
    "redis==5.2.1"

CMD ["standalone"]
