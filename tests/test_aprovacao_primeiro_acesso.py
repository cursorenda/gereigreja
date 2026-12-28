"""Aprovação é estado da organização; não concede atuação ou autorização."""
from django.contrib.auth.models import Group, User
from django.test import RequestFactory, SimpleTestCase, TestCase
from types import SimpleNamespace
from unittest.mock import patch
from django.urls import reverse

from contas.constants import ADMIN_MINISTERIO
from contas.contexto_atuacao_sessao import CONTEXTO_ATUACAO_SESSION_KEY
from configuracao.context_onboarding import _pode_cadastrar_primeira_pessoa, _resumo_configuracoes, onboarding_context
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
        self.assertContains(confirmation, 'Cadastro recebido')
        self.assertContains(confirmation, 'ainda não foi ativada')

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
            self.assertContains(response, 'Cadastro recebido')
            self.assertContains(response, 'ainda não foi ativada')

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
        self.assertFalse(context['onboarding_pode_cadastrar_primeira_pessoa'])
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

    def test_assistente_recomenda_estrutura_real_sem_gravar_progresso(self):
        from django.utils import timezone

        self.ativar_ministerio()
        request = RequestFactory().get('/')
        request.user = self.user
        request.session = {}
        contexto_ativo = SimpleNamespace(tipo='admin-ministerio', ministerio_id=self.ministerio.pk)
        antes = OnboardingStatus.objects.filter(usuario=self.user).count()
        with patch('configuracao.context_onboarding.obter_contexto_atuacao_ativo', return_value=contexto_ativo), \
                patch('configuracao.context_onboarding.avaliar_estrutura_para_jornada', return_value={'motivos_bloqueio': []}) as avaliacao, \
                patch('configuracao.context_onboarding._pode_cadastrar_primeira_pessoa', return_value=True):
            context = onboarding_context(request)
            self.assertTrue(context['mostrar_assistente'])
            self.assertTrue(context['onboarding_estrutura_pendente'])
            self.assertEqual(context['onboarding_etapa'], 2)
            self.assertTrue(context['onboarding_primeira_pessoa_pendente'])
            self.assertTrue(context['onboarding_escopo'].startswith(f'{self.user.pk}:{self.ministerio.pk}:'))
            self.ministerio.jornada_estrutura_organizada_em = timezone.now()
            self.ministerio.save(update_fields=['jornada_estrutura_organizada_em'])
            request.user.refresh_from_db()
            context = onboarding_context(request)
            self.assertFalse(context['onboarding_estrutura_pendente'])
            self.assertEqual(context['onboarding_etapa'], 1)
            avaliacao.return_value = {'motivos_bloqueio': [], 'resumo': {'tipo': 'independente'}}
            context = onboarding_context(request)
            self.assertTrue(context['onboarding_identificacao_pendente'])
            self.assertEqual(context['onboarding_etapa'], 2)
            self.ministerio.jornada_implantacao_funcao = 'ajudando_implantacao'
            self.ministerio.jornada_implantacao_conduz = 'nao'
            self.ministerio.jornada_implantacao_registrada_por = self.user
            self.ministerio.save(update_fields=['jornada_implantacao_funcao', 'jornada_implantacao_conduz', 'jornada_implantacao_registrada_por'])
            context = onboarding_context(request)
            self.assertTrue(context['onboarding_orientar_convite'])
            self.assertEqual(context['onboarding_etapa'], 4)
            self.ministerio.jornada_implantacao_registrada_por = self.owner
            self.ministerio.save(update_fields=['jornada_implantacao_registrada_por'])
            context = onboarding_context(request)
            self.assertFalse(context['onboarding_orientar_convite'])
            self.assertEqual(context['onboarding_etapa'], 1)
            avaliacao.return_value = {'motivos_bloqueio': ['Revisar estrutura']}
            self.assertTrue(onboarding_context(request)['onboarding_estrutura_pendente'])
        self.assertEqual(OnboardingStatus.objects.filter(usuario=self.user).count(), antes)

    def test_assistente_nao_oferece_administracao_sem_contexto_compativel(self):
        self.ativar_ministerio()
        request = RequestFactory().get('/')
        request.user = self.user
        request.session = {}
        with patch('configuracao.context_onboarding.obter_contexto_atuacao_ativo', return_value=None), \
                patch('configuracao.context_onboarding._pode_cadastrar_primeira_pessoa', return_value=False), \
                patch('configuracao.context_onboarding.avaliar_estrutura_para_jornada') as avaliar, \
                patch('configuracao.context_onboarding._resumo_configuracoes') as resumo:
            context = onboarding_context(request)
            self.assertFalse(context['mostrar_assistente'])
            self.assertFalse(context['onboarding_pode_administrar'])
            avaliar.assert_not_called()
            resumo.assert_not_called()
            self.assertIsNone(context['onboarding_configuracoes_dados'])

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
        from django.contrib.messages import get_messages
        self.assertIn(
            'Bem-vindo, Joao! Seu cadastro foi concluído e sua igreja foi criada. '
            'Complete os dados da igreja (aba Geral) para começar a usar o sistema.',
            [str(message) for message in get_messages(response.wsgi_request)],
        )
        self.assertRedirects(
            response,
            f"{reverse('configuracao:editar_igreja_config', args=[ministry.igrejas.get().pk])}?aba=geral",
            fetch_redirect_response=False,
        )


