const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

function makeClassList() {
  const set = new Set();
  return {
    add(...xs) { xs.forEach(x => set.add(x)); },
    remove(...xs) { xs.forEach(x => set.delete(x)); },
    toggle(x, force) {
      if (force === undefined) { if (set.has(x)) { set.delete(x); return false; } set.add(x); return true; }
      if (force) { set.add(x); return true; }
      set.delete(x); return false;
    },
    contains(x) { return set.has(x); },
  };
}

function makeEl(tag, id = '', attrs = {}) {
  const listeners = {};
  const el = {
    tagName: String(tag || 'div').toUpperCase(),
    id,
    value: '',
    textContent: '',
    innerHTML: '',
    disabled: false,
    checked: false,
    style: {},
    dataset: {},
    children: [],
    parentElement: null,
    options: [],
    classList: makeClassList(),
    _attrs: { ...attrs },
    addEventListener(type, fn) { (listeners[type] = listeners[type] || []).push(fn); },
    dispatchEvent(ev) {
      const e = ev || {};
      if (!e.target) e.target = el;
      if (!e.preventDefault) e.preventDefault = () => { e.defaultPrevented = true; };
      (listeners[e.type] || []).slice().forEach(fn => fn(e));
      // native-like: input/change on selects also no-op here
      return !e.defaultPrevented;
    },
    click() { this.dispatchEvent({ type: 'click', target: this, preventDefault() {} }); },
    focus() { this._focused = true; },
    scrollIntoView() { this._scrolled = true; },
    getAttribute(name) { if (name === 'id') return this.id; return Object.prototype.hasOwnProperty.call(this._attrs, name) ? this._attrs[name] : null; },
    setAttribute(name, val) { if (name === 'id') this.id = String(val); this._attrs[name] = String(val); },
    hasAttribute(name) { return Object.prototype.hasOwnProperty.call(this._attrs, name); },
    removeAttribute(name) { delete this._attrs[name]; },
    appendChild(child) { child.parentElement = this; this.children.push(child); return child; },
    remove() { if (this.parentElement) this.parentElement.children = this.parentElement.children.filter(c => c !== this); this.parentElement = null; },
    closest(sel) {
      let cur = this;
      while (cur) {
        if (sel === '.premium-step-card' && cur.classList.contains('premium-step-card')) return cur;
        if (sel === '.col-md-4, .col-md-6, .col-md-3, .col-md-8, .col-12') {
          if (cur.classList.contains('col-md-4') || cur.classList.contains('col-md-6') || cur.classList.contains('col-md-3') || cur.classList.contains('col-md-8') || cur.classList.contains('col-12')) return cur;
        }
        if (sel.startsWith('.')) {
          const cls = sel.slice(1).split(',')[0].trim();
          if (cur.classList && cur.classList.contains(cls)) return cur;
        }
        cur = cur.parentElement;
      }
      return null;
    },
    querySelector(sel) { return this.querySelectorAll(sel)[0] || null; },
    querySelectorAll(sel) {
      const out = [];
      const match = (node) => matches(node, sel);
      const walk = (node) => { (node.children || []).forEach(ch => { if (match(ch)) out.push(ch); walk(ch); }); };
      walk(this);
      return out;
    },
  };
  if (attrs.class) String(attrs.class).split(/\s+/).filter(Boolean).forEach(c => el.classList.add(c));
  if (attrs['data-step']) el.dataset.step = attrs['data-step'];
  return el;
}

function matches(node, sel) {
  if (!node || !node.tagName) return false;
  if (sel === '.field-invalid, [aria-invalid="true"]') return node.classList.contains('field-invalid') || node.getAttribute('aria-invalid') === 'true';
  if (sel === '.premium-step-card') return node.classList.contains('premium-step-card');
  if (sel === '.premium-step-indicator') return node.classList.contains('premium-step-indicator');
  if (sel === '[data-required-for]') return node.getAttribute('data-required-for') !== null;
  if (sel === 'option') return node.tagName === 'OPTION';
  // simple composite selector used by script: 'input:not([type="hidden"]):not([disabled]), select:not([disabled]), textarea:not([disabled])'
  if (sel.indexOf('input:not([type="hidden"])') !== -1) {
    const isInput = node.tagName === 'INPUT' && node.getAttribute('type') !== 'hidden' && !node.disabled;
    const isSelect = node.tagName === 'SELECT' && !node.disabled;
    const isTextarea = node.tagName === 'TEXTAREA' && !node.disabled;
    return isInput || isSelect || isTextarea;
  }
  return false;
}

