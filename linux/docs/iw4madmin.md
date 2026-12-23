# Integração com IW4M-Admin

O [IW4M-Admin](https://github.com/RaidMax/IW4M-Admin) é um serviço **externo** a
esta imagem. O servidor Plutonium T6 funciona normalmente sem ele; o admin
apenas consome o log do jogo e envia comandos RCON. Os GSC da GameInterface
vêm no baseline da imagem, mas só ficam ativos com
`sv_iw4madmin_integration_enabled 1` (os CFGs de exemplo já usam `1`).

> **Estado da validação (2026-12-20):** integração testada com uma instância real
> do IW4M-Admin `2026.11.23.2` em Linux, em ambiente descartável: admin nativo
> no host, containers `t6mp`/`t6zm` na rede `172.28.0.0/24` (gateway
> `172.28.0.1`, portas publicadas 1:1 `4976`/`4977`, `LAN_MODE=1`), logs do host
> via `ManualLogPath` e webfront habilitado.
>
> Validado: carregamento e monitoramento dos dois servidores, leitura
> incremental dos logs, RCON pela porta publicada (origem vista como
> `172.28.0.1`, já na whitelist), parser `Plutonium T6 Parser (2024)`, heartbeat
> ignorado sem erros de parse, comandos executados pelo console do webfront,
> login Owner no webfront, restart do admin com log existente, `copytruncate`
> com o admin rodando e servidores `HEALTHY` com o admin parado.
>
> **Limitação do teste:** não houve cliente de jogo real conectado. Eventos de
> jogador (`J;`/`say;`) e a criação do Owner (`!owner`/`!setpassword`) foram
> exercitados com linhas de log simuladas no formato do parser; join/chat/kill
> gerados por um cliente T6 real ainda devem ser conferidos no primeiro teste
> com jogador. O admin, o banco e o ambiente descartável foram removidos após a
> validação.
>
> **Achados importantes desta versão:** instalação nova pode falhar no SQLite
> (issue #421; ver contorno abaixo), o host do `Webfront.BindUrl` não é aplicado
> (`ListenAnyIP`; ver seção do webfront) e o log do admin pode exibir
> `Unobserved task exception ... IServiceProvider` do webfront/Blazor, ruído do
> próprio admin sem relação com o T6 ou com o heartbeat.

> **Fluxo automatizado (2026-12-23):** o `docker-compose.example.yml` também
> traz os serviços opcionais `iw4madmin-db-init` e `iw4madmin` no perfil
> `admin`, com imagens pinadas por digest, geração automática de
> `IW4MAdminSettings.json` e inicialização do SQLite pela imagem antiga. O fluxo
> completo (init, admin `healthy`, webfront HTTP 200 em `/api/information/stats`
> e monitoramento dos dois servidores T6) foi validado em ambiente temporário no
> WSL2; os CFGs e dados locais das instâncias foram preservados. Detalhes
> abaixo.

## Integração automatizada com a stack (perfil `admin`)

O `docker-compose.example.yml` inclui dois serviços opcionais no perfil
`admin`:

- **`iw4madmin-db-init`** — usa
  `ghcr.io/raidmax/iw4madmin:2026.2.4.1` (pinada por digest) apenas para
  criar o schema SQLite em `instances/iw4madmin/Database` na primeira subida.
  O script `scripts/iw4madmin-db-init.sh` usa
  `config-examples/iw4madmin-bootstrap.json`; se `Database.db` já existir e
  não estiver vazio, o serviço sai com código `0` sem alterar nada.
- **`iw4madmin`** — usa `ghcr.io/raidmax/iw4madmin:2026.11.23.2` (pinada por
  digest), entra na rede `t6net` com IP fixo `172.28.0.20`, monta
  `./instances/iw4madmin/{Configuration,Database,Log,Plugins,Localization}` e
  `./instances:/t6instances:ro`, e publica o webfront em
  `127.0.0.1:${IW4M_WEBFRONT_PORT:-1624}:1624/tcp`. Ele depende de
  `iw4madmin-db-init` com `condition: service_completed_successfully`.

Fluxo recomendado, a partir de `linux/`:

```bash
# 1. Crie/ajuste os CFGs das instâncias. Cada CFG deve conter:
#    rconWhitelistAdd "127.0.0.1"
#    rconWhitelistAdd "172.28.0.20"   # IP fixo do admin na t6net
# 2. Gere/atualize a configuração do admin (senha RCON não é impressa):
python3 src/iw4madmin_config.py
# 3. Suba tudo, incluindo o perfil admin:
docker compose --profile admin up -d
# 4. Acompanhe o init e o admin:
docker compose --profile admin ps
docker inspect --format '{{.Name}} {{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}' iw4madmin
curl -fsS http://127.0.0.1:1624/api/information/stats >/dev/null && echo WEBFRONT_OK
```

O gerador `src/iw4madmin_config.py` lê o Compose resolvido por
`docker compose --profile admin -f <arquivo> config --format json`, descobre
os serviços com `T6_MODE`, valida os volumes `/data`/`/config` em
`instances/<id>/`, lê `g_log`, `rcon_password`, `NET_PORT`, `FS_GAME` e
`SERVER_CFG`, e grava
`instances/iw4madmin/Configuration/IW4MAdminSettings.json` com permissão
`0600` (o diretório `Configuration/` fica `0700`). O JSON existente é
preservado, incluindo `Id`, webfront e ajustes de plugins; apenas a lista
`Servers` é substituída pelos servidores encontrados no Compose. Cada entrada
usa `IPAddress` = nome do serviço Compose, `Port` = `NET_PORT`, `Password` =
`rcon_password` do CFG, `ManualLogPath` em `/t6instances/<id>/data/{main|mods/<nome>}/...`
e parser `Plutonium T6 Parser (2024)` nos dois campos de parser.

O gerador emite avisos (sem falhar) quando o CFG não contém o IP do admin
(`172.28.0.20`), `127.0.0.1`, ou quando o log ainda não existe no host; também
avisa se o serviço `iw4madmin` não tiver `ipv4_address` fixo. Ele **falha** se
o serviço `iw4madmin` não montar `./instances` em `/t6instances`, se o admin
não compartilhar rede com um servidor T6, ou se um CFG/serviço estiver
inválido. Rode-o novamente sempre que adicionar, remover ou alterar uma
instância (o script pode ser executado com o admin parado; o container relê a
configuração ao reiniciar).

Diretórios persistentes criados no host (todos ignorados pelo Git):

```text
instances/iw4madmin/
  Configuration/IW4MAdminSettings.json   # gerado pelo script (0600)
  Database/Database.db                   # SQLite + migrações
  Log/                                   # logs do admin
  Plugins/                               # plugins .cs/.dll
  Localization/                          # traduções
```

`./instances` é montado somente leitura em `/t6instances` no admin; os logs
dos T6 continuam gravados pelos containers T6 em seus próprios `/data`. Para
parar apenas o admin use `docker compose stop iw4madmin`; para parar a stack
inteira use `docker compose stop`. Não é necessário `down -v` (e ele não deve
ser usado, pois removeria volumes nomeados de outros serviços).

**Validação automatizada em 2026-12-23 (WSL2, ambiente temporário):**
`python3 -m unittest discover -s tests/unit -v` passou com 91 testes; o Compose
com `--profile admin` foi validado com `docker compose config --quiet`; o
`iw4madmin-db-init` criou o SQLite e saiu com `0` (e na segunda execução
ignorou o banco existente); `iw4madmin` e dois T6 temporários ficaram
`healthy`; o webfront respondeu HTTP `200` em
`/api/information/stats`; o log do admin mostrou `Migrations are complete!` e
`Now monitoring` para MP e ZM. O teste usou `./instances` temporário e não
alterou os CFGs/dados do deployment local.

## Como o admin enxerga cada servidor

O IW4M-Admin precisa de dois canais independentes por servidor:

1. **Log do jogo** — arquivo `g_log` da instância, montado somente leitura no
   ambiente onde o admin roda, apontado por `ManualLogPath`.
2. **RCON** — UDP na porta interna `NET_PORT` do container (padrão `4976`; em
   modo online a porta publicada é a mesma, `NET_PORT:NET_PORT/udp`; no exemplo
   do Compose, MP `4976/udp` e ZM `4977/udp`), usando a mesma `rcon_password` do
   CFG.

O log é exclusivo por instância (`g_log` único, ex.: `logs/t6mp.log` e
`logs/t6zm.log`). Não compartilhe o mesmo arquivo entre servidores: o
IW4M-Admin usa o log para identificar jogadores e eventos e não consegue
distinguir linhas de servidores diferentes.

O heartbeat do watchdog (`T6_WATCHDOG_HEARTBEAT <n>`) é uma linha de log comum,
desconhecida pelo parser do jogo; o parser do IW4M-Admin ignora linhas sem
evento conhecido. Confirmado no teste real com `2026.11.23.2`: os heartbeats não
geraram erros de parse nem ruído atribuído ao T6 no log do admin.

## Pré-requisitos no CFG do T6

No `server.cfg` de cada instância:

```cfg
// Log único desta instância e gravação imediata (obrigatórios para o watchdog).
set g_log "logs/t6mp.log"
set g_logSync 2

// Senha RCON usada pelo admin e pelo supervisor (quit gracioso).
set rcon_password "UMA-SENHA-FORTE-E-UNICA"

// Supervisores enviam RCON de 127.0.0.1; admins vêm de outro IP.
// rconWhitelistAdd é comando (sem "set"); a whitelist só é aplicada quando há
// ao menos um IP nela (adicione também o IP de origem do admin).
set rcon_localhost_bypass 0
rconWhitelistAdd "127.0.0.1"
rconWhitelistAdd "IP_DE_ORIGEM_DO_ADMIN"

// GameInterface (scripts _integration_*.gsc no baseline da imagem).
// Use 0 se você não usa o IW4M-Admin.
set sv_iw4madmin_integration_enabled 1
```

- `g_logSync 2` é exigido pelo preflight desta imagem e garante que cada linha
  seja gravada imediatamente (o watchdog e o admin fazem polling do arquivo).
- `g_log` é relativo à base de logs:
  - sem `FS_GAME`: `/data/main/logs/<arquivo>.log`;
  - com `FS_GAME=mods/<nome>`: `/data/mods/<nome>/logs/<arquivo>.log`.
- `rconWhitelistAdd` aceita um IP exato por linha; **não use `set`** (o preflight
  rejeita `set rconWhitelistAdd ...`, pois o T6 ignora o comando e a whitelist
  ficaria inativa). Com a whitelist vazia, qualquer IP pode enviar RCON (com a
  senha); após o primeiro `rconWhitelistAdd`, somente os IPs listados são aceitos.
  O supervisor desta imagem usa `127.0.0.1` (loopback do próprio container), por
  isso `127.0.0.1` deve estar na whitelist quando `rcon_localhost_bypass 0`. O IP
  do admin **nunca** será `127.0.0.1` quando ele estiver em outro container/host.
- `set rcon_rate_limit "500"` (padrão 500 ms, faixa 0–10000; `0` desativa) limita
  comandos RCON por IP. O supervisor reenvia `quit` a cada 0,5 s, então não é
  necessário desativar o limite; para o Game Interface do IW4M-Admin, o próprio
  T6ServerConfigs sugere reduzir o valor se houver timeouts.
- Para descobrir o IP de origem real do admin, use o IP fixo do container ou o
  gateway da rede publicada:

  ```bash
  docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' iw4madmin
  docker network inspect t6net --format '{{(index .IPAM.Config 0).Gateway}}'
  ```

  Se o admin vier do host/fora da rede, a origem é o gateway. O console do
  Plutonium é descartado pelo supervisor, então `Rcon from` não aparece no
  `docker logs`. Se a conexão não estiver na whitelist, o jogo não responde (o
  cliente RCON do admin fica em timeout).

## GameInterface no baseline

Os quatro GSC necessários para o jogo T6 são baixados no build da imagem da tag
`2026.11.23.2` do IW4M-Admin (SHA256 fixado no `Dockerfile`, `IW4M_ADMIN_VERSION`
e `IW4M_ADMIN_SHA256`) e ficam no baseline somente leitura:

- `scripts/_integration_base.gsc`
- `scripts/_integration_shared.gsc`
- `scripts/_integration_t6.gsc`
- `scripts/zm/_integration_t6zm_helper.gsc`

O `prepare.py` cria os symlinks em `/data/scripts` como faz com o restante do
baseline; não é preciso copiar esses arquivos manualmente para
`instances/<id>/data` nem pelo deploy do admin. Eles usam o bus RCON padrão
(`sv_iw4madmin_in`/`sv_iw4madmin_out`); o arquivo opcional
`_integration_t6_file_bus.gsc` não é incluído.

Com `set sv_iw4madmin_integration_enabled 1` no CFG da instância, o admin pode
enviar `Alert` (aviso no HUD) e comandos GSC como `GiveWeapon`, `TakeWeapons`,
`SwitchTeams`, `Goto`, `PlayerToMe`, `Kill`, `SetSpectator`, `Hide` e
`LockControls` (dependendo do comando habilitado no admin; `NoClip` não é
suportado no T6). Avisos comuns já aparecem no chat via `say`/RCON mesmo sem
GameInterface. Se o IW4M-Admin não for usado na instância, desligue com
`set sv_iw4madmin_integration_enabled 0` para não manter o bus ativo.

A tag dos GSC deve acompanhar a imagem usada pelo serviço `iw4madmin` no
Compose; ao trocar uma, atualize também a outra para evitar incompatibilidade
de protocolo.

## Configuração do IW4M-Admin

Os campos abaixo ficam na configuração de servidores do admin
(`Configuration/IW4MAdminSettings.json`, seção `Servers`, ou equivalentes na
interface web). O assistente de configuração também gera esses campos.

| Campo | Valor |
|---|---|
| `IPAddress` | IP do servidor T6 visto pelo admin: nome do serviço/IP do container na rede Docker compartilhada (ex.: `t6mp` ou `172.28.0.11`), ou IP do host ao usar a porta publicada. |
| `Port` | Porta RCON: `NET_PORT` ao conectar no container diretamente (rede Docker compartilhada; padrão `4976`) ou a porta **publicada no host** (`4976` para MP e `4977` para ZM no exemplo, igual ao `NET_PORT` de cada instância). |
| `Password` | A mesma `rcon_password` do CFG da instância. |
| `ManualLogPath` | Caminho do log **dentro do container/ambiente do admin** (ver tabela de montagem abaixo). |
| `RConParserVersion` | Nome do parser Plutonium T6 disponível na sua versão do admin. No checkout de referência: `Plutonium T6 Parser (2024)`. |
| `EventParserVersion` | O mesmo valor de `RConParserVersion` (o FAQ exige que sejam iguais). |

Trecho ilustrativo de uma entrada em `Servers` (os demais campos são gerados
pelo admin e devem ser preservados):

```json
{
  "IPAddress": "t6mp",
  "Port": 4976,
  "Password": "UMA-SENHA-FORTE-E-UNICA",
  "ManualLogPath": "/t6logs/mp-1/t6mp.log",
  "RConParserVersion": "Plutonium T6 Parser (2024)",
  "EventParserVersion": "Plutonium T6 Parser (2024)"
}
```

### Instalação nova e bug do SQLite (`2026.11.23.2`)

A versão `2026.11.23.2` pode falhar ao iniciar com um banco SQLite novo:
`SQLite Error 1: 'no such column: "_ServerId"'` (issue #421 do projeto). O
contorno validado em 2026-12-20 e usado na integração automatizada:

1. Inicialize o banco com a imagem oficial antiga
   `ghcr.io/raidmax/iw4madmin:2026.2.4.1` para criar `Database/Database.db`.
   No Compose automatizado, isso é feito pelo serviço `iw4madmin-db-init`
   (`scripts/iw4madmin-db-init.sh` + `config-examples/iw4madmin-bootstrap.json`).
2. Inicie o `2026.11.23.2` usando o mesmo diretório `/app/Database`; as
   migrações concluem o banco existente. O serviço `iw4madmin` do exemplo já
   tem `depends_on` aguardando o init com `service_completed_successfully`.

O init automático não monta a `Configuration`/`Plugins` principais, para que a
imagem antiga não reescreva o JSON do admin novo nem crie plugins `.js` no
volume definitivo; ele grava apenas em `/app/Database` e usa uma configuração
bootstrap descartável dentro do container. Depois de inicializado, o banco é
persistente e o init detecta `Database.db` existente, saindo sem alterações.

Se preferir fazer o contorno manualmente fora do Compose, use a imagem antiga
(o release `2026.2.4.1` / asset `IW4MAdmin-2026.2.4.1.zip`), pare-a preservando
`Database/Database.db` e então inicie o `2026.11.23.2` com a configuração
desejada. O `unzip` pode remover o bit de execução de `StartIW4MAdmin.sh`; use
`chmod +x StartIW4MAdmin.sh` ou `dotnet Lib/IW4MAdmin.dll` diretamente.

### Webfront e login

- Habilite com `Webfront.Enabled: true` em `Configuration/IW4MAdminSettings.json`
  (ou pelo assistente) e escolha a porta em `Webfront.BindUrl` (padrão
  `http://0.0.0.0:1624`).
- **Atenção (2026.11.23.2):** o host do `BindUrl` não é aplicado — o Kestrel usa
  `ListenAnyIP(porta)`. Mesmo com `http://127.0.0.1:1624` o admin escuta em
  todas as interfaces (`*:1624`). Restrinja o acesso por firewall/reverse
  proxy/VPN ou avalie `Webfront.EnableConnectionWhitelist` +
  `Webfront.ConnectionWhitelist` (lista exata de IPs; o middleware compara os
  bytes do IP remoto, então com `ListenAnyIP` confira se o endereço visto pelo
  Kestrel é IPv4 ou IPv4 mapeado em IPv6 e cadastre a forma correspondente
  antes de confiar).
- O login do webfront pede **Client ID** e **senha** (ou token):
  - O primeiro jogador conectado ao servidor roda `!owner` no jogo para se
    tornar Owner (só há um Owner por padrão); depois define a senha com
    `!setpassword <senha>` (mínimo 5 caracteres) ou gera um token com `!rt`/
    `!requesttoken` (4 caracteres, válido por 2 minutos, uso único; a mensagem
    informa o Client ID).
  - O Client ID é o número do cliente no banco do admin (`EFClients.ClientId`);
    o login usa `POST /Account/Login` e cookie de autenticação. Sem senha/token
    definido, o login falha; não há auto-registro pelo webfront.
  - No teste de 2026-12-20, o login com Client ID + senha do Owner retornou
    HTTP 200 com cookie, a página `/Console` respondeu HTTP 200 e comandos
    (`help`, `fastrestart`) executados pelo console do webfront foram
    registrados no log do admin.

### Montagem dos logs no admin

`ManualLogPath` precisa apontar para o arquivo real no filesystem do admin. Na
integração automatizada do exemplo, o serviço `iw4madmin` monta
`./instances:/t6instances:ro` e o gerador usa
`/t6instances/<id>/data/{main|mods/<nome>}/<g_log>`; os binds por instância
abaixo continuam válidos para um admin externo. Como o log vive no volume
`/data` da instância, monte-o `:ro` no container do admin (ou acesse via bind
no host, se o admin roda diretamente no host):

```yaml
services:
  iw4madmin:
    # imagem/instalação externa; não faz parte deste projeto
    volumes:
      - ./instances/mp-1/data/main/logs:/t6logs/mp-1:ro
      - ./instances/zm-1/data/main/logs:/t6logs/zm-1:ro
    # com FS_GAME=mods/<nome>, monte antes:
    # - ./instances/mp-1/data/mods/<nome>/logs:/t6logs/mp-1:ro
    #   e use ManualLogPath "/t6logs/mp-1/<arquivo>.log"
```

Exemplos de caminho:

| Instância | Caminho no host | `ManualLogPath` no admin |
|---|---|---|
| MP sem `FS_GAME` | `instances/mp-1/data/main/logs/t6mp.log` | `/t6logs/mp-1/t6mp.log` |
| ZM sem `FS_GAME` | `instances/zm-1/data/main/logs/t6zm.log` | `/t6logs/zm-1/t6zm.log` |
| MP com `FS_GAME=mods/foo` | `instances/mp-1/data/mods/foo/logs/t6mp.log` | `/t6logs/mp-1/t6mp.log` (com o bind acima em `.../mods/foo/logs`) |

O arquivo precisa existir quando o admin iniciar. Se o log ainda não tiver sido
criado (servidor recém-iniciado ou `g_log` errado), o jogo cria o diretório pai,
mas o arquivo só aparece após a primeira escrita do jogo; aguarde o primeiro
heartbeat. Caminhos no Linux diferenciam maiúsculas/minúsculas.

## Rede Docker e whitelist RCON

O `docker-compose.example.yml` já define a rede `t6net` (`172.28.0.0/24`,
gateway fixo `172.28.0.1`) e os CFGs de exemplo incluem
`rconWhitelistAdd "172.28.0.1"`. Isso libera RCON de clientes no host pela porta
publicada; jogadores externos/LAN chegam com o próprio IP de origem e continuam
bloqueados pela whitelist (o RCON também exige senha). Se mudar a rede/gateway
no Compose, ajuste o `rconWhitelistAdd`.

Há dois arranjos comuns. Escolha um e mantenha a whitelist coerente com ele.

### A. Admin e servidores na mesma rede Docker (recomendado)

Coloque o admin na mesma rede do Compose dos servidores e conecte pelo nome do
serviço/IP do container na porta interna `NET_PORT` (padrão `4976`):

```yaml
services:
  t6mp:
    networks:
      t6net:
        ipv4_address: 172.28.0.11
  t6zm:
    networks:
      t6net:
        ipv4_address: 172.28.0.12
  iw4madmin:
    networks:
      t6net:
        ipv4_address: 172.28.0.20

networks:
  t6net:
    ipam:
      config:
        - subnet: 172.28.0.0/24
```

No CFG de cada instância, autorize o IP do admin (comando sem `set`):

```cfg
rconWhitelistAdd "172.28.0.20"
```

O admin usa `IPAddress: "t6mp"` (ou `172.28.0.11`) e `Port: 4976`; o jogo vê a
conexão vindo de `172.28.0.20`. Fixar os IPs evita que a whitelist quebre quando
os containers são recriados.

> O admin precisa desta rede também para alcançar o servidor; se ele já está em
> outra rede, adicione `t6net` a ambos. Não use `network_mode: host` nos
> servidores T6 (ver README).

### B. Admin no host ou fora da rede Docker (via porta publicada)

O admin conecta em `<IP_DO_HOST>:4976` (MP) ou `<IP_DO_HOST>:4977` (ZM no
exemplo; use o `NET_PORT` publicado de cada instância). Nesse
caso, a origem vista dentro do container não é `127.0.0.1`: é o endereço do
gateway/NAT do Docker (no Compose de exemplo, `172.28.0.1`, já incluído nos CFGs
de exemplo; em outras redes, descubra o gateway com `docker network inspect
<nome-da-rede> --format '{{(index .IPAM.Config 0).Gateway}}'` e adicione-o com
`rconWhitelistAdd`). Esse IP pode mudar se você recriar redes Docker sem gateway
fixo; para produção, prefira o arranjo A com IPs fixos ou uma rede dedicada.

Se o admin estiver em outra máquina, libere também a porta UDP do host no
firewall e restrinja o acesso ao IP do admin, sempre que possível.

### Whitelist e `rcon_localhost_bypass`

- `rconWhitelistAdd "127.0.0.1"` cobre apenas o supervisor dentro do próprio
  container (usado no `quit` gracioso do `SIGTERM`/`SIGINT`); é um comando e não
  deve levar `set`. Com a whitelist vazia, todos os IPs podem usar RCON; ao
  adicionar o primeiro IP, somente os listados passam.
- `rcon_localhost_bypass 0` garante que whitelist e rate-limit sejam aplicados
  inclusive para loopback; foi a configuração validada no Docker/B1. Se usar
  `rcon_localhost_bypass 1`, o loopback ignora whitelist e rate-limit, mas o IP
  do admin ainda precisa constar na whitelist.
- `rcon_rate_limit` (padrão 500 ms por IP) pode ser reduzido se o Game Interface
  do IW4M-Admin enviar comandos muito próximos; não é necessário mexer para o
  supervisor.
- Não coloque `0.0.0.0/0`, `*` ou o IP do admin em redes públicas sem firewall:
  o RCON do T6 não usa TLS.

## Rotação de log

Use `copytruncate` (o jogo mantém o descritor aberto em append; rename/unlink
não recriam o caminho). O parser do IW4M-Admin lê o log incrementalmente pelo
tamanho do arquivo: quando o arquivo encolhe, ele ajusta o tamanho anterior e
volta a ler os novos bytes, mas linhas gravadas entre o truncamento e a próxima
leitura podem ser perdidas. Prefira rotacionar em horários de baixo movimento e,
se os eventos logo após a rotação forem importantes, reinicie o admin depois da
rotação.

Validado em 2026-12-20 com o `2026.11.23.2` e o admin rodando: após truncar o
log MP para 0 byte, os heartbeats seguintes foram gravados a partir do offset 0
(sem buraco esparso) e o admin voltou a ler as linhas novas (detectou um evento
anexado após o truncamento), sem precisar reiniciar. O restart do admin com o
log já existente também recarregou MP e ZM normalmente.

Exemplo de `logrotate` (no host):

```conf
/srv/t6-server/linux/instances/*/data/main/logs/*.log {
    weekly
    rotate 4
    compress
    missingok
    notifempty
    copytruncate
}
```

Com `FS_GAME`, ajuste o padrão para
`instances/*/data/mods/*/logs/*.log`.

Os logs do Docker (stdout/stderr do supervisor, vistos em `docker compose logs`;
o console do Wine/Plutonium é descartado) não são o `g_log` e devem ter limite
próprio (`logging: driver: json-file` com `max-size`/`max-file` ou configuração
do daemon).

## Checklist de validação (executado em 2026-12-20)

Executado com o IW4M-Admin `2026.11.23.2` real e containers T6 descartáveis
(`LAN_MODE=1`, rede `172.28.0.0/24`, gateway `172.28.0.1`, portas 1:1
`4976`/`4977`; admin nativo no host):

- [x] 1. Instâncias T6 de exemplo (senha RCON e `g_log` ajustados) ficaram
  `HEALTHY` no `status.json`/healthcheck.
- [x] 2. `g_log` criado no host e atualizado a cada ~2 s
  (`T6_WATCHDOG_HEARTBEAT`).
- [x] 3. Admin iniciado com `ManualLogPath` para os logs do host, parser
  Plutonium T6 em `RConParserVersion`/`EventParserVersion`, `IPAddress`/
  `Port` conforme o arranjo B e `Password` igual ao CFG; os dois servidores
  foram monitorados.
- [x] 4. RCON executado pela porta publicada: o log do container mostra
  `Rcon from 172.28.0.1:<porta>:` (gateway do Docker, já na whitelist), sem
  bloqueio; comandos `help`/`fastrestart` do console do webfront e
  `tell`/`status` do admin foram aceitos.
- [x] 5. (parcial) Comandos e eventos exercitados via linhas de log simuladas
  (`J;`/`say;`, `!owner`, `!setpassword`) e ciclos de mapa do servidor; heartbeat
  não gerou erro de parse nem ruído atribuído ao T6. **Não houve cliente de
  jogo real conectado** — validar join/chat/kill reais no primeiro teste com
  jogador.
- [x] 6. `copytruncate` com o admin rodando recuperou a leitura (heartbeats no
  offset 0 e detecção de evento pós-truncamento); restart do admin com o log
  existente recarregou MP e ZM e o webfront.
- [x] 7. Admin parado (`SIGTERM`): webfront fechou, admin saiu em ~0,2 s e
  `t6mp`/`t6zm` permaneceram `running/healthy` com heartbeats novos.

## Problemas comuns

| Sintoma | Causa provável | Ação |
|---|---|---|
| `Could not communicate with ...` / timeout RCON | IP de origem fora da whitelist, porta errada, senha diferente ou mapa ainda não carregado | Ver `Rcon from <ip>` no console do jogo (`/data/main/console_mp.log` ou `console_zm.log`); conferir `rconWhitelistAdd`, porta publicada vs interna, `rcon_password` idêntico e estado `HEALTHY`. |
| `Game log path does not exist` | `ManualLogPath` incorreto no filesystem do admin, volume não montado, log ainda não criado ou `FS_GAME` mudou o caminho | Conferir bind mount, sensibilidade a maiúsculas, existência do arquivo após o primeiro heartbeat e `g_log` do CFG. |
| Comandos sem resposta, mas log existe | `g_logSync` diferente de `2` ou log de outra instância | Garantir `g_logSync 2` e `g_log` exclusivo por servidor. |
| Jogadores com `NetworkId=--` / eventos trocados | Dois servidores gravando no mesmo arquivo | Usar `g_log` único por instância. |
| Parser não reconhecido / `Could not get dvar value for version` | `RConParserVersion`/`EventParserVersion` diferentes ou parser T6 ausente na versão do admin | Usar o mesmo nome de parser T6 nos dois campos e conferir a lista de parsers da sua versão do IW4M-Admin. |
| Eventos param após rotação | Rotação por rename/unlink ou truncamento durante leitura | Usar `copytruncate`; reiniciar o admin se necessário. |
| Admin não vê o log em container | Volume não montado no serviço do admin ou caminho interno diferente | Montar `.../logs:/t6logs/...:ro` e usar exatamente o caminho interno em `ManualLogPath`. |
| `SQLite Error 1: 'no such column: "_ServerId"'` em instalação nova | Bug conhecido da instalação limpa do `2026.11.23.2` (issue #421) | Usar o serviço `iw4madmin-db-init` do perfil `admin` (imagem `2026.2.4.1` cria o schema e o `2026.11.23.2` conclui as migrações) ou repetir o contorno manual preservando `Database/Database.db`. |
| `iw4madmin-db-init` falhou ou ficou sem banco | Bootstrap ausente, timeout curto ou log de migração sem `Migrations are complete!` | Conferir `docker logs iw4madmin-db-init`, `instances/iw4madmin/Database/` e `IW4M_INIT_TIMEOUT`; o serviço não deve montar `Configuration`/`Plugins` principais. |
| `ERRO: serviço iw4madmin não encontrado` / `deve montar ./instances em /t6instances` | Compose sem os serviços do perfil `admin` ou sem o bind de `./instances` | Usar o bloco do exemplo com `profiles: ["admin"]` e montar `./instances:/t6instances:ro`; rodar `python3 src/iw4madmin_config.py`. |
| Admin não monitora um servidor novo | `IW4MAdminSettings.json` desatualizado ou `Servers` não gerado | Adicionar o serviço/CFG, rodar `python3 src/iw4madmin_config.py` e reiniciar o admin (`docker compose stop iw4madmin && docker compose --profile admin up -d iw4madmin`). |
| Webfront acessível fora de `127.0.0.1` mesmo com `BindUrl` local | O `2026.11.23.2` usa `ListenAnyIP(porta)` e ignora o host do `BindUrl` (`ss` mostra `*:1624`) | Restringir por firewall/reverse proxy/VPN ou `Webfront.EnableConnectionWhitelist`; não expor a porta publicamente. |
| Não consigo logar no webfront | Nenhum Owner/senha definidos ou Client ID incorreto | No jogo, primeiro jogador roda `!owner`; depois `!setpassword <senha>` (mín. 5) ou `!rt` (token de 4 caracteres, 2 min) e usar o Client ID informado. |
| `Permission denied` ao iniciar; login do webfront falha | `StartIW4MAdmin.sh` sem bit de execução após `unzip`; senha/token ou Client ID inválido | `chmod +x StartIW4MAdmin.sh` ou `dotnet Lib/IW4MAdmin.dll`; conferir Client ID e senha/token (token é de uso único e expira em 2 min). |
| `Unobserved task exception ... IServiceProvider` no log do admin | Ruído do webfront/Blazor ao descartar circuitos no `2026.11.23.2` | Não afeta T6, parser ou heartbeat; se incomodar, reinicie o admin. |
