FROM python:3.12-slim
WORKDIR /app
# Native runtime libraries needed by Linux geospatial wheels on slim Debian.
RUN apt-get update && apt-get install -y --no-install-recommends libexpat1 libgomp1 libstdc++6 libgcc-s1 libsqlite3-0 libzstd1 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt requirements-gis.txt requirements-deploy.lock ./
RUN pip install --no-cache-dir -r requirements-deploy.lock
RUN addgroup --system app && adduser --system --ingroup app app
COPY --chown=app:app . .
RUN mkdir -p /app/runtime/projects && chown -R app:app /app/runtime
USER app
# Fail the build rather than silently starting without GIS support.
RUN python -c "import geopandas, numpy, pandas, pyogrio, pyproj, shapely, rasterio; from backend.gis_engine import GIS_AVAILABLE; from backend.raster_engine import RASTER_AVAILABLE; assert GIS_AVAILABLE and RASTER_AVAILABLE"
EXPOSE 8765
CMD ["sh","-c","uvicorn backend.app:app --host 0.0.0.0 --port ${PORT:-8765} --proxy-headers --forwarded-allow-ips=${FORWARDED_ALLOW_IPS:-127.0.0.1}"]
