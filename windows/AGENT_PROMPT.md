# Prompt de implementação — vertente Windows Pro (containers Windows)

> **Para o agente:** você está trabalhando no repositório `t6-server`, em um host
> **Windows Pro**, e deve implementar a vertente `windows/` usando **containers
> Windows**. Leia este documento inteiro antes de editar qualquer arquivo. A
> vertente Linux (`linux/`) já está implementada e validada; use-a como
> referência de comportamento, não como código a ser copiado literalmente.
>
> O objetivo não é portar Wine para Windows. O servidor Plutonium T6 deve rodar
> **nativamente** dentro de um container Windows, sem Wine, sem WSL2 e sem
> container Linux.

## 1. Missão e limites

Entregar em `windows/` uma vertente autocontida, com:

- `Dockerfile` de container Windows e `.dockerignore`;
- imagem única para `t6mp` e `t6zm`, selecionados por `T6_MODE`;
- `docker-compose.example.yml` com MP e ZM;
- `src/` com entrypoint/supervisor/watchdog/healthcheck adaptados ao Windows;
- `config-examples/` com CFGs de MP e ZM;
- `tests/` com testes unitários e integração específicos do Windows;
- `docs/` com instalação, operação, troubleshooting e IW4M-Admin;
- `README.md` e `PLAN.md` próprios, atualizados com decisões e evidências.

**Não altere `linux/`** para “compartilhar” código ou caminhos, a menos que seja
uma correção independente e justificada. As duas vertentes devem continuar
separadas. Arquivos comuns só devem ir para a raiz quando forem realmente comuns
(hoje: `README.md` e `.gitignore`).

**Fora do escopo:** fazer o host Windows rodar a imagem Linux, usar WSL2 como
runtime do servidor, usar Wine, ou substituir o container Windows por um serviço
nativo fora de container. Se o host não suportar containers Windows compatíveis,
registre o bloqueio e peça decisão ao usuário; não troque silenciosamente de
plataforma.

## 2. Contrato funcional que deve ser preservado

A implementação Windows pode mudar nomes de caminhos internos, mas deve manter o
mesmo contrato operacional da vertente Linux:

- **Uma imagem para os dois modos.** `T6_MODE=t6mp|t6zm`; cada instância tem
  CFG, storage, logs e portas próprios.
- **Arquivos externos.** Arquivos originais do BO2 em volume somente leitura;
  CFGs externos em volume somente leitura; `/data` (ou equivalente Windows)
  persistente e gravável; `/shared` opcional e somente leitura.
- **Sem arquivos do jogo, chaves ou binários baixados no repositório.** O jogo,
  o Plutonium, o plugin e as dependências de build são baixados no build ou
  montados externamente.
- **Sem templating de CFG.** O CFG montado é a fonte de verdade para maprotation,
  gametype, `rcon_password`, `g_log`, `g_logSync`, whitelist etc.
- **Porta do jogo/RCON configurável.** `NET_PORT` padrão `4976`, faixa
  `1024–65535`, exceto `3074` (socket fixo da Demonware). Em modo online, a porta
  publicada deve ser igual à interna (`NET_PORT:NET_PORT/udp`), pois o master
  anuncia `net_port`.
- **Watchdog sem RCON.** O jogo grava um heartbeat GSC no game log; o watchdog lê
  o log incrementalmente e publica `status.json`. O healthcheck lê somente esse
  status.
- **RCON restrito.** Senha obrigatória, whitelist explícita e
  `rcon_localhost_bypass 0` nos exemplos. O supervisor usa RCON `quit` para
  encerramento gracioso; o fallback deve matar a árvore de processos.
- **Plugin.** `t6-gsc-utils` v3.1.1 em `plugins/t6-gsc-utils.dll`, carregado pelo
  Plutonium, com SHA256 fixado no build.
- **Recuperação.** `restart: unless-stopped` no Compose e saída não zero em
  falha; sem loop de restart dentro do container.
