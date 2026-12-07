"""Auxiliares opt-in do probe sintético. Não iniciar serviços nem importar em produção."""
import json
import re

from .stripe_homologacao import HomologacaoRecusada


def capturar_fixture(user, ministerio):
    """Snapshot em memória; nunca imprimir/salvar seu conteúdo integral.

    Não lê senha, cookie, session_data ou session_key. Nenhuma chamada no import.
    O chamador deve validar previamente identidade PostgreSQL, tenant e rede.
    """
    from django.contrib.auth.models import User
    from django.contrib.sessions.models import Session
    from auditoria.models import AuditSession, AuditPageView, AccessDeniedLog, PermissionChangeLog
    from configuracao.models import Ministerio, Igreja, PerfilUsuario, Plano, AssinaturaMinisterio, AlteracaoAssinaturaPaga, HistoricoAssinatura, EventoFunil
    from configuracao.models_onboarding import OnboardingStatus
    from secretaria.models import Pessoa

    perfil = PerfilUsuario.objects.get(user_id=user.pk, ministerio_id=ministerio.pk)
    if ministerio.administrador_principal_id != user.pk:
        raise HomologacaoRecusada('Fixture sem administrador inequívoco.')
    def rows(query, *campos):
        if not campos:
            campos = tuple(f.attname for f in query.model._meta.concrete_fields if not f.primary_key)
        return list(query.order_by('pk').values(*dict.fromkeys(('pk', *campos))))
    return {'negocio': {
        'ministerio': rows(Ministerio.objects.filter(pk=ministerio.pk)),
        'igrejas': rows(Igreja.objects.filter(ministerio=ministerio)),
        'pessoas': rows(Pessoa.objects.filter(igreja__ministerio=ministerio), 'pk', 'igreja_id', 'status_pessoa_id', 'tipo_pessoa_id', 'usuario_id'),
        'perfil': rows(PerfilUsuario.objects.filter(pk=perfil.pk), 'pk', 'user_id', 'ministerio_id'),
        'igrejas_permitidas': list(perfil.igrejas_permitidas.order_by('pk').values_list('pk', flat=True)),
        'usuario': rows(User.objects.filter(pk=user.pk), 'pk', 'username', 'is_active', 'is_staff', 'is_superuser'),
        'grupos': list(user.groups.order_by('pk').values_list('pk', flat=True)),
        'permissoes': list(user.user_permissions.order_by('pk').values_list('pk', flat=True)),
        'permissoes_grupos': list(user.groups.order_by('pk').values_list('pk', 'permissions__pk')),
        'catalogo': rows(Plano.objects.all()),
        'assinaturas': rows(AssinaturaMinisterio.objects.filter(ministerio=ministerio), 'pk', 'plano_id', 'status', 'id_transacao_gateway'),
        'alteracoes': rows(AlteracaoAssinaturaPaga.objects.filter(ministerio=ministerio), 'pk', 'estado_pagamento', 'estado_ativacao'),
        'historicos': rows(HistoricoAssinatura.objects.filter(ministerio=ministerio), 'pk', 'plano_id', 'status', 'valor'),
        'logs_permissao': rows(PermissionChangeLog.objects.filter(usuario_afetado=user), 'pk', 'acao', 'grupo_id'),
        'eventos_comerciais': rows(EventoFunil.objects.filter(ministerio=ministerio).exclude(tipo='primeiro_login'), 'pk', 'tipo', 'plano_id', 'valor', 'ciclo_pagamento'),
    }, 'tecnicas': {
        'last_login': User.objects.values_list('last_login', flat=True).get(pk=user.pk),
        'sessoes': Session.objects.count(),
        'auditorias_login': rows(AuditSession.objects.filter(usuario=user), 'pk', 'usuario_id', 'ministerio_id', 'paginas_visitadas', 'logout_data_hora'),
        'pageviews': rows(AuditPageView.objects.filter(usuario=user), 'pk', 'usuario_id', 'ministerio_id', 'path', 'metodo_http', 'status_code'),
        'negacoes': rows(AccessDeniedLog.objects.filter(usuario=user), 'pk'),
        'onboarding': rows(OnboardingStatus.objects.filter(usuario=user)),
        'primeiro_login': rows(EventoFunil.objects.filter(ministerio=ministerio, tipo='primeiro_login'), 'pk', 'tipo', 'ministerio_id', 'plano_id', 'valor', 'ciclo_pagamento', 'extra'),
    }}


