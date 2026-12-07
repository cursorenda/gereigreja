"""Auxiliar opt-in pós-contratação. Nunca importado por regras de produção."""
from contextlib import contextmanager
import re

from .probe_fixture_homologacao import EscritasTecnicasProbe
from .stripe_homologacao import HomologacaoRecusada


ROTAS = {
    ('/accounts/login/', 'GET'), ('/accounts/login/', 'POST'),
    ('/contas/contexto-de-atuacao/', 'GET'), ('/contas/contexto-de-atuacao/', 'POST'),
    ('/configuracao/assinatura/', 'GET'), ('/configuracao/assinatura/', 'POST'),
    ('/secretaria/dashboard/', 'GET'), ('/agenda/', 'GET'),
}


def conferir_credencial(user, senha):
    """Sem setter, save ou HTTP; recusa inclusive upgrade implícito no login."""
    from django.contrib.auth.hashers import check_password, get_hasher, identify_hasher
    if not isinstance(senha, str) or not senha or not user.is_active:
        raise HomologacaoRecusada('Credencial sintética não confirmada; nenhum HTTP executado.')
    if not check_password(senha, user.password):
        raise HomologacaoRecusada('Credencial sintética não confirmada; nenhum HTTP executado.')
    hasher, preferred = identify_hasher(user.password), get_hasher()
    if hasher.algorithm != preferred.algorithm or preferred.must_update(user.password):
        raise HomologacaoRecusada('Login exigiria atualização do hash; escrita não autorizada.')


class DiagnosticoLoginProbe:
    """Observa o fluxo real, sem revalidar formulário ou substituir autenticação.

    Opt-in e somente neste processo de probe. Guarda apenas códigos catalogados;
    nunca usa mensagens, error.params, form.data, cookies ou valores de sessão.
    TemplateResponse.context_data funciona mesmo sem response.context do runner.
    """
    CODIGOS = {'required', 'invalid_login', 'inactive', 'max_length',
               'null_characters_not_allowed', 'invalid'}

    def __init__(self, path, usuario_id):
        if path != '/accounts/login/' or type(usuario_id) is not int or usuario_id <= 0:
            raise HomologacaoRecusada('Diagnóstico restrito ao login do probe.')
        self.path, self.usuario_id = path, usuario_id
        self.registros, self.formulario, self.csrf = [], None, {}

    @staticmethod
    def resumo_formulario(form):
        fields = [name for name in form.fields if re.fullmatch(r'[a-z_][a-z_0-9]{0,63}', name)]
        errors = getattr(form, '_errors', None)
        codes = {}
        if errors is not None:
            for field, items in errors.as_data().items():
                key = field if field in fields or field == '__all__' else 'outro_campo'
                codes[key] = [error.code if error.code in DiagnosticoLoginProbe.CODIGOS
                              else 'codigo_nao_catalogado' for error in items]
        return {'formulario': type(form).__module__ + '.' + type(form).__name__,
                'campos': sorted(fields), 'vinculado': bool(form.is_bound),
                'validacao_executada': bool(form.is_bound and errors is not None),
                'formulario_valido': not bool(errors) if form.is_bound and errors is not None else None,
                'erros': codes, 'autenticacao_formulario': getattr(form, 'user_cache', None) is not None}

    def __enter__(self):
        from contextlib import ExitStack
        from unittest.mock import patch
        from contas.views import RoleAwareLoginView
        from django.middleware.csrf import CsrfViewMiddleware
        self.stack = ExitStack()
        valid, invalid = RoleAwareLoginView.form_valid, RoleAwareLoginView.form_invalid
        csrf = CsrfViewMiddleware.process_view
        accept, reject = CsrfViewMiddleware._accept, CsrfViewMiddleware._reject
        def capture(original):
            def observed(view, form):
                if view.request.path == self.path:
                    self.formulario = self.resumo_formulario(form)
                return original(view, form)
            return observed
        def observe_csrf(middleware, request, callback, args, kwargs):
            result = csrf(middleware, request, callback, args, kwargs)
            if request.path == self.path:
                state = 'nao_aplicavel' if request.method in ('GET', 'HEAD', 'OPTIONS', 'TRACE') else 'nao_comprovado'
                if request.method == 'POST':
                    if result is not None and result.status_code == 403:
                        state = 'recusado'
                    elif (getattr(request, 'csrf_processing_done', False)
                          and not getattr(request, '_dont_enforce_csrf_checks', False)
                          and not getattr(callback, 'csrf_exempt', False)):
                        state = 'aceito'
                self.csrf[request.method] = state
            return result
        def observe_accept(middleware, request):
            result = accept(middleware, request)
            if request.path == self.path:
                self.csrf[request.method] = ('nao_aplicavel' if request.method != 'POST' else
                    ('nao_comprovado' if getattr(request, '_dont_enforce_csrf_checks', False) else 'aceito'))
            return result
        def observe_reject(middleware, request, reason):
            # O motivo bruto pode conter origem/token: não armazená-lo.
            if request.path == self.path:
                self.csrf[request.method] = 'recusado'
            return reject(middleware, request, reason)
        self.stack.enter_context(patch.object(RoleAwareLoginView, 'form_valid', capture(valid)))
        self.stack.enter_context(patch.object(RoleAwareLoginView, 'form_invalid', capture(invalid)))
        self.stack.enter_context(patch.object(CsrfViewMiddleware, 'process_view', observe_csrf))
        # Cobrem também process_view já vinculado/cached pelo Client.handler.
        self.stack.enter_context(patch.object(CsrfViewMiddleware, '_accept', observe_accept))
        self.stack.enter_context(patch.object(CsrfViewMiddleware, '_reject', observe_reject))
        return self

    def __exit__(self, *args):
        return self.stack.__exit__(*args)

    def observar(self, response, path, method):
        if path != self.path or method not in ('GET', 'POST'):
            raise HomologacaoRecusada('Rota fora do diagnóstico de login.')
        context = getattr(response, 'context_data', None)
        form = context.get('form') if isinstance(context, dict) else None
        summary = self.resumo_formulario(form) if form is not None else self.formulario
        request = response.wsgi_request
        session = getattr(request, 'session', None)
        authenticated_session = session is not None and session.get('_auth_user_id') == str(self.usuario_id)
        csrf = self.csrf.get(method, 'nao_comprovado')
        location = response.get('Location')
        from urllib.parse import urlsplit
        redirect = None
        if isinstance(location, str):
            parsed = urlsplit(location)
            redirect = parsed.path if not parsed.scheme and not parsed.netloc else '[externo]'
        self.registros.append({
            'url': request.path, 'method': method, 'status': response.status_code,
            'redirecionamento': redirect, **(summary or {'formulario': None, 'campos': [],
                'validacao_executada': False, 'formulario_valido': None, 'erros': {},
                'autenticacao_formulario': False}),
            'usuario_autenticado': bool(getattr(getattr(request, 'user', None), 'is_authenticated', False)),
            'sessao_autenticada': authenticated_session, 'csrf': csrf,
            'bloqueio': 'csrf' if csrf == 'recusado' else
                ('middleware_ou_view_nao_identificado' if response.status_code in (401, 403) else None),
        })

    def erro(self, mensagem):
        error = HomologacaoRecusada(mensagem)
        # Snapshot independente, sem referências a objetos de request/form/session.
        import copy
        error.diagnostico_login = copy.deepcopy(self.registros)
        return error


