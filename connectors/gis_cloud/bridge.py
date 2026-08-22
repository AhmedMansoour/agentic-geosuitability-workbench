from __future__ import annotations
import os, httpx

class GISCloudBridge:
    """Optional bridge for deployments that expose GIS Cloud operations through an authenticated gateway.

    Version 1.0.0 does not invent or embed GIS Cloud credentials. Configure a bridge URL that accepts the typed
    workbench execution contract and returns a deterministic result record.
    """
    def __init__(self, base_url:str|None=None, token:str|None=None):
        self.base_url=(base_url or os.getenv('GIS_CLOUD_BRIDGE_URL') or '').rstrip('/')
        self.token=token or os.getenv('GIS_CLOUD_BRIDGE_TOKEN')
        if not self.base_url: raise RuntimeError('GIS_CLOUD_BRIDGE_URL is not configured.')
    async def execute(self, payload:dict):
        headers={'Authorization':f'Bearer {self.token}'} if self.token else {}
        async with httpx.AsyncClient(timeout=120) as c:
            r=await c.post(self.base_url+'/execute',json=payload,headers=headers)
            r.raise_for_status(); return r.json()
