// Executar com: node --test tests/test_assistente_estado.js
const { test } = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');

const script = fs.readFileSync(path.join(__dirname, '../static/js/assistente.js'), 'utf8');

function carregar({ storage, escopo, topico = '2', pendencia = '1', admin = true, config }) {
    const elemento = (attrs = {}) => ({ style: {}, getAttribute: k => attrs[k] ?? null });
    const elementos = {
        'onboarding-assistente': elemento({ 'data-escopo': escopo, 'data-topico': topico, 'data-pendencia': pendencia }),
        'onboarding-dados': elemento({ 'data-pode-administrar': admin ? '1' : '0' }),
        'onboarding-conteudo-dinamico': elemento(), 'onboarding-etapa-label': elemento(),
        'onboarding-voltar': elemento(), 'onboarding-avancar': elemento(),
        'onboarding-minimizar': elemento(), 'onboarding-bolha': elemento(),
    };
    if (config) elementos['onboarding-configuracao-dados'] = elemento(config);
    const sandbox = { localStorage: storage, document: {
        getElementById: id => elementos[id] ?? null,
        addEventListener: (_, callback) => callback(),
    } };
    sandbox.window = sandbox;
    vm.runInNewContext(script, sandbox);
    return { sandbox, elementos };
}

test('contas e igrejas não herdam etapa nem preferência de outro escopo', () => {
    const mapa = new Map([['onboarding_etapa', '3'], ['onboarding_minimizado', '1']]);
    const storage = { getItem: key => mapa.get(key), setItem: (key, value) => mapa.set(key, value) };
    const a = carregar({ storage, escopo: '1:10:100:admin-ministerio' });
    assert.equal(a.sandbox.etapaAtual, 1);
    assert.equal(a.elementos['onboarding-assistente'].style.display, 'block');
    a.elementos['onboarding-avancar'].onclick();
    assert.equal(a.sandbox.etapaAtual, 2);
    a.elementos['onboarding-minimizar'].onclick();
    const retorno = carregar({ storage, escopo: '1:10:100:admin-ministerio', topico: '1' });
    assert.equal(retorno.sandbox.etapaAtual, 0);
    assert.equal(retorno.elementos['onboarding-assistente'].style.display, 'none');
    for (const escopo of ['2:10:100:admin-ministerio', '1:10:101:admin-ministerio', '1:11:100:admin-ministerio']) {
        const outro = carregar({ storage, escopo });
        assert.equal(outro.sandbox.etapaAtual, 1);
        assert.equal(outro.elementos['onboarding-assistente'].style.display, 'block');
    }
});

test('EBD exibe origem, valores, notificações e atalhos do contexto', () => {
    const storage = { getItem() {}, setItem() {} };
    const { elementos } = carregar({ storage, escopo: '1:10:100:admin-ministerio', topico: '3', config: {
        'data-origem-ebd': 'Configuração local da igreja', 'data-igreja-nome': 'Igreja <QA>',
        'data-ebd-dia-semana': 'Domingo', 'data-ebd-periodo': 'Trimestre', 'data-ebd-horario': '09:00',
        'data-notificar-eventos': '1', 'data-notificar-aniversarios': '0',
        'data-url-ebd': '/configuracao/igrejas/100/editar-config/?aba=ebd',
        'data-url-ebd-ministerio': '/configuracao/meu-ministerio/configuracoes/?aba=ebd',
        'data-url-notificacoes': '/configuracao/meu-ministerio/configuracoes/?aba=notificacoes',
    } });
    const html = elementos['onboarding-conteudo-dinamico'].innerHTML;
    for (const esperado of ['Configuração local da igreja', 'Igreja &lt;QA&gt;', 'Domingo', 'Trimestre', '09:00',
        'Eventos:</b> Ativadas', 'Aniversários:</b> Desativadas', '/100/editar-config/?aba=ebd', '?aba=notificacoes']) {
        assert.ok(html.includes(esperado), esperado);
    }
    assert.ok(!html.includes('Não definido'));
});

test('ausência de dados não equivale a desativado e não gera links inválidos', () => {
    const storage = { getItem() {}, setItem() {} };
    const { elementos } = carregar({ storage, escopo: '1:10:100:admin-ministerio', topico: '3', config: {
        'data-notificar-eventos': '', 'data-notificar-aniversarios': '0', 'data-url-ebd': 'https://invalid.example/',
    } });
    const html = elementos['onboarding-conteudo-dinamico'].innerHTML;
    assert.ok(html.includes('Eventos:</b> Não definido'));
    assert.ok(html.includes('Aniversários:</b> Desativadas'));
    assert.ok(!html.includes('invalid.example'));
});

test('sem armazenamento e sem administração, guia permanece utilizável', () => {
    const storage = { getItem() { throw Error('bloqueado'); }, setItem() { throw Error('bloqueado'); } };
    const a = carregar({ storage, escopo: '2:10:100:secretario-local', topico: '4', admin: false, pendencia: '0' });
    assert.equal(a.sandbox.etapaAtual, 0);
    assert.equal(a.elementos['onboarding-assistente'].style.display, 'none');
    a.elementos['onboarding-bolha'].onclick();
    assert.equal(a.elementos['onboarding-assistente'].style.display, 'block');
    a.elementos['onboarding-avancar'].onclick();
    assert.equal(a.sandbox.etapaAtual, 1);
    assert.equal(a.elementos['onboarding-avancar'].disabled, true);
});
