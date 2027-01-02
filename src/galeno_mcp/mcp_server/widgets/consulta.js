/* Cartão de buscar_pcdt. Tudo o que aparece veio no resultado da ferramenta: nada é resumido nem recomendado. */
var TITULO = 'Protocolos clínicos do SUS';
var FRASE_FONTE = 'Leia o protocolo completo antes de decidir: trecho solto não traz as exceções.';
var LIMITE_CARTOES = 20;
var SECOES = { introducao: 'introdução', classificacao: 'classificação', diagnostico: 'diagnóstico', tratamento: 'tratamento', monitoramento: 'monitoramento' };
var raiz = document.getElementById('raiz');

/** O campo 'aviso' é escrito para o modelo. Aqui sai o que serve a quem lê o cartão. */
function avisoParaPessoa(d) {
  var so = (d.resultados || []).some(function (r) { return r.origem === 'texto'; });
  if (so) return 'Nenhum protocolo tem esse nome. Estes só citam o termo e podem não tratar da condição.';
  if ((d.resultados || []).length) return '';
  return (d.aviso || '').replace(/ Rode 'pcdt-cli sync' antes de consultar\./, '');
}

function dobra(texto, i, aberta) {
  var d = el('details', 'artigo');
  d.dataset.testid = 'trecho';
  d.open = aberta;
  d.append(el('summary', '', 'Trecho ' + (i + 1) + ' do protocolo'), el('div', 'texto', texto));
  return d;
}

function cartaoProtocolo(r, primeiro) {
  var c = el('article', 'item');
  c.dataset.testid = 'protocolo';
  var l1 = el('div', 'linha1');
  l1.append(el('div', 'nome', r.condicao));
  if (r.vigente !== false) l1.append(el('span', 'selo ok', 'Vigente'));
  c.append(l1);
  if (r.portaria) c.append(el('div', 'texto fraco', r.portaria));
  if (r.nota_atualizacao) c.append(el('span', 'chip aviso', 'Nota do portal: ' + r.nota_atualizacao));
  var secoes = (r.secoes_disponiveis || []).map(function (s) { return SECOES[s] || s; });
  if (secoes.length && !(r.trechos || []).length) c.append(el('div', 'texto fraco', 'Traz: ' + secoes.join(', ') + '.'));
  (r.trechos || []).forEach(function (t, i) { c.append(dobra(t, i, primeiro && i === 0)); });
  if (r.texto_completo_disponivel === false) c.append(el('span', 'chip', 'O texto deste protocolo ainda não está na base: abra o PDF.'));
  var ligacoes = el('div', 'texto');
  [link(r.url_pdf, 'Protocolo completo (PDF)'), link(r.url_resumido, 'Versão resumida da Conitec')].forEach(function (a) { if (a) ligacoes.append(a); });
  if (ligacoes.firstChild) c.append(ligacoes);
  return c;
}

function desenhar(d) {
  raiz.replaceChildren();
  var cab = cabecalho(TITULO);
  if (!d) { raiz.append(cab, el('div', 'vazio', 'Sem dados para mostrar.')); return; }
  if (d.recado) { raiz.append(cab, recado(d.recado)); return; }
  cab.append(el('span', 'sub', d.termo || ''));
  raiz.append(cab);
  var lista = d.resultados || [];
  var aviso = avisoParaPessoa(d);
  if (aviso && lista.length) raiz.append(faixa(aviso, 'aviso'));
  var corpo = el('div', 'corpo');
  if (!lista.length) corpo.append(el('div', 'vazio', aviso || 'Nenhum protocolo encontrado.'));
  else emPartes(corpo, lista.slice(0, LIMITE_CARTOES), function (r) { return cartaoProtocolo(r, r === lista[0]); });
  raiz.append(corpo);
  var pe = el('div', 'pe');
  if (lista.some(function (r) { return (r.trechos || []).length; })) {
    pe.append(el('div', 'fonte', 'Dose e esquema: confira no PDF. No trecho, tabela perde as colunas e o número da referência pode colar na medida.'));
  }
  pe.append(el('div', 'fonte', FRASE_FONTE));
  pe.append(el('div', '', 'Cópia dos PCDTs da Conitec, Ministério da Saúde. O IA.med não é fonte oficial: confirme a vigência no portal.'));
  raiz.append(pe);
}

Ponte.iniciar({
  nome: 'galeno-mcp-consulta',
  aoResultado: desenhar,
  aoCancelar: function () { raiz.replaceChildren(cabecalho(TITULO), el('div', 'vazio', 'A consulta foi cancelada.')); },
  aoSemHost: function () { if (!raiz.firstChild) desenhar(null); }
});
raiz.append(cabecalho(TITULO), el('div', 'vazio', 'Consultando...'));
