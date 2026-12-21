# PLAN — t6-server (vertente Linux AMD64 em Docker)

> **Escopo deste plano:** imagem **Linux** (`linux/`), executável em host Linux
> AMD64 e em host Windows via WSL2 com containers Linux. Visão geral e guias de
> início em `../README.md`; hosts suportados e armazenamento em
> `docs/hosts-e-desempenho.md`. Caminhos e comandos neste arquivo assumem `linux/`
> como diretório atual.
>
> **Fonte de verdade desta vertente.** Este arquivo deve permitir que qualquer agente
> continue o desenvolvimento sem acesso ao histórico da conversa.
>
> **Status geral:** Etapas 1–6 concluídas para todo o escopo executável neste
> ambiente (implementação, testes unitários, integração nativa com Wine/arquivos
> reais, build/smoke Docker e documentação). **B1 concluído** em 2026-12-20
> (imagem construída e smoke Docker completo com MP+ZM simultâneos). A imagem
> final (`t6-server:latest`, 2,86 GB) inclui o plugin `t6-gsc-utils` v3.1.1 em
> `/opt/plutonium/plugins/t6-gsc-utils.dll`, carregado automaticamente em MP e
> ZM. **B2 parcialmente validado** em 2026-12-20: com `LAN_MODE=0` e chave real,
> o servidor aparece na lista pública do Plutonium com o IP público de saída e a
> porta `4976` (`net_port`) para MP e ZM; o master ignora a porta publicada
> remapeada, então o modo online exige mapeamento 1:1 (`NET_PORT:NET_PORT/udp`).
> `NET_PORT` foi implementado como variável operacional (padrão `4976`; faixa
> 1024–65535, exceto `3074`) e o Compose de exemplo usa a mesma variável nos dois
> lados do mapeamento (MP `4976`, ZM `4977`), permitindo várias instâncias
> online no mesmo IP.
> Conectividade externa/RCON externo não foram testados porque o host está atrás
> de CGNAT (sem IP público). **B3 concluído** em 2026-12-20 com IW4M-Admin
> `2026.11.23.2` real em ambiente descartável (admin nativo no host + containers
> `t6mp`/`t6zm` na rede `172.28.0.0/24` com gateway `172.28.0.1`): leitura dos
> logs por `ManualLogPath`, RCON pela porta publicada, parser T6, heartbeat sem
> ruído, comandos pelo console do webfront, login Owner, restart com log
> existente, `copytruncate` e servidores `HEALTHY` com o admin parado. O admin,
> o banco e o ambiente de teste foram descartados. Permanecem abertos apenas a
> conexão externa de B2 (jogadores/RCON externos, sem IP público) e a validação
> com cliente de jogo real (o B3 usou linhas de log simuladas para eventos de
> jogador; ver 19.4/19.5). **Hosts suportados:** host Linux AMD64 (Docker
> Engine) e host Windows via WSL2 com containers Linux (Docker Desktop backend
> WSL 2 ou Docker Engine dentro do WSL2), mantendo projeto, jogo e dados no
> ext4 do WSL2. Containers Windows, imagem nativa Windows e bind mounts de
> `C:\`/`/mnt/c` estão fora do escopo; a vertente Windows Pro foi abandonada
> em 2026-12-21 (ver 19.4).
> **Última atualização:** 2026-12-21
> **Próxima ação:** validação de conexão externa de B2 quando houver IP público;
> validação com cliente de jogo real (LAN); validação prática do guia de host
> Windows (WSL2) em máquina Windows e itens opcionais não bloqueantes
> (cache-bust/benchmark).

---

## 1. Objetivo

Criar uma única imagem Docker Linux AMD64 capaz de executar servidores dedicados de
Call of Duty: Black Ops II via **Plutonium T6**, nos modos **Multiplayer (`t6mp`)** e
**Zombies (`t6zm`)**, selecionados por configuração.

Cada servidor roda em seu próprio contêiner, usando a mesma imagem, com configurações,
credenciais, scripts e dados persistentes independentes. Os arquivos originais do BO2
são compartilhados entre instâncias por volume somente leitura, sem duplicação e sem
incorporação à imagem.

**Hosts suportados:** host Linux AMD64 (Docker Engine + Compose v2) e host
Windows via WSL2 com containers Linux (Docker Desktop backend WSL 2 + WSL
Integration ou Docker Engine/Compose dentro do WSL2), mantendo projeto, jogo,
`game/`, `instances/` e `shared/` no filesystem Linux (ext4) do WSL2, fora de
`C:\`/`/mnt/c`. O filesystem local oferece o desempenho necessário para carregar
os `.ff` e manter o Wine. Containers Windows, imagem nativa Windows e Wine no
host não são suportados; a vertente Windows Pro foi abandonada em 2026-12-21
(imagens Server Core pesadas demais — ver 19.4).

## 2. Requisitos gerais

- Facilidade de deployment, padronização, desempenho, isolamento entre instâncias,
  manutenção e recuperação automática de falhas.
- Uma única imagem para MP e ZM.
- Wine headless, sem ambiente gráfico/VNC; Xvfb apenas se comprovadamente necessário.
- Ubuntu LTS como base inicial, suporte a i386 e WineHQ Stable.
- Dockerfile multi-stage.
- Plutonium adquirido no build via `plutonium-updater-rs`; nenhuma atualização em runtime.
- Plugin essencial `t6-gsc-utils` fixado em release verificável e incluído na
  imagem em `plugins/` (carregado automaticamente pelo Plutonium).
- Arquivos originais do jogo externos à imagem, montados `:ro`.
- CFGs externos, montados `:ro`, sem sistema de templates.
- Supervisor/watchdog em Python stdlib.
- `tini` como PID 1.
- Heartbeat GSC fornecido pela imagem.
- Watchdog baseado em atividade GSC e estado do processo, sem depender de RCON.
- Healthcheck consulta exclusivamente o estado publicado pelo watchdog.
- Recuperação via restart policy do Docker.
- IW4M-Admin externo e compartilhado.
- Usuário não privilegiado.
- Sem Docker Socket, Kubernetes, Redis, bancos ou monitoramento externo.

## 3. Decisões arquiteturais consolidadas

- Imagem única Linux AMD64 para `t6mp` e `t6zm`, executável em host Linux
  AMD64 (Docker Engine) e em host Windows via WSL2 com containers Linux
  (Docker Desktop backend WSL 2 ou Docker Engine no WSL2), com armazenamento no
  ext4 do WSL2.
- Vertente Windows Pro com containers Windows abandonada em 2026-12-21
  (imagens Server Core pesadas demais); sem imagem nativa Windows e sem Wine no
  host.
- Wine headless; Xvfb somente após validação.
- Ubuntu LTS + i386 + WineHQ Stable.
- Multi-stage build.
- Plutonium baixado no build com `plutonium-updater-rs`; updater não vai para a imagem final.
- Plugin `t6-gsc-utils` v3.1.1 (`alicealys/t6-gsc-utils`) baixado no build com
  SHA256 fixado para `/opt/plutonium/plugins/t6-gsc-utils.dll` (somente leitura);
  carregado automaticamente pelo bootstrapper (CWD `/opt/plutonium`); flags
  opcionais `-experimental-utils`/`-debug-utils` não habilitadas.
- Jogo fora da imagem, volume compartilhado `:ro`.
- Configurações externas `:ro`; envs apenas operacionais; sem templating de CFG.
- Supervisor + watchdog em Python stdlib.
- `tini` como PID 1.
- Heartbeat via GSC `LogPrint` no próprio game log.
- Watchdog sem RCON.
- Healthcheck lendo `/run/t6/status.json`.
- Restart policy Docker (`unless-stopped`).
- IW4M-Admin externo, com `ManualLogPath`.
- Usuário não-root (uid/gid 1000, usuário `t6`).
- `storage/t6.dist` (baseline somente leitura de Plutonium + T6ServerConfigs) e
  `storage/t6 -> /data` na imagem; symlink farm de baseline em `/data`.
- Porta `NET_PORT` configurável (padrão `4976`; 1024–65535, exceto `3074`) em
  `+set net_port`, no RCON do supervisor, no `status.json` e no mapeamento;
  B2 (2026-12-20) confirmou que o master anuncia `net_port` (porta interna),
  então o modo online exige mapeamento 1:1 (`NET_PORT:NET_PORT/udp`); o Compose
  de exemplo usa `T6MP_NET_PORT`/`T6ZM_NET_PORT` (padrões `4976`/`4977`) nos dois
  lados do mapeamento (ver 8 e 19.4).

Mudanças arquiteturais exigem investigação e registro neste arquivo.

## 4. Estrutura do repositório

```text
t6-server/
├── README.md
├── .gitattributes
├── .gitignore
└── linux/
    ├── Dockerfile
    ├── docker-compose.example.yml
    ├── .dockerignore
    ├── README.md
    ├── PLAN.md
    ├── src/
    │   ├── entrypoint.sh
    │   ├── t6-supervisor/
    │   │   ├── __main__.py
    │   │   ├── config.py
    │   │   ├── prepare.py
    │   │   ├── supervisor.py
    │   │   ├── watchdog.py
    │   │   └── status.py
    │   ├── heartbeat.gsc
    │   └── healthcheck.py
    ├── config-examples/
    │   ├── t6mp.cfg
    │   └── t6zm.cfg
    ├── tests/
    │   ├── unit/
    │   └── integration/
    └── docs/
        ├── hosts-e-desempenho.md
        ├── iw4madmin.md
        └── troubleshooting.md
```

`linux/` é o contexto de build e o diretório de trabalho autocontido (Dockerfile,
fontes, testes, exemplos e docs). A raiz guarda a visão geral/guias de início e
arquivos comuns (`.gitignore` e `.gitattributes`). A vertente Windows Pro
(`windows/`) foi removida em 2026-12-21 após a decisão de abandoná-la (ver 19.4).

Ajustes exigem justificativa técnica registrada. Código modular, legível, sem
abstrações desnecessárias. `config.py` (validação de env + parser de CFG) e
`prepare.py` (preparação idempotente de `/data`, links, prefixo Wine e
`runtime.json`) foram separados de `supervisor.py`/`__main__.py` para permitir
testes unitários e integração nativa sem Docker, mantendo cada módulo com uma
responsabilidade.

## 5. Build e atualização do Plutonium

### Estágio de download

- Baixar versão fixada e verificável do `plutonium-updater-rs` Linux AMD64
  (`v0.4.5`, SHA256 `7c956d404c0628f7cbaadad476a9f20c8237efc0dde48ec2487456d8ca6e9cf4`).
- Executar o updater para baixar a revisão atual do Plutonium em `/opt/plutonium`,
  excluindo por prefixo `storage/t4`, `storage/t5`, `storage/iw5`, `games/t4*`,
  `games/t5*`, `games/iw5*` (validado: 52 arquivos, 66 MB, revisão 5369).
- Remover do estágio de build `bin/plutonium-launcher-win32.exe` e
  `bin/VibeCheck.exe` (launcher/cliente; o servidor dedicado usa apenas o
  bootstrapper) e aplicar `chmod -R a-w /opt/plutonium` **antes** do `COPY` para
  o runtime. Resultado sem plugin: `/opt/plutonium` com 96 arquivos (~52,6 MB) e
  sem a camada duplicada de copy-up (~70 MB) no runtime.
- Baixar o plugin essencial `t6-gsc-utils` da release `v3.1.1`
  (`https://github.com/alicealys/t6-gsc-utils/releases/download/v3.1.1/t6-gsc-utils.dll`,
  8.859.136 bytes, SHA256
  `3b1447de429e36f0d3acb289d3c85223a5851a84828daf6cdaf980d11c43f432`) para
  `/opt/plutonium/plugins/t6-gsc-utils.dll`, com `sha256sum -c` e `test -s`
  antes do `chmod -R a-w`. O bootstrapper roda com CWD `/opt/plutonium` e
  carrega `plugins/*.dll` automaticamente (log:
  `loaded plugin "t6-gsc-utils" (t6-gsc-utils.dll)!`); o plugin **não** é
  copiado para `/data`. Resultado final: `/opt/plutonium` com 97 arquivos
  (61.477.674 bytes, ~61,5 MB; diretório `plugins/` `0555`, DLL `0444`) e imagem
  final de 2,86 GB.
- Validar resultado e existência dos binários necessários (`bin/plutonium-bootstrapper-win32.exe`,
  `games/t6mp.exe`, `games/t6zm.exe`, `storage/t6`).
- Preservar `cdn_info.json` e gravar a revisão em `/opt/plutonium/REVISION` para
  rastreabilidade; permitir tag por revisão e `ARG PLUTONIUM_CACHE_BUST`/`--no-cache`.
- Baixar T6ServerConfigs no commit fixado
  `6d3b313acab5b5e21d61277bd1d2f3b234dc4918`
  (SHA256 `fbdfe587c85d6820c36d982f52ecb96e24944d6062aa0d5b57b5b38bf5d82061`) e
  extrair para o baseline somente `gamesettings/*.cfg` (30 arquivos, sem a pasta
  `gamesettings_defaults (REFERENCE ONLY)`) e `recipes/mp/*.dsr` (14 arquivos).
  Motivo: sem `gamesettings`, `execgts tdm.cfg` falha (`couldn't exec tdm.cfg`) e
  os ajustes de gametype não são aplicados; o usuário solicitou explicitamente
  extrair `recipes` e `gamesettings` do T6ServerConfigs para os servidores.
- Mover o storage T6 do updater para `/opt/plutonium/storage/t6.dist`, mesclar o
  conteúdo do T6ServerConfigs nesse diretório (baseline total: 70 arquivos) e
  criar `/opt/plutonium/storage/t6 -> /data` (symlink validado).
- O updater e os tarballs **não** entram na imagem final.

### Estágio de runtime

- Ubuntu 24.04 LTS + arquitetura i386 + WineHQ Stable (`winehq-stable`).
- Instalar Python 3 e `tini`; sem Xvfb (validado E2).
- Preparar baseline somente leitura em `/opt/plutonium/storage/t6.dist` (`chmod -R a-w`).
- Criar usuário não privilegiado `t6` (uid/gid 1000), `/run/t6` (0700) e `/data`
  (t6:t6) para volumes nomeados. A base Ubuntu 24.04 já possui usuário/grupo
  `ubuntu` com uid/gid 1000; o Dockerfile remove o usuário/grupo 1000 existentes
  antes de criar `t6` (correção necessária no primeiro build B1).
- Copiar Plutonium do estágio anterior (`/opt/plutonium`), entrypoint, supervisor,
  watchdog, healthcheck e GSC (`/opt/t6`).
- Expor `4976/udp`, declarar `HEALTHCHECK` (lê somente `/run/t6/status.json`) e
  `ENTRYPOINT ["/usr/bin/tini", "--", "/opt/t6/entrypoint.sh"]`.

A imagem é um snapshot da versão mais recente no momento do build. Atualização =
rebuild + recriação dos containers, preservando volumes.

- Documentar invalidação de cache (`--no-cache` ou `ARG PLUTONIUM_CACHE_BUST`).
- Registrar revisão instalada (`cdn_info.json`/`REVISION`) e permitir tag por revisão.
- Manter imagens anteriores para rollback quando compatíveis.
- Nenhuma atualização em start/runtime/restart.

## 6. Volumes e armazenamento

| Diretório | Finalidade |
|---|---|
| `/game` | Arquivos originais do BO2, compartilhados, `:ro` |
| `/config` | Configurações individuais, `:ro` |
| `/data` | Storage persistente gravável da instância |
| `/shared` | Recursos compartilhados opcionais, `:ro` |
| `/opt/plutonium` | Binários do Plutonium + baseline `storage/t6.dist` (imagem, somente leitura em runtime) |
| `/opt/t6` | Entrypoint, supervisor, watchdog, healthcheck e heartbeat GSC (imagem) |
| `/run/t6` | Estado temporário (`status.json`, `runtime.json`, `wineprefix`) |

- `/opt/plutonium/storage/t6` é symlink para `/data` criado na imagem.
- `/data` recebe symlinks para os arquivos faltantes de `t6.dist`
  (`plutonium/`, `raw/`, `zone/`, `gamesettings/`, `recipes/`); arquivos do usuário
  nunca são sobrescritos.
