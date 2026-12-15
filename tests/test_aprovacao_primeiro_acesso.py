"""Aprovação é estado da organização; não concede atuação ou autorização."""
from django.contrib.auth.models import Group, User
from django.test import RequestFactory, TestCase
from django.urls import reverse

from contas.constants import ADMIN_MINISTERIO
from contas.contexto_atuacao_sessao import CONTEXTO_ATUACAO_SESSION_KEY
from configuracao.context_onboarding import onboarding_context
from configuracao.models import AssinaturaMinisterio, Ministerio, PerfilUsuario, Plano
from configuracao.models_onboarding import OnboardingStatus
from tests.test_contas import dados_registro


class AprovacaoPrimeiroAcessoTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='proprietario-aprovacao')
        self.user = User.objects.create_user(username='pendente@example.invalid', password='Forte!973$Teste')
        self.ministerio = Ministerio.objects.create(
            nome_fantasia='Organização Privada Pendente',
            administrador_principal=self.owner, ativo=False,
        )
        self.perfil = PerfilUsuario.objects.create(user=self.user, ministerio=self.ministerio)
        self.user.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        self.aprovacao = reverse('contas:aguardando_aprovacao')
        self.sem_acesso = reverse('contas:aguardando_acesso')
        self.seletor = reverse('contas:contexto_atuacao')

    def login(self, **extra):
        return self.client.post(reverse('login'), {
            'username': self.user.username, 'password': 'Forte!973$Teste', **extra,
        })

    def ativar_ministerio(self):
        Plano.objects.get_or_create(codigo_plano='pioneiro', defaults={'nome': 'Entrada gratuita'})
        self.ministerio.ativo = True
        self.ministerio.save(update_fields=['ativo'])

    def test_cadastro_pendente_confirma_sem_exigir_login_e_sem_expor_identidade(self):
        response = self.client.post(reverse('contas:registrar'), dados_registro(), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.request['PATH_INFO'], self.aprovacao)
        self.assertContains(response, 'Cadastro recebido')
        self.assertContains(response, 'aprovação')
        self.assertNotContains(response, 'Ministério Novo')
        self.assertNotContains(response, 'novo@example.com')
        self.assertNotIn('_auth_user_id', self.client.session)
        ministry = Ministerio.objects.get(nome_fantasia='Ministério Novo')
        self.assertFalse(ministry.ativo)
        self.assertFalse(AssinaturaMinisterio.objects.filter(ministerio=ministry).exists())

    def test_login_inativo_vai_para_aprovacao_mesmo_com_next_operacional(self):
        response = self.login(next=reverse('configuracao:centro_ministerial'))
        self.assertRedirects(response, self.aprovacao, fetch_redirect_response=False)
        self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)

    def test_inativo_sem_grupos_tambem_aguarda_aprovacao(self):
        self.user.groups.clear()
        response = self.login()
        self.assertRedirects(response, self.aprovacao, fetch_redirect_response=False)
        confirmation = self.client.get(response.url, follow=True)
        self.assertEqual(confirmation.request['PATH_INFO'], self.aprovacao)
        self.assertContains(confirmation, 'Aguardando aprovação')

    def test_sem_vinculo_organizacional_permanece_aguardando_acesso(self):
        self.perfil.delete()
        self.assertRedirects(self.login(), self.sem_acesso, fetch_redirect_response=False)

    def test_inativacao_apos_login_limpa_atuacao_e_bloqueia_modulo(self):
        self.ativar_ministerio()
        self.login()
        self.assertIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)
        self.ministerio.ativo = False
        self.ministerio.save(update_fields=['ativo'])
        self.assertRedirects(self.client.get(self.seletor), self.aprovacao, fetch_redirect_response=False)
        self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)
        response = self.client.get(reverse('configuracao:centro_ministerial'), follow=True)
        self.assertIn(response.status_code, (200, 403))
        if response.status_code == 200:
            self.assertEqual(response.request['PATH_INFO'], self.aprovacao)
            self.assertContains(response, 'Aguardando aprovação')

    def test_seletor_e_espera_de_permissoes_identificam_aprovacao(self):
        self.client.force_login(self.user)
        for url in [self.seletor, self.sem_acesso]:
            with self.subTest(url=url):
                self.assertRedirects(self.client.get(url), self.aprovacao, fetch_redirect_response=False)
        self.assertRedirects(self.client.post(self.seletor, {'chave': 'admin-ministerio:ministerio:0'}),
                             self.aprovacao, fetch_redirect_response=False)
        self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)

    def test_aprovacao_anonima_nao_aceita_identificadores_para_consultar_dados(self):
        response = self.client.get(self.aprovacao, {'ministerio_id': self.ministerio.pk, 'user_id': self.user.pk})
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, self.ministerio.nome_fantasia)
        self.assertNotContains(response, self.user.username)
        self.assertNotContains(response, self.owner.username)
        self.assertNotContains(response, 'onboarding-assistente')
        self.assertIn('no-store', response.headers['Cache-Control'])

    def test_aprovacao_autenticada_usa_apenas_ministerio_do_usuario(self):
        outro = Ministerio.objects.create(nome_fantasia='Outro Tenant Confidencial', administrador_principal=self.owner)
        self.client.force_login(self.user)
        response = self.client.get(self.aprovacao, {'ministerio_id': outro.pk})
        self.assertContains(response, self.ministerio.nome_fantasia)
        self.assertNotContains(response, outro.nome_fantasia)
        self.assertNotContains(response, 'onboarding-assistente')
        self.assertNotContains(response, 'gerenciar_assinatura')

    def test_ministerio_ativo_com_atuacao_preserva_login_e_acesso_real(self):
        self.ativar_ministerio()
        response = self.login()
        self.assertRedirects(response, reverse('configuracao:centro_ministerial'), fetch_redirect_response=False)
        self.assertEqual(self.client.session[CONTEXTO_ATUACAO_SESSION_KEY],
                         f'admin-ministerio:ministerio:{self.ministerio.pk}')
        self.assertEqual(self.client.get(response.url).status_code, 200)

    def test_ministerio_ativo_sem_atuacao_continua_aguardando_acesso(self):
        self.ativar_ministerio()
        self.user.groups.clear()
        self.assertRedirects(self.login(), self.sem_acesso, fetch_redirect_response=False)
        self.assertEqual(self.client.get(self.sem_acesso).status_code, 200)

    def test_fontes_mistas_ativa_e_inativa_nao_escolhem_tenant_para_aprovacao(self):
        Ministerio.objects.create(nome_fantasia='Outra organização ativa', administrador_principal=self.user, ativo=True)
        self.assertRedirects(self.login(), self.sem_acesso, fetch_redirect_response=False)
        self.assertRedirects(self.client.get(self.seletor), self.sem_acesso, fetch_redirect_response=False)
        self.assertRedirects(self.client.get(self.aprovacao), self.seletor, fetch_redirect_response=False)
        self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)

    def test_vinculo_inativo_adicional_nao_reclassifica_perfil_ativo_como_pendente(self):
        self.ativar_ministerio()
        Ministerio.objects.create(nome_fantasia='Outro vínculo inativo', administrador_principal=self.user, ativo=False)
        self.assertRedirects(self.login(), self.sem_acesso, fetch_redirect_response=False)
        self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)

    def test_ministerio_inativo_nao_acessa_modulos_nem_edita_igreja(self):
        self.client.force_login(self.user)
        igreja = self.ministerio.igrejas.get()
        urls = [reverse('configuracao:centro_ministerial'), reverse('secretaria:index'),
                reverse('financeiro:painel_financeiro'), reverse('contas:lista_usuarios'),
                reverse('configuracao:editar_igreja_config', args=[igreja.pk])]
        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertIn(response.status_code, (302, 403))
        response = self.client.post(urls[-1], {'nome_igreja': 'Alteração indevida'})
        self.assertEqual(response.status_code, 403)
        igreja.refresh_from_db()
        self.assertEqual(igreja.nome_igreja, self.ministerio.nome_fantasia)

    def test_onboarding_inativo_nao_expoe_dados_operacionais_nem_inicia_etapas(self):
        request = RequestFactory().get(self.aprovacao)
        request.user = self.user
        before = OnboardingStatus.objects.filter(usuario=self.user).count()
        context = onboarding_context(request)
        self.assertFalse(context['mostrar_assistente'])
        self.assertIsNone(context['onboarding_etapa'])
        self.assertIsNone(context['onboarding_ministerio_dados'])
        self.assertIsNone(context['onboarding_igreja_dados'])
        self.assertEqual(OnboardingStatus.objects.filter(usuario=self.user).count(), before)

    def test_endereco_ausente_e_parcial_sem_none_nem_pontuacao_solta(self):
        self.ativar_ministerio()
        request = RequestFactory().get('/')
        request.user = self.user
        context = onboarding_context(request)
        self.assertEqual(context['onboarding_ministerio_dados']['endereco'], 'Não informado')
        self.assertEqual(context['onboarding_igreja_dados']['endereco'], 'Não informado')
        self.ministerio.rua = 'Rua de Teste'
        self.ministerio.numero = '12'
        self.ministerio.bairro = 'Centro'
        self.ministerio.cidade = 'Curitiba'
        self.ministerio.estado = 'PR'
        self.ministerio.save()
        context = onboarding_context(request)
        self.assertEqual(context['onboarding_ministerio_dados']['endereco'], 'Rua de Teste, 12, Centro, Curitiba, PR')

    def test_apos_aprovacao_pagina_pendente_retorna_ao_seletor_canonico(self):
        self.client.force_login(self.user)
        self.ativar_ministerio()
        self.assertRedirects(self.client.get(self.aprovacao), self.seletor, fetch_redirect_response=False)
        response = self.client.post(self.seletor, {
            'chave': f'admin-ministerio:ministerio:{self.ministerio.pk}',
        })
        self.assertRedirects(response, reverse('configuracao:centro_ministerial'), fetch_redirect_response=False)
        self.assertEqual(self.client.get(response.url).status_code, 200)

    def test_pioneiro_preserva_ativacao_assinatura_e_destino_do_cadastro(self):
        Plano.objects.create(nome='pioneiro', codigo_plano='pioneiro', ativo=True, limite_membros=50, limite_igrejas=1)
        response = self.client.post(reverse('contas:registrar'), dados_registro())
        ministry = Ministerio.objects.get(nome_fantasia='Ministério Novo')
        self.assertTrue(ministry.ativo)
        self.assertEqual(ministry.assinatura.status, 'gratuita')
        self.assertRedirects(
            response,
            f"{reverse('configuracao:editar_igreja_config', args=[ministry.igrejas.get().pk])}?aba=geral",
            fetch_redirect_response=False,
        )
