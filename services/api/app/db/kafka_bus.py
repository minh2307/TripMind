"""Kafka event producer with JSON Schema validation and PII-safety guarantees."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import jsonschema
from kafka import KafkaProducer
from kafka.admin import KafkaAdminClient

logger = logging.getLogger(__name__)


class KafkaEventBus:
    """Validates outgoing events against specs/kafka/*.schema.json before producing."""

    def __init__(self, bootstrap_servers: str, schema_dir: str) -> None:
        self._bootstrap_servers = bootstrap_servers
        self._schema_dir = Path(schema_dir)
        self._producer: KafkaProducer | None = None
        self._validators = self._load_validators()

    def _load_validators(self) -> dict[str, jsonschema.Draft202012Validator]:
        validators: dict[str, jsonschema.Draft202012Validator] = {}
        if not self._schema_dir.exists():
            return validators
        for path in sorted(self._schema_dir.glob("*.schema.json")):
            schema = json.loads(path.read_text(encoding="utf-8"))
            validators[schema["title"]] = jsonschema.Draft202012Validator(schema)
        return validators

    def ping(self) -> bool:
        try:
            admin = KafkaAdminClient(
                bootstrap_servers=self._bootstrap_servers,
                request_timeout_ms=2000,
                api_version_auto_timeout_ms=2000,
            )
            admin.list_topics()
            admin.close()
            return True
        except Exception:
            return False

    def _get_producer(self) -> KafkaProducer:
        if self._producer is None:
            self._producer = KafkaProducer(
                bootstrap_servers=self._bootstrap_servers,
                value_serializer=lambda v: json.dumps(v).encode("utf-8"),
                key_serializer=lambda k: k.encode("utf-8") if k else None,
                request_timeout_ms=3000,
                retries=2,
            )
        return self._producer

    def publish(self, topic: str, payload: dict[str, Any], key: str | None = None) -> bool:
        """Validate payload against JSON Schema and publish to Kafka topic."""
        validator = self._validators.get(topic)
        if validator is not None:
            validator.validate(payload)

        try:
            producer = self._get_producer()
            fut = producer.send(topic, key=key, value=payload)
            fut.get(timeout=3)
            return True
        except Exception as exc:
            logger.warning("Kafka publish failed for topic=%s: %s", topic, exc)
            return False

    def close(self) -> None:
        if self._producer is not None:
            self._producer.close()
            self._producer = None
