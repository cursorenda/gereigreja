from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from configuracao.models import AssinaturaMinisterio, Igreja, Ministerio, PerfilUsuario, Plano
from contas.constants import ADMIN_MINISTERIO
from contas.contexto_atuacao import resolver_contextos_atuacao
from secretaria.models import JornadaSecretariaProgresso, Membro, TipoPessoa


User = get_user_model()


class JornadaSecretariaRealSessionTests(TestCase):
    def setUp(self):
        self.grupo_admin, _ = Group.objects.get_or_create(name=ADMIN_MINISTERIO)
        self.plano, _ = Plano.objects.get_or_create(
            nome='ministerio',
            defaults={'preco_mensal': 0, 'preco_anual': 0, 'limite_membros': 0, 'limite_igrejas': 0,
                      'ativo': True, 'is_visible': True, 'liberado_publicamente': True},
        )

    def _criar_admin(self, email, nome='Min Sec Jornada'):
        user = User.objects.create_user(username=email, email=email, password='SenhaForte123!')
        user.groups.add(self.grupo_admin)
        ministerio = Ministerio.objects.create(nome_fantasia=nome, administrador_principal=user, ativo=True)
        PerfilUsuario.objects.get_or_create(user=user, defaults={'ministerio': ministerio})
        PerfilUsuario.objects.filter(user=user).update(ministerio=ministerio)
        igreja = Igreja.objects.get(ministerio=ministerio)
        AssinaturaMinisterio.objects.create(ministerio=ministerio, plano=self.plano,
            data_inicio=timezone.now() - timedelta(days=1), data_fim=timezone.now() + timedelta(days=30),
            status='ativa', ciclo_pagamento='mensal')
        return user, ministerio, igreja

    def _login(self, user, igreja):
        logged = self.client.login(username=user.email, password='SenhaForte123!')
        assert logged
        user_fresh = User.objects.select_related('perfil__ministerio').get(pk=user.pk)
        contextos = resolver_contextos_atuacao(user_fresh)
        ctx = next((c for c in contextos if c.tipo == 'admin-ministerio' and c.ministerio_id == igreja.ministerio_id), None)
        assert ctx is not None
        session = self.client.session
        session['contexto_atuacao'] = ctx.chave
        session['igreja_ativa_id'] = igreja.id
        session['ministerio_ativo_id'] = igreja.ministerio_id
        session.save()

    def _criar_membro(self, igreja, nome='Pessoa Teste'):
        from secretaria.models import StatusPessoa
        tipo, _ = TipoPessoa.objects.get_or_create(nome='Membro', defaults={'descricao': ''})
        status, _ = StatusPessoa.objects.get_or_create(nome='Ativo', defaults={'descricao': ''})
        return Membro.objects.create(nome=nome, igreja=igreja, tipo_pessoa=tipo, status_pessoa=status)

    def test_igreja_sem_pessoas_mostra_cadastrar_primeira_pessoa(self):
        user, ministerio, sede = self._criar_admin('sem@test.local', 'Min Sem Pessoas')
        self._login(user, sede)
        resp = self.client.get(reverse('secretaria:dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Cadastrar primeira pessoa')
        self.assertContains(resp, reverse('secretaria:cadastrar_membro_premium'))
        self.assertNotContains(resp, 'Localizar e conferir uma ficha')

    def test_dashboard_nao_cria_progresso_na_visita(self):
        """Regressão: visitar o dashboard não deve gravar JornadaSecretariaProgresso."""
        user, ministerio, sede = self._criar_admin('visit@test.local', 'Min Visita')
        self._login(user, sede)
        self.assertFalse(JornadaSecretariaProgresso.objects.filter(igreja=sede).exists())
        resp = self.client.get(reverse('secretaria:dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Cadastrar primeira pessoa')
        # leitura/exibição do estado inicial não grava registro
        self.assertFalse(JornadaSecretariaProgresso.objects.filter(igreja=sede).exists())

        # também não grava quando já existem fichas
        self._criar_membro(sede, 'Joao Visita')
        resp2 = self.client.get(reverse('secretaria:dashboard'))
        self.assertEqual(resp2.status_code, 200)
        self.assertContains(resp2, 'Localizar e conferir uma ficha')
        self.assertFalse(JornadaSecretariaProgresso.objects.filter(igreja=sede).exists())

    def test_igreja_com_fichas_mostra_localizar_e_conferir(self):
        user, ministerio, sede = self._criar_admin('com@test.local', 'Min Com Pessoas')
        self._criar_membro(sede, 'Joao')
        self._login(user, sede)
        resp = self.client.get(reverse('secretaria:dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Localizar e conferir uma ficha')
        self.assertContains(resp, reverse('secretaria:lista_pessoas'))

    def test_abrir_ficha_inicia_revisao_e_confirmar_conta(self):
        user, ministerio, sede = self._criar_admin('fluxo@test.local', 'Min Fluxo')
        membro = self._criar_membro(sede, 'Maria')
        self._login(user, sede)

        # abrir ficha (GET) inicia revisão
        resp = self.client.get(reverse('secretaria:editar_membro', args=[membro.pk]))
        self.assertEqual(resp.status_code, 200)
        prog = JornadaSecretariaProgresso.objects.get(igreja=sede)
        self.assertIsNotNone(prog.ficha_revisao_iniciada_em)
        self.assertIsNone(prog.ficha_conferida_em)
        self.assertContains(resp, 'Conferi a ficha')

        # confirmar (POST) conta etapa
        resp2 = self.client.post(reverse('secretaria:confirmar_ficha_jornada', args=[membro.pk]), follow=True)
        self.assertEqual(resp2.status_code, 200)
        prog.refresh_from_db()
        self.assertIsNotNone(prog.ficha_conferida_em)
        self.assertEqual(prog.ficha_conferida_membro_id, membro.pk)

        # idempotente
        primeira = prog.ficha_conferida_em
        self.client.post(reverse('secretaria:confirmar_ficha_jornada', args=[membro.pk]), follow=True)
        prog.refresh_from_db()
        self.assertEqual(prog.ficha_conferida_em, primeira)
        self.assertEqual(JornadaSecretariaProgresso.objects.filter(igreja=sede).count(), 1)

    def test_nao_confirma_ficha_de_outra_unidade(self):
        user, ministerio, sede = self._criar_admin('outra@test.local', 'Min Outra')
        # cria outra igreja no mesmo ministerio (regional) para ser outra unidade
        outra = Igreja.objects.create(ministerio=ministerio, nome_igreja='Regional 1', tipo_igreja='regional', igreja_superior=sede)
        membro_outra = self._criar_membro(outra, 'Pessoa Outra')
        self._login(user, sede)  # contexto ativo na sede

        # tentativa de confirmar ficha de outra unidade (não está na igreja ativa)
        resp = self.client.post(reverse('secretaria:confirmar_ficha_jornada', args=[membro_outra.pk]), follow=True)
        self.assertEqual(resp.status_code, 200)
        # não deve registrar progresso na sede
        prog = JornadaSecretariaProgresso.objects.filter(igreja=sede).first()
        self.assertTrue(prog is None or prog.ficha_conferida_em is None)
        # e não deve registrar na outra
        prog_outra = JornadaSecretariaProgresso.objects.filter(igreja=outra).first()
        self.assertTrue(prog_outra is None or prog_outra.ficha_conferida_em is None)

    def test_progresso_preservado_quando_outra_pessoa_assume(self):
        user1, ministerio, sede = self._criar_admin('p1@test.local', 'Min Preserva')
        membro = self._criar_membro(sede, 'Ana')
        self._login(user1, sede)
        # inicia revisão
        self.client.get(reverse('secretaria:editar_membro', args=[membro.pk]))
        prog = JornadaSecretariaProgresso.objects.get(igreja=sede)
        self.assertIsNotNone(prog.ficha_revisao_iniciada_em)

        # outra pessoa autorizada assume (outro admin do mesmo ministerio)
        user2 = User.objects.create_user(username='p2@test.local', email='p2@test.local', password='SenhaForte123!')
        user2.groups.add(self.grupo_admin)
        PerfilUsuario.objects.get_or_create(user=user2, defaults={'ministerio': ministerio})
        PerfilUsuario.objects.filter(user=user2).update(ministerio=ministerio)
        self.client.logout()
        self._login(user2, sede)

        # vê progresso no dashboard
        resp = self.client.get(reverse('secretaria:dashboard'))
        self.assertContains(resp, 'Continuar conferência')
        self.assertContains(resp, reverse('secretaria:editar_membro', args=[membro.pk]))
        # CTA abre a ficha canônica de conferência (editar) com ação explícita de confirmação
        resp_ficha = self.client.get(reverse('secretaria:editar_membro', args=[membro.pk]))
        self.assertEqual(resp_ficha.status_code, 200)
        self.assertContains(resp_ficha, 'Conferi a ficha')
        # confirma (POST explícito)
        self.client.post(reverse('secretaria:confirmar_ficha_jornada', args=[membro.pk]), follow=True)
        prog.refresh_from_db()
        self.assertIsNotNone(prog.ficha_conferida_em)
        self.assertEqual(prog.ficha_conferida_por_id, user2.pk)

    def test_dashboard_revisao_iniciada_sem_ficha_acessivel_oferece_localizar_outra(self):
        # B02: quando revisão foi iniciada mas a ficha pendente não está mais acessível no contexto,
        # oferecer localização de outra ficha autorizada (sem continuar conferência quebrada).
        user, ministerio, sede = self._criar_admin('semficha@test.local', 'Min SemFicha')
        membro = self._criar_membro(sede, 'Pessoa Removida')
        self._criar_membro(sede, 'Outra Pessoa')  # mantém tem_pessoas=True
        self._login(user, sede)

        self.client.get(reverse('secretaria:editar_membro', args=[membro.pk]))
        prog = JornadaSecretariaProgresso.objects.get(igreja=sede)
        self.assertIsNotNone(prog.ficha_revisao_iniciada_em)

        # Ficha deixa de estar acessível (remoção). FK é SET_NULL => revisao_iniciada preservada.
        membro.delete()
        prog.refresh_from_db()
        self.assertTrue(prog.ficha_revisao_iniciada_em is not None)
        self.assertIsNone(prog.ficha_revisao_membro_id)

        resp = self.client.get(reverse('secretaria:dashboard'))
        self.assertContains(resp, 'Localizar outra ficha autorizada')
        self.assertNotContains(resp, 'Continuar conferência')

    def test_get_confirmar_ficha_retorna_405_e_nao_confere(self):
        user, ministerio, sede = self._criar_admin('get405@test.local', 'Min GET405')
        membro = self._criar_membro(sede, 'Pessoa GET')
        self._login(user, sede)

        # abre ficha (inicia revisão, mas não confirma)
        self.client.get(reverse('secretaria:editar_membro', args=[membro.pk]))

        resp = self.client.get(reverse('secretaria:confirmar_ficha_jornada', args=[membro.pk]))
        self.assertEqual(resp.status_code, 405)

        prog = JornadaSecretariaProgresso.objects.filter(igreja=sede).first()
        self.assertIsNotNone(prog)
        self.assertIsNone(prog.ficha_conferida_em)


    def test_lista_membros_preserva_contexto_jornada_e_banner_condicional(self):
        user, ministerio, sede = self._criar_admin('jctx@test.local', 'Min Jornada Contexto')
        self._criar_membro(sede, 'Pessoa Jornada Ctx')
        self._login(user, sede)

        # fora da jornada: sem banner e sem jornada no hidden/paginacao
        resp_normal = self.client.get(reverse('secretaria:lista_membros'))
        self.assertEqual(resp_normal.status_code, 200)
        self.assertNotContains(resp_normal, 'Jornada da Secretaria: conferir uma ficha.')
        self.assertNotContains(resp_normal, 'name="jornada" value="conferir"')

        # na jornada: banner + hidden preserva contexto
        resp_jornada = self.client.get(reverse('secretaria:lista_membros') + '?jornada=conferir')
        self.assertEqual(resp_jornada.status_code, 200)
        self.assertContains(resp_jornada, 'Jornada da Secretaria: conferir uma ficha.')
        self.assertContains(resp_jornada, 'name="jornada" value="conferir"')
        # limpar preserva jornada
        self.assertContains(resp_jornada, '?jornada=conferir')
