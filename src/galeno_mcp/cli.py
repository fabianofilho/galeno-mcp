"""CLI de administração: coleta manual e teste das tools."""

from __future__ import annotations

import asyncio
import json
import logging

import typer

from galeno_mcp.coleta.sync import coletar
from galeno_mcp.config import carregar_config
from galeno_mcp.mcp_server.tools.pcdt import buscar_pcdt
from galeno_mcp.store.db import conectar, reindexar_fts
from galeno_mcp.store.troca import BaseSuspeita, clonar_para_construcao, publicar

app = typer.Typer(help="Administração do galeno-mcp", no_args_is_help=True)


@app.command()
def sync(
    max_pdfs: int = typer.Option(20, help="Teto de PDFs baixados nesta execução"),
    publicar_ao_fim: bool = typer.Option(
        False,
        "--publicar",
        help="Constrói a base ao lado e troca por rename no fim (evita o inchaço)",
    ),
    forcar: bool = typer.Option(False, "--forcar", help="Publica mesmo se a base nova encolheu"),
) -> None:
    """Atualiza a base a partir do portal da Conitec.

    Com ``--publicar``, a coleta escreve numa base nova, clonada da atual, e só
    troca pela servida no fim. O clone sai compactado, o que evita o inchaço de
    quem faz upsert diário direto no arquivo: 1.062 MB viraram 49 MB.
    """
    config = carregar_config()
    logging.basicConfig(
        level=getattr(logging, config.log_level.upper(), logging.INFO),
        format="%(levelname)s %(name)s: %(message)s",
    )

    async def rodar() -> None:
        alvo = clonar_para_construcao(config.duckdb_path) if publicar_ao_fim else config.duckdb_path
        with conectar(alvo) as conexao:
            resultado = await coletar(
                conexao,
                delay_segundos=config.coleta_delay_segundos,
                max_pdfs=max_pdfs,
                diretorio_cache=config.duckdb_path.parent / "pdfs",
            )
            indexado = reindexar_fts(conexao)
            typer.echo(
                f"{resultado.novos} novos, {resultado.atualizados} atualizados, "
                f"{resultado.pdfs_baixados} PDFs, {resultado.despromovidos} fora da listagem"
            )
            typer.echo(f"índice FTS: {'criado' if indexado else 'indisponível (busca por LIKE)'}")
        if publicar_ao_fim:
            try:
                publicado = publicar(config.duckdb_path, forcar=forcar)
            except BaseSuspeita as erro:
                typer.secho(f"publicação recusada: {erro}", fg=typer.colors.RED)
                raise typer.Exit(code=1) from erro
            typer.secho(f"base publicada: {publicado}", fg=typer.colors.GREEN)

    asyncio.run(rodar())


@app.command()
def consultar(condicao: str) -> None:
    """Testa a consulta fora do MCP."""
    config = carregar_config()
    resposta = asyncio.run(buscar_pcdt(condicao, caminho_db=str(config.duckdb_path)))
    typer.echo(resposta.model_dump_json(indent=2))


@app.command()
def schema() -> None:
    """Contagens da base local."""
    config = carregar_config()
    with conectar(config.duckdb_path) as conexao:
        total = conexao.execute("SELECT count(*) FROM protocolos").fetchone()
        com_texto = conexao.execute(
            "SELECT count(*) FROM protocolos WHERE texto_completo IS NOT NULL"
        ).fetchone()
        vigentes = conexao.execute("SELECT count(*) FROM protocolos WHERE vigente").fetchone()
    typer.echo(
        json.dumps(
            {
                "protocolos": int(total[0]) if total else 0,
                "vigentes": int(vigentes[0]) if vigentes else 0,
                "com_texto_completo": int(com_texto[0]) if com_texto else 0,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    app()