function makeOption(value, text, selected = false) {
  const o = makeEl('option');
  o.value = value;
  o.text = text;
  o.selected = selected;
  return o;
}

function makeSelect(id, options, value = '') {
  const sel = makeEl('select', id);
  sel.options = options;
  options.forEach(o => sel.appendChild(o));
  sel.value = value;
  const sync = () => {
    sel.selectedIndex = -1;
    sel.options.forEach((o, i) => { o.selected = (o.value === sel.value); if (o.selected && sel.selectedIndex < 0) sel.selectedIndex = i; });
    if (sel.selectedIndex < 0 && sel.options.length) sel.selectedIndex = 0;
  };
  sync();
  sel.addEventListener('change', sync);
  sel.addEventListener('input', sync);
  return sel;
}

function makeInput(id, type = 'text') {
  const i = makeEl('input', id);
  i.setAttribute('type', type);
  return i;
}

function buildDom(initial = {}) {
  const byId = {};
  const body = makeEl('body');
  const all = [];

  function reg(el) { if (el.id) byId[el.id] = el; all.push(el); return el; }
  function fieldWrap(field, labelText, requiredFor) {
    const wrap = makeEl('div', '', { class: 'col-md-6' });
    const label = makeEl('label');
    label.textContent = labelText;
    wrap.appendChild(label);
    wrap.appendChild(field);
    if (requiredFor) {
      const marker = makeEl('span', `req-${requiredFor}`, { 'data-required-for': requiredFor });
      marker.style.display = 'none';
      wrap.appendChild(marker);
      reg(marker);
    }
    body.appendChild(wrap);
    return wrap;
  }

  const form = reg(makeEl('form', 'cadastro-premium-form'));

  const tipo = reg(makeSelect('id_tipo_pessoa', [
    makeOption('', '---------'),
    makeOption('1', 'Visitante'),
    makeOption('2', 'Congregado'),
    makeOption('3', 'Membro'),
    makeOption('4', 'Novo Convertido'),
  ], initial.tipo_pessoa || ''));
  const status = reg(makeSelect('id_status_pessoa', [
    makeOption('', '---------'),
    makeOption('10', 'Ativo'),
    makeOption('11', 'Inativo'),
  ], initial.status_pessoa || ''));
  const grau = reg(makeSelect('id_grau_eclesiastico', [
    makeOption('', '---------'),
    makeOption('membro_comum', 'Membro Comum'),
    makeOption('diacono', 'Diácono'),
  ], initial.grau_eclesiastico || ''));
  const nome = reg(makeInput('id_nome')); nome.value = initial.nome || '';
  const igreja = reg(makeSelect('id_igreja', [makeOption('', '---------'), makeOption('1', 'Sede')], initial.igreja || ''));
  const tipoEntrada = reg(makeSelect('id_tipo_entrada', [makeOption('', '---------'), makeOption('BATISMO', 'Batismo'), makeOption('ACLAMACAO', 'Aclamação')], initial.tipo_entrada || ''));
  const credencial = reg(makeInput('id_numero_credencial')); credencial.value = initial.numero_credencial || '';
  const subStatus = reg(makeSelect('id_sub_status_inativo', [makeOption('', '---------'), makeOption('afastado', 'Afastado')], initial.sub_status_inativo || ''));
  const estadoCivil = reg(makeSelect('id_estado_civil', [makeOption('', '---------'), makeOption('casado', 'Casado'), makeOption('solteiro', 'Solteiro')], initial.estado_civil || ''));
  const conjuge = reg(makeSelect('id_conjuge', [makeOption('', '---------'), makeOption('9', 'Fulano')], initial.conjuge || ''));
  const dataCasamento = reg(makeInput('id_data_casamento', 'date')); dataCasamento.value = initial.data_casamento || '';
  const pais = reg(makeInput('id_pais')); pais.value = initial.pais || '';
  const foto = reg(makeInput('id_foto', 'file'));

  // gates/cards
  const cards = [];
  const gates = {};
  for (let n = 1; n <= 5; n++) {
    const gate = reg(makeEl('div', `step-gate-${n}`));
    const card = makeEl('div', `step-card-${n}`, { 'data-step': String(n), class: 'premium-step-card' });
    card.setAttribute('data-step', String(n));
    gate.appendChild(card);
    body.appendChild(gate);
    reg(card);
    cards.push(card);
    gates[n] = gate;
  }
  // place fields in cards (closest lookup)
  fieldWrap(nome, 'Nome', 'nome'); cards[0].appendChild(nome.parentElement);
  fieldWrap(tipo, 'Tipo de pessoa', 'tipo_pessoa'); cards[0].appendChild(tipo.parentElement);
  fieldWrap(status, 'Status', 'status_pessoa'); cards[0].appendChild(status.parentElement);
  fieldWrap(grau, 'Grau eclesiástico'); cards[0].appendChild(grau.parentElement);
  fieldWrap(subStatus, 'Sub-status inativo', 'sub_status_inativo'); cards[0].appendChild(subStatus.parentElement);
  fieldWrap(estadoCivil, 'Estado civil'); cards[0].appendChild(estadoCivil.parentElement);
  fieldWrap(conjuge, 'Cônjuge', 'conjuge'); cards[0].appendChild(conjuge.parentElement);
  fieldWrap(dataCasamento, 'Data casamento', 'data_casamento'); cards[0].appendChild(dataCasamento.parentElement);

  fieldWrap(igreja, 'Igreja', 'igreja'); cards[1].appendChild(igreja.parentElement);
  // step 3 no required fields
  fieldWrap(tipoEntrada, 'Tipo de entrada', 'tipo_entrada'); cards[3].appendChild(tipoEntrada.parentElement);
  fieldWrap(credencial, 'Número credencial'); cards[4].appendChild(credencial.parentElement);

  // rows expected by script
  const rowGrau = reg(makeEl('div', 'row-grau-eclesiastico-premium')); body.appendChild(rowGrau);
  const rowSub = reg(makeEl('div', 'row-sub-status-inativo-premium')); body.appendChild(rowSub);
  const rowConjuge = reg(makeEl('div', 'row-conjuge-premium')); body.appendChild(rowConjuge);
  const rowDataCas = reg(makeEl('div', 'row-data-casamento-premium')); body.appendChild(rowDataCas);

  const indicators = [1,2,3,4,5].map(n => {
    const b = reg(makeEl('button', `ind-${n}`, { 'data-step': String(n), class: 'premium-step-indicator' }));
    b.setAttribute('data-step', String(n));
    form.appendChild(b);
    return b;
  });

  const progress = reg(makeEl('div', 'premium-progress')); body.appendChild(progress);
  const progressFill = reg(makeEl('div', 'premium-progress-fill')); body.appendChild(progressFill);
  const progressText = reg(makeEl('div', 'premium-progress-text')); body.appendChild(progressText);
  const progressCount = reg(makeEl('div', 'premium-progress-count')); body.appendChild(progressCount);
  const progressStatus = reg(makeEl('div', 'premium-progress-status')); body.appendChild(progressStatus);
  const stepAlert = reg(makeEl('div', 'premium-step-alert')); body.appendChild(stepAlert);
  const prevBtn = reg(makeEl('button', 'btn-step-prev')); form.appendChild(prevBtn);
  const nextBtn = reg(makeEl('button', 'btn-step-next')); form.appendChild(nextBtn);
  const submitBtn = reg(makeEl('button', 'btn-step-submit')); form.appendChild(submitBtn);
  const summaryNome = reg(makeEl('span', 'summary-nome')); body.appendChild(summaryNome);
  const summaryTipo = reg(makeEl('span', 'summary-tipo')); body.appendChild(summaryTipo);
  const summaryStatus = reg(makeEl('span', 'summary-status')); body.appendChild(summaryStatus);
  const summaryIgreja = reg(makeEl('span', 'summary-igreja')); body.appendChild(summaryIgreja);
  const summaryStep = reg(makeEl('span', 'summary-step')); body.appendChild(summaryStep);
  const summaryFluxo = reg(makeEl('span', 'summary-fluxo')); body.appendChild(summaryFluxo);
  const a11y = reg(makeEl('div', 'premium-a11y-status')); body.appendChild(a11y);
  const photoPreview = reg(makeEl('img', 'premium-photo-preview')); body.appendChild(photoPreview);
  const listaPaises = reg(makeEl('datalist', 'lista-paises')); body.appendChild(listaPaises);
  const tipoEntradaHelp = reg(makeEl('div', 'tipo-entrada-help')); body.appendChild(tipoEntradaHelp);
  const tipoEntradaReq = reg(makeEl('span', 'tipo-entrada-required')); body.appendChild(tipoEntradaReq);

  body.appendChild(form);

  const docListeners = {};
  const document = {
    body,
    readyState: 'complete',
    getElementById(id) { return byId[id] || null; },
    querySelector(sel) { return this.querySelectorAll(sel)[0] || null; },
    querySelectorAll(sel) {
      if (sel === '.premium-step-card') return cards.slice();
      if (sel === '.premium-step-indicator') return indicators.slice();
      if (sel === '[data-required-for]') return Object.values(byId).filter(n => n.getAttribute && n.getAttribute('data-required-for') !== null);
      if (sel === '.field-invalid, [aria-invalid="true"]') {
        return Object.values(byId).filter(n => n.classList && (n.classList.contains('field-invalid') || n.getAttribute('aria-invalid') === 'true'));
      }
      return [];
    },
    addEventListener(type, fn) { (docListeners[type] = docListeners[type] || []).push(fn); },
    dispatchEvent(ev) { (docListeners[ev.type] || []).slice().forEach(fn => fn(ev)); },
    createElement(tag) { return makeEl(tag); },
  };

  return { document, windowObj: { document }, byId, tipo, status, grau, nome, igreja, tipoEntrada, credencial, progressText, progressCount, progressStatus, progressFill, stepAlert, prevBtn, nextBtn, submitBtn, indicators, cards, form, subStatus, dataCasamento, conjuge, estadoCivil, summaryStep, summaryFluxo, a11y };
}

