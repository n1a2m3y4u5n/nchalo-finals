# N차로 본선 이미지. 빌드 컨텍스트: 레포 루트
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
COPY --chown=nchalo:nchalo ml/ ml/
COPY --chown=nchalo:nchalo contracts/ contracts/

EXPOSE 8080

# Fly 볼륨(/data, SQLite)은 root 소유로 붙는다. root로 시작해 소유권만 넘기고 바로 nchalo로 내려간다.
CMD ["sh", "-c", "mkdir -p /data && chown nchalo:nchalo /data && exec runuser -u nchalo -- uvicorn server.main:app --host 0.0.0.0 --port 8080 --proxy-headers --forwarded-allow-ips '*' --no-server-header"]
