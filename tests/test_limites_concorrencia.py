"""Contrato de locks comerciais; SQLite não comprova espera de row locks."""
from contextlib import contextmanager
from unittest import skipUnless
from unittest.mock import patch

from django.db import connection
from django.db.models.query import QuerySet
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from configuracao.models import Ministerio, Plano
from configuracao.services_assinatura import salvar_pessoa_com_capacidade
from secretaria.models import Pessoa
from tests import test_limites_comerciais as capacidade
from tests import test_secretaria_edicao_concorrencia as edicao
from secretaria.tests import test_transferencia_contexto as transferencias


@contextmanager
def observar_locks():
    eventos = []
    original = QuerySet._fetch_all

    def fetch(queryset):
        if queryset.query.select_for_update and queryset._result_cache is None:
            eventos.append((queryset.model._meta.concrete_model, connection.in_atomic_block))
        return original(queryset)

    with patch.object(QuerySet, '_fetch_all', fetch):
        yield eventos


class OrdemLocksEdicaoTests(TransactionTestCase):
    setUp = edicao.SecretariaEdicaoConcorrenciaTests.setUp
    _autenticar_secretario = edicao.SecretariaEdicaoConcorrenciaTests._autenticar_secretario
    _token_do_formulario = edicao.SecretariaEdicaoConcorrenciaTests._token_do_formulario
    _post_edicao = edicao.SecretariaEdicaoConcorrenciaTests._post_edicao

    def test_edicao_bloqueia_ministerio_antes_da_pessoa(self):
        self._autenticar_secretario()
        token = self._token_do_formulario()
        with observar_locks() as eventos:
            resposta = self._post_edicao(token, follow=False)
        self.assertEqual(resposta.status_code, 302)
        self.assertEqual(eventos[0], (Ministerio, True))
        self.assertIn((Pessoa, True), eventos)


