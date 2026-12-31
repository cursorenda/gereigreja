"""Vínculos de showcase alimentam o resolver e o seletor reais, sem bypass."""
from tests.support.pessoa_usuario import (criar_pessoa_com_usuario_coerente, operador_tecnico_pessoa_usuario_para_teste)

from datetime import timedelta
from decimal import Decimal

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
from contas.constants import PASTOR_LOCAL, SECRETARIO_LOCAL
from contas.contexto_atuacao import resolver_contextos_atuacao
from contas.contexto_atuacao_sessao import _TIPOS_INTEGRADOS
from contas.services_contextos import preparar_vinculos_contextos
from escola_biblica.models import AnoLetivo, Classe, Turma
from secretaria.models import Cargo, MembroCargo, Pessoa, StatusPessoa, TipoPessoa
from secretaria.services_pessoa_usuario import associar_usuario_a_pessoa


def contratar_dataset_local_para_teste(ministerio, *, incluir_qa=True):
    """Pré-condição explícita do teste, nunca chamada pelo builder produtivo."""
    from django.conf import settings
    from secretaria.management.commands.popular_ambiente_local import USUARIOS

    if not settings.SETTINGS_MODULE.startswith('core.settings_test'):
        raise ValidationError('Contrato sintético exclusivo de testes.')
    plano = Plano.objects.create(
        nome='ministerio', codigo_plano=f'fixture_dataset_{ministerio.pk}',
        preco_mensal=Decimal('10.00'), preco_anual=Decimal('0.00'), ativo=True,
        limite_igrejas=ministerio.igrejas.count(),
        limite_membros=len(USUARIOS) + int(incluir_qa),
        permite_modulo_secretaria=True, permite_modulo_financeiro=True,
        permite_modulo_eventos=incluir_qa, permite_modulo_escola_biblica=incluir_qa,
        permite_modulo_agenda=False, permite_modulo_comunicacao=False,
    )
    agora = timezone.now()
    return AssinaturaMinisterio.objects.create(
        ministerio=ministerio, plano=plano, status='ativa', ciclo_pagamento='mensal',
        data_inicio=agora - timedelta(days=1), data_fim=agora + timedelta(days=29),
    )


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
        cls.operator.groups.add(Group.objects.get_or_create(name=SECRETARIO_LOCAL)[0])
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
        if 'pastor-local' in arguments['tipos']:
            arguments['dataset_pastoral'] = 'test-fixture'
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
    def snapshot_dataset(self):
        from secretaria.models import (
            PessoaUsuarioVinculo, ResponsabilidadePastoral,
            ReconciliacaoPastoralIdentidade, ReconciliacaoPastoralIgreja,
        )
        return [list(model.objects.order_by('pk').values()) for model in (
            get_user_model(), Group, PerfilUsuario, Pessoa, PessoaUsuarioVinculo,
            ResponsabilidadePastoral, ReconciliacaoPastoralIdentidade,
            ReconciliacaoPastoralIgreja, Plano, AssinaturaMinisterio,
            DepartamentoVinculo, MembroCargo, Turma,
            get_user_model().groups.through, PerfilUsuario.igrejas_permitidas.through,
            Turma.membros.through,
        )]

    def test_qa_without_contract_rolls_back_and_foreign_contract_does_not_cover_it(self):
        from secretaria.management.commands.popular_ambiente_local import preparar_ambiente_local
        from secretaria.management.commands.popular_contextos_qa_local import preparar_qa_local

        preparar_ambiente_local(password='isolated-test-only', permitir_settings_test=True)
        ministry = Ministerio.objects.get(administrador_principal__username='admin_ministerio_local')
        # AUTH N4: sede canônica/auto-criada é reutilizada (sem 2ª sede ambígua) => 3 igrejas.
        self.assertEqual(ministry.igrejas.count(), 3)
        self.assertFalse(AssinaturaMinisterio.objects.filter(ministerio=ministry).exists())
        owner = get_user_model().objects.create_user(username='foreign-contract-owner')
        foreign = Ministerio.objects.create(nome_fantasia='Foreign contract fixture', administrador_principal=owner)
        for foreign_covered in (False, True):
            with self.subTest(foreign_covered=foreign_covered):
                if foreign_covered:
                    contratar_dataset_local_para_teste(foreign)
                before = self.snapshot_dataset()
                with self.assertRaisesMessage(ValidationError, 'Policy, assinatura ou vínculos não permitem'):
                    preparar_qa_local(password='isolated-qa-only', permitir_settings_test=True)
                self.assertEqual(before, self.snapshot_dataset())
                self.assertFalse(get_user_model().objects.filter(username='qa_contextos_local').exists())
                self.assertFalse(AssinaturaMinisterio.objects.filter(ministerio=ministry).exists())

    def test_uncontracted_module_is_not_granted_by_qa(self):
        from secretaria.management.commands.popular_ambiente_local import preparar_ambiente_local
        from secretaria.management.commands.popular_contextos_qa_local import preparar_qa_local

        preparar_ambiente_local(password='isolated-test-only', permitir_settings_test=True)
        ministry = Ministerio.objects.get(administrador_principal__username='admin_ministerio_local')
        subscription = contratar_dataset_local_para_teste(ministry)
        plan = subscription.plano
        plan.permite_modulo_financeiro = False
        plan.save(update_fields=['permite_modulo_financeiro'])
        before = self.snapshot_dataset()
        with self.assertRaisesMessage(ValidationError, 'Policy, assinatura ou vínculos não permitem'):
            preparar_qa_local(password='isolated-qa-only', permitir_settings_test=True)
        self.assertEqual(before, self.snapshot_dataset())

    def test_synthetic_pastoral_preparation_rejects_cross_tenant_person(self):
        from contas.services_contextos import preparar_responsabilidade_pastoral_sintetica
        from secretaria.management.commands.popular_ambiente_local import preparar_ambiente_local
        from secretaria.models import ResponsabilidadePastoral

        preparar_ambiente_local(password='isolated-test-only', permitir_settings_test=True)
        original = ResponsabilidadePastoral.objects.get(data_fim__isnull=True)
        outsider = get_user_model().objects.create_user(username='other-fixture-owner')
        ministry = Ministerio.objects.create(nome_fantasia='OTHER SYNTHETIC', administrador_principal=outsider)
        church = Igreja.objects.get(ministerio=ministry)
        before = list(ResponsabilidadePastoral.objects.values())
        with self.assertRaises(ValidationError):
            preparar_responsabilidade_pastoral_sintetica(
                pessoa=original.pessoa, igreja=church, operador=outsider, motivo='Rejected fixture',
            )
        self.assertEqual(list(ResponsabilidadePastoral.objects.values()), before)

    def test_local_command_preparation_is_idempotent_in_isolated_test_database(self):
        from secretaria.management.commands.popular_ambiente_local import preparar_ambiente_local
        from secretaria.management.commands.popular_contextos_qa_local import preparar_qa_local

        preparar_ambiente_local(password='isolated-test-only', permitir_settings_test=True)
        contratar_dataset_local_para_teste(Ministerio.objects.get(administrador_principal__username='admin_ministerio_local'))
        user, contexts = preparar_qa_local(password='isolated-qa-test-only', permitir_settings_test=True)
        self.assertEqual(len(contexts), 11)
        self.assertEqual({c.tipo for c in contexts}, set(_TIPOS_INTEGRADOS) - {'pastor-local'})
        count = Pessoa.objects.count()
        again, repeated = preparar_qa_local(permitir_settings_test=True)
        self.assertEqual(user.pk, again.pk)
        self.assertEqual(contexts, repeated)
        self.assertEqual(Pessoa.objects.count(), count)
        subscription = AssinaturaMinisterio.objects.get(ministerio=user.perfil.ministerio)
        self.assertEqual(subscription.ciclo_pagamento, 'mensal')
        self.assertEqual(subscription.plano.limite_igrejas, 3)
        self.assertEqual(subscription.plano.limite_membros, 7)
        self.assertEqual(Pessoa.objects.filter(igreja__ministerio=user.perfil.ministerio).count(), 7)
        self.assertEqual(AssinaturaMinisterio.objects.filter(ministerio=user.perfil.ministerio).count(), 1)
        self.assertFalse(subscription.id_transacao_gateway)
        from configuracao.services_assinatura import erros_capacidade_plano
        self.assertEqual(erros_capacidade_plano(user.perfil.ministerio, subscription.plano), [])
        from secretaria.models import ResponsabilidadePastoral
        self.assertFalse(ResponsabilidadePastoral.objects.filter(pessoa__usuario=user).exists())

    def test_qa_does_not_end_existing_pastoral_decision(self):
        from secretaria.management.commands.popular_ambiente_local import preparar_ambiente_local
        from secretaria.management.commands.popular_contextos_qa_local import preparar_qa_local
        from secretaria.services_responsabilidade_pastoral import designar_responsavel_pastoral, encerrar_responsabilidade_pastoral
        from secretaria.models import ResponsabilidadePastoral
        from django.core.management.base import CommandError

        preparar_ambiente_local(password='isolated-test-only', permitir_settings_test=True)
        contratar_dataset_local_para_teste(Ministerio.objects.get(administrador_principal__username='admin_ministerio_local'))
        user, _ = preparar_qa_local(password='isolated-qa-test-only', permitir_settings_test=True)
        current = ResponsabilidadePastoral.objects.get(data_fim__isnull=True)
        owner = current.igreja.ministerio.administrador_principal
        encerrar_responsabilidade_pastoral(responsabilidade=current, usuario=owner)
        designar_responsavel_pastoral(pessoa=Pessoa.objects.get(usuario=user), igreja=current.igreja,
                                     usuario=owner, motivo='Unexpected QA fixture decision')
        before = list(ResponsabilidadePastoral.objects.values())
        with self.assertRaises(CommandError):
            preparar_qa_local(permitir_settings_test=True)
        self.assertEqual(list(ResponsabilidadePastoral.objects.values()), before)

    def test_upgrade_removes_only_managed_stale_role_and_preserves_global_coverage(self):
        from secretaria.management.commands.popular_ambiente_local import preparar_ambiente_local
        from secretaria.management.commands.popular_contextos_qa_local import preparar_qa_local
        from secretaria.models import ResponsabilidadePastoral, Membro
        from contas.services_pastoral_transition import comparar_fontes_pastorais

        preparar_ambiente_local(password='isolated-test-only', permitir_settings_test=True)
        contratar_dataset_local_para_teste(Ministerio.objects.get(administrador_principal__username='admin_ministerio_local'))
        user, _ = preparar_qa_local(password='isolated-qa-test-only', permitir_settings_test=True)
        pastor = get_user_model().objects.get(username='pastor_local_teste')
        church = Pessoa.objects.get(usuario=pastor).igreja
        # Group residual não supera a Igreja já reconciliada com outro pastor.
        # AUTH N4: QA agora fica na sede (unidade principal inequívoca). Para preservar a semântica
        # (conflito pastoral na igreja da QA bloqueia pastor-local residual) sem violar N4,
        # cria-se um pastor conflitante na sede (igreja da QA); pastor_local_teste permanece na congregação.
        qa_church = Pessoa.objects.get(usuario=user).igreja
        conflict_church = qa_church
        if qa_church.pk != church.pk:
            outro = get_user_model().objects.create_user(username='pastor_sede_qa_conflict')
            outro.groups.add(Group.objects.get_or_create(name=PASTOR_LOCAL)[0])
            perfil_outro = PerfilUsuario.objects.create(user=outro, ministerio=user.perfil.ministerio)
            perfil_outro.igrejas_permitidas.add(qa_church)
            from tests.support.pessoa_usuario import criar_pessoa_com_usuario_coerente, operador_tecnico_pessoa_usuario_para_teste
            from tests.support.pastoral import pastor_explicito_para_teste
            tipo, _ = TipoPessoa.objects.get_or_create(nome='Membro')
            status, _ = StatusPessoa.objects.get_or_create(nome='Ativo')
            criar_pessoa_com_usuario_coerente(
                nome='Pastor Sede QA Conflito', usuario=outro, igreja=qa_church,
                tipo_pessoa=tipo, status_pessoa=status, modelo=Membro,
                operador=operador_tecnico_pessoa_usuario_para_teste(using='default'),
            )
            pastor_explicito_para_teste(outro, [qa_church])
        user.groups.add(Group.objects.get_or_create(name=PASTOR_LOCAL)[0])
        external = Group.objects.create(name='External QA annotation')
        user.groups.add(external)
        self.assertEqual({c.tipo for c in resolver_contextos_atuacao(user)}, set(_TIPOS_INTEGRADOS) - {'pastor-local'})
        self.assertTrue(user.groups.filter(name=PASTOR_LOCAL).exists())
        user, contexts = preparar_qa_local(permitir_settings_test=True)
        self.assertEqual(len(contexts), 11)
        self.assertNotIn('pastor-local', {c.tipo for c in contexts})
        self.assertTrue(user.groups.filter(pk=external.pk).exists())
        self.assertEqual({c.tipo for c in contexts} | {c.tipo for c in resolver_contextos_atuacao(pastor)},
                         set(_TIPOS_INTEGRADOS))
        # Invariante: QA não recebe responsabilidade pastoral ativa em nenhuma igreja.
        self.assertFalse(ResponsabilidadePastoral.objects.filter(pessoa__usuario=user, data_fim__isnull=True).exists())
        # Invariante: pastor original preserva responsabilidade ativa na sua igreja (sem efeito colateral).
        self.assertTrue(ResponsabilidadePastoral.objects.filter(data_fim__isnull=True, pessoa__usuario_id=pastor.pk, igreja=church).exists())
        # Invariante: o conflito criado na sede da QA bloqueia pastor-local residual da QA sem conceder autoridade.
        self.assertTrue(ResponsabilidadePastoral.objects.filter(data_fim__isnull=True, igreja=conflict_church).exclude(pessoa__usuario=user).exists())
        self.assertEqual(comparar_fontes_pastorais(user, conflict_church.ministerio).classification, 'EMPTY')
        self.assertEqual(comparar_fontes_pastorais(pastor, church.ministerio).classification, 'MATCH')
    def test_local_command_rejects_nonlocal_settings_before_writes(self):
        from secretaria.management.commands.popular_contextos_qa_local import preparar_qa_local
        from django.core.management.base import CommandError
        from django.conf import settings as django_settings

        # AUTH-R03: simula explicitamente settings nao-local (prod-like) para provar guarda fail-closed.
        original = getattr(django_settings, 'SETTINGS_MODULE', None)
        try:
            django_settings.SETTINGS_MODULE = 'core.settings'
            with self.assertNumQueries(0), self.assertRaises(CommandError):
                preparar_qa_local(password='never-used')
        finally:
            django_settings.SETTINGS_MODULE = original
        self.assertFalse(get_user_model().objects.filter(username='qa_contextos_local').exists())