class ResumoConfiguracoesEBDTests(SimpleTestCase):
    def setUp(self):
        from datetime import time
        self.ministerio = SimpleNamespace(pk=10)
        self.igreja = SimpleNamespace(pk=20, ministerio_id=10, nome_igreja='QA EBD',
                                      ebd_periodo='trimestre', ebd_dia_semana=6, ebd_horario=time(9))
        self.config = SimpleNamespace(ebd_periodo='semestre', ebd_dia_semana=2, ebd_horario=time(19),
                                     notificar_eventos=True, notificar_aniversarios=False)
        self.request = SimpleNamespace(user=SimpleNamespace(is_authenticated=True), igreja_ativa=self.igreja)

    def test_local_prioriza_objeto_inteiro_e_notificacoes_ministeriais(self):
        with patch('core.utils.get_igrejas_selecionaveis') as escopo, \
                patch('escola_biblica.services_configuracao.obter_configuracao_ministerio_ebd', return_value=self.config):
            escopo.return_value.filter.return_value.first.return_value = self.igreja
            self.request._ebd_config_cache = self.config  # não reutilizar cache de contexto anterior
            dados = _resumo_configuracoes(self.request, self.ministerio)
            self.assertEqual(dados['origem_ebd'], 'Configuração local da igreja')
            self.assertEqual((dados['ebd_dia_semana'], dados['ebd_periodo'], dados['ebd_horario']),
                             ('Domingo', 'Trimestre', '09:00'))
            self.assertIs(dados['notificar_eventos'], True)
            self.assertIs(dados['notificar_aniversarios'], False)
            self.assertEqual(dados['url_ebd'], reverse('configuracao:editar_igreja_config', args=[20]) + '?aba=ebd')
            self.igreja.ebd_dia_semana = 0  # segunda-feira não é ausência
            self.igreja.ebd_periodo = None
            self.igreja.ebd_horario = None
            dados = _resumo_configuracoes(self.request, self.ministerio)
            self.assertEqual(dados['ebd_dia_semana'], 'Segunda-feira')
            self.assertEqual(dados['ebd_periodo'], 'Trimestre (padrão operacional)')
            self.assertEqual(dados['ebd_horario'], '')  # não herdar horário do ministério por campo

    def test_sem_override_herda_ministerio_sem_criar_configuracao(self):
        self.igreja.ebd_periodo = self.igreja.ebd_dia_semana = self.igreja.ebd_horario = None
        with patch('core.utils.get_igrejas_selecionaveis') as escopo, \
                patch('escola_biblica.services_configuracao.obter_configuracao_ministerio_ebd', return_value=self.config) as config:
            escopo.return_value.filter.return_value.first.return_value = self.igreja
            dados = _resumo_configuracoes(self.request, self.ministerio)
            self.assertEqual(dados['origem_ebd'], 'Configuração do ministério')
            self.assertEqual((dados['ebd_dia_semana'], dados['ebd_periodo'], dados['ebd_horario']),
                             ('Quarta-feira', 'Semestre', '19:00'))
            config.return_value = None
            dados = _resumo_configuracoes(self.request, self.ministerio)
            self.assertEqual(dados['origem_ebd'], 'Sem configuração gravada')
            self.assertIsNone(dados['notificar_eventos'])
            self.assertIsNone(dados['notificar_aniversarios'])
            self.assertEqual(dados['ebd_horario'], '')

    def test_contexto_divergente_ou_fora_do_escopo_nao_expoe_resumo(self):
        with patch('core.utils.get_igrejas_selecionaveis') as escopo, \
                patch('escola_biblica.services_configuracao.obter_configuracao_ministerio_ebd') as config:
            escopo.return_value.filter.return_value.first.return_value = None
            self.assertIsNone(_resumo_configuracoes(self.request, self.ministerio))
            self.igreja.ministerio_id = 11
            self.assertIsNone(_resumo_configuracoes(self.request, self.ministerio))
            config.assert_not_called()

    def test_sem_igreja_ativa_nao_escolhe_arbitrariamente_entre_varias(self):
        self.request.igreja_ativa = None
        with patch('core.utils.get_igrejas_selecionaveis', return_value=[self.igreja, object()]), \
                patch('escola_biblica.services_configuracao.obter_configuracao_ministerio_ebd', return_value=self.config):
            dados = _resumo_configuracoes(self.request, self.ministerio)
            self.assertEqual(dados['igreja_nome'], '')
            self.assertEqual(dados['origem_ebd'], 'Configuração do ministério')
            self.assertEqual(dados['url_ebd'], reverse('configuracao:lista_igrejas'))

    def test_template_restringe_dados_e_distingue_false_de_ausencia(self):
        from django.template.loader import render_to_string
        contexto = {'mostrar_assistente': True, 'onboarding_pode_administrar': True,
                    'onboarding_configuracoes_dados': {'origem_ebd': 'Configuração local da igreja',
                    'notificar_eventos': False, 'notificar_aniversarios': None}}
        html = render_to_string('partials/assistente_ajuda.html', contexto)
        self.assertIn('data-notificar-eventos="0"', html)
        self.assertIn('data-notificar-aniversarios=""', html)
        contexto['onboarding_pode_administrar'] = False
        self.assertNotIn('onboarding-configuracao-dados', render_to_string('partials/assistente_ajuda.html', contexto))
        contexto['onboarding_pode_administrar'] = True
        contexto['mostrar_assistente'] = False
        self.assertNotIn('onboarding-configuracao-dados', render_to_string('partials/assistente_ajuda.html', contexto))


