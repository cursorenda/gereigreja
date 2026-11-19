from tests.support.pessoa_usuario import (
    forcar_divergencia_pessoa_usuario_para_teste,
)
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, models
from django.test import TestCase
from django.utils import timezone

from contas.contexto_atuacao import resolver_contextos_atuacao
from contas.tests.test_pastoral_transition import PastoralTransitionFixture
from secretaria.models import Pessoa, PessoaUsuarioVinculo, OrigemPessoaUsuarioVinculo
from secretaria.services_pessoa_usuario import (
    associar_usuario_a_pessoa, desvincular_usuario_da_pessoa, ConflitoAssociacaoUsuario,
)


class PessoaUsuarioVinculoTests(PastoralTransitionFixture, TestCase):
    person = PastoralTransitionFixture.person_legacy
    def setUp(self):
        super().setUp()
        self.persona = self.person()
        self.u1 = get_user_model().objects.create_user(username='association-one')
        self.u2 = get_user_model().objects.create_user(username='association-two')

    def associate(self, user=None, expected=None, **kwargs):
        return associar_usuario_a_pessoa(self.persona, user or self.u1, self.owner, 'Decisão explícita', expected, **kwargs)

    def unlink(self, expected=None):
        return desvincular_usuario_da_pessoa(self.persona, self.owner, 'Remoção explícita', expected)

    def assert_projection(self, link):
        self.persona.refresh_from_db()
        self.assertEqual(self.persona.usuario_id, link.usuario_id)
        self.assertEqual(PessoaUsuarioVinculo.objects.get(pessoa=self.persona, fim__isnull=True).pk, link.pk)

    def test_first_association_and_projection(self):
        link = self.associate()
        self.assertEqual((link.revisao, link.usuario_id, link.criado_por_id), (1, self.u1.pk, self.owner.pk))
        self.assertEqual(link.pessoa.usuario_id, self.u1.pk)
        self.assert_projection(link)

    def test_same_state_idempotent(self):
        first = self.associate()
        self.assertEqual(self.associate().pk, first.pk)
        self.assertEqual(self.associate(expected=first).pk, first.pk)
        self.assertEqual(PessoaUsuarioVinculo.objects.count(), 1)

    def test_explicit_null_then_user(self):
        first = self.unlink()
        self.assertIsNone(first.usuario_id)
        self.assertEqual(self.unlink().pk, first.pk)
        second = self.associate(expected=first)
        self.assertEqual(second.revisao, 2)
        self.assert_projection(second)

    def test_user_then_null_preserves_history(self):
        first = self.associate()
        second = self.unlink(first)
        first.refresh_from_db()
        self.assertEqual(first.usuario_id, self.u1.pk)
        self.assertIsNotNone(first.fim)
        self.assertIsNone(second.usuario_id)
        self.assert_projection(second)

    def test_substitution_preserves_authorship(self):
        first = self.associate(origem=OrigemPessoaUsuarioVinculo.ADMIN)
        second = associar_usuario_a_pessoa(self.persona.pk, self.u2.pk, self.u1.pk, 'Substituição', first.pk, OrigemPessoaUsuarioVinculo.MEMBRO)
        first.refresh_from_db()
        self.assertEqual((first.criado_por_id, first.encerrado_por_id, first.motivo, first.origem), (self.owner.pk, self.u1.pk, 'Decisão explícita', 'ADMIN'))
        self.assertEqual((second.criado_por_id, second.motivo, second.origem), (self.u1.pk, 'Substituição', 'MEMBRO'))
        self.assertEqual(first.fim, second.inicio)
        self.assert_projection(second)

    def test_aba_distinct_generations_and_stale_expectation(self):
        first = self.associate()
        second = self.associate(self.u2, first)
        third = self.associate(self.u1, second)
        self.assertEqual([first.revisao, second.revisao, third.revisao], [1, 2, 3])
        self.assertEqual(len({first.pk, second.pk, third.pk}), 3)
        with self.assertRaises(ConflitoAssociacaoUsuario):
            self.associate(self.u1, first)
        self.assert_projection(third)

    def test_user_cannot_represent_two_people(self):
        first = self.associate()
        other = self.person()
        with self.assertRaises(ConflitoAssociacaoUsuario):
            associar_usuario_a_pessoa(other, self.u1, self.owner, 'Outra Pessoa')
        other.refresh_from_db()
        self.assertIsNone(other.usuario_id)
        self.assertFalse(PessoaUsuarioVinculo.objects.filter(pessoa=other).exists())
        self.assert_projection(first)

    def test_user_on_untracked_legacy_person_rejected(self):
        with self.assertRaises(ConflitoAssociacaoUsuario):
            self.associate(self.user)
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())

    def test_wrong_expected_link_rejected_without_changes(self):
        first = self.associate()
        with self.assertRaises(ConflitoAssociacaoUsuario):
            self.associate(self.u2, first.pk + 100)
        self.assert_projection(first)
        self.assertEqual(PessoaUsuarioVinculo.objects.count(), 1)

    def test_change_requires_expected_link(self):
        first = self.associate()
        with self.assertRaises(ConflitoAssociacaoUsuario):
            self.associate(self.u2)
        self.assert_projection(first)

    def test_expected_link_for_absent_history_rejected(self):
        with self.assertRaises(ConflitoAssociacaoUsuario):
            self.associate(expected=12345)

    def test_new_revision_failure_rolls_back_closure(self):
        first = self.associate()
        with patch('secretaria.services_pessoa_usuario.PessoaUsuarioVinculo.objects.create', side_effect=IntegrityError('forced')):
            with self.assertRaises(ConflitoAssociacaoUsuario):
                self.associate(self.u2, first)
        first.refresh_from_db()
        self.assertIsNone(first.fim)
        self.assertIsNone(first.encerrado_por_id)
        self.assertEqual(PessoaUsuarioVinculo.objects.count(), 1)
        self.assert_projection(first)

    def test_projection_failure_rolls_back_new_revision_and_closure(self):
        from secretaria.services_pessoa_usuario import _atualizar_projecao

        first = self.associate()

        def write_then_fail(*args):
            _atualizar_projecao(*args)
            raise IntegrityError('forced after projection write')

        with patch('secretaria.services_pessoa_usuario._atualizar_projecao', side_effect=write_then_fail):
            with self.assertRaises(ConflitoAssociacaoUsuario):
                self.associate(self.u2, first)
        first.refresh_from_db()
        self.assertIsNone(first.fim)
        self.assertEqual(PessoaUsuarioVinculo.objects.count(), 1)
        self.assert_projection(first)

    def test_missing_reason_or_invalid_origin_rejected(self):
        for kwargs in ({'motivo': '  '}, {'motivo': 'Válido', 'origem': 'UNKNOWN'}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValidationError):
                associar_usuario_a_pessoa(self.persona, self.u1, self.owner, **kwargs)
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())

    def test_inactive_target_does_not_gain_access(self):
        self.u1.is_active = False
        self.u1.save(update_fields=['is_active'])
        link = self.associate()
        self.assert_projection(link)
        self.assertEqual(resolver_contextos_atuacao(self.u1), ())
        self.u1.refresh_from_db()
        self.assertFalse(self.u1.is_active)

    def test_inactive_operator_rejected_even_with_stale_active_instance(self):
        get_user_model().objects.filter(pk=self.owner.pk).update(is_active=False)
        with self.assertRaises(ValidationError):
            self.associate()

    def test_no_email_or_name_matching(self):
        for value in ('association-one', 'private@example.invalid', True, 999999):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                self.associate(value)

    def test_association_is_not_authorization_or_tenant_provisioning(self):
        before = resolver_contextos_atuacao(self.user)
        first = self.associate()
        self.associate(self.u2, first)
        self.assertEqual(resolver_contextos_atuacao(self.user), before)
        self.assertEqual(resolver_contextos_atuacao(self.u1), ())
        self.assertEqual(resolver_contextos_atuacao(self.u2), ())
        self.assertFalse(self.u2.groups.exists())
        self.assertFalse(hasattr(self.u2, 'perfil'))
        self.persona.refresh_from_db()
        self.assertEqual(self.persona.igreja_id, self.a.pk)

    def test_same_user_resolver_before_and_after_history_creation(self):
        # Explicit NULL -> association -> NULL: no Group, tenant or pastoral grant.
        before = resolver_contextos_atuacao(self.u1)
        first = self.unlink()
        second = self.associate(expected=first)
        self.assertEqual(resolver_contextos_atuacao(self.u1), before)
        self.unlink(second)
        self.assertEqual(resolver_contextos_atuacao(self.u1), before)

    def test_history_does_not_replace_nonempty_legacy_authorization(self):
        before = resolver_contextos_atuacao(self.owner)
        self.assertTrue(before)
        first = self.associate(self.owner)
        self.assertEqual(resolver_contextos_atuacao(self.owner), before)
        self.unlink(first)
        self.assertEqual(resolver_contextos_atuacao(self.owner), before)

    def test_legacy_association_is_not_implicitly_backfilled(self):
        with self.assertRaises(ConflitoAssociacaoUsuario):
            desvincular_usuario_da_pessoa(self.pessoa, self.owner, 'Sem backfill')
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())
        self.pessoa.refresh_from_db()
        self.assertEqual(self.pessoa.usuario_id, self.user.pk)

    def test_projection_drift_is_not_repaired(self):
        first = self.associate()
        forcar_divergencia_pessoa_usuario_para_teste(Pessoa.objects.get(pk=self.persona.pk), usuario=None)
        with self.assertRaises(ConflitoAssociacaoUsuario):
            self.associate(self.u2, first)
        first.refresh_from_db()
        self.assertIsNone(first.fim)

    def test_closed_history_cannot_be_reopened_or_rewritten(self):
        first = self.associate()
        self.unlink(first)
        for changes in ({'fim': None, 'encerrado_por_id': None}, {'motivo': 'Reescrito'}, {'usuario_id': self.u2.pk}):
            first.refresh_from_db()
            for key, value in changes.items():
                setattr(first, key, value)
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                first.save()

    def test_current_identity_and_authorship_cannot_be_rewritten(self):
        first = self.associate()
        for field, value in (('usuario_id', self.u2.pk), ('revisao', 2), ('motivo', 'Outro'), ('criado_por_id', self.u2.pk), ('inicio', timezone.now())):
            first.refresh_from_db()
            setattr(first, field, value)
            with self.subTest(field=field), self.assertRaises(ValidationError):
                first.save()

    def test_existing_pk_cannot_be_reused_by_new_instance(self):
        first = self.associate()
        duplicate = PessoaUsuarioVinculo(pk=first.pk, pessoa=self.persona, usuario=self.u2, revisao=2, criado_por=self.owner, motivo='Reuso')
        with self.assertRaises(ValidationError):
            duplicate.save()

    def test_history_delete_and_bulk_operations_blocked(self):
        first = self.associate()
        for operation in (
            first.delete, lambda: PessoaUsuarioVinculo.objects.all().delete(),
            lambda: PessoaUsuarioVinculo.objects.all().update(motivo='Outro'),
            lambda: PessoaUsuarioVinculo.objects.bulk_create([]),
            lambda: PessoaUsuarioVinculo.objects.bulk_update([first], ['motivo']),
        ):
            with self.assertRaises(ValidationError):
                operation()

    def test_invalid_end_date_rolls_back(self):
        first = self.associate()
        first.fim = first.inicio - timedelta(seconds=1)
        first.encerrado_por = self.owner
        with self.assertRaises(ValidationError):
            first.save()

    def test_pessoa_delete_contract_field_remains_set_null(self):
        self.assertIs(Pessoa._meta.get_field('usuario').remote_field.on_delete, models.SET_NULL)
