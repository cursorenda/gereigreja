"""Fluxo HTTP de login e seleção de contexto de atuação."""
from tests.support.pessoa_usuario import (criar_pessoa_com_usuario_coerente, operador_tecnico_pessoa_usuario_para_teste)

from dataclasses import replace
from unittest.mock import patch

from django.contrib.auth import SESSION_KEY, get_user_model
from django.contrib.auth.models import Group
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from contas.constants import ADMIN_MINISTERIO, MEMBRO_COMUM, PASTOR_LOCAL, SECRETARIO_LOCAL, TESOUREIRO
from contas.contexto_atuacao import obter_contexto_atuacao, resolver_contextos_atuacao
from contas.contexto_atuacao_sessao import CONTEXTO_ATUACAO_SESSION_KEY
from configuracao.models import Departamento, DepartamentoVinculo, Igreja, Ministerio, PerfilUsuario, Plano
from secretaria.models import Pessoa, StatusPessoa, TipoPessoa


User = get_user_model()


class LoginRedirectPorPapelTests(TestCase):
    def setUp(self):
        Plano.objects.create(codigo_plano='pioneiro', nome='Entrada gratuita', limite_igrejas=0)
        self.groups = {
            name: Group.objects.get_or_create(name=name)[0]
            for name in (ADMIN_MINISTERIO, MEMBRO_COMUM, PASTOR_LOCAL, SECRETARIO_LOCAL, TESOUREIRO)
        }
        self.owner = User.objects.create_user(username='owner-login-redirect')
        self.ministerio = Ministerio.objects.create(
            nome_fantasia='Ministerio Login Redirect',
            administrador_principal=self.owner,
            ativo=True,
        )
        self.igreja = Igreja.objects.create(
            ministerio=self.ministerio,
            nome_igreja='Igreja Login Redirect',
            tipo_igreja='sede',
        )
        self.login_url = reverse('login')
        self.seletor = reverse('contas:contexto_atuacao')

    def _user(self, username, *groups, churches=()):
        user = User.objects.create_user(username=username, password='senha123')
        user.groups.add(*(self.groups[group] for group in groups))
        perfil = PerfilUsuario.objects.create(user=user, ministerio=self.ministerio)
        perfil.igrejas_permitidas.set(churches)
        if PASTOR_LOCAL in groups and churches:
            from tests.support.pastoral import pastor_explicito_para_teste
            pastor_explicito_para_teste(user)
        return user

    def _login(self, user, **dados):
        return self.client.post(
            self.login_url,
            {'username': user.username, 'password': 'senha123', **dados},
        )

    def test_admin_ministerio_redireciona_para_centro_ministerial(self):
        admin = self._user('admin-login-redirect', ADMIN_MINISTERIO, churches=[self.igreja])

        self.assertRedirects(self._login(admin), reverse('configuracao:centro_ministerial'), fetch_redirect_response=False)
        self.assertEqual(self.client.session[CONTEXTO_ATUACAO_SESSION_KEY], f'admin-ministerio:ministerio:{self.ministerio.pk}')
        self.assertNotIn('igreja_ativa_id', self.client.session)

    def test_pastor_local_redireciona_para_secretaria(self):
        pastor = self._user('pastor-login-redirect', PASTOR_LOCAL, churches=[self.igreja])

        self.assertRedirects(self._login(pastor), reverse('secretaria:index'), fetch_redirect_response=False)
        self.assertEqual(self.client.session[CONTEXTO_ATUACAO_SESSION_KEY], f'pastor-local:igreja:{self.igreja.pk}')
        self.assertEqual(self.client.session['igreja_ativa_id'], self.igreja.pk)

    def test_secretario_local_redireciona_para_secretaria(self):
        secretario = self._user('secretario-login-redirect', SECRETARIO_LOCAL, churches=[self.igreja])

        self.assertRedirects(self._login(secretario), reverse('secretaria:index'), fetch_redirect_response=False)

    def test_tesoureiro_redireciona_para_financeiro(self):
        tesoureiro = self._user('tesoureiro-login-redirect', TESOUREIRO, churches=[self.igreja])

        contextos = resolver_contextos_atuacao(tesoureiro)
        self.assertEqual(len(contextos), 1)
        self.assertEqual(contextos[0].tipo, 'tesoureiro')
        self.assertEqual(contextos[0].chave, f'tesoureiro:igreja:{self.igreja.pk}')
        resposta = self._login(tesoureiro)
        self.assertRedirects(resposta, reverse('financeiro:painel_financeiro'), fetch_redirect_response=False)
        self.assertEqual(resposta.wsgi_request.user.pk, tesoureiro.pk)
        self.assertEqual(self.client.session[SESSION_KEY], str(tesoureiro.pk))
        self.assertEqual(self.client.session[CONTEXTO_ATUACAO_SESSION_KEY], contextos[0].chave)
        self.assertEqual(self.client.session['igreja_ativa_id'], self.igreja.pk)

    def test_membro_comum_redireciona_para_portal_do_membro(self):
        membro = self._user('membro-login-redirect', MEMBRO_COMUM, churches=[self.igreja])

        self.assertRedirects(self._login(membro), reverse('secretaria:portal_membro'), fetch_redirect_response=False)

    def test_membro_com_pastor_local_redireciona_para_seletor(self):
        membro_pastor = self._user(
            'membro-pastor-login-redirect',
            MEMBRO_COMUM,
            PASTOR_LOCAL,
            churches=[self.igreja],
        )

        self.assertRedirects(self._login(membro_pastor), self.seletor, fetch_redirect_response=False)
        self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)

    def test_membro_com_tesoureiro_redireciona_para_seletor(self):
        membro_tesoureiro = self._user(
            'membro-tesoureiro-login-redirect',
            MEMBRO_COMUM,
            TESOUREIRO,
            churches=[self.igreja],
        )

        self.assertRedirects(self._login(membro_tesoureiro), self.seletor, fetch_redirect_response=False)

    def test_multifuncao_tesoureiro_com_departamento_redireciona_para_seletor_de_contexto(self):
        multi = self._user('multi-login-redirect', TESOUREIRO, churches=[self.igreja])
        tipo = TipoPessoa.objects.create(nome='Membro Multi Login Redirect')
        status = StatusPessoa.objects.create(nome='Ativo Multi Login Redirect')
        pessoa = criar_pessoa_com_usuario_coerente(usuario=multi, igreja=self.igreja, nome='Pessoa Multi Login Redirect', tipo_pessoa=tipo, status_pessoa=status, modelo=Pessoa, operador=operador_tecnico_pessoa_usuario_para_teste(using=(self.igreja)._state.db))
        departamento = Departamento.objects.get(igreja=self.igreja, codigo_interno='MISSOES')
        DepartamentoVinculo.objects.create(departamento=departamento, membro=pessoa, criado_por=self.owner)

        # Departamento é uma atuação pessoal válida; duas atuações exigem escolha.
        chave_departamento = f'departamento:departamento:{departamento.pk}'
        contextos = resolver_contextos_atuacao(multi)
        self.assertEqual(len(contextos), 2)
        self.assertEqual(
            {contexto.tipo: contexto.chave for contexto in contextos},
            {'tesoureiro': f'tesoureiro:igreja:{self.igreja.pk}', 'departamento': chave_departamento},
        )
        with patch('contas.contexto_atuacao_sessao.resolver_contextos_atuacao',
                   wraps=resolver_contextos_atuacao) as resolver:
            resposta = self._login(multi)
        resolver.assert_called_once()
        self.assertEqual(resolver.call_args.args[0].pk, multi.pk)
        self.assertRedirects(resposta, self.seletor, fetch_redirect_response=False)
        self.assertEqual(resposta.wsgi_request.user.pk, multi.pk)
        self.assertEqual(self.client.session[SESSION_KEY], str(multi.pk))
        self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)

        seletor = self.client.get(self.seletor)
        self.assertEqual(seletor.status_code, 200)
        self.assertEqual({contexto.chave for contexto in seletor.context['contextos_atuacao']},
                         {contexto.chave for contexto in contextos})
        for tipo in ('departamento', 'tesoureiro'):
            contexto = next(contexto for contexto in contextos if contexto.tipo == tipo)
            self.assertContains(seletor, contexto.chave)
            resposta = self.client.post(self.seletor, {'chave': contexto.chave})
            self.assertRedirects(resposta, contexto.url_destino, fetch_redirect_response=False)
            self.assertEqual(resposta.wsgi_request.user.pk, multi.pk)
            self.assertEqual(self.client.session[SESSION_KEY], str(multi.pk))
            self.assertEqual(self.client.session[CONTEXTO_ATUACAO_SESSION_KEY], contexto.chave)

    def test_superuser_tecnico_vai_para_destino_tecnico(self):
        superuser = User.objects.create_superuser(
            username='superuser-login-redirect',
            password='senha123',
            email='superuser@example.test',
        )
        PerfilUsuario.objects.create(user=superuser, ministerio=self.ministerio)

        self.assertRedirects(self._login(superuser), reverse('admin:index'), fetch_redirect_response=False)
        self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)

    def test_zero_contextos_com_ou_sem_grupo_tem_destino_seguro(self):
        bloqueado = 'Equipe de Eventos'
        self.groups[bloqueado] = Group.objects.get_or_create(name=bloqueado)[0]
        for nomes in ((), (bloqueado,)):
            with self.subTest(grupos=nomes):
                user = self._user(f'zero-{len(nomes)}', *nomes)
                url = reverse('contas:aguardando_acesso')
                self.assertRedirects(self._login(user), url, fetch_redirect_response=False)
                self.assertEqual(self.client.get(url).status_code, 200)
                self.assertRedirects(self.client.get(self.seletor), url, fetch_redirect_response=False)

    def test_next_para_financeiro_nao_pula_seletor_de_multiplas_atuacoes(self):
        for username, grupos in (
            ('multi-next', (PASTOR_LOCAL, TESOUREIRO)),
            ('demo_tesoureiro_preferido', (TESOUREIRO, PASTOR_LOCAL)),
        ):
            with self.subTest(username=username, grupos=grupos):
                igreja = Igreja.objects.create(ministerio=self.ministerio,
                    nome_igreja=f'Igreja explícita {username}', tipo_igreja='sede')
                user = self._user(username, *grupos, churches=[igreja])
                contextos = resolver_contextos_atuacao(user)
                self.assertEqual(len(contextos), 2)
                self.assertEqual({contexto.tipo for contexto in contextos}, {'pastor-local', 'tesoureiro'})
                destino = reverse('financeiro:painel_financeiro')
                with patch('contas.contexto_atuacao_sessao.resolver_contextos_atuacao',
                           wraps=resolver_contextos_atuacao) as resolver:
                    resposta = self.client.post(
                        f'{self.login_url}?next={destino}',
                        {'username': user.username, 'password': 'senha123'},
                    )
                resolver.assert_called_once()
                self.assertRedirects(resposta, self.seletor, fetch_redirect_response=False)
                self.assertEqual(resposta.wsgi_request.user.pk, user.pk)
                self.assertEqual(self.client.session[SESSION_KEY], str(user.pk))
                self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)

    def test_next_com_atuacao_unica_revalida_ativa_e_usa_destino_canonico(self):
        user = self._user('unico-next', PASTOR_LOCAL, churches=[self.igreja])
        destino = reverse('financeiro:painel_financeiro')
        with patch('contas.contexto_atuacao_sessao.obter_contexto_atuacao', wraps=obter_contexto_atuacao) as lookup:
            resposta = self._login(user, next=destino)
        lookup.assert_called_once()
        self.assertRedirects(resposta, reverse('secretaria:index'), fetch_redirect_response=False)
        self.assertEqual(self.client.session[CONTEXTO_ATUACAO_SESSION_KEY], f'pastor-local:igreja:{self.igreja.pk}')
        self.assertEqual(self.client.session['igreja_ativa_id'], self.igreja.pk)

    def test_pagina_interna_resolve_atuacao_uma_vez_inclusive_quando_stale(self):
        user = self._user('pagina-contexto', MEMBRO_COMUM)
        self._login(user)
        url = reverse('configuracao:meu_perfil')
        for stale in (False, True):
            with self.subTest(stale=stale):
                if stale:
                    sessao = self.client.session
                    sessao[CONTEXTO_ATUACAO_SESSION_KEY] = 'membro:ministerio:0'
                    sessao.save()
                with patch('contas.contexto_atuacao_sessao.resolver_contextos_atuacao', wraps=resolver_contextos_atuacao) as resolver:
                    with CaptureQueriesContext(connection):
                        resposta = self.client.get(url)
                resolver.assert_called_once()
                self.assertContains(resposta, 'Trocar atuação')
                if stale:
                    self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)
                else:
                    self.assertContains(resposta, 'Meu Portal')

    def test_get_manual_exibe_card_unico_e_post_exige_csrf(self):
        pastor = self._user('pastor-csrf', PASTOR_LOCAL, churches=[self.igreja])
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(pastor)
        chave = f'pastor-local:igreja:{self.igreja.pk}'
        resposta = cliente.get(self.seletor)
        self.assertContains(resposta, f'name="chave" value="{chave}"', count=1)
        self.assertContains(resposta, 'name="csrfmiddlewaretoken"')
        self.assertIn('csrftoken', resposta.cookies)
        self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, cliente.session)
        self.assertEqual(cliente.post(self.seletor, {'chave': chave}).status_code, 403)
        resposta = cliente.post(self.seletor, {'chave': chave}, HTTP_X_CSRFTOKEN=cliente.cookies['csrftoken'].value)
        self.assertRedirects(resposta, reverse('secretaria:index'), fetch_redirect_response=False)
        self.assertEqual(cliente.session[CONTEXTO_ATUACAO_SESSION_KEY], chave)

    def test_troca_local_sincroniza_igreja_e_preserva_identidade(self):
        igreja_b = Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Igreja B')
        user = self._user('pastor-tesoureiro-troca', PASTOR_LOCAL, TESOUREIRO, churches=[self.igreja, igreja_b])
        self.client.force_login(user)
        identidade = self.client.session[SESSION_KEY]
        for chave, igreja, destino in (
            (f'pastor-local:igreja:{self.igreja.pk}', self.igreja, 'secretaria:index'),
            (f'tesoureiro:igreja:{igreja_b.pk}', igreja_b, 'financeiro:painel_financeiro'),
        ):
            resposta = self.client.post(self.seletor, {'chave': chave, 'igreja_id': -1, 'destino': '/outro/'})
            self.assertRedirects(resposta, reverse(destino), fetch_redirect_response=False)
            self.assertEqual(self.client.session[CONTEXTO_ATUACAO_SESSION_KEY], chave)
            self.assertEqual(self.client.session['igreja_ativa_id'], igreja.pk)
            self.assertEqual(self.client.session[SESSION_KEY], identidade)

    def test_admin_e_membro_preservam_igreja_ativa(self):
        user = self._user('admin-membro-troca', ADMIN_MINISTERIO, MEMBRO_COMUM)
        igreja_b = Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Igreja B')
        self.client.force_login(user)
        sessao = self.client.session
        sessao['igreja_ativa_id'] = igreja_b.pk
        sessao.save()
        for papel, destino in (('admin-ministerio', 'configuracao:centro_ministerial'), ('membro', 'secretaria:portal_membro')):
            chave = f'{papel}:ministerio:{self.ministerio.pk}'
            resposta = self.client.post(self.seletor, {'chave': chave})
            self.assertRedirects(resposta, reverse(destino), fetch_redirect_response=False)
            self.assertEqual(self.client.session[CONTEXTO_ATUACAO_SESSION_KEY], chave)
            self.assertEqual(self.client.session['igreja_ativa_id'], igreja_b.pk)

    def test_post_rejeita_chaves_inexistentes_bloqueadas_e_revogadas(self):
        user = self._user('contexto-revogado', PASTOR_LOCAL, MEMBRO_COMUM, churches=[self.igreja])
        self.client.force_login(user)
        chave = f'pastor-local:igreja:{self.igreja.pk}'
        self.assertContains(self.client.get(self.seletor), chave)
        user.groups.remove(self.groups[PASTOR_LOCAL])
        for invalida in (chave, 'inexistente', f'departamento:departamento:{self.igreja.pk}'):
            self.assertRedirects(self.client.post(self.seletor, {'chave': invalida}), self.seletor, fetch_redirect_response=False)
            self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)
            self.assertEqual(self.client.session['igreja_ativa_id'], self.igreja.pk)
        user.groups.add(self.groups[PASTOR_LOCAL])
        self.assertContains(self.client.get(self.seletor), chave)
        user.perfil.igrejas_permitidas.clear()
        self.client.post(self.seletor, {'chave': chave})
        self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)
        self.assertNotIn('igreja_ativa_id', self.client.session)

    def test_destino_inexistente_nao_grava_contexto(self):
        user = self._user('destino-invalido', PASTOR_LOCAL, churches=[self.igreja])
        self.client.force_login(user)
        contexto, = resolver_contextos_atuacao(user)
        with patch('contas.contexto_atuacao_sessao.obter_contexto_atuacao', return_value=replace(contexto, destino='nao:existe')):
            resposta = self.client.post(self.seletor, {'chave': contexto.chave})
        self.assertRedirects(resposta, self.seletor, fetch_redirect_response=False)
        self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)

    def test_igreja_incompativel_e_grupo_revogado_limpam_contexto_ativo(self):
        igreja_b = Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Igreja B')
        user = self._user('contexto-incompativel', PASTOR_LOCAL, MEMBRO_COMUM, churches=[self.igreja, igreja_b])
        self.client.force_login(user)
        chave = f'pastor-local:igreja:{self.igreja.pk}'
        self.client.post(self.seletor, {'chave': chave})
        sessao = self.client.session
        sessao['igreja_ativa_id'] = igreja_b.pk
        sessao.save()
        self.assertContains(self.client.get(self.seletor), 'Como você quer atuar?')
        self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)
        self.assertEqual(self.client.session['igreja_ativa_id'], igreja_b.pk)
        self.client.post(self.seletor, {'chave': chave})
        user.groups.remove(self.groups[PASTOR_LOCAL])
        self.assertNotContains(self.client.get(self.seletor), chave)
        self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)

    def test_mede_consultas_do_login_e_seletor_com_dois_papeis_e_duas_igrejas(self):
        igreja_b = Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Igreja B')
        user = self._user(
            'contexto-consultas', PASTOR_LOCAL, TESOUREIRO, MEMBRO_COMUM, churches=[self.igreja, igreja_b],
        )
        with CaptureQueriesContext(connection) as login:
            resposta = self._login(user)
        self.assertRedirects(resposta, self.seletor, fetch_redirect_response=False)
        with CaptureQueriesContext(connection) as seletor:
            resposta = self.client.get(self.seletor)
        self.assertContains(resposta, 'name="chave"', count=5)
        self.assertLess(len(login), 100)
        self.assertLess(len(seletor), 150)
