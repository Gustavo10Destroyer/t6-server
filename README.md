# t6-server — Plutonium T6 Dedicated Server

Repositório do projeto de servidores dedicados de **Call of Duty: Black Ops II
(Plutonium T6)** nos modos **Multiplayer (`t6mp`)** e **Zombies (`t6zm`)**,
organizado por vertente de host. Cada vertente é autocontida e mantém seus
próprios arquivos de imagem, fontes, testes, documentação e plano.

## Estrutura

```text
t6-server/
├── README.md                 # esta visão geral
├── .gitignore                # regras comuns do repositório
├── linux/                    # vertente Linux AMD64 (Docker + Wine headless)
│   ├── README.md
│   ├── PLAN.md
│   ├── Dockerfile
│   ├── docker-compose.example.yml
│   ├── .dockerignore
│   ├── config-examples/
│   ├── docs/
│   ├── src/
│   └── tests/
└── windows/                  # vertente Windows Pro (containers Windows, a desenvolver)
    └── README.md
```

## Vertentes

### `linux/` — Linux AMD64 em Docker (implementada e validada)

Imagem Docker Linux única para MP e ZM usando Wine headless, com build
multi-stage, Plutonium e plugin `t6-gsc-utils` fixados por SHA256, supervisor e
watchdog em Python, healthcheck Docker e recuperação via Compose. Inclui
`README.md`, `PLAN.md` e `docs/` próprios.

O diretório `linux/` é o **contexto de build** e o diretório de trabalho dos
comandos documentados:

```bash
cd linux
python3 -m unittest discover -s tests/unit -v
docker build -t t6-server:latest .
cp docker-compose.example.yml docker-compose.yml
```

- Documentação: [linux/README.md](linux/README.md)
- Plano e registro de validação: [linux/PLAN.md](linux/PLAN.md)
- Escopo Linux e desempenho: [linux/docs/linux-only.md](linux/docs/linux-only.md)

### `windows/` — Windows Pro em containers (a desenvolver)

Diretório reservado para a vertente focada em hosts **Windows Pro**, usando
**containers Windows** e **sem Wine**. Ainda sem implementação; o escopo
inicial e as decisões em aberto estão em [windows/README.md](windows/README.md),
e o roteiro completo para o agente está em
[windows/AGENT_PROMPT.md](windows/AGENT_PROMPT.md).

## Convenções

- Cada vertente mantém seus próprios `Dockerfile`/artefatos de build, `src/`,
  `tests/`, `docs/`, `README.md` e `PLAN.md`; não misture arquivos específicos
  de uma vertente na outra.
- Arquivos na raiz devem ser realmente comuns às duas vertentes. Por enquanto
  são apenas este `README.md` e o `.gitignore`.
- Segredos (chaves do Plutonium, senhas RCON) e arquivos originais do jogo não
  são versionados nem incluídos nas imagens.
