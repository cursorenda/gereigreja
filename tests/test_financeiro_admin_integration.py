"""
Testes de integracao para a regra de acesso ao Financeiro por Admin Ministerio.

Cobre o comportamento real atraves do decorator @page_access_required('financeiro'),
usando o cliente de teste Django e o ciclo completo de request (middleware, sessao, view).
"""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import SESSION_KEY, get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from contas.constants import ADMIN_MINISTERIO, PASTOR_LOCAL, TESOUREIRO
from contas.contexto_atuacao import resolver_contextos_atuacao
from contas.contexto_atuacao_sessao import CONTEXTO_ATUACAO_SESSION_KEY
from configuracao.models import AssinaturaMinisterio, Igreja, Ministerio, PerfilUsuario, Plano
from financeiro.models import ContaBancaria


User = get_user_model()


class AdminMinisterioFinanceiroIntegracaoTest(TestCase):
    """Testa a regra de Financeiro via decorator @page_access_required real."""

    def setUp(self):
        self.grupo_admin, _ = Group.objects.get_or_create(name=ADMIN_MINISTERIO)
        self.grupo_pastor, _ = Group.objects.get_or_create(name=PASTOR_LOCAL)
        self.grupo_tesoureiro, _ = Group.objects.get_or_create(name=TESOUREIRO)

        self.admin_user = User.objects.create_user(username='admin_base', password='demo123')

        self.ministerio = Ministerio.objects.create(
            nome_fantasia='Ministerio Integracao',
            cnpj='99.999.999/0001-99',
            cidade='Cidade Teste',
            estado='SP',
            administrador_principal=self.admin_user,
            ativo=True,
        )

        self.igreja_sede = Igreja.objects.create(
            nome_igreja='Sede Integracao',
            ministerio=self.ministerio,
            tipo_igreja='sede',
            cidade='Cidade Teste',
            estado='SP',
        )
        self.igreja_independente = Igreja.objects.create(
            nome_igreja='Independente Integracao',
            ministerio=self.ministerio,
            tipo_igreja='independente',
            cidade='Cidade Teste',
            estado='SP',
        )
        self.igreja_regional = Igreja.objects.create(
            nome_igreja='Regional Integracao',
            ministerio=self.ministerio,
            tipo_igreja='regional',
            cidade='Cidade Teste',
            estado='SP',
        )
        self.igreja_congregacao = Igreja.objects.create(
            nome_igreja='Congregacao Integracao',
            ministerio=self.ministerio,
            tipo_igreja='congregacao',
            cidade='Cidade Teste',
            estado='SP',
        )

        self.ministerio_b = Ministerio.objects.create(
            nome_fantasia='Ministerio B',
            cnpj='88.888.888/0001-88',
            cidade='Cidade Teste',
            estado='SP',
            administrador_principal=self.admin_user,
        )
        self.igreja_outro_ministerio = Igreja.objects.create(
            nome_igreja='Sede Ministerio B',
            ministerio=self.ministerio_b,
            tipo_igreja='sede',
            cidade='Cidade Teste',
            estado='SP',
        )

        # O plano dá direito aos módulos; os papéis e a atuação ainda limitam o acesso.
        self.plano = Plano.objects.create(
            nome='ministerio', codigo_plano='fixture_financeiro_admin',
            preco_mensal=Decimal('10.00'), preco_anual=Decimal('0.00'),
            ativo=True, limite_membros=2,
            limite_igrejas=Igreja.objects.filter(ministerio=self.ministerio).count(),
            permite_modulo_secretaria=True, permite_modulo_financeiro=True,
            permite_modulo_agenda=False, permite_modulo_eventos=False,
            permite_modulo_escola_biblica=False, permite_modulo_comunicacao=False,
        )
        agora = timezone.now()
        self.assinatura = AssinaturaMinisterio.objects.create(
            ministerio=self.ministerio, plano=self.plano, status='ativa',
            ciclo_pagamento='mensal', data_inicio=agora - timedelta(days=1),
            data_fim=agora + timedelta(days=29),
        )

    def _criar_user_admin(self):
        user = User.objects.create_user(username='admin_integracao', password='demo123')
        user.groups.add(self.grupo_admin)
        PerfilUsuario.objects.get_or_create(
            user=user,
            defaults={'ministerio': self.ministerio},
        )
        return user

    def _criar_user_pastor(self):
        user = User.objects.create_user(username='pastor_integracao', password='demo123')
        user.groups.add(self.grupo_pastor)
        perfil, _ = PerfilUsuario.objects.get_or_create(
            user=user,
            defaults={'ministerio': self.ministerio},
        )
        perfil.igrejas_permitidas.set([self.igreja_sede])
        from tests.support.pastoral import pastor_explicito_para_teste
        pastor_explicito_para_teste(user)
        return user

    def _criar_user_tesoureiro(self):
        user = User.objects.create_user(username='tesoureiro_integracao', password='demo123')
        user.groups.add(self.grupo_tesoureiro)
        perfil, _ = PerfilUsuario.objects.get_or_create(
            user=user,
            defaults={'ministerio': self.ministerio},
        )
        perfil.igrejas_permitidas.set([self.igreja_sede])
        return user

    def test_admin_sede_exige_selecao_e_atuacao_admin_nega_financeiro(self):
        user = self._criar_user_admin()
        response = self._get_financeiro_apos_login(user, self.igreja_sede)
        self.assertRedirects(response, reverse('contas:contexto_atuacao'), fetch_redirect_response=False)
        self._ativar_atuacao(user, 'admin-ministerio')
        self.assertEqual(self.client.get(reverse('financeiro:painel_financeiro')).status_code, 403)

    def test_admin_independente_exige_selecao_e_atuacao_admin_nega_financeiro(self):
        user = self._criar_user_admin()
        response = self._get_financeiro_apos_login(user, self.igreja_independente)
        self.assertRedirects(response, reverse('contas:contexto_atuacao'), fetch_redirect_response=False)
        self._ativar_atuacao(user, 'admin-ministerio')
        self.assertEqual(self.client.get(reverse('financeiro:painel_financeiro')).status_code, 403)

    def test_admin_regional_nega(self):
        """Admin Ministerio + Regional -> 403."""
        user = self._criar_user_admin()
        response = self._get_financeiro_apos_login(user, self.igreja_regional)
        self.assertEqual(response.status_code, 403)

    def test_admin_congregacao_nega(self):
        """Admin Ministerio + Congregacao -> 403."""
        user = self._criar_user_admin()
        response = self._get_financeiro_apos_login(user, self.igreja_congregacao)
        self.assertEqual(response.status_code, 403)

    def test_admin_sem_igreja_nega(self):
        """Admin Ministerio + sem igreja ativa -> 403."""
        user = self._criar_user_admin()
        response = self._get_financeiro_apos_login(user, None)
        self.assertEqual(response.status_code, 403)

    def test_admin_igreja_fora_escopo_nega(self):
        """Admin Ministerio + igreja de outro ministerio -> 403."""
        user = self._criar_user_admin()
        response = self._get_financeiro_apos_login(user, self.igreja_outro_ministerio)
        self.assertEqual(response.status_code, 403)

    def test_pastor_local_exige_selecao_e_sua_atuacao_nega_financeiro(self):
        user = self._criar_user_pastor()
        response = self._get_financeiro_apos_login(user, self.igreja_sede)
        self.assertRedirects(response, reverse('contas:contexto_atuacao'), fetch_redirect_response=False)
        self._ativar_atuacao(user, 'pastor-local')
        self.assertEqual(self.client.get(reverse('financeiro:painel_financeiro')).status_code, 403)

    def test_tesoureiro_exige_selecao_e_sua_atuacao_permite_financeiro(self):
        user = self._criar_user_tesoureiro()
        response = self._get_financeiro_apos_login(user, self.igreja_sede)
        self.assertRedirects(response, reverse('contas:contexto_atuacao'), fetch_redirect_response=False)
        self._ativar_atuacao(user, 'tesoureiro')
        response = self.client.get(reverse('financeiro:painel_financeiro'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'financeiro/painel_financeiro.html')
        self.assertEqual(response.context['ministerio'].pk, self.ministerio.pk)
        self.assertQuerySetEqual(response.context['igrejas_org'], [self.igreja_sede], ordered=False)
        self.assertTrue(all(
            conta.igreja_id == self.igreja_sede.pk
            for conta in response.context['contas_bancarias_dropdown']
        ))

    def test_sem_plano_nao_concede_financeiro_ao_tesoureiro(self):
        user = self._criar_user_tesoureiro()
        self.assinatura.delete()
        self.plano.delete()

        response = self._get_financeiro_apos_login(user, self.igreja_sede)

        self.assertEqual(response.status_code, 403)
        self.assertNotIn('total_receitas', response.context or {})
        self.assertFalse(any(ctx.tipo == 'tesoureiro' for ctx in resolver_contextos_atuacao(user)))

    def test_plano_sem_financeiro_nao_concede_acesso_ao_tesoureiro(self):
        user = self._criar_user_tesoureiro()
        self.plano.permite_modulo_financeiro = False
        self.plano.save(update_fields=['permite_modulo_financeiro'])

        response = self._get_financeiro_apos_login(user, self.igreja_sede)

        self.assertEqual(response.status_code, 403)
        self.assertNotIn('total_receitas', response.context or {})
        self.assertFalse(any(ctx.tipo == 'tesoureiro' for ctx in resolver_contextos_atuacao(user)))

    def test_igreja_de_outro_ministerio_na_sessao_nao_amplia_escopo(self):
        user = self._criar_user_tesoureiro()
        conta_privada = ContaBancaria.objects.create(
            igreja=self.igreja_outro_ministerio,
            nome_identificacao='Conta privada de outro Ministério',
            saldo_inicial=Decimal('987.65'),
        )
        self._get_financeiro_apos_login(user, self.igreja_sede)
        self._ativar_atuacao(user, 'tesoureiro')
        session = self.client.session
        session['igreja_ativa_id'] = self.igreja_outro_ministerio.pk
        session.save()

        response = self.client.get(reverse('financeiro:painel_financeiro'))

        # O middleware descarta a igreja estrangeira e seleciona a única permitida.
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.session['igreja_ativa_id'], self.igreja_sede.pk)
        self.assertEqual(response.wsgi_request.igreja_ativa.pk, self.igreja_sede.pk)
        self.assertEqual(response.context['ministerio'].pk, self.ministerio.pk)
        self.assertQuerySetEqual(response.context['igrejas_org'], [self.igreja_sede])
        self.assertNotIn(conta_privada, response.context['contas_bancarias_dropdown'])
        self.assertNotContains(response, conta_privada.nome_identificacao)
        self.assertEqual(user.perfil.ministerio_id, self.ministerio.pk)
        self.assertQuerySetEqual(user.perfil.igrejas_permitidas.all(), [self.igreja_sede])

    def test_superuser_sem_papel_funcional_e_negado(self):
        user = User.objects.create_user(
            username='superuser_sem_papel_integracao',
            password='demo123',
            is_superuser=True,
        )
        PerfilUsuario.objects.create(user=user, ministerio=self.ministerio)

        response = self._get_financeiro_apos_login(user, self.igreja_sede)
        self.assertEqual(response.status_code, 403)

    def test_troca_de_atuacao_revalida_financeiro_sem_trocar_user(self):
        user = self._criar_user_admin()
        user.groups.add(self.grupo_tesoureiro)
        user.perfil.igrejas_permitidas.add(self.igreja_sede)
        response = self._get_financeiro_apos_login(user, self.igreja_sede)
        self.assertRedirects(response, reverse('contas:contexto_atuacao'), fetch_redirect_response=False)

        for tipo, expected in (('admin-ministerio', 403), ('tesoureiro', 200), ('admin-ministerio', 403)):
            with self.subTest(atuacao=tipo, expected=expected):
                self._ativar_atuacao(user, tipo)
                response = self.client.get(reverse('financeiro:painel_financeiro'))
                self.assertEqual(response.status_code, expected)
                self.assertEqual(response.wsgi_request.user.pk, user.pk)
                self.assertEqual(self.client.session['igreja_ativa_id'], self.igreja_sede.pk)

    def _get_financeiro_apos_login(self, user, igreja_ativa=None):
        """Autentica e escolhe igreja; não prepara uma atuação nem concede acesso."""
        self.client.force_login(user)
        session = self.client.session
        if igreja_ativa is not None:
            session['igreja_ativa_id'] = igreja_ativa.pk
        else:
            session.pop('igreja_ativa_id', None)
        session.save()
        self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)
        return self.client.get(reverse('financeiro:painel_financeiro'))

    def _ativar_atuacao(self, user, tipo):
        contextos = [ctx for ctx in resolver_contextos_atuacao(user) if ctx.tipo == tipo]
        self.assertEqual(len(contextos), 1)
        contexto = contextos[0]
        response = self.client.post(reverse('contas:contexto_atuacao'), {'chave': contexto.chave})
        self.assertRedirects(response, contexto.url_destino, fetch_redirect_response=False)
        self.assertEqual(self.client.session[CONTEXTO_ATUACAO_SESSION_KEY], contexto.chave)
        self.assertEqual(self.client.session[SESSION_KEY], str(user.pk))
