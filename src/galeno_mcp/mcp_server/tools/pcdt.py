"""A tool de consulta aos protocolos."""

from __future__ import annotations

import json
import logging
import math
import re
import unicodedata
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
    trechos: list[str] = Field(
        default_factory=list,
        description=(
            "Só com 'detalhe': até 3 trechos literais do protocolo que mais citam esse assunto, "
            "na ordem do texto. Não são o protocolo inteiro: exceções podem estar em outra parte. "
            "O texto vem do PDF: o número da referência sai colado na palavra ou na medida, e "
            "tabela perde as colunas. Dose e esquema estão certos só no PDF, em url_pdf."
        ),
    )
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


MAX_TRECHOS = 3
CARACTERES_DO_TRECHO = 900
# Teto da resposta: os trechos só vêm nos primeiros protocolos.
PROTOCOLOS_COM_TRECHOS = 3
_LINHA_DE_SUMARIO = re.compile(r"\.{4,}|(?:\. ){4,}")
# Marcas de item de bibliografia: o PCDT tem várias listas, no meio e nos apêndices.
_BIBLIOGRAFIA = re.compile(r"(?:19|20)\d{2} ?;|et al\.|\bdoi\b|\[Internet\]|Dispon[íi]vel em")


def _simples(texto: str) -> str:
    """Minúsculas sem acento, para comparar."""
    decomposto = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in decomposto if not unicodedata.combining(c))


def _radicais(detalhe: str) -> list[str]:
    """Palavras do detalhe sem a desinência: "adulto" casa com "adultos"."""
    palavras = {p for p in re.split(r"\W+", _simples(detalhe)) if len(p) >= 4}
    return sorted(p[:-2] if len(p) >= 7 else p[:-1] if len(p) >= 5 else p for p in palavras)


def _blocos(texto: str) -> list[str]:
    """O texto em pedaços de linhas inteiras, sem o sumário e sem as listas de referências."""
    blocos: list[str] = []
    atual: list[str] = []
    tamanho = 0
    for linha in texto.splitlines():
        if _LINHA_DE_SUMARIO.search(linha):
            continue
        # Fecha no fim de uma frase, para o trecho não parar no meio de um "exceto".
        if tamanho >= CARACTERES_DO_TRECHO * 0.6 and atual and atual[-1].rstrip().endswith("."):
            blocos.append(" ".join(atual))
            atual, tamanho = [], 0
        elif tamanho >= CARACTERES_DO_TRECHO:
            blocos.append(" ".join(atual) + "...")
            atual, tamanho = [], 0
        atual.append(linha.strip())
        tamanho += len(linha)
    if atual:
        blocos.append(" ".join(atual))
    limpos = (re.sub(r"\s+", " ", b).strip() for b in blocos)
    return [b for b in limpos if len(_BIBLIOGRAFIA.findall(b)) < 3]


def _trechos(texto: str | None, detalhe: str) -> list[str]:
    """Os trechos literais que mais citam o detalhe. Palavra que está em quase todo o
    protocolo pesa pouco, senão "tratamento" escolheria qualquer um."""
    radicais = _radicais(detalhe)
    if not texto or not radicais:
        return []
    blocos = _blocos(texto)
    presentes = [{r for r in radicais if re.search(rf"\b{r}", b)} for b in map(_simples, blocos)]
    peso = {
        r: math.log(1 + len(blocos) / n) for r in radicais if (n := sum(r in p for p in presentes))
    }
    notas = [sum(peso[r] for r in p) for p in presentes]
    melhores = sorted((i for i, n in enumerate(notas) if n), key=lambda i: (-notas[i], i))
    return [blocos[i] for i in sorted(melhores[:MAX_TRECHOS])]


def _para_modelo(
    linha: dict[str, Any], origem: Literal["nome", "texto"] = "nome", detalhe: str | None = None
) -> Protocolo:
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
        trechos=_trechos(linha.get("texto_completo"), detalhe) if detalhe else [],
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
    detalhe: str | None = None,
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
        resultados=[
            _para_modelo(linha, origem, detalhe if i < PROTOCOLOS_COM_TRECHOS else None)
            for i, linha in enumerate(linhas)
        ],
        aviso=aviso,
    )
