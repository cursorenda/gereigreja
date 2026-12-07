from tests.support.pessoa_usuario import (
    associar_pessoa_usuario_coerente,
    operador_tecnico_pessoa_usuario_para_teste,
)
from decimal import Decimal
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from configuracao.models import AssinaturaMinisterio, Igreja, Ministerio, PerfilUsuario, Plano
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
        self.assinatura = self._contratar_ministerio(self.ministerio)
        self.plano = self.assinatura.plano
        self.assertEqual(self.plano.limite_igrejas, 3)
        self.assertEqual(Membro.objects.filter(igreja__ministerio=self.ministerio).count(), 2)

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

    def _contratar_ministerio(self, ministerio, *, plano=None):
        # Contrato exclusivamente sintético; não concede papel ou atuação.
        if plano is None:
            plano = Plano.objects.create(
                nome='ministerio', codigo_plano=f'fixture_integracao_sf_{ministerio.pk}',
                preco_mensal=Decimal('10.00'), preco_anual=Decimal('0.00'), ativo=True,
                limite_igrejas=ministerio.igrejas.count(), limite_membros=2,
                permite_modulo_secretaria=True, permite_modulo_financeiro=True,
                permite_modulo_agenda=False, permite_modulo_eventos=False,
                permite_modulo_escola_biblica=False, permite_modulo_comunicacao=False,
            )
        from configuracao.services_assinatura import erros_capacidade_plano
        self.assertEqual(erros_capacidade_plano(ministerio, plano), [])
        agora = timezone.now()
        return AssinaturaMinisterio.objects.create(
            ministerio=ministerio, plano=plano, status='ativa', ciclo_pagamento='mensal',
            data_inicio=agora - timedelta(days=1), data_fim=agora + timedelta(days=29),
        )

    def _snapshot_dados(self):
        return [list(model.objects.order_by('pk').values()) for model in (
            Membro, ContaBancaria, Receitas, Despesas,
            PerfilUsuario, PerfilUsuario.igrejas_permitidas.through,
            get_user_model().groups.through,
        )]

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
        self.assertContains(response, self.membro_a.nome)
        self.assertNotContains(response, self.membro_b.nome)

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
        self.assertCountEqual(response.context['receitas'].values_list('valor', flat=True),
                              [Decimal('100.00'), Decimal('10.00')])

    def test_financeiro_lista_contas_bancarias_retorna_apenas_igreja_permitida(self):
        self.client.force_login(self.usuario_financeiro)
        self._ativar_contexto(self.usuario_financeiro, 'tesoureiro', self.igreja_a)

        response = self.client.get(reverse("financeiro:lista_contas_bancarias"))

        self.assertEqual(response.status_code, 200)
        contas_ids_igreja = set(response.context["contas_bancarias"].values_list("igreja_id", flat=True))
        self.assertEqual(contas_ids_igreja, {self.igreja_a.pk})
        self.assertCountEqual(
            response.context['contas_bancarias'].values_list('pk', flat=True),
            ContaBancaria.objects.filter(igreja=self.igreja_a).values_list('pk', flat=True),
        )

    def test_financeiro_lista_receitas_ordena_por_valor_asc(self):
        self.client.force_login(self.usuario_financeiro)
        self._ativar_contexto(self.usuario_financeiro, 'tesoureiro', self.igreja_a)

        response = self.client.get(reverse("financeiro:lista_receitas"), {"sort": "valor"})

        self.assertEqual(response.status_code, 200)
        valores = list(response.context["receitas"].values_list("valor", flat=True))
        self.assertEqual(valores, sorted(valores))
        self.assertEqual(valores, [Decimal('10.00'), Decimal('100.00')])

    def test_financeiro_lista_despesas_ordena_por_valor_desc(self):
        self.client.force_login(self.usuario_financeiro)
        self._ativar_contexto(self.usuario_financeiro, 'tesoureiro', self.igreja_a)

        response = self.client.get(reverse("financeiro:lista_despesas"), {"sort": "-valor"})

        self.assertEqual(response.status_code, 200)
        valores = list(response.context["despesas"].values_list("valor", flat=True))
        self.assertEqual(valores, sorted(valores, reverse=True))
        self.assertEqual(valores, [Decimal('80.00'), Decimal('20.00')])

    def test_sem_plano_revoga_contexto_e_bloqueia_leitura_e_exclusao(self):
        self.client.force_login(self.usuario_financeiro)
        self._ativar_contexto(self.usuario_financeiro, 'tesoureiro', self.igreja_a)
        self.assinatura.delete()
        self.plano.delete()
        self.assertFalse(Plano.objects.exists())
        self.assertFalse(AssinaturaMinisterio.objects.exists())
        antes = self._snapshot_dados()
        despesa = Despesas.objects.filter(igreja=self.igreja_a).first()

        leitura = self.client.get(reverse('financeiro:lista_receitas'))
        escrita = self.client.post(reverse('financeiro:excluir_despesa', args=[despesa.pk]))

        self.assertEqual(leitura.status_code, 403)
        self.assertEqual(escrita.status_code, 403)
        self.assertNotIn('receitas', leitura.context or {})
        self.assertNotIn('contexto_atuacao', self.client.session)
        self.assertFalse(resolver_contextos_atuacao(self.usuario_financeiro))
        self.assertEqual(self._snapshot_dados(), antes)

    def test_modulo_financeiro_nao_contratado_revoga_contexto_sem_mutacoes(self):
        self.client.force_login(self.usuario_financeiro)
        self._ativar_contexto(self.usuario_financeiro, 'tesoureiro', self.igreja_a)
        self.plano.permite_modulo_financeiro = False
        self.plano.save(update_fields=['permite_modulo_financeiro'])
        antes = self._snapshot_dados()
        despesa = Despesas.objects.filter(igreja=self.igreja_a).first()

        leitura = self.client.get(reverse('financeiro:lista_receitas'))
        escrita = self.client.post(reverse('financeiro:excluir_despesa', args=[despesa.pk]))

        self.assertEqual(leitura.status_code, 403)
        self.assertEqual(escrita.status_code, 403)
        self.assertNotIn('receitas', leitura.context or {})
        self.assertNotIn('contexto_atuacao', self.client.session)
        self.assertFalse(resolver_contextos_atuacao(self.usuario_financeiro))
        self.assertEqual(self._snapshot_dados(), antes)
        self.assertTrue(self.plano.permite_modulo_secretaria)

    def test_atuacao_secretaria_nao_autoriza_exclusao_mesmo_com_papel_tesoureiro(self):
        self.usuario_financeiro.groups.add(self.grupo_secretario)
        self.client.force_login(self.usuario_financeiro)
        self._ativar_contexto(self.usuario_financeiro, 'secretario-local', self.igreja_a)
        chave = self.client.session['contexto_atuacao']
        self.assertIn('tesoureiro', {ctx.tipo for ctx in resolver_contextos_atuacao(self.usuario_financeiro)})
        antes = self._snapshot_dados()
        despesa = Despesas.objects.filter(igreja=self.igreja_a).first()

        response = self.client.post(reverse('financeiro:excluir_despesa', args=[despesa.pk]))

        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.session['contexto_atuacao'], chave)
        self.assertEqual(self.client.session['igreja_ativa_id'], self.igreja_a.pk)
        self.assertEqual(self._snapshot_dados(), antes)

    def test_outro_ministerio_com_contrato_e_atuacoes_legitimas_nao_acessa_fixture(self):
        user = get_user_model().objects.create_user(username='operador_outro_ministerio_sf')
        ministerio = Ministerio.objects.create(
            nome_fantasia='Outro Ministerio Integracao SF', administrador_principal=user, ativo=True,
        )
        igreja = Igreja.objects.get(ministerio=ministerio)
        perfil = PerfilUsuario.objects.create(user=user, ministerio=ministerio)
        perfil.igrejas_permitidas.add(igreja)
        user.groups.add(self.grupo_secretario, self.grupo_tesoureiro)
        self._contratar_ministerio(ministerio, plano=self.plano)
        self.client.force_login(user)
        self._ativar_contexto(user, 'secretario-local', igreja)
        antes = self._snapshot_dados()

        pessoa = self.client.get(reverse('secretaria:detalhe_membro', args=[self.membro_a.pk]))
        self.assertEqual(pessoa.status_code, 404)
        self.assertNotIn(self.membro_a.nome.encode(), pessoa.content)
        self._ativar_contexto(user, 'tesoureiro', igreja)
        leitura = self.client.get(reverse('financeiro:lista_receitas'))
        self.assertEqual(leitura.status_code, 200)
        self.assertFalse(leitura.context['receitas'].exists())
        despesa = Despesas.objects.filter(igreja=self.igreja_a).first()
        escrita = self.client.post(reverse('financeiro:excluir_despesa', args=[despesa.pk]))

        self.assertEqual(escrita.status_code, 404)
        self.assertEqual(self.client.session['contexto_atuacao'], f'tesoureiro:igreja:{igreja.pk}')
        self.assertEqual(self.client.session['igreja_ativa_id'], igreja.pk)
        self.assertEqual(self._snapshot_dados(), antes)
