"""Fixtures compartilhadas."""

from __future__ import annotations

import io
import zipfile
from collections.abc import Iterator
from pathlib import Path

import duckdb
import pytest

from galeno_mcp.store.db import aplicar_schema

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def html_listagem() -> str:
    """Recorte real da tabela de PCDTs da Conitec (capturado em 2026-09-20)."""
    return (FIXTURES / "listagem_conitec.html").read_text(encoding="utf-8")


@pytest.fixture
def csv_status_zip() -> bytes:
    """Zip no mesmo formato do CSV de dados abertos do Ministério da Saúde."""
    conteudo = (
        '"nome";"status";"tipo"\n'
        '"Acidentes Ofídicos";"Conitec";"PCDT"\n'
        '"Acromegalia";"Aprovado*";"PCDT"\n'
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as arquivo:
        arquivo.writestr("pcdt.csv", conteudo)
    return buffer.getvalue()


@pytest.fixture
def db(tmp_path: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    conexao = duckdb.connect(str(tmp_path / "teste.duckdb"))
    aplicar_schema(conexao)
    yield conexao
    conexao.close()


@pytest.fixture
def caminho_db(tmp_path: Path) -> str:
    return str(tmp_path / "tools.duckdb")


@pytest.fixture
def xml_efetch_literatura() -> str:
    """XML sintético de efetch, com 3 artigos cobrindo os casos de parsing:
    tipo genérico sozinho, tipo específico junto do genérico, e MedlineDate
    sem Year e sem resumo nem DOI."""
    return (FIXTURES / "efetch_pubmed_literatura.xml").read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def fila_rodando(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Isola a suíte da fila de GPU real: aponta o estado do dbf-fila para um tmp."""
    monkeypatch.setenv("DBF_FILA_ESTADO", str(tmp_path / "dbf-fila"))
    rodando = tmp_path / "dbf-fila" / "rodando"
    rodando.mkdir(parents=True)
    return rodando
