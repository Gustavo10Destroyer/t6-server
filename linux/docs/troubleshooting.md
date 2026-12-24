# Troubleshooting

Guia de diagnóstico por sintoma. Os logs do container (`docker compose logs
<serviço>`) mostram as mensagens dos prefixos `[t6-prepare]` (preparação) e
`[t6-supervisor]` (execução/watchdog). O estado corrente fica em
`/run/t6/status.json` e o game log em `/data/...`.

> Comandos com `t6mp`/`t6zm` referem-se aos nomes de serviço do
> `docker-compose.example.yml`; ajuste para os seus.

## 1. Build da imagem

| Sintoma | Causa provável | Ação |
|---|---|---|
| `apt-get` falha ao instalar `winehq-stable` | repositório WineHQ indisponível/mudou, ou falta `i386` | Verifique acesso a `dl.winehq.org`; o Dockerfile já habilita `dpkg --add-architecture i386` e usa `winehq-noble.sources`. Rebuild com `--no-cache`. |
| `sha256sum: FAILED` no updater, T6ServerConfigs ou t6-gsc-utils | download corrompido ou release alterado | Verifique rede/proxy; os hashes estão fixados no Dockerfile. Não desative a verificação. |
| `plutonium-updater` falha (rede, rate limit, CDN) | download do Plutonium no build depende de `api.plutonium.dev`/CDN | Verifique acesso à internet do build; tente novamente. |
| `test -f ...` falha no estágio `plutonium` | layout do updater mudou (arquivo esperado ausente) | Confira a saída do updater no build; revise os `test` do Dockerfile. |
| Build antigo não traz revisão nova | cache do estágio de download | Use `--no-cache` ou `--build-arg PLUTONIUM_CACHE_BUST=$(date +%s)`. |
| `failed to solve ...` por proxy/MTU | rede do daemon/Docker | Configure proxy no daemon e teste `docker run --rm ubuntu:24.04 curl -I https://github.com`. |
| `tini: ... /opt/t6/entrypoint.sh: no such file or directory` ou `\r: not found` | `entrypoint.sh`/scripts com CRLF (checkout ou edição no Windows sem normalizar) | Mantenha o `.gitattributes` (LF) e renormalize (`git add --renormalize .`); se o arquivo foi editado no Windows, converta para LF (`sed -i 's/\r$//' linux/src/entrypoint.sh` no WSL). |

Depois do build, confira o que ficou embutido:

```bash
docker run --rm --entrypoint sh t6-server:latest -c \
  'cat /opt/plutonium/REVISION; cat /opt/plutonium/WINE_VERSION; ls /opt/plutonium/storage/t6.dist; ls -l /opt/plutonium/plugins; sha256sum /opt/plutonium/plugins/t6-gsc-utils.dll'
```

O SHA256 esperado do plugin `v3.1.1` é
`3b1447de429e36f0d3acb289d3c85223a5851a84828daf6cdaf980d11c43f432`.

Não deve existir `plutonium-updater`, arquivos do BO2 (`*.ff`, `binkw32.dll`,
`localization*.txt`) nem chaves na imagem.

## 2. O container encerra logo no início (erro de preparação)

Erros de configuração/preparação aparecem como `[t6] erro de preparação: ...` e o
container sai com código `1` (o `restart: unless-stopped` pode reiniciar em loop;
veja `docker compose logs --tail=50 <serviço>`).

