import os
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase, override_settings

from configuracao.models import Igreja, Ministerio, PerfilUsuario
from contas.constants import ADMIN_MINISTERIO, MEMBRO_COMUM
from deploy.models import BackupHistorico

User = get_user_model()


@override_settings(ALLOWED_HOSTS=['testserver', 'localhost', '127.0.0.1'])
class BackupCentralAutorizacaoTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='owner', password='x')
        self.ministerio = Ministerio.objects.create(
            nome_fantasia='Ministerio 1',
            administrador_principal=self.owner,
        )
        self.igreja = Igreja.objects.create(
            nome_igreja='Igreja 1',
            ministerio=self.ministerio,
            tipo_igreja='independente',
        )

        self.superuser = User.objects.create_superuser(
            username='super', email='s@example.com', password='x'
        )

        # Staff comum com contexto ministerial válido.
        # Admin de ministério NÃO deve receber acesso a backup global.
        self.staff_comum = User.objects.create_user(username='staffcomum', password='x', is_staff=True)
        grupo_membro, _ = Group.objects.get_or_create(name=MEMBRO_COMUM)
        grupo_admin, _ = Group.objects.get_or_create(name=ADMIN_MINISTERIO)
        self.staff_comum.groups.add(grupo_membro, grupo_admin)
        perfil, _ = PerfilUsuario.objects.get_or_create(
            user=self.staff_comum,
            defaults={'ministerio': self.ministerio},
        )
        if perfil.ministerio_id != self.ministerio.id:
            perfil.ministerio = self.ministerio
            perfil.save()
        perfil.igrejas_permitidas.add(self.igreja)

        self.backup = BackupHistorico.objects.create(
            arquivo='fake.json', tipo='json', tamanho_bytes=10
        )

    def _login_staff_comum(self):
        self.client.force_login(self.staff_comum)
        session = self.client.session
        session['igreja_ativa_id'] = self.igreja.id
        session.save()

    def _assert_denied_json(self, response):
        self.assertEqual(response.status_code, 403)
        self.assertIn('application/json', response.get('Content-Type', ''))
        data = response.json()
        self.assertEqual(data.get('codigo'), 'acesso_negado')
        self.assertEqual(
            data.get('erro'),
            'Acesso negado. Esta operação é restrita ao superusuário da plataforma.',
        )

    def test_staff_comum_contexto_valido_nao_pode_acoes_globais(self):
        self._login_staff_comum()
        casos = [
            ('get', '/backup/'),
            ('get', '/backup/status/'),
            ('post', '/backup/iniciar/json/'),
            ('post', '/backup/iniciar/zip/'),
            ('post', '/backup/iniciar/pg_dump/'),
            ('get', f'/backup/download/{self.backup.id}/'),
            ('delete', f'/backup/deletar/{self.backup.id}/'),
            ('get', '/backup/json/'),
            ('get', '/backup/arquivos/'),
            ('get', '/backup/custom/'),
            ('get', '/backup/sql/'),
        ]
        with patch('core.backup_views.threading.Thread') as th, \
             patch('core.backup_views.subprocess.run') as subp, \
             patch('core.backup_views._executar_backup_json') as dump_json, \
             patch('core.backup_views._adicionar_storage_ao_zip') as zipadd:
            th.return_value.start.return_value = None
            for method, url in casos:
                resp = getattr(self.client, method)(
                    url,
                    HTTP_X_REQUESTED_WITH='XMLHttpRequest',
                    HTTP_ACCEPT='application/json',
                )
                self._assert_denied_json(resp)
            self.assertFalse(th.return_value.start.called)
            self.assertFalse(subp.called)
            self.assertFalse(dump_json.called)
            self.assertFalse(zipadd.called)

    def test_superuser_pode_listar_iniciar_status_baixar_excluir(self):
        self.client.force_login(self.superuser)

        resp = self.client.get(
            '/backup/',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            HTTP_ACCEPT='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn('application/json', resp.get('Content-Type', ''))

        with patch('core.backup_views.threading.Thread') as th:
            th.return_value.start.return_value = None
            resp = self.client.post(
                '/backup/iniciar/json/',
                HTTP_X_REQUESTED_WITH='XMLHttpRequest',
                HTTP_ACCEPT='application/json',
            )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json().get('sucesso'))
        self.assertTrue(th.return_value.start.called)

        resp = self.client.get(
            '/backup/status/',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            HTTP_ACCEPT='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn('application/json', resp.get('Content-Type', ''))

        os.makedirs('backup', exist_ok=True)
        filepath = os.path.join('backup', self.backup.arquivo)
        with open(filepath, 'wb') as f:
            f.write(b'conteudo-teste')
        try:
            resp = self.client.get(f'/backup/download/{self.backup.id}/')
            self.assertEqual(resp.status_code, 200)
            try:
                resp.close()
            except Exception:
                pass
        finally:
            if os.path.exists(filepath):
                try:
                    os.remove(filepath)
                except PermissionError:
                    pass

        backup2 = BackupHistorico.objects.create(
            arquivo='fake2.json', tipo='json', tamanho_bytes=1
        )
        filepath2 = os.path.join('backup', backup2.arquivo)
        with open(filepath2, 'wb') as f:
            f.write(b'x')
        resp = self.client.delete(
            f'/backup/deletar/{backup2.id}/',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            HTTP_ACCEPT='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json().get('sucesso'))
        self.assertFalse(BackupHistorico.objects.filter(id=backup2.id).exists())
        self.assertFalse(os.path.exists(filepath2))

    def test_anonimo_recebe_401_json_para_ajax(self):
        resp = self.client.get(
            '/backup/status/',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            HTTP_ACCEPT='application/json',
        )
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp.json().get('codigo'), 'sessao_expirada')

    def test_staff_comum_nao_superuser_mesmo_com_contexto_valido_nao_passa_guard(self):
        # garante que o fixture e realmente staff comum (nao superuser) com contexto ministerial
        self.assertTrue(self.staff_comum.is_staff)
        self.assertFalse(self.staff_comum.is_superuser)
        self.assertEqual(self.staff_comum.perfil.ministerio_id, self.ministerio.id)
        self.assertTrue(self.staff_comum.perfil.igrejas_permitidas.filter(id=self.igreja.id).exists())

    def test_iniciar_e_excluir_exigem_metodos_previstos(self):
        self.client.force_login(self.superuser)
        resp = self.client.get(
            '/backup/iniciar/json/',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            HTTP_ACCEPT='application/json',
        )
        self.assertEqual(resp.status_code, 405)
        self.assertIn('application/json', resp.get('Content-Type', ''))

        resp = self.client.post(
            f'/backup/deletar/{self.backup.id}/',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            HTTP_ACCEPT='application/json',
        )
        self.assertEqual(resp.status_code, 405)
        self.assertIn('application/json', resp.get('Content-Type', ''))

    def test_csrf_permanece_ativo_no_post_de_iniciar(self):
        from django.test import Client
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.superuser)
        resp = csrf_client.post(
            '/backup/iniciar/json/',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            HTTP_ACCEPT='application/json',
        )
        self.assertEqual(resp.status_code, 403)
        # CSRF failure (n?o ? nosso acesso_negado de neg?cio)
        content_type = resp.get('Content-Type', '')
        self.assertTrue(('html' in content_type) or ('json' in content_type))