class GuardaAssinaturaExistente(EscritasTecnicasProbe):
    """Whitelist adicional do probe, nunca um middleware de produção.

    Exceções engolidas pela aplicação também ficam em recusas e invalidam o probe.
    Não apaga sessões nem admite onboarding/telemetria de primeiro login novos.
    """
    def __init__(self, usuario_id, ministerio_id, before):
        super().__init__(usuario_id, ministerio_id, before)
        self.rota = None
        self.executadas = set()

    @contextmanager
    def etapa(self, path, method):
        rota = (path, method)
        if self.rota or rota not in ROTAS or rota in self.executadas:
            self.negar()
        self.executadas.add(rota)
        self.rota = rota
        try:
            yield
        finally:
            self.rota = None

    def __call__(self, execute, sql, params, many, context):
        verb = sql.lstrip().split(None, 1)[0].upper()
        if (many or ';' in sql or '--' in sql or '/*' in sql
                or re.search(r'\b(nextval|setval|set_config|dblink\w*|lo_import|pg_terminate_backend)\s*\(', sql, re.I)):
            self.negar()
        if verb in ('SELECT', 'SHOW', 'BEGIN', 'SAVEPOINT', 'RELEASE', 'ROLLBACK', 'COMMIT'):
            return execute(sql, params, many, context)
        if verb not in ('INSERT', 'UPDATE') or self.rota is None:
            self.negar()
        match = re.match(r'\s*(?:INSERT\s+INTO|UPDATE)\s+"([a-z_0-9]+)"', sql, re.I)
        if not match:
            self.negar()
        table = match[1]
        if table not in ('auth_user', 'django_session', 'auditoria_auditsession',
                          'auditoria_auditpageview', 'auditoria_accessdeniedlog'):
            self.negar()
        if table == 'auth_user' and (self.rota != ('/accounts/login/', 'POST')
                                      or self.escritas.get(table, 0)):
            self.negar()
        if verb == 'UPDATE' and table == 'auditoria_auditsession':
            from auditoria.models import AuditSession
            if not params or len(params) != 2:
                self.negar()
            current = AuditSession.objects.filter(pk=params[-1], usuario_id=self.usuario_id,
                ministerio_id=self.ministerio_id).values_list('paginas_visitadas', flat=True).first()
            if current is None or params[0] != current + 1:
                self.negar()
        if verb == 'INSERT':
            fields = re.match(r'\s*INSERT\s+INTO\s+"[a-z_0-9]+"\s*\(([^)]+)\)', sql, re.I)
            columns = re.findall(r'"([a-z_0-9]+)"', fields[1]) if fields else []
            if len(columns) != len(params or ()) or len(columns) != len(set(columns)):
                self.negar()
            values = dict(zip(columns, params))
            if table == 'django_session':
                from django.contrib.sessions.models import Session
                if (len(self.sessoes_novas) >= 2 or not values.get('session_key')
                        or Session.objects.filter(session_key=values['session_key']).exists()):
                    self.negar()
            elif table == 'auditoria_auditsession':
                if self.escritas.get(table, 0) or 'id' in values:
                    self.negar()
            elif table in ('auditoria_auditpageview', 'auditoria_accessdeniedlog'):
                path_key = 'path' if table == 'auditoria_auditpageview' else 'url_path'
                if ('id' in values or (values.get(path_key), values.get('metodo_http')) != self.rota
                        or self.escritas.get(table, 0) >= 12):
                    self.negar()
                if values.get('sessao_id') is not None:
                    from auditoria.models import AuditSession
                    if not AuditSession.objects.filter(pk=values['sessao_id'],
                            usuario_id=self.usuario_id, ministerio_id=self.ministerio_id).exists():
                        self.negar()
        # A whitelist anterior também confere usuário, Ministério e WHERE por PK.
        return super().__call__(execute, sql, params, many, context)


