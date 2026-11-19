"""B5B1: derivação real, sessão e interseção de atuação nas superfícies EBD."""
from tests.support.pessoa_usuario import (associar_pessoa_usuario_coerente, operador_tecnico_pessoa_usuario_para_teste)

from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.test import RequestFactory, TestCase
from django.urls import reverse

from contas.constants import ADMIN_MINISTERIO, MEMBRO_COMUM, PROFESSOR_EBD, SECRETARIA_EBD, SUPERINTENDENTE_EBD
from contas.contexto_atuacao import cargo_e_funcao_docente_ebd, resolver_contextos_atuacao
from contas.contexto_atuacao_sessao import obter_contexto_atuacao_ativo
from contas.page_permissions import user_can_access_page
from escola_biblica.forms import AlunoForm
from escola_biblica.models import Aluno, Classe, Licao, PeriodoEBD, Turma
from escola_biblica.services_permissoes import usuario_pode_gerenciar_ebd
from secretaria.models import Cargo, MembroCargo
from tests import test_ebd_context_scope_characterization as fixtures


class ContextoEBDTests(TestCase):
    setUpTestData = classmethod(fixtures.EBDContextScopeCharacterizationTests.setUpTestData.__func__)

    def setUp(self):
        cache.clear()
        self.client.force_login(self.teacher)

    def tearDown(self):
        cache.clear()

    def keys(self, user):
        return [ctx.chave for ctx in resolver_contextos_atuacao(user) if ctx.tipo.endswith('-ebd')]

    def add_role(self, user, role):
        user.groups.add(Group.objects.get_or_create(name=role)[0])

    def select(self, user, kind, church=None):
        church = church or self.church_a
        self.client.force_login(user)
        key = f'{kind}:igreja:{church.pk}'
        response = self.client.post(reverse('contas:contexto_atuacao'), {'chave': key})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.session['contexto_atuacao'], key)
        self.assertEqual(self.client.session['igreja_ativa_id'], church.pk)
        return key

    def request(self, user, key):
        request = RequestFactory().get('/')
        request.user = get_user_model().objects.get(pk=user.pk)
        request.session = {'contexto_atuacao': key, 'igreja_ativa_id': self.church_a.pk}
        request.igreja_ativa = self.church_a
        return request

    def test_manager_sources_require_exact_role_and_explicit_church(self):
        self.add_role(self.manager, SUPERINTENDENTE_EBD)
        self.assertEqual(self.keys(self.manager), [
            f'superintendente-ebd:igreja:{self.church_a.pk}',
            f'secretaria-ebd:igreja:{self.church_a.pk}',
        ])
        self.assertEqual(self.keys(self.empty_manager), [])
        self.add_role(self.empty_manager, SUPERINTENDENTE_EBD)
        self.assertEqual(self.keys(self.empty_manager), [])

    def test_professor_requires_person_cargo_and_turma_not_group(self):
        self.assertEqual(self.keys(self.teacher), [f'professor-ebd:igreja:{self.church_a.pk}'])
        self.add_role(self.empty_manager, PROFESSOR_EBD)
        self.empty_manager.perfil.igrejas_permitidas.add(self.church_a)
        self.assertFalse(any(key.startswith('professor-ebd:') for key in self.keys(self.empty_manager)))
        self.turma_a.membros.clear()
        self.assertEqual(self.keys(self.teacher), [])

    def test_real_teaching_binding_does_not_require_professor_group_when_policy_allows(self):
        self.teacher.groups.clear()
        self.add_role(self.teacher, MEMBRO_COMUM)
        self.assertEqual(self.keys(self.teacher), [f'professor-ebd:igreja:{self.church_a.pk}'])

    def test_ended_cargo_removes_context_and_invalidates_session(self):
        key = self.select(self.teacher, 'professor-ebd')
        MembroCargo.objects.filter(membro=self.teacher_person).update(data_fim=date.today())
        self.assertEqual(self.keys(self.teacher), [])
        self.assertIsNone(obter_contexto_atuacao_ativo(self.request(self.teacher, key)))

    def test_multiple_valid_turmas_deduplicate_by_church(self):
        self.other_turma_a.membros.add(self.teacher_person)
        third = Turma.objects.create(nome='THIRD TEACHING CLASS', igreja=self.church_a, classe=self.classe_a, ano_letivo=self.year)
        third.membros.add(self.teacher_person)
        self.assertEqual(self.keys(self.teacher), [f'professor-ebd:igreja:{self.church_a.pk}'])

    def test_generic_ebd_cargo_does_not_create_professor_context(self):
        MembroCargo.objects.filter(membro=self.teacher_person).update(data_fim=date.today())
        cargo = Cargo.objects.create(nome='Apoio EBD', is_ebd=True)
        MembroCargo.objects.create(membro=self.teacher_person, cargo=cargo, data_inicio=date.today())
        self.assertEqual(self.keys(self.teacher), [])

    def test_support_cargo_mentioning_professor_does_not_create_professor_context(self):
        """Gate: cargo de apoio não deve ser promovido a docência pelo substring."""
        MembroCargo.objects.filter(membro=self.teacher_person).update(data_fim=date.today())
        cargo = Cargo.objects.create(nome='Auxiliar administrativo do professor EBD', is_ebd=True)
        MembroCargo.objects.create(membro=self.teacher_person, cargo=cargo, data_inicio=date.today())
        self.assertEqual(self.keys(self.teacher), [])

    def test_closed_teaching_names_accept_only_existing_roles_after_normalization(self):
        for nome in ('Professor EBD', 'Professor de Escola Dominical', '  PROFESSOR   ebd  '):
            with self.subTest(nome=nome):
                Cargo.objects.filter(pk=self.cargo.pk).update(nome=nome)
                self.assertTrue(cargo_e_funcao_docente_ebd(Cargo.objects.get(pk=self.cargo.pk)))
                self.assertEqual(self.keys(self.teacher), [f'professor-ebd:igreja:{self.church_a.pk}'])
        self.assertFalse(cargo_e_funcao_docente_ebd(Cargo(nome='Professor EBD', is_ebd=False)))

    def test_support_coordination_retirement_and_visiting_labels_are_not_teaching(self):
        MembroCargo.objects.filter(membro=self.teacher_person).update(data_fim=date.today())
        cargo = Cargo.objects.create(nome='Auxiliar do Professor', is_ebd=True)
        MembroCargo.objects.create(membro=self.teacher_person, cargo=cargo, data_inicio=date.today())
        for nome in (
            'Auxiliar do Professor', 'Auxiliar administrativo do professor EBD',
            'Coordenador de Professores', 'Assistente do Professor',
            'Professor aposentado', 'Professor visitante', 'Secretário EBD',
        ):
            with self.subTest(nome=nome):
                Cargo.objects.filter(pk=cargo.pk).update(nome=nome)
                self.assertFalse(cargo_e_funcao_docente_ebd(Cargo.objects.get(pk=cargo.pk)))
                self.assertEqual(self.keys(self.teacher), [])

    def test_revoked_teacher_with_only_support_role_invalidates_session_and_cache(self):
        key = self.select(self.teacher, 'professor-ebd')
        self.assertEqual(self.client.get(reverse('escola_biblica:dashboard')).status_code, 200)
        cargo = Cargo.objects.create(nome='Auxiliar administrativo do professor EBD', is_ebd=True)
        MembroCargo.objects.create(membro=self.teacher_person, cargo=cargo, data_inicio=date.today())
        MembroCargo.objects.filter(membro=self.teacher_person, cargo=self.cargo).update(data_fim=date.today())
        self.assertEqual(self.keys(self.teacher), [])
        self.assertIsNone(obter_contexto_atuacao_ativo(self.request(self.teacher, key)))
        response = self.client.get(reverse('escola_biblica:dashboard'))
        self.assertRedirects(response, reverse('contas:contexto_atuacao'), fetch_redirect_response=False)
        self.assertNotIn('contexto_atuacao', self.client.session)

    def test_incompatible_cross_church_teaching_never_creates_second_context(self):
        self.teacher.perfil.igrejas_permitidas.add(self.church_b)
        self.turma_b.membros.add(self.teacher_person)
        self.assertEqual(self.keys(self.teacher), [f'professor-ebd:igreja:{self.church_a.pk}'])
        self.select(self.teacher, 'professor-ebd')
        response = self.client.get(reverse('escola_biblica:turma_list'))
        self.assertEqual({turma.pk for turma in response.context['turmas']}, {self.turma_a.pk})
        self.turma_a.membros.clear()
        self.assertEqual(self.keys(self.teacher), [])

    def test_ambiguous_or_foreign_turma_never_produces_professor_context(self):
        self.turma_a.membros.clear()
        self.foreign_turma.membros.add(self.teacher_person)
        self.teacher.perfil.igrejas_permitidas.add(self.foreign_church)
        self.assertEqual(self.keys(self.teacher), [])

    def test_revoked_manager_group_or_church_invalidates_context(self):
        self.add_role(self.manager, SUPERINTENDENTE_EBD)
        super_key = f'superintendente-ebd:igreja:{self.church_a.pk}'
        self.manager.groups.remove(Group.objects.get(name=SUPERINTENDENTE_EBD))
        self.assertIsNone(obter_contexto_atuacao_ativo(self.request(self.manager, super_key)))
        secretary_key = f'secretaria-ebd:igreja:{self.church_a.pk}'
        self.manager.perfil.igrejas_permitidas.clear()
        self.assertIsNone(obter_contexto_atuacao_ativo(self.request(self.manager, secretary_key)))

    def test_person_relation_revocation_invalidates_professor(self):
        associar_pessoa_usuario_coerente(self.teacher_person, None, operador=operador_tecnico_pessoa_usuario_para_teste(using=(self.teacher_person)._state.db))
        self.assertEqual(self.keys(self.teacher), [])

    def test_disabled_user_ministry_or_policy_revokes_context(self):
        get_user_model().objects.filter(pk=self.teacher.pk).update(is_active=False)
        self.assertEqual(self.keys(self.teacher), [])
        get_user_model().objects.filter(pk=self.teacher.pk).update(is_active=True)
        with patch('contas.contexto_atuacao.user_can_access_page', return_value=False):
            self.assertEqual(self.keys(self.teacher), [])
        self.ministerio.ativo = False
        self.ministerio.save(update_fields=['ativo'])
        self.assertEqual(self.keys(self.teacher), [])

    def test_local_activation_syncs_church_and_changes_invalidate(self):
        self.add_role(self.teacher, SUPERINTENDENTE_EBD)
        self.teacher.perfil.igrejas_permitidas.add(self.church_b)
        for kind in ('professor-ebd', 'superintendente-ebd'):
            self.select(self.teacher, kind)
            response = self.client.post(reverse('configuracao:set_active_church'), {'igreja_id': self.church_b.pk})
            self.assertIn(response.status_code, (200, 302))
            self.assertNotIn('contexto_atuacao', self.client.session)
        self.select(self.manager, 'secretaria-ebd')
        response = self.client.post(reverse('configuracao:set_active_church'), {'igreja_id': ''})
        self.assertIn(response.status_code, (200, 302))
        self.assertNotIn('contexto_atuacao', self.client.session)

    def test_single_professor_context_autoactivates_at_login(self):
        self.assertEqual(len(resolver_contextos_atuacao(self.teacher)), 1)
        self.teacher.set_password('b5b1-test')
        self.teacher.save(update_fields=['password'])
        self.client.logout()
        response = self.client.post(reverse('contas:login'), {'username': self.teacher.username, 'password': 'b5b1-test'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.session['contexto_atuacao'], f'professor-ebd:igreja:{self.church_a.pk}')
        self.assertEqual(self.client.session['igreja_ativa_id'], self.church_a.pk)

    def test_multiple_contexts_require_selection_and_deny_mutation_without_context(self):
        self.add_role(self.teacher, SUPERINTENDENTE_EBD)
        self.add_role(self.teacher, ADMIN_MINISTERIO)
        self.assertEqual(len(resolver_contextos_atuacao(self.teacher)), 3)
        self.assertRedirects(self.client.get(reverse('escola_biblica:dashboard')), reverse('contas:contexto_atuacao'), fetch_redirect_response=False)
        before = (Turma.objects.count(), Licao.objects.count())
        self.assertEqual(self.client.post(reverse('escola_biblica:turma_create'), {}).status_code, 403)
        with patch('escola_biblica.views.auto_sync_ebd_periodos_e_licoes') as sync:
            self.assertEqual(self.client.post(reverse('escola_biblica:chamada_presenca', args=[self.turma_a.pk]), {}).status_code, 403)
        sync.assert_not_called()
        self.assertEqual(before, (Turma.objects.count(), Licao.objects.count()))
        response = self.client.get(reverse('escola_biblica:get_professor_nome'), {'turma_id': self.turma_a.pk})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(response.has_header('Location'))

    def test_professor_context_intersects_admin_and_superintendent_without_changing_policy(self):
        for role in (SUPERINTENDENTE_EBD, ADMIN_MINISTERIO):
            with self.subTest(role=role):
                self.add_role(self.teacher, role)
                self.select(self.teacher, 'professor-ebd')
                self.assertTrue(usuario_pode_gerenciar_ebd(get_user_model().objects.get(pk=self.teacher.pk)))
                self.assertTrue(user_can_access_page(get_user_model().objects.get(pk=self.teacher.pk), 'escola_biblica'))
                dashboard = self.client.get(reverse('escola_biblica:dashboard'))
                self.assertEqual(dashboard.status_code, 200)
                self.assertEqual(set(dashboard.context['turmas'].values_list('pk', flat=True)), {self.turma_a.pk})
                self.assertEqual(dashboard.context['total_alunos'], 1)
                self.assertEqual(dashboard.context['total_classes'], 1)
                denied = self.client.get(reverse('escola_biblica:get_professor_nome'), {'turma_id': self.turma_a.pk})
                self.assertEqual(denied.status_code, 403)

    def test_superintendent_context_sees_only_its_church_and_blocks_ministerial_escape(self):
        self.add_role(self.teacher, SUPERINTENDENTE_EBD)
        self.add_role(self.teacher, ADMIN_MINISTERIO)
        self.teacher.perfil.igrejas_permitidas.add(self.church_b)
        self.select(self.teacher, 'superintendente-ebd')
        dashboard = self.client.get(reverse('escola_biblica:dashboard'))
        self.assertEqual(set(dashboard.context['turmas'].values_list('pk', flat=True)), {self.turma_a.pk, self.other_turma_a.pk})
        for turma in (self.turma_b, self.foreign_turma):
            self.assertEqual(self.client.get(reverse('escola_biblica:chamada_presenca', args=[turma.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('configuracao:centro_ministerial')).status_code, 403)
        self.select(self.teacher, 'professor-ebd')
        self.assertEqual(self.client.get(reverse('configuracao:centro_ministerial')).status_code, 403)

    def test_secretary_cannot_use_superintendent_only_actions_with_accumulated_role(self):
        self.add_role(self.manager, SUPERINTENDENTE_EBD)
        empty = Turma.objects.create(nome='EXCLUSIVE ACTION', igreja=self.church_a, classe=self.classe_a, ano_letivo=self.year)
        self.select(self.manager, 'secretaria-ebd')
        self.assertEqual(self.client.get(reverse('escola_biblica:dashboard')).status_code, 200)
        period = PeriodoEBD.objects.get(ano_letivo=self.year, data_inicio__lte=date.today(), data_fim__gte=date.today())
        closing_url = reverse('escola_biblica:fechamento_periodo', args=[period.pk])
        self.assertEqual(self.client.get(closing_url).status_code, 403)
        self.assertEqual(self.client.post(closing_url, {}).status_code, 403)
        self.assertEqual(self.client.post(reverse('escola_biblica:turma_delete', args=[empty.pk])).status_code, 403)
        self.assertTrue(Turma.objects.filter(pk=empty.pk).exists())
        self.select(self.manager, 'superintendente-ebd')
        self.assertEqual(self.client.get(closing_url).status_code, 200)
        self.assertEqual(self.client.post(reverse('escola_biblica:turma_delete', args=[empty.pk])).status_code, 302)
        self.assertFalse(Turma.objects.filter(pk=empty.pk).exists())

    def test_context_denial_cannot_autosync_other_teacher_turma(self):
        self.add_role(self.teacher, SUPERINTENDENTE_EBD)
        self.select(self.teacher, 'professor-ebd')
        self.assertFalse(Licao.objects.exists())
        self.assertEqual(self.client.get(reverse('escola_biblica:chamada_presenca', args=[self.other_turma_a.pk])).status_code, 404)
        self.assertFalse(Licao.objects.exists())

    def test_cache_and_menus_do_not_reuse_manager_dashboard_in_professor_context(self):
        self.add_role(self.teacher, SUPERINTENDENTE_EBD)
        self.add_role(self.teacher, SECRETARIA_EBD)
        self.select(self.teacher, 'superintendente-ebd')
        managerial = self.client.get(reverse('escola_biblica:dashboard'))
        self.assertContains(managerial, self.other_turma_a.nome)
        self.assertContains(managerial, reverse('escola_biblica:gerar_cronograma_wizard'))
        self.select(self.teacher, 'professor-ebd')
        teacher = self.client.get(reverse('escola_biblica:dashboard'))
        self.assertNotContains(teacher, self.other_turma_a.nome)
        self.assertNotContains(teacher, reverse('escola_biblica:gerar_cronograma_wizard'))
        self.assertNotContains(teacher, reverse('escola_biblica:relatorio_ebd_dia'))
        self.assertNotContains(teacher, reverse('escola_biblica:dashboard_graficos'))
        self.assertContains(teacher, 'ESCOLA DOMINICAL')
        self.assertEqual(self.client.get(reverse('escola_biblica:gerar_cronograma_wizard')).status_code, 403)
        self.select(self.teacher, 'superintendente-ebd')
        managerial_again = self.client.get(reverse('escola_biblica:dashboard'))
        self.assertContains(managerial_again, self.other_turma_a.nome)
        self.assertContains(managerial_again, reverse('escola_biblica:gerar_cronograma_wizard'))
        self.select(self.teacher, 'secretaria-ebd')
        secretary = self.client.get(reverse('escola_biblica:dashboard'))
        self.assertContains(secretary, self.other_turma_a.nome)
        self.assertNotContains(secretary, '>Fechar período<')

    def test_destinations_and_cross_church_tenant_denials_for_all_ebd_types(self):
        self.add_role(self.teacher, SUPERINTENDENTE_EBD)
        self.add_role(self.teacher, SECRETARIA_EBD)
        self.add_role(self.teacher, ADMIN_MINISTERIO)
        self.teacher.perfil.igrejas_permitidas.add(self.church_b)
        for kind in ('professor-ebd', 'superintendente-ebd', 'secretaria-ebd'):
            with self.subTest(kind=kind):
                key = f'{kind}:igreja:{self.church_a.pk}'
                context = next(ctx for ctx in resolver_contextos_atuacao(self.teacher) if ctx.chave == key)
                expected = reverse('escola_biblica:turma_list' if kind == 'professor-ebd' else 'escola_biblica:dashboard')
                self.assertEqual(reverse(context.destino), expected)
                self.client.force_login(self.teacher)
                response = self.client.post(reverse('contas:contexto_atuacao'), {'chave': key})
                self.assertEqual(response['Location'], expected)
                for turma in (self.turma_b, self.foreign_turma):
                    self.assertEqual(self.client.get(reverse('escola_biblica:chamada_presenca', args=[turma.pk])).status_code, 404)
                self.assertEqual(self.client.get(reverse('configuracao:centro_ministerial')).status_code, 403)

    def test_manipulated_contexts_never_grant_binding(self):
        self.client.force_login(self.empty_manager)
        for kind in ('professor-ebd', 'superintendente-ebd'):
            session = self.client.session
            session.update({'contexto_atuacao': f'{kind}:igreja:{self.church_a.pk}', 'igreja_ativa_id': self.church_a.pk})
            session.save()
            response = self.client.post(reverse('escola_biblica:turma_create'), {})
            self.assertEqual(response.status_code, 403)
            self.assertNotIn('contexto_atuacao', self.client.session)

    def test_forms_and_history_intersect_professor_context_with_accumulated_admin(self):
        self.add_role(self.teacher, ADMIN_MINISTERIO)
        key = self.select(self.teacher, 'professor-ebd')
        form = AlunoForm(request=self.request(self.teacher, key))
        self.assertEqual(set(form.fields['turma'].queryset.values_list('pk', flat=True)), {self.turma_a.pk})
        _, destination = self.aluno_a.transferir_para(self.other_turma_a, usuario_responsavel=self.manager)
        response = self.client.get(reverse('escola_biblica:aluno_historico_consolidado', args=[self.aluno_a.pk]))
        self.assertEqual(response.context['total_matriculas'], 1)
        self.assertNotContains(response, self.other_turma_a.nome)
        self.assertRedirects(
            self.client.get(reverse('escola_biblica:aluno_historico_consolidado', args=[destination.pk])),
            reverse('escola_biblica:aluno_list'), fetch_redirect_response=False,
        )