- **IW4M-Admin externo.** O admin lê o game log via `ManualLogPath` e usa RCON
  pela porta publicada; o IP de origem do admin deve estar na whitelist quando a
  whitelist estiver ativa.

### 2.1 Variáveis de ambiente

Mantenha os mesmos nomes e semântica (salvo justificativa documentada):

| Variável | Obrigatória | Padrão | Regra |
|---|---|---|---|
| `T6_MODE` | sim | — | `t6mp` ou `t6zm`. |
| `SERVER_CFG` | não | `server.cfg` | Apenas nome do arquivo no diretório de config. |
| `LAN_MODE` | não | `0` | `1/true/yes/on` → `-lan`; `0/false/no/off` → online com chave. |
| `SERVER_KEY` | online | — | Chave; mutuamente exclusiva com `SERVER_KEY_FILE`. |
| `SERVER_KEY_FILE` | online | — | Arquivo com a chave; forma preferida. |
| `NET_PORT` | não | `4976` | Inteiro `1024–65535`, exceto `3074`. |
| `FS_GAME` | não | — | `mods/<nome>` com `[A-Za-z0-9][A-Za-z0-9._-]*`. |
| `HEARTBEAT_TIMEOUT` | não | `15` | Segundos; `0 < valor <= 3600`. |
| `STARTUP_TIMEOUT` | não | `120` | Segundos; idem. |
| `MAP_LOAD_TIMEOUT` | não | `60` | Segundos; idem. |
| `STOP_GRACE_PERIOD` | não | `15` | Segundos; deve ser menor que o `stop_grace_period` do Compose. |

Nunca imprima `SERVER_KEY`/`SERVER_KEY_FILE` em logs, mensagens de erro,
`docker inspect` ou documentação. Prefira arquivo/segredo a variável de ambiente.

### 2.2 CFG e logs

O preflight deve continuar exigindo:

- `g_log` não vazio, **relativo** à base de storage (`data/main/` ou
  `data/<FS_GAME>/`), sem drive/UNC, `..`, segmentos vazios ou caracteres
  inválidos;
- `g_logSync 2` (gravação imediata para o watchdog);
- `rcon_password` não vazio;
- `rconWhitelistAdd` como comando (sem `set`); rejeitar
  `set rconWhitelistAdd ...`, que o jogo ignoraria.

O CFG ativo deve ser exposto ao jogo por um caminho estável e atômico
equivalente a `.t6-runtime/active.cfg`, apontando para o CFG montado. O diretório
pai do log e a base devem ser criados antes de iniciar o jogo.

O formato do heartbeat é uma linha de log comum:

```text
T6_WATCHDOG_HEARTBEAT <sequência>
```

O watchdog deve ignorar linhas desconhecidas, reconhecer `ShutdownGame:` e
`InitGame:` para transições de mapa e não confundir heartbeats antigos com
novos. `copytruncate` é o modo suportado de rotação; valide o comportamento no
Windows.

### 2.3 `status.json` e healthcheck

Mantenha o schema `schema_version: 1`, com pelo menos:

```text
state, reason, pid, exit_code, mode, net_port, log_path, timeouts,
started_at, started_at_unix, updated_at, updated_at_unix,
last_heartbeat, map_changes
```

Estados válidos: `STARTING`, `HEALTHY`, `LOADING_MAP`, `UNHEALTHY`, `STOPPING`.
Regras do healthcheck:

- lê **somente** o `status.json`;
- arquivo de até 64 KiB;
- `updated_at_unix` finito, não futuro além de 5 s e idade máxima de 15 s;
- `HEALTHY` e `LOADING_MAP` exigem `last_heartbeat`;
- sucesso apenas em `STARTING`, `HEALTHY` ou `LOADING_MAP`;
- uma linha de diagnóstico no stdout/stderr.

No Dockerfile, mantenha o equivalente a `--interval=30s --timeout=5s
--start-period=60s --retries=3`; confirme se `HEALTHCHECK` funciona no runtime
Windows escolhido. Se não funcionar, documente a limitação e proponha uma
alternativa, sem remover silenciosamente o requisito.

