"""Catálogo aprovado P3.9 e cadastro gratuito; banco exclusivamente de teste."""
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import call_command, CommandError
from django.db import transaction, IntegrityError
from django.db.models.query import QuerySet
from django.test import TestCase, SimpleTestCase, override_settings
from django.urls import reverse

from configuracao.models import AssinaturaMinisterio, Igreja, Ministerio, Plano
from tests.test_contas import dados_registro


class InicializarPioneiroTests(TestCase):
    def setUp(self):
        rede = self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('HTTP proibido')))
        self.addCleanup(rede.assert_not_called)
        # Estes cenários exigem catálogo vazio, inclusive quando migrations
        # históricas provisionam Rede. A limpeza é revertida pelo TestCase.
        Plano.objects.all().delete()
        self.assertFalse(Plano.objects.exists())

    def inicializar(self):
        from configuracao.services_pioneiro import inicializar_pioneiro
        return inicializar_pioneiro()

    def test_instalacao_vazia_recebe_catalogo_aprovado_completo(self):
        plano, criado = self.inicializar()
        self.assertTrue(criado)
        esperado = dict(codigo_plano='pioneiro', nome='pioneiro', preco_mensal=Decimal('0'), preco_anual=Decimal('0'),
            preco_de_mensal=Decimal('0'), preco_de_anual=Decimal('0'), limite_membros=100, limite_igrejas=1,
            permite_modulo_secretaria=True, permite_modulo_agenda=True, permite_modulo_eventos=True,
            permite_modulo_escola_biblica=True, permite_modulo_financeiro=True, permite_modulo_comunicacao=False,
            permite_suporte_tickets=True, suporte_prioritario=False, ativo=True, is_visible=True,
            liberado_publicamente=True, contratacao_publica_liberada=True, ordem_liberacao=1)
        self.assertEqual({campo: getattr(plano, campo) for campo in esperado}, esperado)
        self.assertEqual(plano.get_nome_display(), 'Pioneiro')
        self.assertIsNone(plano.stripe_product_id)
        self.assertIsNone(plano.stripe_price_id_mensal)
        self.assertIsNone(plano.stripe_price_id_anual)
        self.assertFalse(Ministerio.objects.exists())
        self.assertFalse(AssinaturaMinisterio.objects.exists())

    def test_inicializacao_preserva_catalogo_rede_da_migration_0016(self):
        from importlib import import_module
        from django.apps import apps
        seed = import_module('configuracao.migrations.0016_seed_plano_rede')
        seed.criar_plano_rede(apps, None)
        antes = Plano.objects.values().get(codigo_plano='rede')
        pioneiro, criado = self.inicializar()
        repetido, recriado = self.inicializar()
        self.assertTrue(criado)
        self.assertFalse(recriado)
        self.assertEqual(pioneiro.pk, repetido.pk)
        self.assertEqual(Plano.objects.values().get(codigo_plano='rede'), antes)
        self.assertEqual(Plano.objects.count(), 2)

    def test_execucao_repetida_preserva_id_sem_save_em_existente(self):
        plano, _ = self.inicializar()
        antes = Plano.objects.values().get(pk=plano.pk)
        with patch.object(Plano, 'save', side_effect=AssertionError('Não salvar existente')):
            repetido, criado = self.inicializar()
        self.assertFalse(criado)
        self.assertEqual(repetido.pk, plano.pk)
        self.assertEqual(Plano.objects.values().get(pk=plano.pk), antes)
        self.assertEqual(Plano.objects.count(), 1)

    def test_existente_customizado_e_diagnosticado_sem_sobrescrita(self):
        plano = Plano.objects.create(codigo_plano='pioneiro', nome='Entrada gratuita', limite_membros=70)
        antes = Plano.objects.values().get(pk=plano.pk)
        with self.assertRaisesMessage(ValidationError, 'limite_membros'):
            self.inicializar()
        self.assertEqual(Plano.objects.values().get(pk=plano.pk), antes)
        self.assertEqual(Plano.objects.count(), 1)

    def test_inativo_nunca_e_reativado(self):
        plano, _ = self.inicializar()
        Plano.objects.filter(pk=plano.pk).update(ativo=False)
        with self.assertRaisesMessage(ValidationError, 'ativo'):
            self.inicializar()
        plano.refresh_from_db()
        self.assertFalse(plano.ativo)

    def test_precos_nao_zero_sao_diagnosticados_sem_correcao_automatica(self):
        plano, _ = self.inicializar()
        Plano.objects.filter(pk=plano.pk).update(preco_mensal=10, preco_anual=100)
        with self.assertRaisesMessage(ValidationError, 'preco_mensal'):
            self.inicializar()
        plano.refresh_from_db()
        self.assertEqual((plano.preco_mensal, plano.preco_anual), (10, 100))

    def test_nome_reservado_por_outro_codigo_nao_e_adotado(self):
        plano = Plano.objects.create(nome='pioneiro', codigo_plano='outro-codigo')
        with self.assertRaisesMessage(ValidationError, 'conflito'):
            self.inicializar()
        self.assertEqual(Plano.objects.get().pk, plano.pk)
        self.assertFalse(Plano.objects.filter(codigo_plano='pioneiro').exists())

    def test_codigo_duplicado_em_estrutura_legada_e_rejeitado(self):
        original = QuerySet.get
        def get(queryset, *args, **kwargs):
            if queryset.model is Plano:
                raise Plano.MultipleObjectsReturned('estrutura legada inconsistente')
            return original(queryset, *args, **kwargs)
        with patch.object(QuerySet, 'get', get), self.assertRaisesMessage(ValidationError, 'duplicado'):
            self.inicializar()
        self.assertFalse(Plano.objects.exists())

    def test_constraint_do_codigo_impede_duplicidade(self):
        self.inicializar()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Plano.objects.create(codigo_plano='pioneiro', nome='outro')
        self.assertEqual(Plano.objects.count(), 1)

    def test_falha_essencial_reverte_criacao(self):
        from django.db.models.signals import post_save
        def falhar(sender, instance, **kwargs):
            if instance.codigo_plano == 'pioneiro':
                raise RuntimeError('falha essencial no seed')
        post_save.connect(falhar, sender=Plano, weak=False)
        try:
            with self.assertRaises(RuntimeError):
                self.inicializar()
        finally:
            post_save.disconnect(falhar, sender=Plano)
        self.assertFalse(Plano.objects.exists())

    def test_outros_planos_ministerios_e_assinaturas_permanecem_intactos(self):
        usuario = User.objects.create_user(username='existente-p39')
        ministerio = Ministerio.objects.create(nome_fantasia='Legado', administrador_principal=usuario, ativo=False)
        pago = Plano.objects.create(codigo_plano='crescimento', nome='crescimento', preco_mensal=29)
        from django.utils import timezone
        assinatura = AssinaturaMinisterio.objects.create(ministerio=ministerio, plano=pago, status='vencida', data_inicio=timezone.now())
        antes = (Plano.objects.values().get(pk=pago.pk), Ministerio.objects.values().get(pk=ministerio.pk),
            AssinaturaMinisterio.objects.values().get(pk=assinatura.pk))
        self.inicializar()
        depois = (Plano.objects.values().get(pk=pago.pk), Ministerio.objects.values().get(pk=ministerio.pk),
            AssinaturaMinisterio.objects.values().get(pk=assinatura.pk))
        self.assertEqual(depois, antes)

    def test_comando_explicito_cria_e_reconhece_existente(self):
        saida = StringIO()
        call_command('inicializar_pioneiro', stdout=saida)
        call_command('inicializar_pioneiro', stdout=saida)
        self.assertEqual(Plano.objects.count(), 1)
        self.assertIn('criado', saida.getvalue())
        self.assertIn('preservado', saida.getvalue())

    def test_comando_recusa_configuracao_inconsistente(self):
        self.inicializar()
        Plano.objects.update(ativo=False)
        with self.assertRaisesMessage(CommandError, 'ativo'):
            call_command('inicializar_pioneiro', stdout=StringIO())
        self.assertFalse(Plano.objects.get().ativo)

    def test_cadastro_precos_mensal_ou_anual_invalidos_fica_pendente(self):
        for campo in ('preco_mensal', 'preco_anual'):
            with self.subTest(campo=campo):
                plano = Plano.objects.create(codigo_plano='pioneiro', nome='pioneiro', **{campo: 10})
                dados = dados_registro(email=f'{campo}@example.invalid', nome_fantasia_org=campo)
                resposta = self.client.post(reverse('contas:registrar'), dados)
                ministerio = Ministerio.objects.get(nome_fantasia=campo)
                self.assertFalse(ministerio.ativo)
                self.assertFalse(AssinaturaMinisterio.objects.filter(ministerio=ministerio).exists())
                self.assertEqual(resposta.url, reverse('contas:aguardando_aprovacao'))
                self.assertEqual(ministerio.igrejas.count(), 1)
                plano.delete()

    def test_cadastro_nao_executa_inicializador_automaticamente(self):
        from configuracao.services_pioneiro import inicializar_pioneiro
        with patch('configuracao.services_pioneiro.inicializar_pioneiro', wraps=inicializar_pioneiro) as seed:
            self.client.post(reverse('contas:registrar'), dados_registro())
        seed.assert_not_called()
        self.assertFalse(Plano.objects.exists())
        self.assertFalse(Ministerio.objects.get().ativo)

    def test_cadastro_login_atuacao_e_onboarding_sem_cartao(self):
        plano, _ = self.inicializar()
        resposta = self.client.post(reverse('contas:registrar'), dados_registro())
        usuario = User.objects.get(username='novo@example.com')
        ministerio = Ministerio.objects.get(administrador_principal=usuario)
        igreja = ministerio.igrejas.get()
        self.assertTrue(ministerio.ativo)
        self.assertEqual((Ministerio.objects.count(), Igreja.objects.count()), (1, 1))
        self.assertEqual((igreja.nome_igreja, ministerio.nome_fantasia), ('Comunidade Nova', 'Ministério Novo'))
        assinatura = AssinaturaMinisterio.objects.get(ministerio=ministerio)
        self.assertEqual((assinatura.plano_id, assinatura.status, assinatura.data_fim), (plano.pk, 'gratuita', None))
        self.assertFalse(assinatura.id_transacao_gateway)
        self.assertFalse(usuario.is_superuser)
        self.assertFalse(usuario.is_staff)
        self.assertEqual(resposta.url, reverse('configuracao:editar_igreja_config', args=[igreja.pk]))
        self.client.logout()
        login = self.client.post(reverse('login'), {'username': usuario.username, 'password': dados_registro()['senha']})
        self.assertEqual(login.status_code, 302)
        from contas.contexto_atuacao import resolver_contextos_atuacao
        contextos = resolver_contextos_atuacao(usuario)
        admin = next(contexto for contexto in contextos if contexto.tipo == 'admin-ministerio')
        self.assertEqual(admin.ministerio_id, ministerio.pk)
        self.client.post(reverse('contas:contexto_atuacao'), {'chave': admin.chave})
        acesso = self.client.get(resposta.url, follow=True)
        self.assertEqual(acesso.status_code, 200)
        self.assertTrue(acesso.context['mostrar_assistente'])
        self.assertEqual(acesso.context['onboarding_igreja_dados']['id'], igreja.pk)
        from configuracao.models_onboarding import OnboardingStatus
        self.assertTrue(OnboardingStatus.objects.filter(usuario=usuario).exists())

    def test_inicializador_nao_exige_catalogo_runtime_fixo_para_limites(self):
        plano, _ = self.inicializar()
        self.client.post(reverse('contas:registrar'), dados_registro())
        ministerio = Ministerio.objects.get()
        from configuracao.services_assinatura import ministerio_pode_adicionar_pessoa_ativa, ministerio_pode_criar_igreja, ministerio_pode_usar_modulo
        self.assertTrue(ministerio_pode_adicionar_pessoa_ativa(ministerio, 100))
        self.assertFalse(ministerio_pode_adicionar_pessoa_ativa(ministerio, 101))
        self.assertFalse(ministerio_pode_criar_igreja(ministerio))
        self.assertFalse(ministerio_pode_usar_modulo(ministerio, 'comunicacao'))
        Plano.objects.filter(pk=plano.pk).update(limite_membros=70)
        self.assertFalse(ministerio_pode_adicionar_pessoa_ativa(ministerio, 71))

    def test_catalogo_incompleto_nao_herda_default_permissivo(self):
        from configuracao.services_pioneiro import CATALOGO_PIONEIRO
        incompleto = {chave: valor for chave, valor in CATALOGO_PIONEIRO.items() if chave != 'permite_modulo_financeiro'}
        with patch.dict(CATALOGO_PIONEIRO, incompleto, clear=True), self.assertRaisesMessage(ValidationError, 'permite_modulo_financeiro'):
            self.inicializar()
        self.assertFalse(Plano.objects.exists())

    def test_cadastro_bloqueia_linha_do_plano_antes_da_concessao(self):
        self.inicializar()
        original = QuerySet.get
        locks = []
        def get(queryset, *args, **kwargs):
            if queryset.model is Plano:
                locks.append(queryset.query.select_for_update)
            return original(queryset, *args, **kwargs)
        with patch.object(QuerySet, 'get', get):
            self.client.post(reverse('contas:registrar'), dados_registro())
        self.assertTrue(locks[0])
        self.assertTrue(Ministerio.objects.get().ativo)

    def test_cadastros_compartilham_apenas_plano_e_isolam_os_tenants(self):
        self.inicializar()
        self.client.post(reverse('contas:registrar'), dados_registro())
        primeiro = Ministerio.objects.get()
        igreja_primeira = primeiro.igrejas.get()
        self.client.logout()
        self.client.post(reverse('contas:registrar'), dados_registro(email='outro@example.invalid', nome_fantasia_org='Outro Ministério', nome_igreja='Outra Igreja'))
        segundo = Ministerio.objects.exclude(pk=primeiro.pk).get()
        self.assertEqual(Plano.objects.count(), 1)
        self.assertEqual((Ministerio.objects.count(), Igreja.objects.count(), AssinaturaMinisterio.objects.count()), (2, 2, 2))
        self.assertEqual(primeiro.assinatura.plano_id, segundo.assinatura.plano_id)
        from contas.contexto_atuacao import resolver_contextos_atuacao
        contextos = resolver_contextos_atuacao(segundo.administrador_principal)
        self.assertTrue(contextos)
        self.assertTrue(all(contexto.ministerio_id == segundo.pk for contexto in contextos))
        admin = next(contexto for contexto in contextos if contexto.tipo == 'admin-ministerio')
        self.client.post(reverse('contas:contexto_atuacao'), {'chave': admin.chave})
        resposta = self.client.get(reverse('configuracao:editar_igreja_config', args=[igreja_primeira.pk]))
        self.assertIn(resposta.status_code, (403, 404))
        igreja_primeira.refresh_from_db()
        self.assertEqual(igreja_primeira.ministerio_id, primeiro.pk)


class CompatibilidadePioneiroMigrationTests(SimpleTestCase):
    @override_settings(MIGRATION_MODULES={})
    def test_catalogo_utiliza_o_mesmo_schema_plano_em_0044_0045_0046(self):
        # Inspeção dos estados: nenhum schema_editor, conexão ou migrate.
        from django.db.migrations.loader import MigrationLoader
        from django.db.migrations.state import ModelState
        loader = MigrationLoader(None)
        esperado = {nome: campo.deconstruct()[1:] for nome, campo in ModelState.from_model(Plano).fields.items()}
        for migration in ('0044_eventostripeprocessado', '0045_alteracaoassinaturapaga', '0046_alteracao_checkout_duravel'):
            with self.subTest(migration=migration):
                estado = loader.project_state([('configuracao', migration)])
                campos = estado.models['configuracao', 'plano'].fields
                self.assertEqual({nome: campo.deconstruct()[1:] for nome, campo in campos.items()}, esperado)
