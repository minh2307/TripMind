"""Real XML extraction preserves source evidence and complete reference geometry."""
import json

import pytest

from pipelines.tripmind_de import province_crawl as crawl
from pipelines.tripmind_de.settings import get_pipeline_settings


@pytest.fixture
def native_extensions():
    try:
        connection = crawl.connect_spatial(get_pipeline_settings())
    except RuntimeError as exc:
        if 'extensions could not be loaded' in str(exc):
            pytest.skip('Optional pinned DuckDB extensions are not installed')
        raise
    connection.close()


@pytest.mark.usefixtures('native_extensions')
def test_reference_complete_objects_keep_metadata_and_names(tmp_path):
    path=tmp_path/'source.osm'
    path.write_text('''<osm version="0.6">
      <node id="1" lat="16" lon="108" version="2" timestamp="2026-12-01T00:00:00Z" visible="true"><tag k="amenity" v="cafe"/><tag k="name:en" v="Ganesa"/></node>
      <node id="2" lat="16.002" lon="108.002" version="1" timestamp="2026-12-01T00:00:00Z"/>
      <node id="3" lat="20" lon="106" version="1" timestamp="2026-12-01T00:00:00Z"><tag k="amenity" v="cafe"/><tag k="name" v="Outside"/></node>
      <node id="4" lat="16" lon="108" version="1" timestamp="2026-12-01T00:00:00Z"><tag k="amenity" v="cafe"/></node>
      <way id="5" version="3" timestamp="2026-12-02T00:00:00Z"><nd ref="1"/><nd ref="2"/><tag k="tourism" v="museum"/><tag k="name" v="Museum"/></way>
      <way id="6" version="1" timestamp="2026-12-02T00:00:00Z"><nd ref="999"/><tag k="tourism" v="attraction"/><tag k="name" v="Missing geometry"/></way>
      <relation id="7" version="4" timestamp="2026-12-03T00:00:00Z"><member type="way" ref="5" role="outer"/><tag k="tourism" v="attraction"/><tag k="name:vi" v="Di tích"/></relation>
    </osm>''')
    geom=json.dumps({'type':'Polygon','coordinates':[[[107,15],[109,15],[109,17],[107,17],[107,15]]]})
    rows,counts=crawl.extract_records(path,[{'unit_code':'48','geometry_geojson':geom}],get_pipeline_settings())
    records=rows['48']
    assert [r['source_record_id'] for r in records]==['node/1','way/5','relation/7']
    assert records[0]['raw_name']=='Ganesa'
    assert records[0]['raw_payload']['visible']=='true'
    assert records[1]['latitude']==pytest.approx(16.001)
    assert records[1]['raw_payload']['nodes']==[1,2]
    assert records[2]['raw_payload']['members']==[{'type':'way','ref':5,'role':'outer'}]
    assert records[2]['raw_payload']['version']==4
    assert records[2]['source_updated_at']=='2026-12-03T00:00:00Z'
    assert counts['missing_geometry']==1
    assert counts['outside_approved_geometry']==1
    assert counts['unnamed']==1


def test_atomic_queue_update_and_next_province_do_not_skip_failure(tmp_path):
    path=tmp_path/'queue.json'
    queue={'provinces':[{'province_code':'48','status':'completed_baseline'},
                         {'province_code':'01','status':'failed'},{'province_code':'04','status':'pending'}]}
    crawl.save_json(path,queue)
    assert crawl.next_province(json.loads(path.read_text()))['province_code']=='01'
    queue['provinces'][1]['status']='completed'
    crawl.save_json(path,queue)
    assert crawl.next_province(json.loads(path.read_text()))['province_code']=='04'


@pytest.mark.usefixtures('native_extensions')
def test_extraction_does_not_treat_incomplete_relation_as_complete(tmp_path):
    path=tmp_path/'source.osm'
    path.write_text('''<osm><node id="1" lat="16" lon="108"/>
    <relation id="2" version="1" timestamp="2026-12-01T00:00:00Z"><member type="node" ref="1"/>
    <member type="way" ref="999"/><tag k="tourism" v="attraction"/><tag k="name" v="Incomplete"/></relation></osm>''')
    rows,counts=crawl.extract_records(path,[],get_pipeline_settings())
    assert rows=={}
    assert counts['missing_geometry']==1


def test_failed_publication_does_not_advance_the_queue(tmp_path, monkeypatch):
    path=tmp_path/'queue.json'
    crawl.save_json(path,{'provinces':[{'province_code':'01','status':'pending'},
                                     {'province_code':'04','status':'pending'}]})
    def failed(*args):
        raise ValueError('Publication gate stopped the release')
    monkeypatch.setattr(crawl,'publish_province',failed)
    with pytest.raises(ValueError,match='Publication gate'):
        crawl.run_queue(None,None,path,tmp_path)
    queue=json.loads(path.read_text())
    assert queue['provinces'][0]['status']=='failed'
    assert queue['provinces'][1]['status']=='pending'
    assert crawl.next_province(queue)['province_code']=='01'
