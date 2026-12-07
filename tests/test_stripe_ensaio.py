"""P3.15D.1: correlação do ensaio via HTTP assinado e banco em memória."""
from copy import deepcopy
from datetime import timedelta
import hashlib
import hmac
import json
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import urlencode

from django.test import TestCase, RequestFactory
from django.utils import timezone

from configuracao.models import AlteracaoAssinaturaPaga, AssinaturaMinisterio, HistoricoAssinatura, EventoStripeProcessado
from tests import test_contratacao_stripe as contratos


class VinculacaoC4ContractTests(TestCase):
    def test_operacao_exige_alvo_exato_antes_de_consultar(self):
        from core.stripe_ensaio import EscopoEnsaio
        from core.stripe_homologacao import HomologacaoRecusada
        escopo = EscopoEnsaio('b123456789ab', 'acct_1RgbCBAnZfni1bcX', 1, 2,
                             'price_1UhxGQAnZfni1bcXJM9d92jm', recorrente=True)
        consultar = Mock()
        with self.assertRaises(HomologacaoRecusada):
            escopo.vincular_recorrencia(consultar)
        consultar.assert_not_called()


class VinculacaoC4Tests(TestCase):
    def setUp(self):
        from django.contrib.auth.models import User
        from configuracao.models import Ministerio, Plano
        from core.stripe_ensaio import EscopoEnsaio, catalogo_sintetico
        self.enterContext(patch('socket.socket.connect', side_effect=AssertionError('Rede proibida')))
        self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('HTTP proibido')))
        # TestCase abre transação externa; a consulta abaixo é apenas mockada.
        self.enterContext(patch('configuracao.services_contratacao_stripe.exigir_http_sem_transacao'))
        self.escopo = EscopoEnsaio('2b6ec7637706', 'acct_1RgbCBAnZfni1bcX', 1, 2,
                                  'price_1UhxGQAnZfni1bcXJM9d92jm', recorrente=True)
        self.ministerio = Ministerio.objects.create(pk=1,
            nome_fantasia='P315D 2b6ec7637706 — Renovação C4', ativo=True,
            administrador_principal=User.objects.create_user(username='c4_sintetico'))
        self.plano = Plano.objects.create(pk=2, **catalogo_sintetico(self.escopo.run_id, self.escopo.price_id))
        self.intent = AlteracaoAssinaturaPaga.objects.create(pk=1, ministerio=self.ministerio,
            plano_solicitado=self.plano, ciclo_pagamento='mensal', requisicao_checkout={
                'price': self.escopo.price_id, 'ensaio': self.escopo._marca(1),
                'session_params': {'preservar': 'original'}})
        self.customer = 'cus_VkGyNAXZ9fw4pK'
        self.sid = 'sub_1UimuRAnZfni1bcXifrLMMOV'
        self.iid = 'in_1UimuRAnZfni1bcX1T3CJmuv'
        clock = 'clock_1UimHiAnZfni1bcXmztXx58D'
        md = dict(run_id=self.escopo.run_id, ministerio_id='1', plano_id='2', alteracao_paga_id='1', ciclo_pagamento='mensal')
        self.customer_obj = dict(id=self.customer, object='customer', livemode=False, test_clock=clock,
                                 metadata={'run_id': self.escopo.run_id, 'ministerio_id': '1'})
        self.sub = dict(id=self.sid, object='subscription', livemode=False, test_clock=clock,
            customer=self.customer, metadata=md, status='active', collection_method='charge_automatically',
            cancel_at_period_end=False, latest_invoice=self.iid, billing_cycle_anchor=1793534400,
            items={'has_more': False, 'data': [{'price': self.escopo.price_id, 'quantity': 1,
                'current_period_start': 1793534400, 'current_period_end': 1796126400}]})
        self.invoice = dict(id=self.iid, object='invoice', livemode=False, test_clock=clock,
            customer=self.customer, status='paid', billing_reason='subscription_create', currency='brl',
            amount_paid=1000, amount_due=1000, amount_remaining=0,
            parent={'subscription_details': {'subscription': self.sid, 'metadata': md}},
            lines={'has_more': False, 'data': [{'pricing': {'price_details': {'price': self.escopo.price_id}},
                'quantity': 1, 'amount': 1000, 'currency': 'brl', 'proration': False,
                'metadata': md,
                'period': {'start': 1793534400, 'end': 1796126400}}]})
        self.consulta = Mock(side_effect=lambda url: {
            '/v1/customers/' + self.customer: self.customer_obj,
            '/v1/subscriptions/' + self.sid: self.sub,
            '/v1/invoices/' + self.iid: self.invoice}[url])
        for obj in (self.sub, self.invoice): obj['automatic_tax'] = {'enabled': False}

    def estado(self):
        self.intent.refresh_from_db(); self.ministerio.refresh_from_db()
        return (self.ministerio.stripe_customer_id, dict(self.intent.__dict__),
                HistoricoAssinatura.objects.count(), AssinaturaMinisterio.objects.count())

    def test_vincula_sem_pagamento_historico_direitos_e_preserva_json(self):
        result = self.escopo.vincular_recorrencia(self.consulta)
        self.intent.refresh_from_db(); self.ministerio.refresh_from_db()
        self.assertEqual(result['estado_pagamento'], 'aguardando')
        self.assertEqual(self.ministerio.stripe_customer_id, self.customer)
        self.assertEqual(self.intent.stripe_customer_id, self.customer)
        self.assertEqual(self.intent.stripe_subscription_id, self.sid)
        self.assertEqual(self.intent.stripe_invoice_id, self.iid)
        self.assertEqual(self.intent.requisicao_checkout['session_params'],
                         {'preservar': 'original', 'customer': self.customer})
        self.assertEqual((self.intent.estado_pagamento, self.intent.estado_ativacao,
                          self.intent.estado_sincronizacao), ('aguardando', 'pendente', 'pendente'))
        self.assertIsNone(self.intent.periodo_inicio)
        self.assertIsNone(self.intent.valor_minor)
        self.assertFalse(HistoricoAssinatura.objects.exists())
        self.assertFalse(AssinaturaMinisterio.objects.exists())
        self.assertEqual(self.consulta.call_count, 3)

    def test_lock_postgresql_so_na_intencao_preserva_join_e_ordem_ministerial(self):
        from django.db.models.query import QuerySet
        from django.db.backends.postgresql.base import DatabaseWrapper
        from configuracao.models import Ministerio
        pg = DatabaseWrapper({'ENGINE': 'django.db.backends.postgresql',
            'NAME': 'compilacao_sem_conexao', 'OPTIONS': {}, 'AUTOCOMMIT': True,
            'TIME_ZONE': None}, alias='sql_offline')
        original_get = QuerySet.get
        locks = []
        sqls = []

        def observar_get(queryset, *args, **kwargs):
            if queryset.query.select_for_update:
                locks.append(queryset.model)
                if queryset.model is AlteracaoAssinaturaPaga:
                    query = queryset.filter(*args, **kwargs).query
                    sql, _ = query.get_compiler(connection=pg).as_sql()
                    sqls.append(sql)
                    self.assertEqual(query.select_for_update_of, ('self',))
            return original_get(queryset, *args, **kwargs)

        with patch.object(pg, 'get_autocommit', return_value=False), \
             patch.object(pg, 'ensure_connection', side_effect=AssertionError('PostgreSQL proibido')) as conectar, \
             patch('psycopg2.connect', side_effect=AssertionError('Driver proibido')) as driver, \
             patch.object(QuerySet, 'get', observar_get):
            self.escopo.vincular_recorrencia(self.consulta)
        conectar.assert_not_called()
        driver.assert_not_called()
        self.assertEqual(locks, [Ministerio, AlteracaoAssinaturaPaga])
        self.assertEqual(len(sqls), 1)
        tabela = pg.ops.quote_name(AlteracaoAssinaturaPaga._meta.db_table)
        self.assertIn('LEFT OUTER JOIN "configuracao_plano"', sqls[0])
        self.assertTrue(sqls[0].endswith('FOR UPDATE OF ' + tabela), sqls[0])
        self.assertNotIn('"configuracao_plano"', sqls[0].split('FOR UPDATE OF ')[1])
        self.intent.refresh_from_db()
        self.assertEqual(self.intent.estado_pagamento, 'aguardando')
        self.assertFalse(HistoricoAssinatura.objects.exists())
        self.assertFalse(AssinaturaMinisterio.objects.exists())

    def test_falha_no_save_reverte_customer_e_intencao(self):
        antes = self.estado()
        with patch.object(AlteracaoAssinaturaPaga, 'save', side_effect=RuntimeError('Falha sintética')):
            with self.assertRaises(RuntimeError):
                self.escopo.vincular_recorrencia(self.consulta)
        self.assertEqual(self.estado(), antes)

    def test_customer_subscription_preexistentes_divergentes_recusados_sem_http(self):
        from core.stripe_homologacao import HomologacaoRecusada
        for field, value in (('stripe_customer_id', 'cus_outra'), ('stripe_subscription_id', 'sub_outra'),
                             ('stripe_invoice_id', 'in_outra')):
            with self.subTest(field=field):
                original = getattr(self.intent, field)
                setattr(self.intent, field, value); self.intent.save(update_fields=[field])
                antes = self.estado(); self.consulta.reset_mock()
                with self.assertRaises(HomologacaoRecusada): self.escopo.vincular_recorrencia(self.consulta)
                self.consulta.assert_not_called()
                self.assertEqual(self.estado(), antes)
                setattr(self.intent, field, original); self.intent.save(update_fields=[field])

    def test_invoice_price_quantidade_periodo_prorrateio_e_live_recusados(self):
        from core.stripe_homologacao import HomologacaoRecusada
        antes = self.estado()
        original = deepcopy(self.invoice)
        for alteracao in ({'amount_paid': 999}, {'livemode': True}, {'customer': 'cus_outra'},
                          {'status': 'open'}, {'test_clock': 'clock_outro'},
                          {'lines': original['lines'] | {'has_more': True}}):
            with self.subTest(alteracao=alteracao):
                self.invoice = deepcopy(original) | alteracao
                with self.assertRaises(HomologacaoRecusada): self.escopo.vincular_recorrencia(self.consulta)
                self.assertEqual(self.estado(), antes)
        for field, value in (('quantity', 2), ('amount', 999), ('currency', 'usd'), ('proration', True),
                             ('period', {'start': 1796126400, 'end': 1798804800}),
                             ('pricing', {'price_details': {'price': 'price_outro'}})):
            with self.subTest(field=field):
                self.invoice = deepcopy(original)
                self.invoice['lines']['data'][0][field] = value
                with self.assertRaises(HomologacaoRecusada): self.escopo.vincular_recorrencia(self.consulta)
                self.assertEqual(self.estado(), antes)

    def test_subscription_customer_metadata_divergentes_recusados(self):
        from core.stripe_homologacao import HomologacaoRecusada
        antes = self.estado(); original = deepcopy(self.sub)
        for values in ({'customer': 'cus_outra'}, {'id': 'sub_outra'}, {'metadata': {}},
                       {'cancel_at_period_end': True}, {'billing_cycle_anchor': 0}):
            self.sub = deepcopy(original) | values
            with self.assertRaises(HomologacaoRecusada): self.escopo.vincular_recorrencia(self.consulta)
            self.assertEqual(self.estado(), antes)

    def test_falha_remota_nao_grava_nada(self):
        antes = self.estado()
        with self.assertRaises(RuntimeError):
            self.escopo.vincular_recorrencia(Mock(side_effect=RuntimeError('Consulta indisponível')))
        self.assertEqual(self.estado(), antes)

    def test_evento_inicial_assinado_duplicado_sem_ativacao_historica(self):
        from dataclasses import replace
        from datetime import datetime, timezone as utc
        self.escopo.vincular_recorrencia(self.consulta)
        self.escopo = replace(self.escopo, invoice_inicial_apenas=True)
        self.enviar = FiltroEnsaioTests.enviar.__get__(self)
        self.evento = FiltroEnsaioTests.evento.__get__(self)
        evento = self.evento(self.invoice, 'invoice.paid', 'evt_inicial_c4_sintetico')
        with patch('configuracao.services_alteracoes_pagas.timezone.now',
                   return_value=datetime(2026, 12, 4, tzinfo=utc.utc)):
            for _ in range(2): self.assertEqual(self.enviar(evento).status_code, 200)
        self.intent.refresh_from_db()
        self.assertEqual(self.intent.estado_pagamento, 'confirmado')
        self.assertNotEqual(self.intent.estado_ativacao, 'ativada')
        self.assertEqual(HistoricoAssinatura.objects.filter(stripe_invoice_id=self.iid, status='paga').count(), 1)
        self.assertFalse(AssinaturaMinisterio.objects.exists())
        self.assertEqual(EventoStripeProcessado.objects.filter(evento_id=evento['id']).count(), 1)

    def test_receptor_inicial_recusa_outros_eventos_antes_do_handler(self):
        from dataclasses import replace
        from core.stripe_homologacao import EventoForaEnsaio
        escopo = replace(self.escopo, invoice_inicial_apenas=True)
        consulta = Mock()
        for tipo, iid in (('invoice.payment_failed', self.iid), ('invoice.paid', 'in_outra'),
                          ('customer.subscription.updated', self.sid)):
            with self.assertRaises(EventoForaEnsaio):
                escopo.validar_evento({'type': tipo, 'data': {'object': {'id': iid}}}, consulta)
        consulta.assert_not_called()


