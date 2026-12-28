# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/). O projeto
segue [versionamento semântico](https://semver.org/lang/pt-BR/).

## [Não lançado]

### Removido

- `resumir_conduta`, os comandos `pcdt-cli resumir` e `llm` e as variáveis `QWEN_*`. O
  projeto passa a ser só de consulta: resumir a conduta para o contexto de um paciente é
  aplicar o protocolo ao caso, e o guia da Anvisa de 24/12/2026 trata isso como possível
  dispositivo médico, inclusive em código aberto e gratuito.

### Adicionado

- `detalhe` em `buscar_pcdt`: trechos literais do protocolo sobre o assunto pedido.
- Cartão (MCP App) de `buscar_pcdt`, e título e marca de somente leitura nas ferramentas.
- A leitura do PDF fecha cada página: a coleta usa uma fração da memória de antes.
- Modo connector: com `TRANSPORTE=streamable-http` o servidor atende por HTTP
  (streamable-http, stateless), com teto de requisições global e por origem, validação
  do cabeçalho `Host` (`HTTP_HOSTS_PUBLICOS`) e unit
  `deploy/systemd/galeno-connector.service`. O padrão continua stdio.

### Mudou

- `consultar_protocolo` aceita `limite` de 1 a 100; acima disso a chamada é recusada.

## [0.1.0] - 2026-09-24

Primeira versão pública.

### O que há

- Servidor MCP local, só por stdio, com duas tools:
  - `consultar_protocolo(doenca_ou_condicao)`: PCDTs vigentes pelo nome da condição, com
    portaria, link do PDF completo e do PCDT resumido, seções extraídas e status quando o
    CSV de dados abertos tem.
  - `resumir_conduta(pcdt_id, contexto_clinico)`: resumo direcionado por LLM local
    (endpoint OpenAI-compatible), com citação literal conferida contra o texto do
    protocolo (`citacao_confere` e `fracao_citacao_verificada`).
- `pcdt-cli` com `sync`, `consultar`, `resumir`, `llm` e `schema`.
- Coleta da tabela de PCDTs da Conitec e do CSV de status, com até 20 PDFs por execução,
  cache de PDF em disco e índice FTS no DuckDB.
- Units systemd de usuário em `deploy/systemd/` para o sync diário.

### O que mudou antes da versão

- O identificador não carrega mais a nota de revisão do portal ("anexo alterado em
  ..."). A nota vai para o campo `nota_atualizacao`, e bases antigas são migradas no
  próximo sync, preservando o texto já extraído. `resumir_conduta` aceita o nome sem a
  nota.
- O status do CSV de dados abertos casa por nome sem acento, pontuação ou nota: de 37
  para 43 dos 132 PCDTs. Continua parcial.
- A busca por nome aceita as palavras em qualquer ordem, casa no começo da palavra, troca
  siglas comuns ("HAS", "DPOC", "DM2") pelo nome por extenso e acha "diabete melito" por
  "diabetes mellitus".
- Resultados que só citam o termo no texto vêm com `origem: "texto"`, no máximo 5, e com
  um aviso.
- O sync reextrai o texto quando o PDF, a portaria ou a nota de revisão mudam, em vez de
  manter o texto velho com o link novo.
- O sync não despromove ninguém quando a listagem traz menos de 80% dos PCDTs vigentes.
- A conferência de citação ignora "[...]", "(...)" e reticências nas pontas, que antes
  faziam uma citação real ser dada como não encontrada.
- O prompt do resumo fica dentro do pacote e entra no wheel.
- Removido o agendador interno (APScheduler, `SYNC_HORA_LOCAL`), que não era usado: o
  agendamento é o timer systemd.
- Piso do SDK MCP em `mcp>=2.2,<3`, porque o servidor usa `mcp.server.mcpserver`.
