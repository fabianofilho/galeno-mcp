/* Ponte mínima das MCP Apps (spec ext-apps, protocolo 2026-01-26), sem dependências.
 * O host é o iframe pai: ui/initialize, ui/notifications/initialized, tool-result, host-context-changed,
 * size-changed, ui/open-link e ui/message. Nada daqui lê o que o servidor mandou como HTML: só como texto. */
var Ponte = (function () {
  var VERSAO = '2026-01-26';
  var pendentes = {};
  var proximo = 1;
  var ouvintes = {};
  var abrirLinkOk = false;
  function enviar(msg) { window.parent.postMessage(msg, '*'); }
  function pedir(metodo, params) {
    return new Promise(function (resolve, reject) {
      var id = proximo++;
      pendentes[id] = { resolve: resolve, reject: reject };
      enviar({ jsonrpc: '2.0', id: id, method: metodo, params: params || {} });
    });
  }
  function avisar(metodo, params) { enviar({ jsonrpc: '2.0', method: metodo, params: params || {} }); }
  window.addEventListener('message', function (ev) {
    if (ev.source !== window.parent) return;
    var m = ev.data;
    if (!m || m.jsonrpc !== '2.0') return;
    if (m.method === undefined && m.id !== undefined) {
      var p = pendentes[m.id];
      if (!p) return;
      delete pendentes[m.id];
      if (m.error) p.reject(m.error); else p.resolve(m.result);
      return;
    }
    if (m.id !== undefined) {
      // Pedido do host: só ping e o aviso de encerramento têm resposta; o resto é método desconhecido.
      if (m.method === 'ping' || m.method === 'ui/resource-teardown') enviar({ jsonrpc: '2.0', id: m.id, result: {} });
      else enviar({ jsonrpc: '2.0', id: m.id, error: { code: -32601, message: 'Method not found' } });
      return;
    }
    var h = ouvintes[m.method];
    if (h) h(m.params || {});
  });
  function aplicarHost(ctx, aoTema) {
    if (!ctx) return;
    if (ctx.theme === 'dark' || ctx.theme === 'light') document.documentElement.setAttribute('data-theme', ctx.theme);
    if (aoTema) aoTema(ctx);
  }
  /** O dado da ferramenta: structuredContent, ou o JSON do texto quando o host só repassou o texto. */
  function dadoDe(res) {
    if (res && res.structuredContent && typeof res.structuredContent === 'object') return res.structuredContent;
    var itens = (res && res.content) || [];
    for (var i = 0; i < itens.length; i++) {
      if (itens[i] && itens[i].type === 'text' && typeof itens[i].text === 'string') {
        try { var d = JSON.parse(itens[i].text); if (d && typeof d === 'object') return d; } catch (e) { /* não era JSON */ }
      }
    }
    return null;
  }
  function avisarTamanho() {
    var h = Math.ceil(document.documentElement.getBoundingClientRect().height);
    avisar('ui/notifications/size-changed', { width: Math.ceil(document.documentElement.clientWidth), height: h });
  }
  /** Só endereço https abre como link; o resto fica como texto. */
  function linkSeguro(url) { return typeof url === 'string' && /^https:\/\/[^\s]+$/i.test(url) ? url : null; }
  function abrirLink(ev) {
    var a = ev.currentTarget;
    if (!abrirLinkOk) return; // fora de um host, o navegador segue o href
    ev.preventDefault();
    pedir('ui/open-link', { url: a.href }).catch(function () { /* o host recusou: o href continua ali */ });
  }
  /** Manda uma mensagem à conversa, como se a pessoa a tivesse escrito. Devolve se o assistente aceitou. */
  function perguntar(texto) {
    return pedir('ui/message', { role: 'user', content: [{ type: 'text', text: texto }] })
      .then(function (r) { return !(r && r.isError); }, function () { return false; });
  }
  function iniciar(o) {
    ouvintes['ui/notifications/tool-result'] = function (p) { o.aoResultado(dadoDe(p), p); };
    ouvintes['ui/notifications/tool-cancelled'] = function () { if (o.aoCancelar) o.aoCancelar(); };
    ouvintes['ui/notifications/host-context-changed'] = function (p) { aplicarHost(p, o.aoTema); };
    ouvintes['ui/notifications/tool-input'] = function () {};
    ouvintes['ui/notifications/tool-input-partial'] = function () {};
    if (window.parent === window) { if (o.aoSemHost) o.aoSemHost(); return; }
    pedir('ui/initialize', { appInfo: { name: o.nome, version: '1.0.0' }, appCapabilities: {}, protocolVersion: VERSAO })
      .then(function (r) {
        abrirLinkOk = !!(r && r.hostCapabilities && r.hostCapabilities.openLinks);
        aplicarHost(r && r.hostContext, o.aoTema);
        avisar('ui/notifications/initialized');
        // O tamanho só é avisado depois do initialized, como o App do ext-apps faz.
        avisarTamanho();
        if (typeof ResizeObserver !== 'undefined') new ResizeObserver(avisarTamanho).observe(document.documentElement);
      })
      .catch(function () { if (o.aoSemHost) o.aoSemHost(); });
  }
  return { iniciar: iniciar, linkSeguro: linkSeguro, abrirLink: abrirLink, perguntar: perguntar, emHost: window.parent !== window };
})();

