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
 c=get('/api/knowledge/core'); fs=c['factors']; f=rows('factor_incidence_matrix.csv'); assert len(f)==196==len({r['key'] for r in f}); assert len(fs)==59
 assert sum(x['review_frequency'] for x in fs)==1424
 assert sum(x['conditional_upper_frequency'] for x in fs)==1797
 health=get('/api/health'); assert health['study_factor_incidences']==1424 and health['study_method_incidences']==452 and health['insufficient_factor_method_cells']==399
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
   phi=(196*ab-na*nb)/math.sqrt(na*nb*(196-na)*(196-nb));expected[frozenset([a,b])]=(ab,phi,196*ab/(na*nb))
  assert len(ps)==len(expected)
  for p in ps:
   ab,phi,lift=expected[frozenset([p[kind+'_a'],p[kind+'_b']])];assert p['n_ab']==ab and abs(p['phi']-phi)<1e-12 and abs(p['lift']-lift)<1e-12
  if kind=='factor':assert sum(x['n_ab']>=2 for x in ps)==631
 sectors=get('/api/knowledge/sectors')['sectors']; assert len(sectors)==6 and sum(s['study_count'] for s in sectors)==196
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
 assert sum(len(p['insufficient_factor_evidence']) for p in d)==373;assert sum(len(p['insufficient_method_evidence']) for p in d)==26
 checks=get('/api/knowledge/checks')['checks']; assert len(checks)==4 and sum(x['n'] for x in checks)==266 and sum(x['not_established'] for x in checks)==461 and sum(x['insufficient_evidence'] for x in checks)==57
 assert sum(x['n'] for x in c['methods']['methods'])==452
 assert sum(x['conditional_upper_n'] for x in c['methods']['methods'])==478
 assert 'drive.google.com' not in json.dumps(d)

def test_six_sector_recommendations_and_provider_prompt():
 reg={x['code']:x for x in get('/api/knowledge/core')['factors']}
 for sec in get('/api/knowledge/sectors')['sectors']:
  r=client.post('/api/recommend/factors',json={'question':'Find suitable sites for '+sec['name'],'sector':sec['slug']});assert r.status_code==200
  for x in r.json()['factors']:assert x['review_frequency']==reg[x['code']]['review_frequency'];assert x['sector_counts']==reg[x['code']]['sector_counts'];assert x['suggested_role']=='review with planner'
 async def mock_complete(provider,model,api_key,prompt,base_url):
  assert '1,424 documented study-factor incidences' in prompt and '452 documented method incidences' in prompt and '399 factor/method mappings' in prompt and '2,653' not in prompt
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
 run=merced_pipeline();assert 'Historical GIS Cloud results are separate' in run['interpretation_boundary']
 # The frozen publication reference and newly deterministic live variant are distinct.
 assert run['run_hash']!=d['reference_provenance']['run_hash']
 p=run['selection_provenance'];assert p['tie_policy']=='score-descending-cell-id-ascending-v1'
 assert p['initial_cell_ids']==[2119,2446,2128,2646,2694]
 assert p['revised_cell_ids']==[2381,2646,2056,2706,2441]
 assert [x['cell_ids'] for x in p['sensitivity']]==[[2381,2901,2504,2200,2056],[2381,2901,2646,2056,2504],[2381,2646,2056,2706,2441],[2381,2646,2056,2706,2441],[2646,2381,2056,2706,2441]]
 m=run['metrics'];assert (m['analysis_cell_count'],m['negative_cnim2_cells'])==(1524,77)
 assert m['selected_set_jaccard']==pytest.approx(1/9)
 assert m['live_initial']['mean_distance_m']==pytest.approx(1539.6295786434819,rel=0,abs=1e-7)
 assert m['live_revised']['mean_distance_m']==pytest.approx(1724.7085632909436,rel=0,abs=1e-7)
 assert m['live_initial']['p90_distance_m']==pytest.approx(2835.2209388889855,rel=0,abs=1e-7)
 assert m['live_revised']['p90_distance_m']==pytest.approx(3332.4956560293112,rel=0,abs=1e-7)
 assert m['live_initial']['infeasible_assigned_share_pct']==pytest.approx(24.916373673247218)
 assert m['live_revised']['infeasible_assigned_share_pct']==0
 assert [x['mean_distance_m'] for x in m['corrected_weight_sensitivity']]==pytest.approx([1514.9308585520787,1626.8838372941852,1724.7085632909436,1724.7085632909436,1724.7085632909436],rel=0,abs=1e-7)
 assert [x['p90_distance_m'] for x in m['corrected_weight_sensitivity']]==pytest.approx([2706.0681070892856,3234.8446193837,3332.4956560293112,3332.4956560293112,3332.4956560293112],rel=0,abs=1e-7)
 for layer,key in [('live_initial_sites','initial_cell_ids'),('live_revised_sites','revised_cell_ids')]:
  assert [f['properties']['cell_id'] for f in run['layers'][layer]['features']]==p[key]
 assert all(f['properties']['CNIM2']>=0 for f in run['layers']['live_revised_sites']['features'])

def test_explicit_tie_rule_is_independent_of_input_order():
 import geopandas as gpd
 from shapely.geometry import Point
 from backend.gis_engine import _select_spaced
 df=gpd.GeoDataFrame({'cell_id':[5,2,3,1,4],'score':[1,1,1,1,1]},geometry=[Point(x*1000,0) for x in [5,2,3,1,4]],crs=3310)
 for seed in range(5):
  assert list(_select_spaced(df.sample(frac=1,random_state=seed),'score',2,1500,tie_col='cell_id').cell_id)==[1,3]
