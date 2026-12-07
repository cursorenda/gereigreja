"""P3.15D.8G: preparação HTTP offline; nunca executar esta fixture no PG preservado."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.db import connection
from django.test import Client, SimpleTestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from contas.constants import ADMIN_MINISTERIO
from configuracao.models import (
    AlteracaoAssinaturaPaga, AssinaturaMinisterio, EventoFunil,
    EventoStripeProcessado, HistoricoAssinatura, Ministerio, PerfilUsuario, Plano,
)
from configuracao.models_onboarding import OnboardingStatus
from core.probe_fixture_homologacao import capturar_fixture, EscritasTecnicasProbe
from secretaria.models import Pessoa, StatusPessoa, TipoPessoa


class CredencialC3Tests(SimpleTestCase):
    def test_correspondencia_sem_setter_ou_save(self):
        from core.probe_assinatura_existente import conferir_credencial
        from django.contrib.auth.hashers import check_password
        user = User(username='descartavel')
        user.set_password('Descartavel!SomenteTeste83')
        original = user.password
        with patch.object(user, 'save', side_effect=AssertionError('escrita proibida')), \
                patch.object(user, 'check_password', side_effect=AssertionError('metodo persistente proibido')), \
                patch('django.contrib.auth.hashers.check_password', wraps=check_password) as check:
            conferir_credencial(user, 'Descartavel!SomenteTeste83')
        check.assert_called_once_with('Descartavel!SomenteTeste83', original)
        self.assertEqual(user.password, original)

    def test_divergencia_recusa_antes_de_qualquer_http(self):
        from core.probe_assinatura_existente import executar_http
        from core.stripe_homologacao import HomologacaoRecusada
        user = User(username='descartavel')
        user.set_password('Descartavel!SomenteTeste83')
        with patch('django.test.Client') as client, patch.object(user, 'save') as save:
            with self.assertRaises(HomologacaoRecusada):
                executar_http(user, None, None, 'Divergente!83')
        client.assert_not_called()
        save.assert_not_called()

    def test_hash_que_exige_upgrade_recusado_sem_escrita(self):
        from django.contrib.auth.hashers import PBKDF2PasswordHasher
        from django.test import override_settings
        from core.probe_assinatura_existente import conferir_credencial
        from core.stripe_homologacao import HomologacaoRecusada
        user = User(username='descartavel')
        user.password = PBKDF2PasswordHasher().encode('Descartavel!83', 'sal-ficticio', iterations=1)
        with override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.PBKDF2PasswordHasher']), \
                patch.object(user, 'save') as save:
            with self.assertRaises(HomologacaoRecusada):
                conferir_credencial(user, 'Descartavel!83')
        save.assert_not_called()


class RetomadaC3Tests(SimpleTestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        self.temp = tempfile.TemporaryDirectory(prefix='gereigreja-c3-offline-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        # Dados exclusivamente ficticios, fora do repositorio e do cluster.
        (self.root / 'p315d8h-probe.claim').write_text('claim ficticia', encoding='utf-8')
        self.token = '0123456789ab'

    def reservar(self, digest=None, token=None):
        import homologar_assinatura_existente as h
        token = token or self.token
        digest = digest or h.resumo_retomada(self.root)
        return h.reservar_retomada(self.root, token, digest, f'AUTORIZO_C3_{h.RUN}_{token}')

    def test_preserva_claim_e_evidencias_e_cria_reserva_exclusiva(self):
        evidence = self.root / 'p315d8h-resultado.json'
        evidence.write_text('{"ficticio":true}', encoding='utf-8')
        before = {p.name: p.read_bytes() for p in self.root.iterdir()}
        result = self.reservar()
        self.assertTrue(result['claim'].is_file())
        for name, content in before.items():
            self.assertEqual((self.root / name).read_bytes(), content)

    def test_duplicacao_recusada_inclusive_com_outro_token(self):
        self.reservar()
        for token in (self.token, 'fedcba987654'):
            with self.assertRaises(ValueError):
                self.reservar(token=token)

    def test_digest_divergente_recusado_sem_reserva(self):
        with self.assertRaises(ValueError):
            self.reservar(digest='0' * 64)
        self.assertFalse((self.root / 'c3-execucao.claim').exists())

    def test_evidencia_alterada_apos_aprovacao_recusada(self):
        import homologar_assinatura_existente as h
        digest = h.resumo_retomada(self.root)
        (self.root / 'p315d8q-diagnostico-login.json').write_text('{}', encoding='utf-8')
        with self.assertRaises(ValueError):
            self.reservar(digest=digest)

    def test_autorizacao_antiga_nao_habilita_retomada(self):
        import homologar_assinatura_existente as h
        with self.assertRaises(ValueError):
            h.reservar_retomada(self.root, self.token, h.resumo_retomada(self.root), h.AUTORIZACAO)

    def test_saida_preexistente_nao_e_sobrescrita(self):
        output = self.root / f'c3-{self.token}-resultado.json'
        output.write_text('preservar', encoding='utf-8')
        with self.assertRaises(ValueError):
            self.reservar()
        self.assertEqual(output.read_text(encoding='utf-8'), 'preservar')

    def test_sem_antecedente_recusa_retomada(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory(prefix='gereigreja-c3-vazio-') as other:
            import homologar_assinatura_existente as h
            with self.assertRaises(ValueError):
                h.resumo_retomada(Path(other))

    def test_evidencia_c3_orfa_de_outro_token_bloqueia(self):
        (self.root / 'c3-fedcba987654-resultado.json').write_text('{}', encoding='utf-8')
        with self.assertRaises(ValueError):
            self.reservar()

    def test_disputa_por_reserva_permite_somente_uma_execucao(self):
        import homologar_assinatura_existente as h
        from concurrent.futures import ThreadPoolExecutor
        digest = h.resumo_retomada(self.root)
        def attempt(_):
            try:
                self.reservar(digest=digest)
                return True
            except ValueError:
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(attempt, range(2))), 1)


class ProbeAssinaturaExistenteTests(TransactionTestCase):
    def setUp(self):
        # Defesa adicional: esta classe cria dados e não é o probe do banco preservado.
        self.assertEqual(settings.SETTINGS_MODULE, 'core.settings_test')
        self.assertEqual(connection.vendor, 'sqlite')
        self.assertIn('memory', connection.settings_dict['NAME'])
        self.network = self.enterContext(patch('requests.sessions.Session.request',
            side_effect=AssertionError('HTTP externo proibido')))
        self.addCleanup(self.network.assert_not_called)
        self.sdk = {name: self.enterContext(patch(name,
            side_effect=AssertionError('Operação Stripe proibida no probe'))) for name in (
                'stripe.Customer.create', 'stripe.Customer.retrieve',
                'stripe.Subscription.create', 'stripe.Subscription.modify', 'stripe.Subscription.list',
                'stripe.checkout.Session.create', 'stripe.checkout.Session.retrieve',
            )}
        self.user = User.objects.create_user(username='probe-existente', password='Ficticia!83SenhaTeste')
        self.user.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        self.ministerio = Ministerio.objects.create(nome_fantasia='Probe offline', ativo=True,
            administrador_principal=self.user, stripe_customer_id='cus_probe_offline')
        PerfilUsuario.objects.create(user=self.user, ministerio=self.ministerio)
        self.igreja = self.ministerio.igrejas.get()
        self.plano = Plano.objects.create(codigo_plano='probe_offline', nome='crescimento',
            preco_mensal=10, preco_anual=100, limite_membros=2, limite_igrejas=1,
            stripe_price_id_mensal='price_probe_offline',
            liberado_publicamente=True, contratacao_publica_liberada=True,
            permite_modulo_secretaria=True, permite_modulo_financeiro=False,
            permite_modulo_agenda=False, permite_modulo_eventos=False,
            permite_modulo_escola_biblica=False, permite_modulo_comunicacao=False,
            permite_suporte_tickets=False, suporte_prioritario=False)
        now = timezone.now()
        self.assinatura = AssinaturaMinisterio.objects.create(ministerio=self.ministerio,
            plano=self.plano, status='ativa', ciclo_pagamento='mensal',
            data_inicio=now - timedelta(days=1), data_fim=now + timedelta(days=29),
            id_transacao_gateway='sub_probe_offline')
        self.alteracao = AlteracaoAssinaturaPaga.objects.create(
            ministerio=self.ministerio, plano_solicitado=self.plano,
            stripe_checkout_id='cs_probe_offline', stripe_customer_id='cus_probe_offline',
            stripe_subscription_id='sub_probe_offline', stripe_invoice_id='in_probe_offline',
            valor_minor=1000, moeda='brl', ciclo_pagamento='mensal',
            periodo_inicio=self.assinatura.data_inicio, periodo_fim=self.assinatura.data_fim,
            estado_pagamento='confirmado', estado_ativacao='ativada',
            estado_sincronizacao='confirmada', estado_regularizacao='compativel')
        HistoricoAssinatura.objects.create(ministerio=self.ministerio, plano=self.plano,
            tipo='mensalidade', status='paga', valor=10, alteracao_paga=self.alteracao,
            stripe_invoice_id='in_probe_offline', data_inicio=self.assinatura.data_inicio,
            data_fim=self.assinatura.data_fim)
        EventoStripeProcessado.objects.create(ministerio=self.ministerio,
            evento_id='evt_probe_offline', tipo='invoice.paid', objeto_id='in_probe_offline')
        Pessoa.objects.create(nome='Pessoa sintética', igreja=self.igreja,
            status_pessoa=StatusPessoa.objects.create(nome='Ativo'),
            tipo_pessoa=TipoPessoa.objects.create(nome='Congregado'))
        OnboardingStatus.objects.create(usuario=self.user, etapa_atual=1)
        EventoFunil.objects.create(ministerio=self.ministerio, tipo='primeiro_login',
            extra={'user_id': self.user.pk, 'origem': 'auth_login'})
        self.invoice_calls = []
        def replay(**kwargs):
            self.assertEqual(kwargs, {'customer': 'cus_probe_offline', 'limit': 10})
            self.invoice_calls.append('replay_offline')
            # Envelope fictício no formato Basil; não é nova consulta remota.
            return SimpleNamespace(data=[{'id': 'in_probe_offline', 'object': 'invoice',
                'customer': 'cus_probe_offline', 'livemode': False, 'status': 'paid',
                'amount_paid': 1000, 'amount_due': 1000, 'currency': 'brl'}])
        self.enterContext(patch('stripe.Invoice.list', side_effect=replay))
        self.client = Client(enforce_csrf_checks=True)
        self.billing = reverse('configuracao:gerenciar_assinatura')

    def snapshot(self):
        snapshot = capturar_fixture(self.user, self.ministerio)
        # Ampliar os campos comerciais: não depender só do helper do probe antigo.
        for name, model in (('assinaturas_completas', AssinaturaMinisterio),
                            ('alteracoes_completas', AlteracaoAssinaturaPaga),
                            ('historicos_completos', HistoricoAssinatura),
                            ('recibos_stripe', EventoStripeProcessado)):
            snapshot['negocio'][name] = list(model.objects.filter(ministerio=self.ministerio).order_by('pk').values())
        return snapshot

    def csrf(self):
        return self.client.cookies['csrftoken'].value

    def login_real(self):
        self.assertFalse(connection.in_atomic_block)
        url = reverse('login')
        self.assertEqual(self.client.get(url).status_code, 200)
        result = self.client.post(url, {'username': self.user.username,
            'password': 'Ficticia!83SenhaTeste', 'csrfmiddlewaretoken': self.csrf()})
        self.assertEqual(result.status_code, 302)
        self.assertEqual(self.client.session['_auth_user_id'], str(self.user.pk))
        result = self.client.post(reverse('contas:contexto_atuacao'), {
            'chave': f'admin-ministerio:ministerio:{self.ministerio.pk}',
            'csrfmiddlewaretoken': self.csrf()})
        self.assertEqual(result.status_code, 302)

    def test_login_html_e_onboarding_sem_mutacao_comercial(self):
        before = self.snapshot()
        guard = EscritasTecnicasProbe(self.user.pk, self.ministerio.pk, before)
        with connection.execute_wrapper(guard):
            self.login_real()
            response = self.client.get(self.billing)
            secretaria = self.client.get(reverse('secretaria:dashboard'))
            agenda = self.client.get('/agenda/')
        after = self.snapshot()
        self.assertEqual(response.status_code, 200)
        for text in ('Crescimento', 'Ativa', 'R$ 10,00', '/mês', 'Paga', '1/2', '1/1'):
            self.assertContains(response, text)
        self.assertNotContains(response, 'name="plano_id"')
        self.assertNotContains(response, 'Regularizar pessoas ativas')
        self.assertNotRegex(response.content.decode(), r'>\s*None\s*<')
        self.assertEqual(secretaria.status_code, 200)
        self.assertEqual(agenda.status_code, 403)
        self.assertEqual(before['negocio'], after['negocio'])
        self.assertEqual(before['tecnicas']['onboarding'], after['tecnicas']['onboarding'])
        self.assertEqual(before['tecnicas']['primeiro_login'], after['tecnicas']['primeiro_login'])
        self.assertTrue(self.invoice_calls)
        self.assertFalse(guard.recusas)
        for spy in self.sdk.values():
            spy.assert_not_called()

    def test_auxiliar_final_com_login_csrf_e_whitelist_restrita(self):
        from core.probe_assinatura_existente import executar_http
        result = executar_http(self.user, self.ministerio, self.plano, 'Ficticia!83SenhaTeste')
        self.assertTrue(result['negocio_preservado'])
        self.assertTrue(result['onboarding_preservado'])
        self.assertTrue(result['recompra_recusada_no_backend'])
        self.assertEqual(result['negocio_antes_sha256'], result['negocio_depois_sha256'])
        self.assertEqual(result['modulos'], {'secretaria': True, 'agenda': False,
            'eventos': False, 'financeiro': False, 'escola_biblica': False, 'comunicacao': False})
        self.assertEqual(len(result['http']), 8)
        self.assertEqual(self.invoice_calls, ['replay_offline'])
        for spy in self.sdk.values():
            spy.assert_not_called()

    def test_auxiliar_final_recusa_atomic_sem_fazer_http(self):
        from core.probe_assinatura_existente import executar_http
        from core.stripe_homologacao import HomologacaoRecusada
        from django.db import transaction
        with transaction.atomic(), self.assertRaises(HomologacaoRecusada):
            executar_http(self.user, self.ministerio, self.plano, 'Ficticia!83SenhaTeste')
        self.assertFalse(self.invoice_calls)

    def test_auxiliar_final_detecta_alteracao_de_snapshot(self):
        from copy import deepcopy
        from core.probe_assinatura_existente import comparar_assinatura, capturar_assinatura, GuardaAssinaturaExistente
        from core.stripe_homologacao import HomologacaoRecusada
        before = capturar_assinatura(self.user, self.ministerio)
        for section, key in (('negocio', 'assinaturas_completas'), ('tecnicas', 'onboarding')):
            after = deepcopy(before)
            after[section][key] = []
            with self.subTest(section=section), self.assertRaises(HomologacaoRecusada):
                comparar_assinatura(before, after, GuardaAssinaturaExistente(self.user.pk, self.ministerio.pk, before))

    def test_post_segunda_contratacao_chega_ao_backend_e_nao_ao_stripe(self):
        self.login_real()
        before = self.snapshot()
        guard = EscritasTecnicasProbe(self.user.pk, self.ministerio.pk, before)
        from configuracao.services_contratacao_stripe import _validar_local
        with connection.execute_wrapper(guard), patch(
                'configuracao.services_contratacao_stripe._validar_local', wraps=_validar_local) as validation:
            response = self.client.post(self.billing, {'plano_id': self.plano.pk,
                'ciclo_pagamento': 'mensal', 'csrfmiddlewaretoken': self.csrf()})
        self.assertEqual(response.status_code, 302)
        validation.assert_called_once()
        self.assertEqual(before['negocio'], self.snapshot()['negocio'])
        self.assertFalse(guard.recusas)
        self.assertFalse(self.invoice_calls)
        for spy in self.sdk.values():
            spy.assert_not_called()

    def test_post_sem_csrf_nao_serve_como_prova_de_bloqueio_comercial(self):
        self.login_real()
        from configuracao.services_contratacao_stripe import _validar_local
        with patch('configuracao.services_contratacao_stripe._validar_local', wraps=_validar_local) as validation:
            result = self.client.post(self.billing, {'plano_id': self.plano.pk, 'ciclo_pagamento': 'mensal'})
        self.assertEqual(result.status_code, 403)
        validation.assert_not_called()

    def test_senha_incorreta_nao_usa_force_login_ou_contexto_fabricado(self):
        url = reverse('login')
        self.client.get(url)
        result = self.client.post(url, {'username': self.user.username,
            'password': 'FicticiaIncorreta', 'csrfmiddlewaretoken': self.csrf()})
        self.assertEqual(result.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertFalse(self.invoice_calls)


class GuardaAssinaturaExistenteTests(TransactionTestCase):
    """Contraprovas da whitelist exclusiva, sem executar o SQL simulado."""
    def guard(self):
        from core.probe_assinatura_existente import GuardaAssinaturaExistente
        return GuardaAssinaturaExistente(1, 1, {'tecnicas': {'auditorias_login': []}})

    def test_onboarding_insert_proibido_mesmo_para_usuario_autorizado(self):
        from core.stripe_homologacao import HomologacaoRecusada
        guard = self.guard()
        execute = Mock()
        with guard.etapa('/configuracao/assinatura/', 'GET'), self.assertRaises(HomologacaoRecusada):
            guard(execute, 'INSERT INTO "configuracao_onboardingstatus" ("usuario_id") VALUES (%s)',
                  (1,), False, {})
        execute.assert_not_called()

    def test_escrita_comercial_e_usuario_diferente_sao_negados(self):
        from core.stripe_homologacao import HomologacaoRecusada
        for sql, params in (
            ('UPDATE "configuracao_assinaturaministerio" SET "status" = %s WHERE "id" = %s', ('ativa', 1)),
            ('UPDATE "auth_user" SET "last_login" = %s WHERE "id" = %s', (timezone.now(), 2)),
            ('SELECT nextval(%s)', ('sequencia_ficticia',)),
            ('DROP TABLE "django_session"', ()),
        ):
            guard, execute = self.guard(), Mock()
            with self.subTest(sql=sql), guard.etapa('/accounts/login/', 'POST'), self.assertRaises(HomologacaoRecusada):
                guard(execute, sql, params, False, {})
            execute.assert_not_called()


    def test_primeiro_login_insert_proibido_mesmo_no_login(self):
        from core.stripe_homologacao import HomologacaoRecusada
        guard = self.guard()
        execute = Mock()
        with guard.etapa('/accounts/login/', 'POST'), self.assertRaises(HomologacaoRecusada):
            guard(execute, 'INSERT INTO "configuracao_eventofunil" ("tipo", "ministerio_id", "extra") VALUES (%s, %s, %s)',
                  ('primeiro_login', 1, '{"user_id": 1, "origem": "auth_login"}'), False, {})
        execute.assert_not_called()

    def test_delete_nem_de_sessao_nova_e_permitido(self):
        from core.stripe_homologacao import HomologacaoRecusada
        guard = self.guard()
        guard.sessoes_novas.add('chave-ficticia')
        execute = Mock()
        with guard.etapa('/accounts/login/', 'POST'), self.assertRaises(HomologacaoRecusada):
            guard(execute, 'DELETE FROM "django_session" WHERE "session_key" = %s',
                  ('chave-ficticia',), False, {})
        execute.assert_not_called()

    def test_escrita_tecnica_sem_etapa_e_negada(self):
        from core.stripe_homologacao import HomologacaoRecusada
        guard = self.guard()
        execute = Mock()
        with self.assertRaises(HomologacaoRecusada):
            guard(execute, 'UPDATE "auth_user" SET "last_login" = %s WHERE "auth_user"."id" = %s',
                  (timezone.now(), 1), False, {})
        execute.assert_not_called()


class LancadorAssinaturaExistenteTests(SimpleTestCase):
    def test_ambiente_filho_omite_settings_sem_alterar_pai(self):
        from homologar_assinatura_existente import ambiente_filho, validar_ambiente
        parent = {'DJANGO_SETTINGS_MODULE': 'core.settings', 'SystemRoot': 'C:\\Windows',
                  'TEMP': 'temporario-ficticio', 'OUTRA_VARIAVEL': 'nao-herdar'}
        child = ambiente_filho(parent)
        self.assertEqual(parent['DJANGO_SETTINGS_MODULE'], 'core.settings')
        self.assertNotIn('DJANGO_SETTINGS_MODULE', child)
        self.assertNotIn('OUTRA_VARIAVEL', child)
        self.assertEqual(child['SystemRoot'], 'C:\\Windows')
        self.assertEqual(child['LC_ALL'], 'C')
        validar_ambiente(child)

    def test_ambiente_filho_nao_silencia_overrides_remotos(self):
        from homologar_assinatura_existente import ambiente_filho
        for key in ('DATABASE_URL', 'PGHOST', 'PGSERVICE', 'STRIPE_SECRET_KEY', 'HTTPS_PROXY'):
            with self.subTest(key=key), self.assertRaises(ValueError):
                ambiente_filho({'DJANGO_SETTINGS_MODULE': 'core.settings', key: 'ficticio'})

    def test_filho_real_sem_django_precoce_e_sem_settings_herdados(self):
        import os
        import subprocess
        import sys
        from homologar_assinatura_existente import ambiente_filho
        # Código estritamente offline: não importa settings nem abre banco/rede.
        code = (
            'import sys,os; '
            'from core.postgresql_homologacao import impedir_arquivo_env; impedir_arquivo_env(); '
            'import homologar_assinatura_existente as p; p.validar_ambiente(os.environ); '
            'assert "django" not in sys.modules; '
            'assert "DJANGO_SETTINGS_MODULE" not in os.environ; '
            'assert os.environ["LC_ALL"]=="C"; '
            'assert p.main([])==2; print("FILHO_OFFLINE_OK")'
        )
        # settings_local injeta variáveis Stripe vazias no runner; não são a
        # pré-condição deste teste. Outros testes exigem sua recusa explícita.
        parent = {key: os.environ[key] for key in ('SystemRoot', 'WINDIR', 'PATH', 'TEMP', 'TMP') if key in os.environ}
        parent['DJANGO_SETTINGS_MODULE'] = 'core.settings'
        result = subprocess.run([sys.executable, '-c', code], env=ambiente_filho(parent),
            capture_output=True, text=True, timeout=15, check=True)
        self.assertIn('FILHO_OFFLINE_OK', result.stdout)

    def test_nao_aceita_seletor_de_settings_produtivos(self):
        import homologar_assinatura_existente as p
        with patch.object(p, 'identidade_offline') as identity:
            self.assertEqual(p.main(['--executar', p.AUTORIZACAO, '--settings', 'core.settings']), 2)
        identity.assert_not_called()

    def evidencia_ficticia(self):
        import homologar_assinatura_existente as p
        invoice = {'id': p.INVOICE, 'customer': p.CUSTOMER, 'subscription': p.SUB,
            'livemode': False, 'status': 'paid', 'currency': 'brl', 'amount_paid': 1000,
            'amount_due': 1000, 'lines_has_more': False,
            'lines': [{'price_id': p.PRICE, 'product_id': p.PRODUCT, 'quantity': 1,
                'period_start': {'timestamp': p.INICIO}, 'period_end': {'timestamp': p.FIM}}],
            'payments': [{'payment_intent': {'id': p.PI, 'status': 'succeeded',
                'livemode': False, 'customer': p.CUSTOMER, 'amount_received': 1000}}]}
        subscription = {'id': p.SUB, 'customer': p.CUSTOMER, 'livemode': False,
            'status': 'active', 'latest_invoice': p.INVOICE}
        return {'run_id': p.RUN, 'conta_confirmada': p.CONTA, 'api_efetiva': p.API,
            'api_solicitada': p.API, 'customer': {'id': p.CUSTOMER, 'livemode': False},
            'invoice_autorizada': invoice, 'subscription_autorizada': subscription,
            'invoices': [invoice], 'subscriptions': [subscription],
            'price': {'id': p.PRICE, 'product': p.PRODUCT, 'unit_amount': 1000,
                'currency': 'brl', 'recurring': {'interval': 'month'}, 'run_id': p.RUN, 'livemode': False},
            'product': {'id': p.PRODUCT, 'livemode': False, 'run_id': p.RUN}}, {
                'resultado': 'aprovada_no_escopo_do_customer', 'total_verificacoes': 21,
                'verificacoes_aprovadas': 21, 'verificacoes': {'ficticia': True}}

    def test_replay_valida_identidade_modo_periodo_valor_e_correlacao(self):
        from copy import deepcopy
        from homologar_assinatura_existente import validar_evidencia, INVOICE
        evidence, reconciliation = self.evidencia_ficticia()
        self.assertEqual(validar_evidencia(evidence, reconciliation)['id'], INVOICE)
        for key, value in (('livemode', True), ('customer', 'cus_outro'), ('amount_paid', 2000), ('status', 'open')):
            wrong = deepcopy(evidence)
            wrong['invoice_autorizada'][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                validar_evidencia(wrong, reconciliation)
        wrong = deepcopy(evidence)
        wrong['invoice_autorizada']['lines'][0]['period_end']['timestamp'] = 0
        with self.assertRaises(ValueError):
            validar_evidencia(wrong, reconciliation)
        for key in ('api_efetiva', 'conta_confirmada', 'run_id'):
            with self.subTest(key=key), self.assertRaises(ValueError):
                validar_evidencia({**evidence, key: 'outro'}, reconciliation)

    def test_identidade_offline_divergente_recusada_sem_banco(self):
        from homologar_assinatura_existente import identidade_offline
        with patch('pathlib.Path.exists', return_value=True), patch('pathlib.Path.is_symlink', return_value=False), \
                patch('pathlib.Path.is_junction', return_value=False), \
                patch('subprocess.check_output', side_effect=['pg_controldata (PostgreSQL) 17.6', 'Database system identifier: 9999999999999']):
            with self.assertRaises(ValueError):
                identidade_offline()

    def test_sdk_bloqueado_e_replay_identificado_sem_http(self):
        from contextlib import ExitStack
        from homologar_assinatura_existente import bloquear_rede_e_stripe, CUSTOMER, INVOICE
        import stripe
        with ExitStack() as stack:
            recusas, replays = bloquear_rede_e_stripe(stack, {'id': INVOICE, 'status': 'paid'})
            self.assertEqual(stripe.Invoice.list(customer=CUSTOMER, limit=10).data[0]['id'], INVOICE)
            self.assertEqual(replays, ['P3.15D.8E_REPLAY_LOCAL_SEM_CONSULTA_ATUAL'])
            for operation in (lambda: stripe.Customer.create(), lambda: stripe.checkout.Session.create(),
                              lambda: stripe.Subscription.create(),
                              lambda: stripe.Invoice.list(customer='cus_outro', limit=10)):
                with self.assertRaises(RuntimeError):
                    operation()
            self.assertEqual(len(recusas), 4)

    def test_fechado_por_padrao_sem_settings_banco_ou_prompt(self):
        import homologar_assinatura_existente as launcher
        with patch.object(launcher, 'identidade_offline') as identity, patch('getpass.getpass') as senha:
            self.assertEqual(launcher.main([]), 2)
        identity.assert_not_called()
        senha.assert_not_called()

    def test_variaveis_herdadas_inseguras_recusadas(self):
        from homologar_assinatura_existente import validar_ambiente
        for name in ('DJANGO_SETTINGS_MODULE', 'PGHOST', 'DATABASE_URL', 'STRIPE_SECRET_KEY', 'https_proxy', 'PYTHONPATH'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                validar_ambiente({name: 'valor-ficticio'})
        validar_ambiente({'PATH': 'nao-executado'})

    def test_driver_c_so_aceita_banco_exato_sem_dsn(self):
        from homologar_assinatura_existente import validar_conexao, DB
        from core.postgresql_homologacao import banco_descartavel
        from pathlib import Path
        alvo = {'admin': DB.replace('_test', '_admin'), 'test': DB, 'run': 'a63388b04844', 'passfile': Path('ficticio')}
        database = banco_descartavel(alvo)
        params = dict(database['OPTIONS'], dbname=DB, host='127.0.0.1', port='55439', user='p313_test')
        validar_conexao((), params, alvo)
        for args, changes in ((('dsn-ficticio',), {}), ((), {'dbname': alvo['admin']}),
                              ((), {'host': 'remoto.invalid'}), ((), {'password': 'ficticia'})):
            with self.subTest(changes=tuple(changes)), self.assertRaises(ValueError):
                validar_conexao(args, {**params, **changes}, alvo)
