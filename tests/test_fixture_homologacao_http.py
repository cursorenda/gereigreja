"""P3.15D.6C: diagnóstico HTTP sem cluster preservado ou Stripe."""
from datetime import timedelta
import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from contas.constants import ADMIN_MINISTERIO, MEMBRO_COMUM, user_is_admin
from contas.contexto_atuacao import resolver_contextos_atuacao
from configuracao.models import AssinaturaMinisterio, Igreja, Ministerio, PerfilUsuario
from configuracao.services_assinatura import assinatura_esta_regular, usuario_pode_usar_modulo
from core.stripe_ensaio import catalogo_sintetico


class FixtureHomologacaoHTTPTests(TestCase):
    def setUp(self):
        assert settings.DATABASES['default']['ENGINE'] == 'django.db.backends.sqlite3'
        assert settings.DATABASES['default']['NAME'].startswith('file:memorydb') or settings.DATABASES['default']['NAME'] == ':memory:'
        rede = self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('HTTP externo proibido')))
        self.addCleanup(rede.assert_not_called)
        conexao = self.enterContext(patch('socket.socket.connect', side_effect=AssertionError('Socket externo proibido')))
        self.addCleanup(conexao.assert_not_called)
        self.enterContext(patch('core.stripe_homologacao._contexto_runtime', None))
        self.user = User.objects.create_user(username='fixture-p315d6c', password=None)
        self.user.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        self.ministerio = Ministerio.objects.create(nome_fantasia='P315D a63388b04844 Ministerio Sintetico',
            administrador_principal=self.user, ativo=True)
        PerfilUsuario.objects.create(user=self.user, ministerio=self.ministerio)
        self.igreja = Igreja.objects.get(ministerio=self.ministerio)
        self.igreja.nome_igreja = 'Primeira Igreja Sintetica a63388b04844'
        self.igreja.cidade = 'Sao Paulo'
        self.igreja.estado = 'SP'
        self.igreja.save()
        from configuracao.models import Plano
        self.plano = Plano.objects.create(**catalogo_sintetico('a63388b04844', 'price_ficticio'))
        self.url = reverse('configuracao:gerenciar_assinatura')

    def cliente(self, user=None):
        cliente = Client(SERVER_NAME='127.0.0.1')
        if user is not None:
            cliente.force_login(user)
        return cliente

    def consultar(self, cliente, *, etapa):
        resposta = cliente.get(self.url)
        user = getattr(resposta.wsgi_request, 'user', None)
        autenticado = bool(user is not None and user.is_authenticated)
        self.evidencia = {
            'etapa': etapa, 'url': self.url, 'metodo': 'GET', 'status': resposta.status_code,
            'redirect': resposta.get('Location'),
            'categoria_homologacao': resposta.get('X-GereIgreja-Webhook-Status'),
            'autenticacao_executada': user is not None,
            'autenticado_efetivo': autenticado,
            'admin_efetivo': user_is_admin(user) if autenticado else False,
            'atuacoes_operacionais': len(resolver_contextos_atuacao(user)) if autenticado else None,
            'plano_permite_secretaria': usuario_pode_usar_modulo(user, 'secretaria') if autenticado else False,
            'assinatura_regular': assinatura_esta_regular(
                AssinaturaMinisterio.objects.filter(ministerio=self.ministerio).first(), self.ministerio),
        }
        # Antes da asserção: somente resultado/decisões, sem sessão ou credenciais.
        print(json.dumps(self.evidencia, ensure_ascii=True))
        return resposta

    def test_reproduz_403_da_p315d6b_antes_da_autenticacao(self):
        middleware = ['core.stripe_homologacao.WebhookHomologacaoMiddleware', *settings.MIDDLEWARE]
        with override_settings(MIDDLEWARE=middleware, DEBUG=False, ALLOWED_HOSTS=['127.0.0.1']):
            resposta = self.consultar(self.cliente(self.user), etapa='gate_homologacao_sem_contexto')
        self.assertEqual(resposta.status_code, 403)
        self.assertEqual(resposta.content, b'Homologa\xc3\xa7\xc3\xa3o recusada.')
        self.assertEqual(self.evidencia['categoria_homologacao'], 'recusado')
        self.assertFalse(self.evidencia['autenticacao_executada'])
        self.assertEqual(resolver_contextos_atuacao(self.user), ())
        self.assertFalse(AssinaturaMinisterio.objects.filter(ministerio=self.ministerio).exists())

    def test_admin_sem_assinatura_e_sem_contexto_operacional_acessa_regularizacao(self):
        resposta = self.consultar(self.cliente(self.user), etapa='validacao_local_da_fixture')
        self.assertEqual(resposta.status_code, 200)
        self.assertTrue(self.evidencia['admin_efetivo'])
        self.assertEqual(self.evidencia['atuacoes_operacionais'], 0)
        self.assertFalse(self.evidencia['plano_permite_secretaria'])

    def test_nao_autenticado_e_encaminhado_ao_login(self):
        resposta = self.consultar(self.cliente(), etapa='usuario_anonimo')
        self.assertEqual(resposta.status_code, 302)
        self.assertIn('next=', resposta['Location'])
        self.assertFalse(self.evidencia['autenticado_efetivo'])

    def test_usuario_sem_papel_administrativo_e_recusado(self):
        membro = User.objects.create_user(username='fixture-membro', password=None)
        membro.groups.add(Group.objects.get_or_create(name=MEMBRO_COMUM)[0])
        PerfilUsuario.objects.create(user=membro, ministerio=self.ministerio)
        resposta = self.consultar(self.cliente(membro), etapa='sem_papel_administrativo')
        self.assertEqual(resposta.status_code, 403)
        self.assertFalse(self.evidencia['admin_efetivo'])

    def test_perfil_em_ministerio_diferente_nao_regulariza_outro_tenant(self):
        responsavel = User.objects.create_user(username='fixture-outro-responsavel', password=None)
        outro = Ministerio.objects.create(nome_fantasia='Outro tenant sintetico', administrador_principal=responsavel, ativo=True)
        perfil = self.user.perfil
        perfil.ministerio = outro
        perfil.save(update_fields=['ministerio'])
        resposta = self.consultar(self.cliente(self.user), etapa='tenant_divergente')
        self.assertEqual(resposta.status_code, 403)
        self.assertFalse(AssinaturaMinisterio.objects.exists())

    def test_assinatura_regular_com_atuacao_canonica_acessa_billing(self):
        AssinaturaMinisterio.objects.create(ministerio=self.ministerio, plano=self.plano,
            status='ativa', data_inicio=timezone.now(), data_fim=timezone.now()+timedelta(days=30))
        cliente = self.cliente(self.user)
        cliente.post(reverse('contas:contexto_atuacao'), {'chave':f'admin-ministerio:ministerio:{self.ministerio.pk}'})
        resposta = self.consultar(cliente, etapa='assinatura_regular_com_contexto_canonico')
        self.assertEqual(resposta.status_code, 200)
        self.assertGreater(self.evidencia['atuacoes_operacionais'], 0)

    def test_assinatura_irregular_mantem_regularizacao_sem_atuacao(self):
        AssinaturaMinisterio.objects.create(ministerio=self.ministerio, plano=self.plano,
            status='vencida', data_inicio=timezone.now()-timedelta(days=40), data_fim=timezone.now()-timedelta(days=10))
        resposta = self.consultar(self.cliente(self.user), etapa='assinatura_irregular')
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(self.evidencia['atuacoes_operacionais'], 0)

    def test_contexto_atestado_simulado_isola_gate_da_policy_sem_desativa_lo(self):
        middleware = ['core.stripe_homologacao.WebhookHomologacaoMiddleware', *settings.MIDDLEWARE]
        contexto = SimpleNamespace(validar=Mock())
        with override_settings(MIDDLEWARE=middleware, DEBUG=False, ALLOWED_HOSTS=['127.0.0.1']), patch(
                'core.stripe_homologacao._contexto_runtime', contexto):
            resposta = self.consultar(self.cliente(self.user), etapa='contexto_atestado_exclusivamente_mockado')
        self.assertEqual(resposta.status_code, 200)
        contexto.validar.assert_called_once()
        self.assertEqual(self.evidencia['atuacoes_operacionais'], 0)
