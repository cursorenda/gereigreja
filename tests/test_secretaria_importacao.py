from tests.support.pessoa_usuario import (
    criar_pessoa_com_usuario_coerente,
    operador_tecnico_pessoa_usuario_para_teste,
)
import os
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase, Client
from django.contrib.auth.models import Group, User, Permission
from django.urls import reverse
from openpyxl import Workbook
from secretaria.models import Pessoa, Igreja, StatusPessoa, TipoPessoa
from configuracao.models import PerfilUsuario, Plano
from contas.constants import ADMIN_MINISTERIO, SECRETARIO_LOCAL
from contas.contexto_atuacao_sessao import CONTEXTO_ATUACAO_SESSION_KEY

class ImportacaoPessoasTest(TestCase):
    def setUp(self):
        self.plano = Plano.objects.create(codigo_plano='pioneiro', nome='Entrada gratuita', limite_membros=3, limite_igrejas=0)
        principal = User.objects.create_user(username='principal', password='1234')
        self.user = User.objects.create_user(username='admin', password='1234')
        perm = Permission.objects.get(codename='add_pessoa')
        self.user.user_permissions.add(perm)
        self.client = Client()
        self.client.login(username='admin', password='1234')
        from configuracao.models import Ministerio
        self.ministerio = Ministerio.objects.create(
            nome_fantasia='Ministério Teste',
            administrador_principal=principal,
            ativo=True,
        )
        self.igreja = Igreja.objects.create(
            nome_igreja='Central', ministerio=self.ministerio, tipo_igreja='sede',
        )
        self.outra_igreja = Igreja.objects.create(
            nome_igreja='Outra Igreja', ministerio=self.ministerio,
        )
        self.perfil = PerfilUsuario.objects.create(user=self.user, ministerio=self.ministerio)
        self.perfil.igrejas_permitidas.add(self.igreja, self.outra_igreja)
        self.user.groups.add(
            Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0],
            Group.objects.get_or_create(name=SECRETARIO_LOCAL)[0],
        )
        sessao = self.client.session
        sessao['igreja_ativa_id'] = self.igreja.pk
        sessao[CONTEXTO_ATUACAO_SESSION_KEY] = f'secretario-local:igreja:{self.igreja.pk}'
        sessao.save()
        self.status = StatusPessoa.objects.create(nome='Ativo')
        self.tipo = TipoPessoa.objects.create(nome='Membro')

    def gerar_excel(self, linhas):
        wb = Workbook()
        ws = wb.active
        ws.title = "Pessoas"
        ws.append([
            "CPF", "Nome", "Nome do Pai", "Nome da Mãe", "Data de Nascimento", "Gênero", "Igreja", "Status", "Tipo",
            "Rua", "Número", "Bairro", "Cidade", "Estado", "Telefone", "E-mail"
        ])
        for linha in linhas:
            ws.append(linha)
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix='.xlsx')
        tmp_path = tmp.name
        tmp.close()
        wb.save(tmp_path)
        return tmp_path

    def test_importacao_sucesso(self):
        dados = [
            ["123.456.789-09", "João Teste", "Pai", "Mãe", "01/01/1990", "M", "Central", "Ativo", "Membro",
             "Rua A", "100", "Centro", "CidadeX", "SP", "(11) 99999-9999", "joao@teste.com"]
        ]
        tmp_path = self.gerar_excel(dados)
        with open(tmp_path, 'rb') as f:
            resp = self.client.post(reverse('secretaria:importar_pessoas'), {'arquivo': f})
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(Pessoa.objects.filter(nome="João Teste").exists())
        os.unlink(tmp_path)

    def importar_linhas_limite(self, status='Ativo', cpf='123.456.789-09'):
        caminho = self.gerar_excel([[cpf, 'Pessoa importada', '', '', '01/01/1990', 'M',
            'Central', status, 'Membro', '', '', '', '', 'SP', '', '']])
        self.addCleanup(os.unlink, caminho)
        with open(caminho, 'rb') as arquivo:
            return self.client.post(reverse('secretaria:importar_pessoas'), {'arquivo': arquivo})

    def preencher_capacidade(self):
        for i in range(3):
            Pessoa.objects.create(nome=f'Existente {i}', igreja=self.outra_igreja,
                                  tipo_pessoa=self.tipo, status_pessoa=self.status)

    def test_importacao_ativa_bloqueada_no_teto_de_todas_as_igrejas(self):
        self.preencher_capacidade()
        resposta = self.importar_linhas_limite()
        self.assertContains(resposta, 'Limite de pessoas ativas', status_code=200)
        self.assertEqual(Pessoa.objects.count(), 3)

    def test_importacao_inativa_permitida_no_teto(self):
        self.preencher_capacidade()
        StatusPessoa.objects.create(nome='Inativo')
        self.assertEqual(self.importar_linhas_limite('Inativo').status_code, 302)
        self.assertEqual(Pessoa.objects.count(), 4)

    def test_importacao_reativacao_bloqueada_sem_alterar_registro(self):
        self.preencher_capacidade()
        inativo = StatusPessoa.objects.create(nome='Inativo')
        pessoa = Pessoa.objects.create(cpf='123.456.789-09', nome='Preservada', igreja=self.igreja,
                                      tipo_pessoa=self.tipo, status_pessoa=inativo)
        self.assertContains(self.importar_linhas_limite(), 'Limite de pessoas ativas', status_code=200)
        pessoa.refresh_from_db()
        self.assertEqual((pessoa.nome, pessoa.status_pessoa_id), ('Preservada', inativo.pk))

    def test_importacao_erro_cpf(self):
        dados = [
            ["111.111.111-11", "Erro CPF", "Pai", "Mãe", "01/01/1990", "M", "Central", "Ativo", "Membro",
             "Rua A", "100", "Centro", "CidadeX", "SP", "(11) 99999-9999", "erro@teste.com"]
        ]
        tmp_path = self.gerar_excel(dados)
        with open(tmp_path, 'rb') as f:
            resp = self.client.post(reverse('secretaria:importar_pessoas'), {'arquivo': f})
        self.assertContains(resp, 'CPF inválido', status_code=200)
        os.unlink(tmp_path)

    def test_importacao_atualiza_existente(self):
        usuario_vinculado = User.objects.create_user(username='membro-vinculado')
        criar_pessoa_com_usuario_coerente(cpf="123.456.789-09", nome="Antigo", igreja=self.igreja, status_pessoa=self.status, tipo_pessoa=self.tipo, usuario=usuario_vinculado, modelo=Pessoa, operador=operador_tecnico_pessoa_usuario_para_teste(using=(self.igreja)._state.db))
        dados = [
            ["123.456.789-09", "Novo Nome", "Pai", "Mãe", "01/01/1990", "M", "Central", "Ativo", "Membro",
             "Rua B", "200", "BairroY", "CidadeY", "SP", "(11) 98888-8888", "novo@teste.com"]
        ]
        tmp_path = self.gerar_excel(dados)
        with open(tmp_path, 'rb') as f:
            resp = self.client.post(reverse('secretaria:importar_pessoas'), {'arquivo': f})
        self.assertEqual(resp.status_code, 302)
        pessoa = Pessoa.objects.get(cpf="123.456.789-09")
        self.assertEqual(pessoa.nome, "Novo Nome")
        self.assertEqual(pessoa.rua, "Rua B")
        self.assertEqual(pessoa.usuario_id, usuario_vinculado.pk)
        os.unlink(tmp_path)

    def test_importacao_erro_data(self):
        dados = [
            ["123.456.789-09", "Data Errada", "Pai", "Mãe", "1990-01-01", "M", "Central", "Ativo", "Membro",
             "Rua A", "100", "Centro", "CidadeX", "SP", "(11) 99999-9999", "data@teste.com"]
        ]
        tmp_path = self.gerar_excel(dados)
        with open(tmp_path, 'rb') as f:
            resp = self.client.post(reverse('secretaria:importar_pessoas'), {'arquivo': f})
        self.assertContains(resp, 'Data de nascimento deve estar no formato dd/mm/aaaa', status_code=200)
        os.unlink(tmp_path)

    def test_contexto_local_nao_permite_importar_para_outra_igreja(self):
        dados = [
            ["123.456.789-09", "Fora do contexto", "Pai", "Mãe", "01/01/1990", "M",
             "Outra Igreja", "Ativo", "Membro", "Rua A", "100", "Centro",
             "CidadeX", "SP", "(11) 99999-9999", "fora@teste.com"]
        ]
        tmp_path = self.gerar_excel(dados)
        with open(tmp_path, 'rb') as arquivo:
            resposta = self.client.post(reverse('secretaria:importar_pessoas'), {'arquivo': arquivo})
        self.assertContains(resposta, 'Igreja não encontrada no escopo autorizado', status_code=200)
        self.assertFalse(Pessoa.objects.filter(cpf='123.456.789-09').exists())
        os.unlink(tmp_path)

    def test_contexto_admin_ministerio_permite_igreja_do_mesmo_ministerio(self):
        dados = [
            ["123.456.789-09", "Importada no Ministério", "Pai", "Mãe", "01/01/1990", "M",
             "Outra Igreja", "Ativo", "Membro", "Rua A", "100", "Centro",
             "CidadeX", "SP", "(11) 99999-9999", "admin@teste.com"]
        ]
        tmp_path = self.gerar_excel(dados)
        contexto = SimpleNamespace(
            tipo='admin-ministerio',
            escopo_tipo='ministerio',
            escopo_id=self.ministerio.pk,
            ministerio_id=self.ministerio.pk,
            igreja_id=None,
        )
        with patch(
            'secretaria.views_importacao.obter_contexto_atuacao_ativo',
            return_value=contexto,
        ):
            with open(tmp_path, 'rb') as arquivo:
                resposta = self.client.post(
                    reverse('secretaria:importar_pessoas'), {'arquivo': arquivo},
                )
        self.assertEqual(resposta.status_code, 302)
        self.assertTrue(Pessoa.objects.filter(
            cpf='123.456.789-09', igreja=self.outra_igreja,
        ).exists())
        os.unlink(tmp_path)

    def test_cpf_existente_em_outra_igreja_nao_move_pessoa(self):
        pessoa = Pessoa.objects.create(
            cpf='123.456.789-09', nome='Pessoa em outra igreja',
            igreja=self.outra_igreja, status_pessoa=self.status, tipo_pessoa=self.tipo,
        )
        dados = [
            ["123.456.789-09", "Tentativa de mudança", "Pai", "Mãe", "01/01/1990", "M",
             "Central", "Ativo", "Membro", "Rua A", "100", "Centro",
             "CidadeX", "SP", "(11) 99999-9999", "mudanca@teste.com"]
        ]
        tmp_path = self.gerar_excel(dados)
        with open(tmp_path, 'rb') as arquivo:
            resposta = self.client.post(reverse('secretaria:importar_pessoas'), {'arquivo': arquivo})
        self.assertContains(resposta, 'use o fluxo de Transferências', status_code=200)
        pessoa.refresh_from_db()
        self.assertEqual(pessoa.igreja_id, self.outra_igreja.pk)
        self.assertEqual(pessoa.nome, 'Pessoa em outra igreja')
        os.unlink(tmp_path)

    def test_igreja_de_outro_ministerio_nao_e_resolvida(self):
        from configuracao.models import Ministerio

        outro_ministerio = Ministerio.objects.create(
            nome_fantasia='Outro Ministério',
            administrador_principal=User.objects.create_user(username='outro-principal'),
        )
        Igreja.objects.create(
            nome_igreja='Igreja Externa', ministerio=outro_ministerio,
        )
        dados = [
            ["123.456.789-09", "Fora do Ministério", "Pai", "Mãe", "01/01/1990", "M",
             "Igreja Externa", "Ativo", "Membro", "Rua A", "100", "Centro",
             "CidadeX", "SP", "(11) 99999-9999", "externa@teste.com"]
        ]
        tmp_path = self.gerar_excel(dados)
        with open(tmp_path, 'rb') as arquivo:
            resposta = self.client.post(reverse('secretaria:importar_pessoas'), {'arquivo': arquivo})
        self.assertContains(resposta, 'Igreja não encontrada no escopo autorizado', status_code=200)
        self.assertFalse(Pessoa.objects.filter(cpf='123.456.789-09').exists())
        os.unlink(tmp_path)

    def test_post_sem_contexto_e_negado(self):
        sessao = self.client.session
        sessao.pop(CONTEXTO_ATUACAO_SESSION_KEY)
        sessao.save()
        dados = [
            ["123.456.789-09", "Sem contexto", "Pai", "Mãe", "01/01/1990", "M",
             "Central", "Ativo", "Membro", "Rua A", "100", "Centro",
             "CidadeX", "SP", "(11) 99999-9999", "sem-contexto@teste.com"]
        ]
        tmp_path = self.gerar_excel(dados)
        with open(tmp_path, 'rb') as arquivo:
            resposta = self.client.post(reverse('secretaria:importar_pessoas'), {'arquivo': arquivo})
        self.assertEqual(resposta.status_code, 403)
        self.assertFalse(Pessoa.objects.filter(cpf='123.456.789-09').exists())
        os.unlink(tmp_path)

    def test_policy_canonica_negada_impede_importacao_com_contexto_compativel(self):
        dados = [
            ["123.456.789-09", "Negada pela policy", "Pai", "Mãe", "01/01/1990", "M",
             "Central", "Ativo", "Membro", "Rua A", "100", "Centro",
             "CidadeX", "SP", "(11) 99999-9999", "negada@teste.com"]
        ]
        tmp_path = self.gerar_excel(dados)
        with patch('secretaria.views_importacao.user_can_access_page', return_value=False):
            with open(tmp_path, 'rb') as arquivo:
                resposta = self.client.post(
                    reverse('secretaria:importar_pessoas'), {'arquivo': arquivo},
                )
        self.assertEqual(resposta.status_code, 403)
        self.assertFalse(Pessoa.objects.filter(cpf='123.456.789-09').exists())
        os.unlink(tmp_path)

    def test_linha_incompleta_e_reportada_sem_interromper_lote(self):
        dados = [
            ["curta"],
            ["123.456.789-09", "Linha válida", "Pai", "Mãe", "01/01/1990", "M",
             "Central", "Ativo", "Membro", "Rua A", "100", "Centro",
             "CidadeX", "SP", "(11) 99999-9999", "valida@teste.com"]
        ]
        tmp_path = self.gerar_excel(dados)
        with open(tmp_path, 'rb') as arquivo:
            resposta = self.client.post(reverse('secretaria:importar_pessoas'), {'arquivo': arquivo})
        self.assertContains(resposta, 'Nome obrigatório', status_code=200)
        self.assertTrue(Pessoa.objects.filter(nome='Linha válida').exists())
        os.unlink(tmp_path)

    def test_arquivo_excel_invalido_e_rejeitado_sem_erro_500(self):
        with tempfile.NamedTemporaryFile(delete=False, suffix='.xlsx') as arquivo:
            arquivo.write(b'nao e uma planilha')
            caminho = arquivo.name
        with open(caminho, 'rb') as arquivo:
            resposta = self.client.post(reverse('secretaria:importar_pessoas'), {'arquivo': arquivo})
        self.assertContains(resposta, 'Não foi possível ler o arquivo Excel enviado.', status_code=200)
        os.unlink(caminho)
