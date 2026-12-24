# t6-server

Servidor dedicado de **Call of Duty: Black Ops II (Plutonium T6)** em Docker, para Multiplayer (`t6mp`) e Zombies (`t6zm`). A imagem é Linux AMD64 e roda em host Linux ou em Windows através do WSL2. Cada instância tem configuração, dados, logs e portas próprios.

## Estrutura de pastas

A estrutura de exemplo já está no repositório:

```text
t6-server/
├── README.md
├── AGENTS.md
├── .gitattributes
├── .gitignore
└── linux/
    ├── Dockerfile
    ├── docker-compose.example.yml
    ├── config-examples/
    │   ├── t6mp.cfg
    │   ├── t6zm.cfg
    │   ├── base_dedicated_mp.cfg
    │   └── base_dedicated_zm.cfg
    ├── demos/
    │   ├── mp-1/
    │   └── zm-1/
    ├── game/
    ├── instances/
    │   ├── mp-1/
    │   │   ├── config/
    │   │   └── data/
    │   ├── zm-1/
    │   │   ├── config/
    │   │   └── data/
    │   └── iw4madmin/
    │       ├── Configuration/
    │       ├── Database/
    │       ├── Localization/
    │       ├── Log/
    │       └── Plugins/
    ├── secrets/
    ├── shared/
    │   ├── scripts/
    │   ├── gamesettings/
    │   └── mods/
    ├── scripts/
    ├── src/
    ├── docs/
    └── tests/
```

| Caminho em `linux/` | Conteúdo |
|---|---|
| `instances/<id>/config/` | `server.cfg` e `base_dedicated_<mp\|zm>.cfg` da instância. |
| `instances/<id>/data/` | Dados persistentes: logs, scripts, gamesettings, recipes e mods. |
| `instances/iw4madmin/` | Configuração e banco do IW4M-Admin quando o perfil `admin` é usado. |
| `demos/<id>/` | Gravações de demo da instância, acessíveis fora do container. |
| `game/` | Cópia reduzida dos arquivos originais do BO2. |
| `shared/` | Scripts, gamesettings e mods opcionais compartilhados entre instâncias. |
| `secrets/` | Arquivos de chave do Plutonium para o modo online. |
| `config-examples/` | Modelos de CFG e bootstrap do IW4M-Admin. |
| `scripts/` | Deploy do jogo, inicialização do banco do admin e limpeza de demos. |
| `src/` | Entrypoint, supervisor, watchdog e healthcheck. |
| `docs/`, `tests/` | Documentação e testes. |

As pastas de runtime (`instances/`, `demos/`, `game/`, `shared/` e `secrets/`) são versionadas apenas com arquivos `.gitkeep`. Tudo que for colocado nelas localmente, incluindo CFGs preenchidos, dados de jogo, demos e chaves, fica ignorado pelo Git.

## Requisitos

- Docker Engine com Docker Compose v2.
- Host Linux AMD64 ou Windows com WSL2 e containers Linux.
- Uma instalação legal do Call of Duty: Black Ops II para PC, usada como origem dos arquivos do servidor.
- Portas UDP livres. No exemplo: `4976/udp` e `3074/udp` para MP; `4977/udp` e `3075/udp` para ZM.
- Espaço em disco para a imagem, o cache de build, os dados das instâncias e logs.

Os arquivos do jogo não são baixados nem incluídos na imagem. O script `scripts/deploy_game.py` copia apenas `binkw32.dll`, arquivos de localização e os fastfiles de MP/ZM.

## Início rápido