def comparar_fixture(before, after):
    """Aceita um único login/GET novo; registros técnicos anteriores são imutáveis."""
    if before['negocio'] != after['negocio']:
        raise HomologacaoRecusada('Mudança de negócio, vínculo ou permissão detectada.')
    a, b = before['tecnicas'], after['tecnicas']
    novos = {}
    for key in ('auditorias_login', 'pageviews', 'onboarding', 'negacoes', 'primeiro_login'):
        antigos = {r['pk']: r for r in a[key]}
        atuais = {r['pk']: r for r in b[key]}
        if any(atuais.get(pk) != row for pk, row in antigos.items()):
            raise HomologacaoRecusada('Registro técnico anterior alterado ou removido.')
        novos[key] = [r for pk, r in atuais.items() if pk not in antigos]
    if (b['sessoes'] - a['sessoes'] != 1 or len(novos['auditorias_login']) != 1
            or len(novos['pageviews']) != 1 or novos['negacoes']
            or len(novos['primeiro_login']) != (0 if a['primeiro_login'] else 1)
            or len(novos['onboarding']) > (0 if a['onboarding'] else 1)
            or b['last_login'] is None or (a['last_login'] and b['last_login'] < a['last_login'])):
        raise HomologacaoRecusada('Quantidade ou tipo de gravação técnica inesperada.')
    page = novos['pageviews'][0]
    if (page['path'] != '/configuracao/assinatura/' or page['metodo_http'] != 'GET'
            or page['status_code'] != 200 or novos['auditorias_login'][0]['paginas_visitadas'] != 1):
        raise HomologacaoRecusada('Auditoria não corresponde ao GET aprovado.')
    if novos['primeiro_login']:
        event = novos['primeiro_login'][0]
        uid = before['negocio']['usuario'][0]['pk']
        mid = before['negocio']['ministerio'][0]['pk']
        if (event['ministerio_id'] != mid or event['plano_id'] is not None or event['valor'] is not None
                or event['ciclo_pagamento'] is not None or event['extra'] != {'user_id':uid,'origem':'auth_login'}):
            raise HomologacaoRecusada('Telemetria de login inesperada.')
    return {'sessoes_novas': 1, 'auditorias_login_novas': 1, 'pageviews_novos': 1,
            'onboarding_novos': len(novos['onboarding']), 'primeiro_login_novos':len(novos['primeiro_login']), 'negocio_preservado': True}


class EscritasTecnicasProbe:
    """execute_wrapper apenas da conexão protegida, sem registrar parâmetros SQL.

    Não desfaz alterações; seu uso real exige autorização das gravações técnicas.
    Chaves de sessões novas ficam somente na memória, nunca no relatório.
    """
    def __init__(self, usuario_id, ministerio_id, before):
        self.usuario_id, self.ministerio_id = usuario_id, ministerio_id
        self.sessoes_novas = set()
        self.auditorias_anteriores = {r['pk'] for r in before['tecnicas']['auditorias_login']}
        self.recusas = []
        self.escritas = {}

    def negar(self):
        self.recusas.append('escrita_inesperada')
        raise HomologacaoRecusada('SQL fora das gravações técnicas autorizadas.')

    def __call__(self, execute, sql, params, many, context):
        verb = sql.lstrip().split(None, 1)[0].upper()
        if ';' in sql or many:
            self.negar()
        if verb in ('SELECT', 'SHOW', 'PRAGMA', 'BEGIN', 'SAVEPOINT', 'RELEASE', 'ROLLBACK', 'COMMIT'):
            return execute(sql, params, many, context)
        match = re.match(r'\s*(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+"([a-z_0-9]+)"', sql, re.I)
        if match is None:
            self.negar()
        table = match[1]
        allowed = False
        if verb == 'INSERT':
            fields = re.match(r'\s*INSERT\s+INTO\s+"[a-z_0-9]+"\s*\(([^)]+)\)', sql, re.I)
            columns = re.findall(r'"([a-z_0-9]+)"', fields[1]) if fields else []
            if len(columns) != len(params or ()):
                self.negar()
            values = dict(zip(columns, params))
            if table == 'django_session':
                allowed = set(columns) == {'session_key', 'session_data', 'expire_date'}
                if allowed:
                    self.sessoes_novas.add(values['session_key'])
            elif table in ('auditoria_auditsession', 'auditoria_auditpageview', 'auditoria_accessdeniedlog'):
                allowed = values.get('usuario_id') == self.usuario_id and values.get('ministerio_id') == self.ministerio_id
            elif table == 'configuracao_onboardingstatus':
                allowed = values.get('usuario_id') == self.usuario_id
            elif table == 'configuracao_eventofunil':
                extra = values.get('extra')
                if isinstance(extra,str):
                    extra = json.loads(extra)
                elif hasattr(extra,'adapted'):
                    extra = extra.adapted
                elif hasattr(extra,'obj'):
                    extra = extra.obj
                allowed = (values.get('tipo') == 'primeiro_login' and values.get('ministerio_id') == self.ministerio_id
                    and values.get('plano_id') is None and values.get('valor') is None and values.get('ciclo_pagamento') is None
                    and extra == {'user_id':self.usuario_id,'origem':'auth_login'})
        elif verb in ('UPDATE', 'DELETE'):
            target = re.search(r'WHERE\s+(?:"[a-z_0-9]+"\.)?"(id|session_key)"\s*=\s*%s\s*$', sql, re.I)
            set_part = sql.split(' SET ', 1)[-1].split(' WHERE ', 1)[0]
            columns = set(re.findall(r'"([a-z_0-9]+)"\s*=', set_part))
            if target and params:
                pk = params[-1]
                if table == 'auth_user':
                    allowed = verb == 'UPDATE' and target[1] == 'id' and pk == self.usuario_id and columns == {'last_login'}
                elif table == 'django_session':
                    allowed = target[1] == 'session_key' and pk in self.sessoes_novas and (verb == 'DELETE' or columns <= {'session_data', 'expire_date'})
                elif table == 'auditoria_auditsession' and verb == 'UPDATE' and columns == {'paginas_visitadas'} and pk not in self.auditorias_anteriores:
                    from auditoria.models import AuditSession
                    allowed = AuditSession.objects.filter(pk=pk, usuario_id=self.usuario_id, ministerio_id=self.ministerio_id).exists()
            if table == 'django_session' and verb == 'DELETE' and params:
                rotation = re.search(r'WHERE\s+(?:"django_session"\.)?"session_key"\s+IN\s*\((%s(?:,\s*%s)*)\)\s*$', sql, re.I)
                allowed = allowed or bool(rotation and set(params) <= self.sessoes_novas)
        if not allowed:
            self.negar()
        self.escritas[table] = self.escritas.get(table, 0) + 1
        return execute(sql, params, many, context)
