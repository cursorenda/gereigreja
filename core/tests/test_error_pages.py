from django.test import TestCase, override_settings


@override_settings(DEBUG=False, ALLOWED_HOSTS=['testserver', 'localhost', '127.0.0.1'])
class ErrorPageHttpTests(TestCase):
    def test_404_returns_safe_not_found_page(self):
        response = self.client.get('/__rota_inexistente_teste_404__/', follow=False)
        self.assertEqual(response.status_code, 404)
        body = response.content.decode('utf-8', errors='ignore')
        self.assertIn('Página não encontrada', body)
        self.assertIn('404', body)
        self.assertNotIn('URLconf', body)
        self.assertNotIn('Traceback', body)
        self.assertNotIn("You're seeing this error because you have DEBUG = True", body)
        self.assertNotIn('Adicione', body)
