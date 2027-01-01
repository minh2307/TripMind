"""The stack runs on development passwords, so its ports must not be reachable from other machines."""
from pathlib import Path

import yaml

COMPOSE = Path(__file__).resolve().parents[2] / "docker-compose.yml"


def test_every_published_port_listens_on_this_machine_only():
    services = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]
    published = {(name, port) for name, service in services.items() for port in service.get("ports", [])}
    assert published
    exposed = {item for item in published if not item[1].startswith(("127.0.0.1:", "${API_BIND_ADDRESS:-127.0.0.1}:"))}
    assert exposed == set()
