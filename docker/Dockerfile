# hearthside のサーバーと部品のイメージ (docker/compose.yaml、docs/docker.md)。モデルは入れない (hearthside models fetch でボリュームに取得する)。
# 使えるもの: hearthside serve、hearthside-part、hearthside models、ダミー部品 (hearthside.testing)。root ではないユーザー (uid 10001) で動く。
FROM python:3.14-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 10001 --shell /usr/sbin/nologin hearthside \
 && mkdir -p /data /models /config \
 && chmod 1777 /data /models  # whoever compose runs it as (HEARTHSIDE_UID) writes there; hearthside makes its own files 600/700

WORKDIR /opt/hearthside
COPY server/requirements.txt /opt/hearthside/requirements.txt
RUN pip install --no-cache-dir --disable-pip-version-check -r requirements.txt
COPY . /opt/hearthside/src
RUN pip install --no-cache-dir --disable-pip-version-check --no-deps /opt/hearthside/src \
 && cp -R /opt/hearthside/src/examples/house/profiles /opt/hearthside/profiles \
 && cp /opt/hearthside/src/docker/fake.toml /opt/hearthside/fake.toml \
 && rm -rf /opt/hearthside/src \
 && hearthside version

USER hearthside
ENV HEARTHSIDE_CONFIG=/config/config.toml HEARTHSIDE_MODELS=/models PYTHONUNBUFFERED=1
VOLUME ["/data", "/models"]
EXPOSE 8395 8401
CMD ["hearthside", "serve"]
