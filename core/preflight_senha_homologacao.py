"""Inicialização offline, exclusiva do auxiliar de senha sintética.

Usar somente em processo filho novo. Não redefine senha nem autoriza banco.
"""
from contextlib import ExitStack
from pathlib import Path
import os
import sys


class PreflightRecusado(RuntimeError):
    pass


class InicializacaoSenhaProtegida:
    def __init__(self):
        self.setup_calls = 0
        self.bloqueios = []
        self._stack = None
        self._usado = False

    def __enter__(self):
        if self._usado or any(n == 'django' or n.startswith('django.') for n in sys.modules):
            raise PreflightRecusado('Exige processo novo e inicialização única.')
        from homologar_assinatura_existente import validar_ambiente, RUN, CLUSTER, ROOT, DB
        try:
            validar_ambiente(os.environ)
        except ValueError:
            raise PreflightRecusado('Ambiente herdado recusado.') from None
        self._usado = True
        from .postgresql_homologacao import impedir_arquivo_env, impedir_dotenv, CONFIRMACAO
        impedir_arquivo_env()
        impedir_dotenv()
        from unittest.mock import patch
        import logging
        import tempfile
        stack = self._stack = ExitStack()

        def negar(categoria):
            def bloqueado(*args, **kwargs):
                self.bloqueios.append(categoria)
                raise PreflightRecusado('Operação proibida no preflight offline.')
            return bloqueado

        try:
            for target in ('socket.socket.connect', 'socket.socket.connect_ex',
                           'socket.create_connection', 'socket.getaddrinfo',
                           'requests.sessions.Session.request'):
                stack.enter_context(patch(target, side_effect=negar('rede')))
            for method in ('request', 'request_raw', 'request_stream',
                           'request_async', 'request_raw_async', 'request_stream_async'):
                stack.enter_context(patch('stripe._api_requestor._APIRequestor.' + method,
                                          side_effect=negar('stripe')))
            for target in ('psycopg2.connect', 'sqlite3.connect', 'sqlite3.dbapi2.connect'):
                stack.enter_context(patch(target, side_effect=negar('banco')))
            for method in ('connect', 'ensure_connection'):
                stack.enter_context(patch('django.db.backends.base.base.BaseDatabaseWrapper.' + method,
                                          side_effect=negar('banco')))
            previous_logging = logging.root.manager.disable
            logging.disable(logging.CRITICAL)
            stack.callback(logging.disable, previous_logging)
            # Ambiente apenas deste filho; não altera o pai ou o Windows.
            os.environ.update(TEMP=str(Path(ROOT).parent), TMP=str(Path(ROOT).parent),
                DJANGO_SETTINGS_MODULE='core.settings_test_postgresql',
                GEREIGREJA_P313_CONFIRMAR=CONFIRMACAO,
                GEREIGREJA_P313_RUN_ID=RUN, GEREIGREJA_P313_CLUSTER_ID=CLUSTER)
            tempfile.tempdir = None
            from django.conf import settings
            config = settings.DATABASES['default']
            if (settings.SETTINGS_MODULE != 'core.settings_test_postgresql'
                    or config['ENGINE'] != 'core.postgresql_homologacao_backend'
                    or config['HOST'] != '127.0.0.1' or str(config['PORT']) != '55439'
                    or config['USER'] != 'p313_test'):
                raise PreflightRecusado('Settings protegidos divergentes.')
            config['NAME'] = DB
            import django
            from django.apps import apps
            if apps.ready:
                raise PreflightRecusado('Django já inicializado.')
            self.setup_calls += 1
            django.setup()
            if not apps.ready or self.bloqueios:
                raise PreflightRecusado('Inicialização offline incompleta ou com I/O recusado.')
            return self
        except BaseException:
            stack.close()
            self._stack = None
            raise

    def __exit__(self, *exc):
        self._stack.close()
        self._stack = None

    def validar(self, senha, user=None):
        if self._stack is None:
            raise PreflightRecusado('Validação exige contexto protegido ativo.')
        from django.contrib.auth.password_validation import validate_password
        from django.core.exceptions import ValidationError
        try:
            validate_password(senha, user=user)
        except ValidationError as error:
            permitidos = {'password_too_short', 'password_too_common',
                          'password_entirely_numeric', 'password_too_similar'}
            return {'valida': False, 'codigos': [
                item.code if item.code in permitidos else 'validacao_recusada'
                for item in error.error_list]}
        return {'valida': True, 'codigos': []}

    def validar_dupla(self, primeira, segunda, user=None):
        if not isinstance(primeira, str) or not isinstance(segunda, str) or not primeira or not segunda:
            return {'valida': False, 'codigos': ['entrada_vazia']}
        if primeira != segunda:
            return {'valida': False, 'codigos': ['confirmacao_divergente']}
        return self.validar(primeira, user=user)

    def diagnostico(self):
        from django.apps import apps
        return {'setup_calls': self.setup_calls, 'apps_ready': apps.ready,
                'bloqueios': list(self.bloqueios)}