Os comandos abaixo são executados dentro de `linux/`. No Windows, use o terminal do Ubuntu no WSL2 e mantenha o projeto em `~/t6-server`, não em `C:\`.

### 1. Preparar o Compose e os CFGs

```bash
git clone https://github.com/Gustavo10Destroyer/t6-server.git
cd t6-server/linux
cp docker-compose.example.yml docker-compose.yml
cp config-examples/t6mp.cfg instances/mp-1/config/server.cfg
cp config-examples/base_dedicated_mp.cfg instances/mp-1/config/
cp config-examples/t6zm.cfg instances/zm-1/config/server.cfg
cp config-examples/base_dedicated_zm.cfg instances/zm-1/config/
```

### 2. Copiar os arquivos do BO2

```bash
python3 scripts/deploy_game.py /caminho/para/bo2
```

No Windows/WSL, o caminho pode apontar para o disco do Windows:

```bash
python3 scripts/deploy_game.py "/mnt/d/SteamLibrary/steamapps/common/Call of Duty Black Ops II"
```

Use `--dry-run` para simular. O script se recusa a substituir um `game/` com arquivos sem `--force`.

### 3. Editar os CFGs

Edite `instances/mp-1/config/server.cfg` e `instances/zm-1/config/server.cfg`. O mínimo a conferir é:

```cfg
set sv_hostname "Meu Servidor"
set g_log "logs/t6mp.log"
set g_logSync 2
set rcon_password "TROQUE-ESTA-SENHA"
set rcon_localhost_bypass 0
rconWhitelistAdd "127.0.0.1"
rconWhitelistAdd "172.28.0.1"
set sv_maprotation "execgts tdm.cfg map mp_turbine"
```

Para ZM, use um log próprio (por exemplo `logs/t6zm.log`) e uma rotação ZM, como `execgts zm_classic_transit.cfg map zm_transit`.

- `g_log` deve ser único por instância e `g_logSync 2` é obrigatório para o watchdog.
- `rcon_password` não pode ficar vazio.
- `rconWhitelistAdd` é um comando, não um dvar; não coloque `set` antes.
- `172.28.0.1` é o gateway fixo da rede `t6net` do Compose de exemplo. Ajuste os IPs da whitelist se usar outra rede.
- O `base_dedicated_<modo>.cfg` fica junto do `server.cfg`; o supervisor copia esse arquivo para `/data` no início.

### 4. Ajustar permissões

O container roda com uid/gid `1000`. Em Linux ou WSL:

```bash
sudo chown -R 1000:1000 instances/mp-1/data instances/zm-1/data demos
```

`game/`, `instances/*/config/` e `shared/` precisam apenas ser legíveis.

### 5. Construir, subir e verificar

```bash
docker compose config --quiet
docker compose up -d --build
docker compose ps
docker inspect --format '{{.State.Health.Status}}' t6mp t6zm
docker compose logs -f --tail=100 t6mp
```

O primeiro boot cria o prefixo Wine e leva alguns segundos até o primeiro heartbeat. Quando os containers estiverem `healthy`, os logs do jogo estarão em:

```text
instances/mp-1/data/main/logs/t6mp.log
instances/zm-1/data/main/logs/t6zm.log
```

Para adicionar outra instância, duplique `instances/<id>/` e `demos/<id>/`, crie um serviço no Compose com `container_name`, `NET_PORT`, log e portas UDP próprios, e ajuste o CFG. Nunca compartilhe `data/` entre instâncias.

## Operação

```bash
docker compose stop
docker compose up -d
docker compose ps
docker compose logs --tail=100 t6zm
```

As demos ficam em `demos/<id>/`, montadas em `/data/demos` com escrita liberada. O serviço `demos-prune` remove arquivos `.demo`, `.data` e `.json` com mais de 14 dias; para testar sem apagar:

```bash
python3 scripts/prune_demos.py --root demos --days 14 --dry-run --verbose
```

Se o host usar firewall, libere as portas UDP necessárias. Exemplo com `ufw`:

```bash
sudo ufw allow 4976/udp
sudo ufw allow 3074/udp
sudo ufw allow 4977/udp
sudo ufw allow 3075/udp
```

No Windows, a regra equivalente pode ser criada no PowerShell como Administrador:

```powershell
New-NetFirewallRule -DisplayName "t6-server UDP" -Direction Inbound -Action Allow -Protocol UDP -LocalPort 4976,4977,3074,3075
```

## Modo online

O exemplo sobe em LAN (`LAN_MODE=1`). Para o modo online:

1. Gere uma chave em `platform.plutonium.pw` e salve o arquivo em `secrets/<id>.key`, fora do Git.
2. No `docker-compose.yml`, use `LAN_MODE: "0"`, adicione `SERVER_KEY_FILE: /run/secrets/<nome>` ao serviço e declare o segredo no serviço e no topo do Compose.
3. Publique `NET_PORT:NET_PORT/udp` em 1:1. O master anuncia a porta interna, não uma porta remapeada.
4. Configure port forwarding no roteador para a porta `NET_PORT/udp`. O host precisa de IP público e a porta deve estar liberada no firewall.

Nunca versione chaves, `secrets/` ou CFGs com senhas reais. Detalhes em [linux/README.md](linux/README.md#modo-online-master-server).

## IW4M-Admin opcional

O Compose de exemplo inclui os serviços do perfil `admin`:

```bash
python3 src/iw4madmin_config.py
docker compose --profile admin up -d
curl -fsS http://127.0.0.1:1624/api/information/stats >/dev/null && echo WEBFRONT_OK
```

O gerador atualiza `instances/iw4madmin/Configuration/IW4MAdminSettings.json` com modo `0600` e mantém `Servers` sincronizado com o Compose. O serviço `iw4madmin-db-init` prepara o SQLite antes do admin.

Para usar comandos e recursos da GameInterface, mantenha `set sv_iw4madmin_integration_enabled 1` no CFG e o admin em execução. Se não usar o IW4M-Admin, defina `0`. Para parar apenas o admin:

```bash
docker compose stop iw4madmin
```

Mais informações em [linux/docs/iw4madmin.md](linux/docs/iw4madmin.md).

## Windows com WSL2

Containers Windows nativos não são suportados. No Windows, use Docker Desktop com backend WSL 2 e WSL Integration habilitado, ou instale Docker Engine e Compose dentro do Ubuntu no WSL2. Mantenha projeto, jogo, `instances/`, `demos/` e `shared/` no filesystem Linux (`~/t6-server`), não em `/mnt/c`.

Para acessar arquivos pelo Explorer, use `\\wsl$\Ubuntu-24.04\home\<usuario>\t6-server\linux` ou execute `explorer.exe .` dentro do WSL. O guia completo está em [linux/docs/hosts-e-desempenho.md](linux/docs/hosts-e-desempenho.md).

## Documentação

- [linux/README.md](linux/README.md): referência detalhada da imagem, variáveis, volumes, RCON, `FS_GAME`, watchdog, logs, atualização e testes.
- [linux/docs/hosts-e-desempenho.md](linux/docs/hosts-e-desempenho.md): hosts Linux e Windows/WSL2, armazenamento, rede e desempenho.
- [linux/docs/iw4madmin.md](linux/docs/iw4madmin.md): configuração e operação do IW4M-Admin.
- [linux/docs/troubleshooting.md](linux/docs/troubleshooting.md): diagnóstico de build, permissões, portas, watchdog e RCON.
- [linux/docs/validacao-windows.md](linux/docs/validacao-windows.md): validação prática em Windows/WSL2.
- [linux/PLAN.md](linux/PLAN.md): decisões e registro de validação.

## Desenvolvimento e testes

Dentro de `linux/`:

```bash
python3 -m unittest discover -s tests/unit -v
docker compose -f docker-compose.example.yml config --quiet
docker build -t t6-server:latest .
```

Os testes unitários usam apenas a biblioteca padrão do Python. Os testes de integração exigem Wine, arquivos reais do BO2 e Docker; consulte [linux/README.md](linux/README.md).

## Segurança

- Não comite arquivos do jogo, chaves do Plutonium, senhas RCON, CFGs de produção, logs ou bancos de dados.
- `game/`, `instances/`, `demos/`, `shared/` e `secrets/` são ignorados pelo Git; apenas os `.gitkeep` da estrutura de exemplo são versionados.
- Prefira `SERVER_KEY_FILE` a `SERVER_KEY`; o arquivo da chave fica fora do repositório e é montado como Docker Secret.
- O `IW4MAdminSettings.json` contém a senha RCON, deve ficar em `0600` e nunca deve ser versionado.
- Restrinja o webfront do IW4M-Admin por firewall ou VPN; no exemplo ele é publicado apenas em `127.0.0.1:1624`.
