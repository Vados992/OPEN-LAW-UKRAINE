FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OLU_STATE=/data
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && python -c "import Stemmer; Stemmer.Stemmer('ukrainian')" && useradd --uid 10001 --create-home olu && mkdir /data && chown olu /data
COPY legal legal
COPY web web
COPY seed seed
COPY pilot pilot
USER olu
RUN python -m legal.bundles
EXPOSE 8000
CMD ["uvicorn","legal.main:app","--host","0.0.0.0","--port","8000","--no-access-log"]
