"""Entrada única e compatibilidade das URLs históricas, sem autenticação por perfil."""
from unittest.mock import patch

from django.contrib.auth import SESSION_KEY, get_user_model
from django.contrib.messages import get_messages
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

User = get_user_model()


class DemoLoginViewTests(TestCase):
    """Testa demo_login_view() end-to-end via cliente de teste."""

    @classmethod
    def setUpTestData(cls):
        from io import StringIO
        from django.core.management import call_command
        from demo.services import obter_identidade_demonstracao

        call_command('popular_demo', settings='core.settings_test', stdout=StringIO())
        cls.unified = obter_identidade_demonstracao()

    def setUp(self):
        self.login_url = reverse('demo:demo_login')

    def test_usuario_demo_existente_faz_login(self):
        """A entrada autentica a identidade única e abre o seletor."""

        response = self.client.post(self.login_url, {'perfil': 'Administrador'})

        # Login bem-sucedido redireciona (302)
        self.assertEqual(response.status_code, 302)
        # Usuario esta autenticado
        self.assertTrue(response.wsgi_request.user.is_authenticated)
        self.assertEqual(response.wsgi_request.user.pk, self.unified.pk)
        self.assertEqual(response.url, reverse('contas:contexto_atuacao'))

    def test_identidade_ausente_responde_mensagem_controlada(self):
        """Identidade ausente exibe mensagem genérica sem traceback."""
        with patch(
            'demo.views.obter_identidade_demonstracao',
            side_effect=User.DoesNotExist('erro interno simulado'),
        ):
            response = self.client.post(self.login_url, {'perfil': 'Membro'})

        # Indisponibilidade controlada, sem autenticação.
        self.assertEqual(response.status_code, 503)

        # Mensagem de erro controlada aparece (via storage de messages)
        messages_list = list(get_messages(response.wsgi_request))
        self.assertTrue(len(messages_list) > 0)
        self.assertIn('indisponível', str(messages_list[0]).lower())

        # Nao expoe detalhes tecnicos no HTML
        content = response.content.decode('utf-8')
        self.assertNotIn('Traceback', content)
        self.assertNotIn('Exception', content)
        self.assertNotIn('erro interno', content)
        self.assertNotIn('popular_demo', content)

    def test_identidade_ausente_nao_expoe_detalhes_internos(self):
        """Identidade ausente não expõe senhas ou caminhos internos."""
        with patch(
            'demo.views.obter_identidade_demonstracao',
            side_effect=User.DoesNotExist('falha simulada'),
        ):
            response = self.client.post(self.login_url, {'perfil': 'Administrador'})

        content = response.content.decode('utf-8')
        # Senha demo nunca deve aparecer no HTML
        self.assertNotIn('demo123', content)
        # Nenhum caminho de arquivo ou stack trace
        self.assertNotIn('File "', content)
        self.assertNotIn('.py", line', content)

    def test_perfil_invalido_nao_escolhe_identidade(self):
        """Parâmetros de perfil são ignorados pela entrada única."""
        response = self.client.post(self.login_url, {'perfil': 'Perfil Inexistente'})

        # O seletor real recebe a mesma identidade determinada no servidor.
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('contas:contexto_atuacao'))
        self.assertEqual(response.wsgi_request.user.pk, self.unified.pk)

    def test_get_rendera_formulario(self):
        """GET renderiza a ação única de entrada."""
        response = self.client.get(self.login_url)

        self.assertEqual(response.status_code, 200)
        content = response.content.decode('utf-8')
        self.assertIn('Entrar como demonstração', content)



class DemoLegacyCompatibilityTests(TestCase):
    """Os aliases não mudam identidade."""

    setUpTestData = classmethod(DemoLoginViewTests.setUpTestData.__func__)
    setUp = DemoLoginViewTests.setUp

    def test_dashboard_anonymous_goes_to_public_entry(self):
        response = self.client.get(reverse('demo:demo_dashboard'))
        self.assertRedirects(response, self.login_url, fetch_redirect_response=False)

    def test_switch_anonymous_cannot_choose_user(self):
        User.objects.create_user(username='demo_tesoureiro')
        response = self.client.post(reverse('demo:demo_trocar_perfil'), {'username': 'demo_tesoureiro'})
        self.assertRedirects(response, self.login_url, fetch_redirect_response=False)
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_dashboard_authenticated_goes_to_real_selector(self):
        self.client.force_login(self.unified)
        response = self.client.get(reverse('demo:demo_dashboard'))
        self.assertRedirects(response, reverse('contas:contexto_atuacao'), fetch_redirect_response=False)
        self.assertEqual(self.client.session[SESSION_KEY], str(self.unified.pk))

    def test_legacy_switch_ignores_existing_target_and_tenant(self):
        target = User.objects.create_user(username='demo_tesoureiro')
        self.client.force_login(self.unified)
        response = self.client.post(reverse('demo:demo_trocar_perfil'), {
            'username': target.username, 'user_id': target.pk, 'perfil': 'tesoureiro',
            'tenant': '999', 'ministerio_id': '999', 'role': 'admin',
        })
        self.assertRedirects(response, reverse('contas:contexto_atuacao'), fetch_redirect_response=False)
        self.assertEqual(self.client.session[SESSION_KEY], str(self.unified.pk))

    def test_entry_ignores_existing_legacy_user(self):
        target = User.objects.create_user(username='demo_tesoureiro')
        response = self.client.post(self.login_url, {'username': target.username, 'user_id': target.pk})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.session[SESSION_KEY], str(self.unified.pk))

    def test_entry_missing_identity_never_populates(self):
        with patch('demo.views.obter_identidade_demonstracao', side_effect=User.DoesNotExist), patch('demo.views.call_command') as command:
            response = self.client.post(self.login_url, {'username': 'demo_admin'})
        self.assertEqual(response.status_code, 503)
        self.assertNotIn(SESSION_KEY, self.client.session)
        command.assert_not_called()

    def test_invalid_resolver_subset_never_authenticates(self):
        with patch('demo.views.contextos_demonstracao_validos', side_effect=ValidationError('invalid subset')):
            response = self.client.post(self.login_url)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_legacy_catalog_and_auth_helpers_removed(self):
        from demo import views
        for name in ('DEMO_PROFILE_OPTIONS', '_demo_profile_groups', '_authenticate_demo_user',
                     '_resolve_demo_username', '_demo_redirect_home'):
            self.assertFalse(hasattr(views, name), name)

    def test_legacy_templates_are_unavailable(self):
        from django.template import TemplateDoesNotExist
        from django.template.loader import get_template
        for name in ('_perfil_selector_cards', 'demo_dashboard', 'demo_trocar_perfil', 'demo_reset'):
            with self.assertRaises(TemplateDoesNotExist):
                get_template(f'demo/{name}.html')

    def test_unavailable_context_does_not_change_user_or_session(self):
        self.client.force_login(self.unified)
        response = self.client.post(reverse('contas:contexto_atuacao'), {'chave': 'admin-ministerio:ministerio:999999'})
        self.assertRedirects(response, reverse('contas:contexto_atuacao'), fetch_redirect_response=False)
        self.assertEqual(self.client.session[SESSION_KEY], str(self.unified.pk))
        self.assertNotIn('contexto_atuacao', self.client.session)