def capturar_assinatura(user, ministerio):
    """Snapshot em memória; não serializar senha, cookies ou dados de sessão."""
    from .probe_fixture_homologacao import capturar_fixture
    from configuracao.models import AssinaturaMinisterio, AlteracaoAssinaturaPaga, HistoricoAssinatura, EventoStripeProcessado
    from auditoria.models import AuditSession, AuditPageView, AccessDeniedLog
    from secretaria.models import Pessoa
    result = capturar_fixture(user, ministerio)
    for key, model in (('assinaturas_completas', AssinaturaMinisterio),
                       ('alteracoes_completas', AlteracaoAssinaturaPaga),
                       ('historicos_completos', HistoricoAssinatura),
                       ('recibos_stripe', EventoStripeProcessado)):
        result['negocio'][key] = list(model.objects.filter(ministerio=ministerio).order_by('pk').values())
    result['negocio']['pessoas_completas'] = list(Pessoa.objects.filter(
        igreja__ministerio=ministerio).order_by('pk').values())
    for key, model in (('auditorias_login', AuditSession), ('pageviews', AuditPageView),
                       ('negacoes', AccessDeniedLog)):
        result['tecnicas'][key] = list(model.objects.filter(usuario=user).order_by('pk').values())
        # values() usa id; manter convenção comum do comparador.
        for row in result['tecnicas'][key]:
            row['pk'] = row.pop('id')
    return result


def comparar_assinatura(before, after, guard):
    if guard.recusas or before['negocio'] != after['negocio']:
        raise HomologacaoRecusada('Recusa SQL ou alteração comercial detectada.')
    a, b = before['tecnicas'], after['tecnicas']
    if (not a['onboarding'] or not a['primeiro_login']
            or a['onboarding'] != b['onboarding'] or a['primeiro_login'] != b['primeiro_login']):
        raise HomologacaoRecusada('Onboarding ou primeiro login ausente/alterado.')
    deltas = {}
    for key in ('auditorias_login', 'pageviews', 'negacoes'):
        old = {row['pk']: row for row in a[key]}
        new = {row['pk']: row for row in b[key]}
        if any(new.get(pk) != row for pk, row in old.items()):
            raise HomologacaoRecusada('Auditoria anterior alterada ou removida.')
        deltas[key] = len(new) - len(old)
    if (b['sessoes'] - a['sessoes'] != len(guard.sessoes_novas)
            or not 1 <= len(guard.sessoes_novas) <= 2 or deltas['auditorias_login'] != 1
            or not 1 <= deltas['pageviews'] <= 12 or not 1 <= deltas['negacoes'] <= 5
            or b['last_login'] is None or (a['last_login'] and b['last_login'] < a['last_login'])):
        raise HomologacaoRecusada('Gravações técnicas fora dos limites do probe.')
    return {'negocio_preservado': True, 'onboarding_preservado': True,
            'sessoes_novas': len(guard.sessoes_novas), **deltas}


