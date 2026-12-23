# Hosts suportados e desempenho do armazenamento

A imagem é um container **Linux AMD64** com Wine headless. Ela roda em:

- **Host Linux AMD64:** Docker Engine + Docker Compose v2, com os volumes em
  filesystem Linux local (ext4/xfs).
- **Host Windows:** WSL2 com Ubuntu e containers **Linux**, usando Docker
  Desktop (backend WSL 2 + WSL Integration) ou Docker Engine + Compose dentro
  do WSL2. Projeto, arquivos do jogo e dados devem ficar no filesystem Linux do
  WSL2 (ex.: `~/t6-server`), não em `C:\`/`/mnt/c`.

A validação registrada em [PLAN.md](../PLAN.md) foi executada em host Linux
AMD64. No Windows, o fluxo suportado usa o mesmo kernel Linux, o mesmo
filesystem ext4 (dentro do WSL2) e os mesmos containers; o guia de início está
no [README da raiz](../../README.md#começando-com-host-windows-wsl2).

## O que não é suportado

- **Containers Windows / imagem Windows nativa:** a vertente Windows Pro com
  containers Windows foi abandonada (imagens Server Core são pesadas demais).
  Não há pacote nativo nem Wine no host Windows.
- **Bind mounts diretos de `C:\`/`D:\` (`/mnt/c`, `/mnt/d`) para `/game` ou
  `/data`:** o compartilhamento de filesystem entre Windows e WSL2 (9p/virtiofs)
  é lento demais para o jogo, que lê `.ff` a cada mapa, mantém o log aberto e
  cria/consulta muitos arquivos pequenos em `/data`. Além disso, permissões
  uid/gid e criação de symlinks (usados pelo baseline, CFG ativo, heartbeat e
  `/shared`) podem falhar ou se comportar de forma diferente. Copie os dados
  para o ext4 do WSL2.
- **`network_mode: host`:** conflita portas entre instâncias (principalmente
  `3074/udp` e `NET_PORT/udp`). Use o mapeamento de portas do Compose.

## Por que armazenamento local importa

O servidor T6 roda como um processo Wine ligado à CPU e ao filesystem:

- lê o `WINEPREFIX` e os binários do Plutonium repetidamente;
- carrega `.ff` do BO2 (centenas de MB) a cada mapa;
- lê o game log incrementalmente e grava linhas com `g_logSync 2`;
- mantém milhares de pequenos arquivos em `/data` (symlinks do baseline,
  `players/`, `scripts/`, logs).

O jogo original **não é embutido na imagem** (por direitos autorais): `game/`
é montado de fora como bind `:ro`. Em filesystems de rede ou camadas de
compartilhamento (NFS/SMB, `/mnt/c`), a leitura dos `.ff` e a execução do Wine
ficam lentas demais, gerando timeouts de startup, heartbeat e carregamento de
mapa. O watchdog não distingue lentidão de travamento: se o primeiro heartbeat
passar de `STARTUP_TIMEOUT` (120 s), o heartbeat de `HEARTBEAT_TIMEOUT` (15 s)
ou o mapa de `MAP_LOAD_TIMEOUT` (60 s), o container é encerrado e reiniciado
pelo Docker, criando um ciclo de falhas.

## Layout recomendado

### Host Linux

```text
/srv/t6-server/linux/            imagem + docker-compose.yml
/srv/t6-server/linux/game/       arquivos originais do BO2 (:ro)
/srv/t6-server/linux/shared/     scripts/mods/gamesettings compartilhados (:ro)
/srv/t6-server/linux/instances/
  mp-1/config/server.cfg         (:ro)
  mp-1/data/                     gravável por uid/gid 1000
  zm-1/config/server.cfg         (:ro)
  zm-1/data/                     gravável por uid/gid 1000
