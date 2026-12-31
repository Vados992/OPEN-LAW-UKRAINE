FROM python:3.12-slim
WORKDIR /app
COPY runner.py sources.py view.py modules.py ./
COPY fixtures/reference.json ./fixtures/reference.json
RUN mkdir -p /state && chown 10001:10001 /state
USER 10001:10001
CMD ["python","-B","runner.py","live","--root","/state","--watch"]
