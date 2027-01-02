"""Trechos literais por assunto e o cartão de buscar_pcdt."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from mcp import Client

from galeno_mcp.mcp_server import server
from galeno_mcp.mcp_server.tools.pcdt import MAX_TRECHOS, _trechos, buscar_pcdt
from galeno_mcp.mcp_server.widgets import URI_CONSULTA, html_da_consulta
from galeno_mcp.store.db import conectar
from galeno_mcp.store.queries import gravar

ENCHE = "O tratamento segue o protocolo e o acompanhamento é regular em todos os casos.\n" * 9
TEXTO = (
    "1. INTRODUÇÃO ........................................ 4\n"
    "2. GESTANTES ......................................... 9\n"
    + ENCHE
    + "Gestantes podem usar o tratamento, exceto no primeiro trimestre.\n"
    + ENCHE
    + "O monitoramento da função renal é mensal.\n"
    + ENCHE
    + "12. Silva A, et al. Gestantes e asma. Rev X. 2020;3(2). doi 10.1\n" * 9
)


def test_trecho_e_literal_e_nao_vem_do_sumario_nem_da_bibliografia() -> None:
    trechos = _trechos(TEXTO, "uso em gestante")
    assert len(trechos) == 1
    assert "exceto no primeiro trimestre." in trechos[0]
    assert "....." not in trechos[0] and "doi" not in trechos[0]
    assert trechos[0] in re.sub(r"\s+", " ", TEXTO)


def test_palavra_comum_nao_ganha_da_rara() -> None:
    assert "função renal" in " ".join(_trechos(TEXTO, "tratamento função renal"))


@pytest.mark.parametrize("detalhe", ["", "de em", "transplante"])
def test_sem_assunto_no_texto_nao_inventa(detalhe: str) -> None:
    assert _trechos(TEXTO, detalhe) == []


def test_sem_texto_coletado_nao_traz_trecho() -> None:
    assert _trechos(None, "gestante") == []


def _base(tmp_path: Path) -> str:
    caminho = tmp_path / "t.duckdb"
    with conectar(caminho) as conexao:
        gravar(
            conexao,
            [
                {
                    "identificador": f"asma {i}",
                    "condicao": f"Asma {i}",
                    "url_pdf": "https://www.gov.br/x.pdf",
                    "texto_completo": TEXTO * 3,
                    "vigente": True,
                }
                for i in range(5)
            ],
        )
    return str(caminho)


async def test_trechos_so_com_detalhe_e_so_nos_primeiros(tmp_path: Path) -> None:
    base = _base(tmp_path)
    sem = await buscar_pcdt("asma", caminho_db=base)
    assert [r.trechos for r in sem.resultados] == [[]] * 5
    com = await buscar_pcdt("asma", caminho_db=base, detalhe="gestante")
    assert [len(r.trechos) for r in com.resultados] == [MAX_TRECHOS] * 3 + [0, 0]


async def test_ferramenta_aponta_para_o_cartao_e_tem_titulo() -> None:
    async with Client(server.mcp) as c:
        ferramentas = {t.name: t for t in (await c.list_tools()).tools}
        cartao = (await c.read_resource(URI_CONSULTA)).contents[0]
    assert set(ferramentas) == {"buscar_pcdt", "buscar_literatura"}
    assert (ferramentas["buscar_pcdt"].meta or {})["ui"]["resourceUri"] == URI_CONSULTA
    for t in ferramentas.values():
        assert t.annotations and t.annotations.title == t.title and t.annotations.read_only_hint
    assert cartao.text == html_da_consulta()  # type: ignore[union-attr]


def test_cartao_e_um_arquivo_so_e_nao_vira_html() -> None:
    html = html_da_consulta()
    assert "/*__" not in html and "__TITULO__" not in html and "__ID__" not in html
    assert not re.search(r"""(?:src|href)\s*=\s*["']https?:""", html)
    assert "innerHTML" not in html and "insertAdjacentHTML" not in html
    assert "Leia o protocolo completo antes de decidir" in html
    assert "Dose e esquema: confira no PDF" in html
