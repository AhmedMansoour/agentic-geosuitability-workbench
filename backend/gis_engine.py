from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
import math, json, datetime as dt, uuid, hashlib

try:
    import geopandas as gpd
    import numpy as np
    import pandas as pd
    from shapely.geometry import box
    GIS_AVAILABLE = True
except Exception:
    gpd = None; np = None; pd = None; box = None
    GIS_AVAILABLE = False

ROOT = Path(__file__).resolve().parents[1]

class GISExecutionError(RuntimeError):
    pass


def _require_gis():
    if not GIS_AVAILABLE:
        raise GISExecutionError('Optional GIS stack is not installed. Run: pip install -r requirements-gis.txt')


def _to_geojson(gdf, max_features: int | None = None) -> dict[str, Any]:
    if max_features is not None and len(gdf) > max_features:
        gdf = gdf.head(max_features)
    if gdf.crs is not None and str(gdf.crs).upper() != 'EPSG:4326':
        gdf = gdf.to_crs(4326)
    return json.loads(gdf.to_json(drop_id=True))


def _minmax(series):
    mn = float(series.min()); mx = float(series.max())
    if not math.isfinite(mn) or not math.isfinite(mx) or abs(mx-mn) < 1e-12:
        return series * 0.0
    return (series - mn) / (mx - mn)


def _weighted_percentile(values, weights, q: float) -> float:
    values = np.asarray(values, dtype=float); weights = np.asarray(weights, dtype=float)
    good = np.isfinite(values) & np.isfinite(weights) & (weights >= 0)
    values, weights = values[good], weights[good]
    if len(values) == 0 or weights.sum() <= 0:
        return float('nan')
    order = np.argsort(values); values = values[order]; weights = weights[order]
    cum = np.cumsum(weights) / weights.sum()
    return float(values[min(np.searchsorted(cum, q, side='left'), len(values)-1)])


def _stable_hash(obj: Any) -> str:
    raw=json.dumps(obj,sort_keys=True,separators=(',',':'),default=str).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()[:16]

def _file_hash(path: Path) -> str:
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):
            h.update(chunk)
    return h.hexdigest()

def _lineage(id: str, function: str, outputs: dict[str,Any], parameters: dict[str,Any]|None=None, inputs: dict[str,Any]|None=None, status: str='completed') -> dict[str,Any]:
    rec={'id':id,'function':function,'status':status,'parameters':parameters or {},'inputs':inputs or {},'outputs':outputs}
    rec['operation_hash']=_stable_hash({k:rec[k] for k in ['id','function','parameters','inputs','outputs']})
    return rec

def _select_spaced(df, score_col: str, n: int, min_distance_m: float, tie_col: str | None = None):
    # Explicit Merced tie ordering; the general engine retains its existing policy.
    if tie_col is not None:
        if df[tie_col].isna().any() or not df[tie_col].is_unique:
            raise GISExecutionError('Deterministic tie-break requires a unique non-null cell identifier.')
        x = df.sort_values([score_col, tie_col], ascending=[False, True])
    else:
        x = df.sort_values(score_col, ascending=False)
    chosen = []
    for _, row in x.iterrows():
        if all(row.geometry.distance(prev.geometry) >= min_distance_m for prev in chosen):
            chosen.append(row)
            if len(chosen) >= n:
                break
    if len(chosen) < n:
        raise GISExecutionError(f'Only {len(chosen)} spatially separated candidates could be selected; {n} requested.')
    return gpd.GeoDataFrame(chosen, geometry='geometry', crs=df.crs).reset_index(drop=True)


def inspect_vector(path: str | Path) -> dict[str, Any]:
    _require_gis()
    path = Path(path)
    layers = []
    try:
        if path.suffix.lower() == '.gpkg':
            import pyogrio
            layer_names = list(pyogrio.list_layers(path)[:,0])
        else:
            layer_names = [None]
    except Exception:
        layer_names = [None]
    for layer in layer_names:
        g = gpd.read_file(path, layer=layer) if layer else gpd.read_file(path)
        layers.append({
            'layer': layer or path.stem,
            'feature_count': int(len(g)),
            'crs': str(g.crs) if g.crs else None,
            'geometry_types': sorted(set(map(str, g.geometry.geom_type.dropna().unique()))),
            'fields': [c for c in g.columns if c != g.geometry.name],
            'bounds': [float(x) for x in g.total_bounds] if len(g) else None,
        })
    return {'type':'vector','path':str(path),'layers':layers}


