"""Cartão MCP App do galeno-mcp: um HTML único, montado aqui.

O sandbox do host não deixa o cartão buscar nada fora dele, então o estilo, a marca e o
script entram dentro do próprio HTML. `ponte.js`, `comum.css` e `marca.js` são os mesmos do
radar-cfm-mcp. Quem não desenha cartão usa o texto da resposta, que traz tudo.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

MIME_WIDGET = "text/html;profile=mcp-app"
URI_CONSULTA = "ui://galeno-mcp/consulta"
TITULO_CONSULTA = "Protocolos clínicos do SUS"

_PASTA = Path(__file__).parent


def _ler(nome: str) -> str:
    return (_PASTA / nome).read_text(encoding="utf-8")


@cache
def html_da_consulta() -> str:
    """O HTML inteiro do cartão, sem nada que o sandbox precise buscar."""
    estilo = _ler("comum.css").replace("</style", "<\\/style")
    codigo = "\n".join(_ler(nome) for nome in ("marca.js", "ponte.js", "consulta.js"))
    # O script entra dentro de <script>: o parser não pode ver o fechamento nem o comentário.
    codigo = codigo.replace("</script", "<\\/script").replace("<!--", "<\\!--")
    return (
        _ler("pagina.html")
        .replace("__TITULO__", TITULO_CONSULTA)
        .replace("__ID__", "protocolos-sus")
        .replace("/*__ESTILO__*/", estilo)
        .replace("/*__SCRIPT__*/", codigo)
    )
