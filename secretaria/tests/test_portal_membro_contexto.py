from tests.support.pessoa_usuario import (
    associar_pessoa_usuario_coerente,
    criar_pessoa_com_usuario_coerente,
    operador_tecnico_pessoa_usuario_para_teste,
)
from datetime import timedelta
from decimal import Decimal
import re
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from comunicacao.models import Aviso
from configuracao.models import Igreja, Ministerio, PerfilUsuario
from contas.constants import ADMIN_MINISTERIO, MEMBRO_COMUM, PASTOR_LOCAL
from contas.contexto_atuacao import resolver_contextos_atuacao
from contas.contexto_atuacao_sessao import (
    CONTEXTO_ATUACAO_SESSION_KEY,
    CONTEXTO_MEMBRO_PESSOA_SESSION_KEY,
)
from eventos.models import Evento, ParticipacaoEvento
from financeiro.models import Receitas
from secretaria.models import Membro, StatusPessoa, TipoPessoa


User = get_user_model()


class PortalMembroContextoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin_principal = User.objects.create_user(username='portal-principal')
        cls.ministerio = Ministerio.objects.create(
            nome_fantasia='Ministério Portal',
            administrador_principal=cls.admin_principal,
            ativo=True,
        )
        cls.igreja_a = Igreja.objects.create(
            ministerio=cls.ministerio,
            nome_igreja='Igreja Pessoal A',
        )
        cls.igreja_b = Igreja.objects.create(
            ministerio=cls.ministerio,
            nome_igreja='Igreja Administrativa B',
        )
        cls.tipo_pessoa = TipoPessoa.objects.create(nome='Membro Portal')
        cls.status_pessoa = StatusPessoa.objects.create(nome='Ativo Portal')
        cls.member_group = Group.objects.get_or_create(name=MEMBRO_COMUM)[0]
        cls.pastor_group = Group.objects.get_or_create(name=PASTOR_LOCAL)[0]
        cls.admin_group = Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0]

    def setUp(self):
        self.user = User.objects.create_user(
            username='membro-portal',
            email='portal@example.test',
            password='test-password',
        )
        self.user.groups.add(self.member_group, self.pastor_group, self.admin_group)
        perfil = PerfilUsuario.objects.create(user=self.user, ministerio=self.ministerio)
        perfil.igrejas_permitidas.add(self.igreja_a, self.igreja_b)
        self.pessoa = self.criar_pessoa(
            'Pessoa da Igreja A',
            igreja=self.igreja_a,
            usuario=self.user,
            email=self.user.email,
        )
        self.client.force_login(self.user)
        self.ativar_contexto_membro(igreja_ativa=self.igreja_b)
        from tests.support.pastoral import pastor_explicito_para_teste
        pastor_explicito_para_teste(self.user)

    def criar_pessoa(self, nome, *, igreja, usuario=None, email=None):
        return criar_pessoa_com_usuario_coerente(nome=nome, igreja=igreja, tipo_pessoa=self.tipo_pessoa, status_pessoa=self.status_pessoa, usuario=usuario, email=email, modelo=Membro, operador=operador_tecnico_pessoa_usuario_para_teste(using=(igreja)._state.db))

    def ativar_contexto_membro(self, *, igreja_ativa=None):
        session = self.client.session
        session[CONTEXTO_ATUACAO_SESSION_KEY] = f'membro:ministerio:{self.ministerio.pk}'
        if igreja_ativa is not None:
            session['igreja_ativa_id'] = igreja_ativa.pk
        session.save()

    def test_membro_puro_com_vinculo_direto_acessa_portal(self):
        self.user.groups.remove(self.pastor_group, self.admin_group)

        response = self.client.get(reverse('secretaria:portal_membro'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['membro'].pk, self.pessoa.pk)

    def test_portal_usa_identidade_pessoal_e_filtra_dados_na_igreja_da_pessoa(self):
        aviso_a = Aviso.objects.create(
            ministerio=self.ministerio,
            titulo='Aviso pessoal A',
            conteudo='Conteúdo da Igreja A',
        )
        aviso_a.igrejas_destino.add(self.igreja_a)
        aviso_b = Aviso.objects.create(
            ministerio=self.ministerio,
            titulo='Aviso administrativo B',
            conteudo='Conteúdo da Igreja B',
        )
        aviso_b.igrejas_destino.add(self.igreja_b)
        evento_a = Evento.objects.create(
            igreja=self.igreja_a,
            titulo='Evento pessoal A',
            data_inicio=timezone.now() + timedelta(days=1),
            criado_por=self.admin_principal,
        )
        evento_b = Evento.objects.create(
            igreja=self.igreja_b,
            titulo='Evento administrativo B',
            data_inicio=timezone.now() + timedelta(days=1),
            criado_por=self.admin_principal,
        )
        participacao_a = ParticipacaoEvento.objects.create(
            evento=evento_a,
            membro=self.pessoa,
        )
        participacao_b = ParticipacaoEvento.objects.create(
            evento=evento_b,
            membro=self.pessoa,
        )
        receita_pessoal = Receitas.objects.create(
            igreja=self.igreja_a,
            membro=self.pessoa,
            data=timezone.localdate(),
            valor=Decimal('25.00'),
        )
        receita_alheia = Receitas.objects.create(
            igreja=self.igreja_b,
            membro=self.criar_pessoa('Outra Pessoa', igreja=self.igreja_b),
            data=timezone.localdate(),
            valor=Decimal('90.00'),
        )
        receita_inconsistente = Receitas.objects.create(
            igreja=self.igreja_b,
            membro=self.pessoa,
            data=timezone.localdate(),
            valor=Decimal('35.00'),
        )

        with patch(
            'contas.contexto_atuacao_sessao.resolver_contextos_atuacao',
            wraps=resolver_contextos_atuacao,
        ) as resolver:
            response = self.client.get(reverse('secretaria:portal_membro'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['membro'].pk, self.pessoa.pk)
        self.assertEqual(response.context['igreja_contexto'].pk, self.igreja_a.pk)
        self.assertEqual(
            list(response.context['avisos_recentes']),
            [aviso_a],
        )
        self.assertEqual(
            list(response.context['proximos_eventos']),
            [evento_a],
        )
        self.assertEqual(
            list(response.context['minhas_participacoes']),
            [participacao_a],
        )
        self.assertNotIn(participacao_b, response.context['minhas_participacoes'])
        self.assertEqual(
            list(response.context['contribuicoes']),
            [receita_pessoal],
        )
        self.assertNotIn(receita_alheia, response.context['contribuicoes'])
        self.assertNotIn(receita_inconsistente, response.context['contribuicoes'])
        html = re.sub(r'<!--.*?-->', '', response.content.decode(), flags=re.DOTALL)
        for route in (
            'configuracao:centro_ministerial',
            'configuracao:detalhes_ministerio',
            'secretaria:dashboard',
            'financeiro:painel_financeiro',
            'comunicacao:lista_avisos',
        ):
            self.assertNotIn(f'href="{reverse(route)}"', html)
        self.assertNotIn('Gerenciar Igrejas', html)
        self.assertNotIn('Gerenciar Usuários', html)
        resolver.assert_called_once()
        self.assertNotIn(evento_b, response.context['proximos_eventos'])

    def test_fallback_unico_e_limitado_ao_ministerio_do_contexto(self):
        self.user.email = 'fallback@example.test'
        self.user.save(update_fields=['email'])
        associar_pessoa_usuario_coerente(self.pessoa, None, operador=operador_tecnico_pessoa_usuario_para_teste(using=(self.pessoa)._state.db))
        pessoa_fallback = self.criar_pessoa(
            'Pessoa importada',
            igreja=self.igreja_a,
            email=self.user.email,
        )

        response = self.client.get(reverse('secretaria:portal_membro'))

        self.assertEqual(response.status_code, 200)
        self.assertNotIn('portal_reduzido', response.context)
        self.assertEqual(response.context['membro'].pk, pessoa_fallback.pk)
        self.assertEqual(
            self.client.session[CONTEXTO_MEMBRO_PESSOA_SESSION_KEY],
            {'source': 'fallback', 'pessoa_id': pessoa_fallback.pk},
        )

    def test_fallback_ambiguo_ou_em_outro_ministerio_mostra_portal_reduzido(self):
        self.user.email = 'fallback@example.test'
        self.user.save(update_fields=['email'])
        associar_pessoa_usuario_coerente(self.pessoa, None, operador=operador_tecnico_pessoa_usuario_para_teste(using=(self.pessoa)._state.db))
        self.criar_pessoa('Pessoa importada A', igreja=self.igreja_a, email=self.user.email)
        self.criar_pessoa('Pessoa importada B', igreja=self.igreja_b, email=self.user.email)

        response = self.client.get(reverse('secretaria:portal_membro'))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['portal_reduzido'])
        self.assertNotIn('membro', response.context)

        Membro.objects.filter(email=self.user.email, usuario__isnull=True).delete()
        outro_principal = User.objects.create_user(username='outro-principal')
        outro_ministerio = Ministerio.objects.create(
            nome_fantasia='Outro Ministério',
            administrador_principal=outro_principal,
            ativo=True,
        )
        outra_igreja = Igreja.objects.create(
            ministerio=outro_ministerio,
            nome_igreja='Outra Igreja',
        )
        self.criar_pessoa('Pessoa de outro ministério', igreja=outra_igreja, email=self.user.email)
        response = self.client.get(reverse('secretaria:portal_membro'))
        self.assertTrue(response.context['portal_reduzido'])

    def test_pessoa_vinculada_a_outro_usuario_nao_e_fallback_por_email(self):
        outro_usuario = User.objects.create_user(
            username='outro-usuario-portal',
            email=self.user.email,
        )
        outro_usuario.groups.add(self.member_group)
        perfil = PerfilUsuario.objects.create(user=outro_usuario, ministerio=self.ministerio)
        perfil.igrejas_permitidas.add(self.igreja_a, self.igreja_b)
        self.client.force_login(outro_usuario)
        self.ativar_contexto_membro(igreja_ativa=self.igreja_b)

        response = self.client.get(reverse('secretaria:portal_membro'))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['portal_reduzido'])

    def test_vinculo_direto_prevalece_e_desvinculacao_nao_redireciona_por_email(self):
        response = self.client.get(reverse('secretaria:portal_membro'))
        self.assertEqual(response.context['membro'].pk, self.pessoa.pk)
        self.assertEqual(
            self.client.session[CONTEXTO_MEMBRO_PESSOA_SESSION_KEY],
            {'source': 'linked', 'pessoa_id': self.pessoa.pk},
        )

        associar_pessoa_usuario_coerente(self.pessoa, None, operador=operador_tecnico_pessoa_usuario_para_teste(using=(self.pessoa)._state.db))
        self.user.email = self.pessoa.email
        self.user.save(update_fields=['email'])

        response = self.client.get(reverse('secretaria:portal_membro'))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['portal_reduzido'])
        self.assertNotIn('membro', response.context)

    def test_contexto_membro_neutraliza_acesso_administrativo_direto(self):
        with patch('contas.page_permissions.usuario_pode_usar_modulo', return_value=True):
            self.assertEqual(self.client.get(reverse('secretaria:index')).status_code, 403)
            self.assertEqual(
                self.client.get(reverse('financeiro:painel_financeiro')).status_code,
                403,
            )
        with patch('core.decorators.assinatura_esta_regular', return_value=True):
            self.assertEqual(
                self.client.get(reverse('configuracao:centro_ministerial')).status_code,
                403,
            )
