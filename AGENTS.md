# AGENTS.md — automação do t6-server

Este arquivo orienta agentes a **construir a imagem** e **configurar/operar
contêineres e instâncias** do `t6-server` de forma reproduzível. As regras
abaixo valem para qualquer agente que receba pedidos como “faça o build”,
“crie um servidor MP”, “suba MP e ZM” ou “adicione outra instância”.

## Escopo e fontes de verdade

- A única vertente suportada é `linux/` (imagem Docker **Linux AMD64** com
  Plutonium T6 + Wine headless). Não use `windows/`.
- Execute os comandos a partir de `linux/` na raiz do repositório.
- Fontes de verdade, nesta ordem:
  1. `linux/src/` (comportamento real de preflight, supervisor e watchdog);
  2. `linux/README.md` (referência detalhada);
  3. `README.md` da raiz (visão geral, estrutura de pastas e hosts);
  4. `linux/docker-compose.example.yml` e `linux/config-examples/`.
- Containers Windows nativos, Wine no host e bind mounts de runtime em
  `C:\`/`/mnt/c` **não são suportados**. Em Windows, use WSL2 com containers
  Linux e mantenha projeto, jogo, `instances/`, `demos/` e `shared/` no
  filesystem do WSL2 (ext4), por exemplo em `~/t6-server`.

## Regras invioláveis

- **Não commite** mudanças, chaves, CFGs de produção, `docker-compose.yml`,
  `instances/`, `demos/`, `game/`, `shared/` ou `secrets/`. Esses caminhos são
  ignorados pelo Git; mantenha-os fora do índice.
- **Não edite** `Dockerfile`, `docker-compose.example.yml` ou
  `config-examples/*.cfg` para personalizar um deploy de usuário. Crie/edite os
  arquivos locais ignorados (`docker-compose.yml`, `.env`, `instances/...`).
- **Não sobrescreva** CFG, `data/`, `game/` ou `docker-compose.yml` existentes.
  Leia e preserve o conteúdo atual; se precisar alterar algo já existente,
  valide antes e faça backup ou peça confirmação ao usuário.
- **Nunca** imprima, registre em log, commit ou coloque em relatório:
  `SERVER_KEY`, conteúdo de `secrets/`, `rcon_password` ou chaves privadas.
  Verifique existência com `test -s`, nunca com `cat`.
- **Não baixe** arquivos do jogo. O usuário precisa fornecer uma cópia legal de
  PC do Call of Duty: Black Ops II para `game/`.
- **Não faça `docker compose down -v`**, `docker volume rm`, `rm -rf` em
  `instances/`/`demos/`/`game/`/`secrets/` nem remova containers/dados sem
  pedido explícito do usuário. Para parar, use `docker compose stop`; a limpeza
  de demos antigas é feita apenas pelo script de retenção.
- **Não faça push, commit, PR ou alteração de firewall/port forwarding** sem
  pedido explícito. Alterações de firewall podem exigir privilégios e afetam o
  host inteiro.
- **Não suba modo online sem chave.** `LAN_MODE` ausente equivale a `0`
  (online) no preflight; se o objetivo for LAN, defina `LAN_MODE=1`
  explicitamente. Para online, exija uma chave fornecida pelo usuário.
- Não use `network_mode: host`; ele conflita com as portas fixas e com múltiplas
  instâncias.

## Ambiente e caminhos

- Host Linux AMD64 com Docker Engine + Compose v2, ou Windows com Docker Desktop
  (backend WSL 2 + WSL Integration) ou Docker Engine dentro do WSL2.
- Se o shell atual for Windows/PowerShell, execute o fluxo dentro do WSL
  (`wsl -d Ubuntu-24.04 -- bash -lc '...'`). O clone Windows pode ser usado para
  editar código/documentação; o runtime deve usar o clone no ext4 do WSL.
- Preflight mínimo:

```bash
cd "$(git rev-parse --show-toplevel)/linux"
docker version --format '{{.Server.Os}}/{{.Server.Arch}}'   # esperado: linux/amd64
docker compose version
```

Se o engine não for Linux/AMD64, pare e informe o usuário; não tente adaptar o
projeto para containers Windows.

## Entradas necessárias

Antes de criar instâncias, descubra com o usuário apenas o que não estiver
disponível no workspace:

| Entrada | Regra / padrão |
|---|---|
| Caminho dos arquivos do BO2 | Obrigatório se `game/` ainda não estiver completo. Deve ser copiado para `linux/game/` no ext4 do WSL/Linux. |
| Modo(s) | `t6mp` e/ou `t6zm`; o usuário pode pedir várias instâncias. |
| IDs das instâncias | Nomes seguros (`[A-Za-z0-9][A-Za-z0-9._-]*`), ex.: `mp-1`, `zm-1`. |
| LAN ou online | Se não estiver claro, pergunte. Para LAN, defina `LAN_MODE=1`. Para online, exija chave e use `LAN_MODE=0` + `SERVER_KEY_FILE`. |
| Portas | Se não informadas, use a próxima porta livre conforme a seção de portas. Em online, `NET_PORT` publicado 1:1. |
| Senha RCON | Use a fornecida pelo usuário ou gere uma aleatória forte; grave somente no CFG. |
| `sv_hostname` / rotação | Use o exemplo do modo se não informado; pode ser ajustado depois no CFG. |
| `FS_GAME` / `shared` | Opcionais; não ative sem pedido. |
| Chave online | Preferir arquivo em `secrets/<id>.key` via Docker Secret (`SERVER_KEY_FILE`). Nunca peça para o usuário colar a chave no chat. |

Se o usuário disser apenas “configure um servidor” sem especificar modo,
pergunte modo e LAN/online antes de subir. Para um pedido explicitamente local
de teste, pode usar `LAN_MODE=1` com uma instância MP em `mp-1` e porta `4976`.

## Layout alvo

Dentro de `linux/`:

```text
game/                               # subconjunto mínimo do BO2, :ro, compartilhado
shared/                             # opcional, :ro, compartilhado
secrets/                            # opcional, chaves online, fora do Git
instances/
  <id>/
    config/server.cfg               # :ro em /config
    config/base_dedicated_<mp|zm>.cfg  # :ro; copiado para /data no início
    data/                           # :rw em /data; persistente e exclusivo
  iw4madmin/                        # opcional, perfil admin, fora do Git
    Configuration/IW4MAdminSettings.json  # gerado por src/iw4madmin_config.py (0600)
    Database/                       # SQLite persistente do admin
demos/
  <id>/                             # :rw montado em /data/demos, externo ao Git
docker-compose.yml                  # local, ignorado pelo Git
.env                                # opcional, local
```

Cada instância tem CFG, `/data`, log e container próprios. Nunca compartilhe
`data/` entre instâncias. O entrypoint cria os subdiretórios e symlinks do
baseline dentro de `/data`; `demos/<id>` é a exceção externa e precisa existir
no host com uid/gid 1000 antes do start. As demos são gravadas diretamente em
`demos/<id>` (montado gravável em `/data/demos`); como o jogo precisa escrever,
não é possível montar essa origem como `:ro`. O serviço `demos-prune` do exemplo
remove `.demo`/`.data`/`.json` com mais de 14 dias. O
`instances/iw4madmin/` só é usado quando o admin é solicitado e também é
ignorado pelo Git; não versione configs, banco ou logs do admin.

## Fluxo automatizado

### 1. Preflight do repositório e do jogo

1. Entre em `linux/`.
2. Se `game/` já existir, valide. Se não, peça o caminho da instalação PC do
   BO2 e use o deploy reduzido para copiar somente o necessário para `game/`
   **dentro do ext4** (não crie symlink/bind para `/mnt/c`, `/mnt/d` ou
   `C:\`):

```bash
# Copia binkw32.dll, localization_mp/zm.txt e fastfiles MP/ZM de
# zone/all e zone/english; ignora .ipak, campanha, áudio, vídeo etc.
python3 scripts/deploy_game.py "/mnt/d/caminho/do/bo2"
# Aceita caminho do Windows (D:\...) via wslpath; use --dry-run para simular
# e --force somente com pedido explícito para substituir game/ existente.
```

3. Valide os arquivos mínimos antes de prosseguir:

```bash
test -f game/binkw32.dll
find game -maxdepth 1 -type f -name 'localization*.txt' | grep -q .
find game/zone/all -maxdepth 1 -type f -name '*.ff' | grep -q .
find game/zone/english -maxdepth 1 -type f -name '*.ff' | grep -q .
```

Se faltar algo, pare e informe exatamente o que falta; não tente baixar o jogo.

### 2. Criar diretórios e CFGs

Para cada instância `<id>` com modo `<mode>` (`t6mp` ou `t6zm`):

```bash
mkdir -p "instances/<id>/config" "instances/<id>/data" "demos/<id>"
mkdir -p shared/scripts shared/gamesettings shared/mods
```

- Copie `config-examples/t6mp.cfg` ou `config-examples/t6zm.cfg` para
  `instances/<id>/config/server.cfg` **somente se o CFG ainda não existir**.
- Copie também o base correspondente
  (`config-examples/base_dedicated_mp.cfg` ou `base_dedicated_zm.cfg`) para
  `instances/<id>/config/`. O supervisor copia esse base de `/config` para
  `/data` a cada início para o `exec base_dedicated_*.cfg` do CFG primário
  funcionar; o preflight exige o arquivo em `/config` quando referencia o base.
  O base mantém defaults genéricos ativos e linhas de instância (`g_log`,
  `rcon_*`, whitelist) comentadas; as linhas essenciais ficam no CFG primário.
- Ajuste no CFG, no mínimo:
  - `sv_hostname`: nome da instância;
  - `g_log`: caminho relativo único, ex. `logs/<id>.log` (sem `/` inicial,
    sem `..`, sem caracteres inválidos);
  - `g_logSync 2` (obrigatório para o watchdog);
  - `rcon_password`: senha forte, não vazia;
  - `set rcon_localhost_bypass 0`;
  - `rconWhitelistAdd "127.0.0.1"` (comando, **sem `set`**);
  - `rconWhitelistAdd "172.28.0.1"` se for usar a rede `t6net` do exemplo
    (gateway fixo); se mudar subnet/gateway, ajuste esse IP;
  - `rconWhitelistAdd "172.28.0.20"` se for usar o perfil `admin` do exemplo
    (IP fixo do `iw4madmin`); se mudar o IP do admin, ajuste nos CFGs;
  - `sv_maprotation` válido para o modo (MP: `execgts tdm.cfg map mp_turbine`;
    ZM: `execgts zm_classic_transit.cfg map zm_transit`).
- Os CFGs de exemplo ativam a GameInterface do IW4M-Admin com
  `set sv_iw4madmin_integration_enabled 1`; os GSC `_integration_*.gsc` já estão
  no baseline da imagem. Se a instância não usar IW4M-Admin, use `0`.
- O preflight rejeita `set rconWhitelistAdd ...`; `rconWhitelistAdd` é comando.
- Com `FS_GAME=mods/<nome>`, a base de logs muda de `/data/main/` para
  `/data/mods/<nome>/`; o `g_log` continua relativo (ex.: `logs/<id>.log`).
- Gere a senha RCON sem exibi-la em logs, por exemplo:

```bash
python3 -c 'import secrets; print(secrets.token_hex(24))'
```

Use o valor gerado diretamente no CFG; no relatório, informe apenas o caminho
do CFG, não a senha.

### 3. Permissões e segredos

- O container roda com uid/gid `1000`. Em bind mounts no ext4:

```bash
chown -R 1000:1000 instances/*/data demos
```

- `demos/<id>/` é o bind gravável de `/data/demos` e também precisa pertencer
  ao uid/gid `1000`; sem isso o preflight falha com
  `diretório de demos sem permissão de escrita`. O jogo escreve as demos
  externas nesse diretório do WSL; não tente montá-lo `:ro`.
- `game/`, `instances/*/config/` e `shared/` precisam ser legíveis por uid
  `1000` (normalmente `0755`/`0644`). Se houver admin, o conteúdo de
  `instances/iw4madmin/` também precisa ser gravável por `1000`
  (`chown -R 1000:1000 instances/iw4madmin`), mantendo `0600` no JSON.
- Para online, crie `secrets/` com permissões restritas e um arquivo por
  instância; não imprima o conteúdo:

```bash
mkdir -p secrets && chmod 700 secrets
test -s "secrets/<id>.key" || echo "FALTA secrets/<id>.key"
chmod 600 secrets/*.key
```

### 4. Build da imagem

A partir de `linux/`:

```bash
python3 -m unittest discover -s tests/unit -v
docker build -t t6-server:latest .
```

- O primeiro build baixa Plutonium, plugin e dependências do Wine e pode levar
  vários minutos; não interrompa por lentidão inicial.
- Para atualizar o snapshot do Plutonium, invalide o cache do estágio de
  download:

```bash
docker build --build-arg PLUTONIUM_CACHE_BUST="$(date +%s)" -t t6-server:latest .
```

- Verifique a imagem antes de subir containers:

```bash
docker image inspect t6-server:latest --format '{{.Architecture}} {{.Size}}'
docker run --rm --entrypoint cat t6-server:latest /opt/plutonium/REVISION
docker run --rm --entrypoint cat t6-server:latest /opt/plutonium/WINE_VERSION
```

### 5. Gerar o `docker-compose.yml` local

- Se `docker-compose.yml` não existir, copie
  `docker-compose.example.yml` e ajuste; se existir, leia e preserve serviços
  alheios, adicionando/ajustando apenas as instâncias pedidas.
- Para cada instância, use um serviço com nome e `container_name` únicos,
  `image: t6-server:latest`, `restart: unless-stopped`,
  `stop_grace_period: 30s`, portas e volumes exclusivos, e a rede `t6net`.
- Template mínimo (substitua os placeholders):

```yaml
services:
  <service>:
    image: t6-server:latest
    container_name: <container>
    restart: unless-stopped
    stop_grace_period: 30s
    environment:
      T6_MODE: "<t6mp|t6zm>"
      SERVER_CFG: "server.cfg"
      NET_PORT: "<net_port>"
      LAN_MODE: "1"                  # online: use "0" e SERVER_KEY_FILE
      HEARTBEAT_TIMEOUT: "15"
      STARTUP_TIMEOUT: "120"
      MAP_LOAD_TIMEOUT: "60"
      STOP_GRACE_PERIOD: "15"
    ports:
      - "<net_port>:<net_port>/udp"
      - "<host_demonware_udp>:3074/udp"
    volumes:
      - "./game:/game:ro"
      - "./instances/<id>/config:/config:ro"
      - "./instances/<id>/data:/data"
      - type: bind
        source: "./demos/<id>"
        target: /data/demos
        bind:
          create_host_path: false
      - "./shared:/shared:ro"
    networks:
      - t6net
    logging:
      driver: json-file
      options:
        max-size: "10m"
        max-file: "3"

networks:
  t6net:
    ipam:
      config:
        - subnet: 172.28.0.0/24
          gateway: 172.28.0.1
```

- Inclua o serviço `demos-prune` copiado de `docker-compose.example.yml`
  (imagem `t6-server:latest`, `network_mode: none`, bind `./demos:/demos` e
  `--days ${DEMO_RETENTION_DAYS:-14} --interval ${DEMO_PRUNE_INTERVAL_SECONDS:-86400}`);
  ele limpa `.demo`/`.data`/`.json` antigos e pode ser testado sem apagar com
  `python3 scripts/prune_demos.py --root demos --days 14 --dry-run`.
- Para online, troque `LAN_MODE: "1"` por `LAN_MODE: "0"`, adicione
  `SERVER_KEY_FILE: /run/secrets/<secret_name>` ao serviço, o bloco `secrets:`
  do serviço e o bloco `secrets:` do topo, por exemplo:

```yaml
    secrets:
      - t6_server_key_<id>
# ...
secrets:
  t6_server_key_<id>:
    file: ./secrets/<id>.key
```

  Não use `SERVER_KEY` no Compose se puder usar arquivo; ele fica visível em
  `docker inspect`. Nunca versione `secrets/`.

- Se a rede `t6net` já existir com outro gateway/subnet, não a recrie às
  cegas: reutilize-a se compatível ou escolha outra rede e ajuste os
  `rconWhitelistAdd` dos CFGs.

- Os GSC da GameInterface já vêm no baseline da imagem e são linkados em
  `/data/scripts`; não copie `_integration_*.gsc` para as instâncias.
- Se o pedido incluir IW4M-Admin, adicione ao Compose local os serviços
  `iw4madmin-db-init` e `iw4madmin` copiados de `docker-compose.example.yml`
  (perfil `admin`, imagens pinadas por digest), com IP fixo do admin
  compatível com os CFGs (ex.: `172.28.0.20`), bind
  `./instances:/t6instances:ro`, volumes persistentes em
  `./instances/iw4madmin/...`, webfront publicado só em `127.0.0.1` e
  `depends_on` do admin para o init com
  `condition: service_completed_successfully`. Depois de ajustar CFGs/serviços:

```bash
python3 src/iw4madmin_config.py
docker compose --profile admin config --quiet
```

  O gerador preserva `IW4MAdminSettings.json` existente, atualiza `Servers`,
  usa o mesmo `rcon_password`/log/porta dos CFGs e grava o JSON em `0600`; nunca
  imprima a senha. O `iw4madmin-db-init` contorna o bug de SQLite novo do
  `2026.11.23.2` usando a imagem `2026.2.4.1`; não monte
  `Configuration`/`Plugins` principais nele. Detalhes em
  `linux/docs/iw4madmin.md`. Nunca rode o admin sobre um diretório temporário
  chamado `linux` sem `-p <projeto-unico>`: o Compose usaria o mesmo project
  name e poderia recriar/remover containers do deployment real.

### 6. Subir e validar

```bash
docker compose config --quiet
docker compose up -d
docker compose ps
```

Se o admin foi solicitado, suba/valide também com o perfil `admin`:

```bash
docker compose --profile admin up -d
docker inspect --format '{{.Name}} {{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}' iw4madmin
curl -fsS "http://127.0.0.1:${IW4M_WEBFRONT_PORT:-1624}/api/information/stats" >/dev/null && echo WEBFRONT_OK
docker logs --tail=100 iw4madmin-db-init
docker logs --tail=100 iw4madmin
```

Aguarde o primeiro boot (Wine + mapa). O `HEALTHCHECK` tem
`start-period=60s`; verifique até ficar `healthy` (ou diagnosticar):

```bash
for c in <container1> <container2>; do
  docker inspect --format '{{.Name}} {{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{else}}no-healthcheck{{end}}' "$c"
  docker exec "$c" python3 /opt/t6/healthcheck.py
  docker logs --tail=100 "$c"
  docker port "$c"
done
```

Critérios de sucesso:

- todos os containers em execução e `healthy`;
- `docker exec <container> python3 /opt/t6/healthcheck.py` retorna `0`;
- `/run/t6/status.json` mostra `HEALTHY` e heartbeat recente;
- o log do jogo existe no host em
  `instances/<id>/data/main/logs/<arquivo>.log` (ou
  `.../data/mods/<nome>/logs/<arquivo>.log` com `FS_GAME`) e contém linhas
  `T6_WATCHDOG_HEARTBEAT`;
- `docker logs` mostra apenas linhas do supervisor (`[t6-prepare]`/`[t6-supervisor]`),
  sem o console do Wine/Plutonium; o plugin `t6-gsc-utils` está presente na
  imagem com o SHA256 fixado;
- cada instância tem `NET_PORT` e porta host de `3074/udp` únicas;
- mounts `game/config/shared` estão `:ro` e `/data` é gravável pelo uid 1000;
- `/data/demos` é um bind gravável de `./demos/<id>` no host/WSL, as demos
  aparecem nesse diretório externo (não apenas em `instances/<id>/data/demos`),
  e `demos-prune` está em execução com a retenção padrão de 14 dias;
- se o admin foi solicitado: `iw4madmin-db-init` termina com `0`,
  `iw4madmin` fica `healthy`, `/api/information/stats` retorna HTTP 200, os
  logs mostram `Now monitoring` para as instâncias e
  `instances/iw4madmin/Configuration/IW4MAdminSettings.json` está em `0600`.

Em caso de falha, leia primeiro `docker logs <container>`,
`/run/t6/status.json` e o game log; não fique reiniciando sem diagnosticar.

### 7. Relatar ao usuário

Inclua no relatório final, sem segredos:

- imagem construída e revisão/Wine verificados;
- tabela por instância: `id`, modo, container, `NET_PORT`, porta host de
  `3074/udp`, caminho do CFG, caminho do game log e status de health;
- comandos para parar (`docker compose stop`) e reiniciar
  (`docker compose up -d`); se houver admin, informe como parar apenas ele
  (`docker compose stop iw4madmin`) e a URL local do webfront;
- se houver admin, informe o caminho do `IW4MAdminSettings.json` e o status do
  init/healthcheck, sem imprimir `rcon_password` ou conteúdo de segredos;
- onde está a senha RCON (caminho do CFG), sem imprimir o valor;
- pendências/limitações (ex.: modo online precisa de chave, port forwarding,
  firewall ou IP público; primeira subida demora).

## Regras de portas e múltiplas instâncias

- `NET_PORT`: inteiro `1024`–`65535`, **exceto `3074`** (reservada ao socket
  Demonware). Padrão `4976`; o exemplo usa MP `4976` e ZM `4977`.
- Em modo online, publique `NET_PORT:NET_PORT/udp` (1:1); o master anuncia a
  porta interna, não a publicada. Em LAN, prefira também 1:1.
- O jogo abre `3074/udp` internamente. No host, cada instância precisa de uma
  porta UDP distinta mapeada para `3074/udp` do container: primeira instância
  `3074:3074/udp`, segunda `3075:3074/udp`, terceira `3076:3074/udp`, etc.
- Para adicionar uma instância, escolha o próximo `NET_PORT` livre e a próxima
  porta host livre para `3074/udp`, crie `instances/<novo-id>/...` com log
  único, adicione o serviço ao Compose e suba apenas ele. Não altere portas,
  CFG ou `data/` das instâncias existentes sem pedido.
- Verifique portas ocupadas antes de subir:

```bash
ss -lunp | grep -E ':(4976|4977|3074|3075)\b' || true
docker ps --format 'table {{.Names}}\t{{.Ports}}'
```

## Playbooks de pedidos comuns

- **“Faça o build da imagem”**: execute apenas o preflight do Docker, os testes
  unitários e o build/verificação da imagem; não crie instâncias nem suba
  containers sem pedido.
- **“Crie um servidor MP/ZM em LAN”**: valide/peça `game/`; crie uma instância
  `<mode>-1`; copie o CFG do modo; defina `LAN_MODE=1` explicitamente; use
  `NET_PORT` livre (MP 4976, ZM 4977); configure e valide.
- **“Configure MP e ZM”**: crie `mp-1` e `zm-1` com CFGs, dados, logs e
  containers separados; portas `4976`/`3074` e `4977`/`3075`.
- **“Adicione outra instância”**: preserve as existentes; escolha novo `id`,
  próximo `NET_PORT` e próxima porta host para `3074/udp`; adicione serviço e
  valide. Se houver admin, rode `python3 src/iw4madmin_config.py` e reinicie
  `iw4madmin`.
- **“Configure o IW4M-Admin”**: adicione os serviços do perfil `admin` do
  exemplo, inclua `rconWhitelistAdd "172.28.0.20"` nos CFGs, rode
  `python3 src/iw4madmin_config.py`, suba com `--profile admin` e valide init,
  healthcheck, webfront HTTP 200 e `Now monitoring` para cada instância.
- **“Configure online”**: exija o arquivo da chave; use `LAN_MODE=0` e
  `SERVER_KEY_FILE` via Docker Secret; portas `NET_PORT:NET_PORT/udp` 1:1;
  informe que port forwarding/IP público/firewall são responsabilidade do host
  e só altere firewall com pedido explícito.
- **“Atualize a imagem”**: rebuild com `PLUTONIUM_CACHE_BUST`; recrie os
  containers com `docker compose up -d --force-recreate`; confirme que `/data`
  e logs persistiram; informe a nova revisão.
- **“Externalize as demos / limpe demos antigas”**: crie `demos/<id>` com
  `chown -R 1000:1000 demos`; adicione o bind `./demos/<id>:/data/demos` ao
  serviço (sem `:ro`) e o serviço `demos-prune` do exemplo. Se já houver demos em
  `instances/<id>/data/demos`, copie-as para `demos/<id>` antes de recriar o
  container (não remova a origem sem confirmação). Valide com
  `docker exec <container> /bin/sh -c 'test -w /data/demos && echo OK'` e
  `python3 scripts/prune_demos.py --root demos --days 14 --dry-run`.

## Diagnóstico rápido

- **`T6_MODE deve ser t6mp ou t6zm`**: ajuste `T6_MODE` no serviço.
- **`CFG não encontrado em /config`**: confira o bind de
  `instances/<id>/config` e `SERVER_CFG`.
- **`CFG deve definir g_log` / `g_logSync 2` / `rcon_password`**: ajuste o CFG;
  o preflight só lê o CFG principal.
- **`CFG usa exec base_dedicated_*.cfg, mas o arquivo não foi encontrado em /config`**:
  copie o `base_dedicated_*.cfg` correspondente para `instances/<id>/config/`.
  O supervisor o copia para `/data` antes de iniciar o jogo.
- **`... é comando, não dvar; remova o "set"`**: use
  `rconWhitelistAdd "IP"` sem `set`.
- **`NET_PORT=3074` ou fora da faixa**: escolha outra porta entre `1024` e
  `65535`, diferente de `3074`.
- **`arquivos do jogo incompletos`**: faltam `zone/all`/`zone/english` com
  `.ff` legíveis; copie o BO2 para `game/` no ext4.
- **`diretório de demos sem permissão de escrita` / `escapa de /data`**: crie
  `demos/<id>` no ext4 do WSL, rode `chown -R 1000:1000 demos` e use o bind
  gravável `./demos/<id>:/data/demos` (nunca `:ro` nem symlink para fora de
  `/data`). Se o Docker criou a pasta como root, corrija a posse e recrie.
- **Demos antigas não somem**: confira `docker logs t6-demos-prune`; arquivos
  `.demo`/`.data`/`.json` só são removidos quando o membro mais novo do grupo
  tem mtime mais antigo que `DEMO_RETENTION_DAYS` (padrão 14). Teste sem apagar
  com `python3 scripts/prune_demos.py --root demos --days 14 --dry-run`.
- **`unhealthy` / `startup_timeout` / `heartbeat_timeout`**: veja
  `docker logs`, `/run/t6/status.json` e o game log; confirme permissões de
  `/data` (uid 1000), CFG e arquivos do jogo. O Docker **não** reinicia apenas
  por `HEALTHCHECK` `unhealthy`; `restart: unless-stopped` atua quando o
  supervisor/processo termina.
- **Conflito de porta**: duas instâncias usando o mesmo `NET_PORT` ou a mesma
  porta host para `3074/udp`; corrija os mapeamentos.
- **Admin não inicia / `no such column: "_ServerId"`**: o serviço
  `iw4madmin-db-init` deve rodar antes com a imagem `2026.2.4.1` e sair `0`;
  veja `docker logs iw4madmin-db-init`, `instances/iw4madmin/Database/` e não
  monte `Configuration`/`Plugins` principais no init.
- **`ERRO: serviço iw4madmin não encontrado` / `deve montar ./instances em /t6instances`**:
  ajuste o Compose com o perfil `admin` e o bind `./instances:/t6instances:ro`;
  depois rode `python3 src/iw4madmin_config.py`.
- **Admin não monitora uma instância**: rode `python3 src/iw4madmin_config.py`
  (o JSON preserva ajustes e atualiza `Servers`) e reinicie apenas o admin com
  `docker compose stop iw4madmin && docker compose --profile admin up -d iw4madmin`.
- **Windows/WSL**: confirme Docker Desktop com containers Linux e WSL
  Integration; mantenha os binds em `~/t6-server`, não em `/mnt/c`. Para acesso
  externo, só abra firewall/port forwarding com pedido explícito do usuário.

## Testes e manutenção

```bash
cd "$(git rev-parse --show-toplevel)/linux"
python3 -m unittest discover -s tests/unit -v
```

- A suíte unitária usa somente Python stdlib e não precisa de Docker; inclui
  os testes do parser de whitelist, de `src/iw4madmin_config.py` e do
  `scripts/prune_demos.py`.
- O teste de integração nativa (`tests/integration/native_smoke.py`) exige
  Wine, arquivos reais do BO2 e instalação do Plutonium; não o execute se esses
  recursos não estiverem disponíveis ou sem pedido.
- O benchmark de boot (`tests/integration/boot_benchmark.py`) exige Docker,
  imagem `t6-server:latest` e `game/` reais; ele cria containers temporários e
  os remove ao final. Não o execute sem pedido explícito nem durante um
  deployment em produção.
- Não faça commit/push sem pedido explícito. Se alterar código do projeto,
  rode os testes unitários e relate o resultado.

## Definição de pronto

Uma configuração automatizada está concluída quando:

1. a imagem `t6-server:latest` foi construída e verificada (arch/REVISION/Wine);
2. cada instância solicitada tem CFG válido, `data/` próprio, `demos/<id>`
   externo gravável e permissões corretas, com log único;
3. os containers estão rodando e `healthy`, com heartbeat no game log, console
   do Wine/Plutonium fora do `docker logs`, plugin `t6-gsc-utils` presente na
   imagem e `demos-prune` ativo com retenção de 14 dias;
4. as portas estão publicadas sem conflito e, em online, 1:1;
5. o usuário recebeu um resumo sem segredos, com caminhos, status e comandos
   de operação; se houver admin, init/healthcheck/webfront e monitoramento
   foram validados e `IW4MAdminSettings.json` está em `0600`;
6. nenhum segredo, arquivo de jogo ou dado de runtime foi versionado.
