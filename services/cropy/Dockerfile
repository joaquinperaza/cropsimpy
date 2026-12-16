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
RUN printf '%s\n' \
  'uvicorn==0.58.0 --hash=sha256:438461e63406d4d7688c70cfe5b83ac9bbb3dae0554e653fe4d154c64665603e' \
  'click==8.5.1 --hash=sha256:8bb5376d2006950386f8c6427613334a2acadc5f559cb80e638d00b4df957e37' \
  'h11==0.16.0 --hash=sha256:63cf8bbe7522de3bf65932fda1d9c2772064ffb3dae62d55932da54b31cb6c86' \
  | pip install --disable-pip-version-check --no-cache-dir --require-hashes -r /dev/stdin
COPY --chmod=0444 gpu.py policy.py turn.py server.py worker.py public_api.py smoke.py cropy-profile.json ./
RUN install -d -m 0700 -o 10001 -g 1001 /data
USER 10001:1001
ENTRYPOINT ["python3","-B","-u","public_api.py"]