- Symlinks em `/data` apontam para caminhos internos do container (`/opt/...`,
  `/shared/...`, `/config/...`) e aparecem “pendurados” quando vistos do host.

Exemplo de host:

```text
t6-servers/
├── compose.yaml
├── game/
├── shared/
│   ├── scripts/
│   ├── mods/
│   └── gamesettings/
└── instances/
    ├── mp-1/
    │   ├── config/server.cfg
    │   └── data/{logs,scripts,players,stats,demos,mods,gamesettings}
    └── zm-1/
        ├── config/server.cfg
        └── data/...
```

- Suportar bind mounts e named volumes.
- Usuário não manipula prefixo Wine nem caminhos internos.
- Entrypoint prepara links/caminhos esperados pelo Plutonium.
- Prefixo Wine e dados graváveis isolados por instância.
- Dados persistentes nunca sobrescrevem/mascaram binários atualizados.
- Preparação idempotente; nunca sobrescreve arquivos personalizados do usuário.

## 7. Configuração das instâncias

Env vars apenas operacionais:

- `T6_MODE`: `t6mp` ou `t6zm` (obrigatório).
- `SERVER_CFG`: nome do CFG em `/config`, padrão `server.cfg`.
- `SERVER_KEY`: chave individual do servidor (modo online).
- `SERVER_KEY_FILE`: alternativa via Docker Secrets (mutuamente exclusiva com `SERVER_KEY`).
- `LAN_MODE`: modo LAN opcional (`-lan`); validado em E1–E18. Se ativo, ignora
  `SERVER_KEY`/`SERVER_KEY_FILE`.
- `FS_GAME`: mod opcional, formato `mods/<nome>` relativo ao storage (validado).
- `HEARTBEAT_TIMEOUT`, `STARTUP_TIMEOUT`, `MAP_LOAD_TIMEOUT`, `STOP_GRACE_PERIOD`.

Defaults planejados: `HEARTBEAT_TIMEOUT=15`, `STARTUP_TIMEOUT=120`,
`MAP_LOAD_TIMEOUT=60`, `STOP_GRACE_PERIOD=15` (segundos, valores positivos).

CFG é fonte de verdade para nome, rotação, gametype, max clients, senha RCON,
whitelist, `g_log`, `g_logSync`, etc.

- Sem templates de env → dvars.
- Log exclusivo por instância, ex. `set g_log "logs/mp-1.log"` + `set g_logSync 2`.
- Entrypoint localiza/valida o caminho do log conforme sintaxe real do CFG.
- Rejeitar caminhos absolutos ou que escapem do storage autorizado.
- Rejeitar `set`/`seta`/`setu`/`sets rconWhitelistAdd|rconWhitelistRemove ...`:
  são comandos, não dvars; o T6 ignora o `set` e a whitelist ficaria inativa.
  A forma válida é `rconWhitelistAdd "IP"` sem `set` (validado em B1).
- Credenciais nunca em logs, camadas da imagem ou arquivos versionados.

## 8. Rede e portas

- Porta `NET_PORT/UDP` (padrão `4976`) para jogo e RCON, configurável por
  ambiente (`+set net_port <NET_PORT>`); inteiro 1024–65535, exceto `3074`
  (socket fixo da Demonware). O mesmo valor alimenta o RCON do supervisor
  (`127.0.0.1:<NET_PORT>`), o `status.json` (`net_port`) e o mapeamento 1:1 no
  host.
- **Anúncio online (B2, 2026-12-20):** o master server do Plutonium anuncia o IP
  público de saída e a porta `net_port` informada pelo jogo (`4976` por padrão),
  independentemente da porta publicada no Docker. ZM com `14977:4976/udp` e MP
  com `14976:4976/udp` foram listados com `port: 4976`; ZM com
  `4976:4976/udp` também foi listado com `port: 4976`. O `hostname` da API é o
  nome registrado na chave (`platform.plutonium.pw`), não o `sv_hostname`: o
  `sv_hostname` do CFG é definido no início, mas o Plutonium o substitui ao
  obter as informações da chave, e o server browser confia nos dados do
  Plutonium, não no que o servidor informa. `game` segue a categoria da chave
  (`t6zm` mesmo rodando `t6mp`); `map`, `gametype` e `maxplayers` refletem a
  instância.
- **Mapeamento 1:1 obrigatório no modo online:** publicar
  `NET_PORT:NET_PORT/udp` (host:container), usando a mesma variável dos dois
  lados. Remapear a porta do host (ex.: `4977:4976/udp` com `NET_PORT=4976`) faz
  o servidor aparecer na lista com a porta 4976, mas não há encaminhamento no
  host para o tráfego de jogadores. Em `LAN_MODE=1` (sem anúncio), o
  remapeamento continua válido, mas o exemplo mantém 1:1 para servir aos dois
  modos.
- O master anunciou apenas a porta do jogo (4976); `3074/udp` não aparece na API
  e continua publicada por precaução (socket secundário). A validação de conexão
  externa/RCON externo ficou pendente porque o host de teste está atrás de CGNAT
  (sem IP público).
- Múltiplas instâncias online no mesmo IP público: cada uma usa um `NET_PORT`
  distinto (o Compose de exemplo usa MP `4976` e ZM `4977`, via
  `T6MP_NET_PORT`/`T6ZM_NET_PORT`) com mapeamento 1:1 e uma chave adequada. A
  porta `NET_PORT` também resolve o caso de `4976` ocupada no host.
- Validado em `-lan`: `+set net_port <porta>` altera bind UDP do jogo/RCON e
  libera a porta `3074` fixa da Demonware; RCON na porta configurada funciona.
  Com `rcon_localhost_bypass 0` e `rconWhitelistAdd "127.0.0.1"`, apenas
  127.0.0.1 recebe resposta (127.0.0.2 é descartado). `rconWhitelistAdd` é
  comando (sem `set`): com a whitelist vazia qualquer IP passa (mediante senha);
  após o primeiro IP, somente os listados passam (validado no smoke Docker B1).
  `net_port` no CFG é ignorado (apenas aviso de latch); precisa ser `+set net_port`
  na linha de comando.
- `NET_PORT` (implementado): variável operacional (padrão `4976`; inteiro
  1024–65535, exceto `3074`) usada em `+set net_port`, no RCON do supervisor, no
  `status.json` e no log de início; em online o host publica a mesma porta
  (`NET_PORT:NET_PORT/udp`), permitindo múltiplas instâncias online no mesmo IP
  com portas distintas (ex.: MP `4976`, ZM `4977`) ou contornar `4976` ocupada.

## 9. Entrypoint e supervisor

Entrypoint:

1. Validar envs e configurações.
2. Validar arquivos originais do jogo.
3. Validar permissões dos volumes.
4. Preparar ambiente Wine.
5. Resolver caminhos internos do Plutonium.
6. Disponibilizar configs e recursos compartilhados.
7. Injetar GSC do watchdog.
8. Localizar o log da instância.
9. Iniciar o supervisor.

Comando validado (E5/E6/E9/E10):

```text
cd /opt/plutonium
plutonium-bootstrapper-win32.exe <t6mp|t6zm> "Z:\game" -dedicated
  (-lan | -key "<chave>")
  +set fs_game <mods/nome>          # somente se FS_GAME definido
  +set net_port 4976
  +exec .t6-runtime/active.cfg
  +map_rotate
```

- O CWD **deve** ser `/opt/plutonium` (o bootstrapper procura `games/t6mp.exe`
  relativo ao CWD; outro CWD falha com `executable "...\games\t6mp.exe" not found!`).
- `/data/.t6-runtime/active.cfg` é symlink atômico para `/config/<SERVER_CFG>`.
- `-key` aceito pelo bootstrapper (tenta autenticar e envia heartbeat ao master);
  `-lan` não envia heartbeat ao master.
- `+set fs_game` move a base de logs/console para `/data/<FS_GAME>/`
  (ex.: `/data/mods/testmod/logs/...`), mas o heartbeat injetado em
  `/data/scripts/` continua carregando.

Supervisor:

- Executar Wine/Plutonium como processo filho (grupo/sessão própria, `start_new_session`),
  herdando stdout/stderr do supervisor (vão direto aos logs Docker).
- Monitorar encerramento inesperado e timeouts do watchdog sem bloquear.
- Tratar `SIGTERM`/`SIGINT`: estado `STOPPING`, enviar RCON `quit` (UDP
  127.0.0.1:4976) e **reenviar a cada 0,5 s** durante `STOP_GRACE_PERIOD`
  (`rcon_rate_limit` padrão 500 ms é aplicado por IP, inclusive loopback com
  `rcon_localhost_bypass 0`; sem retry o `docker stop` era forçado), aguardar até
  `STOP_GRACE_PERIOD`, depois `SIGTERM`/`SIGKILL` no grupo e `wineserver -k`.
  Se o envio UDP falhar, registra aviso e parte para o fallback.
- Encerramento gracioso de sucesso sai com código 0; falha/crash/timeout sai
  com código 1 (Docker reinicia por `restart: unless-stopped`).
- Sem loop interno de restart.

## 10. Watchdog e heartbeat GSC

Congelamentos podem manter RCON respondendo; watchdog não depende de RCON.

Heartbeat principal: GSC injetado pela imagem (`/opt/t6/heartbeat.gsc`, linkado em
`/data/scripts/t6_watchdog_heartbeat.gsc`, nome reservado), validado em MP e ZM:

```c
main()
{
}

init()
{
    level thread t6_watchdog_heartbeat();
}

t6_watchdog_heartbeat()
{
    sequence = 0;
    for (;;)
    {
        sequence++;
        LogPrint("T6_WATCHDOG_HEARTBEAT " + sequence + "\n");
        wait 2;
    }
}
```

- `main()` vazio + `init()` funcionou em MP e ZM; guardas via `level.<campo>`
  impediram a thread (v2) e não devem ser usadas.
- Sequência reinicia em 1 após troca de mapa; heartbeats a cada 2 s com
  `g_logSync 2`, sem jogadores e após `map_rotate`. A sequência é apenas
  informativa em `status.json`: o watchdog não exige monotonicidade e usa o
  instante de chegada (relógio monotônico) para os timeouts; ao ver
  `ShutdownGame:`/`InitGame:` entra em `LOADING_MAP` (`MAP_LOAD_TIMEOUT`) e o
  próximo heartbeat, mesmo `1`, retorna a `HEALTHY`.

Formato real do game log (`g_log`): linhas CRLF, prefixo `  0:02 `; em cada
boot/mapa aparecem duas linhas `InitGame: \...`; na troca de mapa:
`ShutdownGame:` → linhas `----` → duas `InitGame:` → `T6_WATCHDOG_HEARTBEAT 1`.
Com `g_logSync 2`, o jogo mantém o arquivo aberto em modo append:
- `copytruncate`: próximo heartbeat recomeça no offset 0 (sem buraco);
- rename externo: o jogo continua escrevendo no arquivo renomeado e não recria o
  caminho original; `unlink`: caminho deixa de existir.
Portanto, rotação suportada = `copytruncate` (documentada); renomear/remover o log
em execução faz o watchdog (e IW4M-Admin) perderem o caminho.

Watchdog acompanha novos bytes do log (poll incremental), tratando:

- Arquivo inexistente (passa a ler do início quando criado).
- Arquivo existente no start: abre no EOF (conteúdo antigo nunca conta).
- Linhas parciais (buffer até `\n`), linhas longas com limite.
- Truncamento (mesmo inode, tamanho < offset → offset 0).
- Recriação/rotação (inode diferente ou caminho ausente → anexa novo arquivo;
  se conteúdo for antigo, ignora até EOF).
- Reinício do servidor: supervisor novo → watchdog novo → ignora log existente.
- Reset do contador após mudança de mapa.

Heartbeats de execuções anteriores nunca contam como atividade atual. Usar relógio
monotônico para timeouts; relógio de parede apenas para timestamps publicados.

### Máquina de estados

- `STARTING`: aguarda primeiro heartbeat até `STARTUP_TIMEOUT`.
- `HEALTHY`: heartbeat dentro de `HEARTBEAT_TIMEOUT`.
- `LOADING_MAP`: `ShutdownGame:` (ou `InitGame:` estando `HEALTHY`) inicia
  transição confirmada; tolerância `MAP_LOAD_TIMEOUT`; heartbeat volta a `HEALTHY`.
- `UNHEALTHY`: timeout (`startup_timeout`, `heartbeat_timeout`, `map_load_timeout`),
  saída inesperada do processo (`process_exit`) ou falha ao iniciar o processo
  (`spawn_error`). Terminal: supervisor publica `UNHEALTHY`, encerra o jogo e sai
  com código 1.
- `STOPPING`: `SIGTERM`/`SIGINT` recebido; watchdog não avalia mais timeouts.
  Supervisor encerra via RCON `quit`/fallback e sai com código 0.

Ausência de heartbeat isolada não é mudança de mapa. Timeouts configuráveis por
env (defaults em 7). Falha irrecuperável → supervisor encerra e sai com código 1.

## 11. Docker Healthcheck

Supervisor publica atomicamente (arquivo temporário no mesmo diretório → `fsync`
→ `os.replace` → `fsync` do diretório) `/run/t6/status.json` com:

- `schema_version` (1), `state`, `reason`, `pid`, `exit_code`.
- `mode`, `net_port`, `log_path`, timeouts efetivos.
- `started_at`, `started_at_unix`, `updated_at`, `updated_at_unix`.
- `last_heartbeat`: `at`, `at_unix`, `age_seconds`, `sequence` (ou `null`).
- `map_changes`.

O supervisor reescreve o status a cada ~1 s mesmo sem mudança de estado, para
atestar que está vivo; mudanças de estado são publicadas imediatamente.

Healthcheck (`src/healthcheck.py`) consulta **somente** esse arquivo:

- Existência, tamanho limite, JSON válido, `schema_version == 1`.
- `state` em `STARTING|HEALTHY|LOADING_MAP|UNHEALTHY|STOPPING`.
- `reason` não vazio; `last_heartbeat` presente em `HEALTHY`/`LOADING_MAP`.
- `updated_at_unix` finito, idade <= `--max-age` (default 15 s) e não mais de
  5 s no futuro.
- `STARTING`, `HEALTHY`, `LOADING_MAP` → exit 0; `STOPPING`, `UNHEALTHY`,
  arquivo ausente/inválido/desatualizado → exit 1 com diagnóstico de uma linha.

Sem duplicar leitura de log, processo ou RCON. Dockerfile usa
`HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3`.

Documentar: se o supervisor congelar, o healthcheck detecta estado desatualizado,
mas o Docker Engine **não reinicia** automaticamente só por `unhealthy`. Sem
serviço externo nesta versão.

## 12. Recuperação automática

```yaml
restart: unless-stopped
stop_grace_period: 30s
```

Fluxo em crash/congelamento:

1. Watchdog/supervisor detecta.
2. Motivo registrado.
3. Encerramento gracioso.
4. Força se necessário.
5. Supervisor sai com erro.
6. Docker reinicia.

`docker stop` encerra corretamente, sem restart indesejado nem Wine órfão.

## 13. Logs e integração com IW4M-Admin

- IW4M-Admin externo, multi-instância.
- Log persistente por servidor no host/volume compartilhado.
- `ManualLogPath` no admin.
- Caminhos reais validados: `/data/main/logs/<arquivo>.log` (sem `FS_GAME`) ou
  `/data/<FS_GAME>/logs/<arquivo>.log` (com `FS_GAME`). Exemplos no host:
  `instances/mp-1/data/main/logs/mp-1.log`,
  `instances/zm-1/data/main/logs/zm-1.log`.
- Admin em container: logs montados `:ro` nele.
- `g_log` é relativo a `<storage>/t6/main/` (ou `<storage>/t6/<FS_GAME>/`); o
  diretório pai precisa existir (entrypoint cria). `g_log` e `g_logSync 2` são
  obrigatórios no CFG (validados pelo preflight).
