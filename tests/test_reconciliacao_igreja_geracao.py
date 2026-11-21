from unittest import skipUnless

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from configuracao.models import Igreja, Ministerio
from contas.tests.test_pastoral_transition import PastoralTransitionFixture
from secretaria.models import ReconciliacaoPastoralIgreja, ResponsabilidadePastoral
from secretaria.services_reconciliacao_pastoral import (
    registrar_reconciliacao_igreja, reconciliacao_igreja_atualmente_valida,
    obter_reconciliacao_atual_igreja, obter_reconciliacao_valida_igreja,
)
from secretaria.services_responsabilidade_pastoral import encerrar_responsabilidade_pastoral
from tests import test_pessoa_usuario_multidb as multidb_fixtures


class ReconciliacaoIgrejaGeracaoTests(PastoralTransitionFixture, TestCase):
    def decide(self, responsibility=None, **changes):
        args = dict(igreja=self.a, estado='RECONCILED', revisado_por=self.owner,
                    motivo='Estado pastoral revisado explicitamente',
                    responsabilidade_pastoral_confirmada=responsibility)
        args.update(changes)
        return registrar_reconciliacao_igreja(**args)

    def close(self, responsibility):
        encerrar_responsabilidade_pastoral(responsabilidade=responsibility, usuario=self.owner)

    def test_exact_current_generation_and_derived_tenant(self):
        responsibility = self.designate()
        record = self.decide(responsibility)
        self.assertEqual(record.responsabilidade_pastoral_confirmada_id, responsibility.pk)
        self.assertEqual(record.ministerio_revisado_id, self.ministerio.pk)
        self.assertFalse(record.sem_responsavel_confirmado)
        self.assertTrue(reconciliacao_igreja_atualmente_valida(record))
        self.assertEqual(obter_reconciliacao_valida_igreja(self.a), record)
        with self.assertRaises(TypeError):
            self.decide(responsibility, ministerio_revisado=self.ministerio)

    def test_empty_explicitly_confirmed_and_invalidated_without_history_rewrite(self):
        record = self.decide(confirmar_sem_responsavel=True)
        snapshot = ReconciliacaoPastoralIgreja.objects.values().get(pk=record.pk)
        self.assertTrue(reconciliacao_igreja_atualmente_valida(record))
        responsibility = self.designate()
        self.assertFalse(reconciliacao_igreja_atualmente_valida(record))
        self.close(responsibility)
        # Empty -> generation -> empty does not resurrect the original observation.
        self.assertFalse(reconciliacao_igreja_atualmente_valida(record))
        self.assertEqual(ReconciliacaoPastoralIgreja.objects.values().get(pk=record.pk), snapshot)
        replacement = self.decide(confirmar_sem_responsavel=True)
        self.assertTrue(reconciliacao_igreja_atualmente_valida(replacement))

    def test_missing_both_or_conflicting_choices_rejected(self):
        with self.assertRaises(ValidationError):
            self.decide()
        responsibility = self.designate()
        for changes in [dict(confirmar_sem_responsavel=True), dict(confirmar_sem_responsavel='true')]:
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                self.decide(responsibility, **changes)
        with self.assertRaises(ValidationError):
            self.decide(confirmar_sem_responsavel=True)
        self.assertFalse(ReconciliacaoPastoralIgreja.objects.exists())

    def test_other_church_same_ministry_rejected(self):
        responsibility = self.designate(church=self.b)
        with self.assertRaises(ValidationError):
            self.decide(responsibility)

    def test_other_ministry_responsibility_rejected(self):
        ministry = Ministerio.objects.create(nome_fantasia='Other pastoral tenant', administrador_principal=self.owner)
        church = Igreja.objects.create(nome_igreja='Other pastoral church', ministerio=ministry)
        person = self.person(church=church)
        responsibility = self.designate(church=church, person=person)
        with self.assertRaises(ValidationError):
            self.decide(responsibility)

    def test_ended_generation_and_stale_in_memory_generation_rejected(self):
        responsibility = self.designate()
        self.close(responsibility)
        responsibility.data_fim = None  # stale/forged instance cannot override persisted state
        with self.assertRaises(ValidationError):
            self.decide(responsibility)

    def test_aba_same_person_does_not_restore_historical_validity(self):
        first = self.designate()
        record = self.decide(first)
        snapshot = ReconciliacaoPastoralIgreja.objects.values().get(pk=record.pk)
        self.close(first)
        self.assertFalse(reconciliacao_igreja_atualmente_valida(record))
        second = self.designate(person=self.person())
        self.assertFalse(reconciliacao_igreja_atualmente_valida(record))
        self.close(second)
        third = self.designate()
        self.assertEqual(first.pessoa_id, third.pessoa_id)
        self.assertNotEqual(first.pk, third.pk)
        self.assertFalse(reconciliacao_igreja_atualmente_valida(record))
        self.assertIsNone(obter_reconciliacao_valida_igreja(self.a))
        self.assertEqual(obter_reconciliacao_atual_igreja(self.a), record)
        self.assertEqual(ReconciliacaoPastoralIgreja.objects.values().get(pk=record.pk), snapshot)
        with self.assertRaises(ValidationError):
            self.decide(first)
        replacement = self.decide(third)
        self.assertEqual(replacement.revisao, 2)
        self.assertTrue(reconciliacao_igreja_atualmente_valida(replacement))

    def test_superseded_by_suspended_or_conflict_never_remains_valid(self):
        responsibility = self.designate()
        for state in ['SUSPENDED', 'CONFLICT']:
            with self.subTest(state=state):
                first = self.decide(responsibility)
                replacement = self.decide(estado=state)
                self.assertFalse(reconciliacao_igreja_atualmente_valida(first))
                self.assertFalse(reconciliacao_igreja_atualmente_valida(replacement))
                self.assertIsNone(replacement.responsabilidade_pastoral_confirmada_id)
                self.assertFalse(replacement.sem_responsavel_confirmado)

    def test_non_reconciled_cannot_confirm_any_state(self):
        responsibility = self.designate()
        for state in ['SUSPENDED', 'CONFLICT']:
            with self.subTest(state=state):
                with self.assertRaises(ValidationError):
                    self.decide(responsibility, estado=state)
                with self.assertRaises(ValidationError):
                    self.decide(estado=state, confirmar_sem_responsavel=True)

    def test_failed_new_revision_rolls_back_previous_closure(self):
        responsibility = self.designate()
        record = self.decide(responsibility)
        snapshot = list(ReconciliacaoPastoralIgreja.objects.values())
        with self.assertRaises(ValidationError):
            self.decide(estado='CONFLICT', evidencias={'not_supported': [1]})
        self.assertEqual(list(ReconciliacaoPastoralIgreja.objects.values()), snapshot)
        self.assertTrue(reconciliacao_igreja_atualmente_valida(record))

    def test_expected_generation_revalidated_after_locks(self):
        first = self.designate()
        self.close(first)
        second = self.designate()
        with self.assertRaises(ValidationError):
            self.decide(first)
        self.assertFalse(ReconciliacaoPastoralIgreja.objects.exists())
        self.assertTrue(reconciliacao_igreja_atualmente_valida(self.decide(second)))

    def test_empty_expectation_is_revalidated_after_church_lock(self):
        self.designate()  # responsibility appeared after the caller observed an empty church
        with self.assertRaises(ValidationError):
            self.decide(confirmar_sem_responsavel=True)
        self.assertFalse(ReconciliacaoPastoralIgreja.objects.exists())

    def test_historical_reference_protects_physical_generation_deletion(self):
        responsibility = self.designate()
        record = self.decide(responsibility)
        self.close(responsibility)
        self.decide(estado='SUSPENDED')
        # Deliberately bypass the domain delete guard to exercise ORM PROTECT itself.
        with self.assertRaises(ProtectedError), transaction.atomic():
            models.Model.delete(responsibility)
        self.assertTrue(ResponsabilidadePastoral.objects.filter(pk=responsibility.pk).exists())
        self.assertFalse(reconciliacao_igreja_atualmente_valida(record))

    def test_church_tenant_move_invalidates_persisted_decision(self):
        record = self.decide(self.designate())
        ministry = Ministerio.objects.create(nome_fantasia='Church moved tenant', administrador_principal=self.owner)
        Igreja.objects.filter(pk=self.a.pk).update(ministerio=ministry)
        self.assertFalse(reconciliacao_igreja_atualmente_valida(record))
        with self.assertRaises(ValidationError):
            obter_reconciliacao_atual_igreja(self.a)

    def test_inactive_reviewer_and_unsaved_or_wrong_model_rejected(self):
        self.owner.is_active = False
        self.owner.save(update_fields=['is_active'])
        with self.assertRaises(ValidationError):
            self.decide(confirmar_sem_responsavel=True)
        with self.assertRaises(ValidationError):
            self.decide(igreja=Igreja(), confirmar_sem_responsavel=True)
        with self.assertRaises(ValidationError):
            self.decide(igreja=self.pessoa, confirmar_sem_responsavel=True)

    def test_model_validation_rejects_missing_or_wrong_confirmed_state(self):
        responsibility = self.designate(church=self.b)
        args = dict(igreja=self.a, ministerio_revisado=self.ministerio, estado='RECONCILED',
                    revisao=1, revisado_por=self.owner, motivo='Deliberate invalid model fixture')
        for extra in [{}, {'sem_responsavel_confirmado': True, 'responsabilidade_pastoral_confirmada': responsibility},
                      {'responsabilidade_pastoral_confirmada': responsibility}]:
            with self.subTest(extra=extra), self.assertRaises(ValidationError):
                ReconciliacaoPastoralIgreja.objects.create(**args, **extra)


