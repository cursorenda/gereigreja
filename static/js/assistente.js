

// assistente.js - Lógica do assistente de ajuda/onboarding

// Dados vindos de data-attributes voltam a ser texto ao renderizar HTML.
function escapeOnboardingHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, char => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    })[char]);
}

function onboardingLocalUrl(value, fallback = '') {
    const url = String(value ?? '');
    if (!url.startsWith('/') || url.startsWith('//') || /[\u0000-\u0020\\]/.test(url)) {
        return fallback;
    }
    return escapeOnboardingHtml(url);
}

// Array global de etapas do onboarding. Cada etapa pode ter um label e um HTML ou função de renderização.
const etapasOnboarding = [
    {
        label: 'Ministério e pessoas',
        // Esta etapa usa uma função para renderizar HTML dinâmico com os dados do ministério
        renderHtml: function(dados) {
            const igrejaNome = (dados.igreja_nome || '').trim();
            const igrejaLabel = dados.igreja_contexto_ativo === '1' ? 'Igreja em uso' : 'Igreja de referência';
            const urlCadastrar = onboardingLocalUrl(dados.url_cadastrar_pessoa);
            const blocoIgreja = igrejaNome
                ? `<div class='onboarding-ministerio-box' style='background:#eef8f7; border:1px solid #cfe8e7; border-radius:8px; padding:12px 16px; margin-bottom:10px;'>
    <b>${igrejaLabel}:</b> ${escapeOnboardingHtml(igrejaNome)}<br>
    <span style='font-size:0.95em; color:#555;'>Você pode completar os dados da igreja depois.</span>
</div>`
                : `<div style='font-size:0.95em; color:#666; margin-bottom:10px;'>Você pode completar os dados da igreja depois.</div>`;
            const blocoPrimeiraPessoa = urlCadastrar
                ? `<div style='margin: 10px 0 12px 0;'>
    <a href="${urlCadastrar}" class='btn btn-success btn-sm' id='onboarding-cadastrar-primeira-pessoa'>${dados.primeira_pessoa === '1' ? 'Cadastrar primeira pessoa' : 'Cadastrar pessoa'}</a>
    ${dados.primeira_pessoa === '1' ? `<div style='font-size:0.9em; color:#666; margin-top:6px;'>Comece pelo cadastro da primeira pessoa. A configuração da igreja pode continuar depois.</div>` : ''}
</div>`
                : '';
            return `<p><strong>Bem-vindo ao Gereigreja!</strong></p>
<p>Confira os dados do seu ministério. Use os atalhos disponíveis quando precisar.</p>
${blocoIgreja}
${blocoPrimeiraPessoa}
<div class='onboarding-ministerio-box' style='background:#f8f9fa; border:1px solid #e3e6f0; border-radius:8px; padding:12px 16px; margin-bottom:10px;'>
    <b>Nome fantasia:</b> ${escapeOnboardingHtml(dados.nome_fantasia)}<br>
    <b>Razão social:</b> ${escapeOnboardingHtml(dados.razao_social)}<br>
    <b>CNPJ:</b> ${escapeOnboardingHtml(dados.cnpj)}<br>
    <b>Responsável:</b> ${escapeOnboardingHtml(dados.responsavel)}<br>
    <b>E-mail:</b> ${escapeOnboardingHtml(dados.email)}<br>
    <b>Telefone:</b> ${escapeOnboardingHtml(dados.telefone)}<br>
    <b>Endereço:</b> ${escapeOnboardingHtml(dados.endereco)}
</div>
${dados.url_editar ? `<a href="${onboardingLocalUrl(dados.url_editar)}" class='btn btn-outline-secondary btn-sm mb-2'>Editar dados</a>` : ''}
<div style='font-size:0.95em; color:#666; margin-bottom:10px;'>
    <b>Exemplo de ministério:</b><br>
    Nome fantasia: Ministério Esperança<br>
    Razão social: Igreja Ministério Esperança Ltda<br>
</div>`;
        }
    },
    {
        label: 'Estrutura das igrejas',
        // Etapa dinâmica: mostra dados da igreja em contexto
        renderHtml: function(dados) {
            const urlEstrutura = onboardingLocalUrl(dados.url_estrutura);
            const urlJornadaEstrutura = onboardingLocalUrl(dados.url_jornada_estrutura || '');
            const urlUsuariosAcessos = onboardingLocalUrl(dados.url_usuarios_acessos || '');
            const cta = resolveEstruturaCta(dados, urlEstrutura, urlJornadaEstrutura, urlUsuariosAcessos);
            const textoEstrutura = cta.texto;
            const urlAcaoEstrutura = cta.url;
            const linkEstrutura = urlAcaoEstrutura ? `<a href="${urlAcaoEstrutura}" class="btn btn-success btn-sm mb-2">${textoEstrutura}</a>` : '';
            const linkGerenciar = (urlEstrutura && urlAcaoEstrutura !== urlEstrutura)
                ? `<a href="${urlEstrutura}" class="btn btn-outline-secondary btn-sm mb-2 ms-2">Abrir Gerenciar Igrejas</a>`
                : '';
            // Lê os dados da igreja do bloco oculto
            const el = document.getElementById('onboarding-igreja-dados');
            if (!el) {
                return `<p><strong>Igreja do Ministério</strong></p><p>Nenhuma igreja cadastrada para este ministério.</p>${linkEstrutura}`;
            }
            const contextoLabel = el.getAttribute('data-contexto-label') || 'Igreja de referência do ministério';
            const nome_igreja = el.getAttribute('data-nome-igreja') || '';
            const tipo_igreja = el.getAttribute('data-tipo-igreja') || '';
            const endereco = el.getAttribute('data-endereco') || '';
            const responsavel = el.getAttribute('data-responsavel') || '';
            const telefone = el.getAttribute('data-telefone') || '';
            const email = el.getAttribute('data-email') || '';
            const cnpj = el.getAttribute('data-cnpj') || '';
            const data_fundacao = el.getAttribute('data-data-fundacao') || '';
            return `
<p><strong>Igreja do Ministério</strong></p>
${linkEstrutura}${linkGerenciar}
<p>Confira os dados da igreja e a identificação do contexto exibido abaixo.</p>
<div class='onboarding-ministerio-box' style='background:#f8f9fa; border:1px solid #e3e6f0; border-radius:8px; padding:12px 16px; margin-bottom:10px;'>
    <b>Contexto:</b> ${escapeOnboardingHtml(contextoLabel)}<br>
    <b>Nome da igreja:</b> ${escapeOnboardingHtml(nome_igreja)}<br>
    <b>Tipo:</b> ${escapeOnboardingHtml(tipo_igreja)}<br>
    <b>CNPJ:</b> ${escapeOnboardingHtml(cnpj)}<br>
    <b>Responsável:</b> ${escapeOnboardingHtml(responsavel)}<br>
    <b>E-mail:</b> ${escapeOnboardingHtml(email)}<br>
    <b>Telefone:</b> ${escapeOnboardingHtml(telefone)}<br>
    <b>Endereço:</b> ${escapeOnboardingHtml(endereco)}<br>
    <b>Data de fundação:</b> ${escapeOnboardingHtml(data_fundacao)}
</div>
<div style='font-size:0.95em; color:#666; margin-bottom:10px;'>
    <b>Exemplo de igreja:</b><br>
    Nome: Igreja Esperança<br>
    Tipo: Sede<br>
</div>`;
        }
    },
    {
        label: 'Configurações opcionais',
        renderHtml: function(dados) {
            const el = document.getElementById('onboarding-configuracao-dados');
            if (!dados.pode_administrar || !el) {
                return '<p><strong>Configurações opcionais</strong></p><p>Resumo indisponível neste contexto. Você pode continuar utilizando o sistema normalmente.</p>';
            }
            const valor = campo => escapeOnboardingHtml(el.getAttribute(campo) || 'Não definido');
            const notificacao = campo => {
                const estado = el.getAttribute(campo);
                return estado === '1' ? 'Ativadas' : estado === '0' ? 'Desativadas' : 'Não definido';
            };
            const link = (campo, texto) => {
                const url = onboardingLocalUrl(el.getAttribute(campo));
                return url ? `<a href="${url}" class='btn btn-outline-secondary btn-sm mb-2'>${texto}</a>` : '';
            };
            const igreja = el.getAttribute('data-igreja-nome');
            return `
<p><strong>Configurações da Escola Bíblica</strong></p>
<p>${valor('data-origem-ebd')}${igreja ? ` — ${escapeOnboardingHtml(igreja)}` : ' — Nenhuma igreja selecionada'}</p>
<div class='onboarding-ministerio-box' style='background:#f8f9fa; border:1px solid #e3e6f0; border-radius:8px; padding:12px 16px; margin-bottom:10px;'>
    <b>Dia da EBD:</b> ${valor('data-ebd-dia-semana')}<br>
    <b>Período da EBD:</b> ${valor('data-ebd-periodo')}<br>
    <b>Horário da EBD:</b> ${valor('data-ebd-horario')}
</div>
${link('data-url-ebd', igreja ? 'Configurar EBD da igreja' : 'Gerenciar Igrejas')}
${link('data-url-ebd-ministerio', 'EBD do ministério')}
${igreja ? '<p>Ao definir uma configuração local, a igreja usa seus próprios parâmetros de EBD.</p>' : ''}
<p><strong>Notificações do ministério</strong></p>
<div class='onboarding-ministerio-box' style='background:#f8f9fa; border:1px solid #e3e6f0; border-radius:8px; padding:12px 16px; margin-bottom:10px;'>
    <b>Eventos:</b> ${notificacao('data-notificar-eventos')}<br>
    <b>Aniversários:</b> ${notificacao('data-notificar-aniversarios')}
</div>
${link('data-url-notificacoes', 'Editar notificações')}
<p>Configurações opcionais. Você pode continuar utilizando o sistema normalmente.</p>`;
        }
    },
    {
        label: 'Usuários e acessos',
        renderHtml: function(dados) {
            const urlCadastrar = onboardingLocalUrl(dados.url_cadastrar_pessoa);
            const linkCadastrar = urlCadastrar
                ? `<a href="${urlCadastrar}">Cadastrar pessoa</a> · `
                : '';
            return `
<p><strong>Usuários e acessos</strong></p>
<p>Convide as pessoas que vão operar o sistema e atribua os papéis corretos para cada igreja.</p>
<div class='onboarding-ministerio-box' style='background:#f8f9fa; border:1px solid #e3e6f0; border-radius:8px; padding:12px 16px; margin-bottom:10px;'>
    <b>Boas práticas:</b><br>
    - Convide o pastor/gestor responsável pela igreja quando você for apenas o implantador.<br>
    - Após o aceite do convite, atribua grupo/papel e igrejas permitidas antes de esperar que a pessoa use o sistema.<br>
    - Convite não concede acesso automaticamente; papel e escopo precisam ser revisados pelo administrador.<br>
    - Responsabilidade pastoral formal é um registro separado e não deve ser presumida só pelo cadastro/convite.
</div>
<div class="d-flex gap-2 mb-2">
    <a href="/contas/convidar/" class="btn btn-success btn-sm">Convidar usuário</a>
    <a href="/contas/usuarios/" class="btn btn-outline-primary btn-sm">Ver usuários</a>
</div>
<div style='font-size:0.95em; color:#666; margin-bottom:10px;'>
    <b>Dica:</b> para cadastrar pessoas da igreja (membros/visitantes), use Secretaria &gt; Pessoas.
    ${linkCadastrar}<a href="/secretaria/pessoas/">Ver pessoas</a>
</div>
`;
        }
    }
];

