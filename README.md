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
- **Integração opcional com IW4M-Admin** via `ManualLogPath` e RCON.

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
  `localization*.txt`, `zone/all/*.ff` e `zone/english/*.ff`. Não fazem parte
  do repositório nem da imagem.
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
    ├── docs/
    ├── tests/
    ├── README.md      # referência detalhada
    └── PLAN.md        # decisões e registro de validação
```

Todos os comandos deste guia são executados dentro de `linux/`.

## Começando com host Linux

### 1. Clone e crie o layout

```bash
git clone https://github.com/Gustavo10Destroyer/t6-server.git
cd t6-server/linux

cp docker-compose.example.yml docker-compose.yml
mkdir -p instances/mp-1/config instances/mp-1/data \
         instances/zm-1/config instances/zm-1/data shared game
cp config-examples/t6mp.cfg instances/mp-1/config/server.cfg
cp config-examples/t6zm.cfg instances/zm-1/config/server.cfg
```

### 2. Copie os arquivos originais do BO2

Copie a instalação de PC do jogo para `./game` (somente leitura no container):

```bash
rsync -a /caminho/do/bo2/ game/
# ou: cp -a /caminho/do/bo2/. game/
```

### 3. Ajuste os CFGs e as permissões

- Edite `instances/mp-1/config/server.cfg` e `instances/zm-1/config/server.cfg`:
  troque `rcon_password` (os exemplos usam `ALTERE-ESTA-SENHA-RCON`) e ajuste
  `sv_maprotation` e demais opções.
- O container roda como uid/gid `1000`; em disco Linux, ajuste o `/data`:

```bash
sudo chown -R 1000:1000 instances/mp-1/data instances/zm-1/data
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
         instances/zm-1/config instances/zm-1/data shared game
cp config-examples/t6mp.cfg instances/mp-1/config/server.cfg
cp config-examples/t6zm.cfg instances/zm-1/config/server.cfg
```

Copie os arquivos originais do BO2 do disco do Windows para o WSL2 (cópia
única; depois o jogo roda em disco Linux):

```bash
cp -a /mnt/c/caminho/para/bo2/. game/
```

Edite os CFGs em `instances/*/config/server.cfg` (troque a senha RCON e o
`sv_maprotation`), ajuste as permissões e suba:

```bash
sudo chown -R 1000:1000 instances/mp-1/data instances/zm-1/data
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
`instances/zm-1/data/main/logs/t6zm.log`. Edite CFGs preferencialmente com
finais de linha LF; não mova o projeto para `C:\` depois de configurado.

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
  no game log (`Rcon from <IP>`) e adicione-o com `rconWhitelistAdd "<IP>"` no
  CFG.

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

## Documentação

- [linux/README.md](linux/README.md) — referência completa: arquitetura,
  variáveis, volumes, CFG, `FS_GAME`, plugin, healthcheck, RCON, logs,
  atualização, segurança e testes.
- [linux/docs/hosts-e-desempenho.md](linux/docs/hosts-e-desempenho.md) — hosts
  suportados (Linux e Windows/WSL2), layout de armazenamento, rede e
  desempenho.
- [linux/docs/iw4madmin.md](linux/docs/iw4madmin.md) — integração com
  IW4M-Admin externo (`ManualLogPath`, RCON, whitelist e topologias Docker).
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
- Restrinja o acesso ao webfront do IW4M-Admin por firewall/VPN (a versão
  validada ignora o host do `BindUrl` e escuta em todas as interfaces).
