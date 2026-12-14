from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from configuracao.models import Igreja, Ministerio, PerfilUsuario
from contas.constants import ADMIN_MINISTERIO


User = get_user_model()


class JornadaEstruturaIgrejaTests(TestCase):
    def setUp(self):
        self.grupo_admin, _ = Group.objects.get_or_create(name=ADMIN_MINISTERIO)
        self._ctx_patchers = [
            patch('contas.contexto_atuacao_enforcement.resposta_contexto_ministerial', return_value=None),
            patch('contas.contexto_atuacao_enforcement.obter_contexto_atuacao_ativo', return_value=None),
        ]
        for p in self._ctx_patchers:
            p.start()

    def tearDown(self):
        for p in self._ctx_patchers:
            p.stop()

    def _criar_admin(self, email, nome_ministerio='Ministerio Jornada'):
        user = User.objects.create_user(username=email, email=email, password='SenhaForte123!')
        user.groups.add(self.grupo_admin)
        ministerio = Ministerio.objects.create(nome_fantasia=nome_ministerio, administrador_principal=user, ativo=True)
        PerfilUsuario.objects.get_or_create(user=user, defaults={'ministerio': ministerio})
        PerfilUsuario.objects.filter(user=user).update(ministerio=ministerio)
        igreja = Igreja.objects.get(ministerio=ministerio)  # sede criada pelo sinal
        return user, ministerio, igreja

    def _login(self, user, igreja):
        self.client.force_login(user)
        session = self.client.session
        session['igreja_ativa_id'] = igreja.id
        session['ministerio_ativo_id'] = igreja.ministerio_id
        session.save()

    def _post(self, resposta, confirmar=True):
        url = reverse('configuracao:jornada_estrutura_igreja')
        data = {'resposta': resposta}
        if confirmar:
            data['confirmar'] = '1'
        return self.client.post(url, data)

    def test_post_confirma_independente(self):
        user, ministerio, igreja = self._criar_admin('indep@test.local', 'Min Indep')
        # deixa estrutura independente (única)
        igreja.nome_igreja = 'Igreja Unica'
        igreja.tipo_igreja = 'independente'
        igreja.igreja_superior = None
        igreja.save()
        self._login(user, igreja)

        resp = self._post('independente', confirmar=True)
        self.assertIn(resp.status_code, (200, 302))
        ministerio.refresh_from_db()
        self.assertIsNotNone(ministerio.jornada_estrutura_organizada_em)

    def test_post_confirma_sede_unica(self):
        user, ministerio, sede = self._criar_admin('sede@test.local', 'Min Sede')
        # sinal já deixou 1 sede
        self.assertEqual(sede.tipo_igreja, 'sede')
        self.assertEqual(Igreja.objects.filter(ministerio=ministerio).count(), 1)
        self._login(user, sede)

        resp = self._post('sede', confirmar=True)
        self.assertIn(resp.status_code, (200, 302))
        ministerio.refresh_from_db()
        self.assertIsNotNone(ministerio.jornada_estrutura_organizada_em)

    def test_estrutura_legada_mostra_revisao_e_nao_confirma(self):
        user, ministerio, sede = self._criar_admin('legado@test.local', 'Min Legado')
        # cria inconsistência legada: segunda sede sem clean
        Igreja.objects.create(ministerio=ministerio, nome_igreja='Sede Legada 2', tipo_igreja='sede')
        self._login(user, sede)

        get_resp = self.client.get(reverse('configuracao:jornada_estrutura_igreja'))
        self.assertEqual(get_resp.status_code, 200)
        content = get_resp.content.decode('utf-8', errors='ignore')
        self.assertIn('Revise a estrutura do seu ministério', content)
        self.assertIn('Sede Legada 2', content)

        resp = self._post('sede', confirmar=True)
        self.assertEqual(resp.status_code, 400)
        ministerio.refresh_from_db()
        self.assertIsNone(ministerio.jornada_estrutura_organizada_em)

    def test_post_repetido_e_idempotente(self):
        user, ministerio, sede = self._criar_admin('idem@test.local', 'Min Idem')
        self._login(user, sede)

        resp1 = self._post('sede', confirmar=True)
        self.assertIn(resp1.status_code, (200, 302))
        ministerio.refresh_from_db()
        primeiro = ministerio.jornada_estrutura_organizada_em
        self.assertIsNotNone(primeiro)

        resp2 = self._post('sede', confirmar=True)
        self.assertIn(resp2.status_code, (200, 302))
        ministerio.refresh_from_db()
        segundo = ministerio.jornada_estrutura_organizada_em
        self.assertEqual(primeiro, segundo)
        # continua sendo uma única sede / sem duplicação estrutural
        self.assertEqual(Igreja.objects.filter(ministerio=ministerio, tipo_igreja='sede').count(), 1)

    def test_usuario_de_outro_ministerio_nao_confirma_ministerio_alvo(self):
        user_a, ministerio_a, sede_a = self._criar_admin('a@test.local', 'Min A')
        user_b, ministerio_b, sede_b = self._criar_admin('b@test.local', 'Min B')
        # usuário B logado no contexto do próprio ministério B
        self._login(user_b, sede_b)

        resp = self._post('sede', confirmar=True)
        self.assertIn(resp.status_code, (200, 302, 403))
        ministerio_a.refresh_from_db()
        ministerio_b.refresh_from_db()
        # não pode confirmar o ministério A
        self.assertIsNone(ministerio_a.jornada_estrutura_organizada_em)
        # se confirmou algo, foi apenas o próprio ministério B (permitido); mas garantimos isolamento de A
        # (B tem sede única válida, então confirmação do próprio contexto é idempotente/ok)
        # o importante: A permanece sem confirmação
        self.assertIsNone(ministerio_a.jornada_estrutura_organizada_em)

    def test_sem_permissao_nao_confirma(self):
        admin, ministerio, sede = self._criar_admin('admin@test.local', 'Min SemPerm')
        # usuário sem grupo admin
        user = User.objects.create_user(username='comum@test.local', email='comum@test.local', password='SenhaForte123!')
        PerfilUsuario.objects.get_or_create(user=user, defaults={'ministerio': ministerio})
        PerfilUsuario.objects.filter(user=user).update(ministerio=ministerio)
        self._login(user, sede)

        resp = self._post('sede', confirmar=True)
        self.assertIn(resp.status_code, (302, 403))
        ministerio.refresh_from_db()
        self.assertIsNone(ministerio.jornada_estrutura_organizada_em)
