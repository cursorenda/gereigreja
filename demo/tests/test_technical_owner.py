"""Propriedade estrutural, visita pública e histórico são identidades distintas."""
from tests.support.pessoa_usuario import (criar_pessoa_com_usuario_coerente, operador_tecnico_pessoa_usuario_para_teste)
from io import StringIO
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth import SESSION_KEY, get_user_model
from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import RequestFactory, TestCase
from django.urls import reverse

from configuracao.models import Ministerio, PerfilUsuario
from contas.constants import ADMIN_MINISTERIO, MEMBRO_COMUM, user_tem_grupo
from contas.contexto_atuacao import resolver_contextos_atuacao
from demo.services import (
    DEMO_CONTEXT_TYPES, DEMO_OWNER_USERNAME, DEMO_USERNAME,
    obter_identidade_demonstracao,
)
from eventos.models import Evento
from comunicacao.models import Aviso
from secretaria.models import Pessoa

User = get_user_model()


class TechnicalDemoOwnerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('popular_demo', settings='core.settings_test', stdout=StringIO())
        cls.public = obter_identidade_demonstracao()
        cls.owner = User.objects.get(username=DEMO_OWNER_USERNAME)
        cls.ministry = cls.public.perfil.ministerio

    def populate(self):
        call_command('popular_demo', ministerio_id=self.ministry.pk,
                     settings='core.settings_test', stdout=StringIO())

    def test_technical_identity_has_no_interactive_privileges(self):
        self.assertTrue(self.owner.is_active)
        self.assertFalse(self.owner.is_staff)
        self.assertFalse(self.owner.is_superuser)
        self.assertFalse(self.owner.has_usable_password())
        self.assertFalse(self.owner.groups.exists())
        self.assertFalse(self.owner.user_permissions.exists())
        self.assertFalse(PerfilUsuario.objects.filter(user=self.owner).exists())
        self.assertFalse(Pessoa.objects.filter(usuario=self.owner).exists())
        self.assertIsNone(ModelBackend().authenticate(
            None, username=DEMO_OWNER_USERNAME, password='isolated-test-only',
        ))
        self.assertNotEqual(self.owner.pk, self.public.pk)
        self.assertEqual(self.ministry.administrador_principal_id, self.owner.pk)

    def test_structural_admin_context_is_implicit_and_not_a_group_grant(self):
        self.assertTrue(user_tem_grupo(self.owner, ADMIN_MINISTERIO))
        self.assertEqual([c.tipo for c in resolver_contextos_atuacao(self.owner)], ['admin-ministerio'])
        self.assertFalse(self.owner.groups.exists())
        self.assertEqual({c.tipo for c in resolver_contextos_atuacao(self.public)}, DEMO_CONTEXT_TYPES)

    def test_public_entry_ignores_technical_username_and_keeps_exact_eight_cards(self):
        response = self.client.post(reverse('demo:demo_login'), {
            'username': DEMO_OWNER_USERNAME, 'user_id': self.owner.pk, 'perfil': 'admin',
        })
        self.assertRedirects(response, reverse('contas:contexto_atuacao'), fetch_redirect_response=False)
        self.assertEqual(self.client.session[SESSION_KEY], str(self.public.pk))
        response = self.client.get(reverse('contas:contexto_atuacao'))
        contexts = response.context['contextos_atuacao']
        self.assertEqual(len(contexts), 8)
        self.assertEqual({c.tipo for c in contexts}, DEMO_CONTEXT_TYPES)
        self.assertEqual(response.wsgi_request.user.pk, self.public.pk)

    def test_two_populations_preserve_both_identity_ids(self):
        before = list(User.objects.order_by('pk').values('pk', 'username', 'is_active', 'is_staff', 'is_superuser'))
        for _ in range(2):
            self.populate()
        self.ministry.refresh_from_db()
        self.assertEqual(self.ministry.administrador_principal_id, self.owner.pk)
        self.assertEqual(User.objects.filter(username=DEMO_OWNER_USERNAME).count(), 1)
        self.assertEqual(list(User.objects.order_by('pk').values(
            'pk', 'username', 'is_active', 'is_staff', 'is_superuser',
        )), before)
        self.assertFalse(User.objects.filter(username='admin_demo').exists())

    def test_legacy_owner_is_retired_without_rewriting_authorship_or_credentials(self):
        legacy = User.objects.create_user(username='admin_demo', is_staff=True, password='isolated-historical-only')
        legacy.groups.add(Group.objects.get_or_create(name=MEMBRO_COMUM)[0])
        credential = legacy.password
        group_ids = list(legacy.groups.values_list('pk', flat=True))
        Ministerio.objects.filter(pk=self.ministry.pk).update(administrador_principal=legacy)
        event = Evento.objects.first()
        Evento.objects.filter(pk=event.pk).update(responsavel=legacy, criado_por=legacy)
        note = Aviso.objects.create(ministerio=self.ministry, autor=legacy, titulo='Histórico', conteudo='Preservar')
        for _ in range(2):
            self.populate()
        legacy.refresh_from_db()
        event.refresh_from_db()
        note.refresh_from_db()
        self.ministry.refresh_from_db()
        self.assertFalse(legacy.is_active)
        self.assertFalse(legacy.is_staff)
        self.assertEqual(legacy.password, credential)
        self.assertEqual(list(legacy.groups.values_list('pk', flat=True)), group_ids)
        self.assertEqual(event.responsavel_id, legacy.pk)
        self.assertEqual(event.criado_por_id, legacy.pk)
        self.assertEqual(note.autor_id, legacy.pk)
        self.assertEqual(self.ministry.administrador_principal_id, self.owner.pk)
        self.assertIsNone(ModelBackend().get_user(legacy.pk))

    def test_previous_public_ownership_moves_without_changing_public_identity(self):
        person_id = Pessoa.objects.get(usuario=self.public).pk
        groups = set(self.public.groups.values_list('pk', flat=True))
        Ministerio.objects.filter(pk=self.ministry.pk).update(administrador_principal=self.public)
        self.populate()
        self.ministry.refresh_from_db()
        self.assertEqual(self.ministry.administrador_principal_id, self.owner.pk)
        self.assertEqual(obter_identidade_demonstracao().pk, self.public.pk)
        self.assertEqual(Pessoa.objects.get(usuario=self.public).pk, person_id)
        self.assertEqual(set(self.public.groups.values_list('pk', flat=True)), groups)
        self.assertEqual(len(resolver_contextos_atuacao(self.public)), 8)

    def test_isolated_reset_reuses_owner_and_restores_public_flow_without_legacy_admin(self):
        self.assertFalse(User.objects.filter(username='admin_demo').exists())
        call_command('reset_demo', ministerio_id=self.ministry.pk,
                     settings='core.settings_test', stdout=StringIO())
        self.populate()
        self.ministry.refresh_from_db()
        self.assertEqual(self.ministry.administrador_principal_id, self.owner.pk)
        self.assertEqual(obter_identidade_demonstracao().pk, self.public.pk)
        self.assertEqual({c.tipo for c in resolver_contextos_atuacao(self.public)}, DEMO_CONTEXT_TYPES)
        self.assertFalse(User.objects.filter(username='admin_demo').exists())

    def test_invalid_technical_flags_or_credential_fail_closed_without_repair(self):
        for field, value in (('is_active', False), ('is_staff', True), ('is_superuser', True)):
            with self.subTest(field=field):
                User.objects.filter(pk=self.owner.pk).update(**{field: value})
                with self.assertRaises(ValidationError):
                    self.populate()
                self.assertEqual(getattr(User.objects.get(pk=self.owner.pk), field), value)
                User.objects.filter(pk=self.owner.pk).update(**{field: getattr(self.owner, field)})
        self.owner.set_password('isolated-collision-only')
        self.owner.save(update_fields=['password'])
        with self.assertRaises(ValidationError):
            self.populate()
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.has_usable_password())

    def test_technical_groups_permissions_and_person_binding_are_not_silently_adopted(self):
        group = Group.objects.get_or_create(name=MEMBRO_COMUM)[0]
        self.owner.groups.add(group)
        with self.assertRaises(ValidationError):
            self.populate()
        self.owner.groups.remove(group)
        permission = Permission.objects.first()
        self.owner.user_permissions.add(permission)
        with self.assertRaises(ValidationError):
            self.populate()
        self.owner.user_permissions.remove(permission)
        profile = PerfilUsuario.objects.create(user=self.owner, ministerio=self.ministry)
        with self.assertRaises(ValidationError):
            self.populate()
        profile.delete()
        person = Pessoa.objects.get(usuario=self.public)
        criar_pessoa_com_usuario_coerente(usuario=self.owner, igreja=person.igreja, nome='Identidade incompatível', tipo_pessoa=person.tipo_pessoa, status_pessoa=person.status_pessoa, modelo=Pessoa, operador=operador_tecnico_pessoa_usuario_para_teste(using=(person.igreja)._state.db))
        with self.assertRaises(ValidationError):
            self.populate()

    def test_foreign_owned_tenant_blocks_technical_identity_reuse(self):
        foreign = Ministerio.objects.create(nome_fantasia='Outra organização', administrador_principal=self.owner)
        with self.assertRaises(ValidationError):
            self.populate()
        foreign.refresh_from_db()
        self.assertEqual(foreign.administrador_principal_id, self.owner.pk)

    def test_unknown_owner_or_foreign_legacy_binding_aborts_without_retirement(self):
        stranger = User.objects.create_user(username='unrecognized-owner')
        Ministerio.objects.filter(pk=self.ministry.pk).update(administrador_principal=stranger)
        with self.assertRaises(ValidationError):
            self.populate()
        self.ministry.refresh_from_db()
        self.assertEqual(self.ministry.administrador_principal_id, stranger.pk)
        legacy = User.objects.create_user(username='admin_demo', is_staff=True)
        foreign = Ministerio.objects.create(nome_fantasia='Outro tenant histórico', administrador_principal=legacy)
        Ministerio.objects.filter(pk=self.ministry.pk).update(administrador_principal=legacy)
        with self.assertRaises(ValidationError):
            self.populate()
        legacy.refresh_from_db()
        self.ministry.refresh_from_db()
        self.assertTrue(legacy.is_active)
        self.assertTrue(legacy.is_staff)
        self.assertEqual(self.ministry.administrador_principal_id, legacy.pk)
        self.assertEqual(foreign.administrador_principal_id, legacy.pk)

    def test_admin_and_staff_surfaces_deny_technical_and_retired_identities_before_execution(self):
        legacy = User.objects.create_user(username='admin_demo', is_staff=True)
        self.populate()
        legacy.refresh_from_db()
        request = RequestFactory().get('/admin/')
        request.user = self.owner
        self.assertFalse(admin.site.has_permission(request))
        with patch('configuracao.admin_dashboard.subprocess.run') as execute, \
             patch('configuracao.admin_dashboard.obter_metricas_sistema') as metrics:
            for user in (self.owner, legacy):
                self.client.force_login(user)
                self.assertEqual(self.client.get('/admin/').status_code, 302)
                self.assertEqual(self.client.get('/admin/dashboard-dev/').status_code, 302)
                self.assertEqual(self.client.post('/admin/executar-comando/', {'comando': 'backup'}).status_code, 302)
            execute.assert_not_called()
            metrics.assert_not_called()