function loadWizard(dom, { serverInvalidId = null } = {}) {
  if (serverInvalidId) {
    const el = dom.byId[serverInvalidId] || dom.document.getElementById(serverInvalidId);
    if (el) { el.classList.add('field-invalid'); el.setAttribute('aria-invalid', 'true'); }
  }
  const code = fs.readFileSync(path.resolve(__dirname, '../../secretaria/static/secretaria/cadastro_premium_multietapas.js'), 'utf8');
  const window = { document: dom.document };
  window.window = window;
  const sandbox = {
    window,
    document: dom.document,
    console,
    setTimeout: (fn) => { fn(); return 1; },
    clearTimeout: () => {},
    HTMLElement: function HTMLElement() {},
    Event: function Event(type) { this.type = type; },
    Node: function Node() {},
  };
  vm.createContext(sandbox);
  vm.runInContext(code, sandbox, { filename: 'cadastro_premium_multietapas.js' });
  dom.document.dispatchEvent({ type: 'DOMContentLoaded' });
  return sandbox;
}

function visibleStep(dom) {
  const vis = dom.cards.filter(c => c.style.display !== 'none');
  return vis.length === 1 ? parseInt(vis[0].getAttribute('data-step'), 10) : null;
}

let failed = 0;
function test(name, fn) {
  try { fn(); console.log('OK  - ' + name); }
  catch (e) { failed++; console.error('FAIL- ' + name); console.error(e && e.stack || e); }
}

