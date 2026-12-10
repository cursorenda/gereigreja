"""Regressões para IDs localizados na Central de Visitação.

Não utiliza banco remoto nem executa escritas fora do banco de teste Django.
"""
from pathlib import Path

from django.conf import settings
from django.template import Context, Engine
from django.test import SimpleTestCase

from secretaria.views.visitantes import _normalize_single_posted_id


class NormalizacaoIdsVisitacaoTests(SimpleTestCase):
    def test_id_decimal_ou_localizado(self):
        self.assertEqual(_normalize_single_posted_id("1125"), "1125")
        self.assertEqual(_normalize_single_posted_id("1.125"), "1125")
        self.assertEqual(_normalize_single_posted_id("12.345"), "12345")
        self.assertEqual(_normalize_single_posted_id(" 1.125 "), "1125")

    def test_id_malformado_rejeitado_sem_excecao(self):
        for value in ("1.12", "1,125", "1.125x", "-1", "1.2.5", "1 125", "", None):
            with self.subTest(value=value):
                self.assertEqual(_normalize_single_posted_id(value), "")

    def test_template_nao_localiza_ids_dos_selects(self):
        """Renderiza a expressão real de cada seletor usando USE_L10N/pt-BR."""
        path = Path(settings.BASE_DIR) / "secretaria/templates/secretaria/central_visitacao.html"
        source = path.read_text(encoding="utf-8")
        engine = Engine(builtins=["django.templatetags.l10n"])
        for variable in ("p", "g"):
            expression = '{{ ' + variable + '.pk|unlocalize }}'
            with self.subTest(variable=variable):
                self.assertIn('<option value="' + expression + '"', source)
                rendered = engine.from_string(expression).render(
                    Context({variable: {"pk": 1125}}, autoescape=True)
                )
                self.assertEqual(rendered, "1125")
