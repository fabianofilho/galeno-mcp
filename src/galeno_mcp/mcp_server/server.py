"""Entrypoint do Galeno (MCP de contexto clínico): stdio por padrão, HTTP no modo connector."""

from __future__ import annotations

import base64
import logging
import sys
from pathlib import Path
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.types import Icon, ToolAnnotations
from pydantic import Field

from galeno_mcp.config import Config, carregar_config
from galeno_mcp.mcp_server.capacidades import esconder_o_que_nao_existe
from galeno_mcp.mcp_server.limite import LimitadorPorOrigem, origem_da_requisicao
from galeno_mcp.mcp_server.login import LoginSupabase
from galeno_mcp.mcp_server.tools.literatura import RespostaLiteratura
from galeno_mcp.mcp_server.tools.literatura import buscar_literatura as _buscar_literatura
from galeno_mcp.mcp_server.tools.pcdt import RespostaConsulta
from galeno_mcp.mcp_server.tools.pcdt import buscar_pcdt as _buscar_pcdt
from galeno_mcp.mcp_server.widgets import (
    MIME_WIDGET,
    TITULO_CONSULTA,
    URI_CONSULTA,
    html_da_consulta,
)

logger = logging.getLogger(__name__)

# Ícone do servidor e das tools, no molde da família (ecg-mcp): o robô do IA.med
# com prancheta com check no visor. Em data URI, e não URL: o cliente precisa ver o
# ícone antes de autenticar, e o endereço do Funnel é um só para todos os servidores.
ICONE = [
    Icon(
        src="data:image/svg+xml;base64,"
        + base64.b64encode((Path(__file__).parent / "icone.svg").read_bytes()).decode(),
        mime_type="image/svg+xml",
        sizes=["any"],
    )
]

mcp = MCPServer("galeno-mcp", version="0.1.0", icons=ICONE)

# As duas ferramentas só leem. O PubMed fica fora daqui, por isso o mundo aberto nela.
_SOMENTE_LEITURA = ToolAnnotations(
    read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
)


@mcp.resource(
    URI_CONSULTA,
    name="consulta",
    title=TITULO_CONSULTA,
    description="Cartão de cada protocolo de buscar_pcdt, com o link do PDF oficial (MCP App).",
    mime_type=MIME_WIDGET,
)
def _cartao_consulta() -> str:
    return html_da_consulta()


# Teto do parâmetro limite. O connector é público: sem teto, uma chamada com
# limite enorme devolve a base inteira e um cliente em laço multiplica isso.
LIMITE_MAXIMO = 100


@mcp.tool(
    title="Protocolos clínicos do SUS (PCDT)",
    annotations=_SOMENTE_LEITURA.model_copy(update={"title": "Protocolos clínicos do SUS (PCDT)"}),
    icons=ICONE,
    meta={"ui": {"resourceUri": URI_CONSULTA}, "ui/resourceUri": URI_CONSULTA},
)
async def buscar_pcdt(
    doenca_ou_condicao: str,
    limite: Annotated[int, Field(ge=1, le=LIMITE_MAXIMO)] = 10,
    detalhe: Annotated[str | None, Field(max_length=200)] = None,
) -> RespostaConsulta:
    """Acha o PCDT vigente do Ministério da Saúde para uma doença ou condição.

    PCDT é o Protocolo Clínico e Diretrizes Terapêuticas do SUS. A busca é pelo nome,
    sem acento, com algumas siglas ("HAS", "DPOC", "DM2"). Se o nome não casar, vêm os
    protocolos que só citam o termo no texto, com origem="texto" e um aviso: muitas vezes
    não são o PCDT da condição.

    É consulta a documento público: devolve condição, portaria, links do PDF completo e do
    resumido, seções e, com `detalhe`, trechos literais. Não analisa caso de paciente, não
    resume e não recomenda conduta. O protocolo completo está no link do PDF.

    `total` conta quantos casam na base e `retornados`, quantos vieram. O status vem dos
    dados abertos e só existe para parte dos PCDTs; null não indica protocolo sem aprovação.

    Args:
        doenca_ou_condicao: nome da doença ou condição, por exemplo "asma".
        limite: quantos protocolos trazer, de 1 a 100 pelo nome e até 20 pelo texto.
        detalhe: o assunto dentro do protocolo, em poucas palavras, por exemplo
            "critérios de inclusão". É tema, não caso: dado de paciente não faz parte dele.
    """
    config = carregar_config()
    return await _buscar_pcdt(
        doenca_ou_condicao, caminho_db=str(config.duckdb_path), limite=limite, detalhe=detalhe
    )


@mcp.tool(
    title="Artigos do PubMed",
    annotations=_SOMENTE_LEITURA.model_copy(
        update={"title": "Artigos do PubMed", "open_world_hint": True}
    ),
    icons=ICONE,
)
async def buscar_literatura(
    termo: str,
    limite: Annotated[int, Field(ge=1, le=LIMITE_MAXIMO)] = 10,
) -> RespostaLiteratura:
    """Busca sob demanda no PubMed os artigos mais relevantes para um termo.

    Hoje só consulta o PubMed (E-utilities); Europe PMC fica para uma próxima
    versão desta tool. Os resultados vêm na ordem de relevância que o próprio
    PubMed calcula, não por data de publicação.

    Cada resultado traz PMID, DOI (quando existe), título, resumo (abstract,
    quando o PubMed tem um), ano e o(s) tipo(s) de estudo (ex. "Randomized
    Controlled Trial", "Review", "Meta-Analysis"); "Journal Article" só
    aparece quando é o único tipo registrado, porque sozinho não diz nada
    sobre o desenho do estudo.

    Traz o resumo (abstract) quando o PubMed tem um, mas não o texto completo
    do artigo.

    Args:
        termo: termo de busca, nos mesmos moldes de uma busca no PubMed
            (aceita operadores como AND/OR e aspas para frase exata).
        limite: quantos artigos trazer, de 1 a 100.
    """
    config = carregar_config()
    return await _buscar_literatura(termo, limite=limite, api_key=config.pubmed_api_key)


