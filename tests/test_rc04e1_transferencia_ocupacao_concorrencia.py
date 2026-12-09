from time import sleep
from datetime import timedelta
from decimal import Decimal
from threading import Event, Thread
from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.middleware import SessionMiddleware
from django.db import close_old_connections, connection
from django.db.models.query import QuerySet
from django.test import RequestFactory, TransactionTestCase
from django.utils import timezone

from configuracao.models import AssinaturaMinisterio, Igreja, Ministerio, PerfilUsuario, Plano
from contas.constants import PASTOR_LOCAL
from secretaria.models import Cargo, Membro, MembroCargo, StatusPessoa, TipoPessoa, TransferenciaMembro
from secretaria.transferencia_views import aprovar_transferencia
from secretaria.views.cargos import gerenciar_ocupantes


def _unwrap(view):
    seen = set()
    while hasattr(view, '__wrapped__') and id(view) not in seen:
        seen.add(id(view))
        view = view.__wrapped__
    return view


@skipUnless(connection.vendor == 'postgresql', 'Requires disposable PostgreSQL; SQLite cannot prove row locks.')
class TransferenciaOcupacaoConcorrenciaTests(TransactionTestCase):
    """P0-A RC-04E: transferencia x criacao de ocupacao ativa (mesmo membro)."""

    def _attach(self, user, *, method='POST', data=None, path='/', igreja_ativa=None, contexto=None, igrejas=None):
        req = getattr(RequestFactory(), method.lower())(path, data=data or {})
        req.user = user
        mw = SessionMiddleware(lambda r: None)
        mw.process_request(req)
        req.session.save()
        setattr(req, '_messages', FallbackStorage(req))
        if igreja_ativa is not None:
            req.session['igreja_ativa_id'] = igreja_ativa.pk
            req.igreja_ativa = igreja_ativa
        if contexto:
            req.session['contexto_atuacao'] = contexto
        req.session.save()
        if igrejas is not None:
            req.igrejas_permitidas = igrejas
        return req

    def _ensure_groups(self):
        g_local, _ = Group.objects.get_or_create(name=PASTOR_LOCAL)
        g_sec, _ = Group.objects.get_or_create(name='Secretario')
        for model in [TransferenciaMembro, Membro, MembroCargo, Cargo]:
            ct = ContentType.objects.get_for_model(model)
            for perm in Permission.objects.filter(content_type=ct):
                g_local.permissions.add(perm)
                g_sec.permissions.add(perm)
        return g_local, g_sec

    def _build(self, suffix):
        g_local, g_sec = self._ensure_groups()
        User = get_user_model()
        admin = User.objects.create_user(username=f'admin_{suffix}', password='x')
        ministerio = Ministerio.objects.create(
            nome_fantasia=f'Min {suffix}', razao_social=f'Min {suffix} LTDA',
            administrador_principal=admin, ativo=True,
        )
        origem = Igreja.objects.create(nome_igreja=f'Origem {suffix}', ministerio=ministerio)
        destino = Igreja.objects.create(nome_igreja=f'Destino {suffix}', ministerio=ministerio)
        perfil = PerfilUsuario.objects.create(user=admin, ministerio=ministerio)
        perfil.igrejas_permitidas.set([origem, destino])
        admin.groups.add(g_local, g_sec)

        tipo, _ = TipoPessoa.objects.get_or_create(nome='Membro')
        status, _ = StatusPessoa.objects.get_or_create(nome='Ativo')
        membro = Membro.objects.create(nome=f'Membro {suffix}', igreja=origem, tipo_pessoa=tipo, status_pessoa=status)
        cargo = Cargo.objects.create(nome=f'Cargo {suffix}')
        plano = Plano.objects.create(
            nome=f'plano-{suffix}', codigo_plano=f'rc04e1_{suffix}', preco_mensal=Decimal('10.00'),
            preco_anual=Decimal('0.00'), ativo=True, limite_membros=20, limite_igrejas=5,
            permite_modulo_secretaria=True, permite_modulo_agenda=False, permite_modulo_eventos=False,
            permite_modulo_financeiro=False, permite_modulo_escola_biblica=False,
        )
        AssinaturaMinisterio.objects.create(
            ministerio=ministerio, plano=plano, status='ativa', ciclo_pagamento='mensal',
            data_inicio=timezone.now().date() - timedelta(days=1),
            data_fim=timezone.now().date() + timedelta(days=30),
        )
        transf = TransferenciaMembro.objects.create(
            membro=membro, igreja_origem=origem, igreja_destino=destino,
            usuario_solicitante=admin, status=TransferenciaMembro.STATUS_AGUARDANDO,
        )
        return {'op': admin, 'origem': origem, 'destino': destino, 'membro': membro, 'cargo': cargo, 'transf': transf, 'ministerio': ministerio}

    def _wait_observed(self, waiter_pid, timeout=10):
        deadline = timezone.now().timestamp() + timeout
        while timezone.now().timestamp() < deadline:
            with connection.cursor() as cur:
                cur.execute(
                    """
                    SELECT state, wait_event_type, wait_event
                    FROM pg_stat_activity
                    WHERE pid = %s AND datname = current_database()
                    """,
                    [waiter_pid],
                )
                row = cur.fetchone()
            if row and row[0] == 'active' and row[1] == 'Lock':
                return row
            sleep(0.05)
        return None

    def _run_concurrent(self, *, mode):
        ctx = self._build(mode[:10])
        hook = {
            'mode': mode, 'membro_id': ctx['membro'].pk,
            'transfer_locked': Event(), 'occup_locked': Event(),
            'release_transfer': Event(), 'release_occup': Event(),
            'transfer_locked_done': False, 'occup_locked_done': False,
            'errors': {}, 'pids': {}, 'wait_observed': None,
        }
        orig_get = QuerySet.get
        orig_fetch_all = QuerySet._fetch_all
        real_aprovar = _unwrap(aprovar_transferencia)
        real_gerenciar = _unwrap(gerenciar_ocupantes)

        def tname():
            import threading
            return threading.current_thread().name

        def patched_get(self, *args, **kwargs):
            obj = orig_get(self, *args, **kwargs)
            model = getattr(self, 'model', None)
            if model is Membro and getattr(self, '_for_write', False) and obj.pk == hook['membro_id']:
                if hook['mode'] == 'transfer_first' and tname() == 'T-transfer' and not hook['transfer_locked_done']:
                    hook['transfer_locked_done'] = True
                    hook['transfer_locked'].set()
                    hook['release_transfer'].wait(timeout=15)
            return obj

        def patched_fetch_all(self):
            res = orig_fetch_all(self)
            model = getattr(self, 'model', None)
            if model is Membro and getattr(self, '_for_write', False) and hook['membro_id'] in [getattr(x, 'pk', None) for x in (self._result_cache or [])]:
                if hook['mode'] == 'occup_first' and tname() == 'T-occup' and not hook['occup_locked_done']:
                    hook['occup_locked_done'] = True
                    hook['occup_locked'].set()
                    hook['release_occup'].wait(timeout=15)
            return res

        QuerySet.get = patched_get
        QuerySet._fetch_all = patched_fetch_all

        def t_transfer():
            close_old_connections()
            try:
                with connection.cursor() as cur:
                    cur.execute('SELECT pg_backend_pid()'); hook['pids']['transfer'] = cur.fetchone()[0]
                req = self._attach(
                    ctx['op'], path=f"/secretaria/transferencias/{ctx['transf'].pk}/aprovar/",
                    igreja_ativa=ctx['destino'], contexto=f"pastor-local:igreja:{ctx['destino'].pk}",
                    igrejas=Igreja.objects.filter(ministerio=ctx['ministerio']),
                )
                resp = real_aprovar(req, pk=ctx['transf'].pk)
                hook['transfer_status'] = getattr(resp, 'status_code', None)
            except Exception as exc:
                hook['errors']['transfer'] = exc
            finally:
                hook['release_occup'].set(); hook['release_transfer'].set(); close_old_connections()

        def t_occup():
            close_old_connections()
            try:
                with connection.cursor() as cur:
                    cur.execute('SELECT pg_backend_pid()'); hook['pids']['occup'] = cur.fetchone()[0]
                req = self._attach(
                    ctx['op'], data={'ocupantes': str(ctx['membro'].pk)}, path=f"/secretaria/cargos/{ctx['cargo'].pk}/ocupantes/",
                    igreja_ativa=ctx['origem'], contexto=f"pastor-local:igreja:{ctx['origem'].pk}",
                    igrejas=Igreja.objects.filter(ministerio=ctx['ministerio']),
                )
                resp = real_gerenciar(req, cargo_id=ctx['cargo'].pk)
                hook['occup_status'] = getattr(resp, 'status_code', None)
            except Exception as exc:
                hook['errors']['occup'] = exc
            finally:
                hook['release_transfer'].set(); hook['release_occup'].set(); close_old_connections()

        t1 = Thread(target=t_transfer, name='T-transfer')
        t2 = Thread(target=t_occup, name='T-occup')
        try:
            if mode == 'transfer_first':
                t1.start(); assert hook['transfer_locked'].wait(timeout=15)
                t2.start(); sleep(0.5)
                hook['wait_observed'] = self._wait_observed(hook['pids'].get('occup'))
                hook['release_transfer'].set()
            else:
                t2.start(); assert hook['occup_locked'].wait(timeout=15)
                t1.start(); sleep(0.5)
                hook['wait_observed'] = self._wait_observed(hook['pids'].get('transfer'))
                hook['release_occup'].set()
            t1.join(timeout=20); t2.join(timeout=20)
            self.assertFalse(t1.is_alive(), 'thread transfer travou')
            self.assertFalse(t2.is_alive(), 'thread occup travou')
        finally:
            QuerySet.get = orig_get
            QuerySet._fetch_all = orig_fetch_all

        close_old_connections()
        return ctx, hook

    def test_transfer_first_nao_deixa_ocupacao_ativa_incompativel(self):
        ctx, hook = self._run_concurrent(mode='transfer_first')
        self.assertEqual(hook['errors'], {})
        self.assertIsNotNone(hook['wait_observed'], 'espera real por lock nao observada')
        self.assertEqual(hook['wait_observed'][1], 'Lock')
        ctx['transf'].refresh_from_db(); ctx['membro'].refresh_from_db()
        self.assertEqual(ctx['transf'].status, TransferenciaMembro.STATUS_APROVADA)
        self.assertEqual(ctx['membro'].igreja_id, ctx['destino'].pk)
        self.assertFalse(
            MembroCargo.objects.filter(membro=ctx['membro'], data_fim__isnull=True).exists(),
            'nao pode existir ocupacao ativa apos transferencia aprovada em corrida',
        )

    def test_occup_first_bloqueia_transferencia(self):
        ctx, hook = self._run_concurrent(mode='occup_first')
        self.assertEqual(hook['errors'], {})
        self.assertIsNotNone(hook['wait_observed'], 'espera real por lock nao observada')
        self.assertEqual(hook['wait_observed'][1], 'Lock')
        ctx['transf'].refresh_from_db(); ctx['membro'].refresh_from_db()
        self.assertEqual(ctx['transf'].status, TransferenciaMembro.STATUS_AGUARDANDO)
        self.assertEqual(ctx['membro'].igreja_id, ctx['origem'].pk)
        self.assertTrue(
            MembroCargo.objects.filter(membro=ctx['membro'], cargo=ctx['cargo'], data_fim__isnull=True).exists(),
            'ocupacao legitima deve permanecer ativa',
        )
