# syntax=docker/dockerfile:1
# Imagem única AMD64 para Plutonium T6 (t6mp/t6zm), Wine headless.
# Estágio 1: baixar Plutonium (updater fixado) + baseline T6ServerConfigs
#            + plugin t6-gsc-utils fixado.
# Estágio 2: runtime Ubuntu 24.04 LTS + i386 + WineHQ Stable, sem updater.

ARG UBUNTU_VERSION=24.04

# ---------------------------------------------------------------------------
# Estágio de download do Plutonium e do baseline do storage T6
# ---------------------------------------------------------------------------
FROM ubuntu:${UBUNTU_VERSION} AS plutonium

ARG PLUTONIUM_UPDATER_VERSION=v0.4.5
ARG PLUTONIUM_UPDATER_SHA256=7c956d404c0628f7cbaadad476a9f20c8237efc0dde48ec2487456d8ca6e9cf4
ARG T6SERVERCONFIGS_COMMIT=6d3b313acab5b5e21d61277bd1d2f3b234dc4918
ARG T6SERVERCONFIGS_SHA256=fbdfe587c85d6820c36d982f52ecb96e24944d6062aa0d5b57b5b38bf5d82061
# GameInterface GSC do IW4M-Admin (mesma tag da imagem do perfil admin).
ARG IW4M_ADMIN_VERSION=2026.11.23.2
ARG IW4M_ADMIN_SHA256=cd5c78f2f508dad6c6dcc19fc8785e4e06b9437b5ef7baf27ed13eefc4bf9c11
# t6-gsc-utils: plugin GSC carregado pelo Plutonium de plugins/ (release v3.1.1).
ARG T6_GSC_UTILS_VERSION=v3.1.1
ARG T6_GSC_UTILS_SHA256=3b1447de429e36f0d3acb289d3c85223a5851a84828daf6cdaf980d11c43f432
# Invalide o cache do download do Plutonium (revisão atual do CDN) com:
#   docker build --no-cache .  ou  --build-arg PLUTONIUM_CACHE_BUST=$(date +%s)
ARG PLUTONIUM_CACHE_BUST=unset

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ca-certificates \
      coreutils \
      curl \
      findutils \
      tar \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /tmp/build

# plutonium-updater-rs v0.4.5 (Linux AMD64), tarball verificado por SHA256.
RUN curl -fsSL \
      "https://github.com/mxve/plutonium-updater.rs/releases/download/${PLUTONIUM_UPDATER_VERSION}/plutonium-updater-x86_64-unknown-linux-gnu.tar.gz" \
      -o updater.tar.gz \
 && echo "${PLUTONIUM_UPDATER_SHA256}  updater.tar.gz" | sha256sum -c - \
 && tar -xzf updater.tar.gz plutonium-updater \
 && chmod 0755 plutonium-updater \
 && mkdir -p /opt/plutonium \
 && ./plutonium-updater -d /opt/plutonium \
      -e storage/t4 -e storage/t5 -e storage/iw5 \
      -e games/t4 -e games/t5 -e games/iw5 \
 && test -f /opt/plutonium/bin/plutonium-bootstrapper-win32.exe \
 && test -f /opt/plutonium/games/t6mp.exe \
 && test -f /opt/plutonium/games/t6zm.exe \
 && test -f /opt/plutonium/cdn_info.json \
 && test -d /opt/plutonium/storage/t6 \
 && test -f /opt/plutonium/storage/t6/raw/scripts/mp/ranked.gsc \
 && test -f /opt/plutonium/storage/t6/raw/scripts/zm/ranked.gsc