// Função para ler os dados do onboarding do DOM (vindos dos data-attributes do HTML)
function resolveEstruturaCta(dados, urlEstrutura, urlJornadaEstrutura, urlUsuariosAcessos) {
    var textoEstrutura = 'Abrir Gerenciar Igrejas';
    var urlAcaoEstrutura = urlEstrutura;
    if (dados.identificacao_pendente === '1' && urlJornadaEstrutura) {
        textoEstrutura = 'Continuar identificação da implantação';
        urlAcaoEstrutura = urlJornadaEstrutura + '#identificacao-implantacao';
    } else if (dados.orientar_convite === '1' && (urlUsuariosAcessos || urlEstrutura)) {
        textoEstrutura = 'Convidar para a implantação (opcional)';
        urlAcaoEstrutura = urlUsuariosAcessos || urlEstrutura;
    } else if (dados.estrutura_requer_revisao === '1' && urlJornadaEstrutura) {
        textoEstrutura = 'Revisar estrutura';
        urlAcaoEstrutura = urlJornadaEstrutura;
    } else if (dados.estrutura_pendente === '1' && dados.estrutura_confirmada !== '1' && urlJornadaEstrutura) {
        textoEstrutura = 'Organizar estrutura';
        urlAcaoEstrutura = urlJornadaEstrutura;
    } else if (dados.estrutura_pendente === '1' && urlJornadaEstrutura) {
        textoEstrutura = 'Revisar estrutura';
        urlAcaoEstrutura = urlJornadaEstrutura;
    }
    return { texto: textoEstrutura, url: urlAcaoEstrutura };
}

