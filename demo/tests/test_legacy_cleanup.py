"""Prefixos não concedem autorização; modo Demo pertence ao tenant."""
from io import StringIO
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from configuracao.templatetags.grupo_tags import apresentacao_contexto_atuacao
from contas.contexto_atuacao import resolver_contextos_atuacao
from contas.contexto_atuacao_enforcement import (
    AcessoComContexto, avaliar_acesso_com_contexto, restringir_acesso_com_contexto,
    resposta_contexto_ministerial,
)
from contas.contexto_atuacao_sessao import ativar_contexto_atuacao
from demo.services import obter_identidade_demonstracao
from escola_biblica.services_escopo import contexto_ebd_ativo, gestao_ebd_permitida
from secretaria.models import Pessoa


class DemoPrefixSecurityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('popular_demo', settings='core.settings_test', stdout=StringIO())
        cls.user = obter_identidade_demonstracao()
        cls.user.username = 'demo_prefix_regression'
        cls.user.save(update_fields=['username'])
        cls.church = Pessoa.objects.get(usuario=cls.user).igreja
        cls.ministry = cls.church.ministerio

    def request(self, tipo=None):
        request = RequestFactory().get('/')
        request.user = self.user
        request.session = {}
        request.igreja_ativa = None
        if tipo:
            ctx = next(c for c in resolver_contextos_atuacao(self.user) if c.tipo == tipo)
            self.assertIsNotNone(ativar_contexto_atuacao(request, ctx.chave))
            request.igreja_ativa = self.church if ctx.igreja_id else None
        return request

    def test_prefix_does_not_skip_missing_context(self):
        self.assertIs(restringir_acesso_com_contexto(self.request(), 'eventos'), AcessoComContexto.SEM_CONTEXTO)

    def test_prefix_does_not_skip_incompatible_context(self):
        self.assertIs(restringir_acesso_com_contexto(self.request('membro'), 'eventos'),
                      AcessoComContexto.CONTEXTO_INCOMPATIVEL)

    def test_prefix_does_not_grant_canonical_policy(self):
        request = self.request()
        request.user = get_user_model().objects.create_user(username='demo_no_roles')
        self.assertIs(avaliar_acesso_com_contexto(request, 'configuracoes_sistema'),
                      AcessoComContexto.NEGADO_PELA_POLICY)

    def test_prefix_does_not_skip_ministerial_guard(self):
        self.assertEqual(resposta_contexto_ministerial(self.request('pastor-local'), navegacional=False).status_code, 403)

    def test_prefix_keeps_professor_context(self):
        self.assertEqual(contexto_ebd_ativo(self.request('professor-ebd')).tipo, 'professor-ebd')

    def test_prefix_cannot_inherit_ebd_management(self):
        self.assertFalse(gestao_ebd_permitida(self.request('professor-ebd')))

    def test_prefix_can_use_real_selector_with_real_bindings(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('contas:contexto_atuacao'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'contas/contexto_atuacao.html')
        self.assertEqual(len(response.context['contextos_atuacao']), 8)

    def test_prefix_displays_real_active_context(self):
        presentation = apresentacao_contexto_atuacao({'request': self.request('secretario-local')})
        self.assertEqual(presentation['ativo'].tipo, 'secretario-local')
        self.assertTrue(presentation['pode_trocar'])

    def test_prefix_cannot_operate_ministerial_automation_from_local_context(self):
        from comunicacao.selectors import obter_automacao_aniversariantes
        from comunicacao.models import AutomacaoAniversariantes
        before = AutomacaoAniversariantes.objects.count()
        with self.assertRaises(PermissionDenied):
            obter_automacao_aniversariantes(ministerio=self.ministry, request=self.request('pastor-local'))
        self.assertEqual(AutomacaoAniversariantes.objects.count(), before)

    def test_prefix_does_not_expand_mural_scope(self):
        from comunicacao.views.mural import _escopo_gestao_avisos
        churches, church_id = _escopo_gestao_avisos(self.request('secretario-local'), self.ministry)
        self.assertEqual(list(churches.values_list('pk', flat=True)), [self.church.pk])
        self.assertEqual(church_id, self.church.pk)

    def test_prefix_without_context_cannot_manage_mural(self):
        from comunicacao.views.mural import _escopo_gestao_avisos
        with self.assertRaises(PermissionDenied):
            _escopo_gestao_avisos(self.request(), self.ministry)

    def test_demo_tenant_blocks_django_admin_without_prefix(self):
        request = self.request()
        request.user.username = 'neutral_staff'
        request.user.is_staff = True
        self.assertFalse(admin.site.has_permission(request))

    def test_normal_tenant_staff_prefix_is_not_demo_restricted(self):
        from configuracao.models import Ministerio, PerfilUsuario
        user = get_user_model().objects.create_user(username='demo_normal_staff', is_staff=True)
        ministry = Ministerio.objects.create(nome_fantasia='Normal', administrador_principal=user, is_demo=False)
        PerfilUsuario.objects.create(user=user, ministerio=ministry)
        request = self.request()
        request.user = user
        self.assertTrue(admin.site.has_permission(request))

    def test_prefix_member_context_cannot_read_other_person_detail(self):
        self.client.force_login(self.user)
        ctx = next(c for c in resolver_contextos_atuacao(self.user) if c.tipo == 'membro')
        self.client.post(reverse('contas:contexto_atuacao'), {'chave': ctx.chave})
        other = Pessoa.objects.exclude(usuario=self.user).first()
        response = self.client.get(reverse('secretaria:detalhe_membro', args=[other.pk]))
        self.assertEqual(response.status_code, 403)

    def activate_client(self, tipo):
        self.client.force_login(self.user)
        ctx = next(c for c in resolver_contextos_atuacao(self.user) if c.tipo == tipo)
        self.client.post(reverse('contas:contexto_atuacao'), {'chave': ctx.chave})

    def test_prefix_local_context_cannot_read_other_church_person(self):
        self.activate_client('secretario-local')
        other = Pessoa.objects.exclude(igreja=self.church).first()
        response = self.client.get(reverse('secretaria:detalhe_membro', args=[other.pk]))
        self.assertEqual(response.status_code, 404)

    def test_prefix_local_communication_home_does_not_prepare_ministerial_automation(self):
        from comunicacao.models import AutomacaoAniversariantes
        self.activate_client('secretario-local')
        before = AutomacaoAniversariantes.objects.count()
        response = self.client.get(reverse('comunicacao:home'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(AutomacaoAniversariantes.objects.count(), before)

    def test_prefix_professor_cannot_use_structural_ebd_views(self):
        from escola_biblica.models import Turma
        self.activate_client('professor-ebd')
        turma = Turma.objects.get(membros__usuario=self.user)
        before = Turma.objects.count()
        for name, args in (('turma_create', []), ('turma_edit', [turma.pk]), ('turma_delete', [turma.pk])):
            for method in ('get', 'post'):
                response = getattr(self.client, method)(reverse('escola_biblica:' + name, args=args))
                self.assertEqual(response.status_code, 403)
        self.assertEqual(Turma.objects.count(), before)


class TenantReleaseParityTests(TestCase):
    """Os dois tenants usam as mesmas policies; só as restrições Demo diferem."""

    @classmethod
    def setUpTestData(cls):
        from configuracao.models import AssinaturaMinisterio, Igreja, Ministerio, Plano
        from contas.services_contextos import preparar_vinculos_contextos
        from demo.services import DEMO_CONTEXT_TYPES

        call_command('popular_demo', settings='core.settings_test', stdout=StringIO())
        cls.demo = obter_identidade_demonstracao()
        owner = get_user_model().objects.create_user(username='release-normal-owner')
        ministry = Ministerio.objects.create(nome_fantasia='RELEASE NORMAL', administrador_principal=owner, ativo=True)
        church = Igreja.objects.get(ministerio=ministry)
        plan = Plano.objects.create(nome='ministerio', permite_modulo_comunicacao=True)
        AssinaturaMinisterio.objects.create(
            ministerio=ministry, plano=plan, status='ativa', data_inicio=timezone.now(),
            data_fim=timezone.now() + timedelta(days=30),
        )
        cls.normal = get_user_model().objects.create_user(username='release-normal-operator')
        preparar_vinculos_contextos(usuario=cls.normal, igreja=church, tipos=DEMO_CONTEXT_TYPES,
                                   operador=owner, dataset_pastoral='test-fixture')

    def users(self):
        return (self.demo, self.normal)

    def request(self, user, tipo=None):
        request = RequestFactory().get('/')
        request.user = user
        request.session = {}
        request.igreja_ativa = None
        if tipo:
            context = next(c for c in resolver_contextos_atuacao(user) if c.tipo == tipo)
            self.assertIsNotNone(ativar_contexto_atuacao(request, context.chave))
            request.igreja_ativa = Pessoa.objects.get(usuario=user).igreja if context.igreja_id else None
        return request

    def activate(self, user, tipo):
        self.client.force_login(user)
        context = next(c for c in resolver_contextos_atuacao(user) if c.tipo == tipo)
        response = self.client.post(reverse('contas:contexto_atuacao'), {'chave': context.chave})
        self.assertRedirects(response, context.url_destino, fetch_redirect_response=False)
        return context

    def test_real_contexts_and_general_guards_match_between_tenants(self):
        from demo.services import DEMO_CONTEXT_TYPES
        for user in self.users():
            with self.subTest(demo=user.perfil.ministerio.is_demo):
                self.assertEqual({c.tipo for c in resolver_contextos_atuacao(user)}, DEMO_CONTEXT_TYPES)
                for tipo, page in (('secretario-local', 'dashboard_secretaria'), ('tesoureiro', 'financeiro'),
                                   ('professor-ebd', 'escola_biblica_professor')):
                    self.assertIs(avaliar_acesso_com_contexto(self.request(user, tipo), page),
                                  AcessoComContexto.PERMITIDO)
                self.assertIs(avaliar_acesso_com_contexto(self.request(user, 'tesoureiro'), 'eventos'),
                              AcessoComContexto.CONTEXTO_INCOMPATIVEL)
                self.assertIs(avaliar_acesso_com_contexto(self.request(user), 'eventos'),
                              AcessoComContexto.SEM_CONTEXTO)

    def test_communication_local_scope_and_automation_guard_match(self):
        from comunicacao.models import AutomacaoAniversariantes
        from comunicacao.selectors import obter_automacao_aniversariantes
        from comunicacao.views.mural import _escopo_gestao_avisos
        for user in self.users():
            with self.subTest(demo=user.perfil.ministerio.is_demo):
                request = self.request(user, 'secretario-local')
                churches, church_id = _escopo_gestao_avisos(request, user.perfil.ministerio)
                self.assertEqual(list(churches.values_list('pk', flat=True)), [church_id])
                self.assertEqual(church_id, request.igreja_ativa.pk)
                before = AutomacaoAniversariantes.objects.count()
                with self.assertRaises(PermissionDenied):
                    obter_automacao_aniversariantes(ministerio=user.perfil.ministerio, request=request)
                self.activate(user, 'secretario-local')
                self.assertIs(avaliar_acesso_com_contexto(request, 'comunicacao'), AcessoComContexto.PERMITIDO)
                self.assertEqual(self.client.get(reverse('comunicacao:home')).status_code, 200)
                self.assertEqual(AutomacaoAniversariantes.objects.count(), before)

    def test_professor_ui_and_backend_match_in_both_tenants(self):
        from escola_biblica.models import Turma
        for user in self.users():
            with self.subTest(demo=user.perfil.ministerio.is_demo):
                self.activate(user, 'professor-ebd')
                response = self.client.get(reverse('escola_biblica:turma_list'))
                self.assertEqual(response.status_code, 200)
                self.assertFalse(response.context['pode_gerenciar_turmas'])
                self.assertFalse(response.context['pode_excluir_turmas'])
                self.assertEqual({t.pk for t in response.context['turmas']},
                                 set(Turma.objects.filter(membros__usuario=user).values_list('pk', flat=True)))
                self.assertEqual(self.client.post(reverse('escola_biblica:turma_create')).status_code, 403)

    def test_secretary_display_and_person_isolation_match(self):
        for user in self.users():
            with self.subTest(demo=user.perfil.ministerio.is_demo):
                self.activate(user, 'secretario-local')
                response = self.client.get(reverse('secretaria:index'))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context['contexto_atuacao_atual'].tipo, 'secretario-local')
                self.assertEqual(b'id="demo-banner"' in response.content, user.perfil.ministerio.is_demo)
                other = self.normal if user.pk == self.demo.pk else self.demo
                person = Pessoa.objects.get(usuario=other)
                self.assertEqual(self.client.get(reverse('secretaria:detalhe_membro', args=[person.pk])).status_code, 404)

    def test_django_admin_restriction_uses_only_demo_tenant(self):
        for user in self.users():
            with self.subTest(demo=user.perfil.ministerio.is_demo):
                request = self.request(user)
                request.user.is_staff = True  # Apenas o objeto da requisição; nenhuma escrita.
                self.assertEqual(admin.site.has_permission(request), not user.perfil.ministerio.is_demo)

    def test_billing_restriction_does_not_reach_normal_tenant(self):
        from configuracao.models import Ministerio
        for user in self.users():
            with self.subTest(demo=user.perfil.ministerio.is_demo):
                Ministerio.objects.filter(pk=user.perfil.ministerio_id).update(stripe_customer_id='cus_release_test')
                self.activate(user, 'admin-ministerio')
                with patch('configuracao.views.stripe.billing_portal.Session.create',
                           return_value=SimpleNamespace(url='https://example.invalid/billing')) as provider:
                    response = self.client.get(reverse('configuracao:billing_portal'))
                if user.perfil.ministerio.is_demo:
                    self.assertEqual(response.status_code, 403)
                    provider.assert_not_called()
                else:
                    self.assertEqual(response.status_code, 302)
                    self.assertEqual(response.url, 'https://example.invalid/billing')
                    provider.assert_called_once()

    def test_member_context_cannot_gain_administration_in_either_tenant(self):
        for user in self.users():
            with self.subTest(demo=user.perfil.ministerio.is_demo):
                self.activate(user, 'membro')
                self.assertEqual(self.client.get(reverse('configuracao:centro_ministerial')).status_code, 403)
