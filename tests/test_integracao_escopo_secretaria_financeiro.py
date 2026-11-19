from tests.support.pessoa_usuario import (
    associar_pessoa_usuario_coerente,
    operador_tecnico_pessoa_usuario_para_teste,
)
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from configuracao.models import Igreja, Ministerio, PerfilUsuario
from contas.constants import SECRETARIO_LOCAL, TESOUREIRO
from contas.contexto_atuacao import resolver_contextos_atuacao
from financeiro.models import CategoriaDespesa, ContaBancaria, Despesas, Receitas
from secretaria.models import Membro, StatusPessoa, TipoPessoa


class EscopoSecretariaFinanceiroIntegracaoTest(TestCase):
    def setUp(self):
        User = get_user_model()

        self.admin = User.objects.create_user(
            username="admin_integracao_sf",
            email="admin_sf@example.com",
            password="senha123",
        )

        self.ministerio = Ministerio.objects.create(
            nome_fantasia="Ministerio Integracao SF",
            administrador_principal=self.admin,
            ativo=True,
            cnpj="12345678000188",
        )

        self.igreja_a = Igreja.objects.create(
            nome_igreja="Igreja A SF",
            ministerio=self.ministerio,
            tipo_igreja="sede",
        )
        self.igreja_b = Igreja.objects.create(
            nome_igreja="Igreja B SF",
            ministerio=self.ministerio,
            tipo_igreja="congregacao",
        )

        self.grupo_secretario, _ = Group.objects.get_or_create(name=SECRETARIO_LOCAL)
        self.grupo_tesoureiro, _ = Group.objects.get_or_create(name=TESOUREIRO)

        self.usuario_secretaria = User.objects.create_user(
            username="usuario_secretaria_sf",
            email="secretaria_sf@example.com",
            password="senha123",
        )
        self.usuario_secretaria.groups.add(self.grupo_secretario)

        perfil_secretaria = PerfilUsuario.objects.create(
            user=self.usuario_secretaria,
            ministerio=self.ministerio,
        )
        perfil_secretaria.igrejas_permitidas.set([self.igreja_a])

        self.usuario_financeiro = User.objects.create_user(
            username="usuario_financeiro_sf",
            email="financeiro_sf@example.com",
            password="senha123",
        )
        self.usuario_financeiro.groups.add(self.grupo_tesoureiro)

        perfil_financeiro = PerfilUsuario.objects.create(
            user=self.usuario_financeiro,
            ministerio=self.ministerio,
        )
        perfil_financeiro.igrejas_permitidas.set([self.igreja_a])

        self.tipo_membro = TipoPessoa.objects.create(nome="Membro SF")
        self.status_ativo = StatusPessoa.objects.create(nome="Ativo SF")

        self.membro_a = Membro.objects.create(
            nome="Membro A SF",
            igreja=self.igreja_a,
            tipo_pessoa=self.tipo_membro,
            status_pessoa=self.status_ativo,
        )
        self.membro_b = Membro.objects.create(
            nome="Membro B SF",
            igreja=self.igreja_b,
            tipo_pessoa=self.tipo_membro,
            status_pessoa=self.status_ativo,
        )

        self.conta_a = ContaBancaria.objects.create(
            igreja=self.igreja_a,
            nome_identificacao="Conta A SF",
            tipo="caixa_fisico",
            saldo_inicial=0,
        )
        self.conta_b = ContaBancaria.objects.create(
            igreja=self.igreja_b,
            nome_identificacao="Conta B SF",
            tipo="caixa_fisico",
            saldo_inicial=0,
        )

        Receitas.objects.create(
            igreja=self.igreja_a,
            categoria="oferta",
            data="2026-04-01",
            valor=Decimal("100.00"),
            membro=self.membro_a,
            conta_bancaria=self.conta_a,
            fechado=False,
        )
        Receitas.objects.create(
            igreja=self.igreja_b,
            categoria="oferta",
            data="2026-04-01",
            valor=Decimal("200.00"),
            membro=self.membro_b,
            conta_bancaria=self.conta_b,
            fechado=False,
        )
        Receitas.objects.create(
            igreja=self.igreja_a,
            categoria="dizimo",
            data="2026-04-02",
            valor=Decimal("10.00"),
            membro=self.membro_a,
            conta_bancaria=self.conta_a,
            fechado=False,
        )

        self.categoria_despesa = CategoriaDespesa.objects.create(
            ministerio=self.ministerio,
            nome="Operacional SF",
        )
        Despesas.objects.create(
            igreja=self.igreja_a,
            data="2026-04-01",
            descricao="Conta de Luz SF",
            valor=Decimal("80.00"),
            categoria=self.categoria_despesa,
            conta_bancaria=self.conta_a,
            fechado=False,
        )
        Despesas.objects.create(
            igreja=self.igreja_a,
            data="2026-04-03",
            descricao="Conta de Agua SF",
            valor=Decimal("20.00"),
            categoria=self.categoria_despesa,
            conta_bancaria=self.conta_a,
            fechado=False,
        )

    def _ativar_contexto(self, user, tipo, igreja):
        contextos = [
            contexto for contexto in resolver_contextos_atuacao(user)
            if contexto.tipo == tipo and contexto.igreja_id == igreja.pk
        ]
        self.assertEqual(len(contextos), 1, f'Atuação {tipo} não elegível na igreja {igreja.pk}')
        self.assertEqual(self.client.session['_auth_user_id'], str(user.pk))
        response = self.client.post(reverse('contas:contexto_atuacao'), {'chave': contextos[0].chave})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.session['contexto_atuacao'], contextos[0].chave)
        self.assertEqual(self.client.session['igreja_ativa_id'], igreja.pk)
        self.assertEqual(self.client.session['_auth_user_id'], str(user.pk))

    def test_secretaria_detalhe_membro_permitido_no_escopo(self):
        self.client.force_login(self.usuario_secretaria)
        self._ativar_contexto(self.usuario_secretaria, 'secretario-local', self.igreja_a)

        response = self.client.get(reverse("secretaria:detalhe_membro", args=[self.membro_a.pk]))

        self.assertEqual(response.status_code, 200)

    def test_secretaria_detalhe_membro_fora_escopo_retorna_404(self):
        self.client.force_login(self.usuario_secretaria)
        self._ativar_contexto(self.usuario_secretaria, 'secretario-local', self.igreja_a)

        response = self.client.get(reverse("secretaria:detalhe_membro", args=[self.membro_b.pk]))

        self.assertEqual(response.status_code, 404)

    def test_secretaria_detalhe_membro_exibe_link_para_hub_perfil_quando_usuario_vinculado(self):
        usuario_alvo = get_user_model().objects.create_user(
            username="membro_a_sf_usuario",
            email="membro_a_sf@example.com",
            password="senha123",
        )
        PerfilUsuario.objects.create(
            user=usuario_alvo,
            ministerio=self.ministerio,
        )
        associar_pessoa_usuario_coerente(self.membro_a, usuario_alvo, operador=operador_tecnico_pessoa_usuario_para_teste(using=(self.membro_a)._state.db))

        self.client.force_login(self.usuario_secretaria)
        self._ativar_contexto(self.usuario_secretaria, 'secretario-local', self.igreja_a)

        response = self.client.get(reverse("secretaria:detalhe_membro", args=[self.membro_a.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            reverse("configuracao:perfil_usuario", kwargs={"user_id": usuario_alvo.pk}),
        )

    def test_secretaria_lista_membros_exibe_link_para_hub_perfil_quando_usuario_vinculado(self):
        usuario_alvo = get_user_model().objects.create_user(
            username="membro_lista_sf_usuario",
            email="membro_lista_sf@example.com",
            password="senha123",
        )
        PerfilUsuario.objects.create(
            user=usuario_alvo,
            ministerio=self.ministerio,
        )
        associar_pessoa_usuario_coerente(self.membro_a, usuario_alvo, operador=operador_tecnico_pessoa_usuario_para_teste(using=(self.membro_a)._state.db))

        self.client.force_login(self.usuario_secretaria)
        self._ativar_contexto(self.usuario_secretaria, 'secretario-local', self.igreja_a)

        response = self.client.get(reverse("secretaria:lista_membros"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            reverse("configuracao:perfil_usuario", kwargs={"user_id": usuario_alvo.pk}),
        )

    def test_financeiro_lista_receitas_retorna_apenas_igreja_permitida(self):
        self.client.force_login(self.usuario_financeiro)
        self._ativar_contexto(self.usuario_financeiro, 'tesoureiro', self.igreja_a)

        response = self.client.get(reverse("financeiro:lista_receitas"))

        self.assertEqual(response.status_code, 200)
        receitas_ids_igreja = set(response.context["receitas"].values_list("igreja_id", flat=True))
        self.assertEqual(receitas_ids_igreja, {self.igreja_a.pk})

    def test_financeiro_lista_contas_bancarias_retorna_apenas_igreja_permitida(self):
        self.client.force_login(self.usuario_financeiro)
        self._ativar_contexto(self.usuario_financeiro, 'tesoureiro', self.igreja_a)

        response = self.client.get(reverse("financeiro:lista_contas_bancarias"))

        self.assertEqual(response.status_code, 200)
        contas_ids_igreja = set(response.context["contas_bancarias"].values_list("igreja_id", flat=True))
        self.assertEqual(contas_ids_igreja, {self.igreja_a.pk})

    def test_financeiro_lista_receitas_ordena_por_valor_asc(self):
        self.client.force_login(self.usuario_financeiro)
        self._ativar_contexto(self.usuario_financeiro, 'tesoureiro', self.igreja_a)

        response = self.client.get(reverse("financeiro:lista_receitas"), {"sort": "valor"})

        self.assertEqual(response.status_code, 200)
        valores = list(response.context["receitas"].values_list("valor", flat=True))
        self.assertEqual(valores, sorted(valores))

    def test_financeiro_lista_despesas_ordena_por_valor_desc(self):
        self.client.force_login(self.usuario_financeiro)
        self._ativar_contexto(self.usuario_financeiro, 'tesoureiro', self.igreja_a)

        response = self.client.get(reverse("financeiro:lista_despesas"), {"sort": "-valor"})

        self.assertEqual(response.status_code, 200)
        valores = list(response.context["despesas"].values_list("valor", flat=True))
        self.assertEqual(valores, sorted(valores, reverse=True))
