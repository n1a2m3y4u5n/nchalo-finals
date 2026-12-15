# N차로 시제품 이미지. 빌드 컨텍스트: app/
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=8080

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin nchalo

# pipeline/(raw 포함)과 tests/ 는 .dockerignore 로 제외
COPY --chown=nchalo:nchalo engine/ engine/
COPY --chown=nchalo:nchalo server/ server/
COPY --chown=nchalo:nchalo web/ web/
COPY --chown=nchalo:nchalo data/ data/

USER nchalo
EXPOSE 8080

CMD ["uvicorn", "server.main:app", "--host", "0.0.0.0", "--port", "8080", "--proxy-headers", "--forwarded-allow-ips", "*", "--no-server-header"]
