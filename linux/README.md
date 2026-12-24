# t6-server (Linux) — Plutonium T6 Dedicated Server em Docker

> **Imagem:** Linux AMD64 (Docker + Wine headless) · [Visão geral e guias de início](../README.md) · [Hosts e desempenho](docs/hosts-e-desempenho.md)
>
> Diretório de trabalho desta vertente: `linux/`. Os caminhos e comandos deste
> README assumem que você está em `linux/`.

Imagem Docker Linux AMD64 com **Wine headless** para executar servidores
dedicados de **Call of Duty: Black Ops II (Plutonium T6)** nos modos
**Multiplayer (`t6mp`)** e **Zombies (`t6zm`)**. Uma única imagem atende os dois
modos; cada servidor roda em seu próprio container com configuração,
credenciais, storage persistente e log exclusivos.

> **Status de validação:** implementação concluída e validada em host Linux
> AMD64 — 91 testes unitários, integração nativa com Wine e arquivos reais do
> jogo, build/smoke Docker (MP+ZM simultâneos, binds `:ro`, healthcheck,
> RCON/whitelist, `docker stop` gracioso, restart pós-crash e plugin
> `t6-gsc-utils`), listagem online (B2) e IW4M-Admin `2026.11.23.2` real (B3).
> Permanecem pendentes a conexão de jogadores externos/RCON externo (ambiente
> atrás de CGNAT) e a validação com cliente de jogo real no admin — ver
> [Limitações e pendências](#limitações-e-pendências) e
> [PLAN.md](PLAN.md).
>
> **Hosts suportados:** host Linux AMD64 (Docker Engine) e host Windows via
> WSL2 com containers Linux (Docker Desktop backend WSL 2 ou Docker Engine
> dentro do WSL2). O passo a passo para os dois hosts está no
> [README da raiz](../README.md); detalhes e restrições de armazenamento em
> [docs/hosts-e-desempenho.md](docs/hosts-e-desempenho.md). Containers Windows
> e execução nativa sem container não são suportados.

## Sumário

- [Arquitetura](#arquitetura)
- [Requisitos](#requisitos)
- [Início rápido (LAN)](#início-rápido-lan)
- [Modo online (master server)](#modo-online-master-server)
- [Variáveis de ambiente](#variáveis-de-ambiente)
- [Volumes e armazenamento](#volumes-e-armazenamento)
- [Configuração da instância (CFG)](#configuração-da-instância-cfg)
- [Recursos compartilhados e FS_GAME](#recursos-compartilhados-e-fs_game)
- [Plugin t6-gsc-utils](#plugin-t6-gsc-utils)
- [Healthcheck e recuperação](#healthcheck-e-recuperação)
- [RCON, logs e rotação](#rcon-logs-e-rotação)
- [Integração com IW4M-Admin](#integração-com-iw4m-admin)
- [Atualização e rollback](#atualização-e-rollback)
- [Segurança](#segurança)
- [Testes](#testes)
- [Limitações e pendências](#limitações-e-pendências)
- [Documentação adicional](#documentação-adicional)

## Arquitetura

```text
┌──────────────────────────── container (usuário t6, uid/gid 1000) ────────────────────────────┐
│ tini (PID 1)                                                                                 │
│   └─ entrypoint.sh → python3 /opt/t6/t6-supervisor/__main__.py                               │
│        ├─ prepare.py: valida /game, CFG, baseline; cria symlinks em /data; wineboot -i       │
│        └─ supervisor.py: inicia Wine + Plutonium (CWD /opt/plutonium); publica status.json   │
│             ├─ watchdog.py: lê o game log incremental e sem RCON                               │
│             └─ /run/t6/status.json (escrita atômica) ← healthcheck.py (Docker HEALTHCHECK)   │
└──────────────────────────────────────────────────────────────────────────────────────────────┘
       │ volumes :ro                 │ storage persistente          │ imagem (somente leitura)
   /game (BO2)   /config (CFG)     /data (por instância)          /opt/plutonium (Plutonium +
   /shared       /opt/t6           /data/demos (bind externo)     baseline + plugins)
                                   /run/t6 (estado efêmero)
```

- A imagem usa Ubuntu 24.04 LTS (i386 habilitado) + WineHQ Stable + Python 3
  (somente stdlib) + `tini`. **Não há Xvfb**; o servidor roda headless. O peso
  final (~2,86 GB) vem do Wine e das dependências i386; o Plutonium ocupa
  ~61,5 MB (97 arquivos, incluindo o plugin `t6-gsc-utils`) e não tem
  `plutonium-launcher-win32.exe` nem `VibeCheck.exe` (removidos no build, pois
  o servidor dedicado usa o bootstrapper).
- O Plutonium é baixado **no build** por um `plutonium-updater` fixado e
  verificado por SHA256 (v0.4.5; revisão atual registrada em
  `/opt/plutonium/REVISION`). O updater **não** existe na imagem final e não há
  atualização em runtime. O `Dockerfile` remove `plutonium-launcher-win32.exe` e
  `VibeCheck.exe` antes do `COPY` e aplica `a-w` no estágio de build, evitando
  uma segunda camada de ~70 MB no runtime.
- O plugin `t6-gsc-utils` v3.1.1 (SHA256 fixado no `Dockerfile`) é baixado no
  build para `/opt/plutonium/plugins/t6-gsc-utils.dll`, somente leitura, e
  carregado automaticamente pelo Plutonium a partir de `plugins/`. O supervisor
  descarta o stdout/stderr do Wine/Plutonium para não inundar os logs do Docker;
  confirme o plugin pelo hash na imagem ou por um script GSC de probe. Detalhes
  em [Plugin t6-gsc-utils](#plugin-t6-gsc-utils).
- O baseline do storage (`/opt/plutonium/storage/t6.dist`, somente leitura)
  contém os arquivos do Plutonium T6, os arquivos extraídos do
  `T6ServerConfigs` (30 `gamesettings/*.cfg` + 14 `recipes/mp/*.dsr`) e os GSC
  da GameInterface do IW4M-Admin (`scripts/_integration_*.gsc` e
  `scripts/zm/_integration_t6zm_helper.gsc`), totalizando 74 arquivos. O storage
  efetivo do jogo, `/opt/plutonium/storage/t6`, é um symlink para `/data`.
- `prepare.py` cria em `/data` symlinks individuais para os arquivos do baseline
  que ainda não existem, além dos symlinks de CFG ativa, heartbeat GSC e
  recursos compartilhados. Arquivos criados pelo usuário nunca são sobrescritos.
- O jogo roda com `+set net_port <NET_PORT>` (`NET_PORT` configurável, padrão
  `4976`) e `+exec .t6-runtime/active.cfg` (CFG individual montado `:ro`). Em
  modo online, o master do Plutonium anuncia essa porta interna (`net_port`),
  não a porta publicada no host; por isso a porta externa deve ser igual à
  interna (`NET_PORT:NET_PORT/udp`).
- O watchdog usa um heartbeat GSC (`src/heartbeat.gsc`, instalado como
  `/data/scripts/t6_watchdog_heartbeat.gsc`) gravado no game log a cada 2 s, sem
  depender de RCON. O healthcheck Docker lê exclusivamente
  `/run/t6/status.json`.
- Recuperação de falhas usa `restart: unless-stopped` do Docker. Não há loop de
  restart dentro do container nem serviços externos.

## Requisitos

- **Host Linux AMD64** com Docker Engine e Docker Compose v2, usando disco
  Linux local (ext4/xfs) para `/game`, `/data`, `/config` e `/shared`.
- **Host Windows** com WSL2 (Ubuntu) e containers **Linux**: Docker Desktop com
  backend WSL 2 + WSL Integration ou Docker Engine + Compose dentro do WSL2,
  mantendo projeto, jogo e dados no filesystem do WSL2 (`~/t6-server`), não em
  `C:\`/`/mnt/c` — ver [docs/hosts-e-desempenho.md](docs/hosts-e-desempenho.md)
  e o [guia de início](../README.md#começando-com-host-windows-wsl2).
- Arquivos originais do Call of Duty: Black Ops II (cópia de PC) disponíveis no
  host para montar em `/game:ro`: `binkw32.dll`, `localization_mp.txt`,
  `localization_zm.txt` e os fastfiles MP/ZM de `zone/all` e `zone/english`.
  Use `scripts/deploy_game.py` para copiar somente esse subconjunto (~1,7 GB);
  **esses arquivos não fazem parte da imagem** e não são redistribuídos por
  este projeto.
- Portas UDP livres no host: no exemplo, `4976/udp` e `3074/udp` (MP) e
  `4977/udp` e `3075/udp` (ZM). A porta do jogo/RCON é definida por `NET_PORT`
  (padrão `4976`; exemplo usa `4976` no MP e `4977` no ZM) e deve ser publicada
  1:1 (`NET_PORT:NET_PORT/udp`) — ver
  [Modo online](#modo-online-master-server).
- Cerca de 2 GB de disco por container para o `WINEPREFIX` efêmero
  (`/run/t6/wineprefix`, ~1,7 GB após `wineboot -i`) mais os dados/logs em
  `/data`, além do espaço da imagem (reserve alguns GB adicionais).

## Início rápido (LAN)

O exemplo abaixo sobe duas instâncias em modo LAN (`-lan`, sem anúncio no master
server), usando a mesma imagem e volumes independentes. Vale para host Linux e,
com o projeto em `~/t6-server` no filesystem do WSL2, para host Windows — a
preparação do WSL2/Docker e o firewall do Windows estão no
[guia de início](../README.md#começando-com-host-windows-wsl2).

```bash
# 1. A partir do diretório linux/ (raiz desta vertente), crie o layout de host.
mkdir -p instances/mp-1/config instances/mp-1/data \
         instances/zm-1/config instances/zm-1/data \
         demos/mp-1 demos/zm-1 shared
cp config-examples/t6mp.cfg instances/mp-1/config/server.cfg
cp config-examples/base_dedicated_mp.cfg instances/mp-1/config/
cp config-examples/t6zm.cfg instances/zm-1/config/server.cfg
cp config-examples/base_dedicated_zm.cfg instances/zm-1/config/

# 2. Copie somente os arquivos necessários do BO2 em ./game (somente leitura).
#    Ex.: python3 scripts/deploy_game.py /caminho/do/bo2
#    No WSL, aceita /mnt/d/... ou D:\...; use --dry-run para simular e
#    --force para substituir um game/ existente.

# 3. Edite as senhas RCON (os exemplos usam um placeholder) e o maprotation.
#    Depois ajuste permissões do storage e das demos para o uid/gid 1000:
sudo chown -R 1000:1000 instances/mp-1/data instances/zm-1/data demos

# 4. Opcional: copie o compose de exemplo.
cp docker-compose.example.yml docker-compose.yml

# 5. Construa a imagem e suba as instâncias.
docker compose up -d --build

# 6. Acompanhe o estado.
docker compose ps
docker inspect --format '{{.State.Health.Status}}' t6mp t6zm
docker compose logs -f --tail=100 t6mp
```

Cada container leva alguns segundos no primeiro start (o `wineboot -i` inicializa
o prefixo Wine). O primeiro heartbeat aparece por volta de 7–9 s após a
inicialização do jogo em Linux nativo com cache quente. O `HEALTHCHECK` usa
`--start-period=60s`.

- **MP:** jogo e RCON em `UDP 4976` do host → `4976/udp` do container
  (`NET_PORT=4976`, padrão).
- **ZM:** jogo e RCON em `UDP 4977` do host → `4977/udp` do container
  (`NET_PORT=4977` no exemplo; porta externa = interna).

Para trocar a porta no exemplo, defina `T6MP_NET_PORT`/`T6ZM_NET_PORT` no
ambiente ou em um arquivo `.env` ao lado do `docker-compose.yml` (ex.:
`T6ZM_NET_PORT=4980`); o Compose usa o mesmo valor em `NET_PORT` e nos dois
lados de `ports`.

> Para usar somente uma instância, remova o outro serviço do compose. O nome do
> serviço é usado apenas pelo Compose; não há dependência entre `t6mp` e `t6zm`.
>
> Opcionalmente, para incluir o IW4M-Admin compartilhado, rode
> `python3 src/iw4madmin_config.py` e depois
> `docker compose --profile admin up -d`; detalhes em
> [Integração com IW4M-Admin](#integração-com-iw4m-admin) e
> [docs/iw4madmin.md](docs/iw4madmin.md).

## Modo online (master server)

Em produção online o servidor precisa de uma chave (`-key`) para autenticar e
anunciar no master server do Plutonium. O modo LAN (`LAN_MODE=1`) usa `-lan` e
**não** anuncia no master server.

1. Gere/copie a chave do servidor para um arquivo fora do repositório.
2. No `docker-compose.yml`, remova `LAN_MODE: "1"`, descomente
   `SERVER_KEY_FILE: /run/secrets/t6_server_key_mp` (e o equivalente de `t6zm`),
   o bloco `secrets:` de cada serviço e o bloco `secrets:` do topo apontando para
   os arquivos de chave.
3. Alternativamente (menos seguro, pois a chave fica visível em `docker inspect`
   e no ambiente do container), defina `LAN_MODE=0` e `SERVER_KEY`.
4. Recreate os containers: `docker compose up -d --force-recreate`.

Regras do preflight:

- `LAN_MODE=0` (padrão) exige **exatamente uma** entre `SERVER_KEY` e
  `SERVER_KEY_FILE`. Definir ambas ou nenhuma encerra com erro antes de iniciar
  o jogo.
- `LAN_MODE=1` ignora chaves (com aviso no log) e passa `-lan`.
- A chave nunca é gravada em log, `runtime.json` ou `status.json`; ela é passada
  ao processo Wine como argumento `-key` (visível apenas a processos dentro do
  container) e removida do ambiente do processo filho.
- O `runtime.json` (0600 em `/run/t6`) armazena a senha RCON lida do CFG; ele não
  é persistido em `/data` nem incluído em logs.

O anúncio online foi validado com chave real (`LAN_MODE=0`) mesmo sem IP
público: o servidor aparece em `https://plutonium.pw/api/servers` com o IP
público de saída e a porta definida em `NET_PORT` (`net_port`, padrão `4976`).
O master ignora a porta publicada remapeada no host; por isso, **a porta
externa deve ser igual à interna**: use a mesma variável nos dois lados do
mapeamento (como no Compose de exemplo):

```yaml
environment:
  NET_PORT: "${T6MP_NET_PORT:-4976}"
ports:
  - "${T6MP_NET_PORT:-4976}:${T6MP_NET_PORT:-4976}/udp"
  - "3074:3074/udp"   # socket secundário; não aparece na API do master
```

- `NET_PORT` aceita inteiro entre `1024` e `65535` (padrão `4976`); `3074` é
  rejeitada porque colide com o socket fixo da Demonware. O mesmo valor é usado
  no comando do jogo (`+set net_port`), no RCON do supervisor, no
  `status.json` (`net_port`) e no mapeamento do host.
- Para trocar a porta no exemplo, use `T6MP_NET_PORT`/`T6ZM_NET_PORT` no
  ambiente ou em `.env` (ex.: `T6ZM_NET_PORT=4980`); o Compose propaga o valor
  para `NET_PORT` e para os dois lados de `ports`. Não edite apenas um lado.
- Várias instâncias online no mesmo IP público funcionam usando `NET_PORT`
  diferentes (ex.: MP `4976`, ZM `4977`), cada uma com mapeamento 1:1 e uma
  chave adequada.
- Remapear a porta do host (ex.: `4977:4976/udp`) faz o servidor aparecer na
  lista com a porta `4976`, mas jogadores externos não conseguem conectar
  porque a porta `4976` do host não está encaminhada. Em `LAN_MODE=1` o
  remapeamento funciona, mas o exemplo mantém 1:1 para servir aos dois modos.
- O nome exibido no server browser é o **nome registrado na chave** em
  `platform.plutonium.pw`, não o `sv_hostname`: o `sv_hostname` do CFG é
  definido no início, mas o Plutonium o substitui ao obter as informações da
  chave, e o server browser confia nos dados do Plutonium, não no que o
  servidor informa. A categoria (`game`) também é a da chave — uma chave
  `t6zm` pode rodar `t6mp`, mas aparece na lista de ZM; `map`, `gametype` e
  `maxplayers` refletem a instância em execução.
- A conexão de jogadores externos e o RCON externo não foram testados neste
  ambiente porque o host está atrás de CGNAT (sem IP público); a listagem
  pública, o IP e a porta anunciados foram validados.

## Variáveis de ambiente

Somente variáveis operacionais. **Não há templating de CFG**: o CFG montado em
`/config` é a fonte de verdade para rotação de mapas, gametype,
`rcon_password`, `g_log`, `g_logSync`, whitelist etc. O `sv_hostname` do CFG é
aplicado no início, mas em modo online o Plutonium o substitui pelos dados da
chave e o server browser exibe o nome/categoria registrados na chave.

| Variável | Obrigatória | Padrão | Descrição |
|---|---|---|---|
| `T6_MODE` | sim | — | `t6mp` ou `t6zm`. |
| `SERVER_CFG` | não | `server.cfg` | Nome do arquivo de CFG em `/config` (apenas nome, sem subdiretórios). |
| `LAN_MODE` | não | `0` | `1/true/yes/on` → `-lan` (ignora chaves); `0/false/no/off` → online com `-key`. |
| `SERVER_KEY` | online (`*`) | — | Chave do servidor passada via `-key`. Mutuamente exclusiva com `SERVER_KEY_FILE`. |
| `SERVER_KEY_FILE` | online (`*`) | — | Arquivo contendo a chave (ex.: Docker Secret em `/run/secrets/...`). Preferido. |
| `NET_PORT` | não | `4976` | Porta UDP do jogo/RCON e anunciada pelo master (`net_port`). Inteiro `1024`–`65535`; `3074` é reservada à Demonware. Em modo online, publique `NET_PORT:NET_PORT/udp` (1:1). |
| `FS_GAME` | não | — | Mod opcional no formato `mods/<nome>` (`[A-Za-z0-9][A-Za-z0-9._-]*`). Move a base de logs para `/data/<FS_GAME>/`. |
| `HEARTBEAT_TIMEOUT` | não | `15` | Segundos sem heartbeat para considerar `HEALTHY` como `UNHEALTHY`. |
| `STARTUP_TIMEOUT` | não | `120` | Segundos aguardando o primeiro heartbeat após iniciar o jogo. |
| `MAP_LOAD_TIMEOUT` | não | `60` | Tolerância em segundos durante transição de mapa (`LOADING_MAP`). |
| `STOP_GRACE_PERIOD` | não | `15` | Segundos aguardando o `quit` via RCON antes de enviar `SIGTERM`/`SIGKILL`. |

`*` Exigida apenas com `LAN_MODE=0`. Os timeouts aceitam apenas `[0-9]+` ou
`[0-9]+.[0-9]+`, com `0 < valor <= 3600`. `NET_PORT` aceita apenas inteiro
entre `1024` e `65535` (exceto `3074`). O `STOP_GRACE_PERIOD` interno deve ser
menor que `stop_grace_period` do Compose (ex.: 15 s < 30 s), pois o supervisor
ainda aguarda o Wine encerrar após o período de graça.

## Volumes e armazenamento

| Caminho no container | Tipo | Conteúdo |
|---|---|---|
| `/game` | bind `:ro` compartilhado | Subconjunto mínimo do BO2 gerado por `scripts/deploy_game.py`: `binkw32.dll`, `localization_mp/zm.txt` e fastfiles MP/ZM de `zone/all` e `zone/english` (sem `.ipak`, campanha, áudio ou vídeo). Validado pelo preflight. |
| `/config` | bind `:ro` por instância | CFG individual (`/config/<SERVER_CFG>`) e, opcionalmente, o `base_dedicated_mp.cfg`/`base_dedicated_zm.cfg` usado por `exec`. Nunca é escrito pelo container; o base é copiado para `/data` no início. |
| `/data` | bind ou named volume gravável | Storage persistente da instância: logs do jogo, scripts, `gamesettings`, `recipes`, `mods`, `players` etc. O jogo enxerga como `storage/t6`. |
| `/data/demos` | bind externo gravável por instância | Demos gravadas pelo servidor (`./demos/<id>` no host/WSL; fora do `/data` principal). Ver [Demos externas e retenção](#demos-externas-e-retenção). |
| `/shared` | bind `:ro` opcional | `scripts/`, `gamesettings/` e `mods/<nome>/` compartilhados entre instâncias. |
| `/run/t6` | efêmero (camada do container) | `status.json`, `runtime.json` (0600) e `wineprefix/` (~1,7 GB). `/run/t6` é `0700` de `t6`. |
| `/opt/plutonium` | imagem, sem escrita para `t6` | Binários do Plutonium (sem launcher/VibeCheck), `REVISION`, `WINE_VERSION`, `cdn_info.json`, plugin `plugins/t6-gsc-utils.dll` e baseline `storage/t6.dist` (arquivos com `a-w`). |
| `/opt/t6` | imagem | Entrypoint, supervisor Python, `healthcheck.py` e `heartbeat.gsc`. |

- **Bind mounts:** em host Linux (ou no ext4 do WSL2), o diretório de `/data`
  no host precisa ser gravável pelo uid/gid `1000`
  (`sudo chown -R 1000:1000 instances/*/data demos`). `/game`, `/config` e
  `/shared` só precisam ser legíveis por `t6` (normalmente `0755`/`0644`). No
  host
  Windows, mantenha os binds dentro do filesystem do WSL2; não use `/mnt/c`
  (ver [docs/hosts-e-desempenho.md](docs/hosts-e-desempenho.md)).
- **Named volumes:** funcionam do mesmo modo para `/data`; o Docker inicializa o
  volume com a posse `t6:t6` do diretório da imagem. Para `/game`, `/config` e
  `/shared`, prefira bind `:ro` para facilitar o gerenciamento pelo host.
- **Symlinks do baseline:** em `/data`, os arquivos do baseline
  (`plutonium/`, `raw/`, `zone/`, `gamesettings/`, `recipes/`) são symlinks para
  `/opt/plutonium/storage/t6.dist/...`. Vistos do host, esses links apontam para
  caminhos internos do container e parecem “pendurados” — isso é esperado; não os
  remova. O entrypoint recria links ausentes a cada início e **nunca sobrescreve**
  um arquivo real criado pelo usuário com o mesmo nome (o arquivo do usuário
  prevalece sobre o baseline).
- **Persistência:** recriar o container/atualizar a imagem preserva `/data`.
  Apenas `/run/t6` (prefixo Wine, status e runtime) é descartado.

## Demos externas e retenção

As demos são gravadas pelo T6 em `/data/demos`. O Compose de exemplo
externaliza essa pasta por instância em `./demos/<id>` no host/WSL:

```yaml
volumes:
  - ./instances/mp-1/data:/data
  - type: bind
    source: ./demos/mp-1
    target: /data/demos
    bind:
      create_host_path: false
```

- O bind do servidor precisa ser **gravável** pelo uid/gid `1000`, pois é o
  jogo que cria `.demo` e `.json`:

  ```bash
  mkdir -p demos/mp-1 demos/zm-1
  sudo chown -R 1000:1000 demos
  ```

  `create_host_path: false` faz o Compose falhar se a pasta não existir, em vez
  de criá-la como `root`; o preflight também valida a escrita em `/data/demos`.
- A pasta real fica diretamente no WSL/Linux (`demos/<id>`), fora dos
  containers. Para consulta/backup, os arquivos são legíveis diretamente no
  host; um serviço auxiliar pode montar `./demos` com `:ro`. O servidor em si
  não pode montar `/data/demos` como `:ro`, pois precisa gravar as partidas.
- Com `FS_GAME=mods/<nome>`, as demos continuam em `/data/demos` (não vão para
  `/data/mods/<nome>/demos`).
- **Migração:** se a instância já tiver demos em `instances/<id>/data/demos`,
  copie-as para `demos/<id>` antes de recriar o container com o bind externo:

  ```bash
  mkdir -p demos/mp-1
  cp -a instances/mp-1/data/demos/. demos/mp-1/
  sudo chown -R 1000:1000 demos/mp-1
  ```

  A origem antiga não é removida automaticamente; preserve-a até confirmar que
  as demos aparecem em `demos/mp-1`.

### Limpeza automática (14 dias)

O serviço `demos-prune` do exemplo usa a mesma imagem `t6-server:latest`
(`scripts/prune_demos.py` também é copiado para `/opt/t6/prune_demos.py`),
monta `./demos:/demos` e roda sem rede. Ele executa uma limpeza ao iniciar e
depois a cada `DEMO_PRUNE_INTERVAL_SECONDS` (padrão `86400`, 24 h), removendo
arquivos `.demo`, `.data` e `.json` cujo membro mais novo do conjunto tenha
mtime com mais de `DEMO_RETENTION_DAYS` (padrão `14`) dias. Um `.json` recente
preserva o `.demo` correspondente; links simbólicos não são seguidos nem
removidos.

```bash
# Ver o que seria apagado, sem remover nada (host/WSL):
python3 scripts/prune_demos.py --root demos --days 14 --dry-run --verbose

# Executar uma limpeza manual:
python3 scripts/prune_demos.py --root demos --days 14

# Logs e estado do serviço no Compose:
docker logs --tail=20 t6-demos-prune
docker compose ps demos-prune
```

Para mudar a retenção ou o intervalo, defina no ambiente/.env do Compose, por
exemplo `DEMO_RETENTION_DAYS=21` e `DEMO_PRUNE_INTERVAL_SECONDS=21600`; ou rode
o script manualmente/cron no host se não usar o serviço. Mantenha
`prune_demos.py` rodando como uid `1000` (o serviço já usa o usuário `t6`) para
conseguir apagar arquivos em `demos/<id>`.

## Configuração da instância (CFG)

Copie `config-examples/t6mp.cfg` ou `config-examples/t6zm.cfg` para
`instances/<instância>/config/server.cfg` e o base correspondente
(`config-examples/base_dedicated_mp.cfg` ou `base_dedicated_zm.cfg`) para o mesmo
`config/`, depois ajuste o `server.cfg`.

Os templates primários começam com `exec base_dedicated_mp.cfg` ou
`exec base_dedicated_zm.cfg`. O base fornece defaults genéricos ativos
(gameplay/Plutonium); as linhas de instância (`g_log`, `rcon_password`,
`rconWhitelistAdd` etc.) ficam comentadas nele e ativas no CFG primário. O
supervisor copia os bases presentes em `/config` para `/data` a cada início
(`/data/base_dedicated_*.cfg`), que é onde o `exec` relativo do jogo resolve; o
preflight exige o arquivo base em `/config` quando o CFG o referencia por `exec`
e continua validando os dvars obrigatórios apenas no CFG principal.

O preflight lê o CFG principal (aceita `set`, `seta`, `setu`, `sets` e também
`dvar valor`, comentários `//` fora de aspas e aspas duplas) e exige:

- `g_log "..."` não vazio: caminho **relativo** à base de logs
  (`/data/main/` sem `FS_GAME` ou `/data/<FS_GAME>/` com `FS_GAME`). Use um nome
  **único por instância** (ex.: `logs/t6mp.log`, `logs/t6zm.log`); é o arquivo
  lido pelo watchdog e pelo IW4M-Admin.
- `g_logSync 2`: gravação imediata de cada linha (obrigatório para o watchdog).
- `rcon_password "..."` não vazio.
- `set rcon_localhost_bypass 0` + `rconWhitelistAdd "127.0.0.1"`: o supervisor
  envia `quit` via RCON de `127.0.0.1` para encerramento gracioso. Com bypass `0`,
  o loopback também respeita whitelist e rate-limit; no T6, **qualquer IP pode
  usar RCON enquanto a whitelist estiver vazia** e, ao adicionar o primeiro IP,
  somente os IPs listados passam. `rconWhitelistAdd` é um **comando** (sem `set`);
  o preflight rejeita `set rconWhitelistAdd ...`, que o jogo ignoraria. Com
  `rcon_localhost_bypass 1` (padrão do T6), o loopback ignora rate-limit e
  whitelist; ainda assim, o IP de origem do IW4M-Admin precisa estar na whitelist
  se você usar bypass `0`.

O `g_log` é rejeitado se for absoluto, tiver drive/UNC, `..`, segmentos vazios,
caracteres de controle ou caracteres inválidos (`<>:"|?*`), ou se escapar da base
de logs por symlink. O diretório pai do log e a base são criados pelo entrypoint.

O CFG ativo é exposto ao jogo como `/data/.t6-runtime/active.cfg`, um symlink
atômico para `/config/<SERVER_CFG>` (recriado a cada início). O CFG completo
(rotação de mapas, gametype, `sv_maprotation`, etc.) é carregado pelo jogo via
`+exec .t6-runtime/active.cfg`. O `exec base_dedicated_*.cfg` presente no CFG
primário é resolvido relativo ao storage `/data`, por isso o base é copiado de
`/config` para `/data` antes de iniciar o jogo; edite o base em
`instances/<id>/config/` (a cópia em `/data/base_dedicated_*.cfg` é recriada a
cada início).

Exemplo (trecho relevante):

```cfg
set sv_hostname "T6 MP Exemplo"
set g_log "logs/t6mp.log"
set g_logSync 2
set rcon_password "UMA-SENHA-FORTE"
set rcon_localhost_bypass 0
rconWhitelistAdd "127.0.0.1"
rconWhitelistAdd "172.28.0.1"   # gateway fixo da rede t6net do Compose de exemplo
set sv_maprotation "execgts tdm.cfg map mp_turbine"
```

O `172.28.0.1` é o gateway fixo da rede `t6net` definida no
`docker-compose.example.yml` e já vem nos CFGs de exemplo. Ele permite RCON de
clientes no host (ex.: IW4M-Admin no host) pela porta publicada, pois conexões
originadas no host chegam ao container com o IP do gateway. Jogadores
externos/LAN chegam com o próprio IP de origem (o DNAT do Docker preserva a
origem) e continuam bloqueados; além disso, o RCON sempre exige senha. Se você
alterar a subnet/gateway no Compose, ajuste o `rconWhitelistAdd`
correspondente no CFG; para um admin em outro host/container, adicione também o
IP de origem dele (ver `docs/iw4madmin.md`).

Os ajustes de gametype (`execgts tdm.cfg`, `execgts zm_classic_transit.cfg`,
etc.) usam o baseline do `T6ServerConfigs`:

- `gamesettings/<gametype>.cfg` (30 arquivos) — sobrescreva um arquivo colocando
  uma cópia modificada em `/data/gamesettings/<arquivo>.cfg` (ou em
  `/shared/gamesettings/`). O arquivo do usuário não é sobrescrito pelo symlink
  do baseline.
- `recipes/mp/<recipe>.dsr` (14 arquivos) — podem ser sobrescritos por instância
  em `/data/recipes/mp/<arquivo>.dsr` (o `/shared` não expõe `recipes/`; para
  compartilhar receitas entre instâncias, provisione os arquivos em cada
  `/data/recipes` ou use o baseline da imagem).

> **Limitação do preflight:** `g_log`, `g_logSync` e `rcon_password` são lidos
> apenas do CFG principal. Valores definidos depois por `exec`/`execgts` de
> outros arquivos ou por comandos RCON não são analisados. Por isso as linhas
> essenciais ficam ativas no CFG primário e apenas comentadas no
> `base_dedicated_*.cfg`.

## Recursos compartilhados e FS_GAME

O volume opcional `/shared` (`:ro`) é exposto por instância da seguinte forma,
sem nunca sobrescrever arquivos já existentes em `/data`:

| Origem em `/shared` | Destino em `/data` | Comportamento |
|---|---|---|
| `/shared/scripts/**` | `/data/scripts/**` | Symlinks por arquivo em diretórios reais. Nome `t6_watchdog_heartbeat.gsc` é reservado ao heartbeat da imagem e é ignorado no shared. |
| `/shared/gamesettings/*.cfg` | `/data/gamesettings/*.cfg` | Symlinks por arquivo; um arquivo do usuário em `/data/gamesettings` prevalece. |
| `/shared/mods/<nome>/**` | `/data/mods/<nome>/**` | O mod vira um diretório real em `/data`, com symlinks por arquivo para os arquivos compartilhados. O diretório local é gravável para permitir logs do mod (ex.: `/data/mods/<nome>/logs`). |

`FS_GAME` deve ter o formato `mods/<nome>` (uma barra, nome seguro). Com
`FS_GAME=mods/<nome>` o jogo recebe `+set fs_game mods/<nome>`; a base de
`g_log`/logs passa de `/data/main/` para `/data/mods/<nome>/`, enquanto o
heartbeat em `/data/scripts/t6_watchdog_heartbeat.gsc` continua carregando
normalmente. Coloque os arquivos do mod em `/data/mods/<nome>/` (ou compartilhe
em `/shared/mods/<nome>/`). O aviso de console `fs_game is write protected` é
inofensivo.

O heartbeat GSC é injetado pelo entrypoint como
`/data/scripts/t6_watchdog_heartbeat.gsc -> /opt/t6/heartbeat.gsc`; se existir um
arquivo nesse caminho, ele é substituído com aviso no log.

## Plugin t6-gsc-utils

A imagem inclui o plugin [`t6-gsc-utils`](https://github.com/alicealys/t6-gsc-utils)
na release `v3.1.1` (asset `t6-gsc-utils.dll`, 8.859.136 bytes, PE32 i386,
SHA256 `3b1447de429e36f0d3acb289d3c85223a5851a84828daf6cdaf980d11c43f432`),
instalado em `/opt/plutonium/plugins/t6-gsc-utils.dll` (`0444`, diretório
`0555`, `root:root`). O bootstrapper roda com CWD `/opt/plutonium` e carrega
automaticamente `plugins/*.dll`; não é preciso copiar nada para `/data`.

- **Confirmação:** o console do Plutonium é descartado pelo supervisor, então
  `loaded plugin` não aparece no `docker logs`. Confira a DLL na imagem:

  ```bash
  docker run --rm --entrypoint sha256sum t6-server:latest \
    /opt/plutonium/plugins/t6-gsc-utils.dll
  ```

  O SHA256 deve ser
  `3b1447de429e36f0d3acb289d3c85223a5851a84828daf6cdaf980d11c43f432`.
  Se divergir ou o arquivo faltar, refaça o build.
- **Uso:** scripts GSC em `/data/scripts`, `/shared/scripts` ou
  `/shared/mods/<nome>/scripts` podem chamar as funções fornecidas pelo plugin.
  A release adiciona utilidades como `typeof`, `jsonSerialize`, `io::*`,
  `mysql::*`, `chat::*`, `int64::*` e `httpGet`; para confirmar a carga em
  runtime, um script GSC de probe deve chamar funções do plugin e gravar um
  marcador no game log. O smoke test chama `typeof(1)`, `structSet`/`structGet`
  e `jsonSerialize` em MP e ZM e confirma `T6_GSC_UTILS_OK` no game log.
- **Flags opcionais:** `-experimental-utils` e `-debug-utils` do plugin não são
  habilitadas por esta imagem (comportamento padrão).
- **Atualização:** versão e SHA256 ficam fixados no `Dockerfile`
  (`T6_GSC_UTILS_VERSION=v3.1.1`, `T6_GSC_UTILS_SHA256=...`); para trocar de
  versão, atualize os dois `ARG` e faça rebuild.

## Healthcheck e recuperação

O supervisor publica `/run/t6/status.json` de forma atômica (`tmp` + `fsync` +
`os.replace`) com `schema_version: 1`, `state`, `reason`, `pid`, `exit_code`,
`mode`, `net_port`, `log_path`, `timeouts`, `started_at(_unix)`,
`updated_at(_unix)`, `last_heartbeat` (`at`, `at_unix`, `age_seconds`,
`sequence` ou `null`) e `map_changes`. O arquivo é reescrito a cada ~1 s mesmo
sem mudança de estado e imediatamente a cada transição.

Estados do watchdog:

- `STARTING`: aguarda o primeiro heartbeat (limite `STARTUP_TIMEOUT`).
- `HEALTHY`: heartbeat recebido dentro de `HEARTBEAT_TIMEOUT`.
- `LOADING_MAP`: `ShutdownGame:` (ou `InitGame:` estando `HEALTHY`) iniciou uma
  troca de mapa; tolerância `MAP_LOAD_TIMEOUT`; o próximo heartbeat volta a
  `HEALTHY` (a sequência GSC reinicia em 1 a cada mapa, sem falso positivo).
- `UNHEALTHY`: terminal. Motivos: `startup_timeout`, `heartbeat_timeout`,
  `map_load_timeout`, `process_exit` (saída inesperada do processo) ou
  `spawn_error` (falha ao executar o Wine). O supervisor encerra o jogo e sai com
  código `1`.
- `STOPPING`: `SIGTERM`/`SIGINT` recebido; encerramento gracioso via RCON `quit`,
  fallback `SIGTERM`/`SIGKILL` no grupo do processo e `wineserver -k`. Saída com
  código `0`.

O healthcheck (`/opt/t6/healthcheck.py`) lê **somente** `/run/t6/status.json` e
retorna sucesso (`exit 0`) para `STARTING`, `HEALTHY` e `LOADING_MAP`; retorna
falha (`exit 1`) para `STOPPING`, `UNHEALTHY`, arquivo ausente, JSON/schema
inválido, arquivo > 64 KiB, `updated_at_unix` desatualizado (> 15 s) ou no futuro
(> 5 s), ou `last_heartbeat` ausente em `HEALTHY`/`LOADING_MAP`. O Dockerfile já
declara:

```dockerfile
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD ["python3", "/opt/t6/healthcheck.py", "--status-file", "/run/t6/status.json"]
```

Consultas úteis:

```bash
docker inspect --format '{{json .State.Health}}' t6mp
docker exec t6mp cat /run/t6/status.json
docker exec t6mp python3 /opt/t6/healthcheck.py
```

Recuperação automática: use `restart: unless-stopped` e
`stop_grace_period: 30s` no Compose (já no exemplo). Quando o watchdog detecta
timeout, o processo Wine morre/congela ou o supervisor sai com código `1`, o
Docker reinicia o container; um `docker stop` encerra graciosamente e não gera
restart.

> **Importante:** o Docker Engine **não reinicia** um container apenas porque o
> `HEALTHCHECK` ficou `unhealthy`. O healthcheck serve para observabilidade e
> orquestração externa. Se o supervisor estiver travado (sem publicar status), o
> healthcheck acusará `status desatualizado`, mas o container só será reiniciado
> por intervenção externa ou se o processo morrer (aí sim `unless-stopped` atua).

## RCON, logs e rotação

- O jogo escuta RCON em `NET_PORT/udp` dentro do container (padrão `4976`). A
  porta publicada deve ser a mesma (`NET_PORT:NET_PORT/udp`); no exemplo, MP
  `4976/udp` e ZM `4977/udp`.
- O supervisor envia `rcon <senha> quit` de `127.0.0.1:<NET_PORT>` para encerramento
  gracioso, **reenviando o pacote a cada 0,5 s** durante `STOP_GRACE_PERIOD`:
  com `rcon_localhost_bypass 0`, o T6 aplica `rcon_rate_limit` (padrão 500 ms,
  faixa 0–10000; `0` desativa) por IP de origem, inclusive no loopback, e UDP
  pode perder pacotes. Por isso `rconWhitelistAdd "127.0.0.1"` (comando sem
  `set`) deve estar no CFG. O IP de origem de qualquer outro cliente (ex.:
  IW4M-Admin) também precisa estar na whitelist quando ela estiver ativa;
  clientes RCON de IPs diferentes não compartilham o rate-limit.
  (`rcon_localhost_bypass 1`, padrão do T6, ignora rate-limit e whitelist para
  loopback; os exemplos usam `0` + whitelist por segurança.)
- Log do jogo: `/data/main/logs/<arquivo>.log` (sem `FS_GAME`) ou
  `/data/mods/<nome>/logs/<arquivo>.log` (com `FS_GAME=mods/<nome>`), conforme o
  `g_log` do CFG. Exemplos no host:
  `instances/mp-1/data/main/logs/t6mp.log` e
  `instances/zm-1/data/main/logs/t6zm.log`.
- Os logs do jogo são distintos dos logs do Docker (`docker compose logs`). O
  supervisor descarta o stdout/stderr do Wine/Plutonium e mantém no Docker
  apenas suas próprias linhas `[t6-prepare]`/`[t6-supervisor]`. O
  `docker-compose.example.yml` já limita esses logs com `logging` (`json-file`,
  `max-size: 10m`, `max-file: 3`); alternativamente configure no daemon ou por
  serviço:

  ```yaml
  logging:
    driver: json-file
    options:
      max-size: "10m"
      max-file: "3"
  ```

- **Rotação do game log:** o jogo mantém o arquivo aberto em modo append. Por
  isso apenas `copytruncate` é suportado (renomear ou remover o arquivo faz o
  jogo continuar escrevendo no inode antigo e não recriar o caminho). O watchdog
  detecta truncamento (`size < offset` no mesmo inode), troca de inode e arquivo
  ausente/recriado sem confundir heartbeats antigos com atuais. Exemplo de
  `logrotate`:

  ```conf
  /srv/t6-server/linux/instances/*/data/main/logs/*.log {
      weekly
      rotate 4
      compress
      missingok
      notifempty
      copytruncate
  }
  ```

  Evite rotacionar durante partidas; o IW4M-Admin pode pular linhas gravadas
  entre o truncamento e sua próxima leitura do arquivo.

## Integração com IW4M-Admin

O IW4M-Admin é externo à imagem e opcional — o servidor funciona sem ele. O
`docker-compose.example.yml` inclui um perfil `admin` que sobe o admin oficial
compartilhado para todas as instâncias T6, com `ManualLogPath`, parser Plutonium
T6 e RCON gerados automaticamente a partir dos CFGs:

```bash
# Cada CFG precisa de rconWhitelistAdd "127.0.0.1" e "172.28.0.20"
# (IP fixo do admin na rede t6net; os exemplos já incluem).
python3 src/iw4madmin_config.py
docker compose --profile admin up -d
curl -fsS http://127.0.0.1:1624/api/information/stats >/dev/null && echo WEBFRONT_OK
```

O script gera/atualiza `instances/iw4madmin/Configuration/IW4MAdminSettings.json`
(0600) preservando configurações existentes; o serviço `iw4madmin-db-init`
inicializa o SQLite com a imagem antiga `2026.2.4.1` (contorno do bug
`_ServerId`) antes de o admin `2026.11.23.2` iniciar. O webfront é publicado em
`127.0.0.1:1624` por padrão. Para parar apenas o admin:
`docker compose stop iw4madmin`.

Os GSC da GameInterface já vêm no baseline da imagem (fixados na tag
`2026.11.23.2` e verificados por SHA256 no `Dockerfile`) e são linkados em
`/data/scripts` pelo `prepare.py` — não é necessário copiá-los pelo admin. O
bus padrão é RCON; os CFGs de exemplo ativam com
`set sv_iw4madmin_integration_enabled 1`. Se você não usa o IW4M-Admin, pode
desligar com `0`. Ao atualizar a imagem do admin, atualize também
`IW4M_ADMIN_VERSION`/`IW4M_ADMIN_SHA256` no `Dockerfile` para manter o protocolo
dos scripts compatível.

Para usar um admin externo, aponte `ManualLogPath` para o log montado `:ro`,
configure o parser e a mesma senha RCON do CFG, e adicione o IP de origem do
admin com `rconWhitelistAdd "IP"` (sem `set`). O `g_log` precisa ser único por
servidor e o heartbeat `T6_WATCHDOG_HEARTBEAT <n>` é uma linha desconhecida que o
parser ignora.

A integração foi validada com o IW4M-Admin `2026.11.23.2` real (incluindo
webfront/login, restart e `copytruncate`) e o fluxo automatizado do perfil
`admin` foi validado em 2026-12-23 (init, banco, healthcheck, webfront HTTP 200
e monitoramento de MP/ZM). A versão tem bug conhecido em instalação limpa no
SQLite e ignora o host do `Webfront.BindUrl` (escuta em todas as interfaces).
Detalhes, contorno, configuração, topologia de rede/whitelist e diagnóstico
estão em [docs/iw4madmin.md](docs/iw4madmin.md).

## Atualização e rollback

A imagem é um snapshot do Plutonium no momento do build; **não há atualização em
runtime**. Para atualizar o Plutonium:

```bash
# Opção 1: invalida o cache do estágio de download (recomendado).
docker build --build-arg PLUTONIUM_CACHE_BUST="$(date +%s)" -t t6-server:latest .

# Opção 2: rebuild completo sem cache.
docker build --no-cache -t t6-server:latest .

# Confira a revisão embutida:
docker run --rm --entrypoint cat t6-server:latest /opt/plutonium/REVISION
docker run --rm --entrypoint cat t6-server:latest /opt/plutonium/WINE_VERSION
```

Depois, recrie os containers mantendo os volumes:

```bash
docker compose up -d --force-recreate
```

- Os arquivos originais do jogo e os dados em `/data` não são alterados.
- **Rollback:** mantenha a imagem anterior com uma tag própria (ex.:
  `t6-server:r5369`) e troque `image:` no Compose para essa tag seguida de
  `docker compose up -d --force-recreate`. Volumes persistentes são preservados
  enquanto compatíveis com o esquema de baseline; os symlinks do baseline que
  não existirem mais na imagem antiga podem permanecer em `/data` (arquivos
  reais do usuário nunca são removidos).
- Fixe versões no Dockerfile (`PLUTONIUM_UPDATER_VERSION`,
  `T6SERVERCONFIGS_COMMIT`, `T6_GSC_UTILS_VERSION`, `UBUNTU_VERSION`); os
  tarballs do updater/T6ServerConfigs e a DLL do plugin são verificados por
  SHA256 no build.

## Segurança

- Processo roda como usuário sem privilégios `t6` (uid/gid 1000); `/run/t6` é
  `0700`; `/opt/plutonium` e `/opt/t6` pertencem a `root` e não são graváveis
  por `t6`. Não há Docker Socket, Redis, banco ou serviço externo.
- Prefira `SERVER_KEY_FILE` (Docker Secrets) a `SERVER_KEY`. A chave não é
  logada nem persistida em `/data`/`status.json`/`runtime.json`.
- `runtime.json` contém a senha RCON em modo `0600` e fica em `/run/t6` (camada
  efêmera do container). Não monte `/run/t6` em volume compartilhado.
- Senhas RCON ficam no CFG em `/config` (bind `:ro`). Proteja o diretório no
  host e não versione senhas reais (os exemplos usam placeholder).
- Opcionalmente, restrinja ainda mais o container com `read_only: true` e um
  `tmpfs` em `/run/t6` (o prefixo Wine ocupa ~1,7 GB, então dimensione o tmpfs
  ou mantenha a camada gravável padrão), `cap_drop: [ALL]`, `security_opt:
  [no-new-privileges:true]` e limites de CPU/memória — valide antes em teste,
  pois o Wine pode exigir mais memória.

## Testes

Testes unitários (Python stdlib, sem Docker):

```bash
python3 -m unittest discover -s tests/unit -v
```

Teste de integração nativa (Wine real + arquivos reais do BO2/Plutonium; sem
Docker). Requer um `WINEPREFIX` existente com `wineboot -i` já executado, os
arquivos do jogo e uma instalação Plutonium obtida do updater (o script cria um
workspace temporário e mescla `gamesettings/` + `recipes/mp/` do T6ServerConfigs):

```bash
python3 tests/integration/native_smoke.py \
  --game-dir /caminho/para/t6-game-server \
  --plutonium-src /caminho/para/plutonium \
  --t6sc-dir /caminho/para/T6ServerConfigs-extraido \
  --wineprefix /tmp/t6-prefix \
  --scenarios mp,zm,mod,crash
```

Cenários: `mp` (HEALTHY, RCON `status`/`map_rotate`, `LOADING_MAP`→`HEALTHY`,
sequência reiniciando em 1, `SIGTERM` gracioso, restart com log persistente e
heartbeats antigos ignorados), `zm` (heartbeat/RCON/SIGTERM), `mod`
(`FS_GAME=mods/<nome>` com scripts compartilhados da raiz e do mod, gamesettings
compartilhado e log em `/data/mods/<nome>/logs`), `crash` (`SIGKILL` no processo
Wine → `UNHEALTHY/process_exit`, saída 1, sem processos Wine remanescentes).

Benchmark de boot e reinício de mapa (Docker + `game/` reais; cria e remove
containers temporários, sem tocar no Compose/instâncias locais):

```bash
python3 tests/integration/boot_benchmark.py --runs 5 --output /tmp/boot-bench.json
```

Ele usa `tests/integration/boot_benchmark.gsc` (`T6_BENCH_MAIN`/`T6_BENCH_INIT`)
e os mapas `mp_turbine`/`tdm` e `zm_transit`/`zclassic`; resultados e
metodologia em [docs/hosts-e-desempenho.md](docs/hosts-e-desempenho.md).

O plugin foi validado separadamente com uma cópia nativa do Plutonium contendo
`plugins/t6-gsc-utils.dll` e um script GSC de probe via `/shared/scripts`
(`/tmp/opencode/t6-gsc-utils-probe.log`, `EXIT=0`, cenário MP): o supervisor
mostra `loaded plugin "t6-gsc-utils" (t6-gsc-utils.dll)!` e o game log registra
`T6_GSC_UTILS_OK`.

Validado em Linux (imagem `t6-server:latest`, 2,86 GB, revisão Plutonium 5369,
WineHQ Stable 11.0.0.0~noble-1 / `wine-11.0`, plugin `t6-gsc-utils` v3.1.1):

- MP (bind `/data`) e ZM (named volume) simultâneos, ambos `healthy` pelo
  healthcheck Docker e CLI, uid/gid 1000;
- `/game`, `/config` e `/shared` montados `:ro` reais (escrita recusada) e
  `/data` gravável; `check_image` sem updater nem arquivos originais do BO2;
- `plugins/t6-gsc-utils.dll` presente com o SHA256 esperado e somente leitura;
  `loaded plugin "t6-gsc-utils" (t6-gsc-utils.dll)!` no console de MP e ZM
  (visível nos logs Docker à época; hoje o console é descartado); script
  compartilhado chamando funções do plugin grava `T6_GSC_UTILS_OK` nos dois game
  logs;
- `gamesettings`/recipes do baseline aplicados, scripts compartilhados e
  heartbeat GSC em execução;
- RCON por loopback e pela porta publicada (origem gateway aceita após
  `rconWhitelistAdd`; antes, recusada);
- `docker stop` gracioso (exit 0, `STOPPING`, RCON `quit`, sem processos Wine
  remanescentes), restart preservando `/data` e novo heartbeat, e restart
  automático após `SIGKILL` no Wine (`RestartCount=1` → `HEALTHY`);
- `NET_PORT=4980` em container real (`LAN_MODE=1`, `14980:4980/udp`):
  `status.json` com `net_port: 4980`, RCON por loopback em `4980` (e sem
  resposta em `4976`) e pela porta publicada do host, `porta=4980` no log,
  `docker stop` gracioso e rejeição de `NET_PORT=3074` no preflight
  (evidências em `/tmp/opencode/t6-port-test/evidence/`).

## Limitações e pendências

- **Master server / portas publicadas (B2 parcial):** a listagem online com
  chave real foi validada para MP e ZM; o master anuncia a porta interna
  (`net_port`, definida por `NET_PORT`), então o modo online exige mapeamento
  1:1 (`NET_PORT:NET_PORT/udp`). Remapeamento (`4977:4976/udp`) só é válido em
  LAN. Várias instâncias online no mesmo IP exigem `NET_PORT` distintos (o
  Compose de exemplo usa `T6MP_NET_PORT=4976` e `T6ZM_NET_PORT=4977`). A
  conexão de jogadores externos e o RCON externo não puderam ser testados sem
  IP público (CGNAT).
- **IW4M-Admin (B3 validado em 2026-12-20):** testado com o `2026.11.23.2` real
  em ambiente descartável (logs por `ManualLogPath`, RCON pela porta publicada
  vista como gateway `172.28.0.1`, parser T6, heartbeat sem ruído, comandos do
  console do webfront, login Owner, restart com log existente, `copytruncate` e
  servidores `HEALTHY` com o admin parado). Ressalvas: não houve cliente de jogo
  real conectado (eventos de jogador e criação do Owner foram simulados por
  linhas de log); nessa versão o host do `Webfront.BindUrl` é ignorado e o
  webfront escuta em todas as interfaces (restrinja por firewall/VPN); instalação
  limpa pode exigir o contorno do bug de SQLite (issue #421). Ver
  [docs/iw4madmin.md](docs/iw4madmin.md).
- **Hosts e armazenamento:** a imagem é um container Linux AMD64 e roda em host
  Linux nativo (Docker Engine sobre ext4/xfs) e em host Windows via WSL2 com
  containers Linux (Docker Desktop backend WSL 2 ou Docker Engine dentro do
  WSL2), mantendo projeto, jogo e dados no ext4 do WSL2. Bind mounts diretos de
  `C:\`/`/mnt/c` para `/game` ou `/data`, containers Windows, imagem nativa
  Windows e Wine no host não são suportados (desempenho e semântica de
  permissões/symlinks). Ver
  [docs/hosts-e-desempenho.md](docs/hosts-e-desempenho.md) e o
  [guia de início](../README.md#começando-com-host-windows-wsl2).
- O jogo também abre `3074/udp` internamente; o Compose publica essa porta em
  portas distintas por instância (`3074`, `3075`). Na API do master só é
  anunciada a porta do jogo (`NET_PORT`); o uso externo de `3074/udp` não foi
  validado (mantido publicado por precaução).
- `network_mode: host` não é suportado no Compose padrão (conflito de portas
  entre instâncias, principalmente `3074/udp` e `NET_PORT/udp`).
- Não há rotação por rename/unlink do game log em execução; use `copytruncate`.
- Symlinks do baseline em `/data` parecem “pendurados” vistos do host.
- Healthcheck `unhealthy` isoladamente não reinicia o container no Docker.
- A porta do jogo/RCON é configurável por `NET_PORT` (padrão `4976/udp`; faixa
  1024–65535, exceto 3074). Em modo online, publique sempre
  `NET_PORT:NET_PORT/udp`; o socket Demonware `3074/udp` não é configurável.
- **Plugin `t6-gsc-utils`:** versão fixada em `v3.1.1` (última release com
  asset binário; tags posteriores sem release não foram usadas). As funções
  verificadas em execução foram `typeof`, `structSet`/`structGet` e
  `jsonSerialize`; as demais utilidades (`io::*`, `mysql::*`, `chat::*`,
  `int64::*`, `httpGet`) não foram exercitadas nos testes. Flags opcionais
  `-experimental-utils`/`-debug-utils` não são habilitadas.
- Rebuild com `PLUTONIUM_CACHE_BUST`/`--no-cache` e rollback por tag são
  mecanismos documentados; o build inicial foi validado sem reexecutar esse
  ciclo.

## Documentação adicional

- [docs/iw4madmin.md](docs/iw4madmin.md) — IW4M-Admin externo, `ManualLogPath`,
  RCON, whitelist e topologias Docker.
- [docs/hosts-e-desempenho.md](docs/hosts-e-desempenho.md) — hosts suportados
  (Linux e Windows/WSL2), por que usar armazenamento local, layout, rede e
  desempenho.
- [docs/troubleshooting.md](docs/troubleshooting.md) — diagnóstico de build,
  preflight, permissões, watchdog, RCON, portas, logs e limpeza.
- [docs/validacao-windows.md](docs/validacao-windows.md) — roteiro para validar
  a imagem em host Windows (WSL2) com Docker Desktop ou Docker Engine dentro do
  WSL2, incluindo critérios de aprovação e relatório de resultados.
- [PLAN.md](PLAN.md) — decisões, resultados experimentais e registro de
  progresso do projeto.
