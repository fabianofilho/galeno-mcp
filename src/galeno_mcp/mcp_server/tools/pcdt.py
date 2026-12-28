"""A tool de consulta aos protocolos."""

from __future__ import annotations

import json
import logging
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

from galeno_mcp.store.db import BaseIndisponivel, conectar
from galeno_mcp.store.queries import (
    buscar_condicao,
    buscar_no_texto,
    contar_condicao,
    contar_no_texto,
)

logger = logging.getLogger(__name__)

AVISO_BASE_VAZIA = (
    "A base local ainda não foi sincronizada com o portal da Conitec. "
    "Rode 'pcdt-cli sync' antes de consultar."
)
AVISO_BASE_TRAVADA = (
    "A base local existe mas não pôde ser lida agora, provavelmente há uma coleta em "
    "andamento. Tente de novo em alguns minutos."
)
AVISO_SO_NO_TEXTO = (
    "Nenhum PCDT com esse nome. Estes protocolos apenas citam o termo no texto e podem "
    "não ter relação com a condição; não trate nenhum deles como o PCDT dela."
)
# Teto da busca no texto. Quem cai nela é quem não achou o PCDT pelo nome, e os
# achados só citam o termo; mais que isso vira ruído na resposta.
TETO_TEXTO = 20


class Protocolo(BaseModel):
    """Um PCDT, sempre com o link do documento oficial."""

    identificador: str
    condicao: str
    status: str | None = None
    portaria: str | None = None
    data_portaria: date | None = None
    nota_atualizacao: str | None = Field(
        default=None,
        description="Nota de revisão que o portal põe ao lado do nome, ex. 'Anexo alterado em ...'",
    )
    url_pdf: str | None = None
    url_resumido: str | None = None
    vigente: bool = True
    secoes_disponiveis: list[str] = Field(default_factory=list)
    texto_completo_disponivel: bool = False
    extracao_incompleta: bool = False
    origem: Literal["nome", "texto"] = Field(
        default="nome",
        description=(
            "'nome': o termo casou com o nome do PCDT. 'texto': o nome não casou e o "
            "protocolo só cita o termo em algum ponto do texto"
        ),
    )


class RespostaConsulta(BaseModel):
    termo: str
    total: int = Field(
        description=(
            "Quantos protocolos casam com o termo na base inteira, não quantos vieram "
            "nesta resposta. Um termo comum aparece no texto de dezenas: 'diabetes' "
            "aparece em 47 dos 132."
        )
    )
    retornados: int = Field(
        default=0, description="Quantos vieram em 'resultados', no máximo 'limite'"
    )
    truncado: bool = Field(
        default=False,
        description=(
            "True quando total > retornados. Não conte os resultados para dizer quantos "
            "protocolos tratam do assunto: use 'total'. Se 'limite' ainda não chegou ao "
            "teto (100 pelo nome, 20 no texto), aumente-o para ver mais."
        ),
    )
    resultados: list[Protocolo]
    aviso: str | None = None


def _para_modelo(linha: dict[str, Any], origem: Literal["nome", "texto"] = "nome") -> Protocolo:
    secoes: list[str] = []
    if linha.get("secoes_json"):
        try:
            secoes = list(json.loads(linha["secoes_json"]).keys())
        except (json.JSONDecodeError, AttributeError):
            secoes = []
    return Protocolo(
        identificador=linha["identificador"],
        condicao=linha["condicao"],
        status=linha.get("status"),
        portaria=linha.get("portaria"),
        data_portaria=linha.get("data_portaria"),
        nota_atualizacao=linha.get("nota_atualizacao"),
        url_pdf=linha.get("url_pdf"),
        url_resumido=linha.get("url_resumido"),
        vigente=bool(linha.get("vigente", True)),
        secoes_disponiveis=secoes,
        texto_completo_disponivel=bool(linha.get("texto_completo")),
        extracao_incompleta=bool(linha.get("extracao_incompleta", False)),
        origem=origem,
    )


def _ler(caminho_db: str, funcao: Any) -> tuple[Any, str | None]:
    try:
        with conectar(caminho_db, somente_leitura=True) as conexao:
            return funcao(conexao), None
    except FileNotFoundError:
        return None, AVISO_BASE_VAZIA
    except BaseIndisponivel as erro:
        logger.warning("base indisponível: %s", erro)
        return None, AVISO_BASE_TRAVADA
    except Exception:  # noqa: BLE001 - nenhuma falha de base derruba a tool
        logger.exception("falha ao consultar a base")
        return None, AVISO_BASE_TRAVADA


async def buscar_pcdt(
    doenca_ou_condicao: str,
    *,
    caminho_db: str,
    limite: int = 10,
    teto_texto: int = TETO_TEXTO,
) -> RespostaConsulta:
    """PCDT vigente para uma doença ou condição.

    Busca primeiro pelo nome da condição; se não achar, procura no texto dos
    protocolos, porque uma condição pode ser tratada dentro do PCDT de outra.
    Resultados do texto vêm marcados com ``origem="texto"`` e com um aviso, porque
    muitas vezes só mencionam o termo de passagem. No texto, ``limite`` vale até
    ``teto_texto``.
    """
    termo = doenca_ou_condicao.strip()
    limite_texto = min(limite, teto_texto)
    if not termo:
        return RespostaConsulta(termo=termo, total=0, resultados=[], aviso="Informe uma condição.")

    def consulta(conexao: Any) -> tuple[list[dict[str, Any]], Literal["nome", "texto"], int]:
        achados = buscar_condicao(conexao, termo, limite=limite)
        if achados:
            return achados, "nome", contar_condicao(conexao, termo)
        return (
            buscar_no_texto(conexao, termo, limite=limite_texto),
            "texto",
            contar_no_texto(conexao, termo),
        )

    resultado, aviso = _ler(caminho_db, consulta)
    if resultado is None:
        return RespostaConsulta(termo=termo, total=0, resultados=[], aviso=aviso)

    linhas, origem, total = resultado
    truncado = total > len(linhas)
    if not linhas:
        aviso = "Nenhum PCDT encontrado para essa condição."
    elif origem == "texto":
        aviso = AVISO_SO_NO_TEXTO
    if truncado:
        # Bug real (15/11/2026): o texto devolvia 5 com limite=10 e o aviso mandava
        # aumentar o limite, que não mudava nada. Só sugere aumentar se adianta.
        if origem == "texto" and limite >= teto_texto:
            mais = f"a busca no texto devolve no máximo {teto_texto} por chamada."
        else:
            mais = "aumente 'limite' para ver mais."
        aviso = (
            f"{aviso or ''} Casaram {total} protocolos e estão aqui os {len(linhas)} "
            f"primeiros. Não conte os resultados para dizer quantos tratam do assunto: "
            f"use 'total'; {mais}"
        ).strip()
    return RespostaConsulta(
        termo=termo,
        total=total,
        retornados=len(linhas),
        truncado=truncado,
        resultados=[_para_modelo(linha, origem) for linha in linhas],
        aviso=aviso,
    )
