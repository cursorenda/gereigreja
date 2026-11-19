from tests.support.pessoa_usuario import (
    forcar_divergencia_pessoa_usuario_para_teste,
)
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase
from django.utils import timezone

from configuracao.models import Igreja, Ministerio, PerfilUsuario
from contas.constants import ADMIN_MINISTERIO
from contas.contexto_atuacao import resolver_contextos_atuacao
from contas.tests.test_pastoral_transition import PastoralTransitionFixture
from secretaria.models import Pessoa, PessoaUsuarioVinculo, ResponsabilidadePastoral, ReconciliacaoPastoralIdentidade, ReconciliacaoPastoralIgreja
from secretaria.services_baseline_pessoa_usuario import analisar_baseline_pessoa_usuario, registrar_baseline_pessoa_usuario
from secretaria.services_pessoa_usuario import associar_usuario_a_pessoa, desvincular_usuario_da_pessoa


class BaselinePessoaUsuarioTests(PastoralTransitionFixture, TestCase):
    person = PastoralTransitionFixture.person_legacy
    def register(self, person=None, operator=None, reason='Estado observado na transição'):
        return registrar_baseline_pessoa_usuario(person or self.pessoa, operator or self.owner, reason)

    def test_legacy_user_revision_one_at_observation_time(self):
        before = Pessoa.objects.values().get(pk=self.pessoa.pk)
        start = timezone.now()
        link = self.register()
        end = timezone.now()
        self.assertEqual((link.pessoa_id, link.usuario_id, link.revisao), (self.pessoa.pk, self.user.pk, 1))
        self.assertLessEqual(start, link.inicio)
        self.assertLessEqual(link.inicio, end)
        self.assertNotEqual(link.inicio, self.user.date_joined)
        self.assertEqual(Pessoa.objects.values().get(pk=self.pessoa.pk), before)

    def test_null_only_for_explicit_person(self):
        selected, unselected = self.person(), self.person()
        self.assertEqual(analisar_baseline_pessoa_usuario(selected).estado, 'NO_USER')
        link = self.register(selected)
        self.assertIsNone(link.usuario_id)
        self.assertEqual(link.revisao, 1)
        self.assertFalse(PessoaUsuarioVinculo.objects.filter(pessoa=unselected).exists())

    def test_existing_history_rejected_even_for_same_state(self):
        self.register()
        self.assertEqual(analisar_baseline_pessoa_usuario(self.pessoa).estado, 'ALREADY_HAS_HISTORY')
        with self.assertRaisesMessage(ValidationError, 'ALREADY_HAS_HISTORY'):
            self.register()
        self.assertEqual(PessoaUsuarioVinculo.objects.count(), 1)

    def test_closed_history_without_current_rejected(self):
        link = self.register()
        link.fim, link.encerrado_por = timezone.now(), self.owner
        link.save()
        self.assertEqual(analisar_baseline_pessoa_usuario(self.pessoa).estado, 'INCONSISTENT')
        with self.assertRaisesMessage(ValidationError, 'INCONSISTENT'):
            self.register()

    def test_projection_conflict_rejected_without_repair(self):
        link = self.register()
        forcar_divergencia_pessoa_usuario_para_teste(Pessoa.objects.get(pk=self.pessoa.pk), usuario=None)
        self.assertEqual(analisar_baseline_pessoa_usuario(self.pessoa).estado, 'PROJECTION_CONFLICT')
        with self.assertRaisesMessage(ValidationError, 'PROJECTION_CONFLICT'):
            self.register()
        self.pessoa.refresh_from_db()
        self.assertIsNone(self.pessoa.usuario_id)
        link.refresh_from_db()
        self.assertEqual(link.usuario_id, self.user.pk)

    def test_user_current_in_other_history_rejected(self):
        other = self.person()
        PessoaUsuarioVinculo.objects.create(pessoa=other, usuario=self.user, revisao=1, criado_por=self.owner, motivo='Outra geração')
        self.assertEqual(analisar_baseline_pessoa_usuario(self.pessoa).estado, 'USER_CONFLICT')
        with self.assertRaisesMessage(ValidationError, 'USER_CONFLICT'):
            self.register()
        self.assertFalse(PessoaUsuarioVinculo.objects.filter(pessoa=self.pessoa).exists())

    def test_failure_after_insert_rolls_back_baseline(self):
        create = PessoaUsuarioVinculo.objects.create

        def insert_then_fail(**kwargs):
            create(**kwargs)
            raise IntegrityError('forced after baseline insert')

        before = Pessoa.objects.values().get(pk=self.pessoa.pk)
        with patch('secretaria.services_baseline_pessoa_usuario.PessoaUsuarioVinculo.objects.create', side_effect=insert_then_fail):
            with self.assertRaises(ValidationError):
                self.register()
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())
        self.assertEqual(Pessoa.objects.values().get(pk=self.pessoa.pk), before)

    def test_authorship_reason_and_origin(self):
        link = self.register(reason='Observação deliberada')
        self.assertEqual((link.criado_por_id, link.motivo, link.origem), (self.owner.pk, 'Observação deliberada', 'BASELINE'))
        self.assertIsNone(link.encerrado_por_id)
        self.assertIsNone(link.fim)

    def test_blank_reason_rejected(self):
        for reason in ('', '  ', None):
            with self.subTest(reason=reason), self.assertRaises(ValidationError):
                self.register(reason=reason)
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())

    def test_normal_service_still_rejects_untracked_legacy(self):
        for operation in (
            lambda: associar_usuario_a_pessoa(self.pessoa, self.user, self.owner, 'Normal'),
            lambda: desvincular_usuario_da_pessoa(self.pessoa, self.owner, 'Normal'),
        ):
            with self.assertRaises(ValidationError):
                operation()
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())

    def test_baseline_allows_later_explicit_normal_transition(self):
        baseline = self.register()
        current = desvincular_usuario_da_pessoa(self.pessoa, self.owner, 'Desvinculação deliberada', baseline)
        self.assertEqual(current.revisao, 2)
        self.assertIsNone(current.usuario_id)
        baseline.refresh_from_db()
        self.assertEqual((baseline.usuario_id, baseline.origem), (self.user.pk, 'BASELINE'))

    def test_resolver_and_other_domain_state_unchanged(self):
        self.legacy(self.a)
        self.designate()
        before_contexts = resolver_contextos_atuacao(self.user)
        self.assertTrue(before_contexts)
        models = (Pessoa, PerfilUsuario, ResponsabilidadePastoral, ReconciliacaoPastoralIdentidade, ReconciliacaoPastoralIgreja)
        before = [list(model.objects.order_by('pk').values()) for model in models]
        groups = list(self.user.groups.values_list('pk', flat=True))
        allowed = list(self.perfil.igrejas_permitidas.values_list('pk', flat=True))
        self.register()
        self.assertEqual(resolver_contextos_atuacao(self.user), before_contexts)
        self.assertEqual([list(model.objects.order_by('pk').values()) for model in models], before)
        self.assertEqual(list(self.user.groups.values_list('pk', flat=True)), groups)
        self.assertEqual(list(self.perfil.igrejas_permitidas.values_list('pk', flat=True)), allowed)

    def test_operator_must_be_explicit_active_and_authorized(self):
        get_user_model().objects.filter(pk=self.owner.pk).update(is_active=False)
        for operator in (self.owner, self.user, 999999):
            with self.subTest(operator=getattr(operator, 'pk', operator)), self.assertRaises(ValidationError):
                self.register(operator=operator)
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())

    def test_admin_group_same_ministry_allowed(self):
        self.legacy(self.a, role=ADMIN_MINISTERIO)
        link = self.register(operator=self.user)
        self.assertEqual(link.criado_por_id, self.user.pk)

    def test_admin_group_other_ministry_denied(self):
        self.legacy(self.a, role=ADMIN_MINISTERIO)
        other = Ministerio.objects.create(nome_fantasia='Outro Ministério', administrador_principal=self.owner, ativo=True)
        PerfilUsuario.objects.filter(pk=self.perfil.pk).update(ministerio=other)
        with self.assertRaises(ValidationError):
            self.register(operator=self.user)

    def test_superuser_explicit_operator_allowed(self):
        operator = get_user_model().objects.create_user(username='baseline-superuser', is_superuser=True)
        self.assertEqual(self.register(operator=operator).criado_por_id, operator.pk)

    def test_inactive_target_remains_inactive(self):
        get_user_model().objects.filter(pk=self.user.pk).update(is_active=False)
        self.register()
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
        self.assertEqual(resolver_contextos_atuacao(self.user), ())

    def test_dry_run_ready_without_writing(self):
        result = analisar_baseline_pessoa_usuario(self.pessoa)
        self.assertEqual((result.estado, result.acao_proposta), ('READY', 'REGISTER_BASELINE'))
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())

    def test_person_not_found_is_explicit_error(self):
        with self.assertRaises(ValidationError):
            analisar_baseline_pessoa_usuario(999999)
        with self.assertRaises(ValidationError):
            self.register(person=999999)


