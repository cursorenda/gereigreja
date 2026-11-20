from unittest import skipUnless
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from secretaria.models import Pessoa, PessoaUsuarioVinculo, ReconciliacaoPastoralIdentidade
from secretaria.services_pessoa_usuario import associar_usuario_a_pessoa, desvincular_usuario_da_pessoa
from secretaria.services_reconciliacao_pastoral import (
    registrar_reconciliacao_identidade, reconciliacao_identidade_atualmente_valida,
    obter_reconciliacao_atual_identidade, obter_reconciliacao_valida_identidade,
)
from tests import test_pessoa_usuario_support as fixtures
from tests import test_pessoa_usuario_multidb as multidb_fixtures
from tests.support.pessoa_usuario import forcar_divergencia_pessoa_usuario_para_teste


class ReconciliacaoIdentidadeGeracaoTests(TestCase):
    setUp = fixtures.PessoaUsuarioSupportTests.setUp
    normal = fixtures.PessoaUsuarioSupportTests.normal

    def prepare(self):
        person = self.normal()
        return person, PessoaUsuarioVinculo.objects.get(pessoa=person)

    def decide(self, person, link=None, **changes):
        values = dict(pessoa=person, estado='RECONCILED', revisado_por=self.operator,
                      motivo='Geração revisada explicitamente', vinculo_usuario_confirmado=link)
        values.update(changes)
        return registrar_reconciliacao_identidade(**values)

    def test_same_generation_derives_snapshot_and_is_valid(self):
        person, link = self.prepare()
        decision = self.decide(person, link)
        self.assertEqual((decision.vinculo_usuario_confirmado_id, decision.usuario_confirmado_id,
                          decision.revisao), (link.pk, self.user.pk, 1))
        self.assertTrue(reconciliacao_identidade_atualmente_valida(decision))
        self.assertEqual(obter_reconciliacao_valida_identidade(person, self.fields['igreja'].ministerio), decision)

    def test_reconciled_without_generation_rejects_even_with_user_snapshot(self):
        person, link = self.prepare()
        with self.assertRaises(ValidationError):
            self.decide(person)
        with self.assertRaises(ValidationError):
            ReconciliacaoPastoralIdentidade.objects.create(
                pessoa=person, ministerio=person.igreja.ministerio, estado='RECONCILED', revisao=1,
                usuario_confirmado=self.user, revisado_por=self.operator, motivo='Snapshot isolado')
        self.assertFalse(ReconciliacaoPastoralIdentidade.objects.exists())

    def test_caller_cannot_supply_independent_user_snapshot(self):
        person, link = self.prepare()
        with self.assertRaises(TypeError):
            self.decide(person, link, usuario_confirmado=self.operator)
        with self.assertRaises(ValidationError):
            ReconciliacaoPastoralIdentidade.objects.create(
                pessoa=person, ministerio=person.igreja.ministerio, estado='RECONCILED', revisao=1,
                usuario_confirmado=self.operator, vinculo_usuario_confirmado=link,
                revisado_por=self.operator, motivo='Snapshot divergente')

    def test_aba_does_not_restore_validity_or_rewrite_history(self):
        person, first = self.prepare()
        decision = self.decide(person, first)
        snapshot = ReconciliacaoPastoralIdentidade.objects.values().get(pk=decision.pk)
        second = associar_usuario_a_pessoa(person, self.operator, self.operator, 'Troca', first)
        self.assertFalse(reconciliacao_identidade_atualmente_valida(decision))
        third = associar_usuario_a_pessoa(person, self.user, self.operator, 'Retorno', second)
        self.assertNotEqual(third.pk, first.pk)
        self.assertEqual(third.usuario_id, decision.usuario_confirmado_id)
        self.assertFalse(reconciliacao_identidade_atualmente_valida(decision))
        with self.assertRaises(ValidationError):
            self.decide(person, first)
        self.assertIsNone(obter_reconciliacao_valida_identidade(person, person.igreja.ministerio))
        self.assertEqual(obter_reconciliacao_atual_identidade(person, person.igreja.ministerio), decision)
        self.assertEqual(ReconciliacaoPastoralIdentidade.objects.values().get(pk=decision.pk), snapshot)
        replacement = self.decide(person, third)
        self.assertEqual(replacement.revisao, 2)
        self.assertTrue(reconciliacao_identidade_atualmente_valida(replacement))
        decision.refresh_from_db()
        self.assertEqual(decision.vinculo_usuario_confirmado_id, first.pk)
        self.assertIsNotNone(decision.substituida_em)

    def test_unlink_invalidates_without_modifying_historical_reconciliation(self):
        person, link = self.prepare()
        decision = self.decide(person, link)
        snapshot = ReconciliacaoPastoralIdentidade.objects.values().get(pk=decision.pk)
        desvincular_usuario_da_pessoa(person, self.operator, 'Sem login', link)
        self.assertFalse(reconciliacao_identidade_atualmente_valida(decision))
        self.assertEqual(ReconciliacaoPastoralIdentidade.objects.values().get(pk=decision.pk), snapshot)

    def test_generation_of_another_person_is_rejected(self):
        person, link = self.prepare()
        other = Pessoa.objects.create(**self.fields)
        with self.assertRaises(ValidationError):
            self.decide(other, link)
        self.assertFalse(ReconciliacaoPastoralIdentidade.objects.exists())

    def test_wrong_model_is_not_reinterpreted_as_identity_by_coincident_pk(self):
        person, link = self.prepare()
        for changes in (dict(vinculo_usuario_confirmado=person), dict(pessoa=link),
                        dict(revisado_por=person)):
            with self.assertNumQueries(0), self.assertRaises(ValidationError):
                self.decide(person, link, **changes)
        self.assertFalse(ReconciliacaoPastoralIdentidade.objects.exists())

    def test_closed_expected_generation_fails_before_reconciling_new_one(self):
        person, first = self.prepare()
        associar_usuario_a_pessoa(person, self.operator, self.operator, 'Changed before review', first)
        with self.assertRaises(ValidationError):
            self.decide(person, first)
        self.assertFalse(ReconciliacaoPastoralIdentidade.objects.exists())

    def test_projection_divergence_rejects_write_and_invalidates_read(self):
        person, link = self.prepare()
        decision = self.decide(person, link)
        forcar_divergencia_pessoa_usuario_para_teste(person, None)
        self.assertFalse(reconciliacao_identidade_atualmente_valida(decision))
        with self.assertRaises(ValidationError):
            self.decide(person, link)
        self.assertEqual(ReconciliacaoPastoralIdentidade.objects.count(), 1)

    def test_zero_history_cannot_reconcile_without_explicit_generation(self):
        person = Pessoa.objects.create(**self.fields)
        with self.assertRaises(ValidationError):
            self.decide(person)
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())

    def test_explicit_null_user_generation_is_distinct_from_no_generation(self):
        person = Pessoa.objects.create(**self.fields)
        link = desvincular_usuario_da_pessoa(person, self.operator, 'Ausência explícita')
        decision = self.decide(person, link)
        self.assertIsNotNone(decision.vinculo_usuario_confirmado_id)
        self.assertIsNone(decision.usuario_confirmado_id)
        self.assertTrue(reconciliacao_identidade_atualmente_valida(decision))

    def test_conflict_and_suspended_are_not_identity_proof(self):
        person, link = self.prepare()
        first = self.decide(person, link)
        for state in ('CONFLICT', 'SUSPENDED'):
            decision = self.decide(person, estado=state)
            self.assertIsNone(decision.vinculo_usuario_confirmado_id)
            self.assertFalse(reconciliacao_identidade_atualmente_valida(decision))
            with self.assertRaises(ValidationError):
                self.decide(person, link, estado=state)
        first.refresh_from_db()
        self.assertEqual(first.vinculo_usuario_confirmado_id, link.pk)
        self.assertEqual(ReconciliacaoPastoralIdentidade.objects.count(), 3)

    def test_pending_is_absence_not_a_persisted_decision(self):
        person, link = self.prepare()
        self.assertIsNone(obter_reconciliacao_atual_identidade(person, person.igreja.ministerio))
        with self.assertRaises(ValidationError):
            self.decide(person, link, estado='PENDING')

    def test_transaction_rolls_back_closure_when_new_revision_fails(self):
        person, link = self.prepare()
        first = self.decide(person, link)
        snapshot = ReconciliacaoPastoralIdentidade.objects.values().get(pk=first.pk)
        with self.assertRaises(ValidationError):
            self.decide(person, link, evidencias={'PII': 'not allowed'})
        self.assertEqual(ReconciliacaoPastoralIdentidade.objects.count(), 1)
        self.assertEqual(ReconciliacaoPastoralIdentidade.objects.values().get(pk=first.pk), snapshot)

    def test_reviewer_is_explicit_active_and_reason_required(self):
        person, link = self.prepare()
        for changes in (dict(revisado_por=None), dict(motivo='   ')):
            with self.assertRaises(ValidationError):
                self.decide(person, link, **changes)
        self.operator.is_active = False
        self.operator.save(update_fields=['is_active'])
        with self.assertRaises(ValidationError):
            self.decide(person, link)

    def test_referenced_generation_is_protected_even_at_collector_level(self):
        person, link = self.prepare()
        self.decide(person, link)
        # Public history delete is blocked too; isolate FK protection through
        # Django's base delete implementation, without bypassing the Collector.
        with self.assertRaises(ProtectedError):
            models.Model.delete(link)

    def test_tenant_is_rederived_and_change_invalidates_read(self):
        from configuracao.models import Igreja, Ministerio
        person, link = self.prepare()
        decision = self.decide(person, link)
        other = Ministerio.objects.create(nome_fantasia='Other', administrador_principal=self.operator)
        church = Igreja.objects.create(nome_igreja='Other branch', ministerio=other)
        Pessoa.objects.filter(pk=person.pk).update(igreja=church)
        self.assertFalse(reconciliacao_identidade_atualmente_valida(decision))
        with self.assertRaises(ValidationError):
            obter_reconciliacao_atual_identidade(person, self.fields['igreja'].ministerio)

    def test_read_reloads_state_instead_of_trusting_instance_cache(self):
        person, link = self.prepare()
        first = self.decide(person, link)
        self.decide(person, estado='SUSPENDED')
        self.assertIsNone(first.substituida_em)
        self.assertFalse(reconciliacao_identidade_atualmente_valida(first))

    def test_generation_change_during_create_is_detected_and_rolled_back(self):
        person, link = self.prepare()
        original_save = ReconciliacaoPastoralIdentidade.save
        def change_then_save(record, *args, **kwargs):
            associar_usuario_a_pessoa(person, self.operator, self.operator, 'Simulated reentrant change', link)
            return original_save(record, *args, **kwargs)
        with patch.object(ReconciliacaoPastoralIdentidade, 'save', change_then_save):
            with self.assertRaises(ValidationError):
                self.decide(person, link)
        person.refresh_from_db()
        self.assertEqual(person.usuario_id, self.user.pk)
        self.assertEqual(PessoaUsuarioVinculo.objects.count(), 1)
        self.assertFalse(ReconciliacaoPastoralIdentidade.objects.exists())


