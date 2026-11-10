from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from configuracao.models import Igreja, Ministerio, PerfilUsuario

from contas.constants import ADMIN_MINISTERIO, PASTOR_LOCAL, TESOUREIRO
from contas.contexto_atuacao import resolver_contextos_atuacao
from contas.contexto_atuacao_enforcement import AcessoComContexto, avaliar_acesso_com_contexto
from contas.contexto_atuacao_sessao import CONTEXTO_ATUACAO_SESSION_KEY


class ContextoAtuacaoEnforcementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user_model = get_user_model()
        principal = user_model.objects.create_user(username='principal-enforcement')
        cls.user = user_model.objects.create_user(username='usuario-enforcement')
        cls.ministerio = Ministerio.objects.create(
            nome_fantasia='Ministério Enforcement', administrador_principal=principal, ativo=True,
        )
        cls.igreja_a = Igreja.objects.create(ministerio=cls.ministerio, nome_igreja='Igreja A')
        cls.igreja_b = Igreja.objects.create(ministerio=cls.ministerio, nome_igreja='Igreja B')
        cls.perfil = PerfilUsuario.objects.create(user=cls.user, ministerio=cls.ministerio)
        cls.perfil.igrejas_permitidas.add(cls.igreja_a, cls.igreja_b)
        cls.pastor = Group.objects.get_or_create(name=PASTOR_LOCAL)[0]
        cls.tesoureiro = Group.objects.get_or_create(name=TESOUREIRO)[0]
        cls.user.groups.add(cls.pastor, cls.tesoureiro)

    def setUp(self):
        self.client.force_login(self.user)
        self.seletor = reverse('contas:contexto_atuacao')
        self.secretaria = reverse('secretaria:dashboard')
        self.financeiro = reverse('financeiro:painel_financeiro')
        self.chave_pastor = f'pastor-local:igreja:{self.igreja_a.pk}'
        self.chave_tesoureiro = f'tesoureiro:igreja:{self.igreja_a.pk}'
        self.troca_igreja = reverse('configuracao:set_active_church')

    def ativar(self, chave):
        resposta = self.client.post(self.seletor, {'chave': chave})
        self.assertEqual(resposta.status_code, 302)
        self.assertEqual(self.client.session[CONTEXTO_ATUACAO_SESSION_KEY], chave)

    def test_pastor_permite_secretaria_oculta_financeiro_e_nega_url_direta(self):
        self.ativar(self.chave_pastor)
        with patch(
            'contas.contexto_atuacao_sessao.resolver_contextos_atuacao',
            wraps=resolver_contextos_atuacao,
        ) as resolver:
            with CaptureQueriesContext(connection):
                resposta = self.client.get(self.secretaria)
        resolver.assert_called_once()
        self.assertContains(resposta, f'href="{self.secretaria}"')
        self.assertNotContains(resposta, f'href="{self.financeiro}"')
        self.assertEqual(self.client.get(self.financeiro).status_code, 403)

    def test_tesoureiro_permite_financeiro_oculta_secretaria_e_nega_url_direta(self):
        self.ativar(self.chave_tesoureiro)
        resposta = self.client.get(self.financeiro)
        self.assertContains(resposta, f'href="{self.financeiro}"')
        self.assertNotContains(resposta, f'href="{self.secretaria}"')
        self.assertEqual(self.client.get(self.secretaria).status_code, 403)

    def test_sem_contexto_so_navegacao_redireciona(self):
        for metodo in (self.client.get, self.client.head):
            self.assertRedirects(metodo(self.financeiro), self.seletor, fetch_redirect_response=False)
        for metodo in (self.client.post, self.client.put, self.client.patch, self.client.delete):
            self.assertEqual(metodo(self.financeiro).status_code, 403)
        api = reverse('financeiro:api_caixas_por_igreja', args=[self.igreja_a.pk])
        self.assertEqual(self.client.get(api).status_code, 403)
        ajax = reverse('secretaria:buscar_pessoas_grupo_casa')
        self.assertEqual(self.client.get(ajax).status_code, 403)

    def test_grupo_revogado_limpa_contexto_e_outra_atuacao_nao_assume(self):
        self.ativar(self.chave_tesoureiro)
        self.user.groups.remove(self.tesoureiro)
        resposta = self.client.get(self.financeiro)
        self.assertRedirects(resposta, self.seletor, fetch_redirect_response=False)
        self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)

    def test_policy_canonica_negada_prevalece_sobre_contexto_salvo(self):
        self.ativar(self.chave_tesoureiro)
        request = RequestFactory().get(self.financeiro)
        request.user, request.igreja_ativa = self.user, self.igreja_a
        request.session = self.client.session
        with patch('contas.page_permissions.usuario_pode_usar_modulo', return_value=False):
            with patch('contas.contexto_atuacao_enforcement.obter_contexto_atuacao_ativo') as ativo:
                self.assertIs(avaliar_acesso_com_contexto(request, 'financeiro'), AcessoComContexto.NEGADO_PELA_POLICY)
                ativo.assert_not_called()
            self.assertEqual(self.client.get(self.financeiro).status_code, 403)

    def test_igreja_do_request_precisa_coincidir_com_contexto_local(self):
        self.ativar(self.chave_tesoureiro)
        request = RequestFactory().get(self.financeiro)
        request.user, request.igreja_ativa = self.user, self.igreja_a
        request.session = self.client.session
        self.assertIs(avaliar_acesso_com_contexto(request, 'financeiro'), AcessoComContexto.PERMITIDO)
        request.igreja_ativa = self.igreja_b
        self.assertIs(avaliar_acesso_com_contexto(request, 'financeiro'), AcessoComContexto.CONTEXTO_INCOMPATIVEL)
        self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, request.session)

        sessao = self.client.session
        sessao['igreja_ativa_id'] = self.igreja_b.pk
        sessao.save()
        self.assertRedirects(self.client.get(self.financeiro), self.seletor, fetch_redirect_response=False)
        self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)

    def test_troca_global_preserva_mesma_igreja_e_invalida_outra_ou_limpeza(self):
        self.ativar(self.chave_tesoureiro)
        dados = {'next': self.financeiro, 'igreja_id_selector': self.igreja_a.pk}
        self.assertRedirects(self.client.post(self.troca_igreja, dados), self.financeiro, fetch_redirect_response=False)
        self.assertEqual(self.client.session[CONTEXTO_ATUACAO_SESSION_KEY], self.chave_tesoureiro)
        for igreja in (self.igreja_b.pk, 'todas'):
            self.ativar(self.chave_tesoureiro)
            dados['igreja_id_selector'] = igreja
            resposta = self.client.post(self.troca_igreja, dados)
            self.assertRedirects(resposta, self.seletor, fetch_redirect_response=False)
            self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)
            self.assertEqual(self.client.session.get('igreja_ativa_id'), None if igreja == 'todas' else igreja)

    def test_troca_global_preserva_contexto_ministerial(self):
        self.user.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        chave = f'admin-ministerio:ministerio:{self.ministerio.pk}'
        self.ativar(chave)
        self.client.post(self.troca_igreja, {'igreja_id_selector': self.igreja_b.pk})
        self.assertEqual(self.client.session[CONTEXTO_ATUACAO_SESSION_KEY], chave)

    def test_rotas_pessoais_e_seletor_preservam_guards_originais(self):
        for nome in ('configuracao:meu_perfil', 'contas:contexto_atuacao', 'contas:meus_dados_lgpd'):
            with self.subTest(nome=nome):
                self.assertEqual(self.client.get(reverse(nome)).status_code, 200)
        self.assertEqual(self.client.post(reverse('contas:logout')).status_code, 302)
