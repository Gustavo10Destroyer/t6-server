# t6-server — Windows Pro (containers Windows)

> **Status:** estrutura reservada; implementação ainda **não iniciada**.
> [Visão geral do repositório](../README.md) · [Vertente Linux](../linux/README.md)
>
> **Prompt de implementação para o agente no Windows:**
> [AGENT_PROMPT.md](AGENT_PROMPT.md). Ele concentra o contrato, os fatos
> conhecidos da vertente Linux, o roteiro de trabalho e a matriz de validação.

Esta pasta é destinada à vertente do servidor dedicado Plutonium T6 focada em
hosts **Windows Pro**, usando **containers Windows** e executando o servidor
**sem Wine**. O objetivo é suportar `t6mp` e `t6zm` com a mesma organização
lógica da vertente Linux, adaptada ao runtime de containers do Windows.

## Escopo inicial previsto

- Host Windows Pro com Docker/containerd em modo **Windows containers** (fora
  de WSL2 e de containers Linux), com uma única imagem para MP e ZM.
- Imagem de container Windows com Plutonium e plugin `t6-gsc-utils` em versões
  fixadas e verificáveis.
- Arquivos originais do jogo e CFGs fornecidos externamente, somente leitura.
- Dados persistentes e logs separados por instância.
- Supervisão/watchdog com heartbeat GSC, healthcheck e recuperação de falhas.
- RCON com whitelist e porta do jogo/RCON configurável com mapeamento 1:1.
- Integração com IW4M-Admin externo via `ManualLogPath` e RCON.

## Em aberto (a definir no início da vertente)

- Versão/base da imagem Windows e compatibilidade com o build do host Pro
  (containers Windows exigem base compatível com a versão do host).
- Modo de isolamento dos containers (processo ou Hyper-V) e requisitos de
  instalação.
- Mecanismo de supervisão, healthcheck e recuperação dentro do container.
- Isolamento entre instâncias, gerenciamento de portas e permissões.
- Estratégia de build, atualização, testes e validação no Windows.

Quando a vertente for iniciada, colocar aqui seus arquivos de build, fontes,
testes, documentação e um `PLAN.md` próprio com decisões e evidências. Não
copiar ainda arquivos específicos da vertente Linux para esta pasta sem revisar
as diferenças de plataforma.
