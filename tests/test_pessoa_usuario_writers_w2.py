from tests.support.pessoa_usuario import (
    criar_pessoa_com_usuario_coerente,
    criar_pessoa_legada_sem_historico_para_teste,
    forcar_divergencia_pessoa_usuario_para_teste,
)
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from configuracao.models import Igreja, Ministerio, PerfilUsuario
from contas.contexto_atuacao import resolver_contextos_atuacao
from contas.contexto_atuacao_sessao import _TIPOS_INTEGRADOS
from contas.services_contextos import preparar_vinculos_contextos
from contas.tests import test_services_contextos as builder_test_fixtures
from demo.services import DEMO_CONTEXT_TYPES, DEMO_OWNER_USERNAME, obter_identidade_demonstracao
from secretaria.management.commands.popular_ambiente_local import MINISTERIO_NOME, preparar_ambiente_local, USUARIOS
from secretaria.management.commands.popular_contextos_qa_local import preparar_qa_local
from secretaria.models import OrigemPessoaUsuarioVinculo, Pessoa, PessoaUsuarioVinculo


class BuilderW2Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        builder_test_fixtures.ContextShowcaseBuilderTests.setUpTestData.__func__(cls)

    def setUp(self):
        self.user = get_user_model().objects.create_user(username='w2-target')

    def build(self, **overrides):
        args = dict(usuario=self.user, igreja=self.church, tipos={'membro'}, operador=self.owner)
        args.update(overrides)
        if 'pastor-local' in args['tipos']:
            args['dataset_pastoral'] = 'test-fixture'
        return preparar_vinculos_contextos(**args)

    def person(self, user=None):
        """Fixture deliberadamente sem histórico para validar caminhos W2."""
        return criar_pessoa_legada_sem_historico_para_teste(nome='Pessoa explicitamente indicada', igreja=self.church, usuario=user, tipo_pessoa=self.person_type, status_pessoa=self.person_status, modelo=Pessoa)

    def snapshot(self):
        models = (Pessoa, PessoaUsuarioVinculo, PerfilUsuario, PerfilUsuario.igrejas_permitidas.through,
                  get_user_model().groups.through)
        return [list(model.objects.order_by('pk').values()) for model in models]

    def test_new_person_has_revision_one_with_operator_and_origin(self):
        contexts = self.build()
        person = Pessoa.objects.get(usuario=self.user)
        link = PessoaUsuarioVinculo.objects.get(pessoa=person)
        self.assertEqual((link.usuario_id, link.revisao, link.origem, link.criado_por_id),
                         (self.user.pk, 1, 'BUILDER', self.owner.pk))
        self.assertEqual(contexts, resolver_contextos_atuacao(self.user))

    def test_coherent_reexecution_is_idempotent(self):
        before_contexts = self.build()
        before = list(PessoaUsuarioVinculo.objects.values())
        person_id = Pessoa.objects.get(usuario=self.user).pk
        self.assertEqual(self.build(), before_contexts)
        self.assertEqual(list(PessoaUsuarioVinculo.objects.values()), before)
        self.assertEqual(Pessoa.objects.get(usuario=self.user).pk, person_id)

    def test_explicit_existing_null_person_gets_new_association_not_baseline(self):
        person = self.person()
        self.build(pessoa=person)
        person.refresh_from_db()
        link = PessoaUsuarioVinculo.objects.get(pessoa=person)
        self.assertEqual((person.usuario_id, link.usuario_id, link.revisao, link.origem),
                         (self.user.pk, self.user.pk, 1, 'BUILDER'))

    def test_legacy_existing_user_without_history_fails_without_writes(self):
        self.person(self.user)
        before = self.snapshot()
        with self.assertRaisesMessage(ValidationError, 'baseline controlado necessário'):
            self.build()
        self.assertEqual(self.snapshot(), before)

    def test_projection_history_divergence_rejected_without_repair(self):
        self.build()
        person = Pessoa.objects.get(usuario=self.user)
        other = get_user_model().objects.create_user(username='w2-divergent-projection')
        forcar_divergencia_pessoa_usuario_para_teste(Pessoa.objects.get(pk=person.pk), usuario=other)
        before = self.snapshot()
        with self.assertRaises(ValidationError):
            self.build(usuario=other, pessoa=person)
        self.assertEqual(self.snapshot(), before)

    def test_user_already_on_other_person_is_rejected(self):
        self.build()
        candidate = self.person()
        before = self.snapshot()
        with self.assertRaises(ValidationError):
            self.build(pessoa=candidate)
        self.assertEqual(self.snapshot(), before)

    def test_explicit_person_bound_to_other_user_is_not_reassigned(self):
        other_user = get_user_model().objects.create_user(username='w2-other')
        person = self.person(other_user)
        before = self.snapshot()
        with self.assertRaises(ValidationError):
            self.build(pessoa=person)
        self.assertEqual(self.snapshot(), before)

    def test_operator_is_required_and_not_inferred_from_target(self):
        before = self.snapshot()
        with self.assertRaises(ValidationError):
            self.build(operador=None)
        self.assertEqual(self.snapshot(), before)

    def test_inactive_operator_is_reloaded_and_rejected(self):
        get_user_model().objects.filter(pk=self.owner.pk).update(is_active=False)
        before = self.snapshot()
        with self.assertRaises(ValidationError):
            self.build()
        self.assertEqual(self.snapshot(), before)

    def test_inactive_target_is_not_activated(self):
        get_user_model().objects.filter(pk=self.user.pk).update(is_active=False)
        with self.assertRaises(ValidationError):
            self.build()
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())

    def test_preparation_origins_are_explicit_and_baseline_is_rejected(self):
        for origem in (OrigemPessoaUsuarioVinculo.BASELINE, 'UNKNOWN'):
            with self.subTest(origem=origem), self.assertRaises(ValidationError):
                self.build(origem=origem)
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())

    def test_failure_after_association_rolls_back_person_history_and_profile(self):
        from secretaria.services_pessoa_usuario import associar_usuario_a_pessoa
        before = self.snapshot()

        def associate_then_fail(*args, **kwargs):
            associar_usuario_a_pessoa(*args, **kwargs)
            raise ValidationError('forced after association')

        with patch('contas.services_contextos.associar_usuario_a_pessoa', side_effect=associate_then_fail):
            with self.assertRaises(ValidationError):
                self.build()
        self.assertEqual(self.snapshot(), before)

    def test_names_and_emails_do_not_select_person(self):
        self.user.first_name = 'Rótulo coincidente'
        self.user.email = 'duplicate@example.invalid'
        self.user.save(update_fields=['first_name', 'email'])
        unrelated = self.person()
        Pessoa.objects.filter(pk=unrelated.pk).update(nome='Rótulo coincidente', email=self.user.email)
        self.build()
        associated = Pessoa.objects.get(usuario=self.user)
        self.assertNotEqual(associated.pk, unrelated.pk)
        unrelated.refresh_from_db()
        self.assertIsNone(unrelated.usuario_id)


