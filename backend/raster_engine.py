from __future__ import annotations
from pathlib import Path
from typing import Any
import math

try:
    import rasterio
    from rasterio.warp import calculate_default_transform, reproject, Resampling
    import numpy as np
    RASTER_AVAILABLE=True
except Exception:
    rasterio=None; np=None; RASTER_AVAILABLE=False

class RasterExecutionError(RuntimeError): pass

def _need():
    if not RASTER_AVAILABLE: raise RasterExecutionError('Rasterio is not installed. Run pip install -r requirements-gis.txt')

def inspect_raster(path:str|Path)->dict[str,Any]:
    _need(); path=Path(path)
    with rasterio.open(path) as src:
        return {'type':'raster','width':src.width,'height':src.height,'count':src.count,'crs':str(src.crs) if src.crs else None,'bounds':[float(src.bounds.left),float(src.bounds.bottom),float(src.bounds.right),float(src.bounds.top)],'dtype':list(src.dtypes),'nodata':src.nodata,'resolution':[float(src.res[0]),float(src.res[1])]} 

def minmax_array(arr, nodata=None):
    x=arr.astype('float64',copy=True); mask=~np.isfinite(x)
    if nodata is not None: mask |= (x==nodata)
    valid=x[~mask]
    if valid.size==0: return np.full_like(x,np.nan,dtype='float64')
    mn,mx=float(valid.min()),float(valid.max()); out=np.full_like(x,np.nan,dtype='float64')
    out[~mask]=0.0 if abs(mx-mn)<1e-12 else (x[~mask]-mn)/(mx-mn)
    return out

def weighted_overlay(arrays:list,weights:list[float]):
    _need()
    if len(arrays)!=len(weights) or not arrays: raise RasterExecutionError('Arrays and weights must be non-empty and equal length.')
    shape=arrays[0].shape
    if any(a.shape!=shape for a in arrays): raise RasterExecutionError('All raster arrays must be aligned before weighted overlay.')
    out=np.zeros(shape,dtype='float64'); valid=np.ones(shape,dtype=bool)
    for a,w in zip(arrays,weights): valid &= np.isfinite(a); out += np.nan_to_num(a,nan=0.0)*float(w)
    out[~valid]=np.nan; return out
