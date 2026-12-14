"""Unknown records cannot be resolved; corrected source replay has deterministic identity."""
import uuid
from types import SimpleNamespace

import pytest

from app.core.errors import ProblemException
from app.modules.analytics.router import QuarantineResolveRequest, resolve_quarantine_record
from pipelines.tripmind_de.quarantine_replay import corrected_bronze_row
from test_silver_current_state import bronze


def test_unknown_quarantine_uuid_is_404():
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(iceberg=None)))
    with pytest.raises(ProblemException) as error:
        resolve_quarantine_record(uuid.uuid4(), QuarantineResolveRequest(resolution='DISCARDED'), request, SimpleNamespace(user_id=str(uuid.uuid4())))
    assert error.value.status == 404


def test_correction_has_stable_identity_and_rejects_source_reassignment():
    original = bronze(lat=0)
    qid = str(uuid.uuid4())
    a = corrected_bronze_row(original, {'latitude':16.06}, qid)
    b = corrected_bronze_row(original, {'latitude':16.06}, qid)
    assert a['ingestion_id'] == b['ingestion_id']
    assert a['payload_checksum'] == b['payload_checksum']
    assert a['source_record_id'] == original['source_record_id']
    assert a['latitude'] == 16.06
    with pytest.raises(ValueError):
        corrected_bronze_row(original, {'source_name':'ATTACKER'}, qid)


def test_review_scheduler_dispatches_deterministic_unpinned_silver_actions():
    from pipelines.tripmind_de.quarantine_replay import schedule_approved_replays
    from test_silver_current_state import MetadataConnection

    class Pending(MetadataConnection):
        def fetchall(self):
            return [('11111111-1111-4111-8111-111111111111',), ('22222222-2222-4222-8222-222222222222',)]

    calls = []
    first = schedule_approved_replays(Pending(), None, trigger_handler=calls.append)
    again = schedule_approved_replays(Pending(), None, trigger_handler=calls.append)
    assert first == again
    assert first['scheduled_count'] == 2
    assert calls[:2] == calls[2:]
    assert all(event['trigger_reason'] == 'FEEDBACK_THRESHOLD' and 'source_snapshots' not in event for event in calls)
    assert len({event['event_id'] for event in calls}) == 2
    with pytest.raises(RuntimeError, match='scheduler unavailable'):
        schedule_approved_replays(Pending(), None, trigger_handler=lambda _: (_ for _ in ()).throw(RuntimeError('scheduler unavailable')))
