"""Integridade comercial em SQLite temporário; nenhuma fixture toca banco real."""
from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from contas.constants import ADMIN_MINISTERIO, MEMBRO_COMUM
from contas.contexto_atuacao import resolver_contextos_atuacao
from contas.contexto_atuacao_sessao import CONTEXTO_ATUACAO_SESSION_KEY
from configuracao.models import AssinaturaMinisterio, LiberacaoPlanoMinisterio, Ministerio, PerfilUsuario, Plano
from configuracao.services_assinatura import (
    ministerio_pode_adicionar_pessoa_ativa, ministerio_pode_criar_igreja,
    ministerio_pode_usar_modulo, usuario_pode_usar_modulo,
)
from secretaria.models import Pessoa, StatusPessoa, TipoPessoa
from tests.test_contas import dados_registro


class PioneiroIntegridadeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='admin-p36', password='Forte!973$Teste')
        self.user.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        self.ministerio = Ministerio.objects.create(nome_fantasia='Organização P36', administrador_principal=self.user, ativo=True)
        PerfilUsuario.objects.create(user=self.user, ministerio=self.ministerio)
        self.billing = reverse('configuracao:gerenciar_assinatura')

    def plano(self, codigo='pioneiro', nome='pioneiro', **kwargs):
        return Plano.objects.create(codigo_plano=codigo, nome=nome, **kwargs)

    def assinatura(self, plano, status='ativa', **kwargs):
        return AssinaturaMinisterio.objects.create(ministerio=self.ministerio, plano=plano,
                                                  status=status, data_inicio=timezone.now(), **kwargs)

    def login(self):
        return self.client.post(reverse('login'), {'username': self.user.username, 'password': 'Forte!973$Teste'})

    def test_cadastro_pioneiro_por_codigo_com_nome_diferente(self):
        plano = self.plano(nome='Entrada gratuita', limite_membros=70, limite_igrejas=1)
        response = self.client.post(reverse('contas:registrar'), dados_registro())
        ministry = Ministerio.objects.get(nome_fantasia='Ministério Novo')
        self.assertTrue(ministry.ativo)
        self.assertEqual(ministry.assinatura.plano_id, plano.pk)
        self.assertEqual(ministry.assinatura.status, 'gratuita')
        self.assertEqual(Plano.objects.count(), 1)
        self.assertRedirects(response, reverse('configuracao:editar_igreja_config', args=[ministry.igrejas.get().pk]), fetch_redirect_response=False)

    def test_cadastro_sem_pioneiro_permanece_pendente_sem_criar_plano(self):
        response = self.client.post(reverse('contas:registrar'), dados_registro())
        self.assertRedirects(response, reverse('contas:aguardando_aprovacao'), fetch_redirect_response=False)
        ministry = Ministerio.objects.get(nome_fantasia='Ministério Novo')
        self.assertFalse(ministry.ativo)
        self.assertFalse(AssinaturaMinisterio.objects.filter(ministerio=ministry).exists())
        self.assertFalse(Plano.objects.exists())

    def test_pioneiro_inativo_nao_concede_gratuidade_nem_modulos(self):
        self.plano(ativo=False)
        self.client.post(reverse('contas:registrar'), dados_registro())
        ministry = Ministerio.objects.get(nome_fantasia='Ministério Novo')
        self.assertFalse(ministry.ativo)
        self.assertFalse(ministerio_pode_usar_modulo(self.ministerio, 'financeiro'))

    def test_sem_plano_nao_libera_modulos_nem_capacidade_ilimitada(self):
        for modulo in ['secretaria', 'agenda', 'eventos', 'financeiro', 'escola_biblica', 'comunicacao']:
            with self.subTest(modulo=modulo):
                self.assertFalse(ministerio_pode_usar_modulo(self.ministerio, modulo))
                self.assertFalse(usuario_pode_usar_modulo(self.user, modulo))
        self.assertFalse(ministerio_pode_adicionar_pessoa_ativa(self.ministerio))
        self.assertFalse(ministerio_pode_criar_igreja(self.ministerio))

    def test_plano_valido_respeita_modulo_desabilitado(self):
        self.plano(permite_modulo_financeiro=False)
        self.assertFalse(usuario_pode_usar_modulo(self.user, 'financeiro'))
        self.assertTrue(usuario_pode_usar_modulo(self.user, 'secretaria'))

    def test_assinatura_paga_valida_preserva_atuacao_e_acesso(self):
        plano = self.plano(codigo='crescimento', nome='crescimento', preco_mensal=29)
        assinatura = self.assinatura(plano)
        response = self.login()
        self.assertRedirects(response, reverse('configuracao:centro_ministerial'), fetch_redirect_response=False)
        self.assertEqual(self.client.get(response.url).status_code, 200)
        self.assertEqual(self.client.get(self.billing).status_code, 200)
        assinatura.refresh_from_db()
        self.assertEqual((assinatura.status, assinatura.plano_id), ('ativa', plano.pk))

    def test_sem_permissao_billing_negado_mesmo_com_plano_valido(self):
        self.plano()
        reader = User.objects.create_user(username='leitor-p36')
        reader.groups.add(Group.objects.get_or_create(name=MEMBRO_COMUM)[0])
        PerfilUsuario.objects.create(user=reader, ministerio=self.ministerio)
        self.client.force_login(reader)
        self.assertEqual(self.client.get(self.billing).status_code, 403)
        self.assertEqual(self.client.post(self.billing, {'ativar_trial': 'true'}).status_code, 403)
        self.assertFalse(AssinaturaMinisterio.objects.filter(ministerio=self.ministerio).exists())

    def test_admin_irregular_login_e_consulta_regularizacao_sem_atuacao_artificial(self):
        assinatura = self.assinatura(self.plano(codigo='crescimento', nome='crescimento', preco_mensal=29), status='cancelada')
        response = self.login()
        self.assertRedirects(response, self.billing, fetch_redirect_response=False)
        self.assertEqual(self.client.get(self.billing).status_code, 200)
        self.assertEqual(resolver_contextos_atuacao(self.user), ())
        self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)
        assinatura.refresh_from_db()
        self.assertEqual(assinatura.status, 'cancelada')
        self.assertEqual(self.client.get(reverse('configuracao:editar_igreja_config', args=[self.ministerio.igrejas.get().pk])).status_code, 302)

    def test_sem_plano_admin_consulta_configuracao_comercial_sem_criar_plano(self):
        self.assertRedirects(self.login(), self.billing, fetch_redirect_response=False)
        response = self.client.get(self.billing)
        self.assertContains(response, 'Configuração comercial incompleta')
        self.assertFalse(Plano.objects.exists())
        self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)

    def test_atuacao_membro_nao_amplia_acesso_comercial_de_admin_irregular(self):
        self.assinatura(self.plano(codigo='crescimento', nome='crescimento', preco_mensal=29), status='cancelada')
        self.user.groups.add(Group.objects.get_or_create(name=MEMBRO_COMUM)[0])
        self.client.force_login(self.user)
        self.client.post(reverse('contas:contexto_atuacao'), {'chave': f'membro:ministerio:{self.ministerio.pk}'})
        self.assertEqual(self.client.get(self.billing).status_code, 403)

    def test_contratacao_gratuita_conta_ativos_sem_attribute_error(self):
        plano = self.plano(limite_membros=1, liberado_publicamente=True, contratacao_publica_liberada=True)
        assinatura = self.assinatura(plano, status='gratuita')
        igreja = self.ministerio.igrejas.get()
        inativo = StatusPessoa.objects.create(nome='Inativo')
        tipo = TipoPessoa.objects.create(nome='Membro')
        for index in range(2):
            Pessoa.objects.create(igreja=igreja, nome=f'Pessoa inativa {index}', status_pessoa=inativo, tipo_pessoa=tipo)
        self.login()
        response = self.client.post(self.billing, {'plano_id': plano.pk, 'ciclo_pagamento': 'mensal'})
        self.assertRedirects(response, self.billing, fetch_redirect_response=False)
        assinatura.refresh_from_db()
        self.assertEqual((assinatura.status, assinatura.plano_id), ('gratuita', plano.pk))
        self.assertEqual(Plano.objects.count(), 1)

    def test_contratacao_gratuita_rejeita_ativos_acima_do_limite_configurado(self):
        plano = self.plano(limite_membros=1, liberado_publicamente=True, contratacao_publica_liberada=True)
        assinatura = self.assinatura(plano, status='cancelada')
        ativo = StatusPessoa.objects.create(nome='Ativo')
        tipo = TipoPessoa.objects.create(nome='Membro')
        for index in range(2):
            Pessoa.objects.create(igreja=self.ministerio.igrejas.get(), nome=f'Pessoa ativa {index}', status_pessoa=ativo, tipo_pessoa=tipo)
        self.client.force_login(self.user)
        response = self.client.post(self.billing, {'plano_id': plano.pk, 'ciclo_pagamento': 'mensal'})
        self.assertRedirects(response, self.billing, fetch_redirect_response=False)
        assinatura.refresh_from_db()
        self.assertEqual(assinatura.status, 'cancelada')

    def test_beta_e_trial_com_plano_preservam_modulos_configurados(self):
        plano = self.plano(codigo='crescimento', nome='crescimento', permite_modulo_financeiro=True)
        self.assinatura(plano, status='gratuita', trial_ativo=True, data_inicio_trial=timezone.now())
        self.assertTrue(usuario_pode_usar_modulo(self.user, 'financeiro'))
        LiberacaoPlanoMinisterio.objects.create(ministerio=self.ministerio, plano=plano, ativo=True, pode_visualizar=True, acesso_beta=True)
        self.assertTrue(usuario_pode_usar_modulo(self.user, 'financeiro'))

    def test_fontes_ministeriais_conflitantes_nao_abrem_regularizacao(self):
        Ministerio.objects.create(nome_fantasia='Outro tenant', administrador_principal=self.user, ativo=True)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.billing).status_code, 403)

    def test_ministerio_inativo_continua_aguardando_aprovacao(self):
        self.ministerio.ativo = False
        self.ministerio.save(update_fields=['ativo'])
        self.assertRedirects(self.login(), reverse('contas:aguardando_aprovacao'), fetch_redirect_response=False)
