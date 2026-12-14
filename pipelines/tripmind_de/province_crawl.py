"""Reference-complete extract reading and resumable, sequential province publication."""
from __future__ import annotations

import json
import hashlib
import os
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from datetime import datetime, timezone

from pipelines.tripmind_de.admin_geometry import resolve_admin_geometry
from pipelines.tripmind_de.duckdb_spatial import connect_spatial
from pipelines.tripmind_de.text_utils import destination_name

SOURCE = 'OSM_OVERPASS_GEOFABRIK'


def save_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.partial')
    with temporary.open('w') as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, default=str)
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


def next_province(queue):
    return next((p for p in queue['provinces'] if p['status'] not in {'completed', 'completed_baseline'}), None)


def supported(tags):
    return (tags.get('tourism') in {'attraction','museum','gallery','viewpoint','zoo','aquarium','theme_park','camp_site'}
            or tags.get('amenity') in {'restaurant','cafe','food_court'}
            or tags.get('natural') in {'beach','peak','ridge'} or bool(tags.get('historic')))


def select_xml(pbf_path, xml_path):
    import osmium
    counts = Counter()
    class Selected(osmium.SimpleHandler):
        def collect(self, obj):
            tags = dict(obj.tags)
            if supported(tags) and destination_name(None, {'tags': tags}):
                writer.add(obj)
                counts[obj.type_str()] += 1
        node = collect
        way = collect
        relation = collect
    with osmium.BackReferenceWriter(str(xml_path), ref_src=str(pbf_path), relation_depth=32) as writer:
        Selected().apply_file(str(pbf_path))
    return dict(counts)


def extract_records(path, provinces, settings):
    objects = {}
    for element in ET.parse(path).getroot():
        if element.tag not in {'node','way','relation'}:
            continue
        objects[(element.tag,int(element.attrib['id']))] = {
            'attributes': dict(element.attrib),
            'tags': {tag.attrib['k']:tag.attrib['v'] for tag in element.findall('tag')},
            'refs': [('node',int(ref.attrib['ref'])) for ref in element.findall('nd')]
                if element.tag == 'way' else [(ref.attrib['type'],int(ref.attrib['ref'])) for ref in element.findall('member')],
            'members': [dict(member.attrib) for member in element.findall('member')],
        }
    bounds_cache = {}
    def bounds(key, visiting=frozenset()):
        if key in bounds_cache:
            return bounds_cache[key]
        if key in visiting or key not in objects:
            return None
        obj = objects[key]
        if key[0] == 'node':
            lng, lat = float(obj['attributes']['lon']), float(obj['attributes']['lat'])
            extent = (lng,lat,lng,lat)
        else:
            references = [bounds(ref,visiting|{key}) for ref in obj['refs']]
            extent = (min(r[0] for r in references),min(r[1] for r in references),
                      max(r[2] for r in references),max(r[3] for r in references)) if references and all(references) else None
        bounds_cache[key] = extent
        return extent
    counts = Counter()
    records = {}
    spatial = connect_spatial(settings)
    try:
        for (kind, identifier), obj in objects.items():
            tags = obj['tags']
            if not supported(tags):
                continue
            name = destination_name(None, {'tags': tags})
            if not name:
                counts['unnamed'] += 1
                continue
            extent = bounds((kind,identifier))
            if extent is None:
                counts['missing_geometry'] += 1
                continue
            lng, lat = (extent[0]+extent[2])/2, (extent[1]+extent[3])/2
            try:
                province = resolve_admin_geometry(spatial, provinces, lng, lat)
            except ValueError:
                counts['ambiguous_boundary'] += 1
                continue
            if province is None:
                counts['outside_approved_geometry'] += 1
                continue
            attrs = obj['attributes']
            if not attrs.get('timestamp') or not int(attrs.get('version','0')):
                counts['missing_metadata'] += 1
                continue
            payload = {**attrs,'type':kind,'id':identifier,'version':int(attrs['version']),
                       'timestamp':attrs['timestamp'],'tags':tags}
            if kind == 'node':
                payload.update(lat=lat,lon=lng)
            else:
                payload['center'] = {'lat':lat,'lon':lng}
                if kind == 'way':
                    payload['nodes'] = [ref for _,ref in obj['refs']]
                else:
                    payload['members'] = [{'type':m['type'],'ref':int(m['ref']),'role':m.get('role','')} for m in obj['members']]
            code = province['unit_code']
            records.setdefault(code,[]).append({'source_name':SOURCE,'source_record_id':f'{kind}/{identifier}',
                'province_code':code,'raw_name':name,'latitude':lat,'longitude':lng,
                'source_updated_at':attrs['timestamp'],'raw_payload':payload})
            counts[kind] += 1
    finally:
        spatial.close()
    return records,dict(counts)