class OrdemLocksCapacidadeTests(TransactionTestCase):
    setUp = capacidade.LimitesComerciaisTests.setUp
    pessoa = capacidade.LimitesComerciaisTests.pessoa

    def test_lote_bloqueia_ministerio_antes_das_pessoas(self):
        from django.contrib.auth.models import Group
        self.user.groups.add(Group.objects.get_or_create(name='Secretario Local')[0])
        self.user.perfil.igrejas_permitidas.add(self.igreja)
        self.client.post(reverse('contas:contexto_atuacao'), {'chave': f'secretario-local:igreja:{self.igreja.pk}'})
        pessoa = self.pessoa(self.inativo)
        with observar_locks() as eventos:
            resposta = self.client.post(reverse('secretaria:bulk_edit_pessoas'), {
                'pessoa_ids': [pessoa.pk], 'status_pessoa': self.ativo.pk,
            })
        self.assertEqual(resposta.status_code, 302)
        self.assertEqual(eventos[0], (Ministerio, True))
        self.assertIn((Pessoa, True), eventos)

    def test_contratacao_gratuita_valida_e_grava_sob_lock_ministerial(self):
        from configuracao import views
        from configuracao.models import AssinaturaMinisterio
        destino = Plano.objects.create(codigo_plano='gratuito-lock', nome='pioneiro',
            limite_membros=2, limite_igrejas=2, liberado_publicamente=True, contratacao_publica_liberada=True)
        validar = views.erros_capacidade_plano
        salvar = AssinaturaMinisterio.save
        with observar_locks() as eventos:
            def validar_observado(ministerio, plano):
                self.assertTrue(connection.in_atomic_block)
                self.assertEqual(eventos[0], (Ministerio, True))
                return validar(ministerio, plano)

            def salvar_observado(assinatura, *args, **kwargs):
                self.assertTrue(connection.in_atomic_block)
                self.assertEqual(eventos[0], (Ministerio, True))
                return salvar(assinatura, *args, **kwargs)

            with patch.object(views, 'erros_capacidade_plano', validar_observado), patch.object(AssinaturaMinisterio, 'save', salvar_observado):
                resposta = self.client.post(self.billing, {'plano_id': destino.pk, 'ciclo_pagamento': 'mensal'})
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.plano_id, destino.pk)
        self.assertEqual(resposta.status_code, 302)

    def test_igreja_nova_bloqueia_ministerio_na_transacao(self):
        with observar_locks() as eventos:
            self.client.post(reverse('configuracao:adicionar_igreja'), {'nome_igreja': 'Nova igreja'})
        self.assertEqual(eventos[0], (Ministerio, True))

    def test_consulta_assinatura_regular_nao_adquire_row_locks(self):
        with observar_locks() as eventos:
            resposta = self.client.get(self.billing)
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(eventos, [])

    def test_get_revalida_necessidade_de_lock_apos_mudanca_comercial(self):
        from datetime import timedelta
        from django.utils import timezone
        from configuracao import views
        pioneiro = Plano.objects.create(codigo_plano='pioneiro', nome='pioneiro', limite_membros=2, limite_igrejas=2)
        original = views._gerenciar_assinatura
        alterou = False

        def intercalar(request, ministerio, **kwargs):
            nonlocal alterou
            if not alterou:
                alterou = True
                # Outro estado comercial foi confirmado depois da leitura inicial.
                self.assinatura.trial_ativo = True
                self.assinatura.data_inicio_trial = timezone.now() - timedelta(days=20)
                self.assinatura.save(update_fields=['trial_ativo', 'data_inicio_trial'])
            return original(request, ministerio, **kwargs)

        with patch.object(views, '_gerenciar_assinatura', intercalar), observar_locks() as eventos:
            resposta = self.client.get(self.billing)
        self.assertEqual(resposta.status_code, 200)
        self.assertTrue(eventos)
        self.assertEqual(eventos[0], (Ministerio, True))
        self.assinatura.refresh_from_db()
        self.assertFalse(self.assinatura.trial_ativo)
        self.assertEqual(self.assinatura.plano_id, pioneiro.pk)

    def test_service_bloqueia_ministerio_antes_de_gravar_pessoa(self):
        pessoa = self.pessoa(self.inativo)
        pessoa.status_pessoa = self.ativo
        with observar_locks() as eventos:
            salvar_pessoa_com_capacidade(pessoa)
        self.assertEqual(eventos[0], (Ministerio, True))
        self.assertIn((Pessoa, True), eventos)

    def test_gravacao_parcial_bloqueia_tenant_persistido(self):
        from django.contrib.auth.models import User
        pessoa = self.pessoa(self.inativo)
        outro = Ministerio.objects.create(nome_fantasia='Outro lock',
            administrador_principal=User.objects.create_user(username='outro-lock'), ativo=True)
        pessoa.igreja = outro.igrejas.get()
        pessoa.nome = 'Correção sem transferência'
        original_get = QuerySet.get
        ids = []

        def get(queryset, *args, **kwargs):
            if queryset.model is Ministerio and queryset.query.select_for_update:
                ids.append(kwargs['pk'])
            return original_get(queryset, *args, **kwargs)

        with patch.object(QuerySet, 'get', get):
            salvar_pessoa_com_capacidade(pessoa, update_fields=['nome'])
        self.assertEqual(ids[0], self.ministerio.pk)
        pessoa.refresh_from_db()
        self.assertEqual(pessoa.igreja_id, self.igreja.pk)

    def test_falha_essencial_na_contratacao_reverte_troca(self):
        from django.db.models.signals import post_save
        from configuracao.models import AssinaturaMinisterio
        destino = Plano.objects.create(codigo_plano='gratuito-rollback', nome='pioneiro',
            limite_membros=2, limite_igrejas=2, liberado_publicamente=True, contratacao_publica_liberada=True)

        def falhar(sender, instance, **kwargs):
            if instance.ministerio_id == self.ministerio.pk:
                raise RuntimeError('falha essencial simulada')

        post_save.connect(falhar, sender=AssinaturaMinisterio, weak=False)
        try:
            self.client.post(self.billing, {'plano_id': destino.pk, 'ciclo_pagamento': 'mensal'})
        finally:
            post_save.disconnect(falhar, sender=AssinaturaMinisterio)
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.plano_id, self.plano.pk)

    def test_webhooks_comerciais_bloqueiam_ministerio_antes_da_assinatura(self):
        self.assinatura.id_transacao_gateway = 'sub_ficticia'
        self.ministerio.stripe_customer_id = 'cus_lock_ficticio'
        self.ministerio.save(update_fields=['stripe_customer_id'])
        self.assinatura.tentativas_falha_pagamento = 1
        self.assinatura.save(update_fields=['tentativas_falha_pagamento', 'id_transacao_gateway'])
        Plano.objects.create(codigo_plano='pioneiro', nome='pioneiro', limite_membros=2, limite_igrejas=2)
        objetos = {
            'checkout.session.completed': {'metadata': {'ministerio_id': self.ministerio.pk,
                'plano_id': self.plano.pk, 'ciclo_pagamento': 'mensal'},
                'id': 'cs_lock', 'mode': 'subscription', 'status': 'complete', 'payment_status': 'paid',
                'customer': 'cus_lock_ficticio', 'subscription': 'sub_ficticia'},
            'invoice.payment_failed': {'id': 'in_falha', 'subscription': 'sub_ficticia', 'customer': 'cus_lock_ficticio'},
            'invoice.paid': {'id': 'in_ficticia', 'subscription': 'sub_ficticia', 'customer': 'cus_lock_ficticio'},
            'customer.subscription.updated': {'id': 'sub_ficticia', 'customer': 'cus_lock_ficticio', 'status': 'active'},
            'customer.subscription.deleted': {'id': 'sub_ficticia', 'customer': 'cus_lock_ficticio'},
        }
        for tipo, objeto in objetos.items():
            with self.subTest(tipo=tipo):
                with patch('configuracao.views.stripe.Webhook.construct_event', return_value={
                    'id': f'evt_lock_{tipo}', 'type': tipo, 'data': {'object': objeto},
                }), observar_locks() as eventos:
                    resposta = self.client.post(reverse('configuracao:stripe_webhook'), data='{}',
                        content_type='application/json', HTTP_STRIPE_SIGNATURE='assinatura_ficticia')
                self.assertEqual(resposta.status_code, 200)
                self.assertTrue(eventos)
                self.assertEqual(eventos[0], (Ministerio, True))

    @patch('configuracao.views.stripe.checkout.Session.create')
    def test_alteracao_paga_usa_lock_sem_criar_nova_recorrencia(self, checkout):
        self.plano.stripe_price_id_mensal = 'price_ficticio_lock'
        self.plano.save(update_fields=['stripe_price_id_mensal'])
        with observar_locks() as eventos:
            resposta = self.client.post(self.billing, {'plano_id': self.plano.pk, 'ciclo_pagamento': 'mensal'})
        checkout.assert_not_called()
        self.assertEqual(eventos[0], (Ministerio, True))
        self.assertEqual(resposta.url, self.billing)

    def test_importacao_bloqueia_ministerio_na_transacao_da_linha(self):
        from io import BytesIO
        from django.contrib.auth.models import Group, Permission
        from django.core.files.uploadedfile import SimpleUploadedFile
        from openpyxl import Workbook
        self.user.groups.add(Group.objects.get_or_create(name='Secretario Local')[0])
        self.user.user_permissions.add(Permission.objects.get(codename='add_pessoa'))
        self.user.perfil.igrejas_permitidas.add(self.igreja)
        self.client.post(reverse('contas:contexto_atuacao'), {'chave': f'secretario-local:igreja:{self.igreja.pk}'})
        wb = Workbook()
        wb.active.append(['Coluna'] * 16)
        wb.active.append(['123.456.789-09', 'Importação locks', '', '', '01/01/1990', 'M',
            self.igreja.nome_igreja, 'Ativo', self.tipo.nome, '', '', '', '', 'SP', '', ''])
        arquivo = BytesIO()
        wb.save(arquivo)
        wb.close()
        with observar_locks() as eventos:
            resposta = self.client.post(reverse('secretaria:importar_pessoas'), {
                'arquivo': SimpleUploadedFile('pessoas.xlsx', arquivo.getvalue()),
            })
        self.assertEqual(resposta.status_code, 302)
        self.assertEqual(eventos[0], (Ministerio, True))
        self.assertTrue(Pessoa.objects.filter(nome='Importação locks').exists())


class LocksTransferenciaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        transferencias.TransferenciaContextoTests.setUpTestData.__func__(cls)

    setUp = transferencias.TransferenciaContextoTests.setUp
    ativar_contexto = transferencias.TransferenciaContextoTests.ativar_contexto
    criar_pessoa = transferencias.TransferenciaContextoTests.criar_pessoa
    criar_transferencia = transferencias.TransferenciaContextoTests.criar_transferencia

    def test_transferencia_nao_bloqueia_joins_de_ministerio_ou_usuario(self):
        pessoa = self.criar_pessoa('Pessoa locks', self.igreja_a)
        consulta = QuerySet._fetch_all
        observados = []

        def fetch(queryset):
            if queryset.query.select_for_update and queryset._result_cache is None:
                observados.append(queryset.query.select_for_update_of)
            return consulta(queryset)

        with patch.object(QuerySet, '_fetch_all', fetch):
            resposta = self.client.post(f"{reverse('secretaria:solicitar_transferencia')}?membro_id={pessoa.pk}", {
                'igreja_destino': self.igreja_b.pk, 'motivo': 'Mudança', 'observacao': '',
            })
        self.assertEqual(resposta.status_code, 302)
        self.assertTrue(observados)
        self.assertTrue(all(campos == ('self',) for campos in observados))