class RecorrenciaEnsaioTests(TestCase):
    def setUp(self):
        from core.stripe_ensaio import EscopoEnsaio, catalogo_sintetico
        self.setUp_original = contratos.ContratacaoStripeTests.setUp.__get__(self)
        self.contratar = contratos.ContratacaoStripeTests.contratar.__get__(self)
        FiltroEnsaioTests.setUp(self)
        self.run = 'b123456789ab'
        self.escopo = EscopoEnsaio(self.run, 'acct_1RgbCBAnZfni1bcX',
            self.ministerio.pk, self.plano.pk, 'price_primeira', recorrente=True)
        for campo, valor in catalogo_sintetico(self.run, 'price_primeira').items():
            setattr(self.plano, campo, valor)
        self.plano.stripe_product_id = 'prod_recorrente'
        self.plano.save()
        self.ministerio.nome_fantasia = 'P315D ' + self.run
        self.ministerio.save(update_fields=['nome_fantasia'])
        self.intent.stripe_subscription_id = self.sub['id']
        self.intent.stripe_invoice_id = 'in_primeira'
        self.intent.requisicao_checkout['ensaio'] = self.escopo._marca(self.intent.pk)
        self.intent.save()
        self.metadata['run_id'] = self.run
        self.sub['test_clock'] = 'clock_recorrente'
        self.sub['metadata'] = self.metadata
        self.invoice = FiltroEnsaioTests.invoice.__get__(self)
        self.enviar = FiltroEnsaioTests.enviar.__get__(self)
        self.evento = FiltroEnsaioTests.evento.__get__(self)
        self.estado = FiltroEnsaioTests.estado.__get__(self)
        self.remotos = {
            '/v1/customers/cus_primeira': dict(id='cus_primeira', object='customer',
                livemode=False, test_clock='clock_recorrente', metadata={'run_id': self.run}),
            '/v1/subscriptions/sub_nova': self.sub,
            '/v1/invoices/in_primeira': self.invoice() | {'status': 'paid'},
        }

    def test_fixture_recorrente_validada_sem_escrita_ou_provisionamento(self):
        antes = self.estado()
        self.escopo.validar_recorrencia()
        consulta = Mock(side_effect=lambda caminho: self.remotos[caminho])
        self.escopo.validar_recorrencia(consulta)
        self.assertEqual(consulta.call_count, 3)
        self.assertEqual(self.estado(), antes)
        self.create.assert_called_once()  # Apenas preparação mockada da fixture.

    def test_recorrente_recusa_escritas_sem_ampliar_transporte(self):
        from core.stripe_homologacao import HomologacaoRecusada
        for caminho in ('/v1/customers', '/v1/checkout/sessions', '/v1/billing_portal/sessions'):
            with self.subTest(caminho=caminho), self.assertRaises(HomologacaoRecusada):
                self.escopo.preparar_envio('post', caminho, {}, {})

    def test_fixture_incompleta_e_ids_c3_recusados_antes_de_http(self):
        from core.stripe_homologacao import HomologacaoRecusada
        from core.stripe_ensaio import EscopoEnsaio
        with self.assertRaises(HomologacaoRecusada):
            EscopoEnsaio('a63388b04844', self.escopo.conta, self.ministerio.pk,
                self.plano.pk, 'price_primeira', recorrente=True)
        for valor in ('', 'sub_1UiAgbAnZfni1bcXtGk6llsx'):
            self.intent.stripe_subscription_id = valor
            self.intent.save(update_fields=['stripe_subscription_id'])
            consulta = Mock()
            with self.assertRaises(HomologacaoRecusada):
                self.escopo.validar_recorrencia(consulta)
            consulta.assert_not_called()

    def test_objetos_remotos_divergentes_recusados_sem_mutacao(self):
        from core.stripe_homologacao import HomologacaoRecusada
        antes = self.estado()
        for caminho, campo, valor in (
                ('/v1/customers/cus_primeira', 'livemode', True),
                ('/v1/customers/cus_primeira', 'test_clock', None),
                ('/v1/subscriptions/sub_nova', 'customer', 'cus_outra'),
                ('/v1/subscriptions/sub_nova', 'metadata', {'run_id': '000000000000'}),
                ('/v1/invoices/in_primeira', 'amount_paid', 999),
                ('/v1/invoices/in_primeira', 'status', 'open')):
            with self.subTest(campo=campo):
                remotos = deepcopy(self.remotos)
                remotos[caminho][campo] = valor
                with self.assertRaises(HomologacaoRecusada):
                    self.escopo.validar_recorrencia(lambda url: remotos[url])
                self.assertEqual(self.estado(), antes)

    def test_invoice_recorrente_assinada_e_reentregue_sem_duplicacao(self):
        self.escopo.validar_recorrencia(lambda url: self.remotos[url])
        self.assertEqual(self.enviar(self.evento(self.invoice(), 'invoice.paid')).status_code, 200)
        self.escopo.validar_recorrencia(lambda url: self.remotos[url])
        invoice = deepcopy(self.invoice())
        invoice['id'] = 'in_renovacao_recorrente'
        periodo = invoice['lines']['data'][0]['period']
        periodo['start'] = periodo['end']
        periodo['end'] += 30 * 86400
        for _ in range(2):
            self.assertEqual(self.enviar(self.evento(invoice, 'invoice.paid', 'evt_renovacao_recorrente')).status_code, 200)
        self.assertEqual(HistoricoAssinatura.objects.filter(stripe_invoice_id=invoice['id']).count(), 1)
        self.assertEqual(AlteracaoAssinaturaPaga.objects.get(stripe_invoice_id=invoice['id']).estado_ativacao, 'pendente')

    def test_evento_recorrente_externo_recusado_antes_do_handler(self):
        antes = self.estado()
        invoice = self.invoice() | {'customer': 'cus_VjduSuvUE2bUt2'}
        self.assertEqual(self.enviar(self.evento(invoice, 'invoice.paid')).status_code, 403)
        self.ultimo_handler.assert_not_called()
        self.assertEqual(self.estado(), antes)

    def test_pagamento_marcado_confirmado_sem_historico_e_recusado(self):
        from core.stripe_homologacao import HomologacaoRecusada
        self.intent.estado_pagamento = 'confirmado'
        self.intent.save(update_fields=['estado_pagamento'])
        antes = self.estado()
        consulta = Mock()
        with self.assertRaises(HomologacaoRecusada):
            self.escopo.validar_recorrencia(consulta)
        consulta.assert_not_called()
        self.assertEqual(self.estado(), antes)

    def test_evento_recorrente_live_versao_conta_e_assinatura_invalidos(self):
        import core.stripe_homologacao as h
        antes = self.estado()
        for alteracao in ({'livemode': True}, {'api_version': 'outra'}, {'account': 'acct_outra'}):
            with self.subTest(alteracao=alteracao):
                self.assertEqual(self.enviar(self.evento(self.invoice(), 'invoice.paid') | alteracao).status_code, 403)
                self.ultimo_handler.assert_not_called()
                self.assertEqual(self.estado(), antes)
        original = h.validar_webhook
        def segredo_errado(corpo, assinatura, config):
            return original(corpo, assinatura, h.ConfiguracaoTeste('sk_test_ficticia', 'whsec_errado', config.conta))
        with patch.object(h, 'validar_webhook', side_effect=segredo_errado):
            self.assertEqual(self.enviar(self.evento(self.invoice(), 'invoice.paid')).status_code, 403)
        self.ultimo_handler.assert_not_called()
        self.assertEqual(self.estado(), antes)

    def test_assinatura_local_divergente_e_checkout_recusados(self):
        from core.stripe_homologacao import HomologacaoRecusada
        AssinaturaMinisterio.objects.create(ministerio=self.ministerio, plano=self.plano,
            status='ativa', data_inicio=timezone.now(), ciclo_pagamento='mensal',
            id_transacao_gateway='sub_outra')
        with self.assertRaises(HomologacaoRecusada):
            self.escopo.validar_recorrencia()
        antes = self.estado()
        self.assertEqual(self.enviar(self.evento()).status_code, 403)
        self.ultimo_handler.assert_not_called()
        self.assertEqual(self.estado(), antes)