def merced_pipeline(mode: str = 'both', grid_size: float = 250.0, min_separation_m: float = 1200.0, output_dir: str|Path|None=None) -> dict[str, Any]:
    """Execute a transparent deterministic reproduction-oriented Merced pipeline.

    This executes directly from bundled public spatial inputs. It is distinct from the
    Pass 12 verified local reference and the separately retained historical outputs.
    """
    _require_gis()
    t0 = dt.datetime.now(dt.timezone.utc)
    data = ROOT/'data'/'merced'
    sb = gpd.read_file(data/'sb1000.geojson').to_crs(3310)
    edge = gpd.read_file(data/'edge.geojson').to_crs(3310)
    lineage = []
    lineage.append(_lineage('load','Load public spatial inputs',{'sb1000_features':len(sb),'edge_zones':len(edge)},inputs={'sb1000_sha256':_file_hash(data/'sb1000.geojson'),'edge_sha256':_file_hash(data/'edge.geojson')}))

    # Create a reproducible 250 m grid anchored to projected 250 m coordinates.
    minx,miny,maxx,maxy = sb.total_bounds
    x0 = math.floor(minx/grid_size)*grid_size
    y0 = math.floor(miny/grid_size)*grid_size
    xs = np.arange(x0, math.ceil(maxx/grid_size)*grid_size, grid_size)
    ys = np.arange(y0, math.ceil(maxy/grid_size)*grid_size, grid_size)
    cells = gpd.GeoDataFrame({'geometry':[box(x,y,x+grid_size,y+grid_size) for x in xs for y in ys]}, crs=3310)
    centers = gpd.GeoDataFrame({'cell_id':range(len(cells)), 'geometry':cells.geometry.centroid}, crs=3310)
    centers = gpd.sjoin(centers, sb[['ev_no_2mi','ev_no_walk','geometry']], how='inner', predicate='within').drop(columns=['index_right'])
    centers = gpd.sjoin(centers, edge[['TAZ_Zone','CNIM2','geometry']], how='left', predicate='within').drop(columns=['index_right'])
    before_drop = len(centers)
    centers = centers.dropna(subset=['ev_no_2mi','ev_no_walk','CNIM2']).copy()
    lineage.append(_lineage('grid','250 m grid and spatial association',{'analysis_cells':len(centers),'centers_before_required_field_filter':before_drop,'crs':'EPSG:3310','grid_size_m':grid_size},parameters={'grid_size_m':grid_size,'anchor':'projected multiples of grid size','association':'cell center within source polygon'}))

    for c in ['ev_no_2mi','ev_no_walk','CNIM2']:
        centers[c+'_std'] = _minmax(centers[c].astype(float))
    lineage.append(_lineage('standardize','Min-max standardization',{'criteria':['ev_no_2mi','ev_no_walk','CNIM2']},parameters={'formula':'(x-min)/(max-min)'}))

    centers['score_initial'] = 0.55*centers['ev_no_2mi_std'] + 0.25*centers['ev_no_walk_std'] + 0.20*centers['CNIM2_std']
    initial = _select_spaced(centers, 'score_initial', 5, min_separation_m, tie_col='cell_id')
    initial['site_id'] = [f'L-F{i+1}' for i in range(len(initial))]
    initial['state'] = 'live_initial'
    initial['screening_eligible'] = initial['CNIM2'] >= 0
    lineage.append(_lineage('initial_select','Faulted compensatory ranking and spaced selection',{'selected':5,'negative_cnim2_selected':int((initial.CNIM2<0).sum())},parameters={'weights':{'D1':0.55,'D2':0.25,'G1':0.20},'G1_role':'comparative criterion','min_separation_m':min_separation_m,'tie_policy':'score-descending-cell-id-ascending-v1'}))

    feasible = centers[centers.CNIM2 >= 0].copy()
    feasible['score_revised'] = 0.70*feasible['ev_no_2mi_std'] + 0.30*feasible['ev_no_walk_std']
    revised = _select_spaced(feasible, 'score_revised', 5, min_separation_m, tie_col='cell_id')
    revised['site_id'] = [f'L-C{i+1}' for i in range(len(revised))]
    revised['state'] = 'live_revised'
    revised['screening_eligible'] = True
    lineage.append(_lineage('revision','Eligibility correction and selective re-execution',{'eligibility_rule':'CNIM2 >= 0','selected':5,'negative_cnim2_selected':0,'weights':{'D1':0.70,'D2':0.30}},parameters={'changed_state':'G1 role','from':'comparative criterion','to':'mandatory constraint','tie_policy':'score-descending-cell-id-ascending-v1'}))

    demand = sb.copy(); demand.geometry = demand.geometry.centroid
    weights = demand['ev_no_2mi'].astype(float).to_numpy()

    def allocation_metrics(sites):
        geom = list(sites.geometry)
        dist = np.array([[p.distance(s) for s in geom] for p in demand.geometry], dtype=float)
        arg = dist.argmin(axis=1); mind = dist.min(axis=1)
        assigned = np.bincount(arg, weights=weights, minlength=len(sites))
        mean = float(np.average(mind, weights=weights))
        p90 = _weighted_percentile(mind, weights, .90)
        infeasible_idx = np.where(sites['CNIM2'].astype(float).to_numpy() < 0)[0]
        bad = float(assigned[infeasible_idx].sum()) if len(infeasible_idx) else 0.0
        total = float(weights.sum())
        return {'mean_distance_m':mean,'p90_distance_m':p90,'demand_by_site':[float(x) for x in assigned],'infeasible_assigned_demand':bad,'infeasible_assigned_share_pct':100*bad/total if total else 0.0}

    mi = allocation_metrics(initial); mr = allocation_metrics(revised)
    A={(round(p.x,3),round(p.y,3)) for p in initial.geometry}; B={(round(p.x,3),round(p.y,3)) for p in revised.geometry}
    jaccard = len(A&B)/len(A|B) if (A|B) else 1.0
    metrics = {
        'live_initial': mi,
        'live_revised': mr,
        'selected_set_jaccard': float(jaccard),
        'analysis_cell_count': int(len(centers)),
        'negative_cnim2_cells': int((centers.CNIM2<0).sum()),
    }
    lineage.append(_lineage('allocation','Nearest-site demand allocation and accessibility metrics',metrics,parameters={'demand_weight':'ev_no_2mi','distance':'Euclidean centroid-to-site'}))
    lineage.append(_lineage('check','Grid-screening compliance check',{'initial_pass':bool((initial.CNIM2>=0).all()),'revised_pass':bool((revised.CNIM2>=0).all())},parameters={'rule':'CNIM2 >= 0 for every selected site'}))

    # Lightweight corrected-weight sensitivity around the fixed 0.70/0.30 setting.
    sensitivity=[]
    selection_sensitivity=[]
    base_coords={(round(p.x,3),round(p.y,3)) for p in revised.geometry}
    for w1 in [0.50,0.60,0.70,0.80,0.90]:
        w2=1.0-w1
        tmp=feasible.copy(); tmp['score_sens']=w1*tmp['ev_no_2mi_std']+w2*tmp['ev_no_walk_std']
        ss=_select_spaced(tmp,'score_sens',5,min_separation_m, tie_col='cell_id')
        coords={(round(p.x,3),round(p.y,3)) for p in ss.geometry}
        jac=len(coords & base_coords)/len(coords | base_coords) if (coords|base_coords) else 1.0
        mm=allocation_metrics(ss)
        selection_sensitivity.append({'D1_weight':w1,'cell_ids':[int(x) for x in ss.cell_id]})
        sensitivity.append({'D1_weight':w1,'D2_weight':w2,'jaccard_vs_0_70_0_30':float(jac),'mean_distance_m':mm['mean_distance_m'],'p90_distance_m':mm['p90_distance_m']})
    metrics['corrected_weight_sensitivity']=sensitivity
    lineage.append(_lineage('sensitivity','Corrected-weight sensitivity scenarios',{'scenarios':sensitivity},parameters={'D1_weights':[0.50,0.60,0.70,0.80,0.90],'D2_weight':'1-D1','purpose':'illustrative robustness check, not stakeholder calibration','tie_policy':'score-descending-cell-id-ascending-v1'}))

    # Keep only useful properties and turn live selected sites into WGS84 GeoJSON.
    cols_i=['cell_id','site_id','state','TAZ_Zone','CNIM2','ev_no_2mi','ev_no_walk','score_initial','screening_eligible','geometry']
    cols_r=['cell_id','site_id','state','TAZ_Zone','CNIM2','ev_no_2mi','ev_no_walk','score_revised','screening_eligible','geometry']
    elapsed=(dt.datetime.now(dt.timezone.utc)-t0).total_seconds()
    output_artifacts=[]
    if output_dir is not None:
        outdir=Path(output_dir); outdir.mkdir(parents=True,exist_ok=True)
        run_stub='merced_live_'+uuid.uuid4().hex[:8]
        gpkg=outdir/f'{run_stub}.gpkg'
        initial[cols_i].to_file(gpkg,layer='live_initial_sites',driver='GPKG')
        revised[cols_r].to_file(gpkg,layer='live_revised_sites',driver='GPKG')
        output_artifacts.append({'type':'GeoPackage','filename':gpkg.name,'sha256':_file_hash(gpkg)})
    result={
        'run_id':'run_'+uuid.uuid4().hex[:10],
        'engine':'local_geopandas',
        'profile':'merced_ev',
        'status':'completed',
        'started_at':t0.isoformat(),
        'elapsed_seconds':elapsed,
        'lineage':lineage,
        'metrics':metrics,
        'layers':{
            'live_initial_sites':_to_geojson(initial[cols_i]),
            'live_revised_sites':_to_geojson(revised[cols_r]),
        },
        'artifacts':output_artifacts,
        'selection_provenance':{'tie_policy':'score-descending-cell-id-ascending-v1','initial_cell_ids':[int(x) for x in initial.cell_id],'revised_cell_ids':[int(x) for x in revised.cell_id],'sensitivity':selection_sensitivity},
        'interpretation_boundary':'Live execution from bundled inputs, compared with the Pass 12 verified local reference. Historical GIS Cloud results are separate. This live variant explicitly breaks equal-score ties by ascending grid cell ID; its sites and metrics may differ from the frozen reference. Screening is not grid approval.',
    }
    result['run_hash']=_stable_hash({'engine':result['engine'],'profile':result['profile'],'lineage':result['lineage'],'metrics':result['metrics'],'selection_provenance':result['selection_provenance']})
    if output_dir is not None:
        record=Path(output_dir)/f"{result['run_id']}_record.json"
        record.write_text(json.dumps({k:v for k,v in result.items() if k!='layers'},indent=2,ensure_ascii=False),encoding='utf-8')
        result['artifacts'].append({'type':'Execution record','filename':record.name,'sha256':_file_hash(record)})
    return result


