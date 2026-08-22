from __future__ import annotations
from pathlib import Path
from typing import Any
import datetime as dt, hashlib, json, math, uuid

from .gis_engine import GISExecutionError, GIS_AVAILABLE, _require_gis, _minmax, _select_spaced, _to_geojson, _lineage, _stable_hash, _file_hash
from .bindings import validate_bindings

if GIS_AVAILABLE:
    import geopandas as gpd
    import numpy as np
    import pandas as pd
    from shapely.geometry import box, shape
    from shapely.ops import transform as shp_transform
    import pyproj
else:
    gpd=np=pd=box=shape=shp_transform=pyproj=None

try:
    import rasterio
    from rasterio.transform import rowcol
    from rasterio.warp import transform as rio_transform
    RASTER_AVAILABLE=True
except Exception:
    rasterio=None; rowcol=None; rio_transform=None; RASTER_AVAILABLE=False

ROOT=Path(__file__).resolve().parents[1]


def _load_vector(stored_path:str, layer:str|None=None):
    p=(ROOT/stored_path).resolve()
    if not p.exists(): raise GISExecutionError(f'Bound dataset is missing: {stored_path}')
    try:
        return gpd.read_file(p,layer=layer) if layer else gpd.read_file(p)
    except Exception as e:
        raise GISExecutionError(f'Could not read vector binding {p.name}: {e}')


def _aoi_from_context(area:dict[str,Any]):
    gj=(area or {}).get('geojson')
    if not gj: raise GISExecutionError('The study-area geometry is not stored in the project state. Re-run place search or upload an AOI polygon.')
    try: geom=shape(gj)
    except Exception as e: raise GISExecutionError(f'Invalid AOI geometry: {e}')
    aoi=gpd.GeoDataFrame({'aoi':[1]},geometry=[geom],crs=4326)
    try: crs=aoi.estimate_utm_crs()
    except Exception: crs=None
    if crs is None: crs='EPSG:3857'
    return aoi.to_crs(crs),crs


def _adaptive_grid(aoi, requested_m:float|None, target_cells:int=12000):
    area=float(aoi.geometry.area.sum())
    if requested_m and requested_m>0: size=float(requested_m)
    else:
        size=max(100.0,math.sqrt(max(area,1.0)/target_cells))
        # readable increments
        if size<1000: size=math.ceil(size/50)*50
        else: size=math.ceil(size/250)*250
    minx,miny,maxx,maxy=aoi.total_bounds
    est=int(max(1,math.ceil((maxx-minx)/size))*max(1,math.ceil((maxy-miny)/size)))
    if est>60000:
        size*=math.sqrt(est/40000)
        size=math.ceil(size/100)*100
    xs=np.arange(minx,maxx,size); ys=np.arange(miny,maxy,size)
    polys=[box(x,y,min(x+size,maxx),min(y+size,maxy)) for x in xs for y in ys]
    grid=gpd.GeoDataFrame({'cell_id':range(len(polys))},geometry=polys,crs=aoi.crs)
    grid=gpd.overlay(grid,aoi[['geometry']],how='intersection',keep_geom_type=True)
    grid=grid[~grid.geometry.is_empty].copy().reset_index(drop=True)
    grid['cell_id']=range(len(grid)); return grid,size


def _nearest_distance(points, features):
    if features.crs!=points.crs: features=features.to_crs(points.crs)
    features=features[~features.geometry.is_empty & features.geometry.notna()].copy()
    if features.empty: raise GISExecutionError('Distance binding has no usable features.')
    try:
        near=gpd.sjoin_nearest(points[['cell_id','geometry']],features[['geometry']],how='left',distance_col='_dist')
        return near.groupby('cell_id')['_dist'].min().reindex(points.cell_id).to_numpy()
    except Exception:
        union=features.geometry.union_all()
        return points.geometry.distance(union).to_numpy()