// 1) Estado inicial vazio
test('vazio: inicia na etapa 1 e nao marca progresso/validacao automaticamente', () => {
  const dom = buildDom({});
  loadWizard(dom);
  assert.strictEqual(visibleStep(dom), 1);
  assert.match(dom.progressText.textContent, /^0%/);
  assert.match(dom.progressCount.textContent, /0 de 2 etapa\(s\) obrigat/);
  assert.ok(!dom.indicators[0].classList.contains('complete'));
  assert.ok(!dom.indicators[1].classList.contains('complete'));
  assert.strictEqual(dom.progressStatus.textContent.indexOf('Pendente') !== -1, true);
});

// 2) Pre-preenchido nao vira revisado/validado sozinho
test('pre-preenchido: valores existentes nao contam como etapa revisada/validada', () => {
  const dom = buildDom({ nome: 'Ana', tipo_pessoa: '1', status_pessoa: '10', igreja: '1' });
  loadWizard(dom);
  assert.strictEqual(visibleStep(dom), 1);
  assert.match(dom.progressText.textContent, /^0%/);
  assert.ok(!dom.indicators[0].classList.contains('complete'));
  assert.ok(!dom.indicators[1].classList.contains('complete'));
});

// 3) Validacao real do progresso + bloqueio de salto
test('progresso so conta apos validacao real e bloqueia salto sobre etapa intermediaria obrigatoria', () => {
  const dom = buildDom({ tipo_pessoa: '2', status_pessoa: '10', nome: '', igreja: '1' }); // Congregado max 3
  loadWizard(dom);
  // tenta avancar sem nome (etapa 1 obrigatoria)
  dom.nextBtn.click();
  assert.strictEqual(visibleStep(dom), 1);
  assert.match(dom.stepAlert.textContent, /Preencha os campos obrigat/);
  assert.match(dom.progressText.textContent, /^0%/);

  // preenche e avanca
  dom.nome.value = 'Maria';
  dom.nextBtn.click();
  assert.strictEqual(visibleStep(dom), 2);
  assert.ok(dom.indicators[0].classList.contains('complete'));
  assert.match(dom.progressText.textContent, /^50%/); // 1 de 2 obrigatorias (etapas 1 e 2)

  // tenta saltar para etapa 3 sem validar etapa 2 (remove obrigatorio para forcar bloqueio)
  dom.igreja.value = '';
  dom.igreja.dispatchEvent({ type: 'input', target: dom.igreja });
  dom.igreja.dispatchEvent({ type: 'change', target: dom.igreja });
  dom.indicators[2].click();
  assert.strictEqual(visibleStep(dom), 2);
  assert.match(dom.stepAlert.textContent, /(pendentes|obrigat|Preencha)/i);
  assert.ok(!dom.indicators[1].classList.contains('complete'));
});