```

- Use disco local ext4/xfs; evite NFS/SMB para `/data` e `/game`.
- Ajuste `sudo chown -R 1000:1000 instances/*/data` (ou use named volumes).
- Mantenha `/run/t6` no filesystem do container (efêmero, ~1,7 GB por container
  para o `WINEPREFIX`); não o mova para volumes lentos ou compartilhados.

### Host Windows (WSL2)

```text
~/t6-server/linux/               clone + docker-compose.yml (ext4 do WSL2)
~/t6-server/linux/game/          arquivos originais do BO2 copiados do Windows
~/t6-server/linux/shared/        recursos compartilhados opcionais
~/t6-server/linux/instances/     config (:ro) e data (gravavel por uid/gid 1000)
```

- Instale o WSL2 e mantenha o projeto em `~/t6-server` (ext4 dentro do `.vhdx`
  do WSL2). Para trazer os arquivos do jogo, copie uma vez de `/mnt/c/...` para
  `./game`.
- Acesse os arquivos pelo Explorer em
  `\\wsl$\Ubuntu\home\<usuario>\t6-server\linux` ou rode `explorer.exe .` no
  terminal do Ubuntu. Edite CFGs com finais de linha LF.
- `sudo chown -R 1000:1000 instances/*/data` funciona normalmente no ext4 do
  WSL2 (o usuário padrão do Ubuntu já é uid/gid 1000).
- **Docker Desktop:** use o backend **WSL 2** (`Settings > General > Use WSL 2
  based engine`) e habilite **WSL Integration** para o Ubuntu. O engine
  **Docker VMM** não faz bind mount de caminhos dentro do WSL (só de `C:\`),
  portanto não sirva para o layout recomendado.
- **Docker Engine dentro do WSL2:** instale `docker.io` +
  `docker-compose-v2` no Ubuntu e habilite `systemd` no WSL2. Para receber
  tráfego de outros dispositivos (LAN/online), use `networkingMode=mirrored` em
  `%UserProfile%\.wslconfig` (Windows 11) para que as portas publicadas fiquem
  acessíveis no host Windows; no Windows 10, prefira Docker Desktop para
  publicar as portas UDP.
- **Firewall:** libere as portas UDP de entrada no Windows Defender Firewall
  (ex.: `4976,4977,3074,3075`) e, em modo online, faça port forwarding de
  `NET_PORT/udp` no roteador.
- Recursos: o WSL2 usa memória dinâmica; para duas instâncias com folga,
  reserve memória/CPU em `%UserProfile%\.wslconfig` (ex.: `memory=8GB`,
  `processors=4`) e mantenha espaço livre no disco do WSL2 e no Docker Desktop.

## Rede e portas por instância

Cada instância T6 usa um container próprio, com namespace de rede próprio:

- Porta do jogo/RCON: `NET_PORT/udp` (padrão `4976`; inteiro `1024`–`65535`,
  exceto `3074`, que é o socket fixo da Demonware). O mesmo valor é passado ao
  jogo (`+set net_port`), usado pelo RCON do supervisor e publicado no host.
- O jogo também abre `3074/udp` internamente.
- Publique sempre a mesma porta nos dois lados (`NET_PORT:NET_PORT/udp`); o
  Compose de exemplo usa `T6MP_NET_PORT` (padrão `4976`) e `T6ZM_NET_PORT`
  (padrão `4977`): MP `4976:4976/udp` + `3074:3074/udp`; ZM `4977:4977/udp` +
  `3075:3074/udp`.
- Em modo online (`LAN_MODE=0`), o master do Plutonium anuncia `net_port`
  (a porta interna), não a porta publicada no host. Remapear
  (`4977:4976/udp` com `NET_PORT=4976`) só funciona em LAN. Para trocar a porta
  em online, mude `NET_PORT` e o mapeamento juntos (ex.: `T6ZM_NET_PORT=4980`),
  mantendo 1:1.
- Várias instâncias online no mesmo IP público funcionam com `NET_PORT`
  distintos (MP `4976`, ZM `4977`), cada uma 1:1.
- A API do master anuncia apenas `NET_PORT`; o uso externo de `3074/udp` não
  foi validado (mantido publicado por precaução).

## Desempenho: referência Linux nativo

Medições observadas em Linux nativo, cache quente (container Docker com
`/data` em bind ext4; `wineboot -i` inicial em `/run/t6`):

- `wineboot -i` inicial (uma vez por container): ~6 s.
- Primeiro heartbeat GSC após iniciar o jogo: ~7,4 s (MP) e ~7,7 s (ZM).
- Healthcheck Docker: transição para `healthy` em menos de 30 s após o boot.
- Resposta RCON e encerramento gracioso (`quit`): ~1–2 s.

### Benchmark de boot e reinício de mapa (WSL2, 2026-12-23)

Medição reproduzível com `tests/integration/boot_benchmark.py` e o GSC
`tests/integration/boot_benchmark.gsc` (`T6_BENCH_MAIN` em `main()` e
`T6_BENCH_INIT` em `init()`). O runner cria um projeto/containers temporários,
usa os mesmos mapas dos exemplos (`mp_turbine`/`tdm` e
`zm_transit`/`zclassic`), mede os marcos no game log e no `docker logs -t`, e
remove tudo ao final sem tocar no `docker-compose.yml`/`instances/` locais.
MP e ZM foram medidos isoladamente, com 1 execução descartada (warmup) e 5
execuções válidas por modo; cada boot frio recria o container (novo
`WINEPREFIX`).

Ambiente: Windows 10 Pro + WSL2 Ubuntu-24.04, Docker Desktop
`linux/amd64`, imagem `t6-server:latest` (`sha256:e6636a24...`).

| Medida | MP (`mp_turbine`) | ZM (`zm_transit`) |
|---|---:|---:|
| Boot frio: container start → `T6_BENCH_INIT` (mediana) | 23,37 s | 24,10 s |
| Boot frio: container start → `T6_BENCH_INIT` (média / faixa) | 23,49 s (23,03–24,20) | 24,49 s (23,40–26,66) |
| `wineboot -i` (mediana / faixa) | 14,00 s (13,7–14,3) | 14,60 s (14,1–16,9) |
| Processo spawn → `T6_BENCH_INIT` (mediana) | 9,16 s | 9,21 s |
| `InitGame:` → `T6_BENCH_INIT` (mediana) | 0,501 s | 0,870 s |
| `T6_BENCH_MAIN` → `T6_BENCH_INIT` (mediana) | 0,046 s | 0,098 s |
| Reinício de mapa (`map_rotate` RCON → novo `T6_BENCH_INIT`, mediana) | 1,80 s | 3,33 s |
| Reinício: RCON → `ShutdownGame:` (mediana) | 0,314 s | 0,316 s |
| Reinício: `ShutdownGame:` → novo `InitGame:` (mediana) | 0,986 s | 2,161 s |
| Reinício: novo `InitGame:` → novo `T6_BENCH_INIT` (mediana) | 0,496 s | 0,851 s |

Leitura dos resultados:

- O `init()` do script do usuário é executado cerca de 46 ms (MP) ou 98 ms (ZM)
  depois do `main()`, confirmando que a inicialização dos scripts é curta; a
  maior parte do boot ocorre antes do `InitGame:` (Wine/bootstrapper/engine).
- O boot frio inclui o `wineboot -i` (~14–15 s neste WSL2). A partir do spawn
  do processo, o servidor leva ~9,2 s até o `T6_BENCH_INIT` nos dois modos.
- O reinício de mapa via `map_rotate` é mais rápido que um boot completo:
  ~1,8 s (MP) e ~3,3 s (ZM). O ZM gasta mais tempo entre `ShutdownGame:` e o
  novo `InitGame:` (~2,16 s contra ~0,99 s do MP).
- Os números de boot frio no WSL2 são maiores que a referência Linux nativo
  acima, principalmente pelo custo do `wineboot -i`/overlay do Docker Desktop;
  use os mesmos mapas e o mesmo host para comparar versões.

Para reproduzir (dentro de `linux/`, com Docker, `t6-server:latest` e `game/`
reais):

```bash
python3 tests/integration/boot_benchmark.py --runs 5
```

O script usa `game/` (padrão desta árvore), `--warmup 1` e `--services mp zm` por
padrão; `--output /tmp/resultado.json` salva as amostras. Ele não usa o RCON do
supervisor nem altera o `runtime.json` dos containers locais.

Para medir no seu ambiente, use `docker inspect`/eventos e o
`updated_at`/`last_heartbeat` de `/run/t6/status.json`:

```bash
docker exec t6mp cat /run/t6/status.json | python3 -m json.tool
docker logs -t t6mp 2>&1 | grep -E 'estado:|heartbeat|pronto:'
```

Sinais de armazenamento lento demais:

- healthcheck em `STARTING` por mais de `STARTUP_TIMEOUT`, ou watchdog
  reportando `startup_timeout`/`heartbeat_timeout`/`map_load_timeout` logo após
  o boot;
- `map_load_timeout` recorrente durante trocas de mapa;
- uso alto de CPU em processos de sincronização/filesystem (NFS/SMB, `/mnt/c`).

Nesses casos, mova `/data` e `/game` para disco Linux local (ext4/xfs) — no
Windows, para o ext4 do WSL2 — e aumente os timeouts apenas como paliativo.

## Checklist rápido

### Host Linux

1. Host Linux AMD64 com Docker Engine e Compose v2; projeto em disco local
   ext4/xfs.
2. `/data` em bind local com `chown -R 1000:1000` ou named volume.
3. `/game`, `/config` e `/shared` em disco local, montados `:ro`.
4. Memória/CPU suficientes; `docker stats` sem swap constante.
5. Portas UDP publicadas por instância, sem `network_mode: host`.
6. `docker inspect --format '{{json .State.Health}}' <container>` mostrando
   `healthy` após o boot.
7. Testar `docker stop` e confirmar saída `0`/estado `STOPPING` e ausência de
   processos Wine remanescentes (`docker top`).

### Host Windows (WSL2)

1. WSL2 com Ubuntu em modo 2 (`wsl -l -v`) e projeto em `~/t6-server` (ext4).
2. Docker Desktop com backend WSL 2 + WSL Integration **ou** Docker Engine +
   Compose dentro do WSL2 com `systemd` habilitado.
3. `game/`, `instances/` e `shared/` dentro do WSL2 (nunca `/mnt/c`).
4. `docker compose ps` e healthcheck `healthy` dentro do terminal Ubuntu.
5. Firewall do Windows liberando as portas UDP; `networkingMode=mirrored`
   (Docker Engine no WSL2) ou Docker Desktop para acesso externo.
6. `docker stop` gracioso e logs acessíveis via `explorer.exe .` ou `\\wsl$`.