def executar_http(user, ministerio, plano, senha):
    """HTTP local em autocommit; depende do chamador instalar bloqueios de rede/SDK.

    Nenhum force_login, alteração de middleware, atomic externo ou limpeza.
    """
    conferir_credencial(user, senha)
    from django.db import connection
    from django.test import Client
    from django.urls import reverse
    from unittest.mock import patch
    from configuracao.services_contratacao_stripe import _validar_local
    if connection.in_atomic_block or not connection.get_autocommit():
        raise HomologacaoRecusada('O probe exige autocommit real.')
    before = capturar_assinatura(user, ministerio)
    if not before['tecnicas']['onboarding'] or not before['tecnicas']['primeiro_login']:
        raise HomologacaoRecusada('Estado anterior obrigatório ausente.')
    guard = GuardaAssinaturaExistente(user.pk, ministerio.pk, before)
    client = Client(enforce_csrf_checks=True, SERVER_NAME='127.0.0.1')
    login = reverse('login')
    diagnostico = DiagnosticoLoginProbe(login, user.pk)
    statuses = []
    def request(path, method='GET', data=None, expected=200):
        if connection.in_atomic_block:
            raise HomologacaoRecusada('HTTP dentro de transação recusado.')
        with guard.etapa(path, method):
            response = getattr(client, method.lower())(path, data or {})
        statuses.append({'path': path, 'method': method, 'status': response.status_code})
        if path == login:
            diagnostico.observar(response, path, method)
        if guard.recusas or response.status_code != expected:
            raise diagnostico.erro('Status ou gravação inesperada no HTTP local.')
        return response
    def csrf():
        return client.cookies['csrftoken'].value
    with connection.execute_wrapper(guard), diagnostico:
        request(login)
        request(login, 'POST', {'username': user.username, 'password': senha,
                'csrfmiddlewaretoken': csrf()}, 302)
        if diagnostico.registros[-1]['csrf'] != 'aceito':
            raise diagnostico.erro('Verificação CSRF do login não comprovada.')
        if client.session.get('_auth_user_id') != str(user.pk):
            raise diagnostico.erro('Login real não confirmado.')
        selector = reverse('contas:contexto_atuacao')
        request(selector)
        request(selector, 'POST', {'chave': f'admin-ministerio:ministerio:{ministerio.pk}',
                'csrfmiddlewaretoken': csrf()}, 302)
        billing = reverse('configuracao:gerenciar_assinatura')
        response = request(billing)
        html = response.content.decode()
        from django.utils.formats import number_format
        price = f'R$ {number_format(plano.preco_mensal, 2)}'
        if (any(text not in html for text in (plano.get_nome_display(), 'Ativa', price,
                 '/mês', 'Paga', '1/2', '1/1', 'id="preco-plano-atual"'))
                or any(text in html for text in ('name="plano_id"', 'Regularizar pessoas ativas'))
                or re.search(r'>\s*None\s*<', html)):
            raise HomologacaoRecusada('HTML da assinatura divergente.')
        request(reverse('secretaria:dashboard'))
        request('/agenda/', expected=403)
        from configuracao.services_assinatura import usuario_pode_usar_modulo
        modules = {name: usuario_pode_usar_modulo(user, name) for name in (
            'secretaria', 'agenda', 'eventos', 'financeiro', 'escola_biblica', 'comunicacao')}
        if not modules['secretaria'] or any(value for name, value in modules.items() if name != 'secretaria'):
            raise HomologacaoRecusada('Permissões de módulos divergem do contrato sintético.')
        with patch('configuracao.services_contratacao_stripe._validar_local', wraps=_validar_local) as validation:
            request(billing, 'POST', {'plano_id': plano.pk, 'ciclo_pagamento': 'mensal',
                    'csrfmiddlewaretoken': csrf()}, 302)
            if validation.call_count != 1:
                raise HomologacaoRecusada('POST não alcançou a validação comercial real.')
    after = capturar_assinatura(user, ministerio)
    result = comparar_assinatura(before, after, guard)
    import hashlib
    import json
    def digest(value):
        return hashlib.sha256(json.dumps(value, sort_keys=True, default=str,
            ensure_ascii=False).encode('utf-8')).hexdigest()
    return {**result, 'http': statuses, 'recompra_recusada_no_backend': True,
            'diagnostico_login': diagnostico.registros,
            'escritas_tecnicas': dict(guard.escritas), 'modulos': modules,
            'negocio_antes_sha256': digest(before['negocio']),
            'negocio_depois_sha256': digest(after['negocio']),
            'onboarding_sha256': digest(after['tecnicas']['onboarding'])}
