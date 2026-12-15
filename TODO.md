# TODO, protocolos-pcdt-mcp

Servidor MCP de PCDTs da Conitec (pacote galeno_mcp, DuckDB local, LLM local). Sem trabalho em andamento no momento; os próximos passos são pequenos acertos de nome.

---

## STATUS ATUAL DO ROADMAP

### Concluido e deployado
- [x] **Renomeia o projeto para galeno-mcp e adiciona buscar_literatura (PubMed)** (merge `061ff1e`, PR #6)
- [x] **Total do texto bate com a busca; resumir_conduta some no connector** (merge `af88d29`, PR #7)
- [x] **Busca no texto exige a frase e respeita o limite** (merge `060f291`, PR #8)
- [x] **Frase no texto não depende do FTS conjuntivo** (merge `20675fc`, PR #9)
- [x] **Aviso de modelo local ocupado pela fila de GPU** (merge `9f9b876`, PR #10)
- [x] **Fila de GPU: nome e hora do job lidos pelo conteúdo do .job** (merge `740b774`, PR #11)

### EM PROGRESSO (parado aqui, para retomar)
- Nada em andamento.
  - **Como retomar:** `cd ~/Projetos/protocolos-pcdt-mcp && make check`

### PROXIMOS PASSOS NA ORDEM
- [ ] **Makefile e CHANGELOG com o nome antigo**: o alvo `serve` chamava `protocolos-pcdt-mcp` e o pyproject só define `galeno-mcp`; o CHANGELOG citava o unit com o nome antigo. Corrigido na branch organiza/2026-12-15 (commit "organiza: correções técnicas e de README"); falta o merge. Fonte: Makefile linha 17, CHANGELOG.md linha 16.
- [ ] **Decidir o nome da pasta local**: o repositório no GitHub e a pasta são protocolos-pcdt-mcp, o pacote e o README (git clone) usam galeno-mcp. Fonte: pyproject.toml linha 2, README.md.

---

## INFRA
- CI: `.github/workflows/ci.yml` (ruff, ruff format --check, mypy e pytest em ubuntu-latest, Python 3.12 com uv).
- Execução: stdio por padrão; modo connector HTTP por `TRANSPORTE=streamable-http` (units em `deploy/systemd/`). Onde o connector roda hoje: a conferir.
- LLM local compatível com a API OpenAI (QWEN_ENDPOINT no `.env`); a fila de GPU da máquina de experimentos pode deixá-lo ocupado.

## HISTORICO
- Primeira versão pública 0.1.0 em 2026-09-24 (CHANGELOG.md).
- PRs #2 a #5 antes do renomeio (connector HTTP, ícone, limite, parada graciosa): merges `ca04a7b`, `ed4ac31`, `ae9965a`, `c098412`.
