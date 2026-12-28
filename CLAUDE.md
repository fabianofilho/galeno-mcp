# protocolos-pcdt-mcp

## Estado e turno da noite
- Estado: ler TODO.md (EM PROGRESSO, depois PROXIMOS PASSOS NA ORDEM) e BACKLOG.md na raiz antes de agir. A /stop atualiza o TODO.md.
- Turno da noite (/night-review): branch noite/AAAA-MM-DD, relatório NOITE-AAAA-MM-DD.md na raiz, só commit local.
- Push de branch própria e PR em rascunho, quando o Fabiano pediu o trabalho: ok. Push na main, merge, deploy, publicação e envio externo: só com ok explícito dele (no turno da noite, nada disso).
- Segredo, .env e dado de paciente nunca entram em TODO, BACKLOG, CLAUDE.md ou relatório.

## Sobre
Servidor MCP de PCDTs (Protocolos Clínicos e Diretrizes Terapêuticas) da Conitec. O pacote Python é `galeno_mcp` (projeto `galeno-mcp` no pyproject; o repositório no GitHub e a pasta local se chamam protocolos-pcdt-mcp). Coleta os PCDTs vigentes, guarda numa base DuckDB local e consulta por condição, com link do PDF oficial. Só consulta: não gera conduta nem recebe caso de paciente (IAM-70, guia da Anvisa de 24/12/2026). Não substitui o protocolo nem o julgamento clínico.

Dois modos: stdio (padrão, sem porta de rede) e HTTP (`TRANSPORTE=streamable-http`, modo connector). Configuração em `.env` (modelo em `.env.example`).

## Comandos
- `uv sync`: instala as dependências.
- `make check`: ruff, mypy e pytest. Separados: `make lint`, `make typecheck`, `make test` (`uv run pytest -q`).
- `uv run pcdt-cli sync|consultar|schema`: CLI. Para testar a coleta, `sync --max-pdfs 5`; nunca rodar sync em loop (CONTRIBUTING.md).
- `make serve`: sobe o servidor por stdio (`uv run galeno-mcp`). Modo HTTP: `TRANSPORTE=streamable-http uv run galeno-mcp`.
- Os testes rodam offline (respx e fixtures em `tests/fixtures/`).

## Estrutura
- `src/galeno_mcp/`: `cli.py` (pcdt-cli), `config.py`, `coleta/` (listagem, download, sync), `extract/` (parser dos PDFs), `store/` (DuckDB, consultas, troca da base), `literatura/` (PubMed), `mcp_server/` (server, tools, limitador, capacidades).
- `deploy/systemd/`: units do connector e do sync (galeno-connector.service, galeno-sync.service e timer).
- `tests/`, `.github/workflows/ci.yml` (lint, formato, tipos e testes), `CHANGELOG.md`, `SECURITY.md`.
