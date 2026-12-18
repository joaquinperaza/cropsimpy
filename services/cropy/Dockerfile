# Pinned to the CUDA build already used with the existing GGUF and projector.
FROM docker/model-runner:latest-cuda@sha256:47fc8cbb0738649a3ce1df8e66873d8876e82410d8488e2e5f3fffccfcec90e8 AS gpu
USER root
RUN apt-get update && apt-get install --no-install-recommends -y python3 && rm -rf /var/lib/apt/lists/*
WORKDIR /srv/cropy
COPY --chmod=0444 gpu.py policy.py turn.py worker.py ./
ENV HOME=/tmp CUDA_CACHE_PATH=/tmp/cuda
USER 999:999
ENTRYPOINT ["python3","-B","-u","worker.py"]
CMD []
HEALTHCHECK NONE

FROM python:3.13-slim@sha256:d98cc29d3266e535dd9da1099688d9cb3ca4753813571e071763d17725460962 AS api
WORKDIR /srv/cropy
COPY --chmod=0444 requirements.lock ./
RUN pip install --disable-pip-version-check --no-cache-dir \
    --only-binary=:all: --require-hashes -r requirements.lock
COPY --chmod=0444 gpu.py gemini.py adk_agent.py sdk_memory.py policy.py turn.py server.py public_api.py smoke.py cropy-profile.json ./
RUN install -d -m 0700 -o 10001 -g 1001 /data
USER 10001:1001
ENTRYPOINT ["python3","-B","-u","public_api.py"]
