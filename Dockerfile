FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt requirements-gis.txt requirements-deploy.lock ./
RUN pip install --no-cache-dir -r requirements-deploy.lock
RUN addgroup --system app && adduser --system --ingroup app app
COPY --chown=app:app . .
RUN mkdir -p /app/runtime/projects && chown -R app:app /app/runtime
USER app
EXPOSE 8765
CMD ["sh","-c","uvicorn backend.app:app --host 0.0.0.0 --port ${PORT:-8765} --proxy-headers --forwarded-allow-ips=${FORWARDED_ALLOW_IPS:-127.0.0.1}"]