## 3. Fatos conhecidos da vertente Linux

Leia estes arquivos antes de projetar a versão Windows:

- `../linux/PLAN.md` — decisões, seções 5–17, achados 19.4/19.5 e riscos 20;
- `../linux/README.md` — contrato de uso, volumes, envs, CFG, RCON, testes;
- `../linux/Dockerfile` — downloads fixados, baseline, plugin, usuário,
  healthcheck e argumentos de build;
- `../linux/src/entrypoint.sh` e `../linux/src/t6-supervisor/*` — fluxo de
  preparação, supervisão, watchdog, status e healthcheck;
- `../linux/src/heartbeat.gsc` — GSC do heartbeat;
- `../linux/docker-compose.example.yml` — volumes, portas, envs, secrets,
  restart e rede;
- `../linux/config-examples/t6mp.cfg` e `t6zm.cfg` — CFGs de referência;
- `../linux/tests/unit/*` e `../linux/tests/integration/native_smoke.py` —
  casos de teste e comportamentos esperados;
- `../linux/docs/iw4madmin.md`, `linux-only.md` e `troubleshooting.md`.

### 3.1 Versões e downloads fixados

| Item | Versão/referência | Observação |
|---|---|---|
| `plutonium-updater-rs` | `v0.4.5` | Usar o asset Windows `plutonium-updater-x86_64-pc-windows-msvc.zip`; contém `plutonium-updater.exe`. SHA256 do zip baixado do release oficial em 2026-12-20: `cc1bca123f70df05b77b035d25d9be465e69495d9ee5cf951dd0cde63de394cc`. Confirme o asset/hash no release antes de fixar. |
| T6ServerConfigs | commit `6d3b313acab5b5e21d61277bd1d2f3b234dc4918` | `https://github.com/xerxes-at/T6ServerConfigs/archive/6d3b313acab5b5e21d61277bd1d2f3b234dc4918.tar.gz`; SHA256 `fbdfe587c85d6820c36d982f52ecb96e24944d6062aa0d5b57b5b38bf5d82061`. Extrair 30 `gamesettings/*.cfg` e 14 `recipes/mp/*.dsr`. |
| `t6-gsc-utils` | `v3.1.1` | `https://github.com/alicealys/t6-gsc-utils/releases/download/v3.1.1/t6-gsc-utils.dll`; SHA256 `3b1447de4293f0d3acb289d3c85223a5851a84828daf6cdaf980d11c43f432`. |
| Revisão Plutonium observada | `5369` | Registrada em `/opt/plutonium/REVISION` no build Linux. O updater baixa a revisão corrente; registre a revisão efetivamente usada. |

O updater Linux foi executado com:

```text
plutonium-updater -d <install> \
  -e storage/t4 -e storage/t5 -e storage/iw5 \
  -e games/t4 -e games/t5 -e games/iw5
```

Resultado esperado: 52 arquivos/~66 MB no download enxuto, incluindo `bin/*`,
`games/t6mp.exe`, `games/t6zm.exe`, `storage/demonware`, `storage/t6` (26
arquivos) e `cdn_info.json`. O baseline final da imagem Linux ficou com 70
arquivos: os 52 do updater + 30 `gamesettings/*.cfg` + 14 `recipes/mp/*.dsr`.
Confirme os mesmos caminhos e contagens no build Windows; se o updater Windows
tiver comportamento diferente, registre.

No Linux, a imagem final tem ~2,86 GB e `/opt/plutonium` com 97 arquivos/~61,5
MB. `plutonium-launcher-win32.exe` e `VibeCheck.exe` são removidos; o
`t6-gsc-utils.dll` fica em `plugins/` e é carregado automaticamente. Não copie o
updater para a imagem final.

### 3.2 Comportamento validado no Linux

Use estes resultados como referência de aceitação, não como garantia de que o
Windows se comporta igual:

- 75 testes unitários aprovados: `config`, `prepare`, `watchdog`,
  `status/healthcheck` e `supervisor`.
- Integração nativa com Wine e arquivos reais: MP, ZM, mod/`FS_GAME`, shared,
  crash e restart.
- Smoke Docker: MP e ZM simultâneos, binds `:ro`, named volume, healthcheck,
  RCON/whitelist, `docker stop` gracioso, restart pós-crash, persistência e
  plugin carregado em ambos.
- `NET_PORT=4980` em container real com `14980:4980/udp`: bind, RCON, mapeamento
  1:1, `docker stop` gracioso e rejeição de `NET_PORT=3074` no preflight.
- Listagem online (B2) validada com chave real: o master anuncia `net_port`
  (porta interna), então o modo online exige mapeamento 1:1. Conexão de
  jogadores externos/RCON externo não foi testada por CGNAT no ambiente Linux.
- IW4M-Admin `2026.11.23.2` validado com containers Linux: logs via
  `ManualLogPath`, RCON pela porta publicada, parser `Plutonium T6 Parser
  (2024)`, heartbeat ignorado sem ruído, console/webfront/login Owner, restart
  com log existente e `copytruncate`.
- Achados do admin que continuam relevantes: instalação limpa pode falhar no
  SQLite (issue #421; contornar inicializando com `2026.2.4.1-prerelease` e
  sobrepondo `2026.11.23.2` preservando config/banco), `Webfront.BindUrl`
  ignora o host e usa `ListenAnyIP`, e pode aparecer
  `Unobserved task exception ... IServiceProvider` do webfront/Blazor.
- A chave real usada nos testes Linux ficou fora do repositório e nunca foi
  logada. Não copie essa chave para o repositório Windows.

## 4. Primeiro passo no host Windows: reconhecimento

Antes de escrever o Dockerfile, colete e registre em `windows/PLAN.md`:

```powershell
Get-ComputerInfo | Select-Object WindowsProductName, WindowsVersion, OsBuildNumber, OsArchitecture
[System.Environment]::OSVersion.Version
docker version
docker info
docker context ls
Get-Service docker, com.docker.service -ErrorAction SilentlyContinue
Get-WindowsOptionalFeature -Online -FeatureName Containers, Microsoft-Hyper-V -ErrorAction SilentlyContinue
```

Confirme:

- o Docker está em modo **Windows containers** (`docker info` deve indicar
  `OSType: windows`);
- a edição/build do Windows Pro e a versão/base de container que podem ser
  usadas (process isolation normalmente exige compatibilidade de build;
  Hyper-V isolation pode permitir diferença, mas exige suporte e validação);
- se o runtime é Docker Desktop ou Docker Engine/containerd, e qual modo de
  isolamento está disponível;
- se `Containers` e, quando necessário, Hyper-V estão habilitados;
- espaço em disco e memória: imagens Windows e o jogo são grandes, e o volume
  de dados/logs fica fora da imagem;
- se os arquivos do jogo e CFGs estão em disco local NTFS, não em
  `\\wsl$`, SMB ou outro compartilhamento lento;
- se as portas UDP necessárias estão livres e se o firewall permite o teste;
- se há IW4M-Admin disponível no host ou em outro container para a validação
  opcional.

Teste a imagem base candidata **antes** de construir a imagem completa:

```powershell
docker run --rm <base-windows> cmd /c ver
docker run --rm --isolation=hyperv <base-windows> cmd /c ver   # se aplicável
```

Não fixe uma tag de base só porque ela existe no Linux; escolha uma base
compatível com o host e registre a decisão, o `OsBuildNumber` do host, a tag da
base e o modo de isolamento. Se a combinação não funcionar, documente o erro
exato e as alternativas (outra base/isolamento/host Windows Server) antes de
prosseguir.

## 5. Sequência de implementação recomendada