def _spatial_field(points, src, field:str):
    if src.crs!=points.crs: src=src.to_crs(points.crs)
    if field not in src.columns: raise GISExecutionError(f'Bound field not found: {field}')
    if src.geometry.geom_type.isin(['Polygon','MultiPolygon']).any():
        j=gpd.sjoin(points[['cell_id','geometry']],src[[field,'geometry']],how='left',predicate='within')
        vals=j.groupby('cell_id')[field].first().reindex(points.cell_id)
    else:
        try:
            j=gpd.sjoin_nearest(points[['cell_id','geometry']],src[[field,'geometry']],how='left')
            vals=j.groupby('cell_id')[field].first().reindex(points.cell_id)
        except Exception as e: raise GISExecutionError(f'Could not associate field {field}: {e}')
    return pd.to_numeric(vals,errors='coerce').to_numpy()


def _spatial_categorical(points, src, field:str):
    if src.crs!=points.crs: src=src.to_crs(points.crs)
    if field not in src.columns: raise GISExecutionError(f'Bound categorical field not found: {field}')
    j=gpd.sjoin(points[['cell_id','geometry']],src[[field,'geometry']],how='left',predicate='within')
    vals=j.groupby('cell_id')[field].first().reindex(points.cell_id)
    return vals.astype('string').to_numpy()


def _sample_raster(points,binding,derive_slope=False):
    if not RASTER_AVAILABLE: raise GISExecutionError('Rasterio is required for raster bindings. Install requirements-gis.txt.')
    p=(ROOT/binding['stored_path']).resolve()
    if not p.exists(): raise GISExecutionError(f'Bound raster is missing: {binding["stored_path"]}')
    with rasterio.open(p) as src:
        if src.crs is None: raise GISExecutionError(f'Raster has no CRS: {p.name}')
        pts=points.to_crs(src.crs)
        coords=[(g.x,g.y) for g in pts.geometry]
        if not derive_slope:
            arr=np.array([v[0] for v in src.sample(coords)],dtype=float)
            if src.nodata is not None: arr[arr==src.nodata]=np.nan
            return arr
        dem=src.read(1,masked=True).astype('float64').filled(np.nan)
        rx,ry=abs(float(src.transform.a)),abs(float(src.transform.e))
        gy,gx=np.gradient(dem,ry,rx)
        slope=np.degrees(np.arctan(np.sqrt(gx*gx+gy*gy)))
        out=[]
        for x,y in coords:
            r,c=rowcol(src.transform,x,y)
            out.append(float(slope[r,c]) if 0<=r<slope.shape[0] and 0<=c<slope.shape[1] else np.nan)
        return np.array(out,dtype=float)


def _apply_constraint(eligible,points,binding):
    op=binding.get('operation')
    if op=='field_threshold':
        src=_load_vector(binding['stored_path'],binding.get('layer'))
        vals=_spatial_field(points,src,binding['field']); threshold=float(binding['value']); cmp=binding.get('operator','>=')
        funcs={'>=':lambda x:x>=threshold,'>':lambda x:x>threshold,'<=':lambda x:x<=threshold,'<':lambda x:x<threshold,'==':lambda x:x==threshold,'!=':lambda x:x!=threshold}
        if cmp not in funcs: raise GISExecutionError(f'Unsupported constraint operator: {cmp}')
        return eligible & np.isfinite(vals) & funcs[cmp](vals),vals
    if op in {'vector_exclusion','vector_inclusion'}:
        src=_load_vector(binding['stored_path'],binding.get('layer'))
        if src.crs!=points.crs: src=src.to_crs(points.crs)
        buffer_m=float(binding.get('buffer_m') or 0)
        geom=src.geometry.union_all()
        if buffer_m: geom=geom.buffer(buffer_m)
        hit=points.geometry.intersects(geom).to_numpy()
        return eligible & (~hit if op=='vector_exclusion' else hit),hit.astype(float)
    if op=='raster_threshold':
        vals=_sample_raster(points,binding,False); threshold=float(binding['value']); cmp=binding.get('operator','>=')
        funcs={'>=':lambda x:x>=threshold,'>':lambda x:x>threshold,'<=':lambda x:x<=threshold,'<':lambda x:x<threshold}
        if cmp not in funcs: raise GISExecutionError(f'Unsupported raster constraint operator: {cmp}')
        return eligible & np.isfinite(vals) & funcs[cmp](vals),vals
    raise GISExecutionError(f'Unsupported constraint binding operation: {op}')


