# Official Python 3.13.18 image; pin its published multi-platform digest.
FROM python:3.13.18-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/home/todo \
    TODO_CONFIG_DIR=/data/auth

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN python -m pip install --no-cache-dir --requirement /app/requirements.txt \
    && groupadd --gid 10001 todo \
    && useradd --uid 10001 --gid 10001 --create-home --home-dir /home/todo --shell /usr/sbin/nologin todo \
    && install -d -m 0700 -o 10001 -g 10001 /data/auth

COPY auth.py graph.py server.py test_todo.py /app/

USER 10001:10001
ENTRYPOINT ["python", "/app/server.py"]
CMD ["serve"]