- O heartbeat (`T6_WATCHDOG_HEARTBEAT <n>`) é uma linha de log comum emitida a
  cada 2 s; o parser do IW4M-Admin ignora linhas desconhecidas (confirmado com
  o IW4M-Admin `2026.11.23.2` real em 2026-12-20: sem erros de parse atribuídos
  ao heartbeat).

Validar:

- RCON via portas publicadas.
- Senha RCON do CFG.
- Whitelist `rconWhitelistAdd`.
- IP de origem do admin em topologias Docker.
- Parser Plutonium T6.
- Log ainda inexistente.
- Heartbeat sem ruído no parser.
- GameInterface, se usado.

Servidor funciona mesmo sem admin. Evitar crescimento ilimitado dos logs Docker;
rotação do log do jogo deve preservar watchdog e admin.

## 14. Desempenho e compatibilidade

- **Hosts suportados:** Linux AMD64 com Docker Engine + Compose v2 em
  filesystem local (ext4/xfs) e Windows via WSL2 com containers Linux (Docker
  Desktop backend WSL 2 + WSL Integration ou Docker Engine/Compose dentro do
  WSL2), com projeto, `game/`, `instances/` e `shared/` no ext4 do WSL2
  (`~/t6-server`).
- **Fora do escopo:** containers Windows, imagem nativa Windows e Wine no host
  (vertente Windows Pro abandonada em 2026-12-21 — ver 19.4); bind mounts
  diretos de `C:\`/`/mnt/c` para `/game` ou `/data` (overhead de filesystem e
  semântica de permissões/symlinks). Use o ext4 do WSL2.
- Medições registradas são de Linux nativo (cache quente); o fluxo WSL2 usa o
  mesmo kernel/container e armazenamento ext4. A validação prática em host
  Windows/WSL2 foi executada em 2026-12-21 no Docker Desktop backend WSL 2
  (ver 19.5/19.8/20); Docker Engine nativo no WSL2 permanece opcional/não
  executado.

## 15. Validações experimentais obrigatórias

Checklist detalhado (resultados na seção 19):

- [x] E1. Execução headless do Plutonium via Wine — **confirmado**.
- [x] E2. Necessidade ou não de Xvfb — **confirmado desnecessário** (headless).
- [x] E3. Versão do Wine e bibliotecas necessárias — **confirmado** (host:
      Wine Staging 12.0-rc3; imagem WineHQ Stable `11.0.0.0~noble-1` /
      `wine-11.0` validada no build e execução Docker em B1).
- [x] E4. Funcionamento do `plutonium-updater-rs` — **confirmado** (v0.4.5,
      r5369, 190 arquivos; exclusões por prefixo → 52 arquivos/66 MB).
- [x] E5. Sintaxe atual do bootstrapper — **confirmado** (ver 19.4).
- [x] E6. Resolução de caminhos Windows/Linux — **confirmado**.
- [x] E7. Localização efetiva do storage do Plutonium — **confirmado**.
- [x] E8. Funcionamento de links simbólicos — **confirmado** (nativo e na imagem
      Docker: `storage/t6 -> /data`, symlink farm, CFG, shared e heartbeat).
- [x] E9. Execução com arquivos do jogo somente leitura — **confirmado**
      (`chmod -R a-w` no nativo e bind `:ro` real de `/game`, `/config` e
      `/shared` no smoke Docker B1, com tentativa de escrita recusada).
- [x] E10. Resolução do CFG via `+exec` — **confirmado** (symlink `.t6-runtime/active.cfg`).
- [x] E11. Localização/comportamento do arquivo de `g_log` — **confirmado**.
- [x] E12. Funcionamento de `g_logSync 2` — **confirmado**.
- [x] E13. Carregamento automático de GSC em T6MP e T6ZM — **confirmado**
      (`scripts/` raiz em MP/ZM; `scripts/mp/` em MP; com `fs_game`, `scripts/`
      do mod carrega).
- [x] E14. Heartbeat via `LogPrint` — **confirmado** (v3 em MP e ZM).
- [x] E15. Heartbeat sem jogadores e após mudanças de mapa — **confirmado**
      (MP e ZM com `map_rotate`; sequência reinicia em 1).
- [x] E16. Marcadores reais de transição de mapas — **confirmado**
      (`ShutdownGame:` → `InitGame:`; duas linhas `InitGame:` por boot/mapa).
- [x] E17. Detecção de congelamento com RCON respondendo — **parcial/simulado**
      (sem congelamento real reproduzível; cobrir por testes unitários com
      relógio falso e log parado/truncado/rotacionado).
- [x] E18. Encerramento gracioso e limpeza de processos Wine — **confirmado**
      (RCON `quit` exit 0/~1,5 s; sinais não fazem `ShutdownGame`; `wineserver -k`
      limpa resíduos).
- [x] E19. Compatibilidade com IW4M-Admin — **confirmado** (IW4M-Admin
      `2026.11.23.2` real em 2026-12-20: MP+ZM via `ManualLogPath`, RCON pela
      porta publicada vista como gateway `172.28.0.1`, parser Plutonium T6,
      heartbeat sem ruído, comandos/webfront/login Owner, restart e
      `copytruncate`; cliente de jogo real não testado — eventos de jogador via
      log simulado; ver 19.4/19.5 e `docs/iw4madmin.md`).
- [x] E20. Compartilhamento de scripts, mods e gamesettings — **confirmado**
      (symlinks em `/shared/{scripts,mods/<nome>,gamesettings}` sem sobrescrever
      `/data`; integração nativa run8: `mod` com `FS_GAME=mods/t6probe` carregou
      script compartilhado da raiz e do mod, linkou gamesettings e gravou log em
      `/data/mods/t6probe/logs/`).
- [ ] E21. Anúncio correto das portas públicas no master server — **parcial
      (B2)**: listagem online de MP e ZM validada com chave real; o master
      anuncia `net_port`, então online exige mapeamento 1:1
      (`NET_PORT:NET_PORT/udp`); `NET_PORT` configurável (padrão 4976; exemplo
      usa MP 4976 e ZM 4977) permite múltiplas instâncias online por IP.
      Conexão externa/RCON externo pendentes (sem IP público); `-lan` validado
      localmente.
- [x] E22. Desempenho e permissões dos volumes — **parcial** (Linux nativo com
      cache quente: primeiro heartbeat ~7,4–7,8 s com symlink farm; permissões
      validadas via `uid/gid`, testes de prepare e smoke Docker B1 com uid 1000,
      bind ext4 e named volume; benchmark formal de cache frio/quente não
      executado; host Windows/WSL2 ainda sem validação prática de runtime).

## 16. Etapas de implementação

### Etapa 1 — Validações experimentais

- [x] Investigar documentação oficial e repositórios relevantes.
- [x] Validar Wine headless.
- [x] Validar updater e bootstrapper.
- [x] Validar storage, caminhos e volumes.
- [x] Validar CFG e logs.
- [x] Validar heartbeat GSC.
- [x] Validar encerramento do servidor.
- [x] Registrar resultados e consolidar decisões.

### Etapa 2 — Estrutura e build

- [x] Criar estrutura do repositório.
- [x] Implementar Dockerfile multi-stage.
- [x] Integrar `plutonium-updater-rs`.
- [x] Integrar plugin `t6-gsc-utils` `v3.1.1` fixado por SHA256 em
      `/opt/plutonium/plugins/t6-gsc-utils.dll` (somente leitura, carregado
      automaticamente pelo Plutonium; validado em teste nativo e no smoke
      Docker em MP/ZM).
- [x] Preparar Wine e dependências.
- [x] Configurar usuário não privilegiado.
- [x] Implementar rastreabilidade da revisão.
- [x] Validar conteúdo e funcionamento da imagem — **confirmado em B1**:
  `t6-server:latest` (2,86 GB, revisão 5369, WineHQ Stable 11.0.0.0~noble-1 /
  `wine-11.0`), `check_image` sem updater/arquivos BO2/launcher/VibeCheck,
  `plugins/t6-gsc-utils.dll` com SHA256 fixado e carregado em MP/ZM, 30 gamesettings +
  14 recipes, `storage/t6 -> /data`, `/opt/plutonium` sem escrita, `/data`
  gravável, MP+ZM simultâneos em execução.

### Etapa 3 — Entrypoint e isolamento

- [x] Implementar configuração por variáveis de ambiente.
- [x] Implementar validação de configurações e volumes.
- [x] Preparar caminhos internos e storage.
- [x] Implementar compartilhamento de recursos.
- [x] Implementar injeção automática do GSC.
- [x] Validar execução MP e ZM (integração nativa run8 e execução simultânea
      dentro da imagem Docker em B1).
- [x] Validar múltiplas instâncias independentes — isolamento por instância
      (config, data, prefixo Wine, log, porta, RCON) validado sequencialmente no
      smoke nativo (`mp`, `zm`, `mod`, `crash`) e com containers MP+ZM
      simultâneos no smoke Docker B1 (bind `/data` no MP, named volume no ZM,
      portas publicadas distintas).

### Etapa 4 — Supervisor e recuperação

- [x] Implementar gerenciamento de subprocessos.
- [x] Implementar tratamento de sinais.
- [x] Implementar encerramento gracioso.
- [x] Implementar leitura incremental dos logs.
- [x] Implementar máquina de estados do watchdog.
- [x] Implementar detecção de congelamentos (heartbeat parado/ausente, log
      truncado/recriado, com relógio monotônico e relógio falso nos testes).
- [x] Implementar publicação atômica do estado.
- [x] Implementar Docker Healthcheck (script + `HEALTHCHECK` no Dockerfile;
      executado no smoke Docker B1 em MP e ZM: `healthy` pelo Docker e CLI).
- [x] Validar recuperação automática — supervisor sai com código 1 em crash/
      timeout e `restart: unless-stopped` está no Compose; reinício automático
      confirmado em B1 (SIGKILL no Wine do ZM → `processo encerrado
      inesperadamente rc=-9` → `RestartCount=1` → `HEALTHY` com novo heartbeat).

### Etapa 5 — Integração e deployment

- [x] Criar Docker Compose de exemplo com MP e ZM (YAML validado; smoke Docker
      B1 executou `compose.test.yml` equivalente com MP+ZM simultâneos, portas
      publicadas, `:ro` e `restart: unless-stopped`).
- [x] Criar configurações CFG de exemplo.
- [ ] Validar portas publicadas e master server — **parcial (B2)**: listagem
      online de MP e ZM validada com chave real (porta anunciada = `net_port`;
      `NET_PORT` configurável com mapeamento 1:1 `NET_PORT:NET_PORT/udp`);
      conexão de jogadores externos/RCON externo bloqueada por ausência de IP
      público (CGNAT).
- [x] Validar integração com IW4M-Admin — **validado (B3)** com IW4M-Admin
      `2026.11.23.2` real em 2026-12-20 (detalhes em 19.4/19.5 e
      `docs/iw4madmin.md`; ambiente descartável removido após o teste; cliente
      de jogo real não testado).
- [x] Documentar armazenamento e permissões.
- [x] Documentar deployment em host Linux e host Windows (WSL2) no README da
      raiz e em `docs/hosts-e-desempenho.md`.
- [x] Documentar atualização e rollback.

### Etapa 6 — Testes e revisão final

- [x] Implementar testes unitários (75 testes, OK).
- [x] Implementar testes de integração (smoke nativo com Wine real e arquivos
      reais do jogo; cenários `mp`, `zm`, `mod`, `crash`, OK).
- [x] Executar smoke Docker completo (B1): imagem (incluindo
      `plugins/t6-gsc-utils.dll` e carga do plugin em MP/ZM), MP+ZM simultâneos,
      binds `:ro`, named volume, healthcheck, RCON/whitelist, `docker stop`
      gracioso, restart pós-crash e persistência em `/data`.
- [x] Simular crashes e congelamentos (SIGKILL no processo Wine no smoke nativo
      e no smoke Docker B1; timeouts e log parado/truncado/rotacionado em testes
      unitários).
- [x] Validar ausência de falsos positivos (servidor vazio, `map_rotate`,
      timeout tolerado, heartbeats antigos ignorados).
- [x] Validar persistência dos dados (restart da mesma instância no smoke nativo
      e no Docker B1 com log persistente e novo heartbeat; `/run/t6` efêmero).
- [ ] Avaliar desempenho — parcial: medido em Linux nativo (startup/heartbeat);
      benchmark formal de cache frio/quente em Docker não bloqueante; host
      Windows/WSL2 sem medição prática de runtime até o momento.
- [x] Revisar segurança e exposição de credenciais.
- [x] Revisar organização e qualidade do código.
- [x] Consolidar documentação.
- [x] Revisar todos os critérios de aceitação (seção 17; B3 concluído; permanece
      aberta apenas a conexão externa de B2 e itens opcionais não bloqueantes).

## 17. Critérios de aceitação

O projeto só está concluído quando validado:

Legenda: `[x]` validado (nativo/unitário/Docker, com observação quando a
validação online equivalente está bloqueada); `[ ]` pendência B2 externa (ou
validação complementar explicitada).

- [x] Mesma imagem executa T6MP e T6ZM — mesma imagem `t6-server:latest`
      executou MP e ZM simultaneamente no smoke Docker B1 (ambos `HEALTHY`,
      heartbeats, RCON e healthcheck).
- [x] Múltiplas instâncias simultâneas e isoladas — smoke Docker B1 com
      containers MP (bind `/data`) e ZM (named volume) simultâneos, configs,
      logs, prefixos Wine (em `/run/t6` de cada container), portas publicadas e
      RCON independentes.
- [x] Arquivos originais compartilhados sem duplicação — `/game` externo único
      montado `:ro` nas duas instâncias do smoke Docker B1 e no Compose; nenhum
      arquivo do jogo embutido na imagem.
- [x] Arquivos originais e configs externas permanecem intactos — `game-ro` sem
      escrita no smoke nativo; bind `:ro` real de `/game`, `/config` e `/shared`
      validado no smoke Docker B1 (tentativas de escrita recusadas).
- [x] Config, chave, storage e log próprios por instância — validado em
      unitários/prepare, smoke nativo (`mp`, `zm`, `mod`, `crash`) e smoke
      Docker B1 (configs/logs/portas distintos por container).
- [x] Nenhuma atualização de Plutonium em runtime — updater existe apenas no
      estágio de build do Dockerfile e não é copiado para a imagem final;
      supervisor/prepare não baixam nada (confirmado por `check_image`).
- [ ] Rebuild da imagem atualiza Plutonium — mecanismo (`--no-cache`/
      `PLUTONIUM_CACHE_BUST` + build) definido e documentado; build inicial B1
      baixou a revisão 5369; revalidação de cache-bust/rollback ainda não
      executada.
- [x] Recriar containers preserva dados — `/data` persistente em bind e named
      volume; restart da mesma instância preservou log/dados no smoke nativo e
      no Docker B1 (`docker stop`+`start` no MP e crash/restart no ZM), com
      `/run/t6` efêmero.
- [ ] Master server anuncia corretamente as instâncias — **parcial (B2)**: MP
      e ZM listados em `https://plutonium.pw/api/servers` com o IP público de
      saída e `net_port` (padrão 4976; `NET_PORT` configurável testado com porta
      alternativa), com chave real e `LAN_MODE=0`; exige mapeamento 1:1
      `NET_PORT:NET_PORT/udp` (remapear anuncia `net_port` e não encaminha).
      Conexão de jogadores externos/RCON externo não testada (host atrás de
      CGNAT).
- [x] IW4M-Admin lê logs e usa RCON — **validado (B3, 2026-12-20)** com
      IW4M-Admin `2026.11.23.2` real e MP/ZM em containers: logs por
      `ManualLogPath`, RCON pela porta publicada (origem gateway `172.28.0.1`
      na whitelist), parser Plutonium T6, heartbeat sem ruído, comandos do
      console do webfront (`help`/`fastrestart`), login Owner no webfront,
      restart com log existente, `copytruncate` e servidores `HEALTHY` com o
      admin parado. Cliente de jogo real não testado (eventos de jogador e
      criação do Owner via linhas `J;`/`say;` simuladas).