1. **Criar `windows/PLAN.md`** com ambiente, decisões, riscos e checklist.
2. **Criar o esqueleto** de `windows/` (Dockerfile, `.dockerignore`, Compose,
   `src/`, `config-examples/`, `tests/`, `docs/`, README). Atualize
   `windows/README.md`, que hoje é apenas um placeholder.
3. **Portar primeiro a lógica pura** de `config.py`, `watchdog.py`, `status.py`
   e `healthcheck.py`: validação de env/CFG, leitura incremental, heartbeat,
   estados, schema e regras de saúde. Esses módulos são os mais reutilizáveis;
   adapte caminhos e APIs POSIX e mantenha testes unitários.
4. **Implementar `prepare` no Windows**: validar jogo/config/shared/data,
   baseline do Plutonium + T6ServerConfigs, CFG ativo, heartbeat reservado,
   diretórios de log e `runtime.json` restrito. Decida entre symlink, junction,
   hardlink ou cópia para o baseline; teste idempotência, não sobrescrita de
   arquivos do usuário e visibilidade pelo jogo.
5. **Implementar o supervisor nativo**: montar o comando do
   `plutonium-bootstrapper-win32.exe`, criar processo/Job Object, acompanhar
   saída/exit code, publicar status, enviar RCON `quit`, aguardar o período de
   graça e matar a árvore de processos no fallback.
6. **Criar o Dockerfile Windows**: base compatível, downloads com SHA256,
   instalação apenas do runtime necessário, usuário/ACL de menor privilégio,
   entrypoint, `EXPOSE`, healthcheck e limpeza. Não inclua updater, Wine,
   `tini`, arquivos do jogo, chaves ou logs.
7. **Criar o Compose de exemplo** para MP e ZM: volumes `:ro` para jogo/config/
   shared, volume persistente para dados, portas 1:1, envs, secrets, restart e
   limites de log. Valide a sintaxe e o comportamento no Docker Windows; não
   copie cegamente a rede Linux com gateway fixo.
8. **Testar integração** em LAN primeiro (MP, ZM, mod/shared, plugin,
   persistência, stop, crash). Só depois testar online com chave, se houver
   ambiente/portas públicas.
9. **Validar IW4M-Admin** se disponível: log via caminho Windows, RCON pela
   porta publicada, whitelist do IP de origem e parser T6.
10. **Atualizar docs/PLAN** com evidências, limitações e pendências; revisar
    segurança e fazer o commit.

Faça commits pequenos e legíveis. Não avance para a próxima etapa sem registrar
o resultado da anterior.

## 6. Adaptações críticas Linux → Windows

