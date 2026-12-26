"""Ligação do login no servidor: desligado por padrão, fechado quando ligado."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from galeno_mcp.config import ChaveRecusada, Config, carregar_config
from galeno_mcp.mcp_server.server import _app_http

RECURSO = "https://mcp.exemplo/galeno/mcp"
CHAVE = "sb_publishable_teste"


def _status(app: Any, caminho: str) -> int:
    enviados: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(mensagem: dict[str, Any]) -> None:
        enviados.append(mensagem)

    scope = {
        "type": "http",
        "method": "GET",
        "path": caminho,
        "raw_path": caminho.encode(),
        "query_string": b"",
        "headers": [(b"host", b"127.0.0.1:8000")],
        "client": ("127.0.0.1", 50000),
        "server": ("127.0.0.1", 8000),
        "scheme": "http",
        "http_version": "1.1",
        "root_path": "",
    }
    asyncio.run(app(scope, receive, send))
    return int(enviados[0]["status"])


def _config(**campos: Any) -> Config:
    return Config(_env_file=None, transporte="streamable-http", **campos)


def test_sem_login_nao_ha_metadata_de_recurso() -> None:
    """Padrão: nada de login. O caminho do metadata nem existe."""
    assert _status(_app_http(_config()), "/.well-known/oauth-protected-resource") == 404


def test_com_login_o_mcp_pede_token_e_o_metadata_fica_aberto() -> None:
    app = _app_http(
        _config(mcp_login="supabase", mcp_login_recurso=RECURSO, supabase_anon_key=CHAVE)
    )
    assert _status(app, "/mcp") == 401
    assert _status(app, "/.well-known/oauth-protected-resource") == 200


def test_login_ligado_sem_chave_anon_nao_sobe(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MCP_LOGIN", "supabase")
    monkeypatch.setenv("MCP_LOGIN_RECURSO", RECURSO)
    monkeypatch.delenv("SUPABASE_ANON_KEY", raising=False)
    with pytest.raises(ChaveRecusada):
        carregar_config()


def test_login_ligado_recusa_chave_secreta_sem_vazar_a_chave(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MCP_LOGIN", "supabase")
    monkeypatch.setenv("MCP_LOGIN_RECURSO", RECURSO)
    monkeypatch.setenv("SUPABASE_ANON_KEY", "sb_secret_valor_que_nao_pode_vazar")
    with pytest.raises(ChaveRecusada) as erro:
        carregar_config()
    assert "valor_que_nao_pode_vazar" not in str(erro.value)


def test_login_ligado_exige_recurso_https(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MCP_LOGIN", "supabase")
    monkeypatch.setenv("MCP_LOGIN_RECURSO", "http://mcp.exemplo/galeno/mcp")
    monkeypatch.setenv("SUPABASE_ANON_KEY", CHAVE)
    with pytest.raises(ValueError, match="MCP_LOGIN_RECURSO"):
        carregar_config()


def test_sem_login_a_chave_nao_e_exigida(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MCP_LOGIN", raising=False)
    monkeypatch.delenv("SUPABASE_ANON_KEY", raising=False)
    assert carregar_config().mcp_login == ""
