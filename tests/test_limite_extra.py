"""Limitador: janela que expira, poda da tabela de origens e origem anonimizada no log."""

from __future__ import annotations

import pytest

from galeno_mcp.mcp_server import limite
from galeno_mcp.mcp_server.limite import JANELA_SEGUNDOS, LimitadorPorOrigem, zerar_ultimo_octeto


class _Relogio:
    """Fica no lugar do módulo time: o teste é quem diz que horas são."""

    def __init__(self) -> None:
        self.agora = 0.0

    def monotonic(self) -> float:
        return self.agora


@pytest.fixture
def relogio(monkeypatch: pytest.MonkeyPatch) -> _Relogio:
    novo = _Relogio()
    monkeypatch.setattr(limite, "time", novo)
    return novo


# --- janela de um minuto ---------------------------------------------------


def test_teto_por_origem_volta_depois_que_a_janela_expira(relogio: _Relogio) -> None:
    """Um minuto depois das chamadas antigas, a origem volta a ter o teto inteiro."""
    limitador = LimitadorPorOrigem(2)
    assert limitador.permitir("1.1.1.1") and limitador.permitir("1.1.1.1")
    assert not limitador.permitir("1.1.1.1")

    relogio.agora = JANELA_SEGUNDOS  # exatamente no fim da janela, as duas ainda contam
    assert not limitador.permitir("1.1.1.1")

    relogio.agora = JANELA_SEGUNDOS + 1
    assert [limitador.permitir("1.1.1.1") for _ in range(3)] == [True, True, False]


def test_teto_global_volta_depois_que_a_janela_expira(relogio: _Relogio) -> None:
    """O teto global também é janela deslizante, e não um contador acumulado."""
    limitador = LimitadorPorOrigem(limite_por_minuto=100, limite_global_por_minuto=2)
    assert limitador.permitir("10.0.0.1") and limitador.permitir("10.0.0.2")
    assert not limitador.permitir("10.0.0.3")
    assert limitador.motivo_ultima_recusa == "global"

    relogio.agora = JANELA_SEGUNDOS + 1
    assert limitador.permitir("10.0.0.3") and limitador.permitir("10.0.0.4")
    assert not limitador.permitir("10.0.0.5")
    assert limitador.motivo_ultima_recusa == "global"


# --- tabela de origens cheia -----------------------------------------------


def test_tabela_cheia_poda_as_origens_que_sairam_da_janela(
    relogio: _Relogio, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Tabela cheia não é recusa automática: origem sem chamada no último minuto sai."""
    monkeypatch.setattr(limite, "MAX_ORIGENS", 2)
    limitador = LimitadorPorOrigem(100)
    assert limitador.permitir("a")
    relogio.agora = 30.0
    assert limitador.permitir("b")  # encheu a tabela

    relogio.agora = JANELA_SEGUNDOS + 1  # a saiu da janela; b ainda está dentro
    assert limitador.permitir("c")
    assert set(limitador._janelas) == {"b", "c"}


def test_tabela_cheia_so_de_origens_ativas_continua_recusando(
    relogio: _Relogio, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Se a poda não libera lugar, a origem nova é recusada em vez de passar sem limite."""
    monkeypatch.setattr(limite, "MAX_ORIGENS", 2)
    limitador = LimitadorPorOrigem(100)
    assert limitador.permitir("a") and limitador.permitir("b")

    relogio.agora = 10.0  # as duas ainda dentro da janela: nada a podar
    assert not limitador.permitir("c")
    assert limitador.motivo_ultima_recusa == "tabela"


# --- origem anonimizada para o log -----------------------------------------


@pytest.mark.parametrize(
    ("ip", "esperado"),
    [
        ("198.51.100.7", "198.51.100.0"),
        ("10.1.2.3", "10.1.2.0"),
    ],
)
def test_zerar_ultimo_octeto_em_ipv4(ip: str, esperado: str) -> None:
    assert zerar_ultimo_octeto(ip) == esperado


@pytest.mark.parametrize(
    ("ip", "esperado"),
    [
        ("2001:db8::1", "2001:db8:0::"),
        ("fd00:0abc:12::5", "fd00:abc:12::"),  # zeros à esquerda do grupo somem
        ("::1", "0:0:0::"),
    ],
)
def test_zerar_ultimo_octeto_em_ipv6_fica_com_tres_grupos(ip: str, esperado: str) -> None:
    assert zerar_ultimo_octeto(ip) == esperado


@pytest.mark.parametrize("texto", ["desconhecido", "proxy-local", ""])
def test_zerar_ultimo_octeto_deixa_texto_que_nao_e_ip_como_esta(texto: str) -> None:
    assert zerar_ultimo_octeto(texto) == texto
