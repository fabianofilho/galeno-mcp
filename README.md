# galeno-mcp

Servidor MCP de contexto clínico. O nome é de Galeno, médico e escritor da Antiguidade que
sistematizou o conhecimento clínico do seu tempo.

Hoje consulta os PCDTs (Protocolos Clínicos e Diretrizes Terapêuticas) do Ministério da
Saúde/Conitec e resume a conduta recomendada para um contexto clínico específico, usando
um LLM local. Toda resposta traz o link do PDF oficial.

Por padrão o servidor roda por stdio, na sua máquina, sem porta de rede. Há também um
[modo connector](#modo-connector-servidor-http) (HTTP), em que ele só consulta: não chama
o LLM e, portanto, não gera resumos.

> ### ⚠️ Não substitui o protocolo nem o julgamento clínico
>
> - **Não é fonte oficial.** O projeto lê o que a Conitec publica e guarda uma cópia local,
>   que pode estar defasada em relação ao portal.
> - **O resumo é gerado por LLM e é uma ajuda de leitura.** Protocolos têm exceções,
>   populações específicas e notas de rodapé que um resumo de seis linhas não carrega.
> - **A citação literal é conferida, mas a interpretação não.** Ver
>   [Limitações conhecidas](#limitações-conhecidas): há um exemplo real de citação correta
>   com conclusão clínica errada.
> - **Sem validação clínica.** Não foi avaliado por nenhum órgão e não é dispositivo médico.
> - Para conduta, leia o protocolo completo. O link vem em toda resposta.

## Requisitos

| O quê | Versão | Para quê |
| --- | --- | --- |
| Python | 3.12+ | runtime |
| [uv](https://docs.astral.sh/uv/) | recente | dependências e venv |
| Um LLM local com API OpenAI-compatible | - | resumo direcionado |
| Espaço em disco | ~1 GB | base DuckDB + PDFs cacheados (protocolos são grandes) |

## Instalação

```bash
git clone https://github.com/fabianofilho/galeno-mcp.git
cd galeno-mcp
uv sync
cp .env.example .env
```

## Configuração

| Variável | Padrão | Observação |
| --- | --- | --- |
| `QWEN_ENDPOINT` | `http://127.0.0.1:8080/v1` | llama.cpp. Ollama: `:11434/v1`. LM Studio: `:1234/v1` |
| `QWEN_MODEL` | `local-model` | llama.cpp e LM Studio aceitam qualquer nome |
| `DUCKDB_PATH` | `./data/pcdt.duckdb` | base local |
| `COLETA_DELAY_SEGUNDOS` | `1` | intervalo entre downloads de PDF |

```bash
uv run pcdt-cli llm                 # confirma o LLM local
uv run pcdt-cli sync --max-pdfs 5   # teste rápido, grava direto na base
uv run pcdt-cli sync --publicar     # coleta (20 PDFs por execução) e troca a base no fim
uv run pcdt-cli consultar asma
uv run pcdt-cli resumir "asma" "paciente gestante"
```

A coleta baixa no máximo `--max-pdfs` protocolos por execução: são ~130 PDFs grandes, e a
ideia é a base completar ao longo de algumas noites em vez de sobrecarregar o portal numa
única. O texto já coletado é preservado entre execuções.

### Sync diário com systemd

O servidor MCP não agenda nada sozinho. O caminho oficial para manter a base atualizada é o
timer systemd de usuário versionado em [`deploy/systemd/`](deploy/systemd/): ele roda
`pcdt-cli sync --publicar` todo dia às 02:40, com até 30 min de atraso aleatório, e recupera
o disparo perdido se a máquina estava desligada.

As units supõem o clone em `~/galeno-mcp` e o `uv` em `~/.local/bin/uv`. Se os
seus caminhos forem outros, edite `WorkingDirectory` e `ExecStart` antes de copiar.

```bash
mkdir -p ~/.config/systemd/user
cp deploy/systemd/galeno-sync.service deploy/systemd/galeno-sync.timer \
  ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now galeno-sync.timer
systemctl --user list-timers galeno-sync.timer   # próximo disparo
journalctl --user -u galeno-sync.service         # saída dos syncs
```

Para o timer rodar sem sessão aberta, habilite `loginctl enable-linger $USER`.

### Ligando ao Claude Code

```bash
claude mcp add galeno --scope user \
  -e DUCKDB_PATH=/caminho/para/galeno-mcp/data/pcdt.duckdb \
  -e QWEN_ENDPOINT=http://127.0.0.1:8080/v1 \
  -e QWEN_MODEL=local-model \
  -- uv --directory /caminho/para/galeno-mcp run galeno-mcp
```

## Uso

### `buscar_pcdt(doenca_ou_condicao: str, limite=10)`

`limite` vai de 1 a 100 e vale para a busca pelo nome; acima disso a chamada é recusada.

Busca primeiro no nome dos PCDTs vigentes:

- sem acento e sem caixa, com as palavras em qualquer ordem, sempre no começo de uma
  palavra ("asma" não casa com "citoplasma");
- trocando algumas siglas pelo nome por extenso (`HAS`, `DPOC`, `DM1`, `DM2`, `TDAH`,
  `LES`, `ELA`, `IC`, `DRC`, entre outras em `nomes.py`);
- aceitando "diabetes"/"diabete" e "mellitus"/"melito", porque a Conitec escreve
  "Diabete Melito Tipo 1".

Devolve até 10 protocolos pelo nome, com `origem: "nome"`. Se o nome não casar, procura o
termo no texto completo e devolve até 5 com `origem: "texto"` e um aviso: esses só citam
o termo e muitas vezes não são o PCDT da condição (por exemplo, "depressão" traz Alzheimer
e Parkinson, que mencionam depressão).

O `identificador` é o nome da condição em minúsculas. Quando o portal pendura uma nota de
revisão no nome, como "Asma (anexo alterado em 04/09/2026)", ela vai para
`nota_atualizacao` e fica fora do identificador. Saída real, da base local em 24/09/2026:

```json
{
  "termo": "acidentes ofídicos",
  "total": 1,
  "resultados": [
    {
      "identificador": "acidentes ofídicos",
      "condicao": "Acidentes Ofídicos",
      "status": "Conitec",
      "portaria": "Portaria SECTICS/MS nº 83 - 07/10/2025 (Publicada em 09/10/2025 )",
      "data_portaria": "2025-10-07",
      "nota_atualizacao": null,
      "url_pdf": "https://www.gov.br/conitec/pt-br/midias/protocolos/pcdt_acidentes_ofidicos_final.pdf/@@display-file/file",
      "url_resumido": "https://www.gov.br/conitec/pt-br/midias/protocolos/2026/pcdt-resumido/pcdt-resumido-acidentes-ofidicos/@@display-file/file",
      "vigente": true,
      "secoes_disponiveis": ["introducao", "diagnostico", "classificacao", "monitoramento", "tratamento"],
      "texto_completo_disponivel": true,
      "extracao_incompleta": false,
      "origem": "nome"
    }
  ],
  "aviso": null
}
```

`status` vem do CSV de dados abertos do Ministério da Saúde e é **parcial**: em 24/09/2026,
só 43 dos 132 PCDTs da listagem tinham status, porque boa parte dos nomes do CSV não
existe na tabela do portal. `status: null` não quer dizer que o protocolo não está
aprovado; a listagem da Conitec só traz PCDTs vigentes.

### `resumir_conduta(pcdt_id: str, contexto_clinico: str)`

Extrai do protocolo a parte que responde ao contexto, em vez de devolver o documento
inteiro. Aceita o `identificador` de `buscar_pcdt` ou o nome da condição sem a nota
de revisão (por exemplo, `asma`). Precisa do LLM local e do texto completo já coletado;
sem um dos dois, devolve só o link do PDF e um aviso dizendo o que faltou. No modo
connector o LLM nunca é chamado e a resposta vem sempre com `resumo: null` (ver
[abaixo](#no-modo-connector-resumir_conduta-não-resume)).

```json
{
  "condicao": "Acidentes Ofídicos",
  "resumo": {
    "resumo": "O paciente deve receber soroterapia antiveneno específica para o tipo de envenenamento.",
    "secao_origem": "1.3. Acesso a soroterapia antiveneno",
    "citacao_literal": "é necessário utilizar a soroterapia antiveneno específica, correspondente ao tipo de envenenamento",
    "citacao_confere": true,
    "fracao_citacao_verificada": 1.0
  },
  "url_pdf": "https://www.gov.br/conitec/..."
}
```

### `buscar_literatura(termo: str, limite=10)`

Busca sob demanda no PubMed (E-utilities) os artigos mais relevantes para um termo, na
hora da chamada; não há base local nem cache. `limite` vai de 1 a 100. Hoje só consulta o
PubMed; Europe PMC fica para uma próxima versão desta tool, e por isso não há garantia de
cobertura de literatura não indexada lá (por exemplo, boa parte da produção brasileira).

A busca aceita a sintaxe normal do PubMed (termos em inglês funcionam melhor; MeSH e
operadores como `AND`/`OR` e aspas para frase exata são aceitos). Os resultados vêm na
ordem de relevância que o próprio PubMed calcula (`sort=relevance`), não por data.

`tipo_estudo` é a lista de tipos de publicação do PubMed (ex. `"Randomized Controlled
Trial"`, `"Review"`, `"Meta-Analysis"`); `"Journal Article"` só aparece quando é o único
tipo registrado, porque sozinho não diz nada sobre o desenho do estudo. Saída real,
abreviada por tamanho (13/11/2026):

```json
{
  "termo": "metformin type 2 diabetes randomized controlled trial",
  "retornados": 1,
  "resultados": [
    {
      "pmid": "35965421",
      "doi": "10.1024/0300-9831/a000760",
      "fonte": "pubmed",
      "titulo": "Anti-hyperglycemic effects of propolis or metformin in type 2 diabetes mellitus.",
      "resumo": "Background: The aim of this study was to evaluate the effect of propolis or metformin versus placebo on glycemic control... (resumo completo na resposta real)",
      "ano": 2023,
      "tipo_estudo": ["Randomized Controlled Trial"],
      "url": "https://pubmed.ncbi.nlm.nih.gov/35965421/"
    }
  ],
  "aviso": null
}
```

Sem chave da NCBI, o limite é de 3 requisições por segundo (10 com `PUBMED_API_KEY` no
`.env`); para uma busca por vez isso nunca é alcançado. Falha de rede ou resposta
inesperada do PubMed vira `aviso`, nunca uma exceção.

## A citação é conferida, não só pedida

O prompt exige a citação literal do trecho que sustenta o resumo. Um modelo pequeno às
vezes "cita" parafraseando, ou, pior, costura frases reais de partes diferentes do
documento num único bloco de aspas. Então o código confere:

| Campo | O que significa |
| --- | --- |
| `citacao_confere` | a citação existe inteira e **contígua** no protocolo |
| `fracao_citacao_verificada` | quanto dela existe, frase a frase (0 a 1) |

Fração alta com `citacao_confere: false` é o caso mais traiçoeiro: parece legítimo na
leitura e não é. Marcadores de omissão ("[...]", "(...)", reticências) nas pontas da
citação são ignorados; no meio, significam que algo foi pulado, e a citação deixa de
contar como contígua. Isso aconteceu no primeiro teste real deste projeto, com o PCDT de
Acidentes Ofídicos, e é por isso que os dois campos existem.

## Modo connector (servidor HTTP)

Por padrão o servidor fala **stdio**: o cliente sobe o processo na máquina de quem usa.
Com `TRANSPORTE=streamable-http`, ele vira um servidor alcançável pela rede, que é o que
o Claude aceita como custom connector.

```bash
TRANSPORTE=streamable-http HTTP_PORTA=8000 uv run galeno-mcp
```

| Variável | Padrão | Observação |
| --- | --- | --- |
| `TRANSPORTE` | `stdio` | `streamable-http` liga o modo connector |
| `HTTP_HOST` / `HTTP_PORTA` / `HTTP_PATH` | `127.0.0.1` / `8000` / `/mcp` | |
| `HTTP_STATELESS` | `true` | cada requisição independente; escala melhor |
| `HTTP_LIMITE_GLOBAL_POR_MINUTO` | `1200` | o teto que protege a máquina |
| `HTTP_LIMITE_POR_MINUTO` | `600` | por origem, contra chamada direta |
| `HTTP_HOSTS_PUBLICOS` | vazio | nomes públicos aceitos no `Host`, separados por vírgula |

**Por que dois limites.** Quando o Claude chama um connector remoto, as requisições chegam
dos **IPs da Anthropic**, não do usuário final. Limitar só por IP colocaria todos os
usuários no mesmo balde: ou derruba todo mundo junto, ou não protege nada. O teto global é
o que vale para esse tráfego; o por origem serve contra quem chama o servidor direto.
`X-Forwarded-For` só é considerado quando a conexão vem do loopback (o proxy local), e
vale a entrada mais à direita, a que o proxy acrescentou.

### No modo connector, `resumir_conduta` não resume

O servidor HTTP não chama o LLM. Resumir sob demanda faria quem hospeda pagar inferência
para qualquer pessoa que chame o connector. Não existe cache de resumos neste projeto
(cada resumo depende do contexto clínico perguntado), então, nesse modo, a tool devolve
o identificador, a condição, o link do PDF, `resumo: null` e um aviso dizendo que nenhum
resumo foi gerado. Nada é inventado no lugar. `buscar_pcdt` e `buscar_literatura` funcionam
igual nos dois modos.

### Atrás de um proxy ou túnel, declare o nome público

O SDK do MCP valida o cabeçalho `Host` e responde **421 Invalid Host** ao que não
reconhece. É proteção contra DNS rebinding, um ataque em que um site qualquer faz o
navegador da vítima conversar com um servidor que só deveria ser local. Atrás de um
túnel, o `Host` que chega é o nome público, então ele precisa ser declarado:

```bash
HTTP_HOSTS_PUBLICOS=mcp.exemplo.ts.net
```

O loopback continua valendo junto, porque é assim que se testa o servidor de dentro da
máquina.

### Login com a conta do IA.med (desligado por padrão)

Com `MCP_LOGIN=supabase`, o connector só atende quem entrou com a conta do
IA.med (app.iamed.cc) e tem o plano mínimo configurado, ou trial ativo, pela mesma
regra do app. O login é emitido pelo servidor OAuth 2.1 do Supabase do IA.med; o
servidor só confere o token (ES256, pela chave pública do projeto) e lê o plano em
`profiles` com o token do próprio usuário. Não há chave de serviço. Sem a variável,
nada muda: o servidor atende sem login.

| Variável | Para quê |
| --- | --- |
| `MCP_LOGIN` | `supabase` liga; vazio deixa aberto |
| `MCP_LOGIN_RECURSO` | URL pública exata do MCP, por exemplo `https://mcp.iamed.cc/galeno/mcp` |
| `MCP_LOGIN_PLANO_MINIMO` | `interno`, `residente` (padrão), `especialista`, `doutor` ou `pos-doc` |
| `MCP_LOGIN_LIMITE_POR_USUARIO` | requisições por minuto por usuário, 60 por padrão |
| `MCP_LOGIN_EMISSORES` | emissores aceitos no token, separados por vírgula; vazio é `SUPABASE_URL` + `/auth/v1` |
| `MCP_LOGIN_AUTH_PUBLICA` | domínio próprio do Supabase, por exemplo `https://auth.iamed.cc` |
| `SUPABASE_URL` | projeto do IA.med, já no padrão |
| `SUPABASE_ANON_KEY` | chave anon ou publishable; chave secreta é recusada na subida |

Respostas: 401 sem token ou com token inválido, 403 sem o plano (com o link para
a página de planos), 503 quando não dá para ler o plano. Com login ligado, o
servidor não sobe sem a chave anon e sem `MCP_LOGIN_RECURSO` em https. O
`mcp_server/login.py` é cópia idêntica do iamed-mcp; o exemplo de drop-in está em
`deploy/systemd/galeno-connector.service.d/70-login.conf.example`.

### Rodar como serviço

[`deploy/systemd/galeno-connector.service`](deploy/systemd/galeno-connector.service)
é a unit de usuário do servidor HTTP. Ela escuta só em `127.0.0.1:8104`; expor para fora é
uma camada à parte (proxy reverso com TLS ou túnel) que aponta para essa porta. Ajuste
`HTTP_HOSTS_PUBLICOS` para o seu nome público antes de habilitar.

```bash
cp deploy/systemd/galeno-connector.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now galeno-connector.service
```

### O sync não interrompe quem está lendo

`pcdt-cli sync --publicar` constrói a base nova ao lado e troca as duas por rename no
fim. O servidor abre a base somente para leitura a cada requisição; quem já abriu continua
no arquivo antigo até fechar, e quem abrir depois pega o novo. É o modo que o timer usa,
e por dois motivos.

O primeiro é a concorrência: o DuckDB não aceita leitor e escritor de processos diferentes
ao mesmo tempo. Sem a troca, as consultas durante a coleta (até uma hora, com os downloads
de PDF) recebiam o aviso de base travada em vez de resultado, e um sync que começasse no
instante de uma consulta falhava.

O segundo é o tamanho. O DuckDB não devolve o espaço das páginas antigas, e a coleta
reescreve o texto completo dos protocolos todo dia: em 11/10/2026, depois de semanas de
syncs diários, o arquivo estava em **1.062 MB para 132 protocolos**, contra 49 MB
compactado. A base nova é clonada da servida com `COPY FROM DATABASE`, e a cópia já sai
compactada.

Sem `--publicar`, o sync grava direto em `DUCKDB_PATH`, que é o que se quer num teste
rápido com `--max-pdfs`. A troca recusa publicar uma base que encolheu mais de 10% em
número de protocolos, para coleta interrompida não substituir a base boa em silêncio;
quando a queda é real, `--forcar` publica.

## Limitações conhecidas

**Conferir a citação não pega erro de interpretação.** Num teste com "paciente picado por
cascavel", o modelo local devolveu uma citação **real e contígua** do protocolo e mesmo
assim classificou o caso como envenenamento **botrópico**, quando cascavel é **crotálico**.
A citação estava certa; o raciocínio em cima dela, errado. Esta é a limitação mais
importante do projeto.

**O protocolo é truncado antes de ir para o modelo.** Protocolos passam de 200 mil
caracteres; o recorte prioriza a vizinhança das palavras do contexto perguntado, mas pode
cortar fora a parte relevante.

**A segmentação por seções é heurística.** A estrutura dos PCDTs varia entre protocolos
antigos e novos. Quando os títulos não são reconhecíveis, `secoes_disponiveis` vem vazio e
só o texto corrido fica disponível, de propósito, para não inventar estrutura.

**A base começa quase vazia.** Por causa do teto de PDFs por execução, os primeiros syncs
trazem a listagem completa mas pouco texto. `texto_completo_disponivel` diz quais já têm.
Na instância do mantenedor, em 24/09/2026, eram 64 de 132 com texto; no ritmo de 20 PDFs
por noite, a base deve completar em cerca de 4 syncs (estimativa). Até lá, PCDTs como
hipertensão arterial sistêmica e os de HIV aparecem na consulta, mas `resumir_conduta`
responde que o texto ainda não foi coletado. `pcdt-cli schema` mostra a contagem.

**Quando o PCDT muda, o texto antigo é descartado.** Se a URL do PDF, a data da portaria
ou a nota de revisão mudarem, o sync reextrai o texto, com prioridade na cota da noite. Se
não couber na cota, ou se o download falhar, o protocolo fica sem texto até um sync
conseguir baixar o PDF novo, em vez de resumir a versão velha com o link da nova. Quando
só a nota ou a portaria mudam e a URL continua a mesma, o PDF velho sai do cache em disco
na hora, para não ser reextraído depois.

**O status é parcial.** Ver a seção de `buscar_pcdt`.

**A busca no texto é um último recurso.** Ela acha protocolos que citam o termo, não o
PCDT da condição. Siglas fora da lista de `nomes.py` também caem nela.

**Listagem parcial não despromove ninguém.** Se a listagem do portal trouxer menos de 80%
dos PCDTs vigentes na base, o sync não tira ninguém de vigente e deixa um aviso no journal.

**PDFs digitalizados não têm camada de texto.** Nesses casos o registro fica com
`extracao_incompleta: true` e só os metadados.

**As URLs das fontes podem mudar.** Estão em `coleta/listagem.py`, confirmadas em
20/09/2026. Observação prática: os links `.csv` que o portal de dados abertos exibe estão
desatualizados e devolvem 403; os que funcionam terminam em `.zip`.

## Privacidade

- **Sai da máquina:** requisições ao `gov.br/conitec` e ao bucket de dados abertos do
  Ministério da Saúde, para a listagem e os PDFs públicos.
- **Não sai:** a condição e o contexto clínico que você consulta ficam entre a base local
  e o seu LLM local.
- Sem telemetria, sem analytics.
- **No modo connector**, o que você consulta passa pela máquina que hospeda o servidor
  (e pelo túnel ou proxy na frente dela). O contexto clínico não vai para LLM nenhum,
  porque nesse modo o LLM não é chamado.

Atenção: o `contexto_clinico` que você digita vai para o seu LLM. Se ele estiver
hospedado fora da sua máquina, o texto vai junto, este projeto não impede isso, ao
contrário do `revisor-notas-mcp`.

## Atualizando de uma base anterior

A versão 0.1.0 tira a nota de revisão do identificador e cria a coluna
`nota_atualizacao`. A migração roda no próximo `pcdt-cli sync` (ou em qualquer abertura
da base para escrita, como `pcdt-cli schema`), preserva o texto já extraído e refaz o
índice FTS. Até lá, o servidor continua lendo a
base antiga: os identificadores aparecem com a nota, e `resumir_conduta` aceita o nome
sem ela.

## Segurança

Ver [SECURITY.md](SECURITY.md). Mudanças por versão em [CHANGELOG.md](CHANGELOG.md).

## Contribuindo

Veja [CONTRIBUTING.md](CONTRIBUTING.md). Não rode a coleta em loop contra o portal.

## Licença e atribuição

[Apache License 2.0](LICENSE): escolhida por o projeto tocar em conduta clínica.

Construído no contexto do [IA.med](https://iamed.cc).