def generic_pipeline(context:dict[str,Any],output_dir:str|Path|None=None) -> dict[str,Any]:
    _require_gis(); t0=dt.datetime.now(dt.timezone.utc)
    factors=context.get('factors') or []; constraints=context.get('constraints') or []; bindings=context.get('bindings') or []
    val=validate_bindings(factors,constraints,bindings)
    if not val['ready']: raise GISExecutionError('Binding validation failed: '+'; '.join(val['unresolved']))
    aoi,work_crs=_aoi_from_context(context.get('area') or {})
    settings=(context.get('extra') or {}).get('execution_settings') or {}
    grid,grid_size=_adaptive_grid(aoi,settings.get('grid_size_m'))
    cent=gpd.GeoDataFrame({'cell_id':grid.cell_id},geometry=grid.geometry.centroid,crs=grid.crs)
    lineage=[_lineage('aoi','Resolve study area',{'working_crs':str(work_crs),'aoi_area_km2':round(float(aoi.geometry.area.sum()/1e6),3)},inputs={'source':(context.get('area') or {}).get('source')})]
    lineage.append(_lineage('grid','Construct adaptive analysis grid',{'analysis_cells':len(grid),'grid_size_m':grid_size},parameters={'requested_grid_size_m':settings.get('grid_size_m'),'target_cells':12000}))
    accepted=[b for b in bindings if b.get('accepted')]
    by_code={b.get('target_code'):b for b in accepted if b.get('target_type')=='factor'}
    rawcols=[]; stdcols=[]
    for f in factors:
        if f.get('role')!='criterion': continue
        b=by_code[f.get('code')]; op=b.get('operation')
        raw=f"raw_{f.get('code','F').replace('-','_')}"; std=f"std_{f.get('code','F').replace('-','_')}"
        if op=='vector_field': vals=_spatial_field(cent,_load_vector(b['stored_path'],b.get('layer')),b['field'])
        elif op=='distance_to_vector': vals=_nearest_distance(cent,_load_vector(b['stored_path'],b.get('layer')))
        elif op=='categorical_mapping':
            cats=_spatial_categorical(cent,_load_vector(b['stored_path'],b.get('layer')),b['field']); mapping=b.get('category_scores') or {}
            vals=np.array([float(mapping.get(str(x),np.nan)) for x in cats],dtype=float)
        elif op=='raster_value': vals=_sample_raster(cent,b,False)
        elif op=='derived_slope': vals=_sample_raster(cent,b,True)
        else: raise GISExecutionError(f'Unsupported criterion binding operation: {op}')
        grid[raw]=vals
        s=pd.Series(vals,index=grid.index,dtype='float64'); good=np.isfinite(s)
        if not good.any(): raise GISExecutionError(f'Criterion {f.get("name")} produced no usable values inside the AOI.')
        temp=s.copy(); temp[~good]=np.nan
        z=_minmax(temp.dropna())
        out=pd.Series(np.nan,index=grid.index,dtype='float64'); out.loc[z.index]=z
        if b.get('direction')=='cost': out=1.0-out
        grid[std]=out
        rawcols.append(raw); stdcols.append((std,float(f.get('weight') or 0),f.get('name')))
        lineage.append(_lineage(f"factor_{f.get('code')}",'Operationalize comparative criterion',{'valid_cells':int(np.isfinite(vals).sum()),'output_field':std},parameters={'factor':f.get('name'),'binding_operation':op,'dataset':b.get('dataset'),'field':b.get('field'),'direction':b.get('direction'),'weight':f.get('weight')}))
    weights=np.array([w for _,w,_ in stdcols],dtype=float)
    if weights.sum()<=0: raise GISExecutionError('Comparative weights are unset. Accept a legitimate weighting basis before execution.')
    weights=weights/weights.sum()
    score=np.zeros(len(grid),dtype=float); valid=np.ones(len(grid),dtype=bool)
    for (col,_,_),w in zip(stdcols,weights):
        a=grid[col].to_numpy(dtype=float); valid &= np.isfinite(a); score += np.nan_to_num(a,nan=0.0)*float(w)
    score[~valid]=np.nan; grid['suitability']=score
    lineage.append(_lineage('aggregate','Weighted comparative aggregation',{'criteria_count':len(stdcols),'valid_cells':int(np.isfinite(score).sum())},parameters={'weights':{name:float(w) for (_,_,name),w in zip(stdcols,weights)}}))
    eligible=np.isfinite(score)
    cvals={}; by_c={str(b.get('target_name','')).strip().lower():b for b in accepted if b.get('target_type')=='constraint'}
    for c in constraints:
        b=by_c[c.get('name','').strip().lower()]
        eligible,vals=_apply_constraint(eligible,cent,b); cvals[c.get('name')]=int(eligible.sum())
        lineage.append(_lineage('constraint_'+str(len(cvals)),'Enforce mandatory constraint',{'eligible_cells_remaining':int(eligible.sum())},parameters={'constraint':c.get('name'),'rule':c.get('rule'),'binding_operation':b.get('operation'),'dataset':b.get('dataset'),'field':b.get('field'),'operator':b.get('operator'),'value':b.get('value')}))
    grid['eligible']=eligible
    candidates=cent.copy(); candidates['suitability']=grid['suitability'].values; candidates['eligible']=eligible
    candidates=candidates[candidates.eligible & np.isfinite(candidates.suitability)].copy()
    n=int(settings.get('candidate_count') or 5); min_sep=float(settings.get('min_separation_m') or max(grid_size*2,1000))
    selected=_select_spaced(candidates,'suitability',n,min_sep)
    selected['site_id']=[f'C{i+1}' for i in range(len(selected))]
    lineage.append(_lineage('select','Candidate extraction and spaced selection',{'selected_count':len(selected),'eligible_candidate_cells':len(candidates)},parameters={'candidate_count':n,'min_separation_m':min_sep,'ranking':'descending suitability'}))
    elapsed=(dt.datetime.now(dt.timezone.utc)-t0).total_seconds(); artifacts=[]
    cols=['cell_id','suitability','eligible','geometry']+rawcols+[x[0] for x in stdcols]
    if output_dir is not None:
        outdir=Path(output_dir); outdir.mkdir(parents=True,exist_ok=True)
        stub='generic_'+uuid.uuid4().hex[:8]; gpkg=outdir/f'{stub}.gpkg'
        grid[cols].to_file(gpkg,layer='analysis_grid',driver='GPKG'); selected.to_file(gpkg,layer='selected_sites',driver='GPKG')
        artifacts.append({'type':'GeoPackage','filename':gpkg.name,'sha256':_file_hash(gpkg)})
    result={
        'run_id':'run_'+uuid.uuid4().hex[:10],'engine':'local_geopandas','profile':'generic_bound','status':'completed','started_at':t0.isoformat(),'elapsed_seconds':elapsed,
        'lineage':lineage,
        'metrics':{'analysis_cell_count':len(grid),'eligible_cell_count':int(eligible.sum()),'criteria_count':len(stdcols),'constraint_count':len(constraints),'selected_count':len(selected),'grid_size_m':grid_size},
        'layers':{'suitability_grid':_to_geojson(grid[['cell_id','suitability','eligible','geometry']],max_features=20000),'selected_sites':_to_geojson(selected[['site_id','suitability','geometry']])},
        'artifacts':artifacts,
        'interpretation_boundary':'This result is computed from the planner-accepted data bindings, decision roles, thresholds, weights, and deterministic GIS operations. It is a decision-support output, not automatic planning approval.'
    }
    result['run_hash']=_stable_hash({'profile':result['profile'],'lineage':lineage,'metrics':result['metrics']})
    if output_dir is not None:
        record=Path(output_dir)/f"{result['run_id']}_record.json"; record.write_text(json.dumps({k:v for k,v in result.items() if k!='layers'},indent=2,ensure_ascii=False),encoding='utf-8'); artifacts.append({'type':'Execution record','filename':record.name,'sha256':_file_hash(record)})
    return result