| Mensagem | Significado / ação |
|---|---|
| `T6_MODE deve ser t6mp ou t6zm` | Defina `T6_MODE` corretamente. |
| `LAN_MODE inválido` | Use `1/true/yes/on` ou `0/false/no/off`. |
| `modo online exige SERVER_KEY ou SERVER_KEY_FILE (ou use LAN_MODE=1)` | Com `LAN_MODE=0` (padrão) forneça exatamente uma chave. Para teste local use `LAN_MODE=1`. |
| `defina apenas SERVER_KEY ou SERVER_KEY_FILE (não ambos)` | Remova uma das duas variáveis. |
| `não foi possível ler SERVER_KEY_FILE: ...` | O arquivo não existe no container ou não é legível pelo usuário `t6` (uid 1000). Em Docker Secrets, verifique o nome do segredo e a montagem em `/run/secrets/<nome>` (o secret costuma ser `0444`). |
| `chave do servidor vazia/inválida` | Arquivo de chave vazio, ou com espaços/quebras internas ou caracteres de controle. |
| `CFG não encontrado em /config: <nome>` | O bind de `./instances/<inst>/config` não contém `<SERVER_CFG>` (padrão `server.cfg`), ou `SERVER_CFG` tem caminho/arquivo errado (apenas nome, sem `/`). |
| `CFG deve definir g_log ...` | O CFG principal precisa de `set g_log "<caminho relativo>"`. |
| `CFG deve usar g_logSync 2 ...` | Adicione `set g_logSync 2` (sem aspas no 2). |
| `CFG deve definir rcon_password não vazio` | Defina `set rcon_password "<senha>"` no CFG. |
| `g_log ...` (absoluto, `..`, caracteres inválidos, escape) | Use caminho relativo simples, ex.: `logs/t6mp.log`. Não use `C:\...`, `/data/...`, `..` ou caracteres `<>:"|?*`. |
| `FS_GAME inválido` | Use exatamente `mods/<nome>` com `[A-Za-z0-9._-]+` (sem barras extras, sem `\`). |
| `NET_PORT inválido` / `fora do intervalo` / `NET_PORT=3074 não é permitido` | Use inteiro entre `1024` e `65535`; `3074` é reservada ao socket Demonware. O Compose de exemplo define `NET_PORT` via `T6MP_NET_PORT`/`T6ZM_NET_PORT`. |
| Timeout inválido (`HEARTBEAT_TIMEOUT inválido`, `... fora do intervalo`) | Valor não numérico ou fora do intervalo. | `HEARTBEAT_TIMEOUT`, `STARTUP_TIMEOUT`, `MAP_LOAD_TIMEOUT`, `STOP_GRACE_PERIOD` aceitam número positivo até 3600 (ex.: `15` ou `12.5`). |
| `arquivos do jogo não encontrados/incompletos` | `/game` não montado ou sem `zone/all/*.ff` e `zone/english/*.ff` legíveis. Confira o bind `./game:/game:ro` e as permissões de leitura. |
| `baseline do storage não encontrado/incompleto` | Imagem inválida/corrompida; refaça o build. |
| `não foi possível criar diretório ... (uid=1000 gid=1000)` | `/data` (bind no host) não é gravável pelo uid/gid 1000. Rode `sudo chown -R 1000:1000 instances/<inst>/data` ou use named volume. |
| `diretório do log sem permissão de escrita` | O diretório pai do `g_log` em `/data` pertence a outro uid ou é somente leitura. Corrija a posse ou remova o diretório conflitante. |
| `diretório do log escapa de /data via symlink` | Um symlink dentro de `/data` aponta para fora de `/data` no caminho do log. Remova-o e deixe o entrypoint criar o diretório real. |
| `diretório de demos sem permissão de escrita` / `diretório de demos escapa de /data via symlink` | O bind `./demos/<id>:/data/demos` não existe, foi criado como `root`, está `:ro` ou escapa por symlink. Crie `demos/<id>` no ext4 do WSL, rode `sudo chown -R 1000:1000 demos` e use o bind gravável (o jogo precisa escrever as demos; não use `:ro`). |
| `WINEPREFIX ...` / `wineboot -i falhou` / `wineboot não encontrado` | `/run/t6` sem escrita para `t6`, prefixo corrompido ou Wine ausente. Recrie o container (o prefixo é efêmero) e verifique `wine --version` na imagem. |
| `wine não encontrado no PATH` / `wineserver não encontrado` | Imagem sem Wine instalado corretamente (veja build). |

> As mensagens de erro nunca incluem o valor de `SERVER_KEY`/`SERVER_KEY_FILE`
> nem a senha RCON. Ao reportar problemas, ainda assim evite colar CFGs com
> senhas reais.

## 3. Permissões e symlinks em `/data`

### Erros de permissão

O container roda como `t6` (uid/gid `1000`). Em bind mounts no host Linux (ou
no ext4 do WSL2), o dono no host deve ser `1000:1000`:

```bash
sudo chown -R 1000:1000 instances/mp-1/data instances/zm-1/data demos
```

Não use `chmod 777` como solução permanente. Para `/game`, `/config` e `/shared`
basta leitura para `1000` (normalmente `0755`/`0644`).

No host Windows, mantenha `instances/*/data` dentro do filesystem do WSL2
(`~/t6-server/linux/instances/...`). Bind mounts a partir de `C:\`/`/mnt/c` não
são suportados: além da lentidão, a criação de symlinks e as permissões podem
se comportar de forma diferente (ver `hosts-e-desempenho.md`).

Se preferir não gerenciar uid no host, use named volumes para `/data`:

```yaml
services:
  t6mp:
    volumes:
      - t6mp_data:/data
volumes:
  t6mp_data:
```

Named volumes novos são inicializados com a posse `t6:t6` do diretório da
imagem. Volumes antigos criados por outra imagem/usuário podem precisar de
`docker run --rm -v t6mp_data:/data alpine chown -R 1000:1000 /data`.

### Symlinks “pendurados” vistos do host

Dentro de `/data`, os arquivos do baseline (`plutonium/`, `raw/`, `zone/`,
`gamesettings/`, `recipes/`) e os recursos compartilhados (`shared/...`) são
symlinks para caminhos internos do container (`/opt/plutonium/storage/t6.dist/...`,
`/opt/t6/...`, `/shared/...`, `/config/...`). Vistos do host, eles parecem
quebrados (`ls -l` mostra destinos que não existem no host) — isso é esperado.

- **Não remova** esses symlinks manualmente; o entrypoint os recria quando
  faltam.
- Para sobrescrever um arquivo do baseline, crie um arquivo **real** no lugar
  (remova o symlink e copie/edite o conteúdo). O prepare nunca sobrescreve um
  arquivo real existente.
- `/data/.t6-runtime/active.cfg` é um symlink atômico para `/config/<SERVER_CFG>`
  recriado a cada início; não é necessário editá-lo.
- `/data/scripts/t6_watchdog_heartbeat.gsc` é sempre substituído pelo heartbeat
  da imagem (um arquivo existente nesse caminho é sobrescrito com aviso no log).

## 4. Watchdog: estados, timeouts e crashes

O estado corrente está em `/run/t6/status.json`:

```bash
docker exec t6mp cat /run/t6/status.json
```

Campos relevantes: `state`, `reason`, `updated_at`, `last_heartbeat`
(`at`, `age_seconds`, `sequence`), `map_changes`, `exit_code`, `log_path`,
`timeouts`.

| Estado / `reason` | O que significa | Diagnóstico / ação |
|---|---|---|
| `STARTING` (`starting`) | Aguardando o primeiro heartbeat (limite `STARTUP_TIMEOUT`, padrão 120 s). | Normal nos primeiros segundos. Se persistir, veja se o `g_log` está sendo criado (`log_path` no status) e as mensagens do supervisor (`docker compose logs`); o console do Wine/Plutonium é descartado. `wineboot -i` inicial pode levar ~6 s adicionais. |
| `HEALTHY` (`heartbeat`) | Heartbeat GSC recebido dentro de `HEARTBEAT_TIMEOUT`. | Normal. `last_heartbeat.sequence` reinicia em 1 a cada mapa e avança a cada ~2 s. |
| `LOADING_MAP` (`map_change`) | `ShutdownGame:`/`InitGame:` detectado; aguardando o próximo heartbeat (limite `MAP_LOAD_TIMEOUT`, padrão 60 s). | Normal durante troca de mapa. Persistir além do limite gera `map_load_timeout`. |
| `UNHEALTHY` / `startup_timeout` | Nenhum heartbeat dentro de `STARTUP_TIMEOUT`. | Verifique se o jogo realmente iniciou: mensagens do supervisor em `docker compose logs t6mp`, existência e crescimento de `log_path`, arquivos/CFG inválidos (ex.: arquivo do jogo ausente, `fs_game` inválido). Aumente `STARTUP_TIMEOUT` só se o armazenamento for comprovadamente lento. |
| `UNHEALTHY` / `heartbeat_timeout` | Heartbeat parou por mais de `HEARTBEAT_TIMEOUT` (processo vivo, mas GSC/log parado). | Veja as últimas linhas do game log no host: se parou de crescer, o jogo travou (ou o log foi truncado/rotacionado de forma não suportada). Verifique rotação (`copytruncate`), espaço em disco e CPU. |
| `UNHEALTHY` / `map_load_timeout` | O mapa não terminou de carregar em `MAP_LOAD_TIMEOUT`. | Verifique `.ff` do mapa em `/game`, desempenho do disco (use disco Linux local, ext4/xfs; evite NFS/SMB) e erros no game log. Aumente `MAP_LOAD_TIMEOUT` se necessário. |
| `UNHEALTHY` / `process_exit` | O processo Wine/Plutonium terminou sozinho (`exit_code` no status; ex.: `-9` para SIGKILL, `139` para segfault). | Crash do jogo ou `SIGKILL` externo/OOM. Verifique `docker inspect` (`OOMKilled`), memória do host/VM e o game log; o console do Wine/Plutonium é descartado. |
| `UNHEALTHY` / `spawn_error` (`exit_code=127`) | Falha ao executar `wine`/bootstrapper. | Wine ausente/corrompido ou prefixo com problema; recrie o container. |
| `STOPPING` (`signal`) | `SIGTERM`/`SIGINT` recebido; encerramento gracioso em andamento. | Normal em `docker stop`/`compose down`. |

Comportamento do supervisor em falha: publica `UNHEALTHY`, encerra o jogo
(RCON `quit` → `SIGTERM`/`SIGKILL` → `wineserver -k`) e sai com código `1`; o
Docker reinicia com `restart: unless-stopped`. Em `SIGTERM`/`SIGINT`, publica
`STOPPING`, tenta RCON `quit` (até `STOP_GRACE_PERIOD`), faz fallback e sai com
código `0`, sem reinício.

### Heartbeats antigos e rotação do log

- Ao iniciar, o watchdog abre um game log existente no **fim** (EOF): linhas de
  execuções anteriores não contam. Se o arquivo ainda não existe, ele passa a
  ler desde o início quando criado.
- Heartbeats com `mtime` anterior ao início são ignorados até o EOF.
- Truncamento (`copytruncate`) e troca de inode são detectados e a leitura
  recomeça do início.
- **Rotação por rename/unlink não funciona:** o jogo mantém o descritor aberto em
  append e continua gravando no arquivo renomeado/removido. O caminho `g_log` não
  é recriado e o watchdog (e o IW4M-Admin) param de ver atualizações. Use
  `copytruncate`; se o log sumir, reinicie o container (o watchdog cria o
  diretório, mas o jogo só recria o arquivo no próximo início).

## 5. Healthcheck

O `HEALTHCHECK` executa `python3 /opt/t6/healthcheck.py --status-file
/run/t6/status.json` e imprime uma linha de diagnóstico (stdout em sucesso,
stderr em falha):

```bash
docker inspect --format '{{json .State.Health}}' t6mp | python3 -m json.tool
docker exec t6mp python3 /opt/t6/healthcheck.py
```

| Mensagem | Causa / ação |
|---|---|
| `status ausente` / `status inacessível` | Supervisor ainda não publicou (boot muito inicial) ou morreu antes; verifique `docker compose logs` e se o processo está rodando. |
| `status desatualizado: idade Ns > 15.0s` | O supervisor não renova o `status.json` há mais de 15 s: processo travado, congelado ou morto. O Docker **não** reinicia por `unhealthy`; reinicie o container (`docker compose restart <serviço>`) ou investigue. |
| `status inválido: ...` (JSON/schema/campo) | Arquivo corrompido ou de versão incompatível; remova `/run/t6/status.json` ou recrie o container. `last_heartbeat` ausente em `HEALTHY`/`LOADING_MAP` indica inconsistência do supervisor. |
| `state=UNHEALTHY reason=...` | O watchdog detectou falha; veja a seção 4. O container deve ser encerrado e reiniciado pelo `unless-stopped`. |
| `state=STOPPING ...` | Container em desligamento; o healthcheck falha durante a parada, o que é esperado. |
| `unhealthy` intermitente com o jogo funcionando | Verifique se o próprio container está sob carga extrema (CPU/memória) atrasando o loop do supervisor (que dorme ~0,25 s e publica a cada ~1 s). |

O `--start-period=60s` do Dockerfile evita marcar `unhealthy` durante o boot
normal; após isso, `--interval=30s --retries=3 --timeout=5s`. Para o Docker
reiniciar automaticamente **apenas** por falha do processo, o supervisor precisa
sair com código diferente de zero — é o que ocorre em `UNHEALTHY`. Para
monitorar o healthcheck fora do Docker sem reiniciar, use orquestração externa
(ou um `cron`/systemd que consulte `docker inspect`).

## 6. RCON e encerramento

| Sintoma | Causa provável | Ação |
|---|---|---|
| `aviso: falha ao enviar RCON quit (UDP indisponível)` e depois `SIGTERM`/`SIGKILL` | Jogo ainda não escutava RCON, `rcon_password` divergente no `runtime.json`, whitelist bloqueando `127.0.0.1`, ou processo travado. | O fallback encerra à força; para o `quit` funcionar, mantenha `rconWhitelistAdd "127.0.0.1"` (com `rcon_localhost_bypass 0`) ou `rcon_localhost_bypass 1`, e a senha correta no CFG. |
| `docker stop` cai em `forçado` mesmo com o jogo saudável | RCON de `127.0.0.1` enviado havia menos que `rcon_rate_limit` (padrão 500 ms, por IP, inclusive no loopback com `rcon_localhost_bypass 0`) ou perda de UDP; o supervisor reenvia `quit` a cada 0,5 s até `STOP_GRACE_PERIOD`, então o caso normal encerra em ~1 s. | Se persistir até o fim do período de graça, o jogo não está processando RCON (travado, ainda carregando ou `rcon_rate_limit` maior que o período de graça). Verifique os logs e o `status.json`; não é necessário desativar o rate-limit no CFG. |
| Cliente RCON externo em timeout | IP de origem fora da whitelist, porta errada, senha diferente ou dois comandos do mesmo IP dentro de `rcon_rate_limit` (padrão 500 ms). | Veja `Rcon from <ip>:` no console do jogo (`/data/main/console_mp.log` ou `console_zm.log`; com `FS_GAME`, `/data/mods/<nome>/`); adicione o IP em `rconWhitelistAdd`; use a porta publicada correta; confira `rcon_password` e espaie comandos do mesmo cliente. `rcon_rate_limit` aceita 0–10000 ms (`0` desativa; não recomendado). |
| `docker stop` demora e depois mata | `stop_grace_period` menor que o tempo de encerramento, ou RCON sem resposta e fallback em andamento. | Use `stop_grace_period: 30s` com `STOP_GRACE_PERIOD=15` (padrão). |
| Processos Wine remanescentes após parar | Supervisor foi morto com `SIGKILL` externo antes de limpar. | O `wineserver -k` do fallback limpa no fluxo normal; se o container foi `kill -9`, processos do container morrem com ele (namespace de PID), mas rode `docker top <container>`/`ps` para conferir. |

Teste manual de RCON de dentro do container (sem expor a senha no histórico do
host, use `docker exec -it`):

```bash
docker exec -it t6mp python3 - <<'PY'
import socket
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.settimeout(3)
s.sendto(b"\xff\xff\xff\xffrcon SENHA_AQUI status\x00", ("127.0.0.1", 4976))
try:
    print(s.recvfrom(65535)[0].decode("latin1"))
except TimeoutError:
    print("sem resposta (senha/whitelist/porta)")
PY
```

## 7. Rede e portas

- A porta do jogo/RCON é `NET_PORT/udp` (padrão `4976`; inteiro `1024`–`65535`,
  exceto `3074`, reservada ao socket Demonware). O jogo também usa `3074/udp`
  internamente.
- A porta externa deve ser igual à interna (`NET_PORT:NET_PORT/udp`), pois em
  modo online o master do Plutonium anuncia `net_port`, não a porta publicada no
  host. O Compose de exemplo usa a mesma variável dos dois lados:
  - MP: `NET_PORT: "${T6MP_NET_PORT:-4976}"` e
    `ports: ["${T6MP_NET_PORT:-4976}:${T6MP_NET_PORT:-4976}/udp", "3074:3074/udp"]`;
  - ZM: `NET_PORT: "${T6ZM_NET_PORT:-4977}"` e
    `ports: ["${T6ZM_NET_PORT:-4977}:${T6ZM_NET_PORT:-4977}/udp", "3075:3074/udp"]`.
- Para trocar a porta, defina `T6MP_NET_PORT`/`T6ZM_NET_PORT` no ambiente ou em
  `.env` ao lado do `docker-compose.yml`; não edite apenas um dos lados do
  mapeamento.
- Verifique se as portas estão publicadas e escutando:

  ```bash
  docker compose ps
  docker port t6mp
  ss -lunp | grep -E ':(4976|4977|3074|3075)\b'
  ```

- **Conflito de portas no host:** `Bind for 0.0.0.0:4976 failed: port is already
  allocated` — outra instância/serviço usa a porta. Escolha outra porta 1:1 via
  `NET_PORT` (ex.: `T6MP_NET_PORT=4980`, que ajusta `NET_PORT` e os dois lados
  de `ports`) e faça o port forwarding da mesma porta, ou pare o serviço que
  ocupa a porta.
- **`network_mode: host`:** não suportado no padrão (duas instâncias colidem em
  `3074/udp`; com o mesmo `NET_PORT`, também na porta do jogo). Use o mapeamento
  de portas do Compose.
- **Lan (`-lan`) vs online:** em `LAN_MODE=1` o servidor não anuncia no master
  server (esperado); jogadores na LAN conectam pelo IP do host e porta publicada.
  Para online, `LAN_MODE=0` com chave válida e `NET_PORT:NET_PORT/udp` (1:1), com
  `NET_PORT` igual ao anunciado. A listagem online foi validada em B2; o master
  anuncia a porta interna (`net_port`), não a publicada — remapear
  (`4977:4976/udp` com `NET_PORT=4976`) só serve em LAN.
- **Servidor aparece na lista do Plutonium com a porta 4976, mas ninguém
  conecta:** o host publicou a porta remapeada (ex.: `4977:4976/udp` com
  `NET_PORT=4976`) ou está atrás de NAT/CGNAT sem encaminhamento da porta
  anunciada (`NET_PORT/udp`, padrão `4976`). Em online, publique
  `NET_PORT:NET_PORT/udp` e faça port forwarding dessa mesma porta no roteador
  (ou use um IP público). Sem IP público, a listagem por heartbeat funciona, mas
  conexões de jogadores e pings do master não chegam.
- **Nome ou categoria diferente do esperado na lista:** o nome exibido e a
  categoria (`t6mp`/`t6zm`) vêm da chave registrada em
  `platform.plutonium.pw`, não de `sv_hostname`. O `sv_hostname` do CFG é
  definido no início, mas o Plutonium o substitui ao obter os dados da chave, e
  o server browser confia nos dados do Plutonium, não no que o servidor informa.
  Uma chave `t6zm` pode rodar `t6mp`, mas aparece na lista de Zombies.
- **Segunda instância online:** use `NET_PORT` distinto em cada instância (ex.:
  MP `T6MP_NET_PORT=4976`, ZM `T6ZM_NET_PORT=4977`), cada uma com mapeamento
  1:1 e port forwarding da respectiva porta. O Compose de exemplo já usa esse
  padrão. As duas instâncias não podem compartilhar a mesma `NET_PORT`/porta do
  host.
- **Host Windows (WSL2/Docker Desktop):** o caminho suportado é WSL2 com
  containers Linux — Docker Desktop com backend WSL 2 + WSL Integration ou
  Docker Engine/Compose dentro do WSL2 — e projeto, jogo e dados no ext4 do
  WSL2 (`~/t6-server`). Containers Windows, imagem nativa Windows e bind mounts
  de `/game`/`/data` a partir de `C:\`/`/mnt/c` não são suportados; ver
  [`hosts-e-desempenho.md`](hosts-e-desempenho.md) e o
  [guia de início](../../README.md#começando-com-host-windows-wsl2).
- **Host Windows: `Mount denied: ... is inside the WSL distro`:** o Docker
  Desktop está usando o engine Docker VMM, que só permite bind mount de discos
  do Windows. Use o backend WSL 2 (**Use WSL 2 based engine**) + WSL
  Integration, ou instale Docker Engine + Compose dentro do WSL2.
- **Host Windows: lentidão/timeouts ou `não foi possível criar symlink` em
  `/data`:** o projeto, `game/` ou `instances/` estão em `/mnt/c` (filesystem
  compartilhado 9p/virtiofs). Copie tudo para `~/t6-server` no ext4 do WSL2 e
  rode o Compose de lá; não use bind mount de `C:\` para `/game` ou `/data`.
- **Host Windows: ninguém conecta pela LAN/internet (UDP):** crie a regra de
  entrada no Windows Defender Firewall para as portas UDP (`4976,4977,3074,3075`)
  e, em modo online, faça port forwarding de `NET_PORT/udp` no roteador. Com
  Docker Engine dentro do WSL2 (sem Docker Desktop), ative
  `networkingMode=mirrored` no `.wslconfig` (Windows 11) ou use Docker Desktop
  para publicar as portas no host. Evite `network_mode: host`.
- **Host Windows: RCON pela porta publicada sem resposta:** o IP de origem visto
  pelo container depende da rede/NAT do Docker Desktop/WSL2. Veja a linha
  `Rcon from <IP>:` no console do jogo (`/data/main/console_mp.log` ou
  `console_zm.log`) e adicione esse IP com `rconWhitelistAdd "<IP>"` (sem `set`)
  no CFG; confirme a senha RCON e o mapeamento 1:1 (`NET_PORT:NET_PORT/udp`).

## 8. Logs e espaço em disco

- **Game log:** `/data/main/logs/<arquivo>.log` ou, com `FS_GAME`, em
  `/data/mods/<nome>/logs/<arquivo>.log`. O caminho exato aparece em
  `log_path` no `status.json` e nas linhas `[t6-prepare] pronto:`/`[t6-supervisor]
  servidor iniciado` do log do container.
- **Logs do Docker:** stdout/stderr do entrypoint, prepare e supervisor. O
  stdout/stderr do Wine/Plutonium é descartado pelo supervisor para não
  inundar os logs do Docker. Ainda assim, limite no daemon ou no serviço
  (`logging.options.max-size` e `max-file`). Não confunda com o game log.
- **Disco:** cada container usa ~1,7 GB em `/run/t6` (prefixo Wine efêmero) mais
  o tamanho da imagem; `/data` guarda logs, `players/`, mods etc. As demos ficam
  no bind externo `demos/<id>` (veja `du -sh instances/*/data demos/*`). Se
  `/data` encher, o jogo pode falhar ao gravar logs/heartbeat e o watchdog
  marcar `heartbeat_timeout`; se `demos/` encher, confira `docker logs
  t6-demos-prune` e rode `python3 scripts/prune_demos.py --root demos --days 14
  --dry-run --verbose`.
- **Limpeza de demos:** o serviço `demos-prune` remove `.demo`/`.data`/`.json`
  quando o mtime mais novo do conjunto tem mais de `DEMO_RETENTION_DAYS` (14 por
  padrão), a cada `DEMO_PRUNE_INTERVAL_SECONDS` (24 h por padrão). Um arquivo
  pode ficar mais tempo se outro membro do mesmo conjunto (ex.: `.json`) tiver
  sido atualizado recentemente.
- **Rotação do game log:** use `copytruncate` (ver README e
  `docs/iw4madmin.md`).

Para inspecionar o game log com códigos ANSI, remova-os antes de comparar:

```bash
sed -r 's/\x1b\[[0-9;]*[A-Za-z]//g' instances/mp-1/data/main/logs/t6mp.log | tail -50
grep -a -E 'T6_WATCHDOG_HEARTBEAT|ShutdownGame:|InitGame:' \
  instances/mp-1/data/main/logs/t6mp.log | tail -20
grep -a 'Rcon from' instances/mp-1/data/main/console_mp.log | tail -10
```

## 9. Loop de reinício

Com `restart: unless-stopped`, falhas em sequência reiniciam o container
indefinidamente. Para diagnosticar sem brigar com o restart:

```bash
docker compose logs --tail=100 t6mp
docker inspect --format '{{.RestartCount}} {{.State.ExitCode}} {{.State.OOMKilled}}' t6mp
docker compose stop t6mp
# corrija CFG/permissões/portas e suba de novo:
docker compose up -d t6mp
```

Causas comuns de loop: erro de preflight (seção 2), permissão em `/data`,
timeout por armazenamento lento, `g_log` rotacionado por rename, chave inválida
(online) ou porta conflitante.

## 10. Atualização e rollback

- Atualizar Plutonium: rebuild sem cache (ou com `PLUTONIUM_CACHE_BUST`) e
  `docker compose up -d --force-recreate`; `/data` é preservado.
- Rollback: troque `image:` para a tag anterior e recrie. Se a versão antiga for
  incompatível com symlinks já criados em `/data`, remova apenas os symlinks
  (nunca arquivos reais do usuário) — o prepare recria o baseline correto.
- Se um `g_log` novo/antigo divergir após atualização, ajuste o CFG e recrie a
  instância.

## 11. Plugin t6-gsc-utils

- **Confirmação:** o supervisor descarta o console do Plutonium, então
  `loaded plugin` não aparece no `docker logs`. Verifique a DLL na imagem:

  ```bash
  docker run --rm --entrypoint sh t6-server:latest -c \
    'ls -l /opt/plutonium/plugins; sha256sum /opt/plutonium/plugins/t6-gsc-utils.dll'
  ```

  O arquivo deve existir em `/opt/plutonium/plugins/t6-gsc-utils.dll` com o
  SHA256 `3b1447de429e36f0d3acb289d3c85223a5851a84828daf6cdaf980d11c43f432`.
  Caso contrário, refaça o build (o plugin é baixado e verificado no estágio
  `plutonium`).
- **Script GSC falha ao usar funções do plugin:** confirme que o script está em
  `/data/scripts`, `/shared/scripts` ou no mod (`FS_GAME`) e que o plugin foi
  carregado no log. O caminho é fixo na imagem; não copie a DLL para `/data`.
- **Flags opcionais:** `-experimental-utils` e `-debug-utils` não são
  habilitadas pela imagem; se um script depender delas, será necessário ajustar
  o supervisor/Dockerfile (mudança de escopo, não configurável por env).
- **Atualização do plugin:** altere `T6_GSC_UTILS_VERSION` e
  `T6_GSC_UTILS_SHA256` no `Dockerfile` e faça rebuild; a DLL é somente leitura
  na imagem.
