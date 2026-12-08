from tests.support.pessoa_usuario import (
    criar_pessoa_com_usuario_coerente,
    operador_tecnico_pessoa_usuario_para_teste,
)
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.http import HttpResponse
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from configuracao.models import AssinaturaMinisterio, Igreja, Ministerio, PerfilUsuario, Plano
from contas.constants import EQUIPE_EVENTOS, SECRETARIO_LOCAL
from contas.contexto_atuacao import resolver_contextos_atuacao
from core.middleware import ActiveChurchMiddleware
from eventos.models import Evento
from secretaria.models import Membro, StatusPessoa, TipoPessoa


class EscopoMiddlewareIntegracaoTest(TestCase):
    def setUp(self):
        User = get_user_model()

        self.admin = User.objects.create_user(
            username="admin_ministerio_teste",
            email="admin_teste@example.com",
            password="senha123",
        )

        self.ministerio = Ministerio.objects.create(
            nome_fantasia="Ministerio Integracao",
            administrador_principal=self.admin,
            ativo=True,
            cnpj="12345678000199",
        )

        self.igreja_a = Igreja.objects.create(
            nome_igreja="Igreja A",
            ministerio=self.ministerio,
            tipo_igreja="sede",
        )
        self.igreja_b = Igreja.objects.create(
            nome_igreja="Igreja B",
            ministerio=self.ministerio,
            tipo_igreja="congregacao",
        )

        # Contrato mensal sintetico: somente o modulo Eventos, exigido pela
        # policy das rotas de eventos. Capacidade pela contagem canonica de
        # igrejas deste Ministerio (Sede do sinal + Igreja A + Igreja B).
        plano = Plano.objects.create(
            nome='ministerio',
            codigo_plano='fixture_integracao_escopo_middleware',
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

        self.grupo_secretario, _ = Group.objects.get_or_create(name=SECRETARIO_LOCAL)
        self.grupo_equipe_eventos, _ = Group.objects.get_or_create(name=EQUIPE_EVENTOS)

        self.usuario_escopo_a = User.objects.create_user(
            username="usuario_escopo_a",
            email="escopo_a@example.com",
            password="senha123",
        )
        self.usuario_escopo_a.groups.add(self.grupo_secretario, self.grupo_equipe_eventos)

        self.perfil_escopo_a = PerfilUsuario.objects.create(
            user=self.usuario_escopo_a,
            ministerio=self.ministerio,
        )
        self.perfil_escopo_a.igrejas_permitidas.set([self.igreja_a])

        self.tipo_membro = TipoPessoa.objects.create(nome="Membro")
        self.tipo_visitante = TipoPessoa.objects.create(nome="Visitante")
        self.status_ativo = StatusPessoa.objects.create(nome="Ativo")

        self.membro_a = Membro.objects.create(
            nome="Membro Igreja A",
            igreja=self.igreja_a,
            tipo_pessoa=self.tipo_membro,
            status_pessoa=self.status_ativo,
        )
        self.membro_b = Membro.objects.create(
            nome="Membro Igreja B",
            igreja=self.igreja_b,
            tipo_pessoa=self.tipo_membro,
            status_pessoa=self.status_ativo,
        )

        self.usuario_responsavel_a = User.objects.create_user(
            username="responsavel_a",
            email="responsavel_a@example.com",
            password="senha123",
        )
        PerfilUsuario.objects.create(
            user=self.usuario_responsavel_a,
            ministerio=self.ministerio,
        )
        criar_pessoa_com_usuario_coerente(nome="Responsavel Igreja A", igreja=self.igreja_a, tipo_pessoa=self.tipo_membro, status_pessoa=self.status_ativo, usuario=self.usuario_responsavel_a, modelo=Membro, operador=operador_tecnico_pessoa_usuario_para_teste(using=(self.igreja_a)._state.db))

        agora = timezone.now()
        self.evento_a = Evento.objects.create(
            igreja=self.igreja_a,
            titulo="Evento Igreja A",
            tipo="culto",
            data_inicio=agora,
            criado_por=self.usuario_escopo_a,
        )
        self.evento_b = Evento.objects.create(
            igreja=self.igreja_b,
            titulo="Evento Igreja B",
            tipo="culto",
            data_inicio=agora,
            criado_por=self.usuario_escopo_a,
        )

        self.client.force_login(self.usuario_escopo_a)

    def _ativar_contexto_equipe_eventos(self):
        contextos = [
            contexto for contexto in resolver_contextos_atuacao(self.usuario_escopo_a)
            if contexto.tipo == 'equipe-eventos'
            and contexto.ministerio_id == self.ministerio.pk
            and contexto.igreja_id == self.igreja_a.pk
        ]
        self.assertEqual(len(contextos), 1, 'Atuação equipe-eventos não elegível na Igreja A')
        response = self.client.post(reverse('contas:contexto_atuacao'), {'chave': contextos[0].chave})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.session['contexto_atuacao'], contextos[0].chave)

    def test_middleware_define_igreja_ativa_automaticamente_quando_ha_uma_permitida(self):
        request = RequestFactory().get('/')
        request.user = get_user_model().objects.get(pk=self.usuario_escopo_a.pk)
        request.session = self.client.session
        request.session.pop('igreja_ativa_id', None)
        self.assertNotIn('contexto_atuacao', request.session)
        recebidos = []
        resposta_terminal = HttpResponse('ok')

        def proxima_camada(recebido):
            recebidos.append(recebido)
            self.assertEqual(recebido.igreja_ativa, self.igreja_a)
            self.assertEqual(recebido.session['igreja_ativa_id'], self.igreja_a.pk)
            self.assertNotIn('contexto_atuacao', recebido.session)
            return resposta_terminal

        response = ActiveChurchMiddleware(proxima_camada)(request)

        self.assertEqual(recebidos, [request])
        self.assertIs(response, resposta_terminal)
        self.assertEqual(request.igreja_ativa, self.igreja_a)
        self.assertEqual(request.session['igreja_ativa_id'], self.igreja_a.pk)
        self.assertNotIn('contexto_atuacao', request.session)

    def test_autocomplete_convidados_retorna_apenas_escopo_permitido(self):
        self._ativar_contexto_equipe_eventos()
        response = self.client.get(
            reverse("eventos:autocomplete_convidados"),
            {"filtro": "todos"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        nomes = {p["nome"] for p in payload.get("pessoas", [])}
        self.assertIn("Membro Igreja A", nomes)
        self.assertNotIn("Membro Igreja B", nomes)

    def test_autocomplete_convidados_bloqueia_igreja_fora_do_escopo(self):
        self._ativar_contexto_equipe_eventos()
        response = self.client.get(
            reverse("eventos:autocomplete_convidados"),
            {"filtro": "todos", "igreja": self.igreja_b.pk},
        )

        self.assertEqual(response.status_code, 403)
        self.assertNotIn(b"Membro Igreja B", response.content)

    def test_autocomplete_responsaveis_retorna_usuarios_da_igreja_permitida(self):
        self._ativar_contexto_equipe_eventos()
        response = self.client.get(
            reverse("eventos:autocomplete_responsaveis"),
            {"igreja_id": self.igreja_a.pk},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        ids = {item["id"] for item in payload.get("responsaveis", [])}
        self.assertIn(self.usuario_responsavel_a.pk, ids)

    def test_autocomplete_responsaveis_bloqueia_igreja_fora_do_escopo(self):
        self._ativar_contexto_equipe_eventos()
        response = self.client.get(
            reverse("eventos:autocomplete_responsaveis"),
            {"igreja_id": self.igreja_b.pk},
        )

        # Contrato legado do endpoint: igreja fora do escopo retorna lista
        # vazia com erro (sem dados da Igreja B), nao 403.
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload.get("responsaveis"), [])
        self.assertIn("error", payload)
        self.assertNotIn(self.usuario_responsavel_a.pk, [item.get("id") for item in payload.get("responsaveis", [])])
        self.assertNotIn(b"Membro Igreja B", response.content)

    def test_detalhe_evento_bloqueia_objeto_de_igreja_fora_do_escopo(self):
        self._ativar_contexto_equipe_eventos()
        response = self.client.get(reverse("eventos:detalhe_evento", args=[self.evento_b.pk]))
        self.assertEqual(response.status_code, 404)

    def test_exportar_participantes_bloqueia_evento_fora_do_escopo(self):
        self._ativar_contexto_equipe_eventos()
        response = self.client.get(reverse("eventos:exportar_participantes_excel", args=[self.evento_b.pk]))
        self.assertEqual(response.status_code, 404)

    def test_exportar_participantes_permitido_no_escopo(self):
        self._ativar_contexto_equipe_eventos()
        response = self.client.get(reverse("eventos:exportar_participantes_excel", args=[self.evento_a.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    def test_autocomplete_responsaveis_igreja_id_invalido_retorna_400(self):
        self._ativar_contexto_equipe_eventos()
        response = self.client.get(
            reverse("eventos:autocomplete_responsaveis"),
            {"igreja_id": "abc"},
        )

        self.assertEqual(response.status_code, 400)
        payload = response.json()
        self.assertEqual(payload.get("responsaveis"), [])
        self.assertIn("error", payload)
        self.assertNotIn(b"Responsavel Igreja A", response.content)

    def test_autocomplete_responsaveis_sem_igreja_id_retorna_lista_vazia(self):
        self._ativar_contexto_equipe_eventos()
        response = self.client.get(reverse("eventos:autocomplete_responsaveis"))

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload.get("responsaveis"), [])
        self.assertEqual(payload.get("error"), "Parâmetro obrigatório ausente")

    def test_autocomplete_responsaveis_igreja_inexistente_retorna_lista_vazia(self):
        self._ativar_contexto_equipe_eventos()
        response = self.client.get(
            reverse("eventos:autocomplete_responsaveis"),
            {"igreja_id": 999999},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload.get("responsaveis"), [])
        self.assertEqual(payload.get("error"), "Recurso não encontrado")

    def test_autocomplete_responsaveis_outro_ministerio_retorna_lista_vazia(self):
        self._ativar_contexto_equipe_eventos()
        outro_ministerio = Ministerio.objects.create(
            nome_fantasia="Outro Ministerio Autocomplete",
            administrador_principal=self.admin,
            ativo=True,
        )
        outra_igreja = Igreja.objects.create(
            ministerio=outro_ministerio,
            nome_igreja="Igreja Outro Ministerio Autocomplete",
            tipo_igreja="sede",
        )
        response = self.client.get(
            reverse("eventos:autocomplete_responsaveis"),
            {"igreja_id": outra_igreja.pk},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload.get("responsaveis"), [])
        self.assertEqual(payload.get("error"), "Recurso não encontrado")

    def test_autocomplete_responsaveis_sem_autorizacao_e_negado(self):
        self.client.force_login(self.usuario_responsavel_a)
        response = self.client.get(
            reverse("eventos:autocomplete_responsaveis"),
            {"igreja_id": self.igreja_a.pk},
        )

        # Negacao legitima (contexto/policy): nunca sucesso e nenhum dado retornado.
        self.assertIn(response.status_code, (302, 403))
        self.assertNotIn(b"Responsavel Igreja A", response.content)

    def test_autocomplete_responsaveis_sem_contexto_e_negado(self):
        response = self.client.get(
            reverse("eventos:autocomplete_responsaveis"),
            {"igreja_id": self.igreja_a.pk},
        )

        self.assertEqual(response.status_code, 403)
        self.assertNotIn(b"Responsavel Igreja A", response.content)