class AcessoFixtureProvisionamentoTests(TestCase):
    def setUp(self):
        contratos.ContratacaoStripeTests.setUp(self)
        self.ministerio.stripe_customer_id = None
        self.ministerio.save(update_fields=['stripe_customer_id'])

    def test_sem_assinatura_admin_legitimo_acessa_billing_sem_atuacao_operacional(self):
        from contas.constants import ADMIN_MINISTERIO
        from contas.contexto_atuacao import resolver_contextos_atuacao
        from configuracao.services_assinatura import usuario_pode_usar_modulo
        self.assertTrue(self.user.groups.filter(name=ADMIN_MINISTERIO).exists())
        self.assertEqual(self.user.perfil.ministerio_id,self.ministerio.pk)
        self.assertFalse(self.user.is_superuser)
        self.assertEqual(resolver_contextos_atuacao(self.user),())
        self.assertEqual(self.client.get(self.billing).status_code,200)
        self.assertFalse(usuario_pode_usar_modulo(self.user,'secretaria'))
        from django.urls import reverse
        self.assertIn(self.client.get(reverse('secretaria:lista_membros')).status_code,(302,403))
        self.assertFalse(AssinaturaMinisterio.objects.filter(ministerio=self.ministerio).exists())
        self.assertFalse(AlteracaoAssinaturaPaga.objects.filter(ministerio=self.ministerio).exists())
        self.create.assert_not_called()

    def test_assinatura_regular_resolve_atuacao_canonica_sem_novas_permissoes(self):
        from contas.contexto_atuacao import resolver_contextos_atuacao
        from django.utils import timezone
        grupos = set(self.user.groups.values_list('pk',flat=True))
        permissoes = set(self.user.user_permissions.values_list('pk',flat=True))
        AssinaturaMinisterio.objects.create(ministerio=self.ministerio,plano=self.plano,
            status='ativa',data_inicio=timezone.now(),data_fim=timezone.now()+timedelta(days=30))
        contextos=resolver_contextos_atuacao(self.user)
        self.assertTrue(any(c.tipo=='admin-ministerio' and c.ministerio_id==self.ministerio.pk for c in contextos))
        from configuracao.services_assinatura import usuario_pode_usar_modulo
        self.assertTrue(usuario_pode_usar_modulo(self.user,'secretaria'))
        self.assertEqual(set(self.user.groups.values_list('pk',flat=True)),grupos)
        self.assertEqual(set(self.user.user_permissions.values_list('pk',flat=True)),permissoes)