| Área | Linux (referência) | O que fazer no Windows |
|---|---|---|
| Execução | `wine bin/plutonium-bootstrapper-win32.exe ...` | Executar o `.exe` diretamente, com CWD na instalação e caminho nativo do jogo. Remover `wine`, `WINEPREFIX`, `WINEDEBUG`, `wineserver`, `wineboot` e Xvfb. |
| Caminho do jogo | `Z:\...` por causa do Wine | Passar o caminho Windows real do volume (ex.: `C:\game`); testar espaços, acentos e separadores. |
| PID 1 / init | `tini` + `entrypoint.sh` | Usar entrypoint Windows (PowerShell/cmd ou executável) com tratamento de parada; testar `docker stop` e a árvore de processos. |
| Paths | `/data`, `/config`, `/game`, `/shared`, `/run/t6`, `/opt/plutonium` | Definir uma raiz explícita (ex.: `C:\t6\...`), atualizar `Paths`, preflight, Compose, CFG/docs e validar `g_log` relativo. Evitar misturar `/` POSIX com `C:\`. |
| Permissões | uid/gid 1000, `chmod`, `a-w` | Usar ACLs e usuário de container de menor privilégio; validar leitura de `:ro` e escrita em `data`. Não prometer uid 1000 no Windows. |
| Baseline | symlinks para `storage/t6.dist` | Escolher symlink/junction/hardlink/cópia; testar se o jogo resolve, se sobrevive a restart e se não sobrescreve arquivos do usuário. |
| Processos | `start_new_session`, `os.killpg`, `SIGTERM/SIGKILL` | Usar `creationflags`/Job Object e `taskkill /T /F` ou API equivalente; garantir que filhos do bootstrapper também sejam encerrados. |
| Parada | RCON `quit`, depois sinais | Mesma ordem: RCON `quit` repetido, espera, término gracioso, fallback forçado da árvore. Testar o que o Docker Windows realmente envia ao entrypoint. |
| Status | `os.replace`, `os.fchmod`, `fsync` de diretório | Revisar APIs indisponíveis ou diferentes no Windows; testar escrita atômica concorrente com o healthcheck e adicionar retry se necessário. |
| Watchdog | `st_dev`/`st_ino` para detectar rotação | Verificar se `st_ino` é confiável no Windows; se não, detectar por identidade/tamanho/conteúdo e testar truncamento/renomeação. |
| Logs | `copytruncate` | Testar truncamento com o arquivo possivelmente aberto pelo jogo; validar que o watchdog volta ao offset 0 e que o admin relê. |
| Rede | bridge Linux, gateway `172.28.0.1` | Usar a rede NAT do Docker Windows; **não copiar** gateway/subnet sem testar. Descobrir o IP de origem visto pelo RCON e ajustar a whitelist com o menor escopo possível. |
| Healthcheck | `HEALTHCHECK` no Dockerfile | Confirmar suporte no runtime Windows; testar `docker inspect .State.Health` e o comando dentro do container. |
| Segredos | Docker Secret em `/run/secrets/...` | Verificar o caminho de secrets em containers Windows; se usar arquivo/volume, mantenha-o fora do repositório e nunca logue o conteúdo. |
| Admin | Linux host lendo log e RCON | Adaptar `ManualLogPath` ao caminho Windows, validar RCON pela porta publicada e o IP de origem; os bugs do admin (`ListenAnyIP`, SQLite) não dependem do SO. |
| Testes | unittest, fake Wine, `native_smoke.py` | Reutilizar casos de lógica pura; criar testes de processo/container Windows. Não executar `native_smoke.py` como está: ele usa Wine e sinais POSIX. |

## 7. Comando nativo de referência

A versão Linux monta essencialmente:

```text
wine bin/plutonium-bootstrapper-win32.exe <t6mp|t6zm> <game-dir> -dedicated
  [-lan | -key <chave>]
  [+set fs_game mods/<nome>]
  +set net_port <NET_PORT>
  +exec .t6-runtime/active.cfg
  +map_rotate
