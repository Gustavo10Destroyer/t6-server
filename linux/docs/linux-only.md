# Escopo Linux e desempenho do storage

Esta imagem é **Linux-only**: foi projetada, validada e é suportada em hosts
**Linux nativo (AMD64)** com Docker Engine e Docker Compose v2, usando
filesystem Linux local (ext4/xfs) para todos os volumes.

Hosts Windows com WSL2/Docker Desktop **não fazem parte do escopo** desta
imagem. A vertente para **Windows Pro**, com containers Windows e **sem Wine**,
fica em [../../windows/README.md](../../windows/README.md) (a desenvolver).

## Por que Linux-only

O servidor T6 roda como um processo Wine ligado à CPU e ao filesystem:

- lê o `WINEPREFIX` e os binários do Plutonium repetidamente;
- carrega `.ff` do BO2 (centenas de MB) a cada mapa;
- lê o game log incrementalmente e grava linhas com `g_logSync 2`;
- mantém milhares de pequenos arquivos em `/data` (symlinks do baseline,
  `players/`, `scripts/`, logs).

O jogo original **não é embutido na imagem** (por direitos autorais): `game/` é
montado de fora como bind `:ro`. Em ambientes com camada de compartilhamento de
filesystem (bind mounts de caminhos Windows via WSL2/Docker Desktop), a leitura
dos `.ff` e a execução do Wine ficam lentas demais, gerando timeouts de startup,
heartbeat e carregamento de mapa. Além disso, permissões uid/gid diferentes de
`1000` nesses binds podem impedir a escrita em `/data`.

O watchdog não distingue lentidão de travamento: se o primeiro heartbeat passar
de `STARTUP_TIMEOUT` (120 s), o heartbeat de `HEARTBEAT_TIMEOUT` (15 s) ou o mapa
de `MAP_LOAD_TIMEOUT` (60 s), o container é encerrado e reiniciado pelo Docker,
criando um ciclo de falhas.

## Layout recomendado (Linux nativo)

```text
/srv/t6-server/linux/            vertente Linux + docker-compose.yml
/srv/t6-server/linux/game/       arquivos originais do BO2 (:ro)
/srv/t6-server/linux/shared/     scripts/mods/gamesettings compartilhados (:ro)
/srv/t6-server/linux/instances/
  mp-1/config/server.cfg         (:ro)
  mp-1/data/                     gravável por uid/gid 1000
  zm-1/config/server.cfg         (:ro)
  zm-1/data/                     gravável por uid/gid 1000
```

- Use disco local ext4/xfs; evite NFS/SMB para `/data` e `/game` (locks,
  permissões e desempenho).
- Ajuste `chown -R 1000:1000 instances/*/data` (ou use named volumes).
- Use `docker-compose.example.yml` como base.
- Mantenha `/run/t6` no filesystem do container (efêmero, ~1,7 GB por container
  para o `WINEPREFIX`); não o mova para volumes lentos ou compartilhados.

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

Não use `network_mode: host` no Compose padrão: duas instâncias conflitam em
`3074/udp` e, se usarem o mesmo `NET_PORT`, também na porta do jogo/RCON.

## Desempenho: referência Linux nativo

Medições observadas em Linux nativo, cache quente (container Docker com
`/data` em bind ext4; `wineboot -i` inicial em `/run/t6`):

- `wineboot -i` inicial (uma vez por container): ~6 s.
- Primeiro heartbeat GSC após iniciar o jogo: ~7,4 s (MP) e ~7,7 s (ZM).
- Healthcheck Docker: transição para `healthy` em menos de 30 s após o boot.
- Resposta RCON e encerramento gracioso (`quit`): ~1–2 s.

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
- uso alto de CPU em processos de sincronização/filesystem (NFS/SMB, camadas de
  compartilhamento).

Nesses casos, mova `/data` e `/game` para disco Linux local (ext4/xfs) e aumente
os timeouts apenas como paliativo.

## Checklist rápido (Linux nativo)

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