// Export para testes Node (sem impacto no browser)
if (typeof module !== 'undefined' && module.exports) {
    module.exports.resolveEstruturaCta = resolveEstruturaCta;
}

function getOnboardingDados() {
    const el = document.getElementById('onboarding-dados');
    if (!el) return {};
    const igreja = document.getElementById('onboarding-igreja-dados');
    // Retorna um objeto com todos os dados necessários para a etapa 1
    return {
        nome_fantasia: el.getAttribute('data-nome-fantasia') || '',
        razao_social: el.getAttribute('data-razao-social') || '',
        cnpj: el.getAttribute('data-cnpj') || '',
        responsavel: el.getAttribute('data-responsavel') || '',
        email: el.getAttribute('data-email') || '',
        telefone: el.getAttribute('data-telefone') || '',
        endereco: el.getAttribute('data-endereco') || '',
        url_editar: el.getAttribute('data-url-editar') || '',
        url_estrutura: el.getAttribute('data-url-estrutura') || '',
        url_jornada_estrutura: el.getAttribute('data-url-jornada-estrutura') || '',
        url_usuarios_acessos: el.getAttribute('data-url-usuarios-acessos') || '',
        pode_administrar: el.getAttribute('data-pode-administrar') === '1',
        primeira_pessoa: el.getAttribute('data-primeira-pessoa') || '0',
        estrutura_pendente: document.getElementById('onboarding-assistente')?.getAttribute('data-estrutura-pendente') || '0',
        estrutura_confirmada: document.getElementById('onboarding-assistente')?.getAttribute('data-estrutura-confirmada') || '0',
        estrutura_requer_revisao: document.getElementById('onboarding-assistente')?.getAttribute('data-estrutura-requer-revisao') || '0',
        identificacao_pendente: document.getElementById('onboarding-assistente')?.getAttribute('data-identificacao-pendente') || '0',
        orientar_convite: document.getElementById('onboarding-assistente')?.getAttribute('data-orientar-convite') || '0',
        igreja_nome: igreja?.getAttribute('data-nome-igreja') || '',
        igreja_contexto_ativo: igreja?.getAttribute('data-contexto-ativo') || '0',
        url_cadastrar_pessoa: el.getAttribute('data-url-cadastrar-pessoa') || ''
    };
}

