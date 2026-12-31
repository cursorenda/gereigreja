"""5C2: Departamento é atuação pessoal de leitura, nunca uma concessão."""
from tests.support.pessoa_usuario import (associar_pessoa_usuario_coerente, operador_tecnico_pessoa_usuario_para_teste)

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from configuracao.models import Departamento, DepartamentoMinisterial, DepartamentoVinculo, PerfilUsuario, Plano
from contas import constants as roles
from contas.contexto_atuacao import resolver_contextos_atuacao
from contas.contexto_atuacao_sessao import _TIPOS_INTEGRADOS, contextos_integrados, obter_contexto_atuacao_ativo
from contas.page_permissions import user_can_access_page
from contas.tests import test_contexto_eventos as fixtures
from secretaria.models import Cargo, MembroCargo, Pessoa


class ContextoDepartamentoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        fixtures.ContextoEventosTests.setUpTestData.__func__(cls)
        cls.user.groups.set([Group.objects.get_or_create(name=roles.EQUIPE_MIDIA)[0]])
        cls.user.set_password('department-test-only')
        cls.user.save(update_fields=['password'])
        cls.department = Departamento.objects.get(igreja=cls.church_a, codigo_interno='MISSOES')
        cls.other_department = Departamento.objects.create(igreja=cls.church_a, codigo_interno='TEST_OTHER', nome_exibicao='Outro Departamento')
        cls.binding = DepartamentoVinculo.objects.create(membro=cls.person_a, departamento=cls.department)

    def setUp(self):
        self.client.force_login(self.user)

    def key(self, department=None):
        return f'departamento:departamento:{(department or self.department).pk}'

    def hub(self, department=None):
        return reverse('configuracao:hub_departamento', kwargs={'departamento_id': (department or self.department).pk})

    def keys(self):
        return [ctx.chave for ctx in resolver_contextos_atuacao(self.user) if ctx.tipo == 'departamento']

    def activate(self, department=None):
        response = self.client.post(reverse('contas:contexto_atuacao'), {'chave': self.key(department)})
        self.assertRedirects(response, self.hub(department), fetch_redirect_response=False)
        self.assertEqual(self.client.session['contexto_atuacao'], self.key(department))

    def request(self):
        request = RequestFactory().get('/')
        request.user = get_user_model().objects.get(pk=self.user.pk)
        request.session = dict(self.client.session)
        request.igreja_ativa = self.church_b
        return request

    def add_role(self, role):
        self.user.groups.add(Group.objects.get_or_create(name=role)[0])
        if role == roles.PASTOR_LOCAL:
            from tests.support.pastoral import pastor_explicito_para_teste
            pastor_explicito_para_teste(self.user)

    def test_binding_derives_stable_key_and_parameterized_destination(self):
        context, = contextos_integrados(self.user)
        self.assertEqual(context.chave, self.key())
        self.assertEqual(context.destino_kwargs, {'departamento_id': self.department.pk})
        self.assertEqual(context.url_destino, self.hub())
        context.destino_kwargs['departamento_id'] = self.other_department.pk
        self.assertEqual(context.url_destino, self.hub())
        self.assertIn('Departamento', context.titulo)

    def test_ended_binding_does_not_derive_even_when_end_is_future(self):
        DepartamentoVinculo.objects.filter(pk=self.binding.pk).update(data_fim=timezone.localdate() + timedelta(days=5))
        self.assertEqual(self.keys(), [])

    def test_active_dates_follow_domain_null_end_contract(self):
        DepartamentoVinculo.objects.filter(pk=self.binding.pk).update(data_inicio=timezone.localdate() + timedelta(days=5))
        self.assertEqual(self.keys(), [self.key()])

    def test_inactive_department_does_not_derive(self):
        Departamento.objects.filter(pk=self.department.pk).update(ativo=False)
        self.assertEqual(self.keys(), [])

    def test_ministerial_definition_must_be_active_and_in_same_tenant(self):
        definition = DepartamentoMinisterial.objects.create(ministerio=self.ministry, codigo='TEST_CONTEXT', nome='Definição de teste')
        Departamento.objects.filter(pk=self.department.pk).update(departamento_ministerial=definition)
        self.assertEqual(self.keys(), [self.key()])
        DepartamentoMinisterial.objects.filter(pk=definition.pk).update(ativo=False)
        self.assertEqual(self.keys(), [])
        DepartamentoMinisterial.objects.filter(pk=definition.pk).update(ativo=True, ministerio=self.foreign_ministry)
        self.assertEqual(self.keys(), [])

    def test_incompatible_person_church_binding_does_not_derive(self):
        other = Departamento.objects.get(igreja=self.church_b, codigo_interno='MISSOES')
        DepartamentoVinculo.objects.create(membro=self.person_a, departamento=other)
        self.assertEqual(self.keys(), [self.key()])

    def test_foreign_department_cannot_be_derived_or_opened(self):
        other = Departamento.objects.get(igreja=self.foreign_church, codigo_interno='MISSOES')
        DepartamentoVinculo.objects.create(membro=self.person_a, departamento=other)
        self.activate()
        self.assertEqual(self.keys(), [self.key()])
        self.assertEqual(self.client.get(self.hub(other)).status_code, 404)

    def test_activation_is_minimal_and_preserves_existing_active_church(self):
        self.user.perfil.igrejas_permitidas.add(self.church_b)
        session = self.client.session
        session['igreja_ativa_id'] = self.church_b.pk
        session.save()
        self.client.get(reverse('contas:contexto_atuacao'))
        before = dict(self.client.session)
        self.activate()
        after = dict(self.client.session)
        self.assertEqual(after, {**before, 'contexto_atuacao': self.key()})
        self.assertEqual(self.client.get(self.hub()).status_code, 200)
        self.assertEqual(self.client.session['igreja_ativa_id'], self.church_b.pk)

    def test_two_active_bindings_create_distinct_cards_and_cross_context_is_denied(self):
        DepartamentoVinculo.objects.create(membro=self.person_a, departamento=self.other_department)
        self.assertEqual(set(self.keys()), {self.key(), self.key(self.other_department)})
        self.activate()
        self.assertEqual(self.client.get(self.hub(self.other_department)).status_code, 403)
        self.activate(self.other_department)
        self.assertEqual(self.client.get(self.hub(self.other_department)).status_code, 200)

    def test_department_without_own_binding_is_not_accessible(self):
        self.activate()
        self.assertEqual(self.client.get(self.hub(self.other_department)).status_code, 404)

    def test_single_total_department_context_autoactivates_on_login(self):
        self.client.logout()
        response = self.client.post(reverse('login'), {'username': self.user.username, 'password': 'department-test-only'})
        self.assertRedirects(response, self.hub(), fetch_redirect_response=False)
        self.assertEqual(self.client.session['contexto_atuacao'], self.key())

    def test_multiple_total_contexts_require_normal_selection(self):
        self.add_role(roles.MEMBRO_COMUM)
        self.client.logout()
        response = self.client.post(reverse('login'), {'username': self.user.username, 'password': 'department-test-only'})
        self.assertRedirects(response, reverse('contas:contexto_atuacao'), fetch_redirect_response=False)
        self.assertNotIn('contexto_atuacao', self.client.session)
        selector = self.client.get(reverse('contas:contexto_atuacao'))
        self.assertContains(selector, self.key())
        self.assertContains(selector, f'membro:ministerio:{self.ministry.pk}')
        self.assertContains(selector, 'Pessoal · somente leitura')

    def test_missing_context_on_own_hub_redirects_to_selection(self):
        self.add_role(roles.MEMBRO_COMUM)
        self.assertRedirects(self.client.get(self.hub()), reverse('contas:contexto_atuacao'), fetch_redirect_response=False)
        self.assertEqual(self.client.post(self.hub()).status_code, 405)

    def test_binding_revocation_invalidates_session(self):
        self.activate()
        DepartamentoVinculo.objects.filter(pk=self.binding.pk).update(data_fim=timezone.localdate())
        self.assertEqual(self.client.get(self.hub()).status_code, 404)
        self.assertNotIn('contexto_atuacao', self.client.session)

    def test_user_person_unlink_invalidates_session(self):
        self.activate()
        associar_pessoa_usuario_coerente(Pessoa.objects.get(pk=self.person_a.pk), None, operador=operador_tecnico_pessoa_usuario_para_teste(using=(Pessoa.objects.get(pk=self.person_a.pk))._state.db))
        self.assertEqual(self.client.get(self.hub()).status_code, 404)
        self.assertNotIn('contexto_atuacao', self.client.session)

    def test_department_deactivation_invalidates_session(self):
        self.activate()
        Departamento.objects.filter(pk=self.department.pk).update(ativo=False)
        self.assertEqual(self.client.get(self.hub()).status_code, 404)
        self.assertNotIn('contexto_atuacao', self.client.session)

    def test_tenant_conflict_invalidates_session_without_hub_data(self):
        self.activate()
        PerfilUsuario.objects.filter(user=self.user).update(ministerio=self.foreign_ministry)
        request = self.request()
        self.assertIsNone(obter_contexto_atuacao_ativo(request))
        self.assertNotIn('contexto_atuacao', request.session)

    def test_inactive_user_invalidates_context(self):
        self.activate()
        get_user_model().objects.filter(pk=self.user.pk).update(is_active=False)
        request = self.request()
        self.assertIsNone(obter_contexto_atuacao_ativo(request))
        self.assertNotIn('contexto_atuacao', request.session)

    def test_manipulated_key_is_rejected_and_cannot_open_another_hub(self):
        session = self.client.session
        session['contexto_atuacao'] = self.key(self.other_department)
        session.save()
        self.assertEqual(self.client.get(self.hub(self.other_department)).status_code, 404)
        self.assertNotIn('contexto_atuacao', self.client.session)
        response = self.client.post(reverse('contas:contexto_atuacao'), {'chave': self.key(self.other_department)})
        self.assertRedirects(response, reverse('contas:contexto_atuacao'), fetch_redirect_response=False)

    def test_binding_and_organizational_role_do_not_grant_admin(self):
        admin_group = Group.objects.get_or_create(name=roles.ADMIN_MINISTERIO)[0]
        cargo = Cargo.objects.create(nome='Função organizacional', grupo_permissao=admin_group)
        DepartamentoVinculo.objects.filter(pk=self.binding.pk).update(cargo=cargo)
        before_roles = set(self.user.groups.values_list('pk', flat=True))
        before_cargos = MembroCargo.objects.count()
        self.activate()
        self.assertEqual(self.client.get(self.hub()).status_code, 200)
        self.assertFalse(user_can_access_page(get_user_model().objects.get(pk=self.user.pk), 'configuracoes_sistema'))
        for route in ('configuracao:gestao_departamentos', 'configuracao:gestao_departamentos_ministeriais', 'configuracao:exportar_relatorio_permissions'):
            with self.subTest(route=route):
                self.assertEqual(self.client.post(reverse(route)).status_code, 403)
        self.assertEqual(set(self.user.groups.values_list('pk', flat=True)), before_roles)
        self.assertEqual(MembroCargo.objects.count(), before_cargos)

    def test_accumulated_admin_cannot_escape_department_and_admin_context_still_works(self):
        self.add_role(roles.ADMIN_MINISTERIO)
        self.activate()
        hub = self.client.get(self.hub())
        self.assertEqual(hub.status_code, 200)
        self.assertNotContains(hub, f'href="{reverse("configuracao:gestao_departamentos")}"')
        self.assertNotContains(hub, f'href="{reverse("configuracao:centro_ministerial")}"')
        self.assertTrue(user_can_access_page(get_user_model().objects.get(pk=self.user.pk), 'configuracoes_sistema'))
        for route in ('configuracao:centro_ministerial', 'configuracao:gestao_departamentos', 'configuracao:gestao_departamentos_ministeriais', 'configuracao:exportar_relatorio_permissions'):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(reverse(route)).status_code, 403)
        self.assertEqual(self.client.session['contexto_atuacao'], self.key())
        response = self.client.post(reverse('contas:contexto_atuacao'), {'chave': f'admin-ministerio:ministerio:{self.ministry.pk}'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get(reverse('configuracao:centro_ministerial')).status_code, 200)
        self.assertEqual(self.client.get(self.hub()).status_code, 403)

    def test_accumulated_local_role_cannot_manage_team_from_department(self):
        self.add_role(roles.PASTOR_LOCAL)
        self.activate()
        before = DepartamentoVinculo.objects.count()
        response = self.client.post(reverse('configuracao:gestao_departamentos'), {
            'action': 'adicionar_vinculo_departamento', 'igreja_id': self.church_a.pk,
            'departamento_id': self.department.pk, 'membro_id': self.person_a.pk,
        })
        self.assertEqual(response.status_code, 403)
        self.assertEqual(DepartamentoVinculo.objects.count(), before)


class TodasDestinationsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from tests import test_ebd_context_scope_characterization as ebd_fixtures

        ebd_fixtures.EBDContextScopeCharacterizationTests.setUpTestData.__func__(cls)
        # AUTH N4: church_a deve ser unidade principal inequívoca para que o acúmulo
        # admin+secretario_local gere contexto secretario-local ativável (cobertura do catálogo).
        from configuracao.models import Igreja as _Igreja
        auto_sede = _Igreja.objects.filter(ministerio=cls.ministerio, tipo_igreja='sede').exclude(pk=cls.church_a.pk).first()
        if auto_sede:
            auto_sede.tipo_igreja = 'regional'
            auto_sede.igreja_superior_id = None
            auto_sede.save(update_fields=['tipo_igreja', 'igreja_superior'])
        cls.church_a.tipo_igreja = 'sede'
        cls.church_a.igreja_superior = None
        cls.church_a.save(update_fields=['tipo_igreja', 'igreja_superior'])
        Plano.objects.update(permite_modulo_financeiro=True, permite_modulo_secretaria=True,
                             permite_modulo_eventos=True, permite_modulo_escola_biblica=True)
        cls.teacher.groups.add(*(Group.objects.get_or_create(name=role)[0] for role in (
            roles.ADMIN_MINISTERIO, roles.LIDERANCA_SECRETARIA, roles.LIDERANCA_FINANCEIRA,
            roles.PASTOR_LOCAL, roles.SECRETARIO_LOCAL, roles.TESOUREIRO, roles.MEMBRO_COMUM,
            roles.SUPERINTENDENTE_EBD, roles.SECRETARIA_EBD, roles.EQUIPE_EVENTOS,
        )))
        department = Departamento.objects.get(igreja=cls.church_a, codigo_interno='MISSOES')
        DepartamentoVinculo.objects.create(membro=cls.teacher_person, departamento=department)
        from tests.support.pastoral import pastor_explicito_para_teste
        pastor_explicito_para_teste(cls.teacher, [cls.church_a])

    def test_every_activatable_type_reverses_its_server_defined_destination(self):
        contexts = contextos_integrados(self.teacher)
        self.assertEqual({context.tipo for context in contexts}, set(_TIPOS_INTEGRADOS))
        for context in contexts:
            with self.subTest(kind=context.tipo):
                self.assertEqual(context.url_destino, reverse(context.destino, kwargs=context.destino_kwargs))
                self.assertTrue(context.url_destino.startswith('/'))