```

No Windows, remova o `wine` e use o caminho nativo do diretório do jogo. Confirme
o formato exato dos argumentos com uma execução real; registre a linha de comando
**sem a chave** nos logs e evite expor a chave em processos/documentação. Se o
bootstrapper aceitar outra forma de passar a chave, prefira a mais segura; caso
contrário, use `SERVER_KEY_FILE`, limite o acesso ao processo e nunca imprima a
linha de comando completa.

## 8. Matriz mínima de validação

### Build e imagem

- [ ] `docker build` conclui em um host Windows Pro com containers Windows.
- [ ] A imagem final não contém Wine, `tini`, arquivos do jogo, chaves, logs ou
      o updater.
- [ ] `plugins/t6-gsc-utils.dll` está presente, com SHA256 correto e leitura
      apenas.
- [ ] Baseline do Plutonium/T6ServerConfigs está completo (contagens e arquivos
      esperados documentados).
- [ ] `docker inspect` mostra a imagem/base/isolamento esperados.

### Execução e saúde

- [ ] MP e ZM sobem simultaneamente com a mesma imagem, CFGs e volumes
      independentes.
- [ ] `status.json` aparece no caminho esperado com `schema_version: 1`.
- [ ] `docker inspect .State.Health` fica `healthy` dentro do período previsto.
- [ ] Heartbeat aparece no game log e o watchdog transita
      `STARTING` → `HEALTHY`.
- [ ] Troca de mapa (`map_rotate`) produz `LOADING_MAP` e volta a `HEALTHY` sem
      falso positivo.
- [ ] `FS_GAME=mods/<nome>` funciona e o log vai para a base correta.
- [ ] `/shared` (scripts, gamesettings, mods) é exposto sem sobrescrever dados
      do usuário.
- [ ] Plugin carregado no MP e no ZM; um script GSC de probe grava o marcador
      esperado no game log.

### RCON, portas e rede

- [ ] RCON por loopback dentro do container funciona (`quit` encerra de forma
      graciosa).
- [ ] RCON pela porta publicada funciona quando o IP de origem está na
      whitelist.
- [ ] RCON é recusado de IP não listado e com senha errada.
- [ ] `NET_PORT=4980` com `14980:4980/udp` funciona e `3074` é rejeitado no
      preflight.
- [ ] Mapeamento `NET_PORT:NET_PORT/udp` é 1:1; `network_mode: host` não é
      usado.
- [ ] Firewall/NAT do Windows não bloqueia o tráfego esperado.

### Ciclo de vida e persistência

- [ ] `docker stop` encerra graciosamente e não deixa processos órfãos.
- [ ] O fallback de parada funciona quando o RCON `quit` não responde.
- [ ] Matar o processo do jogo gera `UNHEALTHY/process_exit`, saída não zero e
      restart pelo Compose.
- [ ] Recriar o container preserva `/data` e o log; apenas o estado efêmero é
      descartado.
- [ ] Bind mounts `:ro` recusam escrita; `/data` é gravável.
- [ ] `copytruncate`/truncamento do log é recuperado pelo watchdog.
- [ ] Admin com log existente reinicia e relê o servidor (se disponível).

### Preflight e segurança

- [ ] CFG sem `g_log`, `g_logSync 2` ou `rcon_password` falha com mensagem
      segura.
- [ ] `SERVER_CFG` com caminho/`..`, `FS_GAME` inválido e `NET_PORT` inválido
      falham antes de iniciar o jogo.
- [ ] Modo online sem chave falha; chave não aparece em logs/`docker inspect`.
- [ ] Whitelist não fica vazia por acidente; `rconWhitelistAdd` não é usado com
      `set`.
- [ ] O container não roda como administrador sem justificativa; ACLs do host e
      do volume estão documentadas.
- [ ] Nenhum segredo, arquivo do jogo ou binário pesado foi commitado.

### Online e admin (opcionais, documentar se não executados)

- [ ] Com chave real e `LAN_MODE=0`, o servidor aparece na lista pública com o
      `net_port` correto.
- [ ] IW4M-Admin `2026.11.23.2` lê os logs via `ManualLogPath`, usa RCON e
      executa comandos; registrar parser, IP de origem e eventuais contornos.
- [ ] Se não houver IP público/port forwarding, registrar a limitação como no
      Linux (CGNAT) em vez de considerar falha da imagem.

## 9. Critérios de aceitação

A vertente Windows só está concluída quando:

1. `windows/` contém todos os arquivos necessários e está autocontida.
2. A imagem constrói e roda em host Windows Pro com containers Windows, sem
   Wine/WSL2/container Linux.
3. MP e ZM passam nos testes de execução, saúde, RCON, plugin, persistência,
   parada e recuperação descritos acima.
4. O contrato de envs, volumes, portas, CFG, status e healthcheck está
   documentado e testado.
5. `windows/README.md` e `windows/PLAN.md` registram ambiente, decisões,
   evidências, limitações e pendências.
6. Não há segredos, arquivos do jogo, logs, caches ou binários desnecessários no
   Git.
7. A vertente Linux continua funcionando e não foi alterada sem justificativa.

## 10. Dicas e armadilhas

- **Teste a base Windows primeiro.** A compatibilidade host/base/isolamento é o
  maior risco inicial; não gaste tempo portando o supervisor antes de provar que
  um container Windows trivial roda no host.
- **Não use WSL2 como atalho.** O servidor deve rodar no runtime Windows; WSL2
  é apenas uma ferramenta de desenvolvimento, não o alvo.
- **Não copie o Dockerfile Linux.** `apt`, `wine`, `tini`, `chmod`, `useradd` e
  scripts POSIX não existem ou não se aplicam ao container Windows.
- **Use exec form / entrypoint explícito.** Evite shell form para o processo
  principal; teste se o Docker Windows entrega o evento de parada ao entrypoint.
- **Cuidado com caminhos.** `os.path` no Windows usa `ntpath`; `g_log` continua
  relativo, mas os caminhos de mount e storage mudam. Teste `C:\...` e evite
  strings POSIX hardcoded.
- **Cuidado com APIs POSIX.** `os.fchmod`, `os.killpg`, `start_new_session`,
  `st_ino`, `fsync` de diretório e symlinks podem não existir ou ter semântica
  diferente. Adicione testes e fallbacks explícitos.
- **Teste o stop de verdade.** Não assuma que `docker stop` gera o mesmo sinal
  do Linux; valide o caminho gracioso e o fallback com um processo real.
- **Teste o healthcheck de verdade.** Confirme suporte no runtime e veja
  `docker inspect`; não confie apenas no `HEALTHCHECK` do Dockerfile.
- **Proteja a chave.** Evite `-key` visível em logs/processos quando possível;
  use segredo/arquivo, não commit, não `echo` e não coloque em mensagem de erro.
- **RCON no Windows.** Descubra o IP de origem real (NAT/gateway) e mantenha a
  whitelist mínima. Não copie `172.28.0.1` sem validar a rede Windows.
- **Logs e rotação.** O jogo pode manter o arquivo aberto; teste truncamento e
  releitura antes de documentar `copytruncate`.
- **Plugin.** Valide a DLL com SHA256, o carregamento no log e um script de probe
  em MP e ZM. Não versione a DLL.
- **Admin.** Se for testar IW4M-Admin, use uma instalação descartável, mantenha a
  chave/banco fora do repositório e descarte ao final. Lembre dos bugs já
  conhecidos (`ListenAnyIP`, SQLite, ruído do Blazor).
- **Evidências.** Salve logs e resultados em local fora do Git ou em arquivos
  sanitizados; `.gitignore` já cobre `*.log`, `instances/`, `game/`, `shared/`,
  binários e caches.

## 11. O que não fazer

- Não usar container Linux, WSL2 ou Wine como solução para o host Windows.
- Não incluir arquivos originais do BO2, chaves reais, CFG com segredo, DLLs,
  executáveis, imagens de container ou dependências pesadas no repositório.
- Não remover o healthcheck, o watchdog, a whitelist RCON ou o mapeamento 1:1
  “para simplificar”.
- Não alterar `linux/` para acomodar a vertente Windows.
- Não usar `set rconWhitelistAdd`, `rcon_localhost_bypass 1` ou whitelist vazia
  nos exemplos.
- Não expor o webfront do IW4M-Admin publicamente; a versão conhecida ignora o
  host do `BindUrl`.
- Não declarar a vertente concluída sem testar build, MP/ZM, stop/restart,
  healthcheck, plugin e RCON no host Windows real.

## 12. Entrega e registro

Ao concluir cada etapa, atualize `windows/PLAN.md` com:

- ambiente (edição/build do Windows, Docker/containerd, base e isolamento);
- decisões e justificativas;
- comandos executados e resultados;
- evidências (caminhos sanitizados, não segredos);
- limitações, riscos e pendências;
- diferenças conscientes em relação ao contrato Linux.

Atualize `windows/README.md` com instalação, requisitos, exemplos de Compose,
volumes, portas, RCON, logs e troubleshooting. Mantenha a raiz do repositório
enxuta e não adicione arquivos específicos da vertente Windows fora de
`windows/`.