# T6ServerConfigs no commit fixado (SHA256): apenas gamesettings/*.cfg (30)
# e recipes/mp/*.dsr (14), mesclados ao baseline do updater em t6.dist (70).
RUN curl -fsSL \
      "https://github.com/xerxes-at/T6ServerConfigs/archive/${T6SERVERCONFIGS_COMMIT}.tar.gz" \
      -o t6sc.tar.gz \
 && echo "${T6SERVERCONFIGS_SHA256}  t6sc.tar.gz" | sha256sum -c - \
 && mkdir t6sc \
 && tar -xzf t6sc.tar.gz -C t6sc --strip-components=1 \
 && mv /opt/plutonium/storage/t6 /opt/plutonium/storage/t6.dist \
 && mkdir -p /opt/plutonium/storage/t6.dist/gamesettings \
             /opt/plutonium/storage/t6.dist/recipes/mp \
 && src="t6sc/localappdata/Plutonium/storage/t6" \
 && find "$src/gamesettings" -maxdepth 1 -type f -name '*.cfg' \
      -exec cp {} /opt/plutonium/storage/t6.dist/gamesettings/ \; \
 && cp "$src/recipes/mp/"*.dsr /opt/plutonium/storage/t6.dist/recipes/mp/ \
 && test "$(find /opt/plutonium/storage/t6.dist/gamesettings -maxdepth 1 -type f -name '*.cfg' | wc -l)" -eq 30 \
 && test "$(find /opt/plutonium/storage/t6.dist/recipes/mp -maxdepth 1 -type f -name '*.dsr' | wc -l)" -eq 14 \
 && test -f /opt/plutonium/storage/t6.dist/gamesettings/tdm.cfg \
 && test -f /opt/plutonium/storage/t6.dist/gamesettings/zm_classic_transit.cfg \
 && test -f /opt/plutonium/storage/t6.dist/recipes/mp/TDM_default.dsr \
 && revision="$(sed -n 's/.*"revision":\([0-9][0-9]*\).*/\1/p' /opt/plutonium/cdn_info.json | head -n1)" \
 && test -n "$revision" \
 && printf '%s\n' "$revision" > /opt/plutonium/REVISION \
 && curl -fsSL \
      "https://github.com/RaidMax/IW4M-Admin/archive/refs/tags/${IW4M_ADMIN_VERSION}.tar.gz" \
      -o iw4madmin.tar.gz \
 && echo "${IW4M_ADMIN_SHA256}  iw4madmin.tar.gz" | sha256sum -c - \
 && mkdir iw4madmin \
 && tar -xzf iw4madmin.tar.gz -C iw4madmin --strip-components=1 \
 && gi="iw4madmin/GameFiles/GameInterface" \
 && mkdir -p /opt/plutonium/storage/t6.dist/scripts/zm \
 && cp "$gi/_integration_base.gsc" \
       "$gi/_integration_shared.gsc" \
       "$gi/_integration_t6.gsc" \
       /opt/plutonium/storage/t6.dist/scripts/ \
 && cp "$gi/_integration_t6zm_helper.gsc" \
       /opt/plutonium/storage/t6.dist/scripts/zm/ \
 && test -s /opt/plutonium/storage/t6.dist/scripts/_integration_base.gsc \
 && test -s /opt/plutonium/storage/t6.dist/scripts/_integration_shared.gsc \
 && test -s /opt/plutonium/storage/t6.dist/scripts/_integration_t6.gsc \
 && test -s /opt/plutonium/storage/t6.dist/scripts/zm/_integration_t6zm_helper.gsc \
 && rm -rf iw4madmin iw4madmin.tar.gz \
 && curl -fsSL \
      "https://github.com/alicealys/t6-gsc-utils/releases/download/${T6_GSC_UTILS_VERSION}/t6-gsc-utils.dll" \
      -o t6-gsc-utils.dll \
 && echo "${T6_GSC_UTILS_SHA256}  t6-gsc-utils.dll" | sha256sum -c - \
 && mkdir -p /opt/plutonium/plugins \
 && cp t6-gsc-utils.dll /opt/plutonium/plugins/t6-gsc-utils.dll \
 && test -s /opt/plutonium/plugins/t6-gsc-utils.dll \
 && rm -f /opt/plutonium/bin/plutonium-launcher-win32.exe \
          /opt/plutonium/bin/VibeCheck.exe \
 && test ! -e /opt/plutonium/bin/plutonium-launcher-win32.exe \
 && test ! -e /opt/plutonium/bin/VibeCheck.exe \
 && chmod -R a-w /opt/plutonium \
 && rm -rf /tmp/build