// Função para renderizar a etapa atual do onboarding no modal
function renderOnboardingEtapa() {
    const conteudo = document.getElementById('onboarding-conteudo-dinamico');
    const label = document.getElementById('onboarding-etapa-label');
    const btnVoltar = document.getElementById('onboarding-voltar');
    const btnAvancar = document.getElementById('onboarding-avancar');
    const dados = getOnboardingDados();
    const etapa = etapasOnboarding[etapaAtual];
    // Se a etapa tem função de renderização, usa ela, senão usa o HTML estático
    if (etapa.renderHtml) {
        conteudo.innerHTML = etapa.renderHtml(dados);
    } else {
        conteudo.innerHTML = etapa.html || '';
    }
    label.textContent = etapa.label;
    btnVoltar.disabled = etapaAtual === 0;
    btnAvancar.disabled = etapaAtual === (dados.pode_administrar ? etapasOnboarding.length : 2) - 1;
    btnAvancar.textContent = 'Próximo tópico';
}

// Função para mostrar o modal do assistente
function showOnboardingModal() {
    document.getElementById('onboarding-assistente').style.display = 'block';
    guardarPreferenciaOnboarding('0');
}

// Função para esconder o modal do assistente
function hideOnboardingModal() {
    document.getElementById('onboarding-assistente').style.display = 'none';
    guardarPreferenciaOnboarding('1');
}

