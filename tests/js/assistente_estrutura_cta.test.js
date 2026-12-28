const assert = require('assert');
const path = require('path');

const { resolveEstruturaCta } = require(path.resolve(__dirname, '../../static/js/assistente.js'));

function baseDados(overrides = {}) {
  return {
    identificacao_pendente: '0',
    orientar_convite: '0',
    estrutura_requer_revisao: '0',
    estrutura_pendente: '0',
    estrutura_confirmada: '0',
    ...overrides,
  };
}

const GESTAO = '/configuracao/igrejas/';
const JORNADA = '/configuracao/jornadas/estrutura/';
const USUARIOS = '/contas/usuarios/';

const cases = [
  { name: 'estrutura pendente (nunca confirmada) aponta para jornada', dados: baseDados({ estrutura_pendente: '1', estrutura_confirmada: '0' }), gestao: GESTAO, jornada: JORNADA, usuarios: USUARIOS, expect: { texto: 'Organizar estrutura', url: JORNADA } },
  { name: 'estrutura confirmada mas requer revisão aponta para jornada', dados: baseDados({ estrutura_pendente: '1', estrutura_confirmada: '1', estrutura_requer_revisao: '1' }), gestao: GESTAO, jornada: JORNADA, usuarios: USUARIOS, expect: { texto: 'Revisar estrutura', url: JORNADA } },
  { name: 'identificação pendente aponta para âncora de identificação (não conclui de novo)', dados: baseDados({ identificacao_pendente: '1', estrutura_confirmada: '1' }), gestao: GESTAO, jornada: JORNADA, usuarios: USUARIOS, expect: { texto: 'Continuar identificação da implantação', url: JORNADA + '#identificacao-implantacao' } },
  { name: 'orientar_convite (identificação já concluída) não encaminha para preenchimento; vai para Usuários e acessos', dados: baseDados({ orientar_convite: '1', identificacao_pendente: '0', estrutura_confirmada: '1' }), gestao: GESTAO, jornada: JORNADA, usuarios: USUARIOS, expect: { texto: 'Convidar para a implantação (opcional)', url: USUARIOS } },
  { name: 'orientar_convite sem URL de usuários/acessos cai para Gerenciar Igrejas (sem reabrir identificação)', dados: baseDados({ orientar_convite: '1', identificacao_pendente: '0', estrutura_confirmada: '1' }), gestao: GESTAO, jornada: JORNADA, usuarios: '', expect: { texto: 'Convidar para a implantação (opcional)', url: GESTAO } },
  { name: 'ausência de contexto administrativo de Configurações (sem URL de jornada) cai para Gerenciar Igrejas', dados: baseDados({ estrutura_pendente: '1', estrutura_confirmada: '0' }), gestao: GESTAO, jornada: '', usuarios: USUARIOS, expect: { texto: 'Abrir Gerenciar Igrejas', url: GESTAO } },
  { name: 'sem permissão e sem URL de gestão não gera link quebrado', dados: baseDados({ estrutura_pendente: '1' }), gestao: '', jornada: '', usuarios: '', expect: { texto: 'Abrir Gerenciar Igrejas', url: '' } },
];

let failed = 0;
for (const c of cases) {
  try {
    const got = resolveEstruturaCta(c.dados, c.gestao, c.jornada, c.usuarios);
    assert.deepStrictEqual(got, c.expect);
    console.log('OK  - ' + c.name);
  } catch (e) {
    failed++;
    console.error('FAIL- ' + c.name);
    console.error('  expected:', c.expect);
    console.error('  got:     ', e.actual || e.message);
  }
}

if (failed) {
  console.error(`\n${failed} case(s) failed`);
  process.exit(1);
}
console.log(`\n${cases.length} cases passed`);
