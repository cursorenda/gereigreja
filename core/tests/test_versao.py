from io import StringIO
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from core.templatetags.versao import get_versao_gereigreja


class FooterVersionTests(SimpleTestCase):
    @override_settings(DEBUG=False)
    def test_uses_first_release_heading_before_legacy_heading(self):
        changelog = '# v1.14.26 — 25/08/2026\n## v1.14.1 — 08/07/2026\n'
        with (
            patch('core.templatetags.versao._versao_cache', None),
            patch('core.templatetags.versao._data_cache', None),
            patch('core.templatetags.versao.open', return_value=StringIO(changelog)),
        ):
            self.assertEqual(get_versao_gereigreja(), 'v1.14.26 — 25/08/2026')

    def test_app_footer_nao_duplica_prefixo_v(self):
        from pathlib import Path
        content = Path('templates/includes/app_footer.html').read_text(encoding='utf-8')
        self.assertIn('{{ versao_sistema }}', content)
        self.assertNotIn('v{{ versao_sistema }}', content)

    def test_auth_footer_usa_acentuacao_e_sem_prefixo_duplicado(self):
        from pathlib import Path
        content = Path('templates/includes/auth_footer.html').read_text(encoding='utf-8')
        self.assertIn('Versão {{ versao_sistema }}', content)
        self.assertIn('Política de Privacidade', content)
        self.assertIn('Termos &amp; Condições', content)
        self.assertNotIn('Versao {{ versao_sistema }}', content)
        self.assertNotIn('>Politica de Privacidade<', content)
        self.assertNotIn('>Termos &amp; Condicoes<', content)

    def test_auth_footer_renderiza_versao_sem_duplicar_v(self):
        from django.template import Context, Template
        tpl = Template(
            "{% load versao %}{% get_versao_gereigreja as versao_sistema %}"
            "Versão {{ versao_sistema }}"
        )
        with (
            patch('core.templatetags.versao._versao_cache', 'v1.16.0'),
            patch('core.templatetags.versao._data_cache', '09/12/2026'),
            override_settings(DEBUG=False),
        ):
            rendered = tpl.render(Context({}))
        self.assertEqual(rendered, 'Versão v1.16.0 — 09/12/2026')
        self.assertNotIn('vv1.16.0', rendered)