class ControlledEnvironmentsW2Tests(TestCase):
    def seed(self):
        return preparar_ambiente_local(password='isolated-w2-only', permitir_settings_test=True)

    def populate_demo(self):
        call_command('popular_demo', settings='core.settings_test', stdout=StringIO())

    def test_local_seed_twice_preserves_people_and_association_generations(self):
        self.seed()
        people = list(Pessoa.objects.order_by('pk').values_list('pk', 'usuario_id'))
        history = list(PessoaUsuarioVinculo.objects.order_by('pk').values())
        self.seed()
        self.assertEqual(list(Pessoa.objects.order_by('pk').values_list('pk', 'usuario_id')), people)
        self.assertEqual(list(PessoaUsuarioVinculo.objects.order_by('pk').values()), history)
        self.assertEqual(len(history), len(USUARIOS))
        operator = get_user_model().objects.get(username='admin_ministerio_local')
        self.assertTrue(all(row['revisao'] == 1 and row['origem'] == 'LOCAL_SEED'
                            and row['criado_por_id'] == operator.pk for row in history))

    def test_local_seed_legacy_without_history_fails_closed(self):
        owner = get_user_model().objects.create_user(username='admin_ministerio_local')
        ministry = Ministerio.objects.create(nome_fantasia=MINISTERIO_NOME, administrador_principal=owner, ativo=True)
        user = get_user_model().objects.create_user(username='membro_local_teste')
        from secretaria.models import TipoPessoa, StatusPessoa
        person = criar_pessoa_legada_sem_historico_para_teste(usuario=user, nome='Fixture legada', igreja=Igreja.objects.get(ministerio=ministry), tipo_pessoa=TipoPessoa.objects.create(nome='Legacy W2'), status_pessoa=StatusPessoa.objects.create(nome='Legacy W2'), modelo=Pessoa)
        before_user = person.usuario_id
        before = list(Pessoa.objects.values())
        with self.assertRaisesMessage(CommandError, 'baseline controlado necessário'):
            self.seed()
        person.refresh_from_db()
        self.assertEqual(person.usuario_id, before_user)
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())
        self.assertEqual(list(Pessoa.objects.values()), before)
        self.assertEqual(get_user_model().objects.count(), 2)

    def test_local_seed_divergent_history_is_not_repaired(self):
        owner = get_user_model().objects.create_user(username='admin_ministerio_local')
        ministry = Ministerio.objects.create(nome_fantasia=MINISTERIO_NOME, administrador_principal=owner, ativo=True)
        user = get_user_model().objects.create_user(username='membro_local_teste')
        other = get_user_model().objects.create_user(username='w2-corrupt-history-user')
        from secretaria.models import TipoPessoa, StatusPessoa
        person = criar_pessoa_com_usuario_coerente(
            usuario=other, operador=owner, nome='Fixture divergente',
            igreja=Igreja.objects.get(ministerio=ministry),
            tipo_pessoa=TipoPessoa.objects.create(nome='Divergent W2'),
            status_pessoa=StatusPessoa.objects.create(nome='Divergent W2'),
        )
        forcar_divergencia_pessoa_usuario_para_teste(person, user)
        people = list(Pessoa.objects.values())
        history = list(PessoaUsuarioVinculo.objects.values())
        with self.assertRaisesMessage(CommandError, 'Projeção e vínculo corrente divergem'):
            self.seed()
        self.assertEqual(list(Pessoa.objects.values()), people)
        self.assertEqual(list(PessoaUsuarioVinculo.objects.values()), history)

    def test_demo_exact_eight_and_technical_owner_remains_separate(self):
        self.populate_demo()
        public = obter_identidade_demonstracao()
        owner = get_user_model().objects.get(username=DEMO_OWNER_USERNAME)
        person = Pessoa.objects.get(usuario=public)
        link = PessoaUsuarioVinculo.objects.get(pessoa=person, fim__isnull=True)
        contexts = resolver_contextos_atuacao(public)
        self.assertEqual(len(contexts), 8)
        self.assertEqual({ctx.tipo for ctx in contexts}, DEMO_CONTEXT_TYPES)
        self.assertEqual((link.usuario_id, link.origem, link.criado_por_id), (public.pk, 'DEMO', owner.pk))
        self.assertEqual(public.perfil.ministerio.administrador_principal_id, owner.pk)
        self.assertFalse(Pessoa.objects.filter(usuario=owner).exists())
        self.assertFalse(public.has_usable_password())
        self.assertFalse(owner.has_usable_password())
        self.assertFalse(owner.groups.exists())
        history = list(PessoaUsuarioVinculo.objects.values())
        self.populate_demo()
        self.assertEqual(list(PessoaUsuarioVinculo.objects.values()), history)

    def test_qa_exact_eleven_and_history_idempotent(self):
        self.seed()
        builder_test_fixtures.contratar_dataset_local_para_teste(
            Ministerio.objects.get(nome_fantasia=MINISTERIO_NOME),
        )
        user, contexts = preparar_qa_local(password='isolated-qa-w2', permitir_settings_test=True)
        person = Pessoa.objects.get(usuario=user)
        link = PessoaUsuarioVinculo.objects.get(pessoa=person, fim__isnull=True)
        operator = get_user_model().objects.get(username='pastor_local_teste')
        self.assertEqual((link.origem, link.criado_por_id, link.revisao), ('QA', operator.pk, 1))
        self.assertEqual(len(contexts), 11)
        self.assertNotIn('pastor-local', {context.tipo for context in contexts})
        self.assertEqual({ctx.tipo for ctx in contexts}, _TIPOS_INTEGRADOS - {'pastor-local'})
        again, repeated = preparar_qa_local(permitir_settings_test=True)
        self.assertEqual(again.pk, user.pk)
        self.assertEqual(contexts, repeated)
        self.assertEqual(PessoaUsuarioVinculo.objects.get(pessoa=person, fim__isnull=True).pk, link.pk)
        self.assertEqual(PessoaUsuarioVinculo.objects.filter(pessoa=person).count(), 1)
