from django.contrib.auth import get_user_model
from django.core.management.base import CommandError
from django.test import TestCase

from configuracao.models import Igreja, Ministerio
from secretaria.management.commands.popular_ambiente_local import preparar_ambiente_local


class PopularAmbienteLocalAmbiguidadeTests(TestCase):
    def test_duas_sedes_falha_fechada_sem_efeito_parcial(self):
        owner = get_user_model().objects.create_user(username='owner_amb', password='x')
        ministerio = Ministerio.objects.create(nome_fantasia='[LOCAL TEST] Ministério Local de Testes', administrador_principal=owner, ativo=True, is_demo=False)
        # cria duas sedes (ambiguidade)
        Igreja.objects.create(ministerio=ministerio, nome_igreja='Sede A', tipo_igreja='sede')
        Igreja.objects.create(ministerio=ministerio, nome_igreja='Sede B', tipo_igreja='sede')
        before_users = get_user_model().objects.count()
        before_igrejas = Igreja.objects.filter(ministerio=ministerio).count()
        with self.assertRaises(CommandError):
            preparar_ambiente_local(password='SenhaLocal!123', permitir_settings_test=True)
        # sem efeitos parciais: não criou novas igrejas além das 2 e não criou usuários do cenário
        self.assertEqual(Igreja.objects.filter(ministerio=ministerio).count(), before_igrejas)
        self.assertEqual(get_user_model().objects.count(), before_users)