/* Funções de desenho comuns: texto só entra como texto. */
function el(tag, cls, texto) {
  var n = document.createElement(tag);
  if (cls) n.className = cls;
  if (texto !== undefined && texto !== null && texto !== '') n.textContent = String(texto);
  return n;
}
/** AAAA-MM-DD (ou data e hora ISO) para DD/MM/AAAA, por texto: new Date() em data pura mostra o dia anterior em São Paulo. */
function dataBR(iso) {
  var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || '');
  return m ? m[3] + '/' + m[2] + '/' + m[1] : (iso || '');
}
function dataHoraBR(iso) {
  var m = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/.exec(iso || '');
  return m ? m[3] + '/' + m[2] + '/' + m[1] + ' ' + m[4] + ':' + m[5] : dataBR(iso);
}
function hojeISO() {
  var d = new Date();
  return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
}
function campo(rotulo, valor) {
  if (valor === null || valor === undefined || valor === '') return null;
  var l = el('div', 'campo');
  l.append(el('span', 'rot', rotulo), el('span', 'val', valor));
  return l;
}
function link(href, rotulo) {
  var seguro = Ponte.linkSeguro(href);
  if (!seguro) return null;
  var a = el('a', 'link', rotulo);
  a.href = seguro;
  a.target = '_blank';
  a.rel = 'noopener noreferrer';
  a.addEventListener('click', Ponte.abrirLink);
  return a;
}
function cabecalho(titulo) {
  var h = el('header', 'cab');
  var img = el('img', 'marca');
  img.src = SIMBOLO;
  img.alt = 'IA.med';
  h.append(img, el('span', 'titulo', titulo));
  return h;
}
/** Põe a lista em partes: o Claude corta o cartão alto demais na conversa, e 20 itens abertos passam disso.
 * Mostra os 3 primeiros e um botão que abre mais 5 por toque. */
function emPartes(corpo, lista, desenharItem) {
  var vistos = 0;
  var botao = el('button', 'mais');
  botao.type = 'button';
  botao.dataset.testid = 'ver-mais';
  function abrir(quantos) {
    lista.slice(vistos, vistos + quantos).forEach(function (r) { corpo.insertBefore(desenharItem(r), botao); });
    vistos = Math.min(vistos + quantos, lista.length);
    var faltam = lista.length - vistos;
    if (!faltam) { botao.remove(); return; }
    botao.textContent = 'Ver mais ' + Math.min(5, faltam) + (faltam > 5 ? ' de ' + faltam : '');
  }
  corpo.append(botao);
  abrir(3);
  botao.addEventListener('click', function () { abrir(5); });
}
var ESPERA_DO_PEDIDO = 10000;
/** Botão "Resumir aqui": pede o resumo na conversa. O pedido vai como fala da pessoa, então quem chama só põe
 * nele texto fixo e número conferido, nunca nome ou descrição que veio da fonte. Sem resposta em 10 s vale como
 * recusa, mas uma aceitação tardia (o host pode pedir confirmação) ainda corrige o texto. */
function resumir(pedido) {
  if (!pedido || !Ponte.emHost) return null;
  var linha = el('div', 'acoes');
  var b = el('button', 'resumir', 'Resumir aqui');
  var aviso = el('div', 'texto fraco');
  b.type = 'button';
  b.dataset.testid = 'resumir';
  aviso.setAttribute('role', 'status');
  function fim(aceitou) {
    b.disabled = aceitou;
    b.textContent = aceitou ? 'Pedido enviado' : 'Resumir aqui';
    aviso.textContent = aceitou ? '' : 'O assistente não recebeu o pedido. Escreva na conversa: ' + pedido;
  }
  b.addEventListener('click', function () {
    b.disabled = true;
    b.textContent = 'Enviando...';
    aviso.textContent = '';
    var espera = setTimeout(function () { fim(false); }, ESPERA_DO_PEDIDO);
    Ponte.perguntar(pedido).then(function (aceitou) { clearTimeout(espera); fim(aceitou); });
  });
  linha.append(b, aviso);
  return linha;
}
function faixa(texto, tipo) { return el('div', 'faixa ' + (tipo || ''), texto); }
/** Resposta sem dado, que o conector único do IA.med (iamed-mcp) monta: convite para o plano ou fonte fora do ar. */
function recado(r) {
  var c = el('div', 'vazio');
  c.dataset.testid = 'recado';
  c.append(el('div', '', r.texto));
  var a = r.link ? link(r.link, r.rotulo || 'Abrir') : null;
  if (a) { a.style.display = 'inline-block'; a.style.marginTop = '8px'; c.append(a); }
  return c;
}