- [x] Watchdog detecta crashes e congelamentos que interrompam o heartbeat GSC —
      crash/SIGKILL no smoke nativo (`UNHEALTHY/process_exit`, exit 1);
      `startup_timeout`/`heartbeat_timeout`/`map_load_timeout` em testes
      unitários com relógio falso e log parado.
- [x] Heartbeats antigos não contam como atividade atual — testes unitários
      (log existente abre no EOF, conteúdo antigo ignorado) e restart no smoke
      nativo.
- [x] Servidores vazios não geram falso positivo — MP/ZM vazios no smoke nativo
      permanecem `HEALTHY` com heartbeat contínuo.
- [x] Mudanças normais de mapa não geram falso positivo — `map_rotate` real no
      smoke nativo gera `LOADING_MAP` e retorna `HEALTHY` (sequência reinicia em
      1) sem timeout.
- [x] Carregamentos excessivamente longos são detectados — testes unitários de
      `map_load_timeout`.
- [x] Healthcheck reflete o estado do watchdog — testes unitários de todos os
      estados/mensagens, execuções reais no smoke nativo e healthcheck Docker
      `healthy` em MP/ZM no smoke Docker B1 (`STOPPING`/`UNHEALTHY` falha).
- [x] Estado desatualizado do supervisor é detectado — testes unitários
      (`updated_at_unix` antigo > `--max-age` e futuro > 5 s).
- [x] Falhas irrecuperáveis reiniciam automaticamente — supervisor sai com
      código 1 em crash/timeout (validado) e Compose usa `restart:
      unless-stopped`; no smoke Docker B1, SIGKILL no Wine do ZM resultou em
      `RestartCount=1`, novo heartbeat e `HEALTHY`.
- [x] `docker stop` encerra corretamente — equivalente nativo (SIGTERM → RCON
      `quit` → exit 0, estado `STOPPING`) e `docker stop` real no smoke Docker
      B1 para MP e ZM: exit 0, log `servidor encerrado (gracioso); rc=0`,
      `ShutdownGame:` no game log, sem restart indesejado.
- [x] Sem processos Wine órfãos após encerramento — verificado no smoke nativo
      após MP/ZM/mod/crash.
- [x] Credenciais não expostas — chave não é logada nem persistida
      (`runtime.json` 0600 contém só senha RCON; ambiente do filho remove
      `SERVER_KEY`/`SERVER_KEY_FILE`; senha RCON ausente de logs/status nos
      testes).
- [x] Imagem sem arquivos originais do BO2 e sem updater — verificado na
      imagem construída em B1 (`check_image`: sem `plutonium-updater`, sem
      binários/zonas BO2; 30 gamesettings + 14 recipes; `REVISION` e
      `WINE_VERSION`).
- [x] Plugin `t6-gsc-utils` carregado automaticamente — `v3.1.1` com SHA256
      fixado em `/opt/plutonium/plugins/t6-gsc-utils.dll` (somente leitura);
      log `loaded plugin "t6-gsc-utils" (t6-gsc-utils.dll)!` no início do boot
      em MP e ZM no smoke Docker B1 (smoke7); script GSC de probe chamando
      `typeof`, `structSet`/`structGet` e `jsonSerialize` grava
      `T6_GSC_UTILS_OK` no game log de MP e ZM.
- [x] Limitações conhecidas documentadas.
- [x] Deployment documentado e reproduzível — README, Compose de exemplo, CFGs e
      docs; fluxo Compose validado no smoke Docker B1 (`compose.test.yml`
      equivalente com MP+ZM).

## 18. Diretrizes de execução

- Priorizar simplicidade, desempenho, confiabilidade, modularidade e manutenção.
- Nada fora do escopo; sem dependências/abstrações sem necessidade comprovada.
- Não tratar comportamento não documentado/testado como garantido.
- Prosseguir autonomamente entre etapas; pedir intervenção só em bloqueios reais,
  recursos indisponíveis ou mudanças arquiteturais significativas.
- Ao concluir cada etapa: testar, atualizar `PLAN.md`, registrar decisões/pendências,
  resumir progresso e seguir.
- `PLAN.md` deve permanecer autossuficiente.

---

## 19. Registro de progresso

### 19.1 Etapa atual

