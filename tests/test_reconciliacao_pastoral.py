from tests.support.pessoa_usuario import (
    associar_pessoa_usuario_coerente,
    operador_tecnico_pessoa_usuario_para_teste,
)
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import connection
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from configuracao.models import Igreja, Ministerio
from contas.contexto_atuacao import resolver_contextos_atuacao, resolver_contextos_pastorais_legados
from contas.tests.test_pastoral_transition import PastoralTransitionFixture
from secretaria.models import (
    EstadoReconciliacaoPastoral, Pessoa, PessoaUsuarioVinculo, ReconciliacaoPastoralIdentidade,
    ReconciliacaoPastoralIgreja, ResponsabilidadePastoral,
)
from secretaria.services_reconciliacao_pastoral import (
    ReconciliacaoPastoralInconsistente, obter_reconciliacao_atual_identidade,
    obter_reconciliacao_atual_igreja,
)


class ReconciliacaoPastoralTests(PastoralTransitionFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.agora = timezone.now()

    def identidade(self, **kwargs):
        values = dict(
            pessoa=self.pessoa, ministerio=self.ministerio, estado='RECONCILED',
            revisao=1, revisado_por=self.owner, revisado_em=self.agora,
            motivo='Revisão administrativa explícita',
        )
        values.update(kwargs)
        if values['estado'] == 'RECONCILED':
            person = values['pessoa']
            link = PessoaUsuarioVinculo.objects.filter(pessoa=person, fim__isnull=True).first()
            if link is None:
                # Uma ausência de User também exige geração NULL explícita.
                link = associar_pessoa_usuario_coerente(person, None, operador=self.owner)
            values.setdefault('vinculo_usuario_confirmado', link)
            values.setdefault('usuario_confirmado_id', link.usuario_id)
            if 'usuario_confirmado' in values:
                values.pop('usuario_confirmado_id')
        return ReconciliacaoPastoralIdentidade.objects.create(**values)

    def igreja(self, **kwargs):
        values = dict(
            igreja=self.a, ministerio_revisado=self.ministerio, estado='RECONCILED',
            revisao=1, revisado_por=self.owner, revisado_em=self.agora,
            motivo='Revisão administrativa da Igreja',
        )
        values.update(kwargs)
        if values['estado'] == 'RECONCILED':
            values.setdefault('sem_responsavel_confirmado', True)
        return ReconciliacaoPastoralIgreja.objects.create(**values)

    def test_pending_is_none_without_rows_or_writes(self):
        with CaptureQueriesContext(connection) as queries:
            self.assertIsNone(obter_reconciliacao_atual_identidade(self.pessoa, self.ministerio))
            self.assertIsNone(obter_reconciliacao_atual_igreja(self.a))
        self.assertTrue(all(q['sql'].lstrip().upper().startswith('SELECT') for q in queries))
        self.assertFalse(ReconciliacaoPastoralIdentidade.objects.exists())
        self.assertFalse(ReconciliacaoPastoralIgreja.objects.exists())

    def test_identity_without_user_and_null_snapshot(self):
        pessoa = self.person()
        record = self.identidade(pessoa=pessoa)
        self.assertIsNone(record.pessoa.usuario_id)
        self.assertIsNone(record.usuario_confirmado_id)
        self.assertEqual(obter_reconciliacao_atual_identidade(pessoa, self.ministerio), record)

    def test_user_snapshot_and_authorship_are_preserved(self):
        record = self.identidade(usuario_confirmado=self.user)
        self.assertEqual(record.usuario_confirmado, self.user)
        self.assertEqual(record.revisado_por, self.owner)
        self.assertEqual(record.revisado_em, self.agora)
        self.assertTrue(timezone.is_aware(record.created_at))

    def test_snapshot_does_not_follow_user_reassignment(self):
        record = self.identidade(usuario_confirmado=self.user)
        associar_pessoa_usuario_coerente(Pessoa.objects.get(pk=self.pessoa.pk), None, operador=operador_tecnico_pessoa_usuario_para_teste(using=(Pessoa.objects.get(pk=self.pessoa.pk))._state.db))
        record.refresh_from_db()
        self.assertEqual(record.usuario_confirmado_id, self.user.pk)
        self.assertIsNone(record.pessoa.usuario_id)
        # Retorno administrativo não certifica continuidade de login.
        self.assertEqual(obter_reconciliacao_atual_identidade(self.pessoa, self.ministerio), record)

    def test_reconciled_empty_set_is_valid_without_responsibilities(self):
        record = self.identidade(evidencias={'canonical_reviewed_church_ids': []})
        self.assertEqual(record.estado, 'RECONCILED')
        self.assertEqual(record.evidencias['canonical_reviewed_church_ids'], [])
        self.assertFalse(ResponsabilidadePastoral.objects.exists())

    def test_church_reconciled_without_pastor_is_valid(self):
        record = self.igreja()
        self.assertEqual(obter_reconciliacao_atual_igreja(self.a), record)
        self.assertFalse(ResponsabilidadePastoral.objects.exists())

    def test_three_identity_states_are_stored_independently(self):
        for state in EstadoReconciliacaoPastoral.values:
            with self.subTest(state=state):
                person = self.person()
                record = self.identidade(pessoa=person, estado=state)
                self.assertEqual(obter_reconciliacao_atual_identidade(person, self.ministerio).estado, state)
                self.assertEqual(record.estado, state)

    def test_three_church_states_are_stored(self):
        for church, state in zip(self.churches, EstadoReconciliacaoPastoral.values):
            with self.subTest(state=state):
                self.igreja(igreja=church, estado=state)
                self.assertEqual(obter_reconciliacao_atual_igreja(church).estado, state)

    def test_pending_cannot_be_persisted(self):
        for create in (self.identidade, self.igreja):
            with self.subTest(create=create.__name__), self.assertRaises(ValidationError):
                create(estado='PENDING')

    def test_identity_rejects_cross_tenant_at_creation(self):
        other = Ministerio.objects.create(nome_fantasia='Identity foreign', administrador_principal=self.owner)
        with self.assertRaisesMessage(ValidationError, 'Ministério revisado'):
            self.identidade(ministerio=other)
        self.assertFalse(ReconciliacaoPastoralIdentidade.objects.exists())

    def test_church_rejects_wrong_tenant_snapshot(self):
        other = Ministerio.objects.create(nome_fantasia='Church foreign', administrador_principal=self.owner)
        with self.assertRaisesMessage(ValidationError, 'Ministério revisado'):
            self.igreja(ministerio_revisado=other)
        self.assertFalse(ReconciliacaoPastoralIgreja.objects.exists())

    def test_identity_read_uses_persisted_tenant_and_fails_closed(self):
        record = self.identidade()
        other = Ministerio.objects.create(nome_fantasia='Person moved', administrador_principal=self.owner)
        church = Igreja.objects.create(nome_igreja='Moved person branch', ministerio=other)
        Pessoa.objects.filter(pk=self.pessoa.pk).update(igreja=church)
        with self.assertRaises(ReconciliacaoPastoralInconsistente):
            obter_reconciliacao_atual_identidade(self.pessoa, self.ministerio)
        record.refresh_from_db()
        self.assertEqual(record.ministerio_id, self.ministerio.pk)
        self.assertEqual(record.estado, 'RECONCILED')

    def test_church_snapshot_survives_move_and_read_fails_closed(self):
        record = self.igreja()
        other = Ministerio.objects.create(nome_fantasia='Church moved', administrador_principal=self.owner)
        Igreja.objects.filter(pk=self.a.pk).update(ministerio=other)
        with self.assertRaises(ReconciliacaoPastoralInconsistente):
            obter_reconciliacao_atual_igreja(self.a)
        record.refresh_from_db()
        self.assertEqual(record.ministerio_revisado_id, self.ministerio.pk)

    def test_read_is_scoped_to_requested_identity_church_and_ministry(self):
        self.identidade()
        self.igreja()
        other = Ministerio.objects.create(nome_fantasia='Other reading', administrador_principal=self.owner)
        self.assertIsNone(obter_reconciliacao_atual_identidade(self.pessoa, other))
        self.assertIsNone(obter_reconciliacao_atual_identidade(self.person(), self.ministerio))
        self.assertIsNone(obter_reconciliacao_atual_igreja(self.b))

    def test_identity_history_one_and_current_two(self):
        first = self.identidade(substituida_em=self.agora, evidencias={'canonical_reviewed_church_ids': []})
        second = self.identidade(revisao=2, estado='SUSPENDED', motivo='Nova revisão')
        self.assertEqual(obter_reconciliacao_atual_identidade(self.pessoa, self.ministerio), second)
        first.refresh_from_db()
        self.assertEqual(first.estado, 'RECONCILED')
        self.assertEqual(first.motivo, 'Revisão administrativa explícita')
        self.assertEqual(first.revisado_por, self.owner)
        self.assertEqual(first.evidencias, {'canonical_reviewed_church_ids': []})
        self.assertEqual(ReconciliacaoPastoralIdentidade.objects.count(), 2)

    def test_church_history_one_and_current_two(self):
        first = self.igreja(substituida_em=self.agora)
        second = self.igreja(revisao=2, estado='CONFLICT')
        self.assertEqual(obter_reconciliacao_atual_igreja(self.a), second)
        self.assertEqual(ReconciliacaoPastoralIgreja.objects.get(pk=first.pk).estado, 'RECONCILED')
        self.assertEqual(ReconciliacaoPastoralIgreja.objects.count(), 2)

    def test_current_identity_uniqueness_is_validated(self):
        self.identidade()
        with self.assertRaises(ValidationError):
            self.identidade(revisao=2)

    def test_current_church_uniqueness_is_validated(self):
        self.igreja()
        with self.assertRaises(ValidationError):
            self.igreja(revisao=2)

    def test_duplicate_identity_revision_is_rejected_even_historical(self):
        self.identidade(substituida_em=self.agora)
        with self.assertRaises(ValidationError):
            self.identidade(substituida_em=self.agora)

    def test_duplicate_church_revision_is_rejected_even_historical(self):
        self.igreja(substituida_em=self.agora)
        with self.assertRaises(ValidationError):
            self.igreja(substituida_em=self.agora)

    def test_reason_is_required_for_both_models(self):
        for create in (self.identidade, self.igreja):
            for reason in ('', '  \n '):
                with self.subTest(model=create.__name__, reason=reason), self.assertRaises(ValidationError):
                    create(motivo=reason)

    def test_revision_is_positive_for_both_models(self):
        for create in (self.identidade, self.igreja):
            for revision in (0, -1):
                with self.subTest(model=create.__name__, revision=revision), self.assertRaises(ValidationError):
                    create(revisao=revision)

    def test_replacement_date_cannot_precede_review(self):
        for create in (self.identidade, self.igreja):
            with self.subTest(model=create.__name__), self.assertRaises(ValidationError):
                create(substituida_em=self.agora - timedelta(seconds=1))

    def test_naive_dates_are_rejected(self):
        for create in (self.identidade, self.igreja):
            with self.subTest(model=create.__name__), self.assertRaises(ValidationError):
                create(revisado_em=self.agora.replace(tzinfo=None))

    def test_evidence_only_accepts_technical_id_lists(self):
        for evidence in ({'nome': 'PII'}, {'legacy_church_ids': ['1']}, [], {'responsibility_ids': [True]}):
            with self.subTest(evidence=evidence), self.assertRaises(ValidationError):
                self.identidade(evidencias=evidence)

    def test_original_decision_cannot_be_edited_in_place(self):
        for record in (self.identidade(), self.igreja()):
            record.estado = 'CONFLICT'
            with self.subTest(model=type(record).__name__), self.assertRaises(ValidationError):
                record.save()
            record.refresh_from_db()
            self.assertEqual(record.estado, 'RECONCILED')

    def test_historical_revision_cannot_be_reopened(self):
        for record in (self.identidade(substituida_em=self.agora), self.igreja(substituida_em=self.agora)):
            record.substituida_em = None
            with self.subTest(model=type(record).__name__), self.assertRaises(ValidationError):
                record.save()

    def test_delete_and_bulk_writes_are_blocked(self):
        for record in (self.identidade(), self.igreja()):
            model = type(record)
            for operation in (
                lambda: record.delete(), lambda: model.objects.all().delete(),
                lambda: model.objects.all().update(estado='CONFLICT'),
                lambda: model.objects.bulk_update([record], ['estado']),
                lambda: model.objects.bulk_create([]),
            ):
                with self.subTest(model=model.__name__), self.assertRaises(ValidationError):
                    operation()
            self.assertTrue(model.objects.filter(pk=record.pk).exists())

    def test_identity_church_tenant_and_author_fks_protect_history(self):
        self.identidade(usuario_confirmado=self.user)
        self.igreja()
        for obj in (self.pessoa, self.a, self.ministerio, self.user, self.owner):
            with self.subTest(model=type(obj).__name__), self.assertRaises(ProtectedError):
                obj.delete()

    def test_read_only_service_does_not_update_state_or_evidence(self):
        identity = self.identidade()
        church = self.igreja()
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(obter_reconciliacao_atual_identidade(self.pessoa, self.ministerio), identity)
            self.assertEqual(obter_reconciliacao_atual_igreja(self.a), church)
        self.assertTrue(all(q['sql'].lstrip().upper().startswith('SELECT') for q in queries))

    def test_decisions_preserve_legacy_observation_but_restrict_hybrid_context(self):
        self.legacy(self.a)
        original = resolver_contextos_atuacao(self.user)
        self.assertTrue(any(c.tipo == 'pastor-local' for c in original))
        previous = ()
        for revision, state in enumerate(EstadoReconciliacaoPastoral.values, 1):
            # Preparação direta da fixture; nenhum workflow produtivo é chamado.
            for record in previous:
                record.substituida_em = self.agora
                record.save(update_fields=['substituida_em'])
            previous = (
                self.identidade(estado=state, revisao=revision),
                self.igreja(estado=state, revisao=revision),
            )
            with self.subTest(state=state):
                self.assertEqual(obter_reconciliacao_atual_identidade(self.pessoa, self.ministerio).estado, state)
                self.assertEqual(obter_reconciliacao_atual_igreja(self.a).estado, state)
                self.assertEqual(resolver_contextos_pastorais_legados(self.user), original)
                self.assertFalse(any(ctx.tipo == 'pastor-local' for ctx in resolver_contextos_atuacao(self.user)))
