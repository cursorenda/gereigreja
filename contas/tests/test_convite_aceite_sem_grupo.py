from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase

from configuracao.models import Igreja, Ministerio, PerfilUsuario
from contas.constants import ADMIN_MINISTERIO
from contas.models import Convite


User = get_user_model()


class ConviteAceiteSemGrupoTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user('admin@example.com', password='Test12345!')
        self.ministerio = Ministerio.objects.create(nome_fantasia='Min', administrador_principal=self.admin, ativo=True)
        self.igreja = Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Igreja', tipo_igreja='independente')
        PerfilUsuario.objects.create(user=self.admin, ministerio=self.ministerio)
        g, _ = Group.objects.get_or_create(name=ADMIN_MINISTERIO)
        self.admin.groups.add(g)

    def test_novo_usuario_aceita_convite_sem_grupo_vai_para_aguardando_acesso(self):
        convite = Convite.objects.create(email_convidado='pastor@example.com', ministerio=self.ministerio, remetente=self.admin, status='pendente')
        resp = self.client.post(f'/contas/aceitar/{convite.token}/', {
            'primeiro_nome': 'Pastor', 'ultimo_nome': 'Local',
            'senha': 'SenhaForte123!', 'confirmar_senha': 'SenhaForte123!',
        }, follow=False)
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/contas/aguardando-acesso/', resp['Location'])
        convite.refresh_from_db()
        self.assertEqual(convite.status, 'aceito')
        pastor = User.objects.get(email__iexact='pastor@example.com')
        self.assertEqual(list(pastor.groups.values_list('name', flat=True)), [])

    def test_usuario_logado_com_grupo_aceita_convite_vai_para_secretaria(self):
        existente = User.objects.create_user('existente@example.com', email='existente@example.com', password='Test12345!')
        PerfilUsuario.objects.create(user=existente, ministerio=self.ministerio)
        g, _ = Group.objects.get_or_create(name=ADMIN_MINISTERIO)
        existente.groups.add(g)
        convite = Convite.objects.create(email_convidado='existente@example.com', ministerio=self.ministerio, remetente=self.admin, status='pendente')
        self.client.force_login(existente)
        resp = self.client.get(f'/contas/aceitar/{convite.token}/', follow=False)
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/secretaria/', resp['Location'])