class AtalhoPrimeiraPessoaTests(SimpleTestCase):
    def setUp(self):
        self.request = SimpleNamespace(user=SimpleNamespace(is_authenticated=True))
        self.ministerio = SimpleNamespace(pk=10, ativo=True)
        self.igreja = SimpleNamespace(pk=20, ministerio_id=10)

    def test_somente_com_permissao_contexto_e_igreja_no_escopo(self):
        from contas.contexto_atuacao_enforcement import AcessoComContexto

        with patch('secretaria.utils.has_membro_edit_permission', return_value=True) as permissao, \
                patch('contas.contexto_atuacao_enforcement.avaliar_acesso_com_contexto',
                      return_value=AcessoComContexto.PERMITIDO) as contexto, \
                patch('secretaria.utils.get_allowed_churches_for_membros') as escopo:
            consulta = escopo.return_value.filter.return_value.exists
            consulta.return_value = True
            self.assertTrue(_pode_cadastrar_primeira_pessoa(self.request, self.ministerio, self.igreja))
            escopo.assert_called_with(self.request.user, ministerio_param=self.ministerio)
            escopo.return_value.filter.assert_called_with(pk=20, ministerio=self.ministerio)
            consulta.return_value = False
            self.assertFalse(_pode_cadastrar_primeira_pessoa(self.request, self.ministerio, self.igreja))
            consulta.return_value = True
            for negado in (AcessoComContexto.SEM_CONTEXTO, AcessoComContexto.CONTEXTO_INCOMPATIVEL,
                           AcessoComContexto.NEGADO_PELA_POLICY):
                contexto.return_value = negado
                self.assertFalse(_pode_cadastrar_primeira_pessoa(self.request, self.ministerio, self.igreja))
            contexto.return_value = AcessoComContexto.PERMITIDO
            permissao.return_value = False
            self.assertFalse(_pode_cadastrar_primeira_pessoa(self.request, self.ministerio, self.igreja))

    def test_igreja_de_outro_ministerio_inativo_e_ausente_negam_atalho(self):
        with patch('secretaria.utils.has_membro_edit_permission') as permissao:
            self.assertFalse(_pode_cadastrar_primeira_pessoa(
                self.request, self.ministerio, SimpleNamespace(pk=30, ministerio_id=11)))
            self.assertFalse(_pode_cadastrar_primeira_pessoa(self.request, self.ministerio, None))
            self.request.igreja_ativa = SimpleNamespace(pk=30, ministerio_id=11)
            self.assertFalse(_pode_cadastrar_primeira_pessoa(self.request, self.ministerio, self.igreja))
            self.request.igreja_ativa = None
            self.ministerio.ativo = False
            self.assertFalse(_pode_cadastrar_primeira_pessoa(self.request, self.ministerio, self.igreja))
            permissao.assert_not_called()

    def test_falha_de_permissao_nao_libera_atalho(self):
        with patch('secretaria.utils.has_membro_edit_permission', side_effect=RuntimeError('teste')):
            with self.assertLogs('onboarding', level='ERROR'):
                self.assertFalse(_pode_cadastrar_primeira_pessoa(self.request, self.ministerio, self.igreja))

    def test_template_so_entrega_url_do_atalho_quando_autorizado(self):
        from django.template.loader import render_to_string
        contexto = {
            'mostrar_assistente': True,
            'onboarding_ministerio_dados': {},
            'onboarding_igreja_dados': {'nome_igreja': 'Igreja de Teste', 'contexto_ativo': False},
        }
        for permitido in (False, True):
            with self.subTest(permitido=permitido):
                contexto['onboarding_pode_cadastrar_primeira_pessoa'] = permitido
                html = render_to_string('partials/assistente_ajuda.html', contexto)
                self.assertEqual('data-url-cadastrar-pessoa=' in html, permitido)
                if permitido:
                    self.assertIn(reverse('secretaria:cadastrar_membro_premium'), html)
                self.assertIn('data-contexto-ativo="0"', html)

    def test_template_restringe_atalho_estrutura_e_edicao_a_administracao(self):
        from django.template.loader import render_to_string

        for permitido in (False, True):
            with self.subTest(permitido=permitido):
                html = render_to_string('partials/assistente_ajuda.html', {
                    'mostrar_assistente': True,
                    'onboarding_pode_administrar': permitido,
                    'onboarding_escopo': '10:20:30:admin-ministerio',
                    'onboarding_etapa': 2,
                    'onboarding_estrutura_pendente': True,
                })
                self.assertEqual('data-url-estrutura=' in html, permitido)
                self.assertEqual('data-url-editar=' in html, permitido)
                if permitido:
                    self.assertIn(f'data-url-estrutura="{reverse("configuracao:lista_igrejas")}"', html)
                self.assertNotIn(reverse('configuracao:jornada_estrutura_igreja'), html)
                self.assertIn('data-topico="2"', html)
                self.assertIn('data-pendencia="1"', html)