@dataclass
class OperationSpec:
    id: str
    function: str
    parameters: dict[str, Any]


class LocalVectorEngine:
    """Small typed vector-operation registry for project-specific workflows.

    It intentionally rejects underspecified operations instead of asking an LLM to invent data bindings.
    """
    def __init__(self):
        _require_gis()
        self.registry: dict[str, Callable[..., Any]] = {
            'reproject': self.reproject,
            'buffer': self.buffer,
            'clip': self.clip,
            'spatial_join': self.spatial_join,
            'standardize_minmax': self.standardize_minmax,
            'constraint_filter': self.constraint_filter,
            'weighted_sum': self.weighted_sum,
        }

    def reproject(self, gdf, crs: str|int): return gdf.to_crs(crs)
    def buffer(self, gdf, distance: float):
        out=gdf.copy(); out.geometry=out.geometry.buffer(float(distance)); return out
    def clip(self, gdf, mask): return gpd.clip(gdf, mask)
    def spatial_join(self, left, right, how='left', predicate='intersects'):
        return gpd.sjoin(left,right,how=how,predicate=predicate)
    def standardize_minmax(self, gdf, field: str, output_field: str|None=None):
        if field not in gdf.columns: raise GISExecutionError(f'Missing field: {field}')
        out=gdf.copy(); out[output_field or f'{field}_std']=_minmax(out[field].astype(float)); return out
    def constraint_filter(self, gdf, field: str, operator: str, value: float):
        if field not in gdf.columns: raise GISExecutionError(f'Missing field: {field}')
        ops={'>=':lambda s:s>=value,'>':lambda s:s>value,'<=':lambda s:s<=value,'<':lambda s:s<value,'==':lambda s:s==value,'!=':lambda s:s!=value}
        if operator not in ops: raise GISExecutionError(f'Unsupported constraint operator: {operator}')
        return gdf[ops[operator](gdf[field])].copy()
    def weighted_sum(self, gdf, terms: list[dict[str,Any]], output_field='suitability'):
        out=gdf.copy(); total=0.0
        for term in terms:
            field=term['field']; weight=float(term['weight'])
            if field not in out.columns: raise GISExecutionError(f'Missing weighted-sum field: {field}')
            total = total + out[field].astype(float)*weight
        out[output_field]=total; return out
