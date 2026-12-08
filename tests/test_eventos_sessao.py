from datetime import timedelta
from decimal import Decimal

from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone

from configuracao.models import AssinaturaMinisterio, Igreja, Ministerio, PerfilUsuario, Plano
from secretaria.models import TipoPessoa, StatusPessoa, Membro
from django.contrib.auth import get_user_model

from eventos.models import Evento, EventoSessao, ParticipacaoEvento


class EventoSessaoPresenceTest(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username='tester', password='pass')
        # Create a Ministerio required by Igreja (ministerio is non-nullable)
        # Ministerio expects 'nome_fantasia' and a required administrador_principal
        self.ministerio = Ministerio.objects.create(nome_fantasia='Ministerio Teste', administrador_principal=self.user, ativo=True)
        self.igreja = Igreja.objects.create(nome_igreja='Igreja Teste', ministerio=self.ministerio)

        # Contrato mensal sintetico: a atuacao pastor-local exige o modulo
        # Secretaria e a presenca exige o modulo Eventos no plano efetivo.
        # Capacidade pelo numero canonico de igrejas (Sede do sinal + fixture).
        plano = Plano.objects.create(
            nome='ministerio',
            codigo_plano='fixture_eventos_sessao',
            preco_mensal=Decimal('10.00'),
            preco_anual=Decimal('0.00'),
            ativo=True,
            limite_membros=10,
            limite_igrejas=Igreja.objects.filter(ministerio=self.ministerio).count(),
            permite_modulo_secretaria=True,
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

        # Cria perfil do usuário
        perfil = PerfilUsuario.objects.create(user=self.user, ministerio=self.ministerio)
        perfil.igrejas_permitidas.add(self.igreja)

        # Tipo e status necessários
        self.tipo_membro = TipoPessoa.objects.create(nome='Membro')
        self.status_ativo = StatusPessoa.objects.create(nome='Ativo')

        # Create a member
        self.membro = Membro.objects.create(nome='Fulano', igreja=self.igreja, tipo_pessoa=self.tipo_membro, status_pessoa=self.status_ativo)

        # O cenário de presença exige um papel canônico de Eventos.
        from django.contrib.auth.models import Group
        grupo, _ = Group.objects.get_or_create(name='Pastor Local')
        self.user.groups.add(grupo)
        from tests.support.pastoral import pastor_explicito_para_teste
        pastor_explicito_para_teste(self.user)

        self.client = Client()
        self.client.login(username='tester', password='pass')
        session = self.client.session
        session['igreja_ativa_id'] = self.igreja.pk
        session['contexto_atuacao'] = f'pastor-local:igreja:{self.igreja.pk}'
        session.save()

    def test_evento_with_three_days_creates_sessions_and_marks_presence_per_session(self):
        start = timezone.now().replace(hour=10, minute=0, second=0, microsecond=0)
        evento = Evento.objects.create(
            igreja=self.igreja,
            titulo='Retiro Teste',
            data_inicio=start,
            quantidade_dias=3,
        )

        # Post-save signal should create 3 sessions
        sessoes = list(EventoSessao.objects.filter(evento=evento).order_by('numero'))
        self.assertEqual(len(sessoes), 3)

        # Access marcar_presenca (GET) -> should return first session by default
        url = reverse('eventos:marcar_presenca', args=[evento.pk])
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertIn('sessoes', resp.context)
        sessao_default = resp.context['sessao']
        self.assertEqual(sessao_default.numero, 1)

        # Now POST marking the member present for session 2
        sessao2 = sessoes[1]
        # First, GET partecipacoes for session2 to trigger creation
        resp2 = self.client.get(f"{url}?sessao={sessao2.pk}")
        self.assertEqual(resp2.status_code, 200)

        # Find the participacao created
        pe_qs = ParticipacaoEvento.objects.filter(evento=evento, sessao=sessao2, membro=self.membro)
        self.assertTrue(pe_qs.exists(), 'Participacao should have been created for session 2')
        pe = pe_qs.first()

        post_data = {
            'sessao': str(sessao2.pk),
            'presentes': [str(pe.pk)],
        }
        resp_post = self.client.post(url, post_data, follow=True)
        self.assertEqual(resp_post.status_code, 200)

        pe.refresh_from_db()
        self.assertEqual(pe.status, 'PRESENTE')
        self.assertEqual(pe.sessao, sessao2)

    def test_mark_presence_accepts_presentes_json_payload(self):
        start = timezone.now().replace(hour=10, minute=0, second=0, microsecond=0)
        evento = Evento.objects.create(
            igreja=self.igreja,
            titulo='Retiro JSON',
            data_inicio=start,
            quantidade_dias=2,
        )

        sessoes = list(EventoSessao.objects.filter(evento=evento).order_by('numero'))
        sessao1 = sessoes[0]

        url = reverse('eventos:marcar_presenca', args=[evento.pk])
        self.client.get(f"{url}?sessao={sessao1.pk}")
        pe = ParticipacaoEvento.objects.get(evento=evento, sessao=sessao1, membro=self.membro)

        post_data = {
            'sessao': str(sessao1.pk),
            'presentes_json': f'[{pe.pk}]',
        }
        resp_post = self.client.post(url, post_data, follow=True)
        self.assertEqual(resp_post.status_code, 200)

        pe.refresh_from_db()
        self.assertEqual(pe.status, 'PRESENTE')
