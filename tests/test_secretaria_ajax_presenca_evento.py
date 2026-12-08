from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from django.contrib.auth import get_user_model

from configuracao.models import AssinaturaMinisterio, Igreja, Ministerio, PerfilUsuario, Plano
from django.contrib.auth.models import Group
from secretaria.models import TipoPessoa, StatusPessoa, Membro, PresencaVisitanteEvento
from eventos.models import Evento


class AjaxRegistrarPresencaEventoTest(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username='tester', password='pw')
        # criar ministerio e igreja
        self.ministerio = Ministerio.objects.create(nome_fantasia='MinTest', administrador_principal=self.user, ativo=True)
        self.igreja = Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Igreja Teste')

        # Contrato mensal sintetico: a rota AJAX exige a capability
        # recepcao_visitantes (modulo Secretaria) e a atuacao pastor-local
        # revalidada tambem depende desse modulo. Nenhuma dependencia do
        # modulo Eventos existe na rota/sincronizacao, por isso nao e contratado.
        # Capacidade pela contagem canonica de igrejas (Sede do sinal + fixture).
        plano = Plano.objects.create(
            nome='ministerio',
            codigo_plano='fixture_secretaria_ajax_presenca',
            preco_mensal=Decimal('10.00'),
            preco_anual=Decimal('0.00'),
            ativo=True,
            limite_membros=10,
            limite_igrejas=Igreja.objects.filter(ministerio=self.ministerio).count(),
            permite_modulo_secretaria=True,
            permite_modulo_agenda=False,
            permite_modulo_eventos=False,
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
        perfil = PerfilUsuario.objects.create(user=self.user, ministerio=self.ministerio)
        perfil.igrejas_permitidas.add(self.igreja)
        self.user.groups.add(Group.objects.get_or_create(name='Pastor Local')[0])

        # tipos e status necessários
        self.tipo_visitante = TipoPessoa.objects.create(nome='Visitante')
        self.status_ativo = StatusPessoa.objects.create(nome='Ativo')

        # criar evento
        self.evento = Evento.objects.create(
            igreja=self.igreja,
            titulo='Culto Teste',
            data_inicio=timezone.now(),
            criado_por=self.user,
        )

        # criar membro (visitante)
        self.membro = Membro.objects.create(
            igreja=self.igreja,
            nome='Fulano de Teste',
            tipo_pessoa=self.tipo_visitante,
            status_pessoa=self.status_ativo,
        )
        self.client.force_login(self.user)
        from tests.support.pastoral import pastor_explicito_para_teste
        pastor_explicito_para_teste(self.user)
        session = self.client.session
        session['igreja_ativa_id'] = self.igreja.pk
        session['contexto_atuacao'] = f'pastor-local:igreja:{self.igreja.pk}'
        session.save()

    def test_ajax_registrar_presenca_evento_creates_presence_and_returns_json(self):
        self.client.force_login(self.user)
        url = reverse('secretaria:ajax_registrar_presenca_evento')
        resp = self.client.post(url, {'evento': self.evento.pk, 'membro': self.membro.pk})
        self.assertEqual(resp.status_code, 200, msg=f'Response content: {resp.content!r}')
        data = resp.json()
        # Response should include presenca and presenca_html
        self.assertIn('presenca', data)
        self.assertIn('presenca_html', data)
        pres = data['presenca']
        self.assertEqual(pres.get('nome'), self.membro.nome)
        # apelido may be empty string
        self.assertIn('apelido', pres)

        # Check DB record
        exists = PresencaVisitanteEvento.objects.filter(membro=self.membro, evento=self.evento).exists()
        self.assertTrue(exists, msg='Presença não foi criada no banco de dados')

    def test_ajax_sem_permissao_nao_persiste_presenca(self):
        sem_permissao = get_user_model().objects.create_user(username='sem-recepcao-ajax', password='pw')
        perfil = PerfilUsuario.objects.create(user=sem_permissao, ministerio=self.ministerio)
        perfil.igrejas_permitidas.add(self.igreja)
        self.client.force_login(sem_permissao)

        url = reverse('secretaria:ajax_registrar_presenca_evento')
        resp = self.client.post(url, {'evento': self.evento.pk, 'membro': self.membro.pk})

        # Negacao legitima (contexto/policy): nunca sucesso e nenhuma presenca criada.
        self.assertIn(resp.status_code, (302, 403))
        self.assertFalse(PresencaVisitanteEvento.objects.filter(membro=self.membro, evento=self.evento).exists())
