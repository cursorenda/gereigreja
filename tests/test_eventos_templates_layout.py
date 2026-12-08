from datetime import timedelta
from decimal import Decimal

from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth import get_user_model
from configuracao.models import AssinaturaMinisterio, Igreja, Ministerio, PerfilUsuario, Plano
from secretaria.models import TipoPessoa, StatusPessoa, Membro
from django.utils import timezone
from contas.constants import EQUIPE_EVENTOS
from contas.contexto_atuacao import resolver_contextos_atuacao

class EventoTemplateLayoutTest(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username='layouttester', password='pass')
        owner = User.objects.create_user(username='layout-owner')
        self.ministerio = Ministerio.objects.create(nome_fantasia='Min', administrador_principal=owner, ativo=True)
        self.igreja = Igreja.objects.create(nome_igreja='Igreja X', ministerio=self.ministerio)

        # Contrato mensal sintetico: a atuacao equipe-eventos exige o modulo
        # Eventos contratado no plano efetivo. Capacidade pelo numero canonico
        # de igrejas do Ministerio (Sede do sinal + Igreja X).
        plano = Plano.objects.create(
            nome='ministerio',
            codigo_plano='fixture_eventos_templates_layout',
            preco_mensal=Decimal('10.00'),
            preco_anual=Decimal('0.00'),
            ativo=True,
            limite_membros=10,
            limite_igrejas=Igreja.objects.filter(ministerio=self.ministerio).count(),
            permite_modulo_secretaria=False,
            permite_modulo_agenda=False,
            permite_modulo_eventos=True,
            permite_modulo_financeiro=False,
            permite_modulo_escola_biblica=False,
            permite_modulo_comunicacao=False,
        )
        agora = timezone.now()
        AssinaturaMinisterio.objects.create(
            ministerio=self.ministerio,
            plano=plano,
            status='ativa',
            ciclo_pagamento='mensal',
            data_inicio=agora - timedelta(days=1),
            data_fim=agora + timedelta(days=29),
        )
        self.client = Client()
        self.client.login(username='layouttester', password='pass')

        # Cria perfil do usuário
        perfil = PerfilUsuario.objects.create(user=self.user, ministerio=self.ministerio)
        perfil.igrejas_permitidas.add(self.igreja)

        self.tipo = TipoPessoa.objects.create(nome='Membro')
        self.status = StatusPessoa.objects.create(nome='Ativo')
        self.membro = Membro.objects.create(nome='Fulano', igreja=self.igreja, tipo_pessoa=self.tipo, status_pessoa=self.status)

        # Operador local autorizado para renderizar os formulários de Eventos.
        from django.contrib.auth.models import Group
        grupo, _ = Group.objects.get_or_create(name=EQUIPE_EVENTOS)
        self.user.groups.add(grupo)
        contextos = [ctx for ctx in resolver_contextos_atuacao(self.user)
                     if ctx.tipo == 'equipe-eventos' and ctx.igreja_id == self.igreja.pk]
        self.assertEqual(len(contextos), 1)
        response = self.client.post(reverse('contas:contexto_atuacao'), {'chave': contextos[0].chave})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.session['contexto_atuacao'], contextos[0].chave)

    def test_criar_evento_layout(self):
        url = reverse('eventos:criar_evento')
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode('utf-8')
        # Check the compact row exists: tipo (col-md-3), local (col-md-6), responsavel (col-md-3)
        self.assertIn('col-md-3', content)
        self.assertIn('col-md-6', content)
        self.assertIn('col-md-3', content)
        # Check convidados block present
        self.assertIn('id_convidados', content)

    def test_editar_evento_layout(self):
        # create an event to edit
        from eventos.models import Evento
        start = timezone.now()
        evento = Evento.objects.create(igreja=self.igreja, titulo='E', data_inicio=start, quantidade_dias=1)
        url = reverse('eventos:editar_evento', args=[evento.pk])
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode('utf-8')
        self.assertIn('col-md-3', content)
        self.assertIn('col-md-6', content)
        self.assertIn('Escolher Participantes Convidados', content)
