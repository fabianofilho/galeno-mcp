"""Servidor HTTP: ponte das tools, middleware de limite e o main() sem subir servidor."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

import pytest

from galeno_mcp.config import Config
from galeno_mcp.mcp_server import server
from galeno_mcp.mcp_server.server import _com_limite

# --- corpo das tools -------------------------------------------------------
#
# O que falta cobrir nas tools é a ponte: cada uma lê a config e repassa à
# busca os argumentos certos, devolvendo o que a busca devolver.


async def test_buscar_pcdt_repassa_a_base_e_o_limite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = Config(_env_file=None, duckdb_path=tmp_path / "base.duckdb")  # type: ignore[call-arg]
    recebido: list[tuple[Any, ...]] = []

    async def busca_falsa(termo: str, *, caminho_db: str, limite: int) -> dict[str, int]:
        recebido.append((termo, caminho_db, limite))
        return {"total": 0}

    monkeypatch.setattr(server, "carregar_config", lambda: config)
    monkeypatch.setattr(server, "_buscar_pcdt", busca_falsa)

    assert await server.buscar_pcdt("asma", limite=7) == {"total": 0}
    assert recebido == [("asma", str(tmp_path / "base.duckdb"), 7)]


async def test_buscar_literatura_repassa_a_chave_e_o_limite_padrao(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = Config(_env_file=None, pubmed_api_key="chave-falsa-de-teste")  # type: ignore[call-arg]
    recebido: list[tuple[Any, ...]] = []

    async def busca_falsa(termo: str, *, limite: int, api_key: str | None) -> dict[str, int]:
        recebido.append((termo, limite, api_key))
        return {"total": 1}

    monkeypatch.setattr(server, "carregar_config", lambda: config)
    monkeypatch.setattr(server, "_buscar_literatura", busca_falsa)

    assert await server.buscar_literatura("asma") == {"total": 1}
    assert recebido == [("asma", 10, "chave-falsa-de-teste")]


# --- middleware de limite --------------------------------------------------


def _app_que_registra(chamadas: list[dict[str, Any]]) -> Any:
    async def app(scope: dict[str, Any], receive: Any, send: Any) -> None:
        chamadas.append(scope)

    return app


def _receber() -> Any:
    async def receive() -> dict[str, Any]:
        return {"type": "http.request"}

    return receive


def _send_que_registra(enviados: list[dict[str, Any]]) -> Any:
    async def send(mensagem: dict[str, Any]) -> None:
        enviados.append(mensagem)

    return send


def test_middleware_deixa_passar_e_responde_429_acima_do_teto() -> None:
    """A primeira requisição passa ao app; a segunda recebe 429 e o app nem fica sabendo."""
    chamadas: list[dict[str, Any]] = []
    enviados: list[dict[str, Any]] = []
    receive = _receber()
    send = _send_que_registra(enviados)
    embrulhado = _com_limite(_app_que_registra(chamadas), limite_por_minuto=1, limite_global=100)
    scope = {"type": "http", "client": ("198.51.100.7", 1)}

    async def duas_requisicoes() -> None:
        await embrulhado(scope, receive, send)
        await embrulhado(scope, receive, send)

    asyncio.run(duas_requisicoes())

    assert chamadas == [scope]
    assert [m["type"] for m in enviados] == ["http.response.start", "http.response.body"]
    inicio, corpo = enviados
    assert inicio["status"] == 429
    assert inicio["headers"] == [(b"content-type", b"application/json"), (b"retry-after", b"60")]
    assert json.loads(corpo["body"]) == {
        "erro": "limite de requisicoes excedido; tente em 1 minuto"
    }


def test_escopo_que_nao_e_http_passa_direto_ao_app() -> None:
    """Lifespan e websocket não passam pelo limite: não gastam teto nem recebem 429."""
    chamadas: list[dict[str, Any]] = []
    enviados: list[dict[str, Any]] = []
    receive = _receber()
    send = _send_que_registra(enviados)
    embrulhado = _com_limite(_app_que_registra(chamadas), limite_por_minuto=1, limite_global=100)
    http = {"type": "http", "client": ("198.51.100.7", 1)}
    lifespan = {"type": "lifespan"}
    websocket = {"type": "websocket"}

    async def requisicoes() -> None:
        await embrulhado(http, receive, send)  # passa
        await embrulhado(http, receive, send)  # 429: teto da origem
        await embrulhado(lifespan, receive, send)  # nem olha o limite
        await embrulhado(websocket, receive, send)

    asyncio.run(requisicoes())

    assert chamadas == [http, lifespan, websocket]
    # Só o 429 respondeu o middleware: as duas mensagens dele e nada mais.
    assert [m["type"] for m in enviados] == ["http.response.start", "http.response.body"]


# --- main() ----------------------------------------------------------------


class _ServidorFalso:
    """No lugar do MCPServer do módulo: só registra a chamada a run()."""

    def __init__(self) -> None:
        self.runs: list[dict[str, Any]] = []

    def run(self, **kwargs: Any) -> None:
        self.runs.append(kwargs)


def test_main_em_stdio_chama_run_e_nao_encosta_no_uvicorn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Stdio é o padrão: sobe pelo run() do SDK e nunca monta o app HTTP."""
    config = Config(_env_file=None, transporte="stdio", duckdb_path=tmp_path / "base.duckdb")  # type: ignore[call-arg]
    falso = _ServidorFalso()
    uvicorn_run: list[dict[str, Any]] = []
    basic_config: list[dict[str, Any]] = []
    monkeypatch.setattr(server, "carregar_config", lambda: config)
    monkeypatch.setattr(server, "mcp", falso)
    # Nada de servidor de verdade: se main() tomar o ramo errado, cai aqui e não sobe nada.
    monkeypatch.setattr("uvicorn.run", lambda *args, **kwargs: uvicorn_run.append(kwargs))
    # Sem isto, o resto da suíte passaria a ter um handler no logger raiz.
    monkeypatch.setattr(logging, "basicConfig", lambda **kwargs: basic_config.append(kwargs))

    server.main()

    assert falso.runs == [{"transport": "stdio"}]
    assert uvicorn_run == []
    assert basic_config[0]["level"] == logging.INFO


def test_main_em_http_monta_o_app_e_entrega_ao_uvicorn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Modo connector: o app sai de _app_http(config) e vai ao uvicorn com host, porta e log."""
    config = Config(
        _env_file=None,  # type: ignore[call-arg]
        transporte="streamable-http",
        http_host="0.0.0.0",
        http_porta=8765,
        log_level="warning",
    )
    falso = _ServidorFalso()
    app = object()
    montado: list[Config] = []
    uvicorn_run: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    basic_config: list[dict[str, Any]] = []

    def app_http(cfg: Config) -> Any:
        montado.append(cfg)
        return app

    def uvicorn_run_falso(*args: Any, **kwargs: Any) -> None:
        uvicorn_run.append((args, kwargs))

    monkeypatch.setattr(server, "carregar_config", lambda: config)
    monkeypatch.setattr(server, "mcp", falso)
    monkeypatch.setattr(server, "_app_http", app_http)
    monkeypatch.setattr("uvicorn.run", uvicorn_run_falso)
    monkeypatch.setattr(logging, "basicConfig", lambda **kwargs: basic_config.append(kwargs))

    server.main()

    assert montado == [config]
    assert falso.runs == []
    assert uvicorn_run == [
        (
            (app,),
            {
                "host": "0.0.0.0",
                "port": 8765,
                "log_level": "warning",
                "timeout_graceful_shutdown": 5,
            },
        )
    ]
    assert basic_config[0]["level"] == logging.WARNING
