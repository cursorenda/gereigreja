from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from configuracao.models import AssinaturaMinisterio, Igreja, Ministerio, PerfilUsuario, Plano
from contas.constants import ADMIN_MINISTERIO
from contas.contexto_atuacao import resolver_contextos_atuacao


User = get_user_model()


class JornadaEstruturaRealSessionTests(TestCase):
    """Validação com sessão real (sem patch de contexto)."""

    def setUp(self):
        self.grupo_admin, _ = Group.objects.get_or_create(name=ADMIN_MINISTERIO)
        self.plano, _ = Plano.objects.get_or_create(
            nome='ministerio',
            defaults={
                'preco_mensal': 0,
                'preco_anual': 0,
                'limite_membros': 0,
                'limite_igrejas': 0,
                'ativo': True,
                'is_visible': True,
                'liberado_publicamente': True,
            },
        )

    def _criar_admin(self, email, nome_ministerio='Ministerio Jornada Real'):
        user = User.objects.create_user(username=email, email=email, password='SenhaForte123!')
        user.groups.add(self.grupo_admin)
        ministerio = Ministerio.objects.create(nome_fantasia=nome_ministerio, administrador_principal=user, ativo=True)
        PerfilUsuario.objects.get_or_create(user=user, defaults={'ministerio': ministerio})
        PerfilUsuario.objects.filter(user=user).update(ministerio=ministerio)
        igreja = Igreja.objects.get(ministerio=ministerio)
        AssinaturaMinisterio.objects.create(
            ministerio=ministerio,
            plano=self.plano,
            data_inicio=timezone.now() - timedelta(days=1),
            data_fim=timezone.now() + timedelta(days=30),
            status='ativa',
            ciclo_pagamento='mensal',
        )
        return user, ministerio, igreja

    def _login_com_contexto_real(self, user, igreja):
        """Login real + contexto de atuação real na sessão (sem patch)."""
        logged = self.client.login(username=user.email, password='SenhaForte123!')
        assert logged, 'login falhou'
        user_fresh = User.objects.select_related('perfil__ministerio').get(pk=user.pk)
        contextos = resolver_contextos_atuacao(user_fresh)
        ctx = next((c for c in contextos if c.tipo == 'admin-ministerio' and c.ministerio_id == igreja.ministerio_id), None)
        assert ctx is not None, f'contexto admin-ministerio não resolvido: {contextos}'
        session = self.client.session
        session['contexto_atuacao'] = ctx.chave
        session['igreja_ativa_id'] = igreja.id
        session['ministerio_ativo_id'] = igreja.ministerio_id
        session.save()
        return ctx

    def _get(self):
        return self.client.get(reverse('configuracao:jornada_estrutura_igreja'))

    def _post(self, resposta, confirmar=False):
        data = {'resposta': resposta}
        if confirmar:
            data['confirmar'] = '1'
        return self.client.post(reverse('configuracao:jornada_estrutura_igreja'), data)

    def test_entrada_exclusiva_em_configuracoes_e_nao_na_secretaria(self):
        user, ministerio, sede = self._criar_admin('cfg@test.local', 'Min Cfg')
        self._login_com_contexto_real(user, sede)

        # área de gestão do ministério (Configurações) mostra a meta
        resp_cfg = self.client.get(reverse('configuracao:lista_igrejas'))
        self.assertEqual(resp_cfg.status_code, 200)
        self.assertContains(resp_cfg, 'Organize a estrutura da sua igreja')
        self.assertContains(resp_cfg, reverse('configuracao:jornada_estrutura_igreja'))

        # painel da Secretaria NÃO oferece segunda entrada para a mesma meta
        resp_dash = self.client.get(reverse('secretaria:dashboard'))
        self.assertEqual(resp_dash.status_code, 200)
        self.assertNotContains(resp_dash, reverse('configuracao:jornada_estrutura_igreja'))
        self.assertNotContains(resp_dash, 'Organize a estrutura da sua igreja')

        # meta abre normalmente
        resp = self._get()
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Como sua igreja está organizada?')

    def test_tres_caminhos_e_resumo_antes_de_concluir(self):
        user, ministerio, sede = self._criar_admin('tres@test.local', 'Min Tres')
        self._login_com_contexto_real(user, sede)

        r = self._post('independente', confirmar=False)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Resumo antes da confirmação')
        self.assertContains(r, 'Confirmar estrutura')
        ministerio.refresh_from_db()
        self.assertIsNone(ministerio.jornada_estrutura_organizada_em)

        r = self._post('sede', confirmar=False)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Resumo antes da confirmação')
        ministerio.refresh_from_db()
        self.assertIsNone(ministerio.jornada_estrutura_organizada_em)

        r = self._post('parte_de_ministerio', confirmar=False)
        self.assertEqual(r.status_code, 302)
        ministerio.refresh_from_db()
        self.assertIsNone(ministerio.jornada_estrutura_organizada_em)
        r2 = self.client.get(reverse('configuracao:jornada_estrutura_igreja'))
        self.assertContains(r2, 'convite/vínculo')

    def test_escolha_incompativel_rejeitada(self):
        user, ministerio, sede = self._criar_admin('incomp@test.local', 'Min Incomp')
        self._login_com_contexto_real(user, sede)
        r = self._post('independente', confirmar=True)
        self.assertEqual(r.status_code, 400)
        ministerio.refresh_from_db()
        self.assertIsNone(ministerio.jornada_estrutura_organizada_em)
        self.assertContains(r, 'Não foi possível confirmar', status_code=400)

    def test_motivo_bloqueio_sem_pendencias_individuais_exige_revisao(self):
        from unittest.mock import patch
        user, ministerio, sede = self._criar_admin('bloq@test.local', 'Min Bloq')
        self._login_com_contexto_real(user, sede)
        # confirma estrutura (estado consistente)
        r = self._post('sede', confirmar=True)
        self.assertEqual(r.status_code, 302)
        ministerio.refresh_from_db()
        data_original = ministerio.jornada_estrutura_organizada_em
        self.assertIsNotNone(data_original)

        avaliacao_bloqueio = {
            'ok': False,
            'motivos_bloqueio': ['Motivo canônico de bloqueio sem item individual.'],
            'pendencias': [],
            'resumo': {'tipo': 'sede', 'total': 1, 'sedes': [sede], 'regionais': [], 'subs': [], 'independentes': [], 'subs_sem_vinculo': []},
            'pode_confirmar_rede': False,
            'pode_confirmar_sede': False,
            'pode_confirmar_independente': False,
            'pode_salvar_identidade': False,
            'bloqueios': ['Motivo canônico de bloqueio sem item individual.'],
        }
        with patch('configuracao.services_estrutura_igrejas.avaliar_estrutura_para_jornada', return_value=avaliacao_bloqueio), \
             patch('configuracao.context_onboarding.avaliar_estrutura_para_jornada', return_value=avaliacao_bloqueio):
            resp = self._get()
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, 'Confirmada anteriormente, mas requer revisão')
            self.assertContains(resp, 'Motivo canônico de bloqueio sem item individual.')
            content = resp.content.decode('utf-8', errors='ignore')
            self.assertNotIn('Meta concluída', content)
            # confirmação histórica preservada
            ministerio.refresh_from_db()
            self.assertEqual(ministerio.jornada_estrutura_organizada_em, data_original)
            # reconfirmação bloqueada pelo motivo de bloqueio canônico
            r2 = self._post('sede', confirmar=True)
            self.assertEqual(r2.status_code, 400)
        ministerio.refresh_from_db()
        self.assertEqual(ministerio.jornada_estrutura_organizada_em, data_original)

    def test_confirmada_depois_vira_pendencia_preserva_data_historica(self):
        user, ministerio, sede = self._criar_admin('hist@test.local', 'Min Hist')
        self._login_com_contexto_real(user, sede)
        r = self._post('sede', confirmar=True)
        self.assertEqual(r.status_code, 302)
        ministerio.refresh_from_db()
        data_original = ministerio.jornada_estrutura_organizada_em
        self.assertIsNotNone(data_original)

        Igreja.objects.create(ministerio=ministerio, nome_igreja='Sede Legada 2', tipo_igreja='sede')
        ministerio.refresh_from_db()
        self.assertEqual(ministerio.jornada_estrutura_organizada_em, data_original)

        resp = self._get()
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Confirmada anteriormente, mas requer revisão')
        self.assertContains(resp, 'Sede Legada 2')
        self.assertContains(resp, 'data histórica de confirmação foi preservada')
        content = resp.content.decode('utf-8', errors='ignore')
        self.assertNotIn('Meta concluída', content)
        self.assertNotIn('Meta conclu�da', content)
        r2 = self._post('sede', confirmar=True)
        self.assertEqual(r2.status_code, 400)
        ministerio.refresh_from_db()
        self.assertEqual(ministerio.jornada_estrutura_organizada_em, data_original)

    def test_percurso_gestao_ministerio_sem_acesso_secretaria_conclui_e_oferece_retorno(self):
        # percurso pela área de gestão do ministério SEM acesso à Secretaria
        from unittest.mock import patch
        user, ministerio, sede = self._criar_admin('semsec@test.local', 'Min Sem Sec')
        self._login_com_contexto_real(user, sede)

        # entra pela gestão do ministério
        resp_cfg = self.client.get(reverse('configuracao:lista_igrejas'))
        self.assertEqual(resp_cfg.status_code, 200)
        self.assertContains(resp_cfg, 'Organize a estrutura da sua igreja')

        # abre a meta e conclui mesmo sem acesso à Secretaria
        with patch('contas.page_permissions.usuario_pode_usar_modulo', return_value=False):
            resp_meta = self._get()
            self.assertEqual(resp_meta.status_code, 200)
            r = self._post('sede', confirmar=True)
            self.assertEqual(r.status_code, 302)
            ministerio.refresh_from_db()
            self.assertIsNotNone(ministerio.jornada_estrutura_organizada_em)

            # após confirmação: sem acesso à Secretaria => oferece retorno à gestão/estrutura
            resp = self._get()
            self.assertEqual(resp.status_code, 200)
            self.assertNotContains(resp, 'Ir para a Secretaria')
            self.assertContains(resp, 'Voltar para a estrutura do ministério')
            self.assertContains(resp, reverse('configuracao:lista_igrejas'))

    def test_conclusao_com_sede_ou_independente_autorizada_oferece_secretaria(self):
        user, ministerio, sede = self._criar_admin('secok@test.local', 'Min Sec Ok')
        self._login_com_contexto_real(user, sede)
        self._post('sede', confirmar=True)
        resp = self._get()
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Ir para a Secretaria')
        self.assertContains(resp, reverse('secretaria:dashboard'))
        # segue link real e confirma que abre na igreja exibida
        resp_dash = self.client.get(reverse('secretaria:dashboard'))
        self.assertEqual(resp_dash.status_code, 200)
        self.assertContains(resp_dash, sede.nome_igreja)

    def test_percurso_independente_por_gerenciar_igrejas_conclui_e_vai_para_secretaria(self):
        # Sessão real, igreja Independente: entra por Gerenciar Igrejas, conclui meta, segue para Secretaria.
        user, ministerio, sede = self._criar_admin('indep@test.local', 'Min Indep')
        # transforma a igreja padrão em Independente (mesmo ministério, contexto real)
        sede.tipo_igreja = 'independente'
        sede.igreja_superior = None
        sede.save(update_fields=['tipo_igreja', 'igreja_superior'])
        self._login_com_contexto_real(user, sede)

        # entra por Gerenciar Igrejas (Configurações do Ministério)
        resp_cfg = self.client.get(reverse('configuracao:lista_igrejas'))
        self.assertEqual(resp_cfg.status_code, 200)
        self.assertContains(resp_cfg, 'Organize a estrutura da sua igreja')
        self.assertContains(resp_cfg, reverse('configuracao:jornada_estrutura_igreja'))

        # abre a meta
        resp_meta = self._get()
        self.assertEqual(resp_meta.status_code, 200)
        self.assertContains(resp_meta, 'Como sua igreja está organizada?')

        # confirma como independente
        r = self._post('independente', confirmar=True)
        self.assertEqual(r.status_code, 302)
        ministerio.refresh_from_db()
        self.assertIsNotNone(ministerio.jornada_estrutura_organizada_em)

        # próximo passo: Ir para a Secretaria
        resp = self._get()
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Ir para a Secretaria')
        self.assertContains(resp, reverse('secretaria:dashboard'))

        # segue "Ir para a Secretaria" e confirma que o painel abre na mesma igreja
        resp_dash = self.client.get(reverse('secretaria:dashboard'))
        self.assertEqual(resp_dash.status_code, 200)
        self.assertContains(resp_dash, sede.nome_igreja)

    def test_ausencia_atalho_secretaria_em_regional_e_congregacao(self):
        user, ministerio, sede = self._criar_admin('regcong@test.local', 'Min RegCong')
        # cria regional e congregação reais
        regional = Igreja.objects.create(ministerio=ministerio, nome_igreja='Regional Norte', tipo_igreja='regional', igreja_superior=sede)
        congregacao = Igreja.objects.create(ministerio=ministerio, nome_igreja='Cong Centro', tipo_igreja='congregacao', igreja_superior=regional)

        # contexto ativo em Regional (estrutura é rede com Sede) - confirma como 'sede'
        self._login_com_contexto_real(user, regional)
        r = self._post('sede', confirmar=True)
        self.assertEqual(r.status_code, 302, getattr(r, 'content', b'')[:500])
        ministerio.refresh_from_db()
        self.assertIsNotNone(ministerio.jornada_estrutura_organizada_em)
        resp = self._get()
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, 'Ir para a Secretaria')
        self.assertContains(resp, 'Voltar para a estrutura do ministério')

        # contexto ativo em Congregação (nova sessão/contexto)
        self.client.logout()
        self._login_com_contexto_real(user, congregacao)
        resp2 = self._get()
        self.assertEqual(resp2.status_code, 200)
        self.assertNotContains(resp2, 'Ir para a Secretaria')
        self.assertContains(resp2, 'Voltar para a estrutura do ministério')

    def test_indicacao_secretaria_sem_igreja_ativa_valida(self):
        user, ministerio, sede = self._criar_admin('secsem@test.local', 'Min Sec Sem')
        self._login_com_contexto_real(user, sede)
        self._post('sede', confirmar=True)
        owner2 = User.objects.create_user(username='owner2@test.local', email='owner2@test.local', password='SenhaForte123!')
        outro = Ministerio.objects.create(nome_fantasia='Outro Min', administrador_principal=owner2, ativo=True)
        Igreja.objects.filter(pk=sede.pk).update(ministerio_id=outro.id)
        session = self.client.session
        session['igreja_ativa_id'] = sede.pk
        session.save()
        resp = self._get()
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, 'Ir para a Secretaria')
        self.assertContains(resp, 'Voltar para a estrutura do ministério')

    def test_indicacao_secretaria_sem_permissao_acesso_meta(self):
        # Meta restrita ao Administrador do Ministério.
        owner = User.objects.create_user(username='owner_np@test.local', email='owner_np@test.local', password='SenhaForte123!')
        user = User.objects.create_user(username='nopermsec@test.local', email='nopermsec@test.local', password='SenhaForte123!')
        ministerio = Ministerio.objects.create(nome_fantasia='Min NoPerm', administrador_principal=owner, ativo=True)
        PerfilUsuario.objects.get_or_create(user=user, defaults={'ministerio': ministerio})
        PerfilUsuario.objects.filter(user=user).update(ministerio=ministerio)
        sede = Igreja.objects.get(ministerio=ministerio)
        logged = self.client.login(username='nopermsec@test.local', password='SenhaForte123!')
        self.assertTrue(logged)
        session = self.client.session
        session['igreja_ativa_id'] = sede.id
        session['ministerio_ativo_id'] = ministerio.id
        session.save()
        resp = self._get()
        self.assertIn(resp.status_code, (302, 403))