// 4) Invalidacao apos remocao/alteracao de campo obrigatorio (defeito comprovado por teste)
test('remover/alterar campo obrigatorio invalida etapa ja validada', () => {
  const dom = buildDom({ nome: 'Ana', tipo_pessoa: '1', status_pessoa: '10', igreja: '1' });
  loadWizard(dom);
  // valida etapa 1
  dom.nextBtn.click();
  assert.strictEqual(visibleStep(dom), 2);
  assert.ok(dom.indicators[0].classList.contains('complete'));
  assert.match(dom.progressText.textContent, /^50%/);

  // volta e remove obrigatorio da etapa 1
  dom.indicators[0].click();
  assert.strictEqual(visibleStep(dom), 1);
  dom.nome.value = '';
  dom.nome.dispatchEvent({ type: 'input', target: dom.nome });
  dom.nome.dispatchEvent({ type: 'change', target: dom.nome });

  assert.ok(!dom.indicators[0].classList.contains('complete'), 'etapa 1 nao pode permanecer validada apos esvaziar nome obrigatorio');
  assert.match(dom.progressText.textContent, /^0%/);

  // nao pode avancar de novo sem corrigir
  dom.nextBtn.click();
  assert.strictEqual(visibleStep(dom), 1);
});

// 5) Mudanca de tipo/grau/status altera regras e obrigacoes
test('mudanca de tipo/grau/status atualiza fluxo, maxStep e bloqueio condicional', () => {
  // Membro comum inicialmente completo ate etapa 4
  const dom = buildDom({ nome: 'Joao', tipo_pessoa: '3', status_pessoa: '10', grau_eclesiastico: 'membro_comum', igreja: '1', tipo_entrada: 'BATISMO' });
  loadWizard(dom);
  dom.nextBtn.click(); // step 1
  dom.nextBtn.click(); // step 2
  dom.nextBtn.click(); // step 3
  assert.strictEqual(visibleStep(dom), 4);
  assert.strictEqual(dom.nextBtn.style.display, 'none');
  assert.notStrictEqual(dom.submitBtn.style.display, 'none');

  // muda para obreiro => maxStep 5, credencial obrigatoria na etapa 5
  dom.grau.value = 'diacono';
  dom.grau.dispatchEvent({ type: 'change', target: dom.grau });
  // gates reapplied; current step should remain 4
  assert.strictEqual(visibleStep(dom), 4);
  assert.notStrictEqual(dom.nextBtn.style.display, 'none'); // now has step 5
  dom.nextBtn.click(); // valida step 4 (tipo_entrada preenchido)
  assert.strictEqual(visibleStep(dom), 5);

  // submit sem credencial deve bloquear
  let prevented = false;
  const submitEv = { type: 'submit', target: dom.form, preventDefault() { prevented = true; this.defaultPrevented = true; }, defaultPrevented: false };
  dom.form.dispatchEvent(submitEv);
  assert.strictEqual(prevented, true);
  assert.strictEqual(visibleStep(dom), 5);
  assert.match(dom.stepAlert.textContent, /(obrigat|pendente)/i);

  // mudanca de status para inativo exige sub_status_inativo (etapa 1)
  dom.status.value = '11';
  dom.status.dispatchEvent({ type: 'change', target: dom.status });
  dom.indicators[0].click();
  assert.strictEqual(visibleStep(dom), 1);
  dom.nextBtn.click();
  assert.strictEqual(visibleStep(dom), 1, 'deve bloquear avanco sem sub_status_inativo quando inativo');
  assert.match(dom.stepAlert.textContent, /(obrigat)/i);
});