function chavePreferenciaOnboarding() {
    const escopo = document.getElementById('onboarding-assistente')?.getAttribute('data-escopo');
    return escopo ? `gereigreja:onboarding:v2:${escopo}:minimizado` : null;
}

function guardarPreferenciaOnboarding(value) {
    const chave = chavePreferenciaOnboarding();
    if (chave) {
        try { localStorage.setItem(chave, value); } catch (_) { /* armazenamento indisponível */ }
    }
}

function lerPreferenciaOnboarding() {
    const chave = chavePreferenciaOnboarding();
    try { return chave ? localStorage.getItem(chave) : null; } catch (_) { return null; }
}

// Inicialização do assistente: só executa uma vez por página
if (typeof document !== 'undefined') document.addEventListener('DOMContentLoaded', function() {
    // Só inicializa se o assistente está presente no DOM
    if (!document.getElementById('onboarding-assistente')) return;

    // Protege contra múltiplas inicializações
    if (window._onboardingAssistenteInit) return;
    window._onboardingAssistenteInit = true;

    // O servidor recomenda o tópico; navegação não significa conclusão de meta.
    const modal = document.getElementById('onboarding-assistente');
    const total = getOnboardingDados().pode_administrar ? etapasOnboarding.length : 2;
    const recomendado = Number(modal.getAttribute('data-topico')) - 1;
    window.etapaAtual = Number.isInteger(recomendado) && recomendado >= 0 && recomendado < total ? recomendado : 0;

    // Renderiza a etapa inicial
    renderOnboardingEtapa();

    // Botão Voltar: volta uma etapa
    document.getElementById('onboarding-voltar').onclick = function() {
        if (window.etapaAtual > 0) {
            window.etapaAtual--;
            renderOnboardingEtapa();
        }
    };
    // Botão Avançar: avança uma etapa
    document.getElementById('onboarding-avancar').onclick = function() {
        if (window.etapaAtual < total - 1) {
            window.etapaAtual++;
            renderOnboardingEtapa();
        }
    };
    // Botão de minimizar
    var btnMin = document.getElementById('onboarding-minimizar');
    if (btnMin) btnMin.onclick = hideOnboardingModal;
    // Bolha flutuante para reabrir o assistente
    var bolha = document.getElementById('onboarding-bolha');
    if (bolha) bolha.onclick = showOnboardingModal;

    // Estado inicial: mostra ou esconde o assistente conforme o localStorage
    const minimizado = lerPreferenciaOnboarding();
    const abrir = minimizado === '0' || (minimizado !== '1' && modal.getAttribute('data-pendencia') === '1');
    modal.style.display = abrir ? 'block' : 'none';
});
