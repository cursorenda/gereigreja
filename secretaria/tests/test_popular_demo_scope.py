"""População única, vínculos reais e preservação das identidades históricas."""
from tests.support.pessoa_usuario import (associar_pessoa_usuario_coerente, operador_tecnico_pessoa_usuario_para_teste)
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command, CommandError
from django.test import TestCase

from configuracao.models import Ministerio, PerfilUsuario
from contas.contexto_atuacao import resolver_contextos_atuacao
from demo.services import (
    DEMO_CONTEXT_TYPES, DEMO_OWNER_USERNAME, DEMO_USERNAME,
    obter_identidade_demonstracao, obter_ou_criar_identidade_demonstracao,
)
from eventos.models import Evento
from notificacoes.models import Notificacao
from secretaria.models import Pessoa
from secretaria.models import ResponsabilidadePastoral
from secretaria.services_responsabilidade_pastoral import designar_responsavel_pastoral, encerrar_responsabilidade_pastoral
from django.core.exceptions import ValidationError

User = get_user_model()


class PublicDemoIdentityPasswordTests(TestCase):
    def test_new_public_identity_has_unusable_password(self):
        self.assertFalse(User.objects.filter(username=DEMO_USERNAME).exists())
        user = obter_ou_criar_identidade_demonstracao()
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertFalse(user.has_usable_password())

    def test_existing_public_identity_password_is_normalized_idempotently(self):
        existing = User.objects.create_user(username=DEMO_USERNAME, password='isolated-test-only')
        self.assertTrue(existing.has_usable_password())
        user = obter_ou_criar_identidade_demonstracao()
        self.assertEqual(user.pk, existing.pk)
        user.refresh_from_db()
        self.assertFalse(user.has_usable_password())
        password = user.password
        repeated = obter_ou_criar_identidade_demonstracao()
        repeated.refresh_from_db()
        self.assertEqual(repeated.pk, existing.pk)
        self.assertEqual(repeated.password, password)
        self.assertFalse(repeated.has_usable_password())
        self.assertEqual(User.objects.filter(username=DEMO_USERNAME).count(), 1)


class PopularDemoScopeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('popular_demo', settings='core.settings_test', stdout=StringIO())
        cls.user = obter_identidade_demonstracao()
        cls.ministerio = cls.user.perfil.ministerio

    def populate(self, **kwargs):
        call_command('popular_demo', settings='core.settings_test', stdout=StringIO(), **kwargs)

    def test_fresh_fixture_has_public_and_technical_identities_only(self):
        self.assertEqual(set(User.objects.values_list('username', flat=True)),
                         {DEMO_USERNAME, DEMO_OWNER_USERNAME})

    def test_exact_eight_contexts(self):
        contexts = resolver_contextos_atuacao(self.user)
        self.assertEqual(len(contexts), 8)
        self.assertEqual({ctx.tipo for ctx in contexts}, DEMO_CONTEXT_TYPES)

    def test_synthetic_pastoral_truth_is_idempotent_and_matches_comparator(self):
        from contas.services_pastoral_transition import comparar_fontes_pastorais
        person = Pessoa.objects.get(usuario=self.user)
        responsibility = ResponsabilidadePastoral.objects.get(igreja=person.igreja, data_fim__isnull=True)
        self.assertEqual(responsibility.pessoa_id, person.pk)
        self.assertEqual(responsibility.criado_por_id, self.ministerio.administrador_principal_id)
        self.assertIn('sintética', responsibility.motivo)
        before = list(ResponsabilidadePastoral.objects.values())
        self.populate()
        self.assertEqual(list(ResponsabilidadePastoral.objects.values()), before)
        self.assertEqual(comparar_fontes_pastorais(self.user, self.ministerio).classification, 'MATCH')
        self.assertEqual(len(resolver_contextos_atuacao(self.user)), 8)

    def test_different_active_pastor_is_preserved_and_population_rolls_back(self):
        person = Pessoa.objects.get(usuario=self.user)
        owner = self.ministerio.administrador_principal
        current = ResponsabilidadePastoral.objects.get(igreja=person.igreja, data_fim__isnull=True)
        encerrar_responsabilidade_pastoral(responsabilidade=current, usuario=owner)
        other = Pessoa.objects.create(igreja=person.igreja, nome='Synthetic alternative',
                                      tipo_pessoa=person.tipo_pessoa, status_pessoa=person.status_pessoa)
        designar_responsavel_pastoral(pessoa=other, igreja=person.igreja, usuario=owner, motivo='Fixture conflict')
        before = list(ResponsabilidadePastoral.objects.values())
        with self.assertRaises((ValidationError, CommandError)):
            self.populate()
        self.assertEqual(list(ResponsabilidadePastoral.objects.values()), before)

    def test_local_contexts_share_single_real_church(self):
        contexts = resolver_contextos_atuacao(self.user)
        local = [ctx for ctx in contexts if ctx.igreja_id]
        self.assertEqual(len({ctx.igreja_id for ctx in local}), 1)
        self.assertTrue(all(ctx.ministerio_id == self.ministerio.pk for ctx in contexts))

    def test_member_context_has_own_person(self):
        person = Pessoa.objects.get(usuario=self.user)
        self.assertEqual(person.igreja.ministerio_id, self.ministerio.pk)
        self.assertTrue(any(ctx.tipo == 'membro' for ctx in resolver_contextos_atuacao(self.user)))

    def test_professor_has_real_same_church_class(self):
        from escola_biblica.services_permissoes import get_turmas_professor
        from escola_biblica.models import Turma
        classes = Turma.objects.filter(pk__in=get_turmas_professor(self.user))
        self.assertEqual(classes.count(), 1)
        self.assertEqual(classes.get().igreja_id, Pessoa.objects.get(usuario=self.user).igreja_id)

    def test_no_shared_credential_or_technical_flags(self):
        self.assertFalse(self.user.has_usable_password())
        self.assertFalse(self.user.is_staff)
        self.assertFalse(self.user.is_superuser)

    def test_repopulation_normalizes_public_password_without_changing_identity_or_bindings(self):
        self.user.set_password('isolated-test-only')
        self.user.save(update_fields=['password'])
        self.assertTrue(self.user.has_usable_password())
        user_id = self.user.pk
        profile_id = self.user.perfil.pk
        person_id = Pessoa.objects.get(usuario=self.user).pk
        groups = set(self.user.groups.values_list('pk', flat=True))
        permissions = set(self.user.user_permissions.values_list('pk', flat=True))
        keys = tuple(ctx.chave for ctx in resolver_contextos_atuacao(self.user))
        owner_id = self.ministerio.administrador_principal_id
        user_count = User.objects.count()
        for _ in range(2):
            self.populate()
            reused = obter_identidade_demonstracao()
            self.assertEqual(reused.pk, user_id)
            self.assertFalse(reused.has_usable_password())
            self.assertTrue(reused.is_active)
            self.assertFalse(reused.is_staff)
            self.assertFalse(reused.is_superuser)
            self.assertEqual(reused.perfil.pk, profile_id)
            self.assertEqual(Pessoa.objects.get(usuario=reused).pk, person_id)
            self.assertEqual(set(reused.groups.values_list('pk', flat=True)), groups)
            self.assertEqual(set(reused.user_permissions.values_list('pk', flat=True)), permissions)
            self.assertEqual(tuple(ctx.chave for ctx in resolver_contextos_atuacao(reused)), keys)
            self.ministerio.refresh_from_db()
            self.assertEqual(self.ministerio.administrador_principal_id, owner_id)
            self.assertEqual(User.objects.count(), user_count)

    def test_new_ministry_owner_is_separate_technical_identity(self):
        self.assertEqual(self.ministerio.administrador_principal.username, DEMO_OWNER_USERNAME)
        self.assertNotEqual(self.ministerio.administrador_principal_id, self.user.pk)

    def test_new_event_author_is_primary_identity(self):
        self.assertEqual(set(Evento.objects.values_list('responsavel_id', flat=True)), {self.user.pk})

    def test_notifications_need_only_primary_identity(self):
        self.assertEqual(set(Notificacao.objects.values_list('user_id', flat=True)), {self.user.pk})

    def test_repopulation_does_not_create_legacy_users(self):
        self.populate()
        self.assertEqual(set(User.objects.values_list('username', flat=True)),
                         {DEMO_USERNAME, DEMO_OWNER_USERNAME})

    def test_repopulation_preserves_context_keys(self):
        keys = tuple(ctx.chave for ctx in resolver_contextos_atuacao(self.user))
        self.populate()
        self.assertEqual(tuple(ctx.chave for ctx in resolver_contextos_atuacao(self.user)), keys)

    def test_repopulation_preserves_legacy_flags_and_bindings(self):
        legacy = User.objects.create_user(username='demo_membro', is_active=True, is_staff=True)
        perfil = PerfilUsuario.objects.create(user=legacy, ministerio=self.ministerio)
        person = Pessoa.objects.filter(usuario__isnull=True, igreja__ministerio=self.ministerio).first()
        associar_pessoa_usuario_coerente(person, legacy, operador=operador_tecnico_pessoa_usuario_para_teste(using=(person)._state.db))
        before = (legacy.is_active, legacy.is_staff, legacy.is_superuser, perfil.pk, person.pk)
        self.populate()
        legacy.refresh_from_db()
        self.assertEqual((legacy.is_active, legacy.is_staff, legacy.is_superuser,
                          legacy.perfil.pk, Pessoa.objects.get(usuario=legacy).pk), before)

    def test_legacy_property_is_transferred_without_rewriting_event_responsibility(self):
        legacy = User.objects.create_user(username='admin_demo', is_staff=True)
        Ministerio.objects.filter(pk=self.ministerio.pk).update(administrador_principal=legacy)
        event = Evento.objects.first()
        Evento.objects.filter(pk=event.pk).update(responsavel=legacy)
        self.populate()
        event.refresh_from_db()
        self.ministerio.refresh_from_db()
        legacy.refresh_from_db()
        self.assertEqual(event.responsavel_id, legacy.pk)
        self.assertEqual(self.ministerio.administrador_principal.username, DEMO_OWNER_USERNAME)
        self.assertFalse(legacy.is_active)
        self.assertFalse(legacy.is_staff)

    def test_existing_legacy_notifications_remain_untouched(self):
        legacy = User.objects.create_user(username='demo_pastor')
        note = Notificacao.objects.create(user=legacy, ministerio=self.ministerio, message='Histórico preservado')
        self.populate()
        note.refresh_from_db()
        self.assertEqual(note.message, 'Histórico preservado')
        self.assertEqual(Notificacao.objects.filter(user=legacy).count(), 1)

    def test_target_tenant_mismatch_rolls_back(self):
        counts = (User.objects.count(), Evento.objects.count(), Pessoa.objects.count())
        with self.assertRaises(CommandError):
            self.populate(ministerio_id=self.ministerio.pk + 99999)
        self.assertEqual((User.objects.count(), Evento.objects.count(), Pessoa.objects.count()), counts)

    def test_demo_remains_active_after_population(self):
        self.populate()
        self.ministerio.refresh_from_db()
        self.assertTrue(self.ministerio.ativo)
        self.assertTrue(self.ministerio.is_demo)

    def test_population_and_isolated_reset_never_reactivate_inactive_legacy_candidates(self):
        from django.contrib.auth.backends import ModelBackend
        names = (
            'demo_admin', 'demo_pastor_local', 'demo_pastor_regional', 'demo_pastor',
            'demo_lideranca_secretaria', 'demo_lideranca_financeira', 'demo_secretario_local',
            'demo_tesoureiro', 'demo_superintendente_ebd', 'demo_professor_ebd',
            'demo_recepcao', 'demo_eventos', 'demo_midia',
        )
        candidates = {}
        for name in names:
            user = User.objects.create_user(username=name, is_active=False)
            profile = PerfilUsuario.objects.create(user=user, ministerio=self.ministerio)
            note = Notificacao.objects.create(user=user, ministerio=self.ministerio, message='Histórico')
            candidates[name] = (user.pk, profile.pk, note.pk)
        self.populate()
        call_command('reset_demo', ministerio_id=self.ministerio.pk, settings='core.settings_test', stdout=StringIO())
        self.populate()
        self.assertEqual(User.objects.count(), len(names) + 2)
        for name, (user_id, profile_id, note_id) in candidates.items():
            with self.subTest(user=name):
                user = User.objects.get(username=name)
                self.assertEqual(user.pk, user_id)
                self.assertFalse(user.is_active)
                self.assertEqual(user.perfil.pk, profile_id)
                self.assertTrue(Notificacao.objects.filter(pk=note_id, user=user, message='Histórico').exists())
                self.assertIsNone(ModelBackend().get_user(user_id))
        self.assertEqual({c.tipo for c in resolver_contextos_atuacao(obter_identidade_demonstracao())},
                         DEMO_CONTEXT_TYPES)
