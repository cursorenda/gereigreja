from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client, TestCase
from django.urls import reverse

from configuracao.models import Igreja, Ministerio, PerfilUsuario
from contas.constants import ADMIN_MINISTERIO


User = get_user_model()


class EstruturaIgrejasIntegracaoTests(TestCase):
    def setUp(self):
        self.client = Client()
        self._ctx_patchers = [
            patch('contas.contexto_atuacao_enforcement.resposta_contexto_ministerial', return_value=None),
            patch('contas.contexto_atuacao_enforcement.obter_contexto_atuacao_ativo', return_value=None),
        ]
        for p in self._ctx_patchers:
            p.start()

    def tearDown(self):
        for p in self._ctx_patchers:
            p.stop()

    def _criar_admin_ministerio(self, email='admin@int.local'):
        user = User.objects.create_user(username=email, email=email, password='SenhaForte123!')
        grupo, _ = Group.objects.get_or_create(name=ADMIN_MINISTERIO)
        user.groups.add(grupo)
        ministerio = Ministerio.objects.create(nome_fantasia='Min Integracao', administrador_principal=user, ativo=True)
        PerfilUsuario.objects.get_or_create(user=user, defaults={'ministerio': ministerio})
        PerfilUsuario.objects.filter(user=user).update(ministerio=ministerio)
        sede = Igreja.objects.get(ministerio=ministerio)
        return user, ministerio, sede

    def _login(self, user, igreja):
        self.client.force_login(user)
        session = self.client.session
        session['igreja_ativa_id'] = igreja.id
        session['ministerio_ativo_id'] = igreja.ministerio_id
        session.save()

    def _post_igreja_data(self, **overrides):
        data = {
            'nome_igreja': 'Nova Unidade',
            'tipo_igreja': 'regional',
            'igreja_superior': '',
            'data_fundacao': '',
            'cep': '',
            'rua': '',
            'numero_casa': '',
            'complemento': '',
            'bairro_distrito': '',
            'cidade': 'São Paulo',
            'estado': 'SP',
            'pais': 'BR',
            'email': '',
            'cnpj': '',
            'telefone': '',
            'celular': '',
            'site': '',
            'pastor_local': '',
            'pastor_regional': '',
            'moeda': 'BRL',
            'ebd_periodo': '',
            'ebd_dia_semana': '',
            'ebd_horario': '',
            'ebd_pontos_presente': '10',
            'ebd_pontos_biblia': '5',
            'ebd_pontos_revista': '5',
            'ebd_pontos_oferta': '2',
            'ebd_pontos_visitante': '10',
            'observacoes': '',
        }
        data.update(overrides)
        return data

    def test_cadastro_inicial_independente_cria_uma_unica_unidade(self):
        resp = self.client.post(reverse('contas:registrar'), {
            'primeiro_nome': 'Ana',
            'ultimo_nome': 'Silva',
            'email': 'ana.indep@example.com',
            'senha': 'SenhaForte123!',
            'confirmar_senha': 'SenhaForte123!',
            'tipo_igreja': 'independente',
            'nome_igreja': 'Igreja Única',
            'nome_fantasia_org': '',
            'cidade_igreja': 'São Paulo',
            'estado_igreja': 'SP',
            'aceito_termos': True,
        })
        # pode redirecionar (sucesso) ou 200 (erro). Validamos estado do banco.
        self.assertIn(resp.status_code, (200, 302))
        user = User.objects.filter(email='ana.indep@example.com').first()
        self.assertIsNotNone(user, 'usuário do cadastro inicial deve ter sido criado')
        perfil = PerfilUsuario.objects.get(user=user)
        ministerio = perfil.ministerio
        igrejas = list(Igreja.objects.filter(ministerio=ministerio))
        self.assertEqual(len(igrejas), 1)
        self.assertEqual(igrejas[0].tipo_igreja, 'independente')
        self.assertEqual(igrejas[0].nome_igreja, 'Igreja Única')
        self.assertIsNone(igrejas[0].igreja_superior_id)

    def test_cadastro_inicial_sede_cria_uma_unica_unidade(self):
        resp = self.client.post(reverse('contas:registrar'), {
            'primeiro_nome': 'Beto',
            'ultimo_nome': 'Souza',
            'email': 'beto.sede@example.com',
            'senha': 'SenhaForte123!',
            'confirmar_senha': 'SenhaForte123!',
            'tipo_igreja': 'sede',
            'nome_igreja': 'Igreja Sede Central',
            'nome_fantasia_org': 'Ministerio Central',
            'cidade_igreja': 'Recife',
            'estado_igreja': 'PE',
            'aceito_termos': True,
        })
        self.assertIn(resp.status_code, (200, 302))
        user = User.objects.filter(email='beto.sede@example.com').first()
        self.assertIsNotNone(user, 'usuário do cadastro inicial deve ter sido criado')
        perfil = PerfilUsuario.objects.get(user=user)
        ministerio = perfil.ministerio
        igrejas = list(Igreja.objects.filter(ministerio=ministerio))
        self.assertEqual(len(igrejas), 1)
        self.assertEqual(igrejas[0].tipo_igreja, 'sede')
        self.assertEqual(igrejas[0].nome_igreja, 'Igreja Sede Central')
        self.assertIsNone(igrejas[0].igreja_superior_id)

    def test_post_criacao_interna_igreja_valida_salva_no_banco(self):
        user, ministerio, sede = self._criar_admin_ministerio('admin1@int.local')
        self._login(user, sede)
        url = reverse('configuracao:adicionar_igreja')
        with patch('configuracao.views.ministerio_pode_criar_igreja', return_value=True),              patch('configuracao.views.obter_plano_efetivo_ministerio', return_value=None):
            resp = self.client.post(url, self._post_igreja_data(
                nome_igreja='Regional Norte', tipo_igreja='regional', igreja_superior=sede.id
            ))
        self.assertIn(resp.status_code, (200, 302))
        reg = Igreja.objects.filter(ministerio=ministerio, nome_igreja='Regional Norte').first()
        self.assertIsNotNone(reg)
        self.assertEqual(reg.tipo_igreja, 'regional')
        self.assertEqual(reg.igreja_superior_id, sede.id)

    def test_post_criacao_interna_invalida_nao_salva(self):
        user, ministerio, sede = self._criar_admin_ministerio('admin2@int.local')
        self._login(user, sede)
        url = reverse('configuracao:adicionar_igreja')
        with patch('configuracao.views.ministerio_pode_criar_igreja', return_value=True),              patch('configuracao.views.obter_plano_efetivo_ministerio', return_value=None):
            resp = self.client.post(url, self._post_igreja_data(
                nome_igreja='Sede Extra', tipo_igreja='sede', igreja_superior=''
            ))
        self.assertIn(resp.status_code, (200, 302))
        self.assertFalse(Igreja.objects.filter(ministerio=ministerio, nome_igreja='Sede Extra').exists())

    def test_post_edicao_interna_preserva_vinculo_legado_e_salva_nome(self):
        user, ministerio, sede = self._criar_admin_ministerio('admin3@int.local')
        # legado inconsistente: congregação diretamente sob sede com opção desligada
        cong = Igreja.objects.create(ministerio=ministerio, nome_igreja='Cong Legada', tipo_igreja='congregacao', igreja_superior=sede)
        self._login(user, sede)
        url = reverse('configuracao:editar_igreja_config', args=[cong.id])
        resp = self.client.post(url, self._post_igreja_data(
            nome_igreja='Cong Legada Renomeada',
            tipo_igreja='congregacao',
            igreja_superior=sede.id,
        ))
        self.assertIn(resp.status_code, (200, 302))
        cong.refresh_from_db()
        self.assertEqual(cong.nome_igreja, 'Cong Legada Renomeada')
        self.assertEqual(cong.igreja_superior_id, sede.id)

    def test_post_desligamento_opcao_bloqueia_quando_ha_congregacao_direta(self):
        user, ministerio, sede = self._criar_admin_ministerio('admin4@int.local')
        ministerio.permite_congregacao_vinculo_direto_sede = True
        ministerio.save(update_fields=['permite_congregacao_vinculo_direto_sede'])
        Igreja.objects.create(ministerio=ministerio, nome_igreja='Cong Direta', tipo_igreja='congregacao', igreja_superior=sede)
        self._login(user, sede)
        url = reverse('configuracao:editar_ministerio')
        resp = self.client.post(url, {
            'nome_fantasia': ministerio.nome_fantasia,
            'razao_social': ministerio.razao_social or '',
            'cnpj': ministerio.cnpj or '',
            'telefone': ministerio.telefone or '',
            'email': ministerio.email or '',
            'modelo_carta_recomendacao': 'padrao',
            # opção desligada (checkbox ausente = False)
            'cep': '', 'rua': '', 'numero': '', 'complemento': '', 'bairro': '', 'cidade': '', 'estado': '',
        })
        self.assertIn(resp.status_code, (200, 302))
        ministerio.refresh_from_db()
        # deve continuar ligado porque há congregação direta
        self.assertTrue(ministerio.permite_congregacao_vinculo_direto_sede)