@skipUnless('secondary' in settings.DATABASES, 'Use core.settings_test_multidb.')
class ReconciliacaoIdentidadeGeracaoMultiDBTests(TestCase):
    databases = {'default', 'secondary'} if 'secondary' in settings.DATABASES else {'default'}
    setUp = multidb_fixtures.PessoaUsuarioMultiDBTests.setUp

    def decide(self, **changes):
        values = dict(pessoa=self.person, estado='RECONCILED', revisado_por=self.owner,
                      motivo='Secondary generation', vinculo_usuario_confirmado=self.link)
        values.update(changes)
        return registrar_reconciliacao_identidade(**values)

    def prepare(self):
        self.link = associar_usuario_a_pessoa(self.person, self.target, self.owner, 'Secondary')

    def test_secondary_read_write_and_replacement_do_not_query_default(self):
        self.prepare()
        with self.assertNumQueries(0, using='default'):
            first = self.decide()
            self.assertEqual(first._state.db, 'secondary')
            self.assertTrue(reconciliacao_identidade_atualmente_valida(first))
            self.assertEqual(obter_reconciliacao_valida_identidade(self.person, self.person.igreja.ministerio), first)
            second = self.decide(estado='CONFLICT', vinculo_usuario_confirmado=None)
            self.assertEqual(second.revisao, 2)
            self.assertFalse(reconciliacao_identidade_atualmente_valida(first))
        self.assertFalse(ReconciliacaoPastoralIdentidade.objects.using('default').exists())

    def test_same_pk_cross_database_objects_rejected_without_queries(self):
        self.prepare()
        default_person, default_target, default_owner, _ = self.records['default']
        default_link = associar_usuario_a_pessoa(default_person, default_target, default_owner, 'Default')
        self.assertEqual(self.link.pk, default_link.pk)
        for changes in (dict(revisado_por=default_owner), dict(vinculo_usuario_confirmado=default_link)):
            with self.assertNumQueries(0, using='default'), self.assertNumQueries(0, using='secondary'):
                with self.assertRaises(ValidationError):
                    self.decide(**changes)

    def test_cross_database_ministry_read_is_rejected(self):
        self.prepare()
        with self.assertNumQueries(0, using='default'), self.assertNumQueries(0, using='secondary'):
            with self.assertRaises(ValidationError):
                obter_reconciliacao_atual_identidade(self.person, self.records['default'][0].igreja.ministerio)