// 6) Erro do servidor sincroniza etapa + recuperacao apos correcao
test('erro de servidor abre etapa do primeiro campo invalido e permite recuperar', () => {
  // igreja vazia (etapa 2) marcada como invalida pelo servidor
  const dom = buildDom({ nome: 'Ana', tipo_pessoa: '2', status_pessoa: '10', igreja: '' });
  loadWizard(dom, { serverInvalidId: 'id_igreja' });
  assert.strictEqual(visibleStep(dom), 2);
  assert.match(dom.stepAlert.textContent, /Revise os campos destacados/);

  // corrige e avanca
  dom.igreja.value = '1';
  dom.igreja.dispatchEvent({ type: 'change', target: dom.igreja });
  dom.nextBtn.click();
  // congregado maxStep=3 e etapa 3 sem obrigatorios
  assert.strictEqual(visibleStep(dom), 3);
  assert.ok(dom.indicators[1].classList.contains('complete'));
});

// 7) Retorno para revisao + finalizacao bloqueada quando pendente + finalizacao valida
test('retorno para revisao preserva estado; bloqueia finalizacao com pendencia e permite quando valido', () => {
  const dom = buildDom({ nome: 'Ana', tipo_pessoa: '1', status_pessoa: '10', igreja: '1' }); // Visitante max 2
  loadWizard(dom);
  dom.nextBtn.click(); // valida step 1, vai para 2
  assert.strictEqual(visibleStep(dom), 2);
  assert.ok(dom.indicators[0].classList.contains('complete'));

  // volta para revisar (nao deve invalidar)
  dom.indicators[0].click();
  assert.strictEqual(visibleStep(dom), 1);
  assert.ok(dom.indicators[0].classList.contains('complete'), 'retorno para revisao nao deve invalidar etapa ja validada');

  // volta para 2 e remove igreja para criar pendencia
  dom.indicators[1].click();
  assert.strictEqual(visibleStep(dom), 2);
  dom.igreja.value = '';
  dom.igreja.dispatchEvent({ type: 'input', target: dom.igreja });
  dom.igreja.dispatchEvent({ type: 'change', target: dom.igreja });

  let prevented = false;
  const ev1 = { type: 'submit', target: dom.form, preventDefault() { prevented = true; this.defaultPrevented = true; }, defaultPrevented: false };
  dom.form.dispatchEvent(ev1);
  assert.strictEqual(prevented, true, 'submit deve bloquear com pendencia');
  assert.strictEqual(visibleStep(dom), 2);

  // corrige e finaliza
  dom.igreja.value = '1';
  dom.igreja.dispatchEvent({ type: 'input', target: dom.igreja });
  dom.igreja.dispatchEvent({ type: 'change', target: dom.igreja });
  prevented = false;
  const ev2 = { type: 'submit', target: dom.form, preventDefault() { prevented = true; this.defaultPrevented = true; }, defaultPrevented: false };
  dom.form.dispatchEvent(ev2);
  assert.strictEqual(prevented, false, 'submit deve permitir quando valido (visitante maxStep 2)');
  assert.strictEqual(dom.a11y.textContent, 'Formulário validado. Enviando cadastro.', 'deve anunciar envio quando submit valido');
});