**Etapas 1–6 concluídas e B1 validado em 2026-12-20.** Entregues: Dockerfile
multi-stage, supervisor/watchdog Python, entrypoint, healthcheck, heartbeat GSC,
Compose de exemplo, CFGs de exemplo, **75 testes unitários (aprovados 2026-12-20;
70 originais + 5 de `NET_PORT`)**, smoke
de integração nativa com Wine e arquivos reais do jogo nos cenários `mp`, `zm`,
`mod` e `crash` (run8), **build e smoke Docker B1 completos** (imagem
`t6-server:latest` 2,86 GB, revisão 5369, WineHQ Stable 11.0.0.0~noble-1,
plugin `t6-gsc-utils` v3.1.1 carregado em MP e ZM; MP+ZM simultâneos, binds
`:ro`, named volume, healthcheck, RCON/whitelist, `docker stop` gracioso,
restart pós-crash e persistência) e documentação (`README.md`,
`docs/iw4madmin.md`, `docs/hosts-e-desempenho.md`, `docs/troubleshooting.md`;
escopo de hosts atualizado em 2026-12-21 — ver 19.4).
**B2 parcial (2026-12-20):** com chave real (`LAN_MODE=0`,
`SERVER_KEY_FILE`) e sem IP público, MP e ZM apareceram na lista pública do
Plutonium (`https://plutonium.pw/api/servers`) no IP público de saída (CGNAT) e
na porta 4976; o master usa `net_port` (porta interna), não a porta publicada
remapeada, então online exige mapeamento 1:1. `NET_PORT` foi implementado
(padrão 4976; faixa 1024–65535, exceto 3074) e o Compose usa a mesma variável
nos dois lados do mapeamento (MP 4976, ZM 4977), permitindo várias instâncias
online no mesmo IP. O nome e a categoria exibidos vêm
da chave, não de `sv_hostname` (o Plutonium substitui o `sv_hostname` ao obter os
dados da chave e o browser confia nos dados do Plutonium). A conexão de
jogadores externos/RCON externo não foi testada (CGNAT).
**B3 concluído (2026-12-20):** integração validada com o IW4M-Admin
`2026.11.23.2` real em ambiente descartável (admin nativo no host + containers
`t6mp`/`t6zm` em rede `172.28.0.0/24`, gateway `172.28.0.1`, portas 1:1
`4976`/`4977`, `LAN_MODE=1`): logs por `ManualLogPath`, RCON por porta
publicada, parser T6, heartbeat sem ruído de parse, console do webfront,
login Owner, restart com log existente, `copytruncate` e servidores `HEALTHY`
com o admin parado; admin, banco e ambiente foram removidos depois.
Pendências restantes: conexão externa de B2 quando houver IP público, validação
com cliente de jogo real (eventos de jogador no admin foram simulados no B3) e
itens opcionais não bloqueantes.
**Hosts (atualizado em 2026-12-21):** a imagem roda em host Linux AMD64 e em
host Windows via WSL2 com containers Linux (Docker Desktop backend WSL 2 ou
Docker Engine/Compose dentro do WSL2), com projeto, jogo e dados no ext4 do
WSL2. Containers Windows, imagem nativa Windows e bind mounts de `C:\`/`/mnt/c`
para `/game`/`/data` não são suportados. A vertente Windows Pro foi abandonada
(ver decisão em 19.4).

### 19.2 Ambiente de desenvolvimento observado (2026-12-20)

- Host: Debian GNU/Linux 13 (trixie), x86_64, kernel Linux.
- Wine host: `wine-staging`/`winehq-staging` `12.0~rc3~trixie-1`
  (`wine-12.0-rc3 (Staging)`).
- X server ativo em `DISPLAY=:1` (não usado pelos testes headless, que removem
  `DISPLAY`/`WAYLAND_DISPLAY`).
- Python 3.13.5.
- Docker Engine `26.1.5+dfsg1` e Docker Compose `2.26.1-4`, acessíveis por
  `destroyer` (grupo `docker`). Build da imagem e smoke Docker B1 executados
  com sucesso em 2026-12-20; `docker build` gera `t6-server:latest` (2,86 GB).
- Arquivos do jogo: `/home/destroyer/Downloads/t6-game-server` (2,3 GB):
  `binkw32.dll` (215 KB), `localization{,_mp,_zm}.txt`, `zone/all` (165 `.ff`),
  `zone/english` (85 `.ff`). Sem outros arquivos.
- Repositórios de referência em `/tmp/opencode/`: IW4M-Admin, plutonium-updater.rs,
  T6ServerConfigs (commit `6d3b313acab5b5e21d61277bd1d2f3b234dc4918`), etc.
- `plutonium-updater` v0.4.5: tarball
  `plutonium-updater-x86_64-unknown-linux-gnu.tar.gz`, SHA256
  `7c956d404c0628f7cbaadad476a9f20c8237efc0dde48ec2487456d8ca6e9cf4`.
- T6ServerConfigs tarball do commit fixado: SHA256
  `fbdfe587c85d6820c36d982f52ecb96e24944d6062aa0d5b57b5b38bf5d82061`.
- Plugin `t6-gsc-utils`: repositório oficial `alicealys/t6-gsc-utils`, release
  mais recente `v3.1.1` (publicada em 2026-08-11; tags `v3.1.4`/`v3.1.1`
  apontam para o mesmo commit, mas só `v3.1.1` tem asset). Asset
  `t6-gsc-utils.dll`, 8.859.136 bytes, SHA256
  `3b1447de429e36f0d3acb289d3c85223a5851a84828daf6cdaf980d11c43f432`, PE32
  i386, imports apenas `KERNEL32.dll` e `WS2_32.dll`. Baixado para
  `/tmp/opencode/t6-gsc-utils/t6-gsc-utils-v3.1.1.dll`; strings do bootstrapper
  confirmam `plugins`, `loadplugin <name>` e
  `loaded plugin "{}" ({}.dll)!`; CWD do bootstrapper é `/opt/plutonium`.
  Cópia de teste nativa em `/tmp/opencode/t6-native-src/plutonium-image` com
  `plugins/t6-gsc-utils.dll` (97 arquivos).
- Spikes nativos antigos em `/tmp/opencode/spikes/t6/` foram removidos no
  reboot do host; para o smoke nativo atual, `/opt/plutonium` foi extraído da
  imagem para `/tmp/opencode/t6-native-src/plutonium` (sem o symlink
  `storage/t6 -> /data`), com prefixo Wine em `/tmp/opencode/t6-native-prefix*`.
  Artefatos do smoke Docker: `/tmp/opencode/t6-docker-test/{compose.test.yml,
  docker_smoke.py,instances,shared,evidence}`; logs em `/tmp/opencode/
  t6-docker-{build,smoke}*.log`.

### 19.3 Resultados dos spikes

| ID | Validação | Status | Resultado / evidência |
|---|---|---|---|
| E1 | Wine headless | confirmado | `wine-12.0-rc2 (Staging)`; `WINEPREFIX` dedicado; `wineboot -i` exit 0 em ~6 s; bootstrapper T6MP/T6ZM e servidor rodam sem `DISPLAY`/`WAYLAND_DISPLAY`. Prefixo ~1,7 GB em `/tmp/.../prefix`; reutilizado entre execuções. |
| E2 | Xvfb | confirmado desnecessário | Execuções headless funcionaram sem X; não instalar Xvfb. |
| E3 | Wine/bibliotecas | confirmado | Host: Wine Staging 12.0-rc3; imagem Ubuntu 24.04 + i386 + `winehq-stable` `11.0.0.0~noble-1` (`wine-11.0`) construída e executada headless em B1. |
| E4 | `plutonium-updater-rs` | confirmado | v0.4.5; revisão 5369; 190 arquivos/477 MB completo. Com `-e storage/t4 -e storage/t5 -e storage/iw5 -e games/t4 -e games/t5 -e games/iw5` (prefixo `starts_with`): 52 arquivos/66 MB (`bin/*`, `games/t6mp.exe`, `games/t6zm.exe`, `storage/demonware`, `storage/t6` 26 arquivos, `cdn_info.json`). |
| E5 | Sintaxe bootstrapper | confirmado | `wine ./bin/plutonium-bootstrapper-win32.exe <t6mp\|t6zm> 'Z:\...\game-ro' -dedicated -lan +set net_port 4976 +exec .t6-runtime/active.cfg +map_rotate`; `+set fs_game mods/testmod` aceito (loga `fs_game is write protected`, mas aplica); `-key <valor>` aceito (tenta auth e loga `Sending heartbeat...`; `-lan` não envia). `+set key` é usado em batch antigo; usar `-key`. |
| E6 | Caminhos Windows/Linux | confirmado | CWD deve ser o diretório de instalação (`/opt/plutonium`); outro CWD falha (`executable "...\games\t6mp.exe" not found!`). Game dir via `Z:\...`; storage em `<install>/storage/t6`. |
| E7 | Storage efetivo | confirmado | `<install>/storage/t6` (symlink real para `/data` funciona). Baseline obrigatório: `raw/scripts/{mp,zm}/ranked.gsc`, `plutonium/*` (4), `zone/*.ff` (20) e, do T6ServerConfigs, `gamesettings/*.cfg` (30) + `recipes/mp/*.dsr` (14). Sem `gamesettings`, `execgts tdm.cfg` → `couldn't exec tdm.cfg` (mapa ainda carrega com defaults); com baseline, `execgts` aplica ajustes. Sem o storage baseline do updater o servidor não completa carga do mapa. |
| E8 | Symlinks | confirmado | Nativo e Docker B1: storage symlink (`/opt/plutonium/storage/t6 -> /data`), symlinks individuais de baseline, CFG (`active.cfg`), scripts compartilhados e heartbeat (`->` alvo `:ro`) funcionam. Symlinks para caminhos internos ficam pendurados no host (documentar). |
| E9 | Jogo somente leitura | confirmado | Nativo `game-ro` com `chmod -R a-w` e Docker B1 com bind `:ro` real em `/game`, `/config` e `/shared` (tentativas de escrita recusadas); `/opt/plutonium` sem escrita; `/data` gravável. |
| E10 | CFG via `+exec` | confirmado | `+exec .t6-runtime/active.cfg` resolve `/data/.t6-runtime/active.cfg -> /config/<cfg>` (inclusive alvo `:ro`). |
| E11 | `g_log` | confirmado | Caminho relativo a `/data/main/` (sem `fs_game`) ou `/data/<FS_GAME>/` (com `fs_game`); `g_log "logs/x.log"` → `<base>/logs/x.log`; `g_log "root.log"` → `<base>/root.log`; `console_{mp,zm}.log` também em `<base>/`. Diretório pai precisa existir. |
| E12 | `g_logSync 2` | confirmado | Heartbeats de 2 s aparecem imediatamente no log; `g_log` persiste e anexa entre reinícios. |
| E13 | Auto-load GSC MP/ZM | confirmado | `/data/scripts/t6_watchdog_heartbeat.gsc` carrega em MP e ZM (`GSC Executed "scripts/t6_watchdog_heartbeat::main()"` e `::init()`); `scripts/mp/*.gsc` e `scripts/zm/*.gsc` específicos; com `fs_game`, scripts do mod em `<fs_game>/scripts/` (inclui `mp/`) carregam; `raw/scripts` também carrega; fora de `scripts`/`raw` não há auto-load. |
| E14 | Heartbeat `LogPrint` | confirmado | GSC v3 (`main(){}` + `init(){ level thread ...; }`, loop `sequence++`, `LogPrint("T6_WATCHDOG_HEARTBEAT " + sequence + "\n")`, `wait 2`) grava `  0:00 T6_WATCHDOG_HEARTBEAT 1`. Sem guarda `level.<campo>` (v2 não iniciou a thread). |
| E15 | Heartbeat vazio/pós-mapa | confirmado | MP e ZM: heartbeats a cada 2 s sem jogadores; após RCON `map_rotate`, sequência reinicia em 1 e continua; `ShutdownGame:`/`InitGame:` presentes no log. |
| E16 | Marcadores de mapa | confirmado | Boot: `----` → 2× `InitGame:` → heartbeat 1. Troca: `ShutdownGame:` → 2× `----` → 2× `InitGame:` → heartbeat 1. Linhas CRLF. `ExitLevel` não aparece no g_log. |
| E17 | Congelamento com RCON | parcial/simulado | Não reproduzido congelamento real; estratégia: testes unitários com relógio falso (heartbeat parado, log ausente/truncado/rotacionado) e integração com GSC/log interrompido. |
| E18 | Encerramento gracioso | confirmado | RCON `quit` (UDP) → exit 0 em ~1,5 s com `ShutdownGame:` no g_log. `stdin "quit"` ignorado. `SIGTERM` mata em ~0,05 s com exit -15 sem `ShutdownGame`; `SIGINT` sai em ~0,1 s com código 58 sem `ShutdownGame`. Após saída, `wineserver`/`winedevice` podem levar ~5 s e saem sozinhos; `wineserver -k` limpa imediatamente. |
| E19 | IW4M-Admin | confirmado (2026-12-20) | **Teste real com IW4M-Admin `2026.11.23.2`** em ambiente descartável (admin nativo + `t6mp`/`t6zm` em Docker na rede `172.28.0.0/24`, gateway `172.28.0.1`, `LAN_MODE=1`, portas 1:1 `4976`/`4977`): `ManualLogPath` leu os dois logs; RCON pela porta publicada aceito com `Rcon from 172.28.0.1`; parser `Plutonium T6 Parser (2024)`; heartbeat ignorado sem erro de parse; comandos `help`/`fastrestart` pelo console do webfront (Owner) e `tell`/`status` aceitos; login do webfront (Client ID + senha) → HTTP 200, cookie e `/Console` 200; restart do admin com log existente recarregou MP/ZM e webfront; `copytruncate` do log MP (67.586 → 0 B, heartbeats no offset 0, evento pós-truncamento lido); admin parado → servidores `running/healthy`. Achados: bug SQLite de instalação limpa (issue #421; contorno: inicializar com `2026.2.4.1-prerelease` e sobrepor `2026.11.23.2` preservando `Configuration/IW4MAdminSettings.json` e `Database/Database.db`); `Webfront.BindUrl` ignora o host (`ListenAnyIP` → `*:1624`); ruído `Unobserved task exception ... IServiceProvider` do webfront/Blazor no log do admin. Limitação: sem cliente de jogo real (eventos via linhas `J;`/`say;` simuladas); ambiente/admin descartados após o teste. |
| E20 | Compartilhamento `:ro` | confirmado | Script compartilhado via symlink em `/data/scripts/` carrega; heartbeat via symlink para diretório `:ro` funciona. Entrypoint implementa `/shared/{scripts,mods/<nome>,gamesettings}` sem sobrescrever `/data` (testes unitários). Smoke nativo run8 (cenário `mod`, `FS_GAME=mods/t6probe`): script compartilhado da raiz e do mod executados (`T6_SHARED_SCRIPT_OK`/`T6_SHARED_MOD_SCRIPT_OK`), gamesettings linkado, log em `/data/mods/t6probe/logs/`. |
| E21 | Anúncio de portas | parcial (B2) | **Online (2026-12-20):** com `-key` real e `LAN_MODE=0`, MP e ZM apareceram em `https://plutonium.pw/api/servers` com o IP público de saída (CGNAT) e `port: 4976` (`net_port`), mesmo com portas publicadas remapeadas (`14977:4976/udp`, `14976:4976/udp`); ZM com `4976:4976/udp` também anunciou `4976`. O `hostname` é o nome registrado na chave (não `sv_hostname`; o Plutonium substitui o `sv_hostname` ao obter os dados da chave e o browser confia no Plutonium) e `game` segue a categoria da chave (`t6zm` mesmo rodando `t6mp`); `map`/`gametype`/`maxplayers` refletem a instância. O master anunciou só a porta 4976 (não 3074). Conclusão: online exige 1:1 (`NET_PORT:NET_PORT/udp`); remapeamento só em LAN. `NET_PORT` implementado (padrão 4976; faixa 1024–65535, exceto 3074) e Compose de exemplo com MP 4976 / ZM 4977 via `T6MP_NET_PORT`/`T6ZM_NET_PORT`, permitindo múltiplas instâncias online. Conexão externa/RCON externo não testados (sem IP público). Em LAN: bind UDP interno `0.0.0.0:<NET_PORT>` + `0.0.0.0:3074`; RCON pela porta publicada do Docker (`14976:4976/udp`) validado no smoke B1 (origem gateway bloqueada antes da whitelist e aceita após `rconWhitelistAdd`). |
| E22 | Desempenho/permissões | parcial | Linux nativo cache quente: primeiro heartbeat ~7,4 s (MP) e ~7,7 s (ZM) com symlink farm/prefixo existente; Docker B1 em Linux nativo: uid 1000, bind ext4 e named volume funcionais, healthcheck `healthy`, shutdown gracioso; benchmark formal de cache frio/quente não executado; host Windows/WSL2 sem validação prática de runtime. |
| E23 | Plugin `t6-gsc-utils` | confirmado | Release `v3.1.1` (`t6-gsc-utils.dll`, 8.859.136 bytes, SHA256 `3b1447de...f432`, PE32 i386). Instalado em `/opt/plutonium/plugins/t6-gsc-utils.dll` (`0444`, dir `0555`). Teste nativo (`/tmp/opencode/t6-gsc-utils-probe.log`, `EXIT=0`, run12) e smoke Docker B1 (smoke7, MP e ZM): log do supervisor exibe `loaded plugin "t6-gsc-utils" (t6-gsc-utils.dll)!` no início (linha 10 no Docker, antes da 1ª linha `Plutonium r5369 >`); script GSC de probe via `/shared/scripts/t6_gsc_utils_probe.gsc` chama `typeof(1)`, `structSet`/`structGet` e `jsonSerialize` e grava `T6_GSC_UTILS_OK` no game log de MP e ZM. |

### 19.4 Decisões e achados

- **Updater**: v0.4.5 com SHA256 fixado; `--exclude` é prefixo (`starts_with`);
  exclusão de T4/T5/IW5 reduz de 477 MB para 66 MB. No build, remover
  `plutonium-launcher-win32.exe` e `VibeCheck.exe` (somente cliente/launcher;
  não referenciados pelo bootstrapper ou pelo jogo) reduz o `/opt/plutonium`
  sem plugin para 52,6 MB (96 arquivos); com o plugin `t6-gsc-utils` v3.1.1
  (8.859.136 bytes), o total final é 61,5 MB (97 arquivos). `discord_game_sdk.dll` (3,15 MB),
  `steam_api64.dll` (299 KB) e `cdn_info.json` (21 KB) foram testados sem
  remoção em LAN (`/tmp/opencode/t6-native-smoke9.log`, todos os cenários OK) e
  permanecem na imagem (a remoção não foi testada em modo online);
  `storage/demonware` é necessário para serviços online e permanece.
- **T6ServerConfigs**: incorporado ao build (commit + SHA256 fixados) apenas
  `gamesettings/*.cfg` (sem `gamesettings_defaults (REFERENCE ONLY)`) e
  `recipes/mp/*.dsr`, mesclados em `/opt/plutonium/storage/t6.dist` (70 arquivos).
- **Plugin `t6-gsc-utils` (decisão 2026-12-20)**: plugin essencial incluído na
  imagem em `plugins/` (não em `storage/t6/plugins`), na release mais recente
  com asset binário `v3.1.1`, fixada por `ARG T6_GSC_UTILS_VERSION` e
  `ARG T6_GSC_UTILS_SHA256` no estágio `plutonium` do Dockerfile. O bootstrapper
  roda com CWD `/opt/plutonium` e carrega `plugins/t6-gsc-utils.dll`
  automaticamente (`loaded plugin "t6-gsc-utils" (t6-gsc-utils.dll)!` no início
  do log); `chmod -R a-w /opt/plutonium` deixa diretório `0555` e DLL `0444`.
  Nenhuma variável de ambiente nova, nenhum arquivo em `/data` e nenhuma cópia
  extra na camada runtime. Flags opcionais `-experimental-utils`/`-debug-utils`
  não são habilitadas. Validado em teste nativo e no smoke Docker em MP e ZM com
  probe GSC (`typeof`, `structSet`/`structGet`, `jsonSerialize`). Atualização =
  rebuild com novo `ARG` de versão/SHA256.
- **Baseline/symlink farm**: `/opt/plutonium/storage/t6 -> /data`; `/data` recebe
  symlinks individuais dos arquivos de `t6.dist` que não existirem em `/data`
  (nunca sobrescreve arquivo do usuário). `raw/scripts/{mp,zm}` e dirs pai criados
  automaticamente. Symlinks do host parecem quebrados (documentado).
- **CFG**: `/data/.t6-runtime/active.cfg -> /config/<SERVER_CFG>` (atualizado a
  cada start via tmp + `os.replace`). Aceitar `set dvar`/`seta`/etc. e também
  `dvar valor` sem `set` (estilo `dedicated.cfg`), comentários `//`, aspas duplas.
- **Validação de CFG (preflight)**: exigir `g_log` não vazio, `g_logSync 2`,
  `rcon_password` não vazio; rejeitar `g_log` absoluto, com `..`, drive/UNC ou
  escape de `/data/<fs_game|main>/`; normalizar `\` → `/`. Rejeitar também
  `set`/`seta`/`setu`/`sets rconWhitelistAdd|rconWhitelistRemove ...` (comandos,
  não dvars; o T6 ignora o `set` e a whitelist ficaria inativa).
- **Base de logs**: `/data/main/` (sem `FS_GAME`) ou `/data/<FS_GAME>/` (com
  `FS_GAME`, ex. `mods/testmod`); `g_log` relativo a essa base; criar diretório
  pai do log e a base antes de iniciar. Com `FS_GAME`, `console_{mp,zm}.log`
  também vão para a base do mod; heartbeat em `/data/scripts` continua carregando.
- **`FS_GAME`**: formato aceito `mods/<nome>` (segmento seguro `[A-Za-z0-9._-]+`);
  `+set fs_game <FS_GAME>`; aviso `fs_game is write protected` é inofensivo.
- **Porta `NET_PORT` e anúncio online (B2, 2026-12-20)**: `NET_PORT`
  configurável (padrão `4976`, faixa 1024–65535, exceto 3074) alimenta
  `+set net_port`, o RCON do supervisor (`127.0.0.1:<NET_PORT>`), o
  `status.json` e o log de início; validado por testes unitários e smoke Docker
  real com porta alternativa (`NET_PORT=4980`, `14980:4980/udp`, RCON
  loopback/host, parada graciosa e rejeição de `3074`). O master server anunciou a porta
  `net_port` e não a porta publicada remapeada; para online o host deve publicar
  `NET_PORT:NET_PORT/udp` (1:1), usando a mesma variável dos dois lados no
  Compose (`T6MP_NET_PORT`/`T6ZM_NET_PORT`, padrões `4976`/`4977`). Em LAN o
  remapeamento continua válido. Várias instâncias online no mesmo IP usam
  `NET_PORT` distintos.
- **Chave online no server browser (B2)**: o nome exibido na lista pública é o
  nome registrado na chave em `platform.plutonium.pw`, não `sv_hostname`. O
  `sv_hostname` do CFG é definido no início, mas o Plutonium o substitui ao
  obter as informações da chave, e o server browser confia nos dados do
  Plutonium, não no que o servidor informa. A categoria (`game`: `t6mp`/`t6zm`)
  também segue a chave; `map`, `gametype`, `maxplayers` e `revision` refletem a
  instância em execução. A API pública de consulta é
  `https://plutonium.pw/api/servers`. A chave não apareceu em `docker logs` nem
  em `docker inspect` (validado); ela fica visível em `argv`/`docker top` dentro
  do container.
- **RCON/whitelist nos exemplos (2026-12-20):** `docker-compose.example.yml`
  define a rede `t6net` com subnet `172.28.0.0/24` e gateway fixo
  `172.28.0.1`; `config-examples/t6mp.cfg` e `config-examples/t6zm.cfg` incluem
  `rconWhitelistAdd "127.0.0.1"` e `rconWhitelistAdd "172.28.0.1"`. O gateway
  cobre conexões originadas no host pela porta publicada (DNAT/hairpin); o DNAT
  do Docker preserva o IP de origem de jogadores externos/LAN, que continuam
  bloqueados pela whitelist, e o RCON segue exigindo senha. A mesma rede atende
  ao arranjo A de `docs/iw4madmin.md`. Não há arquivo de CFG compartilhado no
  repositório; apenas os CFGs de exemplo.
- **`rconWhitelistAdd`**: é **comando**, não dvar: deve ser
  `rconWhitelistAdd "IP"` sem `set`. O T6 ignora `set rconWhitelistAdd ...`
  (observado no B1: a whitelist ficava vazia e qualquer origem passava). Com a
  whitelist vazia, qualquer IP passa mediante senha; após o primeiro IP, somente
  os listados passam. Validado com `rcon_localhost_bypass 0` +
  `rconWhitelistAdd "127.0.0.1"`: 127.0.0.1 autorizado, 127.0.0.2 sem resposta;
  no smoke Docker, a porta publicada (origem = gateway) foi recusada até adicionar
  o IP do gateway e voltou a responder após restart. Supervisor envia RCON de
  127.0.0.1 (loopback), então `127.0.0.1` deve constar na whitelist quando
  `rcon_localhost_bypass 0`; o IP de origem do admin também.
- **RCON rate-limit / `rcon_localhost_bypass`**: `rcon_rate_limit` padrão 500 ms
  (faixa 0–10000; `0` desativa) limita comandos **por IP de origem**, inclusive
  loopback com `rcon_localhost_bypass 0`; IPs diferentes são independentes.
  `rcon_localhost_bypass` padrão é 1 (dispensa senha/whitelist/rate-limit em
  loopback); exemplos continuam com `0` + whitelist por segurança. Para o
  encerramento gracioso, o supervisor **reenvia `rcon quit` a cada 0,5 s** durante
  `STOP_GRACE_PERIOD` (`RCON_QUIT_RETRY=0.5`, opção `rcon_retry_interval`),
  parando quando o processo encerra; se o envio UDP falhar, registra aviso e usa
  o fallback. Não foi necessário alterar `rcon_rate_limit` dos CFGs de exemplo.
- **Encerramento**: supervisor tenta RCON `quit` primeiro (com retry de 0,5 s;
  gracioso, exit 0, `ShutdownGame:`); espera até `STOP_GRACE_PERIOD`; fallback
  `SIGTERM`/`SIGKILL` no grupo do processo + `wineserver -k`. `SIGINT` não é
  usado para gracioso.
- **Fim da vertente Windows Pro e suporte a host Windows via WSL2 (decisão
  2026-12-21):** a vertente Windows Pro (containers Windows) foi abandonada
  porque a imagem base Server Core é pesada demais; `windows/` e o
  `windows/AGENT_PROMPT.md` foram removidos. A única vertente passa a ser a
  imagem Linux, suportada em host Linux AMD64 (Docker Engine) e em host Windows
  via WSL2 com containers Linux (Docker Desktop backend WSL 2 + WSL Integration
  ou Docker Engine/Compose dentro do WSL2), mantendo projeto, jogo, `game/` e
  `instances/` no ext4 do WSL2 (`~/t6-server`), nunca em `/mnt/c`. Containers
  Windows, imagem nativa Windows e bind mounts diretos de `C:\`/`/mnt/c` para
  `/game`/`/data` continuam fora do escopo (desempenho e semântica de
  permissões/symlinks). `docs/linux-only.md` foi renomeado para
  `docs/hosts-e-desempenho.md` e reescrito; `README.md` da raiz virou o guia de
  início para os dois hosts; `troubleshooting.md`, `linux/README.md` e o Compose
  foram ajustados; `.gitattributes` fixa LF para evitar CRLF em checkouts
  Windows. A decisão anterior de 2026-12-20 (escopo Linux-only, vertente Windows
  Pro) fica substituída. **Pendência:** o guia de host Windows (WSL2) foi
  escrito e revisado estaticamente, mas ainda não foi executado em uma máquina
  Windows real neste ambiente.
- **B1 — build/smoke iniciais (2026-12-20)**: primeiro build falhou porque a base
  Ubuntu 24.04 já tem usuário/grupo `ubuntu` com uid/gid 1000; o Dockerfile agora
  remove o usuário/grupo 1000 existentes antes de criar `t6`. Build inicial OK:
  `t6-server:latest` (2,94 GB, imagem
  `sha256:c49439feb5965fab18ce761cbf472c40ef17de32367155a9b7462e770c1dfef8`),
  `REVISION=5369`, `WINE_VERSION=11.0.0.0~noble-1` (`wine-11.0`), `id -u` 1000.
  `check_image` do smoke: sem updater/arquivos BO2, 30 `gamesettings`, 14
  `recipes`, `/opt/plutonium/storage/t6 -> /data`, `/opt/plutonium` sem escrita,
  `/data` gravável. Smoke inicial (`/tmp/opencode/t6-docker-smoke5.log`):
  MP (bind `/data`) e ZM (named volume) simultâneos; healthcheck Docker e CLI
  `healthy`; uid 1000; `/game`, `/config` e `/shared` somente leitura (escrita
  recusada) e `/data` gravável; script compartilhado executado
  (`T6_DOCKER_SHARED_OK`); `gamesettings`/recipe aplicados (`tdm.cfg`,
  `zclassic`, `zm_classic_transit.cfg`); RCON loopback interno; RCON pela porta
  publicada recusado antes da whitelist (origem gateway) e aceito após
  `rconWhitelistAdd "<gateway>"` + restart; `docker stop` MP e ZM com exit 0 e
  log `servidor encerrado (gracioso); rc=0`; restart do MP preservou `/data` e
  gerou novo heartbeat; SIGKILL no processo Wine do ZM → log `processo
  encerrado inesperadamente rc=-9`, `RestartCount=1`, novo heartbeat `HEALTHY`;
  `compose down -v` deixou containers/volumes removidos. Observação: durante
  `STOPPING` o healthcheck retorna `unhealthy` (esperado); após parado, `docker
  inspect` pode mostrar `Health.Status=unhealthy` com `ExitCode=0`.
- **B1 — otimização de tamanho (2026-12-20)**: removidos
  `bin/plutonium-launcher-win32.exe` (11,2 MB) e `bin/VibeCheck.exe` (6,8 MB)
  no estágio de build; `chmod -R a-w /opt/plutonium` movido para o build antes
  do `COPY`, eliminando a camada de copy-up de ~70 MB. Novo build
  (`/tmp/opencode/t6-docker-build5.log`): `t6-server:latest` com ID
  `sha256:c1ac9eb379d82cecf5ddf973ff9f214b4a3bdd3327a947a94ab37abf04eb2e73`,
  **2,85 GB** (2.850.852.836 bytes; redução de ~88,7 MB); histórico com
  `COPY /opt/plutonium` 52,6 MB e camada de runtime de 17 B; `/opt/plutonium`
  final com 96 arquivos/52.618.538 bytes, `bin/` sem launcher/VibeCheck, todos
  os arquivos `r--r--r--`/`r-xr-xr-x` e `storage/t6 -> /data`. Smoke completo
  reexecutado (`/tmp/opencode/t6-docker-smoke6.log`, `EXIT=0`, evidências
  atualizadas em `/tmp/opencode/t6-docker-test/evidence/`): mesmos cenários
  aprovados (MP+ZM, healthcheck, `:ro`, RCON/whitelist com gateway
  `172.23.0.1`, `docker stop` exit 0, restart persistente, SIGKILL →
  `RestartCount=1`, `compose down -v`).
- **B1 — plugin `t6-gsc-utils` (2026-12-20)**: teste nativo prévio em cópia do
  Plutonium com `plugins/t6-gsc-utils.dll` (`/tmp/opencode/test_gsc_utils.py`,
  log `/tmp/opencode/t6-gsc-utils-probe.log`, run12): `EXIT=0`, supervisor com
  `loaded plugin "t6-gsc-utils" (t6-gsc-utils.dll)!`, game log com
  `T6_GSC_UTILS_OK` via script de probe em `/shared/scripts` (MP) e heartbeat
  normal. Integração no Dockerfile no estágio `plutonium` (download da release
  `v3.1.1`, `sha256sum -c`, cópia para `/opt/plutonium/plugins/`, antes do
  `chmod -R a-w`). Build final (`/tmp/opencode/t6-docker-build6.log`): imagem
  `t6-server:latest` ID
  `sha256:a470b24f426c74ec7ffe44a702eed0aa528508887c5e1988708729fddcd1288d`,
  **2,86 GB** (2.859.711.972 bytes; +8.859.136 bytes sobre a imagem sem plugin);
  camada `COPY /opt/plutonium` 61,5 MB; `/opt/plutonium` com 97 arquivos/
  61.477.674 bytes; `/opt/plutonium/plugins` `0555 root:root` e
  `t6-gsc-utils.dll` `0444 root:root`; `sha256sum` da DLL na imagem igual ao
  SHA256 fixado; `REVISION=5369`, `WINE_VERSION=11.0.0.0~noble-1`. Smoke Docker
  completo reexecutado (`/tmp/opencode/t6-docker-smoke7.log`, `EXIT=0`,
  evidências em `/tmp/opencode/t6-docker-test/evidence/`): `check_image` exige
  `plugins/t6-gsc-utils.dll` com SHA256 esperado e somente leitura; logs de MP
  e ZM com `loaded plugin "t6-gsc-utils" (t6-gsc-utils.dll)!` na linha 10
  (antes da 1ª linha `Plutonium r5369 >`); `T6_GSC_UTILS_OK` nos dois game logs
  via `/shared/scripts/t6_gsc_utils_probe.gsc`; demais cenários B1 (MP+ZM
  simultâneos, healthcheck, `:ro`, RCON/whitelist gateway `172.24.0.1`,
  `docker stop` exit 0, restart persistente, SIGKILL → `RestartCount=1`,
  `compose down -v`) aprovados. Imagem antiga sem plugin
  (`sha256:c1ac9eb3...`) removida com `docker image prune -f`; restou apenas
  `t6-server:latest` como imagem do projeto.
- **Rotação de log**: o jogo mantém fd append; `copytruncate` funciona (escritas
  seguintes no offset 0, sem buraco); rename externo deixa o jogo escrevendo no
  arquivo renomeado e não recria o caminho; unlink não recria. Documentar
  `copytruncate`; watchdog reseta offset em truncamento e troca de inode.
- **Watchdog**: lê somente bytes novos; no start abre no EOF (ignora heartbeats
  antigos do log persistente); ausência do arquivo → espera criação; marcadores
  `ShutdownGame:`/`InitGame:`; timeout monotônico; heartbeats antigos nunca
  contam. `STARTING` não trata `InitGame:` como mudança de mapa.
- **Healthcheck**: lê apenas `/run/t6/status.json`; `updated_at` renovado a cada
  ~1 s pelo supervisor; arquivo velho → unhealthy; Docker não reinicia só por
  `unhealthy` (documentado).
- **Prefixos/ambiente**: `WINEPREFIX=/run/t6/wineprefix` (camada do container;
  `wineboot -i` só na primeira vez por container, ~6 s); remover `DISPLAY`,
  `WAYLAND_DISPLAY`, `SERVER_KEY`, `SERVER_KEY_FILE` do ambiente do processo
  Wine; `WINEDEBUG=-all`.
- **Segredos**: `SERVER_KEY`/`SERVER_KEY_FILE` nunca logados; `-key` passado como
  argumento (visível apenas dentro do container); `runtime.json` 0600 contém
  `rcon_password` (não vai para status/logs/imagem). Preferir `SERVER_KEY_FILE`
  (Docker Secrets).
- **`-lan` vs `-key`**: `LAN_MODE=1` → `-lan` (ignora chaves com aviso);
  caso contrário exigir exatamente uma de `SERVER_KEY`/`SERVER_KEY_FILE`.
- **Testes sem Docker**: `__main__.py` aceita flags internas de caminhos
  (`--plutonium-dir`, `--data-dir`, etc.) usadas apenas por testes; entrypoint.sh
  não as passa. Testes unitários com `unittest` stdlib; integração nativa com
  Wine + arquivos reais do host.
- **Supervisor (implementação final)**: `wine`/`wineserver` resolvidos com
  `shutil.which(..., path=env.get("PATH"))`; spawn error publica
  `UNHEALTHY/spawn_error` com `exit_code=127` e retorna 1; crash publica
  `UNHEALTHY/process_exit` com `exit_code=rc` e retorna 1; timeouts publicam
  `startup_timeout`/`heartbeat_timeout`/`map_load_timeout` e retornam 1;
  `SIGTERM`/`SIGINT` → `STOPPING/signal` → RCON quit/fallback → exit 0.
- **Healthcheck (implementação final)**: CLI `--status-file` (padrão
  `/run/t6/status.json`) e `--max-age` (15 s); limite 64 KiB; `schema_version==1`;
  `updated_at_unix` finito, não futuro além de 5 s e idade <= `max_age`;
  `last_heartbeat` exigido em `HEALTHY`/`LOADING_MAP`; sucesso apenas em
  `STARTING|HEALTHY|LOADING_MAP`; uma linha de diagnóstico (stdout/stderr).
- **Shared (implementação final)**: `/shared/scripts` → symlinks em
  `/data/scripts` (nome reservado `t6_watchdog_heartbeat.gsc` ignorado no shared);
  `/shared/gamesettings` → symlinks em `/data/gamesettings`; `/shared/mods/<nome>`
  → diretório real gravável em `/data/mods/<nome>` com symlinks por arquivo;
  nunca sobrescreve arquivos reais existentes em `/data`.
- **Dockerfile/Compose (implementação final)**: runtime Ubuntu 24.04 + i386 +
  `winehq-stable` + `python3` + `tini` (sem Xvfb), usuário `t6` uid/gid 1000,
  `/run/t6` 0700, `a-w` em `/opt/plutonium` exceto o symlink `storage/t6`,
  `WINE_VERSION`/`REVISION` gravados; `EXPOSE 4976/udp` (padrão); `HEALTHCHECK
  --interval=30s --timeout=5s --start-period=60s --retries=3`. Compose de exemplo
  com MP (`T6MP_NET_PORT`, padrão `4976`: `4976:4976/udp` e `3074:3074/udp`) e
  ZM (`T6ZM_NET_PORT`, padrão `4977`: `4977:4977/udp` e `3075:3074/udp`), 1:1 nos
  dois lados (`NET_PORT` = porta publicada), `LAN_MODE=1` por padrão (bloco
  online/secrets comentado), `restart: unless-stopped`, `stop_grace_period: 30s`,
  `logging` json-file limitado (`10m` × 3) e binds `game/config/shared :ro` +
  `data` gravável.
- **B3 — IW4M-Admin real (2026-12-20)**: testado IW4M-Admin `2026.11.23.2`
  (asset `IW4MAdmin-2026.11.23.2.zip`, SHA256 `145d1b37...`) com .NET 10 no
  host e containers `t6mp`/`t6zm` descartáveis na rede `t6net`
  (`172.28.0.0/24`, gateway `172.28.0.1`), `LAN_MODE=1`, portas 1:1
  `4976`/`4977` publicadas. Admin nativo em `127.0.0.1:4976`/`4977`, logs do
  host em `ManualLogPath`, parser `Plutonium T6 Parser (2024)` nos dois campos e
  `Webfront.Enabled=true` (porta `1624`, `BindUrl` `http://127.0.0.1:1624`).
  Validado: inicialização/migração do banco; ambos os servidores monitorados;
  leitura incremental dos logs; RCON pela porta publicada com origem
  `Rcon from 172.28.0.1:<porta>` (gateway na whitelist dos CFGs de exemplo);
  heartbeat ignorado sem erros de parse; comandos `help`/`fastrestart`
  executados pelo console do webfront (Owner) registrados no log; login do
  webfront com Client ID `2` + senha do Owner `destroyer` (criado via linhas de
  log simuladas `J;`/`say;` com `!owner` e `!setpassword`, pois não havia
  cliente de jogo) → HTTP 200, cookie e `/Console` HTTP 200; restart do admin
  com log existente recarregou MP/ZM e o webfront; `copytruncate` do log MP com
  o admin rodando (log 67.586 → 0 B, heartbeats seguintes no offset 0 sem
  buraco, admin detectou novo PreConnect pós-truncamento); `SIGTERM` no admin →
  webfront fechou e `t6mp`/`t6zm` permaneceram `running/healthy` com heartbeats
  novos. Achados: instalação nova do `2026.11.23.2` falha no SQLite com
  `no such column "_ServerId"` (issue #421; contornado inicializando o banco
  com `2026.2.4.1-prerelease` e sobrepondo os arquivos do `2026.11.23.2`
  preservando `Configuration/IW4MAdminSettings.json` e `Database/Database.db`);
  o host do `Webfront.BindUrl` é ignorado (`ListenAnyIP` → `*:1624`); o log do
  admin registrou `Unobserved task exception ... IServiceProvider` do
  webfront/Blazor (ruído do admin, sem relação com heartbeat/parser);
  `StartIW4MAdmin.sh` perdeu `+x` após `unzip`; o webfront e o admin não têm
  cliente de jogo real (eventos de jogador simulados). Ambiente de teste, banco,
  zips e admin removidos após a validação (`/tmp/opencode/iw4madmin-{test,probe}`
  removidos; chave real em `/tmp/opencode/t6-online-test/server.key`
  preservada).
- **Testes (implementação final)**: 75 testes unitários em 5 módulos (+ suporte
  com Wine/Wineserver falsos e relógio controlável); smoke nativo
  `tests/integration/native_smoke.py` copia Plutonium por hardlink para cada
  instância, recusa `--work-dir` existente não vazio e mescla
  `gamesettings`/`recipes` do T6ServerConfigs.
- **Reestruturação do repositório (2026-12-20):** a pedido do usuário, todos os
  arquivos da vertente Linux (Dockerfile, `.dockerignore`, Compose, `src/`,
  `tests/`, `config-examples/`, `docs/`, `README.md` e este `PLAN.md`) foram
  movidos para `linux/`, que passa a ser o contexto de build e o diretório de
  trabalho autocontido (caminhos internos relativos preservados; testes
  continuam usando `Path(__file__).parents[2]`). A raiz passou a conter apenas
  `README.md` (visão geral), `.gitignore` comum e as pastas `linux/` e
  `windows/`; `windows/README.md` registra o escopo reservado da
  vertente Windows Pro (containers Windows, sem Wine), ainda sem implementação.

### 19.5 Pendências e bloqueios

- **B1 — resolvido em 2026-12-20:** o usuário passou a integrar o grupo
  `docker`; o build e o smoke Docker completo foram executados (detalhes em
  19.4/19.8). O primeiro build falhou porque a base Ubuntu 24.04 já possui
  usuário/grupo `ubuntu` com uid/gid 1000; o Dockerfile passa a removê-los antes
  de criar `t6`. O plugin `t6-gsc-utils` v3.1.1 também foi integrado, verificado
  por SHA256 e validado em MP e ZM no build/smoke finais (build6/smoke7).
- **B2 — parcialmente validado em 2026-12-20 (bloqueia E21 apenas na conexão
  externa):** o usuário forneceu uma chave real (categoria `t6zm`, usável também
  para `t6mp`; o browser agrupa pela chave) e o teste foi feito em
  `/tmp/opencode/t6-online-test/` com `LAN_MODE=0`,
  `SERVER_KEY_FILE=/run/secrets/t6_server_key` (`:ro`) e a imagem final. Sem IP
  público (host atrás de CGNAT, IP de saída compartilhado), validou-se a
  listagem em `https://plutonium.pw/api/servers`:
  - ZM com portas remapeadas (`14977:4976/udp`, `13075:3074/udp`) apareceu com
    o IP público de saída e `port: 4976` (porta interna), `map: zm_transit`,
    `gametype: zclassic`, `maxplayers: 4`, `game: t6zm`.
  - MP com portas remapeadas (`14976:4976/udp`, `13074:3074/udp`) apareceu no
    mesmo IP/porta 4976 com `map: mp_turbine`, `gametype: tdm`,
    `maxplayers: 8`; `game` permaneceu `t6zm` (categoria da chave) e o
    `hostname` foi o nome registrado na chave, não `sv_hostname`.
  - ZM com mapeamento 1:1 (`4976:4976/udp`, `3074:3074/udp`) também apareceu
    com `port: 4976`.
  - Tempo até aparecer na API: ~72–77 s; o servidor permaneceu `HEALTHY` e a
    chave não apareceu em `docker logs` nem em `docker inspect`.
  - O master anunciou apenas a porta 4976 (não há campo para 3074 na API).
  - **Conclusão (B2):** o master anuncia `net_port` (porta interna), então o
    modo online exige mapeamento 1:1; remapear a porta publicada só serve em
    LAN. Depois de B2, `NET_PORT` foi implementado (padrão 4976; faixa
    1024–65535, exceto 3074) para escolher outra porta 1:1 (p.ex. múltiplas
    instâncias online no mesmo IP: MP 4976, ZM 4977) e propagado ao Compose
    (`T6MP_NET_PORT`/`T6ZM_NET_PORT`), supervisor, `status.json` e docs.
    Continua pendente a conexão de jogadores externos e RCON externo, impossível
    de testar sem IP público/port forwarding.
- **B3 — concluído em 2026-12-20 (resolve E19):** IW4M-Admin `2026.11.23.2`
  real validado em ambiente descartável (detalhes/achados em 19.4 e checklist
  em `docs/iw4madmin.md`). Coberto: `ManualLogPath`, `g_log` único/`g_logSync 2`,
  `rconWhitelistAdd`/origem gateway, parser T6, heartbeat sem ruído, comandos
  RCON via console do webfront, login Owner, restart com log existente,
  `copytruncate` e servidores `HEALTHY` com o admin parado. Limitações: não
  houve cliente de jogo real conectado (eventos de jogador e criação do Owner
  via linhas `J;`/`say;` simuladas no log, não por um cliente T6); o webfront do
  admin escuta em todas as interfaces nesta versão (`BindUrl` host ignorado);
  instalação limpa exige o contorno do bug de SQLite (issue #421). Ambiente e
  admin descartados após o teste.
- **Validações complementares não bloqueantes:** reexecutar o ciclo
  `PLUTONIUM_CACHE_BUST`/rollback por tag (mecanismo documentado; o build inicial
  baixou a revisão 5369) e medir formalmente startup/carga de mapa em cache
  frio/quente. `map_rotate`→`LOADING_MAP`→`HEALTHY` foi validado no smoke nativo
  e em testes unitários; no smoke Docker a rotação de mapa não foi forçada.
  Possível redução adicional pequena (`discord_game_sdk.dll` 3,15 MB,
  `steam_api64.dll` 299 KB, `cdn_info.json` 21 KB) não foi testada em modo
  online; os arquivos permanecem na imagem.
  Do plugin `t6-gsc-utils`, foram exercitadas apenas `typeof`,
  `structSet`/`structGet` e `jsonSerialize`; as demais utilidades (`io::*`,
  `mysql::*`, `chat::*`, `int64::*`, `httpGet`) e as flags opcionais não foram
  testadas.
- **Host Windows (WSL2) — validado em 2026-12-21 (Docker Desktop backend WSL
  2):** executado em Windows build `26300.10251`, WSL `2.7.3.0`, Ubuntu
  `24.04.5 LTS` (ext4, 12 CPUs/11 GiB), Docker Desktop `4.103.0`/Engine
  `29.10.2`. T01–T13 executados (T09 com LAN externa `SKIP`): build (`862 s`, imagem
  `sha256:e6636a24...`), MP+ZM `HEALTHY`/`healthy`, plugin, estabilidade 60 s,
  volumes `:ro`/`:rw`, symlinks, RCON loopback e publicado, `map_rotate`
  (~2,0 s MP/~3,61 s ZM), stop gracioso (2 s), restart com persistência,
  recuperação pós-crash (11 s MP/17 s ZM, `die exitCode=1`) e acesso UNC pelo
  Windows. T09 teve regra de firewall criada e portas publicadas, mas LAN
  externa ficou `SKIP` (sem segundo dispositivo); T14 ficou `SKIP` (sem
  chave/IP público/port forwarding); T15 ficou `SKIP` (Docker Engine nativo no
  WSL2 não instalado). Achado não bloqueante: check T04 original contava 20
  `.ff` do baseline Plutonium em `storage/t6.dist/zone`; com exclusão do
  baseline, `BO2_FILES=0`/`BASELINE_FF=20` (guia corrigido). Relatório completo
  em `docs/validacao-windows.md` §8 e evidências em `/tmp/t6-win-evidence`.

### 19.6 Próximas ações

1. **B2 (restante):** quando houver IP público/port forwarding, validar a
   conexão de jogadores externos e RCON externo com `LAN_MODE=0` e mapeamento
   1:1 (`NET_PORT:NET_PORT/udp`; padrão `4976:4976/udp`, ou `4977:4977/udp` +
   `NET_PORT=4977`) — a listagem online já foi validada em 2026-12-20 (ver
   19.5). `NET_PORT` já está implementado para mais de uma instância online no
   mesmo IP ou se a porta padrão estiver ocupada.
2. **Validação com cliente de jogo real (não bloqueante para o núcleo):**
   conectar um cliente T6 em LAN (e depois externo, com B2) para validar
   eventos reais de join/chat/kill no IW4M-Admin e o fluxo in-game
   `!owner`/`!setpassword`/`!rt` → login no webfront (o B3 usou linhas de log
   simuladas para esses eventos).
3. **Opcional (não bloqueante):** validar rebuild com `PLUTONIUM_CACHE_BUST` e
   rollback por tag; medir cache frio/quente em Linux nativo.
4. **Fechamento:** com B2 externo concluído (ou aceito como limitação
   documentada), revisar os critérios da seção 17 e atualizar `PLAN.md`/README
   com as evidências finais (revisão/Wine da imagem, resultados online/admin).
5. **Host Windows (WSL2):** validado em 2026-12-21 com Docker Desktop backend
   WSL 2 (T01–T13; ver 19.5/19.8). Restam opcionais/não bloqueantes: Docker
   Engine nativo dentro do WSL2, LAN externa com segundo cliente, conexão
   online externa/RCON externo (B2) e `networkingMode=mirrored`.

### 19.7 Entregas das Etapas 2–6

| Etapa | Entregas | Estado |
|---|---|---|
| 2 — Estrutura e build | `Dockerfile` multi-stage (estágio `plutonium`: updater v0.4.5, T6ServerConfigs e plugin `t6-gsc-utils` v3.1.1 fixados por SHA256, baseline `t6.dist` com 70 arquivos, `REVISION`, remoção de launcher/VibeCheck e `a-w` aplicado no build; estágio `runtime`: Ubuntu 24.04/i386, `winehq-stable`, Python 3, `tini`, usuário `t6` 1000, `WINE_VERSION`, `EXPOSE`, `HEALTHCHECK`); `.dockerignore`; `.gitignore`. | Código completo; build/smoke Docker B1 validados (imagem 2,86 GB, revisão 5369, WineHQ Stable 11.0.0.0~noble-1; `/opt/plutonium` 97 arquivos/61,5 MB; plugin v3.1.1 em `plugins/`). |
| 3 — Entrypoint e isolamento | `src/entrypoint.sh` (umask, remove `DISPLAY`/`WAYLAND_DISPLAY`, `exec` supervisor via `tini`); `__main__.py` (flags internas de caminho para testes); `config.py` (envs operacionais, parser de CFG, validação de `g_log`/`g_logSync`/`rcon_password`, rejeição de `set rconWhitelistAdd/Remove`, `SERVER_KEY`/`SERVER_KEY_FILE`, `FS_GAME`, `NET_PORT` 1024–65535 exceto 3074); `prepare.py` (validação de `/game`/`t6.dist`/`/shared`, `/data`, baseline symlink farm sem sobrescrever, `active.cfg` atômico, heartbeat reservado, shared sem sobrescrever, criação do diretório do log, `wineboot -i` com marcador e sanitização de env, `runtime.json` 0600). | Completo e coberto por testes unitários/nativos/Docker B1. |
| 4 — Supervisor e recuperação | `supervisor.py` (processo em grupo próprio, sinais, RCON `quit` com reenvio a cada 0,5 s, fallback SIGTERM/SIGKILL + `wineserver -k`, timeout de spawn, códigos de saída, publicação de status, limpeza); `watchdog.py` (leitura incremental, EOF inicial, parcial, truncamento, inode, conteúdo antigo, marcadores de mapa, máquina de estados, timeout monotônico, snapshot); `status.py` (JSON atômico e payload); `healthcheck.py` (somente `status.json`). | Completo e coberto por testes unitários/nativos/Docker B1. |
| 5 — Integração e deployment | `docker-compose.example.yml` (MP/ZM, `NET_PORT` e portas 1:1 via `T6MP_NET_PORT`/`T6ZM_NET_PORT`, `:ro`, `data`, shared, envs, secrets comentados, `restart`, `stop_grace_period`, logging limitado); `config-examples/t6mp.cfg` e `t6zm.cfg` (`rconWhitelistAdd` sem `set`); `README.md`; `docs/iw4madmin.md`; `docs/hosts-e-desempenho.md`; `docs/troubleshooting.md`. | Arquivos completos; unit/nativo/Docker B1 validados; B2 parcial (listagem online validada; conexão externa pendente); admin real (B3) validado em 2026-12-20 (`2026.11.23.2`, ambiente descartável removido). |
| 6 — Testes e revisão | `tests/unit/{support,test_config,test_prepare,test_watchdog,test_status_healthcheck,test_supervisor}.py` (75 testes, incluindo `NET_PORT`); `tests/integration/native_smoke.py` (`mp`, `zm`, `mod`, `crash`); revisão de segurança/credenciais, organização, documentação e critérios. | Unitários 75 OK; nativo run8/run9 OK; plugin nativo run12 OK; smoke Docker B1 final (smoke7) OK, incluindo plugin em MP/ZM; `NET_PORT` validado em unitários e smoke Docker real com porta 4980; itens online/admin registrados. |

### 19.8 Testes e evidências

**Testes unitários (75, OK — 2026-12-20, inclui `NET_PORT`):**

```bash
python3 -m unittest discover -s tests/unit -v
# Ran 75 tests in ~2.9s — OK
```

Cobertura por módulo: `test_config.py` (25: parser de CFG, formas `set`/`dvar`,
comentários/aspas, `g_log` válido/inválido, `g_logSync`, `rcon_password`,
rejeição de `set`/`seta`/`setu`/`sets rconWhitelistAdd|rconWhitelistRemove`,
`LAN_MODE`, `SERVER_KEY`/`SERVER_KEY_FILE`, `FS_GAME`, `NET_PORT` incluindo
faixa/3074/roundtrip); `test_prepare.py` (12: symlink farm/idempotência/preservação de arquivo do
usuário, log base com `FS_GAME`, shared sem sobrescrita, entradas inválidas,
Wine ausente, chave online antes do `runtime.json`, substituição do heartbeat
reservado com aviso, escape de symlink no log, `wineboot` uma vez e env
sanitizado, falha do `wineboot` sem marcador); `test_status_healthcheck.py` (11:
ISO UTC, escrita atômica/modo/substituição de symlink, payload, estados
saudáveis, rejeição de `UNHEALTHY`/`STOPPING`/heartbeat inválido, arquivo
ausente, JSON/schema, tempos inválidos/desatualizado/futuro, arquivo > 64 KiB,
códigos de saída da CLI); `test_watchdog.py` (14: log antigo/heartbeats antigos,
arquivo ausente/parcial/longo, transição de mapa e reset de sequência, servidor
vazio, `copytruncate`, truncamento no mesmo inode, rename/novo inode, arquivo
recriado antigo, log removido após saudável, `stop` interrompe timeouts, caminho
não regular); `test_supervisor.py` (13: comando/ambiente do filho, RCON quit incluindo porta customizada, reenvio de `quit` a cada 0,5 s até aceite, parada graciosa por SIGTERM, fallback
após graça, saída inesperada rc 1, timeout de heartbeat/startup/mapa rc 1, erro
de spawn, argumentos/env sanitizados, ausência de senha em log, `+set net_port` customizado). Fake de
Wine/Wineserver em `support.py` com modos `healthy|crash|no_heartbeat|freeze|
map_change`.

**Integração nativa (Wine real + arquivos reais, sem Docker — run8):**

```bash
python3 tests/integration/native_smoke.py \
  --game-dir /home/destroyer/Downloads/t6-game-server \
  --plutonium-src /tmp/opencode/t6-native-src/plutonium \
  --wineprefix /tmp/opencode/t6-native-prefix7 \
  --work-dir /tmp/opencode/t6-native-run8 --keep
```

Resultado run8 (`/tmp/opencode/t6-native-smoke8.log`, `/tmp/opencode/
t6-native-run8`): `EXIT=0`, "TODOS OS CENÁRIOS PASSARAM".

- `mp`: HEALTHY (heartbeat seq 1), healthcheck ok, RCON `status` 250 bytes,
  `map_rotate` 167 bytes → `LOADING_MAP` observado → retorno a `HEALTHY` (seq 1)
  sem timeout; SIGTERM → `STOPPING`, exit 0, sem processos Wine remanescentes;
  restart da mesma instância com log persistente → HEALTHY (seq 1), SIGTERM
  gracioso.
- `zm`: HEALTHY (heartbeat seq 2), RCON `status` 250 bytes, SIGTERM gracioso.
- `mod`: `FS_GAME=mods/t6probe` + `/shared/scripts`, `/shared/mods/t6probe`,
  `/shared/gamesettings`; HEALTHY, healthcheck ok, RCON `status` 250 bytes
  (`mp_turbine`), log em `/data/mods/t6probe/logs/mod-native.log`; marcadores
  `T6_SHARED_SCRIPT_OK` e `T6_SHARED_MOD_SCRIPT_OK` presentes no game log;
  gamesettings compartilhado linkado; heartbeat em `/data/scripts`; SIGTERM
  gracioso.
- `crash`: HEALTHY e `SIGKILL` no processo Wine → supervisor rc=1,
  `UNHEALTHY/process_exit`, sem processos Wine remanescentes.

**Plugin nativo (run12, 2026-12-20):**

- Cópia nativa em `/tmp/opencode/t6-native-run12/plutonium` a partir de
  `/tmp/opencode/t6-native-src/plutonium-image` (Plutonium filtrado + `plugins/
  t6-gsc-utils.dll`), script de probe em `/tmp/opencode/t6-native-run12/shared/
  scripts/t6_gsc_utils_probe.gsc`, prefixo `/tmp/opencode/t6-native-prefix7`.
- Execução `/tmp/opencode/test_gsc_utils.py` (cenário MP): `EXIT=0`, heartbeat
  `HEALTHY`, supervisor com `loaded plugin "t6-gsc-utils" (t6-gsc-utils.dll)!`
  na linha 7, game log em `/tmp/opencode/t6-native-run12/plugin/data/main/logs/
  mod-native.log` com `T6_GSC_UTILS_OK` (e sem `T6_GSC_UTILS_FAIL`), encerramento
  gracioso exit 0, sem processos Wine remanescentes.

**Build e smoke Docker B1 (Linux nativo, 2026-12-20):**

- Docker Engine `26.1.5+dfsg1`, Compose `2.26.1-4`, usuário `destroyer` no grupo
  `docker`.
- Histórico: build inicial 2,94 GB → otimização sem launcher/VibeCheck
  (`/tmp/opencode/t6-docker-build5.log`) 2,85 GB (2.850.852.836 bytes, imagem
  `sha256:c1ac9e...`, `/opt/plutonium` 96 arquivos/52.618.538 bytes) → inclusão
  do plugin `t6-gsc-utils` v3.1.1.
- Build final OK (`/tmp/opencode/t6-docker-build6.log`): imagem
  `t6-server:latest`, ID
  `sha256:a470b24f426c74ec7ffe44a702eed0aa528508887c5e1988708729fddcd1288d`,
  **2,86 GB** (2.859.711.972 bytes; +8.859.136 bytes sobre a imagem sem plugin);
  `REVISION=5369`; `WINE_VERSION=11.0.0.0~noble-1` (`wine-11.0`). Camadas do
  Plutonium: `COPY /opt/plutonium` 61,5 MB e runtime 17 B (sem a cópia extra do
  `chmod`); `/opt/plutonium` final com 97 arquivos/61.477.674 bytes, sem
  `plutonium-launcher-win32.exe`/`VibeCheck.exe`, com
  `plugins/t6-gsc-utils.dll` (`0444`, diretório `plugins/` `0555`, `root:root`),
  demais arquivos somente leitura. `sha256sum` da DLL na imagem:
  `3b1447de429e36f0d3acb289d3c85223a5851a84828daf6cdaf980d11c43f432`.
- Teste em cópia nativa com remoção adicional de `discord_game_sdk.dll`,
  `steam_api64.dll` e `cdn_info.json` (`/tmp/opencode/t6-native-smoke9.log`,
  `EXIT=0`) passou em `mp`, `zm`, `mod` e `crash`; esses arquivos **não** foram
  removidos da imagem (a remoção não foi testada em modo online).
- `check_image` (smoke7): sem `plutonium-updater`, sem binários/zonas originais
  do BO2 (`*.ff`, `binkw32.dll`, `localization*.txt`), 30 `gamesettings/*.cfg` +
  14 `recipes/mp/*.dsr` (70 arquivos no baseline), `/opt/plutonium/storage/t6 ->
  /data`, `/opt/plutonium` sem escrita, `/data` gravável, `id -u` 1000,
  `plugins/t6-gsc-utils.dll` com SHA256 esperado e sem escrita na DLL.
- Smoke completo final (`/tmp/opencode/t6-docker-test/docker_smoke.py`,
  `/tmp/opencode/t6-docker-smoke7.log`, `EXIT=0`; evidências atualizadas em
  `/tmp/opencode/t6-docker-test/evidence/`): MP (bind `/data`) e ZM (named volume
  `t6zm_test_data`) simultâneos; healthcheck Docker e CLI `healthy`; uid 1000;
  `/game`, `/config` e `/shared` `:ro` reais (escrita recusada) e `/data`
  gravável; script compartilhado executado (`T6_DOCKER_SHARED_OK`);
  `gamesettings`/recipe aplicados (`tdm.cfg`, `zclassic`,
  `zm_classic_transit.cfg`); RCON loopback interno ok.
- **Plugin no smoke Docker:** logs de MP e ZM com
  `loaded plugin "t6-gsc-utils" (t6-gsc-utils.dll)!` na linha 10, antes da
  primeira linha `Plutonium r5369 >`; script
  `/shared/scripts/t6_gsc_utils_probe.gsc` chama `typeof`, `structSet`/
  `structGet` e `jsonSerialize` e grava `T6_GSC_UTILS_OK` em
  `evidence/game-mp.log` e `evidence/game-zm.log` (sem marcador de falha).
- **Whitelist RCON:** MP configurado com `rconWhitelistAdd "127.0.0.1"` recusou
  RCON pela porta publicada (origem = gateway `172.24.0.1` no smoke7;
  `172.23.0.1` no smoke6; sem resposta); após adicionar
  `rconWhitelistAdd "172.24.0.1"` e reiniciar o MP, RCON pela porta publicada
  respondeu (250 bytes). Confirmou que, após o primeiro IP, somente os listados
  passam.
- **Rate-limit RCON:** com `rcon_localhost_bypass 0`, o T6 aplica
  `rcon_rate_limit` (padrão 500 ms) por IP de origem inclusive loopback; o
  supervisor agora reenvia `rcon quit` a cada 0,5 s (`RCON_QUIT_RETRY=0.5`) até
  o processo encerrar, evitando `docker stop` forçado.
- `docker stop` MP e ZM: exit 0, log `servidor encerrado (gracioso); rc=0`,
  estado `STOPPING`, `ShutdownGame:` no game log, sem restart indesejado.
- Restart do MP preservou `/data` e gerou novo heartbeat; `SIGKILL` no processo
  Wine do ZM → log `processo encerrado inesperadamente rc=-9`, `RestartCount=1`,
  novo boot e `HEALTHY`; `compose down -v` removeu containers/volumes.
- Observação: durante `STOPPING` o healthcheck retorna `unhealthy` (esperado); o
  `docker inspect` pós-parada pode mostrar `Health.Status=unhealthy` com
  `ExitCode=0`. No smoke Docker não foi forçada rotação de mapa
  (`map_changes=0`); o fluxo `LOADING_MAP`/reset de sequência está coberto por
  testes unitários, run8 nativo e E15.

- **B2 online parcial (2026-12-20; `/tmp/opencode/t6-online-test/`,
  `/tmp/opencode/t6-online-zm.log`, `/tmp/opencode/t6-online-mp.log`,
  `/tmp/opencode/t6-online-zm-std.log`, evidências em
  `/tmp/opencode/t6-online-test/evidence/`):** imagem `t6-server:latest` com
  `LAN_MODE=0`, `SERVER_KEY_FILE=/run/secrets/t6_server_key` (`:ro`, chave de 32
  caracteres fora do repositório) e `sv_hostname` de teste
  `T6-B2-PROBE-{MP,ZM}`. Em todos os casos o container ficou `HEALTHY`, a chave
  não apareceu em `docker logs` nem em `docker inspect`, e a API pública
  (`https://plutonium.pw/api/servers`) listou o servidor com o IP público de
  saída (CGNAT) e `hostname` = nome registrado na chave (não o `sv_hostname`):
  - ZM com `14977:4976/udp` + `13075:3074/udp`: `port: 4976`, `game: t6zm`,
    `map: zm_transit`, `gametype: zclassic`, `maxplayers: 4`,
    `revision: 5369`.
  - MP com `14976:4976/udp` + `13074:3074/udp`: mesmo IP, `port: 4976`,
    `map: mp_turbine`, `gametype: tdm`, `maxplayers: 8`; `game` permaneceu
    `t6zm` (categoria da chave); apareceu ~72 s após o start.
  - ZM com `4976:4976/udp` + `3074:3074/udp`: listado em `port: 4976` (~77 s).
  - Logs com `Sending heartbeat...`/`Heartbeat successful.`, `InitGame:`,
    heartbeats GSC e plugin carregado; `-key` aceito.
  - **Conclusão:** o master anuncia `net_port` (porta interna), então online
    exige `4976:4976/udp`; remapear só funciona em LAN. Sem IP público (CGNAT),
    não foi possível testar conexão de jogadores externos, ping do master, RCON
    externo nem `3074/udp` externo.
- **Implementação e smoke de `NET_PORT` (2026-12-20):** `config.py` ganhou
  `parse_net_port` (padrão `4976`; 1024–65535; rejeita `3074`), propagado a
  `RuntimeConfig`, `status.json`, `+set net_port` e ao RCON do supervisor;
  `docker-compose.example.yml` usa `NET_PORT: "${T6MP_NET_PORT:-4976}"` /
  `"${T6ZM_NET_PORT:-4977}"` e a mesma variável nos dois lados de `ports`.
  Imagem reconstruída (`/tmp/opencode/t6-docker-build7.log`, estágio Plutonium
  em cache): `t6-server:latest` ID
  `sha256:113da983ba329507630f91a0e5c7982f960852f6d8cb0e1e11bd2fd2ece1bdaf`.
  Smoke focado em container real (`/tmp/opencode/t6-port-test/run_test.py`,
  `EXIT=0`, evidências em `/tmp/opencode/t6-port-test/evidence/`): MP
  `LAN_MODE=1`, `NET_PORT=4980`, rede `172.31.77.0/24`, `-p
  14980:4980/udp` + `-p 13080:3074/udp`; `status.json` `HEALTHY` com
  `net_port: 4980`; `docker port` 1:1; RCON loopback `4980` OK (250 bytes) e
  `4976` sem resposta; RCON por `127.0.0.1:14980` OK após whitelist do gateway
  `172.31.77.1`; log `porta=4980` e plugin carregado; `InitGame:` +
  `T6_WATCHDOG_HEARTBEAT`; `docker stop` exit 0 com `gracioso`; `NET_PORT=3074`
  falhou no preflight (rc=1, sem `runtime.json`). Validação de dezenas de
  testes: 75 unitários OK. O anúncio online com porta customizada não foi
  testado com chave real (B2 usou 4976; a porta anunciada segue `net_port`).
- **Itens não executados:** conexão de jogadores externos e RCON externo em modo
  online e uso externo de `3074/udp` (B2 restante; a listagem online já foi
  validada); anúncio online com `NET_PORT` diferente de 4976 (o smoke Docker
  com `NET_PORT=4980` validou bind, RCON, mapeamento 1:1 e parada em LAN);
  cliente de jogo real no IW4M-Admin (o B3 validou o admin `2026.11.23.2` com
  eventos de jogador simulados por linhas de log; ver 19.4/19.5); ciclo de
  rebuild com `PLUTONIUM_CACHE_BUST`/rollback e benchmark formal de cache
  frio/quente (não bloqueantes); utilidades do plugin `t6-gsc-utils` além de
  `typeof`/`structSet`/`structGet`/`jsonSerialize` e flags opcionais
  `-experimental-utils`/`-debug-utils`; Docker Engine nativo no WSL2 e
  `networkingMode=mirrored` (opcionais; a validação em Windows/WSL2 com Docker
  Desktop backend WSL 2 foi concluída em 2026-12-21 — ver abaixo).

- **Validação Windows/WSL2 (2026-12-21; Docker Desktop backend WSL 2):**
  ambiente Windows build `26300.10251`, WSL `2.7.3.0`, Ubuntu `24.04.5 LTS`
  (ext4, 12 CPUs/11 GiB), Docker Desktop `4.103.0`/Engine `29.10.2`
  linux/amd64. Evidências em `/tmp/t6-win-evidence`; relatório em
  `docs/validacao-windows.md` §8.
  - T01–T03: ambiente/ext4 OK; bind mount `:ro`/`:rw` OK; 75 testes unitários
    OK (`3.179 s`).
  - T04: build OK em `862 s`; imagem `sha256:e6636a24...`, `3868335431` bytes,
    `REVISION=5369`, Wine `11.0.0.0~noble-1`, plugin SHA
    `3b1447de...`/`444 root:root`, 30 gamesettings/14 recipes, sem
    launcher/updater. Check original `BO2_FILES=20` era baseline Plutonium em
    `storage/t6.dist/zone`; excluindo o baseline, `BO2_FILES=0`/`BASELINE_FF=20`
    (guia corrigido). Tamanho ~3,87 GB acima da referência Linux (~2,86 GB),
    não bloqueante e não investigado.
  - T05: MP/ZM `HEALTHY`/`healthy`, plugin carregado, `first_hb_delay`
    `10.3 s`/`10.1 s`; 60 s de estabilidade com seq `45`/`46` e
    `RestartCount=0`.
  - T06–T08: mounts `:ro`/`:rw`, uid/gid `1000`, symlinks de baseline/CFG/
    heartbeat OK; RCON loopback e portas publicadas responderam 250 bytes;
    `Rcon from 172.28.0.1`/`127.0.0.1` nos logs.
  - T09: `4976/4977/3074/3075` UDP publicados/escutando; regra de firewall
    `t6-server UDP` criada; IP LAN `10.160.197.13/24` (Wi-Fi `Public`);
    LAN externa `SKIP` por ausência de segundo dispositivo (só sonda local).
  - T10–T13: `map_rotate` MP ~2,0 s / ZM ~3,61 s; `docker stop` 2 s com exit 0
    e persistência; crash `SIGKILL` → `die exitCode=1` → restart automático
    (11 s MP/17 s ZM) com `/data` preservado; acesso UNC/logs/CFG pelo Windows
    OK (LF preservado). T13: console PowerShell exibiu acento como `inst�ncia`,
    arquivo permanece UTF-8/LF.
  - T14 `SKIP` (sem chave/IP público/port forwarding); T15 `SKIP` (Docker
    Engine nativo no WSL2 não instalado/testado). Pendências B2 externa e LAN
    externa continuam documentadas.

## 20. Riscos e limitações conhecidas

- **Hosts suportados:** host Linux AMD64 com filesystem Linux local (ext4/xfs)
  para `/game`, `/data`, `/config` e `/shared`, e host Windows via WSL2 com
  containers Linux e projeto/jogo/dados no ext4 do WSL2. Containers Windows,
  imagem nativa Windows, Wine no host e bind mounts de `C:\`/`/mnt/c` para
  `/game`/`/data` não são suportados (overhead de filesystem e semântica de
  permissões/symlinks). A validação prática em host Windows/WSL2 foi executada
  em 2026-12-21 com Docker Desktop backend WSL 2 (T01–T13; ver 19.5/19.8); o
  Docker Engine nativo no WSL2, a LAN externa com segundo cliente e a conexão
  online externa permanecem não executados/condicionais; ver
  `docs/hosts-e-desempenho.md` e `docs/validacao-windows.md`.
- WineHQ Stable `11.0.0.0~noble-1` (`wine-11.0`) foi validado na imagem Docker;
  o host de desenvolvimento usa Wine Staging 12.0-rc3 e divergências de
  comportamento entre versões podem existir.
- Rebuild com cache-bust e rollback por tag são mecanismos documentados, mas o
  ciclo completo não foi reexecutado após o build inicial.
- Congelamento real com RCON ativo é difícil de reproduzir; coberto por testes
  unitários com relógio falso e simulação de interrupção do heartbeat.
- **Remapeamento de porta em modo online não funciona (confirmado em B2):** o
  master anuncia `net_port`, então o host deve publicar
  `NET_PORT:NET_PORT/udp` (1:1); portas remapeadas (ex.: `4977:4976/udp` com
  `NET_PORT=4976`) só valem em LAN. `NET_PORT` é configurável (padrão 4976;
  exemplo usa MP 4976 e ZM 4977), permitindo várias instâncias online no mesmo
  IP com portas distintas.
- Docker Engine não reinicia container apenas por healthcheck `unhealthy`;
  limitação documentada, sem serviço externo nesta versão.
- Rotação por rename/remoção do `g_log` em execução não é suportada pelo jogo
  (fd append permanece no inode antigo); usar `copytruncate`.
- Symlinks internos em `/data` (`/opt/...`, `/shared/...`, `/config/...`) aparecem
  “pendurados” quando vistos do host; não removê-los manualmente.
- `g_log`/`g_logSync`/`rcon_password` definidos apenas no CFG principal; valores
  definidos via `exec`/`execgts` de outros arquivos ou comandos remotos não são
  analisados pelo preflight (limitação documentada).
- `rconWhitelistAdd`/`rconWhitelistRemove` são comandos, não dvars: `set
  rconWhitelistAdd ...` é ignorado pelo T6 e deixa a whitelist inativa; o
  preflight rejeita essa forma.
- Cada instância exige namespace de rede próprio (compose padrão). Com `NET_PORT`
  1:1 (padrão do exemplo), várias instâncias podem rodar online no mesmo IP
  usando portas distintas (ex.: MP `4976`, ZM `4977`). `network_mode: host`
  conflita na porta 3074 e não é suportado.
- `WINEPREFIX` efêmero consome ~1,7 GB em `/run/t6` por container; dimensione
  a camada gravável/tmpfs se usar `read_only: true`.
- **Plugin `t6-gsc-utils`:** versão fixada em `v3.1.1` (última release com asset
  binário; tags `v3.1.4`/`v3.1.1` apontam para o mesmo commit). Atualizações
  exigem alterar `T6_GSC_UTILS_VERSION`/`T6_GSC_UTILS_SHA256` e rebuild, pois a
  DLL é somente leitura na imagem e não há atualização em runtime. As funções
  verificadas em execução foram `typeof`, `structSet`/`structGet` e
  `jsonSerialize`; as demais utilidades (`io::*`, `mysql::*`, `chat::*`,
  `int64::*`, `httpGet`) não foram exercitadas nos testes. Flags opcionais
  `-experimental-utils`/`-debug-utils` não são habilitadas.