# ---------------------------------------------------------------------------
# Estágio de runtime
# ---------------------------------------------------------------------------
FROM ubuntu:${UBUNTU_VERSION} AS runtime

ENV DEBIAN_FRONTEND=noninteractive

# Ubuntu 24.04 + i386 + WineHQ Stable (headless, sem Xvfb) + Python stdlib + tini.
RUN dpkg --add-architecture i386 \
 && apt-get update \
 && apt-get install -y --no-install-recommends \
      ca-certificates \
      gnupg \
      python3 \
      software-properties-common \
      tini \
      wget \
 && mkdir -pm 0755 /etc/apt/keyrings \
 && wget -q -O /etc/apt/keyrings/winehq-archive.key \
      https://dl.winehq.org/wine-builds/winehq.key \
 && wget -q -NP /etc/apt/sources.list.d/ \
      https://dl.winehq.org/wine-builds/ubuntu/dists/noble/winehq-noble.sources \
 && apt-get update \
 && apt-get install -y --install-recommends winehq-stable \
 && rm -rf /var/lib/apt/lists/*

# Usuário não privilegiado uid/gid 1000 (a imagem base Ubuntu 24.04 já possui
# o usuário/grupo "ubuntu" com gid/uid 1000; removemos antes de criar "t6").
RUN if getent passwd 1000 >/dev/null; then userdel -r "$(getent passwd 1000 | cut -d: -f1)" || true; fi \
 && if getent group 1000 >/dev/null; then groupdel "$(getent group 1000 | cut -d: -f1)" || true; fi \
 && groupadd --gid 1000 t6 \
 && useradd --uid 1000 --gid 1000 --create-home --home-dir /home/t6 \
      --shell /usr/sbin/nologin t6 \
 && mkdir -p /opt/t6 /data /shared /run/t6 \
 && chown -R t6:t6 /data /run/t6 /home/t6 \
 && chmod 0700 /run/t6

# Binários/baseline do Plutonium (já somente leitura no estágio anterior);
# storage efetivo -> /data. Aplicar o chmod no estágio de build evita que o
# runtime copie todos os arquivos para uma segunda camada (copy-up).
COPY --from=plutonium /opt/plutonium /opt/plutonium
RUN dpkg-query -W -f='${Version}\n' winehq-stable > /opt/plutonium/WINE_VERSION \
 && chmod 0444 /opt/plutonium/WINE_VERSION \
 && ln -s /data /opt/plutonium/storage/t6

# Entrypoint, supervisor Python, watchdog, healthcheck e GSC do heartbeat.
COPY src/entrypoint.sh /opt/t6/entrypoint.sh
COPY src/healthcheck.py /opt/t6/healthcheck.py
COPY src/heartbeat.gsc /opt/t6/heartbeat.gsc
COPY src/t6-supervisor/ /opt/t6/t6-supervisor/
COPY scripts/prune_demos.py /opt/t6/prune_demos.py
RUN chmod 0755 /opt/t6/entrypoint.sh /opt/t6/healthcheck.py /opt/t6/prune_demos.py \
 && chmod 0644 /opt/t6/heartbeat.gsc /opt/t6/t6-supervisor/*.py

ENV WINEPREFIX=/run/t6/wineprefix \
    WINEDEBUG=-all \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

EXPOSE 4976/udp

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD ["python3", "/opt/t6/healthcheck.py", "--status-file", "/run/t6/status.json"]

USER t6
WORKDIR /opt/plutonium

ENTRYPOINT ["/usr/bin/tini", "--", "/opt/t6/entrypoint.sh"]