def prepare_extract(conn, settings, root):
    from pipelines.tripmind_de.contracts import enforce_tos_gate
    from pipelines.tripmind_de.lakehouse import get_iceberg_catalog
    from pipelines.tripmind_de.pinned_admin import pinned_admin_rows
    enforce_tos_gate(conn, SOURCE)
    root = Path(root)
    meta = json.loads((root/'extract.json').read_text())
    pbf = root/Path(meta['url']).name
    digest = hashlib.sha256()
    with pbf.open('rb') as handle:
        for chunk in iter(lambda:handle.read(2**20), b''):
            digest.update(chunk)
    if not meta.get('checksum_verified') or digest.hexdigest() != meta['sha256']:
        raise ValueError('The retained public extract failed checksum verification')
    manifest_path = root/'prepared.json'
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text())
        if manifest['extract_sha256'] != meta['sha256']:
            raise ValueError('Prepared records belong to a different extract')
        return manifest
    catalog = get_iceberg_catalog(settings)
    snapshot = catalog.load_table('bronze.raw_admin_units_vn').current_snapshot().snapshot_id
    units = pinned_admin_rows(conn,catalog,snapshot)
    provinces = [r for r in units if r['is_current'] and r['level_type']=='PROVINCE_CITY']
    if len(provinces) != 34:
        raise ValueError('Expected the approved inventory of 34 current provinces')
    xml = root/'selected.osm'
    if not xml.exists():
        temporary = root/'selected.partial.osm'
        if temporary.exists():
            # Retain failed attempts for diagnosis instead of overwriting source evidence.
            temporary.rename(root/f'selected-interrupted-{datetime.now(timezone.utc).timestamp()}.osm')
        print('REFERENCE_EXTRACTION_START',flush=True)
        selected = select_xml(pbf,temporary)
        temporary.replace(xml)
        save_json(root/'selected.json',selected)
    print('POLYGON_ASSIGNMENT_START',flush=True)
    records, counts = extract_records(xml,provinces,settings)
    files = {}
    for province in provinces:
        code = province['unit_code']
        target = root/f'records-{code}.json'
        save_json(target,records.get(code,[]))
        files[code] = {'count':len(records.get(code,[])),
                       'sha256':hashlib.sha256(target.read_bytes()).hexdigest()}
    manifest = {'extract_sha256':meta['sha256'],'admin_snapshot_id':snapshot,'counts':counts,'provinces':files}
    save_json(manifest_path,manifest)
    print('EXTRACT_PREPARED',json.dumps({k:v['count'] for k,v in files.items()}),flush=True)
    return manifest


