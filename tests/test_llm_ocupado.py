"""Mensagem clara quando o LLM local está fora do ar, com ou sem job na fila de GPU."""

from __future__ import annotations

from datetime import date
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
    (rodando / f"{quando}-{nome}.job").write_text("nome=x\n")


def _hoje() -> str:
    return date.today().strftime("%Y%m%d")


def test_com_job_de_hoje_diz_nome_e_hora(fila_rodando: Path) -> None:
    _job(fila_rodando, f"{_hoje()}-055046", "llm-qwen35b-principal")
    assert mensagem_llm_indisponivel() == (
        "O modelo local está ocupado pela fila de jobs de GPU da dbf "
        "(job em execução: llm-qwen35b-principal, desde 05:50). Tente de novo mais tarde."
    )


def test_job_de_outro_dia_inclui_a_data(fila_rodando: Path) -> None:
    _job(fila_rodando, "20200102-130500", "treino")
    assert "(job em execução: treino, desde 02/01 13:05)" in mensagem_llm_indisponivel()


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
