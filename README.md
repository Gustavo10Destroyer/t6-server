# t6-server — Plutonium T6 Dedicated Server em Docker

Servidores dedicados de **Call of Duty: Black Ops II (Plutonium T6)** —
**Multiplayer (`t6mp`)** e **Zombies (`t6zm`)** — em containers Linux com Wine
headless. Deploy fácil, configuração reproduzível e manutenção simplificada:
uma única imagem para os dois modos, com watchdog, healthcheck, RCON com
whitelist e recuperação automática.

A imagem é **Linux AMD64** e roda tanto em **host Linux** (Docker Engine)
quanto em **host Windows** via **WSL2** (containers Linux). Não há vertente
Windows nativa nem Wine instalado no host.

## O que vem pronto

- **Uma imagem para MP e ZM** (`T6_MODE=t6mp|t6zm`), com Plutonium e o plugin
  [`t6-gsc-utils`](https://github.com/alicealys/t6-gsc-utils) v3.1.1 baixados no
  build e verificados por SHA256.
- **Compose de exemplo** com duas instâncias independentes (MP e ZM), mesma
  imagem, portas 1:1 via `NET_PORT`, `restart: unless-stopped`, parada graciosa
  e limites de log.
- **Supervisor + watchdog** por heartbeat GSC no game log (sem RCON), estados
  `STARTING`/`HEALTHY`/`LOADING_MAP`/`UNHEALTHY`/`STOPPING`, `HEALTHCHECK`
  Docker e recuperação pós-crash.
- **RCON seguro**: senha obrigatória, whitelist explícita e porta configurável
  (`NET_PORT`, padrão `4976`; em modo online publique `NET_PORT:NET_PORT/udp`).
- **Volumes externos**: arquivos originais do BO2 (`/game`), CFGs (`/config`) e
  recursos compartilhados (`/shared`) somente leitura; `/data` persistente e
  independente por instância.
- **Integração opcional com IW4M-Admin** via perfil `admin` do Compose, com
  geração automática de `ManualLogPath`, RCON e parser Plutonium T6.

Arquivos originais do jogo, chaves e senhas **não** são versionados nem
incluídos na imagem.

## Requisitos

- **Host Linux:** Docker Engine + Docker Compose v2, disco local (ext4/xfs) com
  espaço livre para imagem, dados e logs.
- **Host Windows:** Windows 10/11 com WSL2 (Ubuntu) e containers **Linux** —
  Docker Desktop (backend WSL 2 + WSL Integration) ou Docker Engine + Compose
  dentro do WSL2. Mantenha projeto, jogo e dados no filesystem do WSL2
  (`~/t6-server`), não em `C:\`/`/mnt/c` (ver
  [docs/hosts-e-desempenho.md](linux/docs/hosts-e-desempenho.md)).
- **Arquivos originais do BO2 (PC)** para montar em `./game`: `binkw32.dll`,
  `localization_mp.txt`, `localization_zm.txt` e os fastfiles MP/ZM de
  `zone/all` e `zone/english` (`scripts/deploy_game.py` copia só esse
  subconjunto, ~1,7 GB). Não fazem parte do repositório nem da imagem.
- **Portas UDP livres** no host (exemplo): `4976/udp` e `3074/udp` (MP),
  `4977/udp` e `3075/udp` (ZM).
- **Disco:** ~3 GB para a imagem, alguns GB para cache de build, ~2 GB por
  container para o `WINEPREFIX` efêmero e espaço para `/data` e logs.

## Estrutura do repositório

```text
t6-server/
├── README.md          # visão geral e guias de início (Linux e Windows)
├── .gitattributes     # normaliza finais de linha (LF) em qualquer host
├── .gitignore
└── linux/             # imagem, Compose, fontes, testes, exemplos e docs
    ├── Dockerfile
    ├── docker-compose.example.yml
    ├── config-examples/
    ├── src/
    ├── scripts/       # deploy do jogo, init do SQLite do IW4M-Admin e limpeza de demos
    ├── docs/
    ├── tests/
    ├── README.md      # referência detalhada
    └── PLAN.md        # decisões e registro de validação
```

Todos os comandos deste guia são executados dentro de `linux/`.

## Estrutura de pastas e configuração manual

Este é um exemplo de layout para duas instâncias independentes, **MP** e **ZM**.
Os diretórios `game/`, `instances/`, `demos/`, `shared/` e `secrets/` ficam fora
do Git; apenas `config-examples/`, `docker-compose.example.yml` e os scripts do
projeto são versionados.

```text
t6-server/
└── linux/
    ├── docker-compose.yml              # criado a partir do example (local)
    ├── .env                            # opcional: T6MP_NET_PORT/T6ZM_NET_PORT
    ├── game/                           # cópia original do BO2 (:ro)
    │   ├── binkw32.dll
    │   ├── localization.txt
    │   ├── zone/
    │   │   ├── all/*.ff
    │   │   └── english/*.ff
    │   └── ...
    ├── demos/                          # demos externas, graváveis por uid 1000
    │   ├── mp-1/                       # bind rw em /data/demos do MP
    │   └── zm-1/                       # bind rw em /data/demos do ZM
    ├── shared/                         # opcional (:ro)
    │   ├── scripts/
    │   ├── gamesettings/
    │   └── mods/
    │       └── meu_mod/
    ├── secrets/                        # opcional, somente modo online
    │   ├── t6_server_key_mp.key
    │   └── t6_server_key_zm.key
    └── instances/
        ├── mp-1/
        │   ├── config/
        │   │   └── server.cfg          # vira /config/server.cfg (:ro)
        │   └── data/                   # vira /data (:rw)
        │       └── main/logs/t6mp.log  # criado no boot do jogo
        ├── zm-1/
        │   ├── config/
        │   │   └── server.cfg
        │   └── data/
        │       └── main/logs/t6zm.log  # criado no boot do jogo
        # Opcional, criado ao usar o perfil admin:
        └── iw4madmin/
            ├── Configuration/IW4MAdminSettings.json  # gerado (0600)
            └── Database/                             # SQLite persistente
```

Você só precisa criar `instances/<id>/config/`, `instances/<id>/data/` e
`demos/<id>/`; o entrypoint cria os subdiretórios e symlinks do baseline dentro
de `/data` (`scripts/`, `gamesettings/`, `recipes/`, `mods/`, `main/logs/`
etc.). O jogo enxerga `/data` como `storage/t6`. As demos ficam no bind externo
`demos/<id>` montado gravável em `/data/demos`; o serviço `demos-prune` do
exemplo remove demos com mais de 14 dias — detalhes em
[linux/README.md](linux/README.md#demos-externas-e-retenção).

### O que cada pasta vira no container

| Pasta no host (dentro de `linux/`) | Container | Modo | Conteúdo |
|---|---|---|---|
| `./game/` | `/game` | `:ro` | Arquivos originais do BO2 (`binkw32.dll`, `zone/all/*.ff`, `zone/english/*.ff` etc.). |
| `./instances/mp-1/config/` | `/config` | `:ro` | CFG da instância (`server.cfg`). |
| `./instances/mp-1/data/` | `/data` | `:rw` | Storage persistente: logs, scripts, gamesettings, recipes, mods etc. |
| `./instances/zm-1/config/` | `/config` | `:ro` | CFG da instância ZM. |
| `./instances/zm-1/data/` | `/data` | `:rw` | Storage persistente da instância ZM. |
| `./demos/mp-1/` | `/data/demos` | `:rw` | Demos gravadas pelo servidor MP, externalizadas no host/WSL. |
| `./demos/zm-1/` | `/data/demos` | `:rw` | Demos gravadas pelo servidor ZM, externalizadas no host/WSL. |
| `./shared/` | `/shared` | `:ro` | Scripts/gamesettings/mods compartilhados entre instâncias (opcional). |
| `./secrets/` | `/run/secrets/` | `:ro` | Chaves do Plutonium via Docker Secrets (somente online). |

Cada instância precisa de seu próprio `config/server.cfg` e de seu próprio
`data/`; nunca compartilhe `/data` entre MP e ZM. O nome `instances/mp-1` é só
um exemplo: você pode usar `instances/principal`, `instances/zm-eventos` etc.,
desde que ajuste os caminhos no Compose/`docker run`.

### Passo a passo manual

#### 1. Crie o layout e copie os CFGs de exemplo

No Linux ou no terminal do Ubuntu (WSL), dentro de `linux/`:

```bash
git clone https://github.com/Gustavo10Destroyer/t6-server.git
cd t6-server/linux

mkdir -p instances/mp-1/config instances/mp-1/data \
         instances/zm-1/config instances/zm-1/data \
         demos/mp-1 demos/zm-1 \
         shared/scripts shared/gamesettings shared/mods game
cp config-examples/t6mp.cfg instances/mp-1/config/server.cfg
cp config-examples/base_dedicated_mp.cfg instances/mp-1/config/
cp config-examples/t6zm.cfg instances/zm-1/config/server.cfg
cp config-examples/base_dedicated_zm.cfg instances/zm-1/config/
cp docker-compose.example.yml docker-compose.yml
```

No Windows, faça isso **dentro do WSL** (`~/t6-server/linux`), não em `C:\`.
Pelo Explorer/VS Code, a pasta aparece em
`\\wsl$\Ubuntu-24.04\home\<usuario>\t6-server\linux`.

#### 2. Coloque os arquivos originais do BO2 em `game/`

Use o script de deploy para copiar somente o necessário para o servidor
(`binkw32.dll`, `localization_mp.txt`, `localization_zm.txt` e os fastfiles
MP/ZM de `zone/all` e `zone/english`). Ele ignora `.ipak`, campanha, outras
línguas e as pastas `sound/`, `video/`, `players/` etc., reduzindo o jogo de
~17 GB para ~1,7 GB:

```bash
# Linux/WSL, a partir de linux/; o container monta ./game somente leitura
python3 scripts/deploy_game.py /caminho/do/bo2
```

No Windows/WSL, se o jogo estiver em `D:\SteamLibrary\...`:

```bash
python3 scripts/deploy_game.py "/mnt/d/SteamLibrary/steamapps/common/Call of Duty Black Ops II"
# ou informe o caminho do Windows (convertido via wslpath):
python3 scripts/deploy_game.py 'D:\SteamLibrary\steamapps\common\Call of Duty Black Ops II'
```

O script usa staging e se recusa a substituir um `game/` não vazio sem
`--force`; use `--dry-run` para ver quantos arquivos e quanto seria copiado.
Execute-o a partir do clone no WSL (`~/t6-server/linux`): o destino padrão é
`./game` no próprio clone, e destinos em `/mnt/...` são recusados.

Confira o mínimo esperado:

```bash
test -f game/binkw32.dll && echo binkw32=OK
find game/zone/all -maxdepth 1 -name '*.ff' | wc -l
find game/zone/english -maxdepth 1 -name '*.ff' | wc -l
```

#### 3. Edite os CFGs de cada instância

Edite `instances/mp-1/config/server.cfg` e
`instances/zm-1/config/server.cfg`. Cada `server.cfg` é a configuração primária
da instância e começa com `exec base_dedicated_mp.cfg` ou
`exec base_dedicated_zm.cfg`: o base (copiado para `config/` junto com o
`server.cfg`) fornece defaults genéricos ativos, e o `server.cfg` os sobrescreve
em seguida. O supervisor copia o base de `/config` para `/data` no início para o
`exec` relativo do jogo funcionar; por isso o base não deve conter
`g_log`/`rcon_*`/whitelist ativos (essas linhas ficam no CFG primário e são
validadas pelo preflight). Os campos obrigatórios/importantes do `server.cfg`
são:

```cfg
set sv_hostname "T6 MP Exemplo"
set g_log "logs/t6mp.log"
set g_logSync 2
set rcon_password "TROQUE-ESTA-SENHA"
set rcon_localhost_bypass 0
rconWhitelistAdd "127.0.0.1"
rconWhitelistAdd "172.28.0.1"
set sv_maprotation "execgts tdm.cfg map mp_turbine"
```

- Use um `g_log` **único por instância** (`logs/t6mp.log` no MP,
  `logs/t6zm.log` no ZM); o arquivo final fica em
  `instances/<id>/data/main/logs/<arquivo>`.
- `rcon_password` não pode ficar vazio; os exemplos usam um placeholder.
- `rconWhitelistAdd` é um **comando** (sem `set`). O IP `172.28.0.1` é o
  gateway fixo da rede `t6net` do Compose de exemplo; se você usar outra rede,
  ajuste ou remova esse IP e adicione os IPs autorizados.
- `g_logSync 2` é obrigatório para o watchdog detectar o heartbeat.
- O CFG de ZM usa `zclassic`/`zm_transit` e `logs/t6zm.log`.

#### 4. Ajuste permissões e recursos opcionais

O container roda como uid/gid `1000`. Em Linux/WSL (ext4), dê escrita ao
`/data` e às demos externas de cada instância:

```bash
sudo chown -R 1000:1000 instances/mp-1/data instances/zm-1/data demos
```

`game/`, `config/` e `shared/` só precisam ser legíveis (normalmente
`0755`/`0644`). Opcionalmente, coloque scripts, gamesettings ou mods em
`shared/`; eles aparecem em `/shared` somente leitura e são ligados em `/data`
sem sobrescrever arquivos seus.

Para modo online, crie `secrets/` fora do Git e proteja as chaves:

```bash
mkdir -p secrets && chmod 700 secrets
# copie a chave para secrets/t6_server_key_mp.key (e/ou ..._zm.key)
chmod 600 secrets/*.key
```

#### 5. Construa a imagem

Ainda em `linux/`:

```bash
docker compose -f docker-compose.example.yml config >/dev/null && echo COMPOSE_OK
docker compose build
```

Isso gera a imagem `t6-server:latest` (ou use
`docker build -t t6-server:latest .`). O primeiro build baixa o Plutonium, o
plugin e as dependências do Wine; builds seguintes usam cache.

#### 6. Configure e suba o container

**Opção A — Compose (recomendado):** edite o `docker-compose.yml` copiado. Para
cada serviço, ajuste `container_name`, `environment`, `ports` e `volumes` ao
layout escolhido. Exemplo do serviço MP:

```yaml
services:
  t6mp:
    image: t6-server:latest
    container_name: t6mp
    restart: unless-stopped
    stop_grace_period: 30s
    environment:
      T6_MODE: t6mp
      SERVER_CFG: server.cfg
      NET_PORT: "4976"
      LAN_MODE: "1"
    ports:
      - "4976:4976/udp"
      - "3074:3074/udp"
    volumes:
      - ./game:/game:ro
      - ./instances/mp-1/config:/config:ro
      - ./instances/mp-1/data:/data
      - type: bind
        source: ./demos/mp-1
        target: /data/demos
        bind:
          create_host_path: false
      - ./shared:/shared:ro
    networks:
      - t6net
```

Mantenha a rede `t6net` com gateway `172.28.0.1` se o CFG usar
`rconWhitelistAdd "172.28.0.1"`; para o ZM use `T6_MODE: t6zm`,
`NET_PORT: "4977"`, `instances/zm-1/...` e portas `4977:4977/udp` +
`3075:3074/udp`. Depois:

```bash
docker compose config >/dev/null && echo COMPOSE_OK
docker compose up -d
docker compose ps
```

**Opção B — `docker run` manual (sem Compose):** crie a rede com o mesmo
gateway usado no CFG e rode uma instância por container:

```bash
docker network create --subnet 172.28.0.0/24 --gateway 172.28.0.1 t6net 2>/dev/null || true

docker run -d --name t6mp \
  --restart unless-stopped \
  --stop-timeout 30 \
  --network t6net \
  -e T6_MODE=t6mp \
  -e SERVER_CFG=server.cfg \
  -e NET_PORT=4976 \
  -e LAN_MODE=1 \
  -p 4976:4976/udp \
  -p 3074:3074/udp \
  -v "$PWD/game:/game:ro" \
  -v "$PWD/instances/mp-1/config:/config:ro" \
  -v "$PWD/instances/mp-1/data:/data" \
  -v "$PWD/demos/mp-1:/data/demos" \
  -v "$PWD/shared:/shared:ro" \
  t6-server:latest
```

Para subir o ZM manualmente, repita trocando `--name t6zm`,
`-e T6_MODE=t6zm`, `-e NET_PORT=4977`, as portas para `-p 4977:4977/udp` e
`-p 3075:3074/udp`, e os volumes para `instances/zm-1/config` e
`instances/zm-1/data`, `demos/zm-1:/data/demos`. Se não usar a rede `t6net`
acima, ajuste o `rconWhitelistAdd` do CFG para o gateway da rede usada.

As demos ficam no host/WSL em `demos/<id>` (fora dos containers); o serviço
`demos-prune` do Compose de exemplo as limpa a cada 24 h com retenção padrão de
14 dias. Sem o serviço, rode `python3 scripts/prune_demos.py --root demos
--days 14` periodicamente. Use `--dry-run --verbose` para conferir sem apagar.

#### 7. Verifique, pare e reinicie

```bash
docker compose ps
docker inspect --format '{{.State.Health.Status}}' t6mp t6zm
docker compose logs -f --tail=100 t6mp
```

O primeiro boot leva alguns segundos (Wine + carregamento do mapa); o
`HEALTHCHECK` tem `start-period=60s`. Quando os containers estiverem
`healthy`, os logs do jogo estarão em:

```text
instances/mp-1/data/main/logs/t6mp.log
instances/zm-1/data/main/logs/t6zm.log
```

Parada graciosa e nova subida:

```bash
docker compose stop
docker compose up -d
# com docker run manual: docker stop t6mp && docker start t6mp
```

#### 8. Criar uma segunda instância do mesmo modo

Para adicionar, por exemplo, um segundo MP, duplique a estrutura e ajuste os
pontos únicos:

```text
instances/mp-2/
├── config/server.cfg      # g_log "logs/t6mp2.log", sv_hostname próprio
└── data/
```

No serviço/container novo, use `container_name: t6mp-2`, `NET_PORT` diferente
(ex.: `4980`), portas `4980:4980/udp` e `3076:3074/udp`, e os volumes
apontando para `instances/mp-2/config` e `instances/mp-2/data`. Nunca reutilize
o mesmo `NET_PORT`, o mesmo `container_name`, o mesmo log ou o mesmo `/data`
entre instâncias.

## Começando com host Linux

### 1. Clone e crie o layout

```bash
git clone https://github.com/Gustavo10Destroyer/t6-server.git
cd t6-server/linux

cp docker-compose.example.yml docker-compose.yml
mkdir -p instances/mp-1/config instances/mp-1/data \
         instances/zm-1/config instances/zm-1/data \
         demos/mp-1 demos/zm-1 shared game
cp config-examples/t6mp.cfg instances/mp-1/config/server.cfg
cp config-examples/base_dedicated_mp.cfg instances/mp-1/config/
cp config-examples/t6zm.cfg instances/zm-1/config/server.cfg
cp config-examples/base_dedicated_zm.cfg instances/zm-1/config/
```

### 2. Copie os arquivos originais do BO2

Use o script de deploy para copiar somente os arquivos necessários do BO2 para
`./game` (somente leitura no container; ~1,7 GB, sem `.ipak`, campanha, áudio ou
vídeo):

```bash
python3 scripts/deploy_game.py /caminho/do/bo2
# --dry-run apenas calcula; --force substitui um game/ existente
```

### 3. Ajuste os CFGs e as permissões

- Edite `instances/mp-1/config/server.cfg` e `instances/zm-1/config/server.cfg`:
  troque `rcon_password` (os exemplos usam `ALTERE-ESTA-SENHA-RCON`) e ajuste
  `sv_maprotation` e demais opções.
- O container roda como uid/gid `1000`; em disco Linux, ajuste o `/data` e as
  demos externas:

```bash
sudo chown -R 1000:1000 instances/mp-1/data instances/zm-1/data demos
```

- Opcional: coloque scripts, mods ou `gamesettings` compartilhados em `shared/`.

### 4. Construa a imagem e suba as instâncias

```bash
docker compose up -d --build
docker compose ps
docker inspect --format '{{.State.Health.Status}}' t6mp t6zm
docker compose logs -f --tail=100 t6mp
```

O primeiro boot inicializa o prefixo Wine (~1,7 GB em `/run/t6`) e leva alguns
segundos até o primeiro heartbeat; o `HEALTHCHECK` tem `start-period=60s`.
Quando os containers estiverem `healthy`, o jogo e o RCON respondem em
`UDP 4976` (MP) e `UDP 4977` (ZM). Os game logs ficam em
`instances/mp-1/data/main/logs/t6mp.log` e
`instances/zm-1/data/main/logs/t6zm.log`.

Para encerrar de forma graciosa e subir de novo:

```bash
docker compose stop
docker compose up -d
```

### 5. Firewall (LAN/online)

Se o host usa firewall, libere as portas UDP que serão acessadas por outros
dispositivos (exemplo com `ufw`):

```bash
sudo ufw allow 4976/udp
sudo ufw allow 3074/udp
sudo ufw allow 4977/udp
sudo ufw allow 3075/udp
```

## Começando com host Windows (WSL2)

A imagem é um container Linux; no Windows ela roda dentro do **WSL2**. Não use
containers Windows nem clone o projeto em `C:\` para montá-lo via `/mnt/c`: o
filesystem compartilhado é lento para o jogo e tem semântica diferente de
permissões e symlinks. Mantenha tudo no filesystem Linux do WSL2
(`~/t6-server`).

> **Roteiro de validação em Windows:** para executar e registrar a validação
> prática deste guia em uma máquina Windows real (Docker Desktop e/ou Docker
> Engine no WSL2, bind mounts, firewall, RCON, online), use
> [linux/docs/validacao-windows.md](linux/docs/validacao-windows.md).

### 1. Instale o WSL2 com Ubuntu

No PowerShell como Administrator:

```powershell
wsl --install -d Ubuntu
```

Reinicie o PC se solicitado, abra o Ubuntu e conclua a criação do usuário.
Confirme que a distro está em WSL 2:

```powershell
wsl -l -v
```

### 2. Escolha como rodar containers Linux

**Opção A — Docker Desktop (recomendado para LAN/online):**

1. Instale o Docker Desktop e abra-o.
2. Em **Settings > General**, mantenha **Use WSL 2 based engine**.
3. Em **Settings > Resources > WSL Integration**, habilite a distro Ubuntu.
4. Clique em **Apply & Restart**. O Docker Desktop precisa estar rodando antes
   de usar os comandos no terminal do Ubuntu.

> Se o seu Docker Desktop usar o engine **Docker VMM**, ele não permite bind
> mount de caminhos dentro do WSL (`~/...`); nesse caso use o engine WSL 2 ou
> a opção B.

**Opção B — Docker Engine dentro do WSL2 (sem Docker Desktop):**

No terminal do Ubuntu:

```bash
sudo apt update
sudo apt install -y git docker.io docker-compose-v2
sudo usermod -aG docker "$USER"
```

Feche e reabra o terminal (ou rode `newgrp docker`). Para o serviço iniciar
sozinho com o WSL, habilite o `systemd` em `/etc/wsl.conf`:

```bash
sudo tee /etc/wsl.conf >/dev/null <<'EOF'
[boot]
systemd=true
EOF
```

Depois execute `wsl --shutdown` no PowerShell e reabra o Ubuntu. Se o daemon
não estiver ativo, inicie com `sudo service docker start`. Confirme em qualquer
uma das opções que o Docker responde no Ubuntu:

```bash
docker version
docker compose version
```

Para que outros dispositivos da LAN ou da internet alcancem as portas UDP com
a opção B, habilite a rede espelhada do WSL2 (Windows 11) em
`C:\Users\<usuario>\.wslconfig` e reinicie o WSL com `wsl --shutdown`:

```ini
[wsl2]
networkingMode=mirrored
```

No Windows 10, prefira a opção A para publicar as portas UDP no host.

### 3. Prepare e suba o servidor no Ubuntu (WSL)

No terminal do Ubuntu (instale o `git` se necessário com
`sudo apt install -y git`):

```bash
git clone https://github.com/Gustavo10Destroyer/t6-server.git ~/t6-server
cd ~/t6-server/linux

cp docker-compose.example.yml docker-compose.yml
mkdir -p instances/mp-1/config instances/mp-1/data \
         instances/zm-1/config instances/zm-1/data \
         demos/mp-1 demos/zm-1 shared game
cp config-examples/t6mp.cfg instances/mp-1/config/server.cfg
cp config-examples/base_dedicated_mp.cfg instances/mp-1/config/
cp config-examples/t6zm.cfg instances/zm-1/config/server.cfg
cp config-examples/base_dedicated_zm.cfg instances/zm-1/config/
```

Copie os arquivos originais do BO2 do disco do Windows para o WSL2 (cópia
única e reduzida; depois o jogo roda em disco Linux):

```bash
python3 scripts/deploy_game.py "/mnt/c/caminho/para/bo2"
# ou: python3 scripts/deploy_game.py 'C:\caminho\para\bo2'
```

Edite os CFGs em `instances/*/config/server.cfg` (troque a senha RCON e o
`sv_maprotation`), ajuste as permissões e suba:

```bash
sudo chown -R 1000:1000 instances/mp-1/data instances/zm-1/data demos
docker compose up -d --build
docker compose ps
docker inspect --format '{{.State.Health.Status}}' t6mp t6zm
docker compose logs -f --tail=100 t6mp
```

### 4. Acesse arquivos e logs pelo Windows

No Ubuntu, `explorer.exe .` abre o Explorer na pasta atual. Você também pode
usar `\\wsl$\Ubuntu\home\<usuario>\t6-server\linux` no Explorer ou no VS Code
(extensão WSL). Os game logs ficam em
`instances/mp-1/data/main/logs/t6mp.log` e
`instances/zm-1/data/main/logs/t6zm.log`. As demos gravadas ficam em
`demos/mp-1/` e `demos/zm-1/` (aparecem no Explorer em
`\\wsl$\Ubuntu-24.04\home\<usuario>\t6-server\linux\demos`). Edite CFGs
preferencialmente com finais de linha LF; não mova o projeto para `C:\` depois
de configurado.

### 5. Firewall do Windows (LAN/online)

Em PowerShell como Administrator, libere as portas UDP de entrada:

```powershell
New-NetFirewallRule -DisplayName "t6-server UDP" -Direction Inbound -Action Allow -Protocol UDP -LocalPort 4976,4977,3074,3075
```

- **LAN:** outros jogadores conectam ao IP do Windows na porta `4976/udp`
  (MP) ou `4977/udp` (ZM).
- **Online:** faça port forwarding no roteador da porta `NET_PORT/udp`
  (`4976` para MP, `4977` para ZM no exemplo) para o IP do Windows. O host
  precisa de IP público (não funciona atrás de CGNAT).
- Se o RCON pela porta publicada não responder, veja o IP de origem registrado
  no console do jogo (`Rcon from <IP>` em `instances/<id>/data/main/console_mp.log`
  ou `console_zm.log`; com `FS_GAME`, sob `data/mods/<nome>/`) e adicione-o com
  `rconWhitelistAdd "<IP>"` no CFG.

## Modo online (resumo)

O Compose de exemplo sobe em **LAN** (`LAN_MODE=1`, `-lan`, sem anúncio no
master). Para produção online:

1. Gere sua chave em `platform.plutonium.pw` e salve-a em um arquivo fora do
   repositório.
2. No `docker-compose.yml`, troque `LAN_MODE: "1"` por `LAN_MODE: "0"` e
   descomente `SERVER_KEY_FILE` e o bloco `secrets:` do serviço e do topo do
   arquivo, apontando para o arquivo da chave.
3. Mantenha o mapeamento 1:1 (`NET_PORT:NET_PORT/udp`): o master do Plutonium
   anuncia a porta interna (`net_port`), não a porta remapeada no host.
4. Recrie os containers: `docker compose up -d --force-recreate`.

`SERVER_KEY` (variável de ambiente) também funciona, mas é menos seguro.
Nunca versione chaves ou senhas reais. Detalhes, regras de preflight e
limitações em [linux/README.md](linux/README.md#modo-online-master-server).

## IW4M-Admin opcional

O `docker-compose.example.yml` traz o perfil `admin`, que sobe um IW4M-Admin
compartilhado para todas as instâncias T6:

```bash
# CFGs com rconWhitelistAdd "127.0.0.1" e "172.28.0.20"
python3 src/iw4madmin_config.py
docker compose --profile admin up -d
curl -fsS http://127.0.0.1:1624/api/information/stats >/dev/null && echo WEBFRONT_OK
```

O script gera `instances/iw4madmin/Configuration/IW4MAdminSettings.json` (0600)
preservando ajustes existentes e mantendo `Servers` sincronizado com o Compose.
O serviço `iw4madmin-db-init` inicializa o SQLite com a imagem `2026.2.4.1`
antes do admin `2026.11.23.2`, contornando o bug `_ServerId` de banco novo. A
imagem também traz os GSC da GameInterface no baseline; os CFGs de exemplo
ativam com `set sv_iw4madmin_integration_enabled 1` (use `0` se não usar o
admin). Para parar apenas o admin: `docker compose stop iw4madmin`. Detalhes em
[linux/docs/iw4madmin.md](linux/docs/iw4madmin.md).

## Documentação

- [linux/README.md](linux/README.md) — referência completa: arquitetura,
  variáveis, volumes, CFG, `FS_GAME`, plugin, healthcheck, RCON, logs,
  atualização, segurança e testes.
- [linux/docs/hosts-e-desempenho.md](linux/docs/hosts-e-desempenho.md) — hosts
  suportados (Linux e Windows/WSL2), layout de armazenamento, rede e
  desempenho.
- [linux/docs/iw4madmin.md](linux/docs/iw4madmin.md) — integração com
  IW4M-Admin, incluindo o perfil `admin` automatizado (`ManualLogPath`, RCON,
  whitelist, init do SQLite e topologias Docker).
- [linux/docs/troubleshooting.md](linux/docs/troubleshooting.md) — diagnóstico
  de build, preflight, permissões, watchdog, RCON, portas, logs e limpeza.
- [linux/docs/validacao-windows.md](linux/docs/validacao-windows.md) — roteiro
  de validação prática em host Windows (WSL2), com testes, critérios e
  relatório de resultados.
- [linux/PLAN.md](linux/PLAN.md) — decisões, resultados experimentais e
  registro de progresso.

## Desenvolvimento e testes

Dentro de `linux/`:

```bash
python3 -m unittest discover -s tests/unit -v
docker compose -f docker-compose.example.yml config
docker build -t t6-server:latest .
```

## Segurança

- Nunca comite chaves do Plutonium, senhas RCON reais, CFGs preenchidos nem
  arquivos originais do BO2; o `.gitignore` cobre chaves, segredos, logs,
  `game/`, `instances/`, `shared/` e binários baixados.
- Prefira `SERVER_KEY_FILE` (Docker Secrets) a `SERVER_KEY`; a chave não é
  gravada em logs, `status.json` ou `runtime.json`.
- O `runtime.json` em `/run/t6` contém a senha RCON (modo `0600`) e é efêmero;
  não monte `/run/t6` em volume compartilhado.
- O `instances/iw4madmin/Configuration/IW4MAdminSettings.json` também contém a
  senha RCON (modo `0600`, ignorado pelo Git); não o versione nem imprima seu
  conteúdo.
- Restrinja o acesso ao webfront do IW4M-Admin por firewall/VPN (a versão
  validada ignora o host do `BindUrl` e escuta em todas as interfaces).