@skipUnless(connection.vendor == 'postgresql', 'Exige row locks PostgreSQL; não homologado em SQLite.')
class ConcorrenciaPostgreSQLTests(TransactionTestCase):
    setUp = capacidade.LimitesComerciaisTests.setUp
    pessoa = capacidade.LimitesComerciaisTests.pessoa

    def test_duas_reativacoes_disputam_uma_unica_vaga(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        from django.core.exceptions import ValidationError
        from django.db import close_old_connections, transaction
        from configuracao.services_assinatura import bloquear_ministerio_capacidade
        self.plano.limite_membros = 1
        self.plano.save(update_fields=['limite_membros'])
        a, b = self.pessoa(self.inativo), self.pessoa(self.inativo)
        iniciou, terminou = Event(), Event()

        def segunda():
            close_old_connections()
            try:
                pessoa = Pessoa.objects.get(pk=b.pk)
                pessoa.status_pessoa_id = self.ativo.pk
                iniciou.set()
                try:
                    salvar_pessoa_com_capacidade(pessoa)
                    return 'ativou'
                except ValidationError:
                    return 'sem capacidade'
            finally:
                terminou.set()
                close_old_connections()

        with ThreadPoolExecutor(max_workers=1) as executor:
            with transaction.atomic():
                bloquear_ministerio_capacidade(pk=self.ministerio.pk)
                a.status_pessoa = self.ativo
                salvar_pessoa_com_capacidade(a)
                futuro = executor.submit(segunda)
                self.assertTrue(iniciou.wait(10))
                self.assertFalse(terminou.wait(0.2))
            self.assertEqual(futuro.result(timeout=10), 'sem capacidade')
        self.assertEqual(Pessoa.objects.filter(igreja__ministerio=self.ministerio, status_pessoa=self.ativo).count(), 1)

    def test_contratacao_reconta_capacidade_depois_de_aguardar_inclusao(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        from django.db import close_old_connections, transaction
        from configuracao.services_assinatura import bloquear_ministerio_capacidade
        destino = Plano.objects.create(codigo_plano='menor-concorrente', nome='pioneiro',
            limite_membros=1, limite_igrejas=2, liberado_publicamente=True, contratacao_publica_liberada=True)
        iniciou, terminou = Event(), Event()

        def contratar():
            close_old_connections()
            try:
                iniciou.set()
                return self.client.post(self.billing, {'plano_id': destino.pk, 'ciclo_pagamento': 'mensal'}).status_code
            finally:
                terminou.set()
                close_old_connections()

        with ThreadPoolExecutor(max_workers=1) as executor:
            with transaction.atomic():
                bloquear_ministerio_capacidade(pk=self.ministerio.pk)
                for _ in range(2):
                    salvar_pessoa_com_capacidade(Pessoa(nome='Inclusão concorrente', igreja=self.igreja,
                        tipo_pessoa=self.tipo, status_pessoa=self.ativo))
                futuro = executor.submit(contratar)
                self.assertTrue(iniciou.wait(10))
                self.assertFalse(terminou.wait(0.2))
            self.assertEqual(futuro.result(timeout=10), 302)
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.plano_id, self.plano.pk)
