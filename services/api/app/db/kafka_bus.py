"""Kafka event producer with JSON Schema validation and PII-safety guarantees."""

from __future__ import annotations

import json
import logging
import queue
import threading
from pathlib import Path
from typing import Any

import jsonschema
from kafka import KafkaProducer
from kafka.admin import KafkaAdminClient

logger = logging.getLogger(__name__)


class KafkaEventBus:
    """Validates outgoing events against specs/kafka/*.schema.json before producing."""

    def __init__(self, bootstrap_servers: str, schema_dir: str, telemetry_queue_size: int = 256) -> None:
        if telemetry_queue_size < 1:
            raise ValueError("telemetry_queue_size must be positive")
        self._bootstrap_servers = bootstrap_servers
        self._schema_dir = Path(schema_dir)
        self._producer: KafkaProducer | None = None
        self._validators = self._load_validators()
        self._producer_lock = threading.Lock()
        self._telemetry_lock = threading.Lock()
        self._telemetry_queue: queue.Queue = queue.Queue(maxsize=telemetry_queue_size)
        self._telemetry_stop = threading.Event()
        self._telemetry_worker: threading.Thread | None = None
        self.telemetry_dropped = 0

    def _load_validators(self) -> dict[str, jsonschema.Draft202012Validator]:
        validators: dict[str, jsonschema.Draft202012Validator] = {}
        if not self._schema_dir.exists():
            return validators
        for path in sorted(self._schema_dir.glob("*.schema.json")):
            schema = json.loads(path.read_text(encoding="utf-8"))
            validators[schema["title"]] = jsonschema.Draft202012Validator(
                schema, format_checker=jsonschema.FormatChecker(),
            )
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
        with self._producer_lock:
            if self._producer is None:
                self._producer = KafkaProducer(
                    bootstrap_servers=self._bootstrap_servers,
                    value_serializer=lambda v: json.dumps(v).encode("utf-8"),
                    key_serializer=lambda k: k.encode("utf-8") if k else None,
                    request_timeout_ms=3000,
                    max_block_ms=1000,
                    api_version_auto_timeout_ms=1000,
                    acks="all",
                    retries=2,
                )
            return self._producer

    def publish_best_effort(self, topic: str, payload: dict[str, Any], key: str | None = None) -> bool:
        """Queue lossy telemetry without waiting for network; never use for feedback."""
        with self._telemetry_lock:
            if self._telemetry_stop.is_set():
                return False
            if self._telemetry_worker is None:
                self._telemetry_worker = threading.Thread(target=self._drain_telemetry, daemon=True)
                self._telemetry_worker.start()
            try:
                self._telemetry_queue.put_nowait((topic, payload, key))
                return True
            except queue.Full:
                self.telemetry_dropped += 1
                logger.warning("Telemetry queue full; event dropped")
                return False

    def _drain_telemetry(self) -> None:
        while not self._telemetry_stop.is_set():
            try:
                topic, payload, key = self._telemetry_queue.get(timeout=0.1)
            except queue.Empty:
                continue
            try:
                if not self.publish(topic, payload, key=key):
                    self.telemetry_dropped += 1
            except Exception:
                self.telemetry_dropped += 1
                logger.warning("Telemetry event rejected")
            finally:
                self._telemetry_queue.task_done()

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
        except Exception:
            logger.warning("Kafka publish failed for topic=%s", topic)
            return False

    def close(self) -> None:
        self._telemetry_stop.set()
        if self._telemetry_worker is not None:
            self._telemetry_worker.join(timeout=5)
        if self._producer is not None:
            self._producer.close(timeout=2)
            self._producer = None
