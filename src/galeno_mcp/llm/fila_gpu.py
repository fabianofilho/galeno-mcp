"""Mensagem para quando o LLM local está fora do ar, com o job da fila de GPU da dbf.

A fila (dbf-fila) tira o llama-swap do ar enquanto um job de GPU roda. O job em
execução é um arquivo AAAAMMDD-HHMMSS-<nome>.job em <estado>/rodando; só o nome do
arquivo é lido. O estado segue o dbf-fila: DBF_FILA_ESTADO, ou
$XDG_STATE_HOME/dbf-fila, ou ~/.local/state/dbf-fila.

Esta função é duplicada de propósito em cada MCP que fala com o Qwen local.
"""

from __future__ import annotations

import os
from datetime import date, datetime
from pathlib import Path

GENERICA = "O modelo local está fora do ar agora. Tente de novo mais tarde."


def diretorio_rodando() -> Path:
    """Pasta dos jobs em execução da fila de GPU."""
    estado = os.environ.get("DBF_FILA_ESTADO")
    if estado:
        base = Path(estado)
    else:
        xdg = os.environ.get("XDG_STATE_HOME")
        base = (Path(xdg) if xdg else Path.home() / ".local" / "state") / "dbf-fila"
    return base / "rodando"


def mensagem_llm_indisponivel() -> str:
    """Texto para o usuário da tool quando o LLM local não aceita conexão."""
    try:
        arquivos = sorted(p.name for p in diretorio_rodando().glob("*.job"))
    except OSError:
        return GENERICA
    for arquivo in arquivos:
        partes = arquivo.removesuffix(".job").split("-", 2)
        if len(partes) != 3:
            continue
        try:
            desde = datetime.strptime(partes[0] + partes[1], "%Y%m%d%H%M%S")
        except ValueError:
            continue
        formato = "%H:%M" if desde.date() == date.today() else "%d/%m %H:%M"
        return (
            "O modelo local está ocupado pela fila de jobs de GPU da dbf "
            f"(job em execução: {partes[2]}, desde {desde.strftime(formato)}). "
            "Tente de novo mais tarde."
        )
    return GENERICA
