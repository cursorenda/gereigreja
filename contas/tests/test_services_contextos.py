"""Vínculos de showcase alimentam o resolver e o seletor reais, sem bypass."""
from tests.support.pessoa_usuario import (criar_pessoa_com_usuario_coerente, operador_tecnico_pessoa_usuario_para_teste)

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from configuracao.models import (
    AssinaturaMinisterio, ConfiguracaoSistema, Departamento, DepartamentoVinculo,
    Igreja, Ministerio, PerfilUsuario, Plano,
)
from contas.constants import PASTOR_LOCAL
from contas.contexto_atuacao import resolver_contextos_atuacao
from contas.contexto_atuacao_sessao import _TIPOS_INTEGRADOS
from contas.services_contextos import preparar_vinculos_contextos
from escola_biblica.models import AnoLetivo, Classe, Turma
from secretaria.models import Cargo, MembroCargo, Pessoa, StatusPessoa, TipoPessoa
from secretaria.services_pessoa_usuario import associar_usuario_a_pessoa


class ContextShowcaseBuilderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.owner = User.objects.create_user(username='showcase-owner')
        cls.ministry = Ministerio.objects.create(nome_fantasia='SHOWCASE TEST', administrador_principal=cls.owner, ativo=True)
        cls.church = Igreja.objects.get(ministerio=cls.ministry)
        ConfiguracaoSistema.objects.get_or_create(ministerio=cls.ministry)
        cls.plan = Plano.objects.create(nome='ministerio')
        AssinaturaMinisterio.objects.create(
            ministerio=cls.ministry, plano=cls.plan, status='ativa',
            data_inicio=timezone.now(), data_fim=timezone.now() + timedelta(days=30),
        )
        cls.operator = User.objects.create_user(username='showcase-operator')
        cls.operator.groups.add(Group.objects.get_or_create(name=PASTOR_LOCAL)[0])
        profile = PerfilUsuario.objects.create(user=cls.operator, ministerio=cls.ministry)
        profile.igrejas_permitidas.add(cls.church)
        cls.department = Departamento.objects.get(igreja=cls.church, codigo_interno='MISSOES')
        cls.person_type = TipoPessoa.objects.create(nome='SHOWCASE MEMBER')
        cls.person_status = StatusPessoa.objects.create(nome='SHOWCASE ACTIVE')

    def setUp(self):
        self.user = get_user_model().objects.create_user(username='neutral-multirole')

    def build(self, **overrides):
        arguments = dict(usuario=self.user, igreja=self.church, tipos=_TIPOS_INTEGRADOS,
                         operador=self.owner,
                         departamento=self.department, operador_equipes=self.operator)
        arguments.update(overrides)
        return preparar_vinculos_contextos(**arguments)

    def counts(self):
        models = (get_user_model(), Group, PerfilUsuario, Pessoa, TipoPessoa, StatusPessoa, Cargo, MembroCargo,
                  AnoLetivo, Classe, Turma, DepartamentoVinculo,
                  get_user_model().groups.through, PerfilUsuario.igrejas_permitidas.through,
                  Turma.membros.through)
        return tuple(model.objects.count() for model in models)

    def test_full_catalog_from_real_resolver_without_staff_or_username_bypass(self):
        prepared = self.build()
        actual = resolver_contextos_atuacao(self.user)
        self.assertEqual(prepared, actual)
        self.assertEqual(len(actual), 12)
        self.assertEqual({ctx.tipo for ctx in actual}, set(_TIPOS_INTEGRADOS))
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_superuser)
        self.assertFalse(self.user.is_staff)
        self.assertFalse(self.user.username.startswith('demo_'))
        self.assertFalse(self.ministry.is_demo)

    def test_repeated_build_preserves_records_relations_and_stable_keys(self):
        keys = [ctx.chave for ctx in self.build()]
        counts = self.counts()
        self.assertEqual([ctx.chave for ctx in self.build()], keys)
        self.assertEqual(self.counts(), counts)

    def test_requested_subset_creates_only_needed_sources(self):
        before = (Pessoa.objects.count(), Cargo.objects.count(), Turma.objects.count(),
                  DepartamentoVinculo.objects.count())
        contexts = self.build(tipos={'equipe-eventos'}, departamento=None, operador_equipes=None)
        self.assertEqual([ctx.tipo for ctx in contexts], ['equipe-eventos'])
        self.assertEqual((Pessoa.objects.count(), Cargo.objects.count(), Turma.objects.count(),
                          DepartamentoVinculo.objects.count()), before)

    def test_all_families_activate_through_real_selector_session_and_template(self):
        contexts = self.build()
        self.client.force_login(self.user)
        url = reverse('contas:contexto_atuacao')
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'contas/contexto_atuacao.html')
        self.assertEqual([ctx.chave for ctx in response.context['contextos_atuacao']],
                         [ctx.chave for ctx in contexts])
        for context in contexts:
            with self.subTest(tipo=context.tipo):
                response = self.client.post(url, {'chave': context.chave, 'departamento_id': -1})
                self.assertRedirects(response, context.url_destino, fetch_redirect_response=False)
                self.assertEqual(self.client.session['contexto_atuacao'], context.chave)

    def test_renamed_neutral_user_keeps_contexts_without_username_rules(self):
        keys = [ctx.chave for ctx in self.build()]
        self.user.username = 'another-neutral-identity'
        self.user.save(update_fields=['username'])
        self.assertEqual([ctx.chave for ctx in self.build()], keys)

    def test_unknown_type_rejected_without_writes(self):
        before = self.counts()
        with self.assertRaises(ValidationError):
            self.build(tipos={'artificial-context'})
        self.assertEqual(self.counts(), before)

    def test_privileged_users_rejected_instead_of_downgraded(self):
        for flag in ('is_staff', 'is_superuser'):
            setattr(self.user, flag, True)
            self.user.save(update_fields=[flag])
            with self.assertRaises(ValidationError):
                self.build()
            self.assertFalse(PerfilUsuario.objects.filter(user=self.user).exists())
            setattr(self.user, flag, False)
            self.user.save(update_fields=[flag])

    def test_conflicting_profile_or_person_is_preserved_without_cross_tenant_write(self):
        foreign = Ministerio.objects.create(nome_fantasia='FOREIGN SHOWCASE', administrador_principal=self.operator)
        foreign_church = Igreja.objects.get(ministerio=foreign)
        profile = PerfilUsuario.objects.create(user=self.user, ministerio=foreign)
        with self.assertRaises(ValidationError):
            self.build()
        profile.refresh_from_db()
        self.assertEqual(profile.ministerio_id, foreign.pk)
        profile.ministerio = self.ministry
        profile.save(update_fields=['ministerio'])
        person = criar_pessoa_com_usuario_coerente(usuario=self.user, igreja=foreign_church, nome='Foreign identity', tipo_pessoa=self.person_type, status_pessoa=self.person_status, modelo=Pessoa, operador=operador_tecnico_pessoa_usuario_para_teste(using=(foreign_church)._state.db))
        with self.assertRaises(ValidationError):
            self.build()
        person.refresh_from_db()
        self.assertEqual(person.igreja_id, foreign_church.pk)
        self.assertFalse(self.user.groups.exists())

    def test_other_church_department_rejected_without_writes(self):
        other = Igreja.objects.create(ministerio=self.ministry, nome_igreja='OTHER SHOWCASE')
        department = Departamento.objects.get(igreja=other, codigo_interno='MISSOES')
        before = self.counts()
        with self.assertRaises(ValidationError):
            self.build(departamento=department)
        self.assertEqual(self.counts(), before)

    def test_foreign_allowed_church_is_rejected_without_repairing_profile(self):
        foreign = Ministerio.objects.create(nome_fantasia='FOREIGN ALLOWED', administrador_principal=self.owner)
        foreign_church = Igreja.objects.get(ministerio=foreign)
        profile = PerfilUsuario.objects.create(user=self.user, ministerio=self.ministry)
        profile.igrejas_permitidas.add(foreign_church)
        before = self.counts()
        with self.assertRaises(ValidationError):
            self.build()
        self.assertEqual(self.counts(), before)
        self.assertEqual(list(profile.igrejas_permitidas.all()), [foreign_church])

    def test_missing_module_rolls_back_prepared_sources_and_groups(self):
        self.plan.permite_modulo_financeiro = False
        self.plan.save(update_fields=['permite_modulo_financeiro'])
        before = self.counts()
        with self.assertRaises(ValidationError):
            self.build()
        self.assertEqual(self.counts(), before)

    def test_ambiguous_active_teaching_bindings_fail_closed(self):
        person = Pessoa.objects.create(igreja=self.church, nome='Teacher',
                                       tipo_pessoa=self.person_type, status_pessoa=self.person_status)
        associar_usuario_a_pessoa(person, self.user, self.owner, 'Fixture docente com associação controlada')
        person.refresh_from_db(fields=['usuario'])
        cargo = Cargo.objects.create(nome='Professor EBD', is_ebd=True)
        for _ in range(2):
            MembroCargo.objects.create(membro=person, cargo=cargo, data_inicio=timezone.localdate())
        before = self.counts()
        with self.assertRaises(ValidationError):
            self.build()
        self.assertEqual(self.counts(), before)

    def test_department_write_uses_canonical_operator_policy(self):
        before = self.counts()
        with self.assertRaises(ValidationError):
            self.build(operador_equipes=None)
        self.assertEqual(self.counts(), before)

    def test_ambiguous_showcase_turma_is_not_selected_arbitrarily(self):
        self.build()
        original = Turma.objects.get(membros__usuario=self.user)
        Turma.objects.create(igreja=original.igreja, classe=original.classe,
                             ano_letivo=original.ano_letivo, nome=original.nome)
        before = self.counts()
        with self.assertRaises(ValidationError):
            self.build()
        self.assertEqual(self.counts(), before)

    def test_revoked_teaching_changes_real_derivation(self):
        self.build()
        MembroCargo.objects.filter(membro__usuario=self.user).update(data_fim=timezone.localdate())
        actual = {ctx.tipo for ctx in resolver_contextos_atuacao(self.user)}
        self.assertNotIn('professor-ebd', actual)
        self.assertEqual(actual, set(_TIPOS_INTEGRADOS) - {'professor-ebd'})


class LocalContextShowcaseCommandTests(TestCase):
    def test_local_command_preparation_is_idempotent_in_isolated_test_database(self):
        from secretaria.management.commands.popular_ambiente_local import preparar_ambiente_local
        from secretaria.management.commands.popular_contextos_qa_local import preparar_qa_local

        preparar_ambiente_local(password='isolated-test-only', permitir_settings_test=True)
        user, contexts = preparar_qa_local(password='isolated-qa-test-only', permitir_settings_test=True)
        self.assertEqual(len(contexts), 12)
        count = Pessoa.objects.count()
        again, repeated = preparar_qa_local(permitir_settings_test=True)
        self.assertEqual(user.pk, again.pk)
        self.assertEqual(contexts, repeated)
        self.assertEqual(Pessoa.objects.count(), count)

    @override_settings(SETTINGS_MODULE='core.settings')
    def test_local_command_rejects_nonlocal_settings_before_writes(self):
        from secretaria.management.commands.popular_contextos_qa_local import preparar_qa_local
        from django.core.management.base import CommandError

        with self.assertNumQueries(0), self.assertRaises(CommandError):
            preparar_qa_local(password='never-used')
        self.assertFalse(get_user_model().objects.filter(username='qa_contextos_local').exists())
