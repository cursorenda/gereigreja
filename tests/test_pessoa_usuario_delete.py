from unittest import skipUnless
from unittest.mock import patch

from django.conf import settings
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.messages.storage.fallback import FallbackStorage
from django.db.models.deletion import ProtectedError
from django.test import RequestFactory, TestCase

from auditoria.admin_site import auditoria_admin_site
from secretaria.models import Membro, Pessoa, PessoaUsuarioVinculo
from secretaria.pessoa_usuario_guards import EscritaDiretaPessoaUsuario
from tests import test_pessoa_usuario_support as fixtures
from tests import test_pessoa_usuario_multidb as multidb_fixtures
from tests.support.pessoa_usuario import (
    associar_pessoa_usuario_coerente, criar_pessoa_legada_sem_historico_para_teste,
    forcar_estado_legado_pessoa_usuario_para_teste,
)


class PessoaUsuarioDeleteTests(TestCase):
    setUp = fixtures.PessoaUsuarioSupportTests.setUp
    normal = fixtures.PessoaUsuarioSupportTests.normal

    def test_unlinked_user_remains_protected_by_history(self):
        person = self.normal()
        associar_pessoa_usuario_coerente(person, None, operador=self.operator)
        self.assertIsNone(person.usuario_id)
        self.assertEqual(PessoaUsuarioVinculo.objects.filter(pessoa=person).count(), 2)
        with self.assertRaises(ProtectedError):
            self.user.delete()
        self.assertTrue(get_user_model().objects.filter(pk=self.user.pk).exists())

    def test_unreferenced_user_can_be_deleted(self):
        user_pk = self.user.pk
        self.user.delete()
        self.assertFalse(get_user_model().objects.filter(pk=user_pk).exists())

    def test_current_legacy_delete_is_protect_not_projection_update(self):
        person = criar_pessoa_legada_sem_historico_para_teste(usuario=self.user, **self.fields)
        with patch('secretaria.pessoa_usuario_guards.PessoaQuerySet.update', side_effect=AssertionError('No SET_NULL')):
            with self.assertRaises(ProtectedError) as error:
                self.user.delete()
        self.assertIn(person, error.exception.protected_objects)
        person.refresh_from_db()
        self.assertEqual(person.usuario_id, self.user.pk)

    def request(self, method='get', data=None):
        request = getattr(RequestFactory(), method)('/admin/auth/user/delete/', data=data or {})
        request.user = self.admin_user
        request.session = {}
        request._messages = FallbackStorage(request)
        request._dont_enforce_csrf_checks = True
        return request

    def setup_admin(self):
        self.admin_user = get_user_model().objects.create_superuser(username='g3-admin', password='test')
        return [site._registry[get_user_model()] for site in (admin.site, auditoria_admin_site)]

    def test_both_admins_show_guidance_and_block_current_user_get_and_post(self):
        admins = self.setup_admin()
        person = criar_pessoa_legada_sem_historico_para_teste(usuario=self.user, **self.fields)
        for model_admin in admins:
            for method in ('get', 'post'):
                with self.subTest(site=model_admin.admin_site.name, method=method):
                    response = model_admin.delete_view(self.request(method, {'post': 'yes'}), str(self.user.pk))
                    self.assertEqual(response.status_code, 200)
                    self.assertIn(model_admin.protected_user_message, response.context_data['protected'])
                    self.assertTrue(get_user_model().objects.filter(pk=self.user.pk).exists())
        person.refresh_from_db()
        self.assertEqual(person.usuario_id, self.user.pk)

    def test_both_admins_explain_historical_protection_after_unlink(self):
        admins = self.setup_admin()
        person = self.normal()
        associar_pessoa_usuario_coerente(person, None, operador=self.operator)
        for model_admin in admins:
            response = model_admin.delete_view(self.request('post', {'post': 'yes'}), str(self.user.pk))
            self.assertEqual(response.status_code, 200)
            self.assertIn(model_admin.protected_user_message, response.context_data['protected'])
        self.assertTrue(get_user_model().objects.filter(pk=self.user.pk).exists())

    def test_both_admins_allow_individual_unreferenced_delete(self):
        for model_admin in self.setup_admin():
            user = get_user_model().objects.create_user(username='free-' + model_admin.admin_site.name)
            user_pk = user.pk
            response = model_admin.delete_view(self.request('post', {'post': 'yes'}), str(user_pk))
            self.assertEqual(response.status_code, 302)
            self.assertFalse(get_user_model().objects.filter(pk=user_pk).exists())

    def test_both_admins_remove_bulk_action_and_forged_action_deletes_nothing(self):
        admins = self.setup_admin()
        self.normal()
        free = get_user_model().objects.create_user(username='g3-bulk-free')
        queryset = get_user_model().objects.filter(pk__in=[self.user.pk, free.pk])
        for model_admin in admins:
            request = self.request('post', {'action': 'delete_selected', '_selected_action': [str(self.user.pk), str(free.pk)], 'post': 'yes'})
            self.assertNotIn('delete_selected', model_admin.get_actions(request))
            self.assertIsNone(model_admin.response_action(request, queryset))
            self.assertEqual(queryset.count(), 2)

    def test_both_admins_handle_protect_race_without_500(self):
        for model_admin in self.setup_admin():
            user = get_user_model().objects.create_user(username='race-' + model_admin.admin_site.name)
            request = self.request('post', {'post': 'yes'})
            with patch.object(model_admin, 'delete_model', side_effect=ProtectedError('race', [self.user])):
                response = model_admin.delete_view(request, str(user.pk))
            self.assertEqual(response.status_code, 302)
            self.assertTrue(get_user_model().objects.filter(pk=user.pk).exists())
            self.assertIn(model_admin.protected_user_message, [str(message) for message in request._messages])


@skipUnless('secondary' in settings.DATABASES, 'Use core.settings_test_multidb.')
class PessoaUsuarioDeleteMultiDBTests(TestCase):
    databases = {'default', 'secondary'} if 'secondary' in settings.DATABASES else {'default'}
    setUp = multidb_fixtures.PessoaUsuarioMultiDBTests.setUp

    def test_secondary_base_manager_and_protect_do_not_use_default(self):
        with self.assertNumQueries(0, using='default'):
            forcar_estado_legado_pessoa_usuario_para_teste(self.person, self.target)
            for model in (Pessoa, Membro):
                manager = model._base_manager.using('secondary')
                self.assertTrue(manager.filter(pk=self.person.pk).exists())
                with self.assertRaises(EscritaDiretaPessoaUsuario):
                    manager.filter(pk=self.person.pk).update(usuario_id=self.other.pk)
            with self.assertRaises(ProtectedError):
                self.target.delete(using='secondary')
            self.person.refresh_from_db(using='secondary')
            self.assertEqual(self.person.usuario_id, self.target.pk)
        # PK igual é outra identidade: o User livre no default pode ser excluído.
        default_target = self.records['default'][1]
        default_target.delete(using='default')
        self.assertTrue(get_user_model().objects.using('secondary').filter(pk=self.target.pk).exists())
