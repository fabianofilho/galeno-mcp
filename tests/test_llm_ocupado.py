"""Mensagem clara quando o LLM local está fora do ar, com ou sem job na fila de GPU."""

from __future__ import annotations

import os
from datetime import date, datetime
from pathlib import Path

import httpx
import pytest
import respx

from galeno_mcp.llm.fila_gpu import GENERICA, mensagem_llm_indisponivel
from galeno_mcp.llm.qwen_client import QwenClient, QwenIndisponivel
from galeno_mcp.mcp_server.tools.pcdt import resumir_conduta
from galeno_mcp.store.db import conectar
from galeno_mcp.store.queries import gravar
from tests.test_pcdt import ENDPOINT, MODELO, _registro


def _job(rodando: Path, quando: str, nome: str) -> None:
    """Job no formato AAAAMMDD-HHMMSS-<nome>.job, com mtime igual à hora do nome."""
    desde = datetime.strptime(quando, "%Y%m%d-%H%M%S")
    _job_arquivo(rodando, f"{quando}-{nome}.job", f"nome={nome}\ndir=/x\n", desde)


def _job_arquivo(rodando: Path, arquivo: str, conteudo: str, desde: datetime) -> None:
    caminho = rodando / arquivo
    caminho.write_text(conteudo)
    os.utime(caminho, (desde.timestamp(), desde.timestamp()))


def _hoje() -> str:
    return date.today().strftime("%Y%m%d")


def test_formato_antigo_com_nome_no_conteudo(fila_rodando: Path) -> None:
    _job(fila_rodando, f"{_hoje()}-055046", "llm-qwen35b-principal")
    assert mensagem_llm_indisponivel() == (
        "O modelo local está ocupado pela fila de jobs de GPU da dbf "
        "(job em execução: llm-qwen35b-principal, desde 05:50). Tente de novo mais tarde."
    )


def test_formato_antigo_de_outro_dia_inclui_a_data(fila_rodando: Path) -> None:
    _job(fila_rodando, "20200102-130500", "treino")
    assert "(job em execução: treino, desde 02/01 13:05)" in mensagem_llm_indisponivel()


def test_nome_manual_do_arquivo_usa_nome_e_hora_do_conteudo(fila_rodando: Path) -> None:
    desde = datetime.combine(date.today(), datetime.strptime("07:42", "%H:%M").time())
    _job_arquivo(
        fila_rodando,
        "0c3-11-c3-llm-qwen35b-principal.job",
        "nome=llm-qwen35b-principal\ndir=/x\ngpu=1\nlimite_h=2\n",
        desde,
    )
    assert mensagem_llm_indisponivel() == (
        "O modelo local está ocupado pela fila de jobs de GPU da dbf "
        "(job em execução: llm-qwen35b-principal, desde 07:42). Tente de novo mais tarde."
    )


def test_nome_manual_de_outro_dia_inclui_a_data(fila_rodando: Path) -> None:
    _job_arquivo(fila_rodando, "0c3-11-c3.job", "nome=c3\n", datetime(2020, 3, 4, 9, 8))
    assert "(job em execução: c3, desde 04/03 09:08)" in mensagem_llm_indisponivel()


def test_job_sem_nome_no_conteudo_usa_nome_do_arquivo(fila_rodando: Path) -> None:
    _job_arquivo(fila_rodando, "0c3-manual.job", "dir=/x\ngpu=1\n", datetime(2020, 1, 2, 3, 4))
    assert "(job em execução: 0c3-manual, desde 02/01 03:04)" in mensagem_llm_indisponivel()


def test_job_ilegivel_e_pulado_para_o_proximo(fila_rodando: Path) -> None:
    (fila_rodando / "a-quebrado.job").symlink_to(fila_rodando / "nao-existe")
    _job_arquivo(fila_rodando, "b-bom.job", "nome=bom\n", datetime(2020, 1, 2, 3, 4))
    assert "(job em execução: bom, desde 02/01 03:04)" in mensagem_llm_indisponivel()


def test_so_jobs_ilegiveis_da_mensagem_generica(fila_rodando: Path) -> None:
    (fila_rodando / "a-quebrado.job").symlink_to(fila_rodando / "nao-existe")
    assert mensagem_llm_indisponivel() == GENERICA


def test_diretorio_vazio_e_generica(fila_rodando: Path) -> None:
    assert mensagem_llm_indisponivel() == GENERICA


def test_sem_job_a_mensagem_e_generica(fila_rodando: Path) -> None:
    (fila_rodando / ".servidor_antes").write_text("x")  # arquivo que não é job
    assert mensagem_llm_indisponivel() == GENERICA
    assert GENERICA.startswith("O modelo local está fora do ar agora")


def test_diretorio_ausente_e_generica(fila_rodando: Path) -> None:
    fila_rodando.rmdir()
    assert mensagem_llm_indisponivel() == GENERICA


@pytest.mark.parametrize("erro", [httpx.ConnectError("recusado"), httpx.ConnectTimeout("lento")])
@respx.mock
async def test_pedir_json_traduz_falha_de_conexao(fila_rodando: Path, erro: Exception) -> None:
    _job(fila_rodando, f"{_hoje()}-101500", "treino-gpu")
    respx.post(f"{ENDPOINT}/chat/completions").mock(side_effect=erro)

    async with QwenClient(ENDPOINT, "m", max_tentativas=1) as cliente:
        with pytest.raises(QwenIndisponivel) as info:
            await cliente.pedir_json("sistema", "usuario")

    assert str(info.value) == mensagem_llm_indisponivel()
    assert "treino-gpu" in str(info.value)


@pytest.mark.parametrize("com_job", [True, False])
@respx.mock
async def test_resumir_conduta_com_llm_recusando_conexao(
    caminho_db: str, fila_rodando: Path, com_job: bool
) -> None:
    if com_job:
        _job(fila_rodando, f"{_hoje()}-101500", "treino-gpu")
    with conectar(caminho_db) as conexao:
        gravar(conexao, [_registro()])
    respx.get(f"{ENDPOINT}/models").mock(side_effect=httpx.ConnectError("recusado"))

    resposta = await resumir_conduta(
        "asma", "adulto", caminho_db=caminho_db, qwen_endpoint=ENDPOINT, qwen_model=MODELO
    )

    assert resposta.resumo is None
    assert resposta.aviso is not None
    assert mensagem_llm_indisponivel() in resposta.aviso
    assert "PDF continua acessível" in resposta.aviso
    assert ".." not in resposta.aviso
    if com_job:
        assert "job em execução: treino-gpu, desde 10:15" in resposta.aviso
    else:
        assert GENERICA in resposta.aviso
