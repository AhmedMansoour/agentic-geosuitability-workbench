from pathlib import Path
import csv, json, math, itertools
from fastapi.testclient import TestClient
from backend.app import app, APP_VERSION
from backend.gis_engine import merced_pipeline, GIS_AVAILABLE
from backend.project_store import delete_project
from unittest.mock import patch
import pytest

ROOT=Path(__file__).resolve().parents[1]
K=ROOT/'knowledge/core'
client=TestClient(app)

def get(url):
 r=client.get(url); assert r.status_code==200, r.text[:500]; return r.json()

def rows(name):
 with (K/name).open(encoding='utf-8') as f:return list(csv.DictReader(f))

def test_canonical_registry_and_every_factor_support():
 c=get('/api/knowledge/core'); fs=c['factors']; f=rows('factor_incidence_matrix.csv'); assert len(f)==199==len({r['key'] for r in f}); assert len(fs)==59
 assert sum(x['review_frequency'] for x in fs)==1447
 assert sum(x['conditional_upper_frequency'] for x in fs)==1824
 health=get('/api/health'); assert health['study_factor_incidences']==1447 and health['study_method_incidences']==458 and health['insufficient_factor_method_cells']==403
 support=json.loads((K/'factor_support.json').read_text())['factors']
 for x in fs:
  expected={r['key'] for r in f if int(r[x['name']])}; assert len(expected)==x['review_frequency']
  assert expected=={s['key'] for s in support[x['name']]}
  d=get('/api/knowledge/factor/'+x['code']); assert d['support_count']==len(expected); assert set(s['key'] for s in d['supporting_studies'])<=expected
  assert sum(x['sector_counts'].values())==len(expected)

def test_every_pair_and_six_sectors():
 f=rows('factor_incidence_matrix.csv'); m=rows('study_method_map.csv'); c=get('/api/knowledge/core'); factors=[x['name'] for x in c['factors']]; methods=[x['signal'] for x in c['methods']['methods']]
 for kind,r,labels,ps in [('factor',f,factors,get('/api/knowledge/relationships?min_phi=0&limit=2000')['pairs']),('method',m,methods,get('/api/knowledge/methods')['relationships']['pairs'])]:
  expected={}
  for a,b in itertools.combinations(labels,2):
   na=sum(int(x[a]) for x in r);nb=sum(int(x[b]) for x in r);ab=sum(int(x[a])*int(x[b]) for x in r)
   if not ab:continue
   phi=(199*ab-na*nb)/math.sqrt(na*nb*(199-na)*(199-nb));expected[frozenset([a,b])]=(ab,phi,199*ab/(na*nb))
  assert len(ps)==len(expected)
  for p in ps:
   ab,phi,lift=expected[frozenset([p[kind+'_a'],p[kind+'_b']])];assert p['n_ab']==ab and abs(p['phi']-phi)<1e-12 and abs(p['lift']-lift)<1e-12
  if kind=='factor':assert sum(x['n_ab']>=2 for x in ps)==640
 sectors=get('/api/knowledge/sectors')['sectors']; assert len(sectors)==6 and sum(s['study_count'] for s in sectors)==199
 for sec in sectors:
  d=get('/api/knowledge/sector/'+sec['slug']); ks={s['key'] for s in d['review_studies']}; assert len(ks)==sec['study_count']
  for x in d['top_harmonized_factors']:assert x['n']==sum(int(r[x['name']]) for r in f if r['key'] in ks)
  for x in d['method_signals']:assert x['n']==sum(int(r[x['signal']]) for r in m if r['key'] in ks)

def test_study_evidence_flags_and_uncertainty():
 d=get('/api/knowledge/evidence-signals')['papers']; f={r['key']:r for r in rows('factor_incidence_matrix.csv')};m={r['key']:r for r in rows('study_method_map.csv')};c=get('/api/knowledge/core'); factors=[x['name'] for x in c['factors']];methods=[x['signal'] for x in c['methods']['methods']]
 assert {p['paper_key'] for p in d}==set(f)==set(m)
 for p in d:
  k=p['paper_key'];assert set(p['documented_factors'])=={l for l in factors if int(f[k][l])};assert set(p['documented_methods'])=={l for l in methods if int(m[k][l])};assert not set(p['documented_factors'])&set(p['insufficient_factor_evidence']);assert not set(p['documented_methods'])&set(p['insufficient_method_evidence'])
  assert len(p['checking_status'])==4
 assert sum(len(p['insufficient_factor_evidence']) for p in d)==377;assert sum(len(p['insufficient_method_evidence']) for p in d)==26
 checks=get('/api/knowledge/checks')['checks']; assert len(checks)==4 and sum(x['n'] for x in checks)==269 and sum(x['not_established'] for x in checks)==470 and sum(x['insufficient_evidence'] for x in checks)==57
 assert sum(x['n'] for x in c['methods']['methods'])==458
 assert sum(x['conditional_upper_n'] for x in c['methods']['methods'])==484
 assert 'drive.google.com' not in json.dumps(d)

def test_six_sector_recommendations_and_provider_prompt():
 reg={x['code']:x for x in get('/api/knowledge/core')['factors']}
 for sec in get('/api/knowledge/sectors')['sectors']:
  r=client.post('/api/recommend/factors',json={'question':'Find suitable sites for '+sec['name'],'sector':sec['slug']});assert r.status_code==200
  for x in r.json()['factors']:assert x['review_frequency']==reg[x['code']]['review_frequency'];assert x['sector_counts']==reg[x['code']]['sector_counts'];assert x['suggested_role']=='review with planner'
 async def mock_complete(provider,model,api_key,prompt,base_url):
  assert '1,447 documented study-factor incidences' in prompt and '458 documented method incidences' in prompt and '403 factor/method mappings' in prompt and '2,653' not in prompt
  return 'Mock only: prompt verified.'
 with patch('backend.app.complete',side_effect=mock_complete):
  r=client.post('/api/ai',json={'provider':'openai','model':'mock','task':'factors','question':'EV charging','context':{'sector':'ev_charging'}});assert r.status_code==200,r.text

def test_merced_reference_and_live_engine():
 d=get('/api/demo/merced'); assert d['reference_provenance']['run_hash']=='30d89fc26f1b3071';assert len(d['sites']['features'])==10
 sites=d['sites']['features'];assert sum(x['properties']['CNIM2']<0 for x in sites if x['properties']['state']=='initial')==1
 assert all(x['properties']['CNIM2'] is not None and x['properties']['CNIM2']>=0 for x in sites if x['properties']['state']=='revised')
 m={x['Metric']:float(x['Value']) for x in d['published_metrics']};assert m['Analysis cells']==1524 and m['Faulted demand-weighted mean distance, m']==1547.7 and m['Corrected demand-weighted mean distance, m']==1737.8
 assert client.get(d['publication_figure']).status_code==200
 if not GIS_AVAILABLE:pytest.skip('GIS unavailable')
 run=merced_pipeline();assert run['run_hash']==d['reference_provenance']['run_hash'];assert 'Historical GIS Cloud results are separate' in run['interpretation_boundary']
 # Compare all selected sites one-to-one; allow only projection roundoff (< 0.012 mm).
 for state,layer in [('initial','live_initial_sites'),('revised','live_revised_sites')]:
  expected=sorted(tuple(x['geometry']['coordinates']) for x in sites if x['properties']['state']==state)
  actual=sorted(tuple(x['geometry']['coordinates']) for x in run['layers'][layer]['features'])
  assert len(expected)==len(actual)==5
  for a,b in zip(expected,actual):
   assert a==pytest.approx(b,rel=0,abs=1e-10)
