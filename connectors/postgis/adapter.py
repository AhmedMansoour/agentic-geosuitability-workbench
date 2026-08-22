from __future__ import annotations
import os

class PostGISAdapter:
    def __init__(self, url:str|None=None):
        self.url=url or os.getenv('POSTGIS_URL')
        if not self.url: raise RuntimeError('POSTGIS_URL is not configured.')
    def read(self, sql:str, geom_col='geometry'):
        import geopandas as gpd
        from sqlalchemy import create_engine
        return gpd.read_postgis(sql, create_engine(self.url), geom_col=geom_col)
    def write(self, gdf, table:str, schema='public', if_exists='fail'):
        from sqlalchemy import create_engine
        gdf.to_postgis(table,create_engine(self.url),schema=schema,if_exists=if_exists,index=False)