def publish_province(conn, settings, province, root):
    import httpx
    from pipelines.tripmind_de.bronze_ingestion import ingest_bronze_batch
    from pipelines.tripmind_de.lakehouse import get_iceberg_catalog, read_table_rows
    from pipelines.tripmind_de.silver_transform_dq import run_silver_transform_and_dq
    from pipelines.tripmind_de.gold_dbt_runner import run_dbt_gold_marts
    from pipelines.tripmind_de.gold_serving_sync import check_volume_anomaly, sync_gold_to_postgis
    code = province['province_code']
    root = Path(root)
    work = root/code
    work.mkdir(exist_ok=True)
    checkpoint_path = work/'checkpoint.json'
    checkpoint = json.loads(checkpoint_path.read_text()) if checkpoint_path.exists() else {'batch':0}
    manifest = json.loads((root/'prepared.json').read_text())
    source_file = root/f'records-{code}.json'
    if hashlib.sha256(source_file.read_bytes()).hexdigest() != manifest['provinces'][code]['sha256']:
        raise ValueError('Province input file no longer matches its prepared manifest')
    records = json.loads(source_file.read_text())
    if not records:
        raise ValueError('No supported named POIs found; review the extraction before marking complete')
    before_path = work/'serving-before.json'
    if not before_path.exists():
        with conn.cursor() as cur:
            cur.execute('SELECT id::text,province_code FROM destinations WHERE serving_active')
            save_json(before_path,cur.fetchall())
    before = json.loads(before_path.read_text())
    for offset in range(checkpoint['batch'],len(records),1000):
        result = ingest_bronze_batch(conn,settings,SOURCE,records[offset:offset+1000],code,replay=True)
        checkpoint['batch'] = min(offset+1000,len(records))
        checkpoint['last_bronze_result'] = result
        save_json(checkpoint_path,checkpoint)
        print('BRONZE_PROGRESS',code,checkpoint['batch'],len(records),flush=True)
    silver_path = work/'silver.json'
    if not silver_path.exists():
        save_json(silver_path,run_silver_transform_and_dq(conn,settings))
    silver = json.loads(silver_path.read_text())
    catalog = get_iceberg_catalog(settings)
    incoming = read_table_rows(catalog,'silver.destinations',snapshot_id=silver['silver_snapshots']['silver.destinations'])
    incoming_ids = {r['destination_id'] for r in incoming}
    if not {r[0] for r in before} <= incoming_ids:
        raise ValueError('Publication would remove previously active destination IDs')
    if {r[0] for r in before if r[1]!=code} != {r['destination_id'] for r in incoming if r['province_code']!=code}:
        raise ValueError('Publication would change the destination set of another province')
    if check_volume_anomaly(conn,incoming,settings.volume_anomaly_drop_threshold):
        raise ValueError('The unchanged national volume gate blocked this province')
    release_path = work/'release.json'
    if not release_path.exists():
        release = run_dbt_gold_marts(conn,settings,dbt_bin=str(settings.repo_root/'.venv/bin/dbt'),
            source_snapshots=silver['source_snapshots'],silver_snapshots=silver['silver_snapshots'],
            dq_evidence=silver['dq_evidence'],schema_evidence=silver['schema_evidence'])
        save_json(release_path,release)
    release = json.loads(release_path.read_text())
    serving = sync_gold_to_postgis(conn,settings,release_id=release['release_id'])
    save_json(work/'serving.json',serving)
    if serving['status'] != 'SUCCESS':
        raise RuntimeError('Publication needs a cache/RAG retry before this province is complete')
    expected = {r['destination_id'] for r in incoming if r['province_code']==code}
    observed = []
    with httpx.Client(base_url='http://localhost:8000',timeout=60) as client:
        page = 1
        while True:
            response = client.get('/api/v1/destinations',params={'admin_unit':code,'page':page,'page_size':100})
            response.raise_for_status()
            payload = response.json()
            observed.extend(item['destination_id'] for item in payload['items'])
            if len(observed) >= payload['total']:
                break
            page += 1
    if len(observed) != len(set(observed)) or set(observed) != expected:
        raise ValueError('API pagination does not match the published province IDs')
    result = {'province_code':code,'province_name':province['province_name'],'source_records':len(records),
        'active_destinations':len(expected),'national_destinations':len(incoming),'api_pages_verified':page,
        'quarantined_current_snapshot':silver['quarantined_count'],'release_id':release['release_id'],
        'completed_at':datetime.now(timezone.utc).isoformat()}
    save_json(work/'result.json',result)
    return result


def run_queue(conn, settings, queue_path, root, limit=None):
    import fcntl
    root = Path(root)
    root.mkdir(parents=True,exist_ok=True)
    with (root/'run.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        queue = json.loads(Path(queue_path).read_text())
        count = 0
        while (province := next_province(queue)) is not None:
            queue['status'] = 'running'
            province['status'] = 'running'
            save_json(queue_path,queue)
            print('PROVINCE_START',province['province_code'],province.get('province_name',''),flush=True)
            try:
                result = publish_province(conn,settings,province,root)
            except Exception as exc:
                province['status'] = 'failed'
                province['last_error_type'] = type(exc).__name__
                queue['status'] = 'failed'
                save_json(queue_path,queue)
                raise
            province.update(status='completed',result=result)
            save_json(queue_path,queue)
            print('PROVINCE_COMPLETE',json.dumps(result,ensure_ascii=False),flush=True)
            count += 1
            if limit and count >= limit:
                return queue
        queue['status'] = 'completed'
        save_json(queue_path,queue)
        print('ALL_PROVINCES_COMPLETE',flush=True)
        return queue