class FiltroEnsaioTests(TestCase):
    setUp_original = contratos.ContratacaoStripeTests.setUp
    contratar = contratos.ContratacaoStripeTests.contratar

    def setUp(self):
        self.setUp_original()
        self.plano.preco_mensal = 10
        self.plano.save(update_fields=['preco_mensal'])
        from core.stripe_ensaio import EscopoEnsaio
        self.run = 'a63388b04844'
        self.escopo = EscopoEnsaio(self.run, 'acct_autorizada', self.ministerio.pk,
                                   self.plano.pk, 'price_primeira')
        self.contratar()
        self.intent = AlteracaoAssinaturaPaga.objects.get()
        self.metadata = self.create.call_args.kwargs['metadata']
        self.escopo.preparar_envio('post', '/v1/checkout/sessions', {
            'Idempotency-Key': self.create.call_args.kwargs['idempotency_key']},
            self.intent.requisicao_checkout['session_params'])
        agora = timezone.now()
        self.sub = {'id': 'sub_nova', 'object': 'subscription', 'customer': 'cus_primeira',
                    'livemode': False, 'status': 'active', 'metadata': self.metadata,
                    'items': {'data': [{'price': {'id': 'price_primeira'},
                        'current_period_start': int(agora.timestamp()),
                        'current_period_end': int((agora + timedelta(days=30)).timestamp())}]}}
        self.objeto = self.sessao | {'object': 'checkout.session', 'livemode': False,
            'metadata': self.metadata, 'subscription': self.sub, 'invoice': 'in_primeira',
            'status': 'complete', 'payment_status': 'paid', 'currency': 'brl', 'amount_total': 1000}

    def evento(self, objeto=None, tipo='checkout.session.completed', id='evt_ensaio'):
        return {'id': id, 'object': 'event', 'type': tipo, 'livemode': False,
                'api_version': '2025-06-30.basil', 'created': int(time.time()),
                'data': {'object': objeto or self.objeto}}

    def enviar(self, evento):
        from core.stripe_homologacao import ConfiguracaoTeste, WebhookHomologacaoMiddleware
        from configuracao.views import stripe_webhook
        corpo = json.dumps(evento).encode()
        t = str(int(time.time()))
        assinatura = hmac.new(b'whsec_ficticio', t.encode() + b'.' + corpo, hashlib.sha256).hexdigest()
        req = RequestFactory().post('/configuracao/stripe-webhook/', corpo,
            content_type='application/json', HTTP_STRIPE_SIGNATURE=f't={t},v1={assinatura}')
        contexto = SimpleNamespace(config=ConfiguracaoTeste('sk_test_ficticia', 'whsec_ficticio', 'acct_autorizada'),
            validar=lambda: None, validar_origem=lambda e: None,
            validar_ensaio=lambda e: self.escopo.validar_evento(e, lambda sid: self.sub))
        with patch('configuracao.views.settings.STRIPE_WEBHOOK_SECRET', 'whsec_ficticio'):
            self.ultimo_handler = Mock(wraps=stripe_webhook)
            return WebhookHomologacaoMiddleware(self.ultimo_handler, contexto=contexto)(req)

    def test_evento_do_run_correto_e_pagamento_unico_por_http(self):
        self.assertEqual(self.enviar(self.evento()).status_code, 200)
        self.intent.refresh_from_db()
        self.assertEqual(self.intent.estado_ativacao, 'ativada')
        self.assertEqual(HistoricoAssinatura.objects.filter(alteracao_paga=self.intent, status='paga').count(), 1)

    def estado(self):
        return {m.__name__: list(m.objects.order_by('pk').values()) for m in (
            AlteracaoAssinaturaPaga, AssinaturaMinisterio, HistoricoAssinatura, EventoStripeProcessado)}

    def recusar_sem_mutacao(self, evento, status=403):
        antes = self.estado()
        resposta = self.enviar(evento)
        self.assertEqual(resposta.status_code, status)
        self.ultimo_handler.assert_not_called()
        self.assertEqual(self.estado(), antes)
        return resposta

    def invoice(self, *, metadata=True):
        periodo = self.sub['items']['data'][0]
        detalhes = {'subscription': 'sub_nova'}
        if metadata:
            detalhes['metadata'] = self.metadata
        return {'id': 'in_primeira', 'object': 'invoice', 'livemode': False, 'customer': 'cus_primeira',
            'parent': {'subscription_details': detalhes}, 'amount_paid': 1000, 'currency': 'brl',
            'lines': {'data': [{'pricing': {'price_details': {'price': 'price_primeira'}},
                'period': {'start': periodo['current_period_start'], 'end': periodo['current_period_end']}}]}}

    def test_evento_de_outro_customer_nao_altera_registros(self):
        self.recusar_sem_mutacao(self.evento(self.objeto | {'customer': 'cus_outro'}))

    def test_evento_de_outra_intencao_nao_altera_registros(self):
        for campo in ('alteracao_paga_id', 'ministerio_id', 'plano_id'):
            self.recusar_sem_mutacao(self.evento(self.objeto | {'metadata': self.metadata | {campo: '999'}}))

    def test_run_incorreto_na_marca_e_na_metadata_e_recusado(self):
        self.recusar_sem_mutacao(self.evento(self.objeto | {'metadata': self.metadata | {'run_id': '012345abcdef'}}))
        self.intent.refresh_from_db()
        self.intent.requisicao_checkout['ensaio']['run_id'] = '012345abcdef'
        self.intent.save(update_fields=['requisicao_checkout'])
        self.recusar_sem_mutacao(self.evento())

    def test_webhook_antes_da_persistencia_do_checkout_id(self):
        self.intent.stripe_checkout_id = None
        self.intent.save(update_fields=['stripe_checkout_id'])
        self.assertEqual(self.enviar(self.evento()).status_code, 200)
        self.intent.refresh_from_db()
        self.assertEqual(self.intent.stripe_checkout_id, 'cs_primeira')
        self.assertEqual(self.intent.estado_ativacao, 'ativada')

    def test_sem_relacionamento_comprovavel_e_recusado(self):
        self.recusar_sem_mutacao(self.evento(self.objeto | {'subscription': None, 'metadata': {}}))

    def test_invoice_basil_antes_do_checkout_nao_duplica_intencao(self):
        self.assertEqual(self.enviar(self.evento(self.invoice(), 'invoice.paid', 'evt_invoice')).status_code, 200)
        self.assertEqual(self.enviar(self.evento()).status_code, 200)
        self.assertEqual(AlteracaoAssinaturaPaga.objects.count(), 1)
        self.assertEqual(HistoricoAssinatura.objects.filter(status='paga').count(), 1)

    def test_invoice_sem_metadata_aceita_vinculo_local_conhecido(self):
        self.assertEqual(self.enviar(self.evento()).status_code, 200)
        self.assertEqual(self.enviar(self.evento(self.invoice(metadata=False), 'invoice.paid', 'evt_invoice')).status_code, 200)
        self.assertEqual(HistoricoAssinatura.objects.filter(status='paga').count(), 1)

    def test_invoice_sem_metadata_e_sem_sub_local_deve_aguardar_checkout(self):
        self.recusar_sem_mutacao(self.evento(self.invoice(metadata=False), 'invoice.paid', 'evt_semmeta'), status=409)

    def test_reentrega_mesmo_evento_apos_correlacao_processa_uma_unica_vez(self):
        evento = self.evento(self.invoice(metadata=False), 'invoice.paid', 'evt_aguardando')
        corpo_original = json.dumps(evento)
        for _ in range(2):
            resposta = self.recusar_sem_mutacao(evento, status=409)
            self.assertEqual(resposta['X-GereIgreja-Webhook-Status'], 'correlacao_pendente')
        self.assertFalse(EventoStripeProcessado.objects.filter(evento_id='evt_aguardando').exists())
        self.assertEqual(self.enviar(self.evento()).status_code, 200)
        self.assertEqual(self.enviar(evento).status_code, 200)
        self.assertEqual(self.enviar(evento).status_code, 200)
        self.assertEqual(json.dumps(evento), corpo_original)
        self.assertEqual(EventoStripeProcessado.objects.filter(evento_id='evt_aguardando').count(), 1)
        self.assertEqual(HistoricoAssinatura.objects.filter(status='paga').count(), 1)
        self.assertEqual(AlteracaoAssinaturaPaga.objects.count(), 1)

    def test_evento_estranho_nao_se_torna_valido_apos_outro_evento_resolver_vinculo(self):
        evento = self.evento(self.invoice(metadata=False) | {'customer': 'cus_estranho'}, 'invoice.paid', 'evt_estranho')
        resposta = self.recusar_sem_mutacao(evento)
        self.assertEqual(resposta['X-GereIgreja-Webhook-Status'], 'fora_do_ensaio')
        self.assertEqual(self.enviar(self.evento()).status_code, 200)
        self.recusar_sem_mutacao(evento)
        self.assertFalse(EventoStripeProcessado.objects.filter(evento_id='evt_estranho').exists())

    def test_versao_ausente_ou_incompativel_nunca_processada(self):
        for versao in (None, '', '2026-01-01.clover'):
            self.recusar_sem_mutacao(self.evento() | {'api_version': versao})
        evento = self.evento()
        del evento['api_version']
        self.recusar_sem_mutacao(evento)

    def test_subscription_price_e_vinculos_contraditorios_recusados(self):
        outra = deepcopy(self.sub)
        outra['metadata']['alteracao_paga_id'] = '999'
        self.recusar_sem_mutacao(self.evento(self.objeto | {'subscription': outra}))
        outra = deepcopy(self.sub)
        outra['items']['data'][0]['price']['id'] = 'price_outro'
        self.recusar_sem_mutacao(self.evento(self.objeto | {'subscription': outra}))
        fatura = self.invoice() | {'subscription': 'sub_outra'}
        self.recusar_sem_mutacao(self.evento(fatura, 'invoice.paid'))

    def test_webhook_duplicado_nao_duplica_pagamento_ou_recibo(self):
        self.assertEqual(self.enviar(self.evento()).status_code, 200)
        self.assertEqual(self.enviar(self.evento()).status_code, 200)
        self.assertEqual(HistoricoAssinatura.objects.filter(status='paga').count(), 1)
        self.assertEqual(EventoStripeProcessado.objects.count(), 1)

    def test_conta_versao_live_e_payload_incompativeis_nao_mutam(self):
        for alteracao in ({'account': 'acct_outra'}, {'livemode': True}, {'api_version': 'outra'}):
            self.recusar_sem_mutacao(self.evento() | alteracao)
        self.recusar_sem_mutacao(self.evento(self.objeto | {'object': 'invoice'}))

    def test_valor_moeda_e_proration_fora_do_cenario_nao_mutam(self):
        self.recusar_sem_mutacao(self.evento(self.objeto | {'amount_total': 2000}))
        self.recusar_sem_mutacao(self.evento(self.objeto | {'currency': 'usd'}))
        self.recusar_sem_mutacao(self.evento(self.invoice() | {'amount_paid': 2000}, 'invoice.paid'))
        fatura = self.invoice()
        fatura['lines']['data'][0]['proration'] = True
        self.recusar_sem_mutacao(self.evento(fatura, 'invoice.paid'))

    def test_segredo_incorreto_recusado_sem_mutacao(self):
        import core.stripe_homologacao as h
        original = h.validar_webhook
        def segredo_errado(corpo, assinatura, config):
            return original(corpo, assinatura, h.ConfiguracaoTeste('sk_test_ficticia', 'whsec_errado', 'acct_autorizada'))
        with patch.object(h, 'validar_webhook', side_effect=segredo_errado):
            self.recusar_sem_mutacao(self.evento())

    def test_marca_idempotente_sem_alterar_parametros_financeiros(self):
        from core.stripe_ensaio import _formulario
        self.intent.refresh_from_db()
        antes = deepcopy(self.intent.requisicao_checkout)
        headers = {'Idempotency-Key': antes['idempotency_keys']['checkout']}
        self.escopo.preparar_envio('post', '/v1/checkout/sessions', headers,
                                   urlencode(_formulario(antes['session_params'])))
        self.intent.refresh_from_db()
        self.assertEqual(self.intent.requisicao_checkout, antes)
        self.assertEqual(self.intent.requisicao_checkout['ensaio']['intencao_id'], self.intent.pk)

    def test_chave_ou_parametros_divergentes_nao_sobrescrevem_marca(self):
        from core.stripe_homologacao import HomologacaoRecusada
        self.intent.refresh_from_db()
        antes = deepcopy(self.intent.requisicao_checkout)
        for headers, dados in (({'Idempotency-Key': 'invalida'}, antes['session_params']),
            ({'Idempotency-Key': antes['idempotency_keys']['checkout']}, antes['session_params'] | {'customer': 'cus_outra'})):
            with self.assertRaises(HomologacaoRecusada):
                self.escopo.preparar_envio('post', '/v1/checkout/sessions', headers, dados)
        self.intent.refresh_from_db()
        self.assertEqual(self.intent.requisicao_checkout, antes)

    def test_sdk_codifica_mesmos_parametros_e_marca_antes_do_envio(self):
        import stripe
        from core.stripe_homologacao import ConfiguracaoTeste, TransporteTeste
        self.intent.refresh_from_db()
        dados = deepcopy(self.intent.requisicao_checkout)
        dados.pop('ensaio')
        self.intent.requisicao_checkout = dados
        self.intent.save(update_fields=['requisicao_checkout'])
        remoto = Mock(return_value=(b'{"id":"acct_autorizada","object":"account"}', 200,
                                   {'stripe-version': '2025-06-30.basil'}))
        transporte = TransporteTeste(ConfiguracaoTeste('sk_test_ficticia', 'whsec_ficticio', 'acct_autorizada'), remoto)
        transporte.ensaio = self.escopo
        transporte.confirmar_conta(autorizacao='acct_autorizada')
        def enviar(*args):
            self.intent.refresh_from_db()
            self.assertEqual(self.intent.requisicao_checkout['ensaio']['run_id'], self.run)
            return json.dumps(self.objeto).encode(), 200, {}
        remoto.side_effect = enviar
        cliente = stripe.StripeClient('sk_test_ficticia', http_client=transporte, stripe_version='2025-06-30.basil')
        sessao = cliente.checkout.sessions.create(params=dados['session_params'],
            options={'idempotency_key': dados['idempotency_keys']['checkout']})
        self.assertEqual(sessao.id, 'cs_primeira')

    def test_price_remoto_deve_corresponder_ao_catalogo_sintetico(self):
        from core.stripe_homologacao import HomologacaoRecusada
        self.plano.stripe_product_id = 'prod_sintetico'
        self.plano.save(update_fields=['stripe_product_id'])
        price = {'id': 'price_primeira', 'object': 'price', 'livemode': False, 'active': True,
                 'currency': 'brl', 'unit_amount': 1000, 'product': 'prod_sintetico',
                 'recurring': {'interval': 'month', 'interval_count': 1, 'usage_type': 'licensed'},
                 'type': 'recurring', 'billing_scheme': 'per_unit'}
        self.escopo.validar_price_remoto(price)
        for mudanca in ({'livemode': True}, {'unit_amount': 2000}, {'product': 'prod_outro'},
                         {'currency': 'usd'}, {'active': False}, {'recurring': {'interval': 'year'}},
                         {'billing_scheme': 'tiered'},
                         {'recurring': {'interval': 'month', 'interval_count': 1}}):
            with self.assertRaises(HomologacaoRecusada):
                self.escopo.validar_price_remoto(price | mudanca)

    def test_catalogo_e_inicio_sao_apenas_validacao_da_fixture_sintetica(self):
        from core.stripe_ensaio import catalogo_sintetico
        from core.stripe_homologacao import HomologacaoRecusada
        receita = catalogo_sintetico(self.run, 'price_primeira')
        self.assertEqual(str(receita['preco_mensal']), '10.00')
        self.assertEqual((receita['limite_membros'], receita['limite_igrejas']), (2, 1))
        with self.assertRaises(HomologacaoRecusada):
            self.escopo.validar_inicio()
        self.intent.delete()
        self.ministerio.stripe_customer_id = None
        self.ministerio.nome_fantasia = 'P315D ' + self.run
        self.ministerio.save(update_fields=['stripe_customer_id', 'nome_fantasia'])
        for campo, valor in receita.items():
            setattr(self.plano, campo, valor)
        self.plano.save()
        antes = self.estado()
        self.escopo.validar_inicio()
        self.assertEqual(self.estado(), antes)

    def test_customer_usa_marca_da_mesma_intencao_sem_exigir_metadata_de_checkout(self):
        self.intent.refresh_from_db()
        antes = deepcopy(self.intent.requisicao_checkout)
        self.escopo.preparar_envio('post', '/v1/customers',
            {'Idempotency-Key': antes['idempotency_keys']['customer']}, antes['customer_params'])
        self.intent.refresh_from_db()
        self.assertEqual(self.intent.requisicao_checkout, antes)
        self.assertNotIn('alteracao_paga_id', antes['customer_params']['metadata'])