// 8) Regressao: erro de servidor nao marca etapas anteriores como done/complete por posicao
test('erro de servidor em etapa posterior nao marca etapas anteriores como concluidas', () => {
  const dom = buildDom({ nome: 'Ana', tipo_pessoa: '2', status_pessoa: '10', igreja: '' }); // Congregado max 3
  loadWizard(dom, { serverInvalidId: 'id_igreja' }); // abre direto na etapa 2
  assert.strictEqual(visibleStep(dom), 2);
  assert.ok(!dom.indicators[0].classList.contains('complete'), 'etapa 1 nao validada nao pode ficar complete');
  assert.ok(!dom.indicators[0].classList.contains('done'), 'etapa 1 nao validada nao pode ficar done');
  assert.ok(dom.indicators[1].classList.contains('active'));
  assert.match(dom.progressText.textContent, /^0%/);
});

// 9) Regressao: ao marcar etapa como validada, progresso atualiza mesmo se salto posterior for bloqueado
test('progresso/indicadores atualizam imediatamente quando etapa atual e validada mas salto e bloqueado', () => {
  const dom = buildDom({ nome: 'Ana', tipo_pessoa: '2', status_pessoa: '10', igreja: '' }); // Congregado max 3, obrigatorias: 1 e 2
  loadWizard(dom);
  // preencher etapa 1 e tentar saltar para etapa 3 (pula etapa 2 obrigatoria)
  dom.nome.value = 'Ana';
  dom.indicators[2].click(); // alvo etapa 3
  assert.strictEqual(visibleStep(dom), 1, 'deve permanecer na etapa atual quando salto bloqueado');
  assert.ok(dom.indicators[0].classList.contains('complete'), 'etapa 1 deve ficar marcada como validada imediatamente');
  assert.match(dom.progressText.textContent, /^50%/, 'progresso deve atualizar imediatamente apos validar etapa atual');
  assert.match(dom.stepAlert.textContent, /(obrigat|pendente)/i);
});

// 10) Regressao: submit com etapa pendente preserva mensagem explicativa e nao anuncia envio
test('submit bloqueado por etapa pendente preserva mensagem e nao anuncia envio', () => {
  // Visitante max 2. Erro de servidor abre na etapa 2; etapa 1 nao foi validada.
  const dom = buildDom({ nome: 'Ana', tipo_pessoa: '1', status_pessoa: '10', igreja: '' });
  loadWizard(dom, { serverInvalidId: 'id_igreja' });
  assert.strictEqual(visibleStep(dom), 2);
  // corrige etapa 2 e submete
  dom.igreja.value = '1';
  dom.igreja.dispatchEvent({ type: 'input', target: dom.igreja });
  dom.igreja.dispatchEvent({ type: 'change', target: dom.igreja });

  let prevented = false;
  const ev = { type: 'submit', target: dom.form, preventDefault() { prevented = true; this.defaultPrevented = true; }, defaultPrevented: false };
  dom.form.dispatchEvent(ev);

  assert.strictEqual(prevented, true, 'submit deve ser bloqueado quando ha etapa pendente');
  assert.strictEqual(visibleStep(dom), 1, 'deve redirecionar para primeira etapa pendente');
  assert.match(dom.stepAlert.textContent, /pendentes antes de finalizar/i, 'mensagem explicativa de bloqueio deve ser preservada');
  assert.notStrictEqual(dom.a11y.textContent, 'Formulário validado. Enviando cadastro.', 'nao deve anunciar envio quando ha etapa pendente');
});

// 11) Regressao: bloqueio por validacao na etapa atual nao anuncia envio
test('submit bloqueado por validacao da etapa atual nao anuncia envio', () => {
  const dom = buildDom({ nome: '', tipo_pessoa: '1', status_pessoa: '10', igreja: '1' }); // etapa 1 invalida
  loadWizard(dom);
  let prevented = false;
  const ev = { type: 'submit', target: dom.form, preventDefault() { prevented = true; this.defaultPrevented = true; }, defaultPrevented: false };
  dom.form.dispatchEvent(ev);
  assert.strictEqual(prevented, true);
  assert.strictEqual(visibleStep(dom), 1);
  assert.match(dom.stepAlert.textContent, /obrigat/i);
  assert.notStrictEqual(dom.a11y.textContent, 'Formulário validado. Enviando cadastro.', 'nao deve anunciar envio quando bloqueado por validacao');
});

if (failed) {
  console.error('\n' + failed + ' case(s) failed');
  process.exit(1);
}
console.log('ALL WIZARD TESTS PASSED (11 cases)');
