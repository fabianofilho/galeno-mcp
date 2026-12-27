"""Configuração lida do ambiente (.env)."""

from __future__ import annotations

import base64
import binascii
import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class ChaveRecusada(ValueError):
    """A chave do Supabase não é anon. A mensagem nunca traz a chave."""


def _payload_jwt(chave: str) -> dict[str, object] | None:
    partes = chave.split(".")
    if len(partes) != 3:
        return None
    meio = partes[1] + "=" * (-len(partes[1]) % 4)
    try:
        dados = json.loads(base64.urlsafe_b64decode(meio))
    except (binascii.Error, ValueError):
        return None
    return dados if isinstance(dados, dict) else None


def validar_chave_anon(chave: str) -> None:
    """Levanta ChaveRecusada se a chave não for anon ou publishable."""
    if chave.startswith("sb_publishable_"):
        return
    if chave.startswith("sb_secret_"):
        raise ChaveRecusada("SUPABASE_ANON_KEY é uma chave secreta; use a anon ou publishable")
    payload = _payload_jwt(chave)
    if payload is None:
        raise ChaveRecusada("SUPABASE_ANON_KEY não parece chave do Supabase")
    if payload.get("role") != "anon":
        raise ChaveRecusada("SUPABASE_ANON_KEY não é anon; o login só lê com a chave anon")


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    qwen_endpoint: str = Field(default="http://127.0.0.1:8080/v1")
    qwen_model: str = Field(default="local-model")
    qwen_timeout_segundos: float = Field(default=180.0)

    duckdb_path: Path = Field(default=Path("./data/pcdt.duckdb"))
    coleta_delay_segundos: float = Field(default=1.0, ge=0.0)
    log_level: str = Field(default="INFO")

    # Chave da NCBI para buscar_literatura (PubMed), opcional: sem ela o rate
    # limit é 3 requisições/s, suficiente para uma busca por vez. Com ela, 10/s.
    pubmed_api_key: str | None = Field(default=None)

    # --- modo connector (servidor HTTP público) ---
    # Por padrão o servidor fala stdio: o cliente sobe o processo na máquina de
    # quem usa. Em "streamable-http" ele vira um servidor alcançável pela rede,
    # que é o que o Claude aceita como custom connector.
    transporte: Literal["stdio", "streamable-http"] = Field(default="stdio")
    http_host: str = Field(default="127.0.0.1")
    http_porta: int = Field(default=8000, ge=1, le=65535)
    http_path: str = Field(default="/mcp")
    # Stateless: cada requisição é independente, sem sessão guardada no servidor.
    # Escala melhor e simplifica o deploy; para duas tools de consulta, basta.
    http_stateless: bool = Field(default=True)
    # Dois tetos por minuto. O global é o que protege a máquina: quando o
    # Claude.ai chama um connector, as requisições chegam dos IPs da Anthropic,
    # então limitar por IP colocaria todos os usuários no mesmo balde. O por
    # origem serve contra quem chama o servidor direto, fora do Claude.
    http_limite_global_por_minuto: int = Field(default=1200, ge=1)
    http_limite_por_minuto: int = Field(default=600, ge=1)
    # Nomes pelos quais o servidor aceita ser chamado, separados por vírgula.
    # Vazio significa só loopback. O SDK valida o cabeçalho Host contra esta
    # lista e responde 421 fora dela: é defesa contra DNS rebinding, onde um
    # site qualquer faz o navegador da vítima falar com um servidor local. Atrás
    # de um proxy ou túnel, o Host que chega é o nome público, então ele precisa
    # constar aqui; a alternativa seria desligar a checagem, que é pior.
    http_hosts_publicos: Annotated[list[str], NoDecode] = Field(default_factory=list)

    # --- login (connector por plano; docs/LOGIN.md na mcps-suite) ---
    # Vazio = aberto, como sempre foi. "supabase" exige a conta do IA.med e o plano.
    mcp_login: Literal["", "supabase"] = Field(default="")
    # URL pública exata do MCP, como o cliente a usa (ex.: https://host/galeno/mcp).
    mcp_login_recurso: str = Field(default="")
    mcp_login_plano_minimo: Literal[
        "interno", "residente", "especialista", "doutor", "pos-doc", "fellow"
    ] = Field(default="residente")
    mcp_login_limite_por_usuario: int = Field(default=60, ge=1)
    # Emissores aceitos no `iss`. Vazio = <SUPABASE_URL>/auth/v1, que é o que a
    # descoberta OIDC do projeto anuncia. O primeiro vai no metadata do recurso.
    mcp_login_emissores: Annotated[list[str], NoDecode] = Field(default_factory=list)
    # Domínio próprio do Supabase (ex.: https://auth.iamed.cc). Preenchido, o login
    # abre nele: este servidor anuncia a si mesmo como emissor e serve o metadata de
    # servidor de autorização com os endpoints nesse domínio. Vazio = como antes.
    mcp_login_auth_publica: str = Field(default="")
    # Só o login usa o Supabase do IA.med: confere o token e lê o plano de quem
    # chama com a chave anon. Sem login, nenhuma das duas é lida.
    supabase_url: str = Field(default="https://iutwiaxeienjhvkvrcul.supabase.co")
    supabase_anon_key: SecretStr = Field(default=SecretStr(""))

    @field_validator("mcp_login_emissores", mode="before")
    @classmethod
    def _dividir_emissores(cls, valor: object) -> object:
        if isinstance(valor, str):
            return [p.strip() for p in valor.split(",") if p.strip()]
        return valor

    @field_validator("http_hosts_publicos", mode="before")
    @classmethod
    def _dividir_hosts(cls, valor: object) -> object:
        """Aceita "a.exemplo,b.exemplo" do .env, não só lista JSON."""
        if isinstance(valor, str):
            return [p.strip() for p in valor.split(",") if p.strip()]
        return valor

    @property
    def modo_connector(self) -> bool:
        """No modo connector o servidor não chama o LLM nem escreve na base.

        Resumir sob demanda exigiria inferência paga por quem hospeda, para
        qualquer pessoa que chame o servidor. E o servidor nunca escreve na base
        que ele mesmo lê: o DuckDB recusa abrir para escrita com um leitor aberto.
        """
        return self.transporte == "streamable-http"


def carregar_config() -> Config:
    config = Config()
    if config.mcp_login:
        # Fecha antes de abrir: login ligado sem chave anon ou sem a URL pública
        # não sobe, em vez de atender aberto numa rota pública.
        validar_chave_anon(config.supabase_anon_key.get_secret_value())
        if not config.mcp_login_recurso.startswith("https://"):
            raise ValueError(
                "MCP_LOGIN ligado exige MCP_LOGIN_RECURSO com a URL pública https do MCP"
            )
    return config
