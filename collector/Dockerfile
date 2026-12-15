# nchalo-collector 이미지. 빌드 컨텍스트: collector/  (배포: .github/workflows/deploy-collector.yml)
# 표준 라이브러리만 쓰므로 pip 설치가 없다.
# 코드는 /srv/collector 에 둔다. 첫 배포(Machines API)는 python:3.12-slim 에 /app/collector.py 를 files 로 주입했으므로,
# 그 머신을 flyctl deploy 가 갱신할 때 옛 파일과 섞이지 않게 경로를 나눴다(fly.toml [processes] 가 이 경로를 실행).
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    NCHALO_DATA_DIR=/data \
    PORT=8080

WORKDIR /srv/collector
COPY collector.py places.json ./

# 볼륨(/data)이 root 소유로 붙으므로 root 로 실행한다. 외부 입력은 GET 쿼리와 내부망 토큰 POST 뿐이다.
EXPOSE 8080
CMD ["python", "-u", "/srv/collector/collector.py", "serve"]
