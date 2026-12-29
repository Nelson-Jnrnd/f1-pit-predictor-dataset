# From the top of the repository: docker build -f livetiming/Dockerfile -t livetiming .
FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY livetiming/requirements.txt livetiming/requirements-models.txt livetiming/
RUN pip install --no-cache-dir -r livetiming/requirements-models.txt
COPY research/beat-baseline/*.py research/beat-baseline/
COPY livetiming livetiming
# Mount a disk on /data to keep the recordings and the replays.
CMD ["python", "-m", "livetiming", "serve", "--public", "--host", "0.0.0.0", "--record", "/data"]