class BaselineOperatorP1Tests(PastoralTransitionFixture, TestCase):
    person = PastoralTransitionFixture.person_legacy
    def foreign_owner_with_target_profile(self):
        operator = get_user_model().objects.create_user(username='baseline-foreign-owner')
        Ministerio.objects.create(nome_fantasia='Ministério B', administrador_principal=operator, ativo=True)
        PerfilUsuario.objects.create(user=operator, ministerio=self.ministerio)
        return operator

    def snapshot(self):
        models = (get_user_model(), get_user_model().groups.through, Ministerio, Igreja, PerfilUsuario,
                  PerfilUsuario.igrejas_permitidas.through, Pessoa, PessoaUsuarioVinculo,
                  ResponsabilidadePastoral, ReconciliacaoPastoralIdentidade, ReconciliacaoPastoralIgreja)
        return [list(model.objects.order_by('pk').values()) for model in models]

    def assert_denied_without_changes(self, operator):
        before = self.snapshot()
        with self.assertRaises(ValidationError):
            registrar_baseline_pessoa_usuario(self.pessoa, operator, 'Regressão P1')
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())

    def test_foreign_owner_with_target_profile_without_admin_group_denied(self):
        operator = self.foreign_owner_with_target_profile()
        self.assertTrue(operator.is_active)
        self.assertFalse(operator.is_superuser)
        self.assertFalse(operator.groups.filter(name=ADMIN_MINISTERIO).exists())
        self.assertNotEqual(self.ministerio.administrador_principal_id, operator.pk)
        self.assert_denied_without_changes(operator)

    def test_target_owner_without_group_or_profile_allowed(self):
        self.assertFalse(self.owner.groups.exists())
        self.assertFalse(PerfilUsuario.objects.filter(user=self.owner).exists())
        link = registrar_baseline_pessoa_usuario(self.pessoa, self.owner, 'Proprietário do alvo')
        self.assertEqual(link.criado_por_id, self.owner.pk)

    def test_foreign_owner_with_explicit_admin_in_target_allowed(self):
        operator = self.foreign_owner_with_target_profile()
        self.legacy(self.a, user=operator, role=ADMIN_MINISTERIO)
        link = registrar_baseline_pessoa_usuario(self.pessoa, operator, 'Admin explícito do alvo')
        self.assertEqual(link.criado_por_id, operator.pk)

    def test_profile_alone_denied(self):
        self.assert_denied_without_changes(self.user)

    def test_staff_with_target_profile_without_admin_group_denied(self):
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.assert_denied_without_changes(self.user)

    def test_admin_group_without_profile_denied(self):
        operator = get_user_model().objects.create_user(username='baseline-no-profile')
        from django.contrib.auth.models import Group
        operator.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        self.assert_denied_without_changes(operator)

    def test_inactive_owner_admin_and_superuser_denied(self):
        self.legacy(self.a, role=ADMIN_MINISTERIO)
        superuser = get_user_model().objects.create_user(username='baseline-inactive-super', is_superuser=True)
        for operator in (self.owner, self.user, superuser):
            get_user_model().objects.filter(pk=operator.pk).update(is_active=False)
            with self.subTest(operator=operator.pk):
                self.assert_denied_without_changes(operator)