@skipUnless('secondary' in settings.DATABASES, 'Use core.settings_test_multidb.')
class ReconciliacaoIgrejaMultiDBTests(TestCase):
    databases = {'default', 'secondary'} if 'secondary' in settings.DATABASES else {'default'}
    setUp = multidb_fixtures.PessoaUsuarioMultiDBTests.setUp

    def test_secondary_lifecycle_uses_only_secondary_alias(self):
        person, _, owner, _ = self.records['secondary']
        church = person.igreja
        responsibility = ResponsabilidadePastoral.objects.using('secondary').create(
            pessoa=person, igreja=church, criado_por=owner)
        with self.assertNumQueries(0, using='default'):
            record = registrar_reconciliacao_igreja(igreja=church, estado='RECONCILED', revisado_por=owner,
                                                  motivo='Explicit secondary generation',
                                                  responsabilidade_pastoral_confirmada=responsibility)
            self.assertTrue(reconciliacao_igreja_atualmente_valida(record))
            self.assertEqual(obter_reconciliacao_valida_igreja(church), record)
            replacement = registrar_reconciliacao_igreja(igreja=church, estado='SUSPENDED', revisado_por=owner,
                                                        motivo='Secondary supersession')
            self.assertFalse(reconciliacao_igreja_atualmente_valida(record))
            self.assertFalse(reconciliacao_igreja_atualmente_valida(replacement))

    def test_cross_db_same_primary_keys_rejected(self):
        local_person, _, local_owner, _ = self.records['default']
        foreign_person, _, foreign_owner, _ = self.records['secondary']
        foreign = ResponsabilidadePastoral.objects.using('secondary').create(
            pk=8109, pessoa=foreign_person, igreja=foreign_person.igreja, criado_por=foreign_owner)
        local = ResponsabilidadePastoral.objects.create(
            pk=foreign.pk, pessoa=local_person, igreja=local_person.igreja, criado_por=local_owner)
        for church, reviewer, responsibility in [
            (local_person.igreja, foreign_owner, local),
            (local_person.igreja, local_owner, foreign),
            (foreign_person.igreja, local_owner, foreign),
        ]:
            with self.subTest(alias=church._state.db), self.assertRaises(ValidationError):
                registrar_reconciliacao_igreja(igreja=church, estado='RECONCILED', revisado_por=reviewer,
                                              motivo='Rejected cross-db', responsabilidade_pastoral_confirmada=responsibility)
        for alias in self.databases:
            self.assertFalse(ReconciliacaoPastoralIgreja.objects.using(alias).exists())
