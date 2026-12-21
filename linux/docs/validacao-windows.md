# Validação em host Windows (WSL2) — instruções para o agente

> **Para o agente:** este arquivo é um roteiro de validação prática da imagem
> `t6-server` em uma máquina **Windows real** usando **WSL2 + containers
> Linux**. Leia o documento inteiro antes de começar, execute os testes na
> ordem, colete evidências e preencha o relatório ao final.
>
> **Status desta execução:** PENDENTE (documento criado em 2026-12-21) —
> atualizar após rodar no Windows.
>
> **Repositório:** <https://github.com/Gustavo10Destroyer/t6-server> (branch `main`)
> **Referências:**
> [guia de início no Windows](../../README.md#começando-com-host-windows-wsl2),
> [hosts e desempenho](hosts-e-desempenho.md),
> [troubleshooting](troubleshooting.md),
> [PLAN.md](../PLAN.md).

## 1. Contexto e objetivo

A imagem `t6-server:latest` é um container **Linux AMD64** com Wine headless
para rodar servidores dedicados Plutonium T6 (MP e ZM). Ela foi implementada e
validada em host Linux AMD64 (75 testes unitários, build/smoke Docker, listagem
online parcial e IW4M-Admin). O caminho para **host Windows** é usar WSL2 com
containers Linux (Docker Desktop com backend WSL 2 + WSL Integration, ou Docker
Engine/Compose dentro do WSL2), mantendo projeto, jogo e dados no filesystem
ext4 do WSL2 (`~/t6-server`), **nunca** em `C:\`/`/mnt/c`.

**O que esta rodada deve validar (prática, em Windows real):**

1. O guia do README (`Começando com host Windows (WSL2)`) funciona do zero.
2. Build da imagem, subida de MP e ZM simultâneos, healthcheck e tempos de
   startup/heartbeat dentro dos timeouts.
3. Bind mounts a partir do ext4 do WSL2 (`/game`, `/config`, `/shared` em
   `:ro`; `/data` gravável por uid/gid 1000), criação de symlinks e persistência.
4. Plugin `t6-gsc-utils`, heartbeat GSC, troca de mapa (`map_rotate`).
5. RCON por loopback e **pela porta publicada** (origem/whitelist), parada
   graciosa, restart pós-crash e acesso aos arquivos pelo Windows.
6. Portas UDP publicadas e acesso pela LAN (firewall do Windows).
7. Se houver chave + IP público + port forwarding: modo online, listagem no
   master e conexão externa/RCON externo (pendência B2 do `PLAN.md`).
8. Opcionalmente (desejável): repetir um subconjunto no outro modo de Docker
   documentado (Docker Engine no WSL2 se o principal foi Docker Desktop, ou
   vice-versa), registrando o que não for possível testar.

**Fora do escopo desta rodada:** alterar arquitetura, trocar a imagem Linux por
containers Windows, instalar Wine no host, refazer a vertente Windows Pro
(abandonada), validar todas as funções do plugin ou o IW4M-Admin (podem ser
registrados como observação se disponíveis, mas não bloqueiam).

## 2. Regras invioláveis

- **Nunca** imprimir, logar, colar no relatório ou commitar chaves do Plutonium,
  senhas RCON reais ou o conteúdo de `secrets/`. Use uma senha RCON **de
  teste** nos CFGs locais e nunca a inclua no relatório.
- **Nunca** adicionar ao Git: `game/`, `instances/`, `shared/`, `secrets/`,
  `*.key`, `*.log`, `docker-compose.yml`, logs/evidências brutas ou arquivos
  originais do BO2. Antes de commitar, rode `git status --short` e adicione
  apenas arquivos de texto explicitamente alterados.
- **Não rode `git clean -fdx`** nem apague `instances/`, `game/`, `shared/` ou
  `secrets/`: são arquivos locais do usuário fora do controle de versão.
- Mantenha o projeto, `game/`, `instances/` e `shared/` **dentro do filesystem
  Linux do WSL2** (`~/t6-server`), nunca em `C:\`/`/mnt/c`. Não rode Python,
  Docker ou testes unitários no Python do Windows; use o terminal Ubuntu (WSL2).
- Não use containers Windows, `network_mode: host`, nem Docker Desktop com
  engine **Docker VMM** para bind mounts do WSL (ver T02).
- Não deixe o ambiente em estado pior do que encontrou: não remova dados do
  usuário, restaure alterações temporárias de CFG/whitelist/compose e pare os
  containers ao final (ou deixe rodando apenas se o usuário pedir).
- Seja **honesto** no relatório: `PASS` só com evidência coletada; teste não
  executado por falta de chave/IP público/cliente LAN deve ser `SKIP` com o
  motivo. Se algo falhar, colete logs sanitizados e registre o achado; não
  maquie o resultado.
- Se precisar de administrador, instalação de Docker Desktop, reboot ou de uma
  chave/arquivo do usuário, **peça ao usuário** e aguarde. Você pode fazer
  instalações via linha de comando quando tiver permissão.

## 3. Entradas necessárias (confirmar com o usuário antes de começar)

Pergunte/confirme o que já existir na máquina e registre no relatório:

| Item | Obrigatório? | Observação |
|---|---|---|
| Windows 10/11 com virtualização habilitada e WSL2 | sim | Se WSL2/Ubuntu não existir, instale com `wsl --install -d Ubuntu` (admin + reboot) ou peça ao usuário. Descubra o nome exato da distro com `wsl -l -v`. |
| Modo Docker preferido | sim | **Opção A:** Docker Desktop com backend WSL 2 + WSL Integration (recomendado no Windows 10 e para LAN/online). **Opção B:** Docker Engine + Compose dentro do WSL2 (precisa de `systemd`; no Windows 11 use `networkingMode=mirrored` para LAN/online). Se nenhum existir, escolha com o usuário e instale. |
| Pasta com os arquivos originais do BO2 (PC) | sim | `binkw32.dll`, `localization*.txt`, `zone/all/*.ff`, `zone/english/*.ff`. Normalmente em `C:\...` (Steam/instalação). Serão copiados uma única vez para `~/t6-server/linux/game/`. |
| Senha RCON de teste | sim | Escolha uma senha temporária forte ou peça ao usuário; substitui `ALTERE-ESTA-SENHA-RCON` nos CFGs locais. Não use senha de produção e não a exponha no relatório. |
| Chave Plutonium + IP público + port forwarding | não (condicional) | Só para T14 (online/externo). Sem chave ou sem IP público/port forwarding, marque T14 como `SKIP` (ou `PARCIAL` só com listagem). Nunca commite/imprima a chave. |
| Outro dispositivo com cliente T6 Plutonium na mesma LAN | não (condicional) | Para T09/T14 (conexão real de jogador). Sem ele, faça o possível com sonda RCON de outra máquina e registre a limitação. |
| Outra rede externa (ex.: notebook no hotspot do celular) | não (condicional) | Para T14 (conexão externa). |
| Acesso ao roteador para port forwarding | não (condicional) | Necessário apenas para T14 externo. |

## 4. Preparação do ambiente

> Convenção: comandos marcados como **PowerShell (Windows)** rodam no Windows
> (PowerShell; instalações/regras de firewall como Administrador). Comandos
> marcados como **Ubuntu (WSL)** rodam na distro Ubuntu do WSL2. Substitua
> `<DISTRO>` (ex.: `Ubuntu` ou `Ubuntu-24.04`) pelo nome retornado por
> `wsl -l -v`.

### 4.1 Conferir Windows e WSL2

**PowerShell (Windows):**

```powershell
Get-ComputerInfo | Select-Object WindowsProductName, WindowsVersion, OsBuildNumber
wsl --status
wsl --version
wsl -l -v
```

**Aprovado se:** a distro Ubuntu aparece com `VERSION 2`. Se aparecer
`VERSION 1`, converta (`wsl --set-version Ubuntu 2`) ou registre como bloqueio.
Se `wsl --install`/`--update` for necessário, coordene com o usuário (admin e
possível reboot). Registre também espaço livre em `C:` (`Get-PSDrive C`) e
memória/CPU (`Get-CimInstance Win32_ComputerSystem | Select-Object TotalPhysicalMemory,NumberOfLogicalProcessors`).

### 4.2 Conferir o Docker dentro do Ubuntu (WSL2)

No terminal **Ubuntu (WSL)**:

```bash
lsb_release -a
uname -a
id
df -h ~
df -T ~
findmnt -T ~ -o SOURCE,FSTYPE,TARGET
```

**Aprovado se:** `df -T ~`/`findmnt` mostram filesystem `ext4` (não `9p`,
`drvfs`, `ntfs` etc.), o usuário é uid/gid `1000` e há espaço livre suficiente
(reserve ~15–30 GB: imagem ~3 GB, cache de build, jogo copiado e 2 prefixos
Wine de ~1,7 GB cada).

Escolha/instale o modo Docker:

#### Opção A — Docker Desktop (backend WSL 2 + WSL Integration)

1. Instale o Docker Desktop no Windows (se ainda não estiver instalado) e abra-o.
2. Em **Settings > General**, use o engine **WSL 2** (ex.: **Use WSL 2 based
   engine**). Não use o engine **Docker VMM** para este projeto.
3. Em **Settings > Resources > WSL Integration**, habilite a distro Ubuntu.
4. **Apply & Restart**. O Docker Desktop precisa estar rodando para os comandos
   no Ubuntu funcionarem.

No **Ubuntu (WSL)**:

```bash
docker version
docker compose version
docker info --format 'name={{.Name}} ostype={{.OSType}} arch={{.Architecture}} os={{.OperatingSystem}} server={{.ServerVersion}}'
```

**Aprovado se:** `docker version` mostra Client e Server (sem erro de socket),
`OSType=linux`, `Architecture=x86_64`/`amd64` e `docker compose version` responde
(v2). Registre a versão do Docker Desktop/engine.

#### Opção B — Docker Engine + Compose dentro do WSL2

No **Ubuntu (WSL)** (se ainda não instalado):

```bash
sudo apt update
sudo apt install -y git docker.io docker-compose-v2 python3
sudo usermod -aG docker "$USER"
```

Feche e reabra o terminal Ubuntu (ou `newgrp docker`) e confirme que
`docker version` funciona **sem** `sudo`. Para o daemon iniciar junto com o WSL,
habilite o systemd em `/etc/wsl.conf`:

```bash
sudo tee /etc/wsl.conf >/dev/null <<'EOF'
[boot]
systemd=true
EOF
```

No **PowerShell (Windows)**, reinicie o WSL e reabra o Ubuntu:

```powershell
wsl --shutdown
```

No Ubuntu, se o daemon não estiver ativo: `sudo service docker start`. Verifique
com os mesmos comandos da Opção A. Para LAN/online no Windows 11, ative a rede
espelhada em `C:\Users\<usuario>\.wslconfig` e reinicie o WSL novamente:

```ini
[wsl2]
networkingMode=mirrored
```

**Atenção:** no Windows 10, `networkingMode=mirrored` não existe; para expor as
portas UDP à LAN/online use a Opção A (Docker Desktop). Se o teste de bind
mount da T02 falhar, veja o diagnóstico lá antes de continuar.

> **Não mantenha Docker Desktop (WSL Integration) e Docker Engine local ativos
> ao mesmo tempo na mesma distro na mesma rodada** para evitar conflito de
> socket/contexto. Faça a validação completa em um modo principal; o outro modo
> é o teste opcional T15.

### 4.3 Clonar o repositório no ext4 do WSL2

No **Ubuntu (WSL)**:

```bash
cd ~
git clone https://github.com/Gustavo10Destroyer/t6-server.git ~/t6-server
cd ~/t6-server
git log --oneline -1
git status --short --branch
```

Se o repositório já existir em `~/t6-server`, entre nele, confira
`git status --short` (não descarte alterações locais do usuário sem perguntar)
e atualize com `git pull --ff-only`. Registre o commit validado.

Confira que os scripts do checkout têm finais de linha LF (o `.gitattributes`
deve garantir isso mesmo no Windows):

```bash
cd ~/t6-server/linux
git check-attr text eol -- src/entrypoint.sh
file src/entrypoint.sh
grep -rn $'\r' src/ config-examples/ docker-compose.example.yml || echo SEM_CR
```

**Aprovado se:** `eol: lf`, `file` não mostra CRLF e `SEM_CR` aparece.

### 4.4 Layout, arquivos do BO2 e CFGs

No **Ubuntu (WSL)**, dentro de `~/t6-server/linux`:

```bash
cp docker-compose.example.yml docker-compose.yml
mkdir -p instances/mp-1/config instances/mp-1/data \
         instances/zm-1/config instances/zm-1/data shared game
cp config-examples/t6mp.cfg instances/mp-1/config/server.cfg
cp config-examples/t6zm.cfg instances/zm-1/config/server.cfg
```

Copie os arquivos originais do BO2 do disco do Windows para `game/` **uma única
vez** (peça o caminho ao usuário; converta com `wslpath` se precisar):

```bash
# exemplo; substitua pelo caminho real informado pelo usuário
SRC_WIN='C:\Program Files (x86)\Steam\steamapps\common\Call of Duty Black Ops II'
SRC_WSL="$(wslpath -u "$SRC_WIN")"
cp -a "$SRC_WSL"/. game/
```

Confira os arquivos esperados e o tamanho:

```bash
test -f game/binkw32.dll && echo BINKW32_OK
find game -maxdepth 1 -name 'localization*.txt' | sed -n '1,5p'
echo "zone/all=$(find game/zone/all -maxdepth 1 -name '*.ff' | wc -l)"
echo "zone/english=$(find game/zone/english -maxdepth 1 -name '*.ff' | wc -l)"
du -sh game
```

**Aprovado se:** `binkw32.dll` existe, há `localization*.txt` e há arquivos
`.ff` em `zone/all` e `zone/english`. Não copie esses arquivos para o Git.

Edite os dois CFGs locais (`instances/mp-1/config/server.cfg` e
`instances/zm-1/config/server.cfg`) e troque **somente** o placeholder
`ALTERE-ESTA-SENHA-RCON` por uma senha RCON de teste, mantendo o restante
(`g_log`, `g_logSync 2`, `rcon_localhost_bypass 0`,
`rconWhitelistAdd "127.0.0.1"`, `rconWhitelistAdd "172.28.0.1"`). Prefira
editar pelo terminal do WSL/VS Code WSL para não introduzir CRLF. Depois:

```bash
grep -q 'ALTERE-ESTA-SENHA-RCON' instances/mp-1/config/server.cfg && \
  echo 'ERRO: placeholder MP ainda presente' || echo MP_SENHA_TROCADA
grep -q 'ALTERE-ESTA-SENHA-RCON' instances/zm-1/config/server.cfg && \
  echo 'ERRO: placeholder ZM ainda presente' || echo ZM_SENHA_TROCADA
grep -n $'\r' instances/mp-1/config/server.cfg instances/zm-1/config/server.cfg || echo CFG_LF_OK
```

Ajuste as permissões do storage persistente para o uid/gid 1000 do container:

```bash
sudo chown -R 1000:1000 instances/mp-1/data instances/zm-1/data
ls -ldn instances/mp-1/data instances/zm-1/data
```

**Aprovado se:** os diretórios pertencem a `1000:1000`.

## 5. Roteiro de testes

Execute na ordem. Guarde saídas/evidências em um diretório **fora do
repositório** (ex.: `/tmp/t6-win-evidence/` no WSL2) e resuma os resultados no
relatório da seção 8. Quando um teste depender de condição indisponível
(chave/IP público/cliente LAN), marque `SKIP` com motivo e siga adiante.

### T01 — Ambiente, WSL2 e filesystem

**Objetivo:** confirmar Windows/WSL2, versão/arquitetura, filesystem ext4 e
recursos.

**Comandos:** já executados em 4.1–4.2. Registre também:

**Ubuntu (WSL):**

```bash
free -h
nproc
df -h ~
df -T ~
docker info --format 'StorageDriver={{.Driver}} Root={{.DockerRootDir}}'
docker system df
```

**PowerShell (Windows):**

```powershell
Get-PSDrive C | Select-Object Used,Free
Get-NetConnectionProfile | Select-Object Name,InterfaceAlias,NetworkCategory
Get-NetAdapter | Select-Object Name,Status,LinkSpeed
```

**Aprovado se:** distro em WSL2; `~/t6-server` em ext4 (não `/mnt/c`); Docker
responde no Ubuntu com `OSType=linux`/AMD64; recursos e espaço livre registrados
(se disco/memória forem insuficientes, registre e prossiga com cautela).

### T02 — Docker + bind mount de caminho do WSL2 (detecta Docker VMM)

**Objetivo:** provar que o Docker em uso monta caminhos dentro do `$HOME` do
WSL2 e respeita `:ro` e uid/gid 1000. Este teste falha cedo no engine Docker
VMM do Docker Desktop.

**Ubuntu (WSL):**

```bash
mkdir -p ~/t6-bindtest
echo ok > ~/t6-bindtest/probe.txt
docker run --rm --user 1000:1000 \
  -v "$HOME/t6-bindtest:/mnt:ro" busybox:1.36 \
  sh -c 'cat /mnt/probe.txt; touch /mnt/x 2>&1 || echo RO_OK'
docker run --rm --user 1000:1000 \
  -v "$HOME/t6-bindtest:/mnt:rw" busybox:1.36 \
  sh -c 'echo gravado > /mnt/from-container.txt && stat -c "uid:gid=%u:%g" /mnt/from-container.txt'
cat ~/t6-bindtest/from-container.txt
ls -ln ~/t6-bindtest
rm -rf ~/t6-bindtest
```

**Aprovado se:** aparecem `ok` e `RO_OK` (a escrita em `:ro` deve falhar com
`Read-only file system`), o arquivo criado em `:rw` aparece no host e pertence a
`1000:1000`. **Se aparecer `Mount denied: ... is inside the WSL distro`** (ou
erro equivalente): o Docker Desktop está com engine Docker VMM; troque para o
engine WSL 2 + WSL Integration (Opção A) ou use a Opção B. Registre a mensagem
exata e a configuração do engine.

### T03 — Checkout e testes unitários no WSL2

**Objetivo:** confirmar que o checkout no Windows/WSL não quebrou os scripts e
que a suíte unitária passa.

**Ubuntu (WSL):**

```bash
cd ~/t6-server/linux
python3 --version
python3 -m unittest discover -s tests/unit -v
git status --short
```

**Aprovado se:** `Ran 75 tests ... OK` (ou contagem atual do repositório) e
nenhum erro de sintaxe/CRLF. Note se foi necessário instalar `python3` no
Ubuntu (não faz parte da imagem runtime). `docker-compose.yml`, `game/`,
`instances/` e `shared/` podem aparecer como não rastreados/ignorados; não os
adicione ao Git.

### T04 — Build da imagem e inspeção do conteúdo

**Objetivo:** construir a imagem no Windows/WSL2 e verificar versões, plugin,
baseline, ausência de arquivos do BO2/updater/chaves e arquitetura.

**Ubuntu (WSL), em `~/t6-server/linux`:**

```bash
docker compose -f docker-compose.example.yml config >/dev/null && echo COMPOSE_CONFIG_OK
start=$(date +%s)
docker compose build 2>&1 | tee /tmp/t6-win-evidence-build.log | tail -20
echo "BUILD_SECONDS=$(( $(date +%s) - start ))"
```

Depois:

```bash
docker image inspect t6-server:latest \
  --format 'id={{.Id}} os={{.Os}} arch={{.Architecture}} size_bytes={{.Size}}'
docker run --rm --entrypoint sh t6-server:latest -c '
  echo "REVISION=$(cat /opt/plutonium/REVISION)"
  echo "WINE_VERSION=$(cat /opt/plutonium/WINE_VERSION)"
  echo "PLUGIN_SHA=$(sha256sum /opt/plutonium/plugins/t6-gsc-utils.dll | cut -d" " -f1)"
  echo "PLUGIN_PERMS=$(stat -c "%a %U:%G" /opt/plutonium/plugins/t6-gsc-utils.dll)"
  echo "GAMESETTINGS=$(find /opt/plutonium/storage/t6.dist/gamesettings -maxdepth 1 -type f -name "*.cfg" | wc -l)"
  echo "RECIPES=$(find /opt/plutonium/storage/t6.dist/recipes/mp -maxdepth 1 -type f -name "*.dsr" | wc -l)"
  test ! -e /opt/plutonium/bin/plutonium-launcher-win32.exe && test ! -e /opt/plutonium/bin/VibeCheck.exe && echo SEM_LAUNCHER=OK
  command -v plutonium-updater >/dev/null && echo ERRO_UPDATER_PRESENTE || echo SEM_UPDATER=OK
  echo "BO2_FILES=$(find /opt/plutonium -type f \( -name "*.ff" -o -name "binkw32.dll" -o -name "localization*.txt" \) ! -path "/opt/plutonium/storage/t6.dist/*" | wc -l)"
  echo "BASELINE_FF=$(find /opt/plutonium/storage/t6.dist/zone -maxdepth 1 -type f -name "*.ff" | wc -l)"
  find /opt/plutonium /opt/t6 /run /home /data -maxdepth 4 -type f \( -name "*.key" -o -name "server_key*" \) 2>/dev/null | sed -n "1,5p"
'
```

**Aprovado se:**

- build termina com sucesso e `COMPOSE_CONFIG_OK` aparece;
- `os=linux arch=amd64`; registre ID, tamanho (referência Linux: ~2,86 GB) e
  tempo de build;
- `PLUGIN_SHA=3b1447de429e36f0d3acb289d3c85223a5851a84828daf6cdaf980d11c43f432`,
  `PLUGIN_PERMS=444 root:root` (ou compatível somente leitura);
- `GAMESETTINGS=30`, `RECIPES=14`, `SEM_LAUNCHER=OK`, `SEM_UPDATER=OK`,
  `BO2_FILES=0` (os `.ff` em `storage/t6.dist/zone` são baseline do Plutonium;
  `BASELINE_FF=20`) e nenhuma chave do servidor (o `find` acima deve ficar vazio;
  a chave de assinatura do repositório WineHQ em `/etc/apt/keyrings` não conta);
- `REVISION` não vazio (referência: `5369`) e `WINE_VERSION` registrado.

### T05 — Subir MP e ZM, healthcheck, heartbeat e estabilidade

**Objetivo:** validar o boot real dos dois containers simultâneos, plugin,
heartbeat GSC, `status.json`, logs e tempos dentro dos timeouts
(`STARTUP_TIMEOUT=120`, `HEARTBEAT_TIMEOUT=15`, `MAP_LOAD_TIMEOUT=60`).

**Ubuntu (WSL), em `~/t6-server/linux`:**

```bash
mkdir -p /tmp/t6-win-evidence
start=$(date +%s)
docker compose up -d
mp_ok=""; zm_ok=""
for i in $(seq 1 180); do
  for c in t6mp t6zm; do
    out=$(docker exec "$c" python3 - <<'PY' 2>/dev/null
import json
s = json.load(open('/run/t6/status.json'))
hb = s.get('last_heartbeat') or {}
delay = (hb.get('at_unix') or 0) - s['started_at_unix']
print(f"{s['mode']} state={s['state']} reason={s['reason']} port={s['net_port']} first_hb_delay={delay:.1f}s seq={hb.get('sequence')} age={hb.get('age_seconds')} map_changes={s.get('map_changes')} log={s['log_path']}")
PY
)
    if echo "$out" | grep -q 'state=HEALTHY'; then
      if [ "$c" = t6mp ] && [ -z "$mp_ok" ]; then mp_ok=$(( $(date +%s) - start )); echo "MP_FIRST_HEALTHY=${mp_ok}s :: $out"; fi
      if [ "$c" = t6zm ] && [ -z "$zm_ok" ]; then zm_ok=$(( $(date +%s) - start )); echo "ZM_FIRST_HEALTHY=${zm_ok}s :: $out"; fi
    fi
  done
  [ -n "$mp_ok" ] && [ -n "$zm_ok" ] && break
  sleep 1
done
echo "MP_OK=${mp_ok:-NAO} ZM_OK=${zm_ok:-NAO}"

# healthcheck Docker (pode levar até ~30 s por causa do intervalo de 30 s)
for i in $(seq 1 90); do
  hmp=$(docker inspect --format '{{.State.Health.Status}}' t6mp 2>/dev/null || echo missing)
  hzm=$(docker inspect --format '{{.State.Health.Status}}' t6zm 2>/dev/null || echo missing)
  [ "$hmp" = healthy ] && [ "$hzm" = healthy ] && break
  sleep 1
done
echo "DOCKER_HEALTH mp=$hmp zm=$hzm elapsed=$(( $(date +%s) - start ))s"
docker compose ps
```

Inspecione status, healthcheck, logs e plugin:

```bash
for c in t6mp t6zm; do
  echo "=== $c ==="
  docker exec "$c" python3 -m json.tool /run/t6/status.json | sed -n '1,60p'
  docker inspect --format '{{json .State.Health}}' "$c" | python3 -m json.tool
  docker exec "$c" python3 /opt/t6/healthcheck.py
done

docker logs t6mp 2>&1 | sed -r 's/\x1b\[[0-9;]*[A-Za-z]//g' | sed -n '1,50p' | tee /tmp/t6-win-evidence/t6mp-boot.log
docker logs t6zm 2>&1 | sed -r 's/\x1b\[[0-9;]*[A-Za-z]//g' | sed -n '1,50p' | tee /tmp/t6-win-evidence/t6zm-boot.log
docker logs t6mp 2>&1 | sed -r 's/\x1b\[[0-9;]*[A-Za-z]//g' | grep -E 'loaded plugin|failed to load plugin|t6-prepare|t6-supervisor' | head -20

for f in instances/mp-1/data/main/logs/t6mp.log instances/zm-1/data/main/logs/t6zm.log; do
  echo "=== $f ==="
  test -f "$f" && wc -l "$f" || echo AUSENTE
  sed -r 's/\x1b\[[0-9;]*[A-Za-z]//g' "$f" | tail -20
done
```

Estabilidade por ~60 s (sem reinícios, heartbeat contínuo):

```bash
sleep 60
for c in t6mp t6zm; do
  docker exec "$c" python3 -c 'import json; s=json.load(open("/run/t6/status.json")); hb=s["last_heartbeat"]; print(s["mode"], s["state"], "reason=", s["reason"], "seq=", hb["sequence"], "age=", hb["age_seconds"])'
  docker inspect --format '{{.Name}} restarts={{.RestartCount}} health={{.State.Health.Status}}' "$c"
done
```

**Aprovado se:**

- MP e ZM chegam a `HEALTHY` sem timeout e o `HEALTHCHECK` Docker fica
  `healthy` nos dois;
- heartbeat GSC aparece no game log (`T6_WATCHDOG_HEARTBEAT`) e avança a
  sequência (~2 s); `age_seconds` pequeno; após 60 s continuam `HEALTHY`, sem
  `UNHEALTHY` e com `RestartCount=0`;
- `status.json` mostra `mode`, `net_port` (MP 4976, ZM 4977), `log_path`
  corretos;
- `loaded plugin "t6-gsc-utils" (t6-gsc-utils.dll)!` aparece no boot dos dois
  containers, sem `failed to load plugin`;
- game logs existem e crescem; preflight sem erros de permissão/symlink;
- **registre os tempos reais**: `start`→primeiro `HEALTHY` (referência Linux:
  primeiro heartbeat ~7–10 s, `healthy` <30 s), `first_hb_delay`, tempo até
  `DOCKER_HEALTH healthy`. Se o primeiro boot passar de ~60 s mas ficar dentro
  dos timeouts (120/15/60), registre o valor e verifique se é lentidão de
  primeira execução/cache frio; se ocorrer `startup_timeout` ou
  `heartbeat_timeout`, é **FAIL** (colete logs e `status.json`).

### T06 — Volumes, bind mounts, permissões e symlinks em `/data`

**Objetivo:** validar que `/game`, `/config` e `/shared` são somente leitura,
`/data` é gravável por uid 1000, os symlinks do baseline são criados e os binds
vêm do WSL2 (não de `/mnt/c`).

**Ubuntu (WSL), em `~/t6-server/linux`:**

```bash
for c in t6mp t6zm; do
  echo "=== mounts $c ==="
  docker inspect "$c" --format '{{range .Mounts}}{{println .Type .Source "->" .Destination "rw=" .RW}}{{end}}'
done

docker exec t6mp sh -c '
  id
  for d in /game /config /shared; do
    if touch "$d/.ro-probe" 2>/dev/null; then echo "ERRO: $d gravável"; rm -f "$d/.ro-probe"; else echo "$d: RO_OK"; fi
  done
  if touch /data/.rw-probe 2>/dev/null; then rm -f /data/.rw-probe; echo "/data: RW_OK"; else echo "ERRO: /data sem escrita"; fi
  stat -f -c "DATA_FSTYPE=%T" /data
  ls -ld /data /data/scripts /data/zone /data/plutonium /data/.t6-runtime
  readlink /data/.t6-runtime/active.cfg
  readlink /data/scripts/t6_watchdog_heartbeat.gsc
  echo "BASELINE_SYMLINKS=$(find /data/plutonium /data/raw /data/zone /data/gamesettings /data/recipes -maxdepth 1 -type l 2>/dev/null | wc -l)"
  ls /data/gamesettings 2>/dev/null | head -5
'

ls -ln instances/mp-1/data instances/mp-1/data/main/logs 2>/dev/null | head -20
ls -l instances/mp-1/data | head -20   # symlinks "pendurados" no host são esperados
```

**Aprovado se:**

- `/game`, `/config` e `/shared` recusam escrita (`RO_OK`); `/data` aceita
  (`RW_OK`);
- `/data/.t6-runtime/active.cfg` aponta para `/config/server.cfg` (ou nome do
  `SERVER_CFG`) e `t6_watchdog_heartbeat.gsc` para `/opt/t6/heartbeat.gsc` (ou
  destino equivalente interno);
- symlinks do baseline criados (sem erros de symlink nos logs), arquivos/logs
  em `/data` pertencem a `1000:1000` no host;
- os mounts `Source` correspondem a caminhos do projeto dentro do WSL2 (se o
  Docker Desktop mostrar caminho interno traduzido, confirme que a origem
  configurada é `~/t6-server/linux/...` e que `/mnt/c` não aparece);
- **registre** `DATA_FSTYPE` (pode variar com Docker Desktop/WSL2) e o tempo de
  boot (T05); não é necessariamente bug se o fs interno for diferente de ext4,
  mas registre para análise de desempenho.

### T07 — RCON por loopback dentro do container

**Objetivo:** confirmar que o jogo escuta RCON em `NET_PORT/udp` e que a senha
do CFG é aceita, sem expor a senha no histórico/relatório.

**Ubuntu (WSL):**

```bash
for c in t6mp t6zm; do
  echo "=== RCON loopback $c ==="
  docker exec -i "$c" python3 - <<'PY'
import json, socket
rt = json.load(open('/run/t6/runtime.json'))
pw = rt['rcon_password'].encode()
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.settimeout(3)
s.sendto(b'\xff\xff\xff\xffrcon ' + pw + b' status\0', ('127.0.0.1', rt['net_port']))
try:
    data = s.recvfrom(65535)[0]
    print('RCON_LOOPBACK_OK', len(data), data.decode('latin1').replace('\n', ' ')[:200])
except Exception as exc:
    print('RCON_LOOPBACK_FAIL', repr(exc))
PY
done
```

**Aprovado se:** os dois retornam `RCON_LOOPBACK_OK` com resposta não vazia
(ex.: status/map/gametype). Se falhar, verifique no game log `Rcon from
127.0.0.1`, `rconWhitelistAdd "127.0.0.1"`, senha trocada e porta; registre os
logs sanitizados. Aguarde >0,5 s entre comandos do mesmo IP (rate limit).

### T08 — RCON pela porta publicada (WSL e Windows) e whitelist/origem

**Objetivo:** validar o mapeamento UDP publicado, a whitelist do gateway e a
origem vista pelo container (importante no Windows/WSL2). Nunca imprima a senha.

**Ubuntu (WSL), em `~/t6-server/linux`** (cliente na distro, fora do container):

```bash
python3 - <<'PY'
import re, socket
casos = [
    ('instances/mp-1/config/server.cfg', 4976),
    ('instances/zm-1/config/server.cfg', 4977),
]
for cfg, port in casos:
    txt = open(cfg, encoding='utf-8').read()
    pw = re.search(r'set\s+rcon_password\s+"([^"]+)"', txt).group(1).encode()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(3)
    s.sendto(b'\xff\xff\xff\xffrcon ' + pw + b' status\0', ('127.0.0.1', port))
    try:
        data = s.recvfrom(65535)[0]
        print(port, 'RCON_PUBLISHED_WSL_OK', len(data), data.decode('latin1').replace('\n', ' ')[:120])
    except Exception as exc:
        print(port, 'RCON_PUBLISHED_WSL_FAIL', repr(exc))
PY
```

**PowerShell (Windows),** enviando de `127.0.0.1` para a porta publicada no
host (teste válido para Docker Desktop e para Docker Engine no WSL2 com rede
espelhada; em NAT puro sem espelhamento pode não alcançar — registre o modo):

```powershell
$pw = Read-Host -Prompt 'Senha RCON de teste (nao sera exibida)'
foreach ($port in 4976, 4977) {
  $prefix = [byte[]](0xff,0xff,0xff,0xff)
  $body = [System.Text.Encoding]::ASCII.GetBytes("rcon $pw status`0")
  $packet = $prefix + $body
  $udp = New-Object System.Net.Sockets.UdpClient
  $udp.Connect([System.Net.IPAddress]::Loopback, $port)
  $udp.Client.ReceiveTimeout = 3000
  [void]$udp.Send($packet, $packet.Length)
  $buf = New-Object byte[] 65535
  try {
    $n = $udp.Client.Receive($buf)
    $txt = [System.Text.Encoding]::ASCII.GetString($buf, 0, $n)
    Write-Output ("RCON_PUBLISHED_WINDOWS_OK port={0} bytes={1} resp={2}" -f $port, $n, $txt.Substring(0, [Math]::Min(120, $txt.Length)))
  } catch {
    Write-Output ("RCON_PUBLISHED_WINDOWS_FAIL port={0} {1}" -f $port, $_.Exception.Message)
  }
  $udp.Close()
  Start-Sleep -Milliseconds 800
}
```

Após os testes, confira no game log o IP de origem registrado:

```bash
for f in instances/mp-1/data/main/logs/t6mp.log instances/zm-1/data/main/logs/t6zm.log; do
  echo "=== $f ==="
  grep -a 'Rcon from' "$f" | tail -10
done
```

**Aprovado se:**

- o RCON pela porta publicada responde a partir do host (WSL e/ou Windows,
  conforme o modo) ou, se o IP de origem não estiver na whitelist padrão,
  registre o IP em `Rcon from <IP>`: adicione temporariamente
  `rconWhitelistAdd "<IP>"` no CFG local, recrie o container
  (`docker compose up -d --force-recreate t6mp` ou ambos) e confirme que a
  resposta passa a funcionar. **Se o IP de origem no Windows for diferente de
  `172.28.0.1` e o CFG de exemplo padrão não funcionar sem ajuste, registre como
  achado/FAIL de documentação/configuração** (com o IP observado) e proponha o
  ajuste;
- confirme visualmente que o `status` retornou dados do servidor;
- registre qual origem funcionou (WSL loopback, Windows loopback, IP gateway) e
  se a whitelist padrão (`172.28.0.1` + `127.0.0.1`) foi suficiente. Remova
  qualquer IP temporário adicionado ao final.

### T09 — Portas publicadas, firewall do Windows e acesso pela LAN

**Objetivo:** confirmar publicação UDP no host e conectividade a partir de
outro dispositivo da LAN (ou registrar limitação).

**Ubuntu (WSL):**

```bash
cd ~/t6-server/linux
docker port t6mp
docker port t6zm
ss -lunp 2>/dev/null | grep -E ':(4976|4977|3074|3075)\b' || echo SEM_LISTA_NO_WSL
```

**PowerShell (Windows) — como Administrador para criar a regra, se ainda não
existir:**

```powershell
Get-NetUDPEndpoint -LocalPort 4976,4977,3074,3075 |
  Select-Object LocalAddress,LocalPort,OwningProcess | Format-Table -AutoSize

# Se não houver regra de firewall para o teste:
New-NetFirewallRule -DisplayName "t6-server UDP" -Direction Inbound -Action Allow -Protocol UDP -LocalPort 4976,4977,3074,3075
Get-NetFirewallRule -DisplayName "t6-server UDP" | Format-Table DisplayName,Enabled,Direction,Action,Profile

# IP do Windows na LAN e perfil de rede (Private é o esperado):
Get-NetIPAddress -AddressFamily IPv4 |
  Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' } |
  Select-Object InterfaceAlias,IPAddress,PrefixLength
Get-NetConnectionProfile | Select-Object Name,InterfaceAlias,NetworkCategory
```

**Teste LAN (se houver outro dispositivo/cliente T6):**

- Peça ao usuário para conectar de outro PC/notebook na mesma LAN com o cliente
  Plutonium T6 em `<IP_LAN_DO_WINDOWS>:4976` (MP) e `:4977` (ZM), ou teste uma
  sonda RCON UDP a partir de outra máquina (`<IP_LAN_DO_WINDOWS>:4976`) — mesmo
  que a whitelist bloqueie a resposta, o game log deve registrar
  `Rcon from <IP_DO_CLIENTE>` se o pacote chegou ao container;
- confirme no game log a conexão/`Rcon from` e, se for cliente de jogo,
  registre se entrou no servidor/mapa.

**Aprovado se:** as portas `4976/udp`, `4977/udp`, `3074/udp` e `3075/udp`
estão publicadas/escutando no host (Docker Desktop/Windows ou WSL com rede
espelhada); a regra de firewall existe (ou foi criada); havendo segundo
dispositivo, o pacote/conexão chega ao container. **Registre** IP LAN do Windows,
perfil de rede, versão/janela do Windows e resultado LAN; se não houver segundo
dispositivo, marque a parte LAN como `SKIP`/`PARCIAL` com motivo (não invente
PASS).

### T10 — Troca de mapa (`map_rotate` → `LOADING_MAP` → `HEALTHY`)

**Objetivo:** validar a rotação de mapa real nos containers (no smoke Docker
Linux a rotação não foi forçada; é validação nova).

**Ubuntu (WSL), em `~/t6-server/linux`, execute para `t6mp` e repita para `t6zm`:**

```bash
for c in t6mp t6zm; do
  echo "=== map_rotate $c ==="
  docker exec -i "$c" python3 - <<'PY'
import json, socket, time
rt = json.load(open('/run/t6/runtime.json'))
pw = rt['rcon_password'].encode(); port = rt['net_port']
def st():
    try: return json.load(open('/run/t6/status.json'))
    except Exception: return {}
def send(cmd):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(2)
    s.sendto(b'\xff\xff\xff\xffrcon ' + pw + b' ' + cmd.encode() + b'\0', ('127.0.0.1', port))
    try: return s.recvfrom(65535)[0]
    except Exception: return b''
s0 = st(); old_mc = s0.get('map_changes') or 0
print('antes state=%s seq=%s map_changes=%s' % (s0.get('state'), (s0.get('last_heartbeat') or {}).get('sequence'), old_mc))
time.sleep(0.7)
resp = send('map_rotate')
print('rcon_resp_bytes=%d' % len(resp))
seen = []; t0 = time.time(); switched = False; ok = False
while time.time() - t0 < 75:
    s = st(); state = s.get('state'); hb = s.get('last_heartbeat') or {}
    key = (state, s.get('map_changes'))
    if not seen or seen[-1] != key:
        seen.append(key)
        print('%.2fs state=%s seq=%s map_changes=%s' % (time.time()-t0, state, hb.get('sequence'), s.get('map_changes')))
    if state == 'LOADING_MAP': switched = True
    if switched and state == 'HEALTHY' and (hb.get('sequence') or 99) <= 2:
        ok = True; break
    if state == 'UNHEALTHY':
        break
    time.sleep(0.1)
final = st()
print('final state=%s reason=%s map_changes=%s seen=%s' % (final.get('state'), final.get('reason'), final.get('map_changes'), seen))
print('RESULT', 'MAP_ROTATE_OK' if ok and final.get('state') == 'HEALTHY' else 'MAP_ROTATE_CHECK')
PY
done
```

Confira também no game log:

```bash
for f in instances/mp-1/data/main/logs/t6mp.log instances/zm-1/data/main/logs/t6zm.log; do
  echo "=== $f ==="
  sed -r 's/\x1b\[[0-9;]*[A-Za-z]//g' "$f" | grep -a -E 'ShutdownGame:|InitGame:|T6_WATCHDOG_HEARTBEAT' | tail -12
done
```

**Aprovado se:** os dois containers passam por `LOADING_MAP` (ou incrementam
`map_changes`) e voltam a `HEALTHY` com novo heartbeat (sequência reinicia em 1
ou próximo de 1), sem `map_load_timeout`/restart; o game log mostra novo
`InitGame:` e heartbeats após a troca. Registre o tempo de carregamento do mapa
(limite 60 s) e se houve `UNHEALTHY` (FAIL).

### T11 — Parada graciosa, persistência e restart

**Objetivo:** validar `docker stop` gracioso (RCON `quit`, exit 0, sem restart),
persistência de `/data` e subida após parada.

**Ubuntu (WSL), em `~/t6-server/linux`:**

```bash
# marcador de persistência e contagem de restarts antes
docker exec t6mp sh -c 'echo persist-test > /data/.persist-test && echo MARCADOR_OK'
docker inspect --format 'restarts_antes={{.RestartCount}}' t6mp

start=$(date +%s)
docker compose stop t6mp
echo "STOP_ELAPSED=$(( $(date +%s) - start ))s"
docker inspect --format 'status={{.State.Status}} exit={{.State.ExitCode}} restarts={{.RestartCount}}' t6mp
docker logs t6mp 2>&1 | sed -r 's/\x1b\[[0-9;]*[A-Za-z]//g' | tail -15

# repete o stop gracioso no ZM
start=$(date +%s)
docker compose stop t6zm
echo "STOP_ZM_ELAPSED=$(( $(date +%s) - start ))s"
docker inspect --format 'status={{.State.Status}} exit={{.State.ExitCode}} restarts={{.RestartCount}}' t6zm
```

**Aprovado se (cada container):** tempo de parada ~1–3 s (referência Linux; bem
abaixo de `stop_grace_period: 30s`), `exit=0`, `RestartCount` não aumenta,
log contém `sinal SIGTERM recebido`, `servidor encerrado (gracioso); rc=0` e o
game log contém `ShutdownGame:`; sem `forçado`/SIGKILL e sem reinício
indesejado. Suba novamente e valide persistência:

```bash
start=$(date +%s)
docker compose up -d
# aguarde os dois ficarem HEALTHY (reuse o laço de T05 ou aguarde com docker inspect/status.json)
```

Aguarde ambos `HEALTHY` (registre o tempo de subida após parada; prefixo Wine é
recriado) e verifique:

```bash
docker exec t6mp sh -c 'cat /data/.persist-test; ls -ln /data/.persist-test; rm -f /data/.persist-test'
docker inspect --format 'restarts_apos={{.RestartCount}} health={{.State.Health.Status}}' t6mp t6zm
ls -l instances/mp-1/data/main/logs/t6mp.log
sed -r 's/\x1b\[[0-9;]*[A-Za-z]//g' instances/mp-1/data/main/logs/t6mp.log | tail -5
```

**Aprovado se:** `/data/.persist-test` continua existindo com conteúdo/uid 1000;
o game log persistiu (novo heartbeat acrescentado, sem truncar); os containers
voltam a `healthy` sem loop de restart.

### T12 — Recuperação automática após crash

**Objetivo:** validar `SIGKILL` no processo do jogo → `UNHEALTHY/process_exit`
→ saída código 1 → `restart: unless-stopped` → novo boot `HEALTHY`, preservando
`/data`.

**Ubuntu (WSL), em `~/t6-server/linux`:**

```bash
docker inspect --format 'restarts_antes={{.RestartCount}}' t6mp
GAME_PID=$(docker exec t6mp python3 -c 'import json; print(json.load(open("/run/t6/status.json"))["pid"])')
echo "GAME_PID=$GAME_PID"
docker exec t6mp sh -c "kill -9 $GAME_PID"

# aguarda o restart automático e o novo HEALTHY com heartbeat fresco
for i in $(seq 1 120); do
  restarts=$(docker inspect --format '{{.RestartCount}}' t6mp 2>/dev/null || echo 0)
  state=$(docker exec t6mp python3 -c 'import json; s=json.load(open("/run/t6/status.json")); print(s["state"], (s.get("last_heartbeat") or {}).get("age_seconds"))' 2>/dev/null || echo missing)
  if [ "$restarts" -ge 1 ] && echo "$state" | grep -q '^HEALTHY '; then break; fi
  sleep 1
done
echo "RESTARTS_APOS=$restarts ESTADO_FINAL=$state"
docker inspect --format 'status={{.State.Status}} health={{.State.Health.Status}} restarts={{.RestartCount}} exit={{.State.ExitCode}}' t6mp
docker logs t6mp 2>&1 | sed -r 's/\x1b\[[0-9;]*[A-Za-z]//g' | grep -E 'processo encerrado inesperadamente|estado:|servidor iniciado|servidor encerrado|UNHEALTHY' | tail -20
docker inspect --format '{{.State.Health.Status}}' t6mp
```

**Aprovado se:** `RestartCount` incrementa (referência Linux: 1), os logs
mostram `processo encerrado inesperadamente rc=-9` (ou equivalente) /
`UNHEALTHY/process_exit` e novo `servidor iniciado`; o container volta a
`HEALTHY` com heartbeat fresco e `healthy`, preservando logs/marcadores em
`/data`. Registre o tempo de recuperação (do `kill` até novo `HEALTHY`). Se não
reiniciar, verifique `RestartPolicy` (`docker inspect --format
'{{.HostConfig.RestartPolicy.Name}}' t6mp` deve ser `unless-stopped`), logs e
`RestartCount`; registre o achado.

### T13 — Acesso a arquivos/logs pelo Windows

**Objetivo:** validar o fluxo de trabalho sugerido no README (Explorer, UNC
`\\wsl$\...`/`\\wsl.localhost\...`, edição com LF).

**Ubuntu (WSL):**

```bash
cd ~/t6-server/linux
wslpath -w "$PWD"
# opcional (abre o Explorer na pasta, se houver sessão gráfica):
# explorer.exe .
```

**PowerShell (Windows):** substitua `<DISTRO>` e `<USUARIO>` pelo caminho
retornado por `wslpath` (ou use a saída diretamente):

```powershell
$unc = "\\wsl$\<DISTRO>\home\<USUARIO>\t6-server\linux"
Test-Path $unc
Test-Path (Join-Path $unc 'instances\mp-1\data\main\logs\t6mp.log')
Get-Content (Join-Path $unc 'instances\mp-1\data\main\logs\t6mp.log') -Tail 5
Get-Content (Join-Path $unc 'instances\mp-1\config\server.cfg') -TotalCount 5
```

**Aprovado se:** o caminho `\\wsl$\<DISTRO>\...` (ou `\\wsl.localhost\...`)
abre no Explorer/`Test-Path` retorna `True`; o game log e o CFG são legíveis
pelo Windows. Registre o caminho UNC e se `explorer.exe .` abriu (se não houver
GUI/sessão, marque apenas a parte do Explorer como SKIP). Se editar CFG pelo
Windows, use editor que preserve LF/UTF-8 e confirme `grep -c $'\r'` = 0; não
mova o projeto para `C:\`.

### T14 — Modo online, listagem e conexão externa (condicional)

**Objetivo:** validar `LAN_MODE=0` com chave no WSL2, anúncio no master e — se
houver IP público/port forwarding — conexão de jogador/RCON externos (pendência
B2). **Só execute se o usuário fornecer chave válida e quiser testar; nunca
imprima/grave a chave em log/relatório.** Se não houver chave, marque `SKIP` e
justifique. Se houver chave mas não houver IP público/port forwarding, valide a
listagem e marque conexão externa como `SKIP`/`PARCIAL` (verifique CGNAT).

Preparação:

1. Peça ao usuário a(s) chave(s) do Plutonium e salve dentro do WSL2, fora do
   Git, com permissão restrita:
   ```bash
   cd ~/t6-server/linux
   mkdir -p secrets && chmod 700 secrets
   # copie/cole a chave em secrets/t6_server_key_mp.key (e zm.key se houver)
   chmod 600 secrets/*.key
   git check-ignore -v secrets/t6_server_key_mp.key
   ```
   Confirme que `git status --short` não mostra `secrets/` e nunca rode `cat`
   na chave em saída compartilhada.
2. Verifique se o host tem IP público (compare o IP da WAN no roteador com
   `curl -fsS https://api.ipify.org` no WSL; faixas privadas/CGNAT
   `100.64.0.0/10` indicam que conexão externa não funcionará sem provedor/IP
   público). Registre `IP_PUBLICO_SIM/NAO` e se há port forwarding UDP
   `4976→IP_WINDOWS` e `4977→IP_WINDOWS` no roteador (peça ao usuário para
   configurar, se necessário).
3. Edite `docker-compose.yml` local (nunca o `docker-compose.example.yml`):
   - em cada serviço testado, troque `LAN_MODE: "1"` por `LAN_MODE: "0"`;
   - descomente `SERVER_KEY_FILE: /run/secrets/t6_server_key_mp` (e `_zm`);
   - descomente o bloco `secrets:` de cada serviço;
   - descomente/adicione o bloco `secrets:` do topo:
     ```yaml
     secrets:
       t6_server_key_mp:
         file: ./secrets/t6_server_key_mp.key
       t6_server_key_zm:
         file: ./secrets/t6_server_key_zm.key
     ```
     Remova/ajuste as linhas do segredo não usado se testar só uma instância.
     Se só houver uma chave, teste **uma instância por vez** (a chave do
     Plutonium identifica um servidor) e registre qual foi testada.
4. Valide a configuração e recrie:
   ```bash
   docker compose config >/dev/null && echo COMPOSE_ONLINE_OK
   docker compose up -d --force-recreate
   ```
   Aguarde `HEALTHY`/`healthy` como em T05; registre logs
   `pronto: mode=... lan=0` e ausência de erros de preflight/chave.

Verifique que a chave **não vaza** (sem imprimir a chave):

```bash
for c in t6mp t6zm; do
  docker exec -i "$c" python3 - <<'PY'
import json, os
mode = json.load(open('/run/t6/status.json'))['mode']  # t6mp/t6zm
p = '/run/secrets/t6_server_key_' + mode[2:]           # mp/zm
if not os.path.exists(p):
    print('SECRET_AUSENTE', p); raise SystemExit
key = open(p, encoding='utf-8').read().strip()
for f in ('/run/t6/status.json', '/run/t6/runtime.json'):
    data = open(f, encoding='utf-8').read()
    print(f, 'LEAK' if key in data else 'ok')
PY
  docker inspect "$c" --format '{{range .Config.Env}}{{println .}}{{end}}' | grep -E '^SERVER_KEY=' && echo ERRO_SERVER_KEY_ENV || echo SEM_SERVER_KEY_ENV
done
```

   Opcionalmente, verifique também que `docker logs t6mp`/`t6zm` não contêm a
   chave usando um script que leia o arquivo local e só imprima `LEAK`/`ok`
   (nunca imprima a chave).

**Listagem online:** aguarde ~60–90 s e consulte
`https://plutonium.pw/api/servers` (salve o JSON em `/tmp` e procure as
instâncias pelo IP público/portas `4976`/`4977`, nome/gametype/map):

```bash
curl -fsS https://plutonium.pw/api/servers -o /tmp/plutonium-servers.json
python3 -m json.tool /tmp/plutonium-servers.json | grep -n -E '4976|4977|"port"' | head -30
```

**Aprovado (listagem) se:** a instância aparece na API com o IP público e a
porta igual à interna (`NET_PORT`, 1:1); registre trecho sanitizado (sem chave)
em `/tmp/t6-win-evidence/`.

**Conexão externa (se houver IP público + port forwarding + cliente/rede
externa):**

- De uma rede externa (ex.: hotspot móvel), conecte com o cliente Plutonium T6
  em `<IP_PUBLICO>:4976` (MP) ou `:4977` (ZM); confirme no game log a entrada do
  jogador e o carregamento do mapa;
- Teste RCON externo de outra rede: envie um comando, veja no game log
  `Rcon from <IP_EXTERNO>`, adicione temporariamente
  `rconWhitelistAdd "<IP_EXTERNO>"` no CFG local, recrie e confirme a resposta;
  depois remova o IP temporário;
- **Aprovado (externo) se:** jogador externo conecta e RCON externo responde
  após whitelist; registre IP:porta, horário, trechos sanitizados de log (sem
  senha/chave). Se não houver como testar de fora, registre `SKIP`/`PARCIAL`
  com o motivo (CGNAT, sem port forwarding, sem cliente etc.) — isso também
  atualiza a pendência B2 do `PLAN.md`.

Ao final, restaure o `docker-compose.yml` local para o modo LAN (ou conforme o
usuário preferir) e remova IPs temporários de whitelist dos CFGs; mantenha a
chave em `secrets/` com `600` se o usuário quiser (não a commite).

### T15 — Segundo modo de Docker (opcional/desejável)

**Objetivo:** validar o outro caminho documentado (Docker Engine no WSL2 vs
Docker Desktop backend WSL 2). **Não é bloqueante se não for possível testar os
dois sem conflito**; registre o que foi executado.

Se o ambiente permitir (sem manter os dois serviços competindo pelo mesmo
socket/contexto), repita no outro modo um subconjunto:

1. T02 (bind mount de `$HOME` em `:ro`/`:rw`);
2. `docker compose up -d --build` (ou build reaproveitando cache quando
   aplicável) e `healthy` de MP/ZM (T05 reduzido);
3. T06 (volumes `:ro`/`:rw` e symlinks em `/data`);
4. T08 (RCON pela porta publicada) + T09 (portas visíveis no Windows/LAN;
   lembre: Docker Engine no WSL2 exige `networkingMode=mirrored` no Windows 11
   para LAN/online, e no Windows 10 prefira Docker Desktop);
5. T11 (stop gracioso).

Registre claramente qual modo foi o principal (conjunto completo) e qual foi o
secundário (subconjunto), além de qualquer diferença de comportamento (ex.:
Docker VMM, origem do RCON, tempos, rede NAT vs espelhada).

## 6. Limpeza e estado final

- Remova marcadores/arquivos de teste temporários:
  `docker exec t6mp rm -f /data/.persist-test` (se ainda existir), IPs
  temporários de whitelist, probes em `/tmp` se desejar. **Não** remova
  `instances/`, `game/`, `shared/`, `secrets/` do usuário nem rode `git clean`.
- Pare os containers ao terminar (`docker compose stop`), a menos que o usuário
  peça para deixar rodando. Não é necessário apagar a imagem; se apagar, avise
  que o próximo uso exigirá rebuild.
- Confira `git status --short` no repositório: só devem aparecer arquivos de
  texto que você alterou de propósito (relatório, `PLAN.md`, correções
  mínimas). `docker-compose.yml`, `instances/`, `game/`, `shared/`, `secrets/`
  e logs não podem entrar no commit.

## 7. Registro no repositório, commit e push

Independentemente de PASS/FAIL, registre os resultados:

1. Preencha a seção **Relatório de resultados** abaixo (e mantenha o restante
   deste guia; se quiser, crie `docs/validacao-windows-resultados.md` e linke,
   mas o mais simples é preencher aqui).
2. Atualize `linux/PLAN.md` de forma **honesta e proporcional ao que foi
   executado**:
   - em `19.5 Pendências e bloqueios`, substitua/atualize o item **Host Windows
     (WSL2) — pendente** com o resultado (o que passou, em qual modo Docker,
     o que ficou pendente/skip);
   - em `19.8 Testes e evidências`, adicione um resumo datado com ambiente,
     tempos e achados;
   - em `20. Riscos e limitações conhecidas`, ajuste a frase de validação
     pendente conforme o resultado (ex.: validado em Docker Desktop WSL 2, com
     Docker Engine no WSL2 ainda não executado);
   - se T14 tiver validado conexão externa/RCON externo, atualize também B2 em
     `19.5`/`19.6` e a seção de modo online/limitações do `README.md` e
     `linux/README.md` com a evidência (se não, mantenha a pendência).
3. Se encontrar bugs/ajustes de documentação, faça a correção mínima necessária,
   rode os testes afetados (unitários/integração/Compose) e descreva no
   relatório. Não aproveite para refatorar o projeto.
4. Commit e push (se tiver credenciais/permissão; caso contrário, deixe o commit
   local e informe):
   ```bash
   cd ~/t6-server
   git status --short
   git diff --stat
   git add linux/docs/validacao-windows.md linux/PLAN.md
   # adicione explicitamente outros arquivos de texto corrigidos, se houver
   git commit -m "Valida host Windows (WSL2): resultados e achados"
   git push origin main
   ```
   Nunca use `git add -A`/`git add .` sem conferir `git status` (risco de
   incluir `docker-compose.yml` local, chaves ou logs). Se o push falhar por
   credencial, informe o hash do commit local e o que ficou pendente.

## 8. Relatório de resultados (preencher após a execução)

> Substitua os campos entre `<>` e as linhas `PENDENTE` pelos dados reais. Não
> inclua senha RCON, chaves, conteúdo de secrets nem logs brutos gigantes.
> Anexe apenas trechos sanitizados e caminhos de evidências locais.

### 8.1 Ambiente observado

- **Data da execução:** `2026-12-21`
- **Windows:** `Windows 10 Pro` (`ProductName`; `DisplayVersion=26H2`), build `26300.10251` (família Windows 11; observado via registro/`Get-ComputerInfo`).
- **WSL:** WSL `2.7.3.0` (kernel `6.6.114.1-1`, WSLg `1.0.73`, MSRDC `1.2.6676`, Direct3D `1.611.1-81528511`, DXCore `10.0.26100.1`); distro `Ubuntu-24.04` (`Ubuntu 24.04.5 LTS`), WSL 2, 12 CPUs, 11 GiB RAM + 3 GiB swap.
- **Filesystem do projeto:** ext4 (`/dev/sdd`, 1007G, 17G usados) montado em `/`; projeto em `/home/gusta/t6-server` (sem `/mnt/c`).
- **Docker (modo principal):** Docker Desktop `4.103.0` com backend WSL 2 (`docker-desktop` em WSL 2), WSL Integration em `Ubuntu-24.04`; CLI/Engine `29.10.2`, `linux/amd64`, `overlayfs`, root `/var/lib/docker`, cgroup `cgroupfs`; rede NAT padrão (sem `networkingMode=mirrored`, sem Docker VMM).
- **Docker (modo secundário, se testado):** não testado; Docker Engine/Compose nativo dentro do WSL2 não instalado (opcional, ver T15).
- **Commit validado:** `9bfeff4 Adiciona roteiro de validação em host Windows (WSL2)`; árvore local com `linux/docker-compose.yml` não rastreado (config de validação, não commitado).
- **Arquivos do BO2:** copiados de `D:\SteamLibrary\steamapps\common\Call of Duty Black Ops II` para `/home/gusta/t6-server/linux/game`; `du -sh` = `15G`; 141 `.ff` em `zone/all`, 73 em `zone/english`; `binkw32.dll` presente; nenhum arquivo do jogo commitado.
- **Senha RCON de teste:** definida localmente nos CFGs (`instances/mp-1/config/server.cfg` e `instances/zm-1/config/server.cfg`), valor não registrado.
- **T14 (online):** não executado; nenhuma chave Plutonium/IP público/port forwarding fornecidos; `SKIP`.
- **Cliente LAN/game disponível:** não; sem segundo dispositivo/T6 client. Foi feita apenas sonda local do próprio Windows para `10.160.197.13` (mesmo host).

### 8.2 Tabela de resultados

| ID | Teste | Resultado | Evidência (tempos, saídas resumidas, observações) |
|---|---|---|---|
| T01 | Ambiente, WSL2 e filesystem | PASS | Ubuntu 24.04.5 LTS em WSL2; ext4 1007G (`/dev/sdd`, 17G usados); 12 CPUs; 11 GiB RAM; Docker `29.10.2` linux/amd64, `overlayfs`, root `/var/lib/docker`. |
| T02 | Docker + bind mount do WSL2 (anti-Docker VMM) | PASS | `busybox:1.36`; bind mount `:ro` recusou escrita (`RO_OK`); bind mount `:rw` gravou com uid/gid `1000:1000` (`RW_OK`); projeto em ext4 do WSL2. |
| T03 | Checkout LF + testes unitários (75) | PASS | Checkout no ext4 sem CRLF; `python3 -m unittest discover -s tests/unit -v` → `Ran 75 tests ... OK` em `3.179s`. |
| T04 | Build + inspeção da imagem | PASS | `docker compose build` OK em ~862 s (14m22s, log `/tmp/t6-win-evidence-build.log`); imagem `sha256:e6636a248f5560e653d5bed9dd5a99f87e1ec5d825b799179e543ae9d30f9dd1`, `3868335431` bytes, `linux/amd64`; `REVISION=5369`, `WINE_VERSION=11.0.0.0~noble-1`, `PLUGIN_SHA=3b1447de429e36f0d3acb289d3c85223a5851a84828daf6cdaf980d11c43f432`, `PLUGIN_PERMS=444 root:root`, `GAMESETTINGS=30`, `RECIPES=14`, `SEM_LAUNCHER=OK`, `SEM_UPDATER=OK`; `BO2_FILES=0` fora do baseline; achado `BO2_FILES=20` originalmente era baseline Plutonium (ver 8.3). |
| T05 | MP+ZM healthy, heartbeat, plugin, estabilidade | PASS | MP `first_hb_delay=10.3s`, ZM `10.1s`; `DOCKER_HEALTH mp=healthy zm=healthy`; `loaded plugin "t6-gsc-utils" (t6-gsc-utils.dll)!`; após 60 s: MP/ZM `HEALTHY reason=heartbeat`, seq `45`/`46`, `age` ~0.2/1.6 s, `RestartCount=0`, `health=healthy`. |
| T06 | Volumes `:ro`/`:rw`, permissões e symlinks em `/data` | PASS | `config`/`game`/`shared` com `rw=false`; `data` com `rw=true`; sondas `RO_OK`/`RW_OK`; container uid/gid `1000(t6)`; `active.cfg -> /config/server.cfg`; heartbeat -> `/opt/t6/heartbeat.gsc`; arquivos de `/data` no host `1000:1000`. |
| T07 | RCON loopback interno | PASS | MP `127.0.0.1:4976` e ZM `127.0.0.1:4977` responderam `status` com 250 bytes (`mp_turbine`/`zm_transit`). |
| T08 | RCON pela porta publicada + whitelist/origem | PASS | Portas publicadas `4976/udp` e `4977/udp` responderam 250 bytes a partir do WSL e do Windows (`127.0.0.1`); `docker logs` registrou `Rcon from 172.28.0.1` (gateway Docker/Windows) e `Rcon from 127.0.0.1`; whitelist/origem funcionando; senha não registrada. |
| T09 | Portas UDP, firewall do Windows e LAN | PASS (LAN externa SKIP) | `docker port` e `ss` mostram `4976/4977/3074/3075` UDP publicados/escutando; `Get-NetUDPEndpoint` confirma as 4 portas no processo Docker; regra `t6-server UDP` criada (Inbound/Allow/UDP/4976,4977,3074,3075/Profile Any/Enabled True); IP LAN `10.160.197.13/24` em Wi-Fi com perfil `Public`; sem segundo dispositivo, LAN externa não testada; sonda local ao IP LAN respondeu 250 bytes. |
| T10 | `map_rotate` → `LOADING_MAP` → `HEALTHY` | PASS | MP: `HEALTHY` → `LOADING_MAP` → `HEALTHY` em ~2.0 s (`map_changes` 1→2, seq reset 1); ZM: em ~3.61 s (`map_changes` 0→1, seq reset 1); respostas RCON 167/197 bytes. |
| T11 | Parada graciosa + persistência + restart | PASS | `docker compose stop` em 2 s; MP/ZM `exit=0`, `oom=false`, log `servidor encerrado (gracioso); rc=0`; marcador `/data/t11-marker.txt` persistiu; restart voltou `healthy` em ~10 s com marcador preservado e `RestartCount=0`. |
| T12 | Recuperação automática pós-crash | PASS | `SIGKILL` no processo do jogo; `docker events` registrou `die exitCode=1`; `restart: unless-stopped` reiniciou; recuperação MP ~11 s, ZM ~17 s; `RestartCount` +1; novo `HEALTHY` com heartbeat fresco; marcador `/data/t11-marker.txt` preservado; log `processo encerrado inesperadamente rc=-9`. |
| T13 | Acesso a arquivos/logs pelo Windows | PASS (Explorer opcional SKIP) | UNC `\\wsl$\Ubuntu-24.04\home\gusta\t6-server\linux` acessível (`Test-Path=True`); log `instances/mp-1/data/main/logs/t6mp.log` e CFG legíveis pelo PowerShell; CFG com `grep -c '\r'=0` (LF); Explorer não aberto. |
| T14 | Modo online + listagem + conexão externa (condicional) | SKIP | Sem chave Plutonium, IP público ou port forwarding fornecidos; não executado; não foi possível validar listagem/conexão externa neste ambiente. |
| T15 | Segundo modo de Docker (opcional) | SKIP | Apenas Docker Desktop backend WSL 2 validado; Docker Engine/Compose nativo no WSL2 não instalado/testado; opcional e não bloqueante. |

**Resumo dos tempos medidos:**

| Métrica | MP | ZM | Referência Linux |
|---|---|---|---|
| Build (s) | 862 s (build único MP+ZM) | 862 s (build único MP+ZM) | registrar |
| `start` → primeiro `HEALTHY` (s) | ~28 s (prepare/Wine ~17 s + heartbeat 10.3 s) | ~28 s (prepare/Wine ~17 s + heartbeat 10.1 s) | ~7–10 s heartbeat; `healthy` <30 s |
| `first_hb_delay` (s) | 10.3 | 10.1 | ~7–9 s |
| Tempo até `DOCKER_HEALTH=healthy` (s) | 5 s após início do script de espera (healthcheck) | 5 s após início do script de espera (healthcheck) | <30 s |
| `map_rotate` → `HEALTHY` (s) | ~2.0 | ~3.61 | <60 s (limite) |
| `docker stop` gracioso (s) | 2 | 2 | ~1–3 s |
| Recuperação pós-crash (s) | 11 | 17 | registrar |

### 8.3 Achados e problemas

Liste cada desvio/bug/limitação encontrada, com: teste relacionado, sintoma,
comando, trecho sanitizado de log/status, impacto (bloqueante/não bloqueante) e
se foi corrigido (com arquivos e reteste).

- **T04 — falso positivo de `BO2_FILES` (não bloqueante; documentação corrigida):** o comando original encontrou `BO2_FILES=20`, mas todos são `.ff` pequenos do baseline do próprio Plutonium em `/opt/plutonium/storage/t6.dist/zone/` (`plutonium_mp.ff`, `plutonium_zm.ff`, `ffotd_tu17_*`, traduções `*_plutonium_*.ff`), não assets do BO2. Com a exclusão de `/opt/plutonium/storage/t6.dist/*`, o resultado é `BO2_FILES=0` e `BASELINE_FF=20`; nenhuma alteração na imagem foi necessária. O comando/critério do T04 neste guia foi ajustado para separar baseline de arquivos do jogo.
- **T04 — tamanho da imagem acima da referência Linux (não bloqueante):** `docker image inspect` no Docker Desktop/WSL2 reportou `3.868.335.431` bytes (~3,87 GB), contra ~2,86 GB no smoke Linux; build, execução, plugin e checks passaram. A diferença não foi investigada (possível diferença de content store/versão de base do Docker Desktop).
- **T09 — LAN externa não testada (não bloqueante):** o Windows está em Wi-Fi `10.160.197.13/24` com perfil `Public`; a regra de firewall `t6-server UDP` foi criada e as portas estão publicadas/escutando. Não havia segundo dispositivo/cliente T6; a sonda ao próprio IP LAN respondeu, mas isso não substitui um teste de outra máquina — parte LAN externa marcada como `SKIP`.
- **T13 — encoding no console do PowerShell (não bloqueante):** `Get-Content` exibiu acentos do CFG como `inst�ncia` no console; o arquivo está em UTF-8/LF (`grep -c '\r'=0`) e é lido corretamente por editores UTF-8. Usar `-Encoding utf8` no PowerShell ou editor que preserve UTF-8/LF ao editar pelo Windows.
- **T14/T15 — não executados (não bloqueantes):** T14 ficou `SKIP` por ausência de chave/IP público/port forwarding neste teste; T15 ficou `SKIP` porque apenas o Docker Desktop backend WSL 2 foi validado e o Docker Engine nativo no WSL2 não foi instalado.

### 8.4 Alterações feitas no repositório

- `linux/docs/validacao-windows.md`: preenchido o relatório de resultados (8.1–8.5); corrigido o check do T04 para excluir o baseline `storage/t6.dist` e registrar `BASELINE_FF=20`.
- `linux/PLAN.md`: atualizadas as seções 19.5, 19.6, 19.8 e 20 com o resultado da validação em Windows/WSL2, tempos, achados e pendências.
- Nenhuma alteração de código, Dockerfile ou imagem foi necessária. `linux/docker-compose.yml`, `instances/`, `game/` e `shared/` permanecem locais/não commitados.

### 8.5 Pendências restantes

- **T14 (online):** falta chave Plutonium válida, IP público/port forwarding e cliente/rede externa para validar listagem e conexão externa neste host Windows/WSL2; a listagem já havia sido validada em Linux em 2026-12-20 (B2), mas não foi reexecutada aqui.
- **T09 (LAN externa):** falta segundo dispositivo/cliente T6 na mesma LAN para confirmar chegada de pacote/conexão de outra máquina; a regra de firewall e o bind/publicação local estão validados.
- **T15 (opcional):** Docker Engine/Compose nativo dentro do WSL2 e `networkingMode=mirrored` não foram instalados/testados; repetir o subconjunto do guia se esse modo for necessário.
- **Próximos passos:** com chave/IP público, executar T14; com segundo cliente, fechar T09; opcionalmente validar T15; manter os containers parados ao final e não commitar `linux/docker-compose.yml`/dados locais.
