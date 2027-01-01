FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OLU_STATE=/data
WORKDIR /app
COPY requirements.txt .
RUN pip install --require-hashes --only-binary=:all: --no-cache-dir -r requirements.txt && python -c "import Stemmer; Stemmer.Stemmer('ukrainian')" && useradd --uid 10001 --create-home olu && mkdir /data && chown olu /data
COPY legal legal
COPY ops/verify_roles.py ops/verify_roles.py
COPY web web
COPY seed seed
COPY pilot pilot
USER olu
RUN python -m legal.bundles
EXPOSE 8000
CMD ["uvicorn","legal.main:app","--host","0.0.0.0","--port","8000","--no-access-log","--no-proxy-headers","--limit-concurrency","80","--timeout-keep-alive","5"]