def _seguranca_de_transporte(config: Any) -> Any:
    """Regras de Host/Origin quando o servidor atende por um nome publico.

    O SDK so liga a protecao contra DNS rebinding sozinho quando o bind e
    loopback, e ai aceita apenas Host de loopback. Atrás de um tunel ou proxy o
    Host que chega e o nome publico, e a requisição legitima levaria 421. Em vez
    de desligar a checagem, declaramos os nomes por onde o servidor responde.

    Devolve None quando não ha nome publico configurado, deixando o padrao do
    SDK valer.
    """
    if not config.http_hosts_publicos:
        return None

    from mcp.server.transport_security import TransportSecuritySettings

    hosts: list[str] = ["127.0.0.1:*", "localhost:*", "[::1]:*"]
    origens: list[str] = ["http://127.0.0.1:*", "http://localhost:*"]
    for nome in config.http_hosts_publicos:
        # Com e sem porta: atrás de TLS o Host costuma vir sem o ":443".
        hosts += [nome, f"{nome}:*"]
        origens += [f"https://{nome}", f"https://{nome}:*"]
    return TransportSecuritySettings(allowed_hosts=hosts, allowed_origins=origens)


def _com_limite(app: Any, limite_por_minuto: int, limite_global: int) -> Any:
    """Embrulha o app ASGI com o teto de requisições por origem.

    O `run()` do SDK não aceita middleware, então o app e construido por
    `streamable_http_app()`, embrulhado aqui e servido por uvicorn.
    """
    limitador = LimitadorPorOrigem(limite_por_minuto, limite_global)

    async def middleware(scope: Any, receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await app(scope, receive, send)
            return
        origem = origem_da_requisicao(scope)
        if not limitador.permitir(origem):
            logger.warning("limite %s excedido (origem %s)", limitador.motivo_ultima_recusa, origem)
            await send(
                {
                    "type": "http.response.start",
                    "status": 429,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"retry-after", b"60"),
                    ],
                }
            )
            await send(
                {
                    "type": "http.response.body",
                    "body": b'{"erro":"limite de requisicoes excedido; tente em 1 minuto"}',
                }
            )
            return
        await app(scope, receive, send)

    return middleware


def _app_http(config: Config) -> Any:
    """App ASGI do modo connector: o MCP, o login (se ligado) e o limite por origem.

    O login fica por dentro do limite: quem estoura o teto da máquina é barrado
    antes de o servidor gastar uma leitura no Supabase.
    """
    app: Any = mcp.streamable_http_app(
        streamable_http_path=config.http_path,
        stateless_http=config.http_stateless,
        host=config.http_host,
        transport_security=_seguranca_de_transporte(config),
    )
    if config.mcp_login == "supabase":
        login = LoginSupabase(
            supabase_url=config.supabase_url,
            chave_anon=config.supabase_anon_key.get_secret_value(),
            recurso=config.mcp_login_recurso,
            caminho_mcp=config.http_path,
            plano_minimo=config.mcp_login_plano_minimo,
            limite_por_usuario=config.mcp_login_limite_por_usuario,
            emissores=config.mcp_login_emissores or None,
            auth_publica=config.mcp_login_auth_publica or None,
        )
        app = login.proteger(app)
        logger.info(
            "login ligado: plano %s ou acima, recurso %s",
            config.mcp_login_plano_minimo,
            config.mcp_login_recurso,
        )
    return _com_limite(app, config.http_limite_por_minuto, config.http_limite_global_por_minuto)


def main() -> None:
    """Sobe o servidor MCP. Stdio por padrao; HTTP no modo connector."""
    config = carregar_config()
    # Este servidor so tem tools. Anunciar prompts e resources faria quem mapeia
    # o servidor gastar chamadas para descobrir lista vazia.
    esconder_o_que_nao_existe(mcp)
    logging.basicConfig(
        level=getattr(logging, config.log_level.upper(), logging.INFO),
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    if config.transporte == "stdio":
        logger.info("galeno-mcp subindo em stdio (base em %s)", config.duckdb_path)
        mcp.run(transport="stdio")
        return

    # Modo connector. A base é aberta somente para leitura a cada requisição e o
    # sync roda FORA deste processo. Hoje o sync grava
    # direto no arquivo servido: enquanto ele roda, as consultas recebem o aviso
    # de base travada (ver README, modo connector).
    import uvicorn

    app = _app_http(config)
    logger.info(
        "galeno-mcp em http://%s:%d%s (stateless=%s, limite %d/min por origem e "
        "%d/min global, base=%s)",
        config.http_host,
        config.http_porta,
        config.http_path,
        config.http_stateless,
        config.http_limite_por_minuto,
        config.http_limite_global_por_minuto,
        config.duckdb_path,
    )
    # Parada: sem este prazo o uvicorn espera as conexões SSE do claude.ai fecharem e o
    # serviço só saía no SIGKILL do systemd (90 s padrão, 15 s desde 25/10/2026).
    # Cinco segundos bastam para terminar a requisição em curso.
    uvicorn.run(
        app,
        host=config.http_host,
        port=config.http_porta,
        log_level="warning",
        timeout_graceful_shutdown=5,
    )


if __name__ == "__main__":
    main()
