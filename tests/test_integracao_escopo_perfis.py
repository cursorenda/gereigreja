from tests.support.pessoa_usuario import (
    associar_pessoa_usuario_coerente,
    operador_tecnico_pessoa_usuario_para_teste,
)
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from configuracao.models import AssinaturaMinisterio, Igreja, Ministerio, PerfilUsuario, Plano
from contas.constants import (
    ADMIN_MINISTERIO,
    LIDERANCA_FINANCEIRA,
    LIDERANCA_SECRETARIA,
    PASTOR_LOCAL,
    PASTOR_REGIONAL,
    TESOUREIRO,
)
from contas.contexto_atuacao import resolver_contextos_atuacao
from escola_biblica.models import Aluno, AnoLetivo, CadastroAluno, Classe, Frequencia, PeriodoEBD, Turma
from financeiro.models import CategoriaDespesa, ContaBancaria, Despesas, Receitas
from secretaria.models import Membro, StatusPessoa, TipoPessoa


class EscopoPerfisIntegracaoTest(TestCase):
    def setUp(self):
        User = get_user_model()

        self.admin = User.objects.create_user(
            username="admin_integracao_perfis",
            email="admin_perfis@example.com",
            password="senha123",
        )

        self.ministerio = Ministerio.objects.create(
            nome_fantasia="Ministerio Integracao Perfis",
            administrador_principal=self.admin,
            ativo=True,
            cnpj="12345678000177",
        )

        self.sede = Igreja.objects.create(
            nome_igreja="Sede Perfis",
            ministerio=self.ministerio,
            tipo_igreja="sede",
        )
        self.regional = Igreja.objects.create(
            nome_igreja="Regional Perfis",
            ministerio=self.ministerio,
            tipo_igreja="regional",
            igreja_superior=self.sede,
        )
        self.congregacao = Igreja.objects.create(
            nome_igreja="Congregacao Perfis",
            ministerio=self.ministerio,
            tipo_igreja="congregacao",
            igreja_superior=self.regional,
        )
        self.ponto_local = Igreja.objects.create(
            nome_igreja="Ponto Local Perfis",
            ministerio=self.ministerio,
            tipo_igreja="independente",
            igreja_superior=self.congregacao,
        )

        # Contrato mensal sintetico: assinatura regular para a atuacao
        # admin-ministerio, modulo Financeiro para tesoureiro/rotas
        # financeiras e modulo Secretaria para a atuacao pastor-local.
        # Capacidade pela contagem canonica de igrejas deste Ministerio.
        plano = Plano.objects.create(
            nome='ministerio',
            codigo_plano='fixture_integracao_escopo_perfis',
            preco_mensal=Decimal('10.00'),
            preco_anual=Decimal('0.00'),
            ativo=True,
            limite_membros=10,
            limite_igrejas=Igreja.objects.filter(ministerio=self.ministerio).count(),
            permite_modulo_secretaria=True,
            permite_modulo_agenda=False,
            permite_modulo_eventos=False,
            permite_modulo_financeiro=True,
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

        self.grupo_admin, _ = Group.objects.get_or_create(name=ADMIN_MINISTERIO)
        self.grupo_regional, _ = Group.objects.get_or_create(name=PASTOR_REGIONAL)
        self.grupo_local, _ = Group.objects.get_or_create(name=PASTOR_LOCAL)
        self.grupo_tesoureiro, _ = Group.objects.get_or_create(name=TESOUREIRO)
        self.grupo_lider_secretaria, _ = Group.objects.get_or_create(name=LIDERANCA_SECRETARIA)

        self.usuario_ministerial = User.objects.create_user(
            username="usuario_ministerial_perfis",
            email="ministerial_perfis@example.com",
            password="senha123",
        )
        self.usuario_ministerial.groups.add(self.grupo_admin, self.grupo_tesoureiro)
        perfil_ministerial = PerfilUsuario.objects.create(
            user=self.usuario_ministerial,
            ministerio=self.ministerio,
        )
        perfil_ministerial.igrejas_permitidas.set([self.sede])

        self.usuario_regional = User.objects.create_user(
            username="usuario_regional_perfis",
            email="regional_perfis@example.com",
            password="senha123",
        )
        self.usuario_regional.groups.add(self.grupo_regional, self.grupo_tesoureiro)
        perfil_regional = PerfilUsuario.objects.create(
            user=self.usuario_regional,
            ministerio=self.ministerio,
        )
        perfil_regional.igrejas_permitidas.set([self.regional])

        self.usuario_local = User.objects.create_user(
            username="usuario_local_perfis",
            email="local_perfis@example.com",
            password="senha123",
        )
        self.usuario_local.groups.add(self.grupo_local, self.grupo_tesoureiro)
        perfil_local = PerfilUsuario.objects.create(
            user=self.usuario_local,
            ministerio=self.ministerio,
        )
        perfil_local.igrejas_permitidas.set([self.congregacao])

        self.usuario_lider_secretaria = User.objects.create_user(
            username="usuario_lider_secretaria_perfis",
            email="lider_secretaria_perfis@example.com",
            password="senha123",
        )
        self.usuario_lider_secretaria.groups.add(self.grupo_lider_secretaria)
        perfil_lider_secretaria = PerfilUsuario.objects.create(
            user=self.usuario_lider_secretaria,
            ministerio=self.ministerio,
        )
        perfil_lider_secretaria.igrejas_permitidas.set([self.sede])

        self.tipo_membro = TipoPessoa.objects.create(nome="Membro Perfis")
        self.status_ativo = StatusPessoa.objects.create(nome="Ativo Perfis")

        self.membro_sede = Membro.objects.create(
            nome="Membro Sede Perfis",
            igreja=self.sede,
            tipo_pessoa=self.tipo_membro,
            status_pessoa=self.status_ativo,
        )
        self.membro_regional = Membro.objects.create(
            nome="Membro Regional Perfis",
            igreja=self.regional,
            tipo_pessoa=self.tipo_membro,
            status_pessoa=self.status_ativo,
        )
        self.membro_congregacao = Membro.objects.create(
            nome="Membro Congregacao Perfis",
            igreja=self.congregacao,
            tipo_pessoa=self.tipo_membro,
            status_pessoa=self.status_ativo,
        )
        self.membro_ponto_local = Membro.objects.create(
            nome="Membro Ponto Local Perfis",
            igreja=self.ponto_local,
            tipo_pessoa=self.tipo_membro,
            status_pessoa=self.status_ativo,
        )
        from tests.support.pastoral import pastor_explicito_para_teste
        pastor_explicito_para_teste(self.usuario_local, pessoa=self.membro_congregacao)

        self.conta_sede = ContaBancaria.objects.create(
            igreja=self.sede,
            nome_identificacao="Conta Sede Perfis",
            tipo="caixa_fisico",
            saldo_inicial=0,
        )
        self.conta_regional = ContaBancaria.objects.create(
            igreja=self.regional,
            nome_identificacao="Conta Regional Perfis",
            tipo="caixa_fisico",
            saldo_inicial=0,
        )
        self.conta_congregacao = ContaBancaria.objects.create(
            igreja=self.congregacao,
            nome_identificacao="Conta Congregacao Perfis",
            tipo="caixa_fisico",
            saldo_inicial=0,
        )
        self.conta_ponto_local = ContaBancaria.objects.create(
            igreja=self.ponto_local,
            nome_identificacao="Conta Ponto Local Perfis",
            tipo="caixa_fisico",
            saldo_inicial=0,
        )

        self.categoria_despesa = CategoriaDespesa.objects.create(
            ministerio=self.ministerio,
            nome="Operacional Perfis",
        )

        Receitas.objects.create(
            igreja=self.sede,
            categoria="oferta",
            data="2026-04-01",
            valor=Decimal("100.00"),
            membro=self.membro_sede,
            conta_bancaria=self.conta_sede,
            fechado=False,
        )
        self.receita_regional = Receitas.objects.create(
            igreja=self.regional,
            categoria="oferta",
            data="2026-04-02",
            valor=Decimal("200.00"),
            membro=self.membro_regional,
            conta_bancaria=self.conta_regional,
            fechado=False,
        )
        self.receita_congregacao = Receitas.objects.create(
            igreja=self.congregacao,
            categoria="oferta",
            data="2026-04-03",
            valor=Decimal("300.00"),
            membro=self.membro_congregacao,
            conta_bancaria=self.conta_congregacao,
            fechado=False,
        )
        Receitas.objects.create(
            igreja=self.ponto_local,
            categoria="oferta",
            data="2026-04-04",
            valor=Decimal("400.00"),
            membro=self.membro_ponto_local,
            conta_bancaria=self.conta_ponto_local,
            fechado=False,
        )

        self.despesa_regional = Despesas.objects.create(
            igreja=self.regional,
            categoria=self.categoria_despesa,
            data="2026-04-02",
            descricao="Despesa Regional Setup",
            valor=Decimal("50.00"),
            conta_bancaria=self.conta_regional,
            fechado=False,
        )
        self.despesa_congregacao = Despesas.objects.create(
            igreja=self.congregacao,
            categoria=self.categoria_despesa,
            data="2026-04-03",
            descricao="Despesa Congregacao Setup",
            valor=Decimal("60.00"),
            conta_bancaria=self.conta_congregacao,
            fechado=False,
        )

    def _ativar_contexto_tesoureiro_regional(self):
        self._ativar_contexto(self.usuario_regional, tipo='tesoureiro', igreja=self.regional)

    def _ativar_contexto_tesoureiro_local(self):
        self._ativar_contexto(self.usuario_local, tipo='tesoureiro', igreja=self.congregacao)

    def _ativar_lideranca_financeira_global(self):
        self.usuario_ministerial.groups.add(Group.objects.get_or_create(name=LIDERANCA_FINANCEIRA)[0])
        perfil = PerfilUsuario.objects.get(user=self.usuario_ministerial)
        perfil.igrejas_permitidas.set([self.sede, self.regional, self.congregacao, self.ponto_local])
        self._ativar_contexto(self.usuario_ministerial, tipo='tesouraria-ministerial')

    def _ativar_contexto(self, usuario, *, tipo, igreja=None):
        contextos = [
            contexto for contexto in resolver_contextos_atuacao(usuario)
            if contexto.tipo == tipo
            and contexto.ministerio_id == self.ministerio.pk
            and contexto.igreja_id == (igreja.pk if igreja is not None else None)
        ]
        self.assertEqual(len(contextos), 1, f'Atuação {tipo} não elegível no escopo solicitado')
        igreja_ativa_anterior = self.client.session.get('igreja_ativa_id')
        response = self.client.post(
            reverse('contas:contexto_atuacao'), {'chave': contextos[0].chave},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.session['contexto_atuacao'], contextos[0].chave)
        if igreja is not None:
            self.assertEqual(self.client.session['igreja_ativa_id'], igreja.pk)
        else:
            self.assertEqual(self.client.session.get('igreja_ativa_id'), igreja_ativa_anterior)
        self.assertEqual(self.client.session['_auth_user_id'], str(usuario.pk))

    def test_lista_receitas_escopo_ministerial_retorna_apenas_igreja_explicita(self):
        self.client.force_login(self.usuario_ministerial)
        self._ativar_contexto(self.usuario_ministerial, tipo='tesoureiro', igreja=self.sede)

        response = self.client.get(reverse("financeiro:lista_receitas"))

        self.assertEqual(response.status_code, 200)
        receitas_ids_igreja = set(response.context["receitas"].values_list("igreja_id", flat=True))
        self.assertEqual(
            receitas_ids_igreja,
            {self.sede.pk},
        )

    def test_lista_receitas_escopo_regional_retorna_apenas_igreja_explicita(self):
        self.client.force_login(self.usuario_regional)
        self._ativar_contexto_tesoureiro_regional()

        response = self.client.get(reverse("financeiro:lista_receitas"))

        self.assertEqual(response.status_code, 200)
        receitas_ids_igreja = set(response.context["receitas"].values_list("igreja_id", flat=True))
        self.assertEqual(
            receitas_ids_igreja,
            {self.regional.pk},
        )
        self.assertNotIn(self.sede.pk, receitas_ids_igreja)

    def test_lista_receitas_escopo_local_retorna_apenas_igreja_explicita(self):
        self.client.force_login(self.usuario_local)
        self._ativar_contexto_tesoureiro_local()

        response = self.client.get(reverse("financeiro:lista_receitas"))

        self.assertEqual(response.status_code, 200)
        receitas_ids_igreja = set(response.context["receitas"].values_list("igreja_id", flat=True))
        self.assertEqual(receitas_ids_igreja, {self.congregacao.pk})
        self.assertNotIn(self.sede.pk, receitas_ids_igreja)
        self.assertNotIn(self.regional.pk, receitas_ids_igreja)

    def test_lista_contas_bancarias_escopo_regional_retorna_apenas_igreja_explicita(self):
        self.client.force_login(self.usuario_regional)
        self._ativar_contexto_tesoureiro_regional()

        response = self.client.get(reverse("financeiro:lista_contas_bancarias"))

        self.assertEqual(response.status_code, 200)
        contas_ids_igreja = set(response.context["contas_bancarias"].values_list("igreja_id", flat=True))
        self.assertEqual(contas_ids_igreja, {self.regional.pk})
        self.assertNotIn(self.sede.pk, contas_ids_igreja)
        self.assertNotIn(self.congregacao.pk, contas_ids_igreja)
        self.assertNotIn(self.ponto_local.pk, contas_ids_igreja)

    def test_cadastrar_receita_escopo_regional_bloqueia_igreja_subordinada(self):
        self.client.force_login(self.usuario_regional)
        self._ativar_contexto_tesoureiro_regional()

        payload = {
            "igreja": str(self.congregacao.pk),
            "membro": str(self.membro_congregacao.pk),
            "data": "2026-04-10",
            "categoria": "oferta",
            "valor": "123.45",
            "forma_pgto": "PIX",
            "conta_bancaria": str(self.conta_congregacao.pk),
            "observacao": "receita_regional_subordinada",
        }

        response = self.client.post(reverse("financeiro:cadastrar_receita"), data=payload)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Receitas.objects.filter(observacao="receita_regional_subordinada").exists())

    def test_cadastrar_receita_escopo_local_bloqueia_igreja_descendente(self):
        self.client.force_login(self.usuario_local)
        self._ativar_contexto_tesoureiro_local()

        payload = {
            "igreja": str(self.ponto_local.pk),
            "membro": str(self.membro_ponto_local.pk),
            "data": "2026-04-11",
            "categoria": "oferta",
            "valor": "80.00",
            "forma_pgto": "DIN",
            "conta_bancaria": str(self.conta_ponto_local.pk),
            "observacao": "receita_local_descendente",
        }

        response = self.client.post(reverse("financeiro:cadastrar_receita"), data=payload)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Receitas.objects.filter(observacao="receita_local_descendente").exists())

    def test_cadastrar_receita_escopo_local_bloqueia_igreja_ancestral_fora_do_escopo(self):
        self.client.force_login(self.usuario_local)
        self._ativar_contexto_tesoureiro_local()

        payload = {
            "igreja": str(self.regional.pk),
            "membro": str(self.membro_regional.pk),
            "data": "2026-04-12",
            "categoria": "oferta",
            "valor": "90.00",
            "forma_pgto": "PIX",
            "conta_bancaria": str(self.conta_regional.pk),
            "observacao": "receita_local_ancestral_bloqueada",
        }

        response = self.client.post(reverse("financeiro:cadastrar_receita"), data=payload)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            Receitas.objects.filter(
                observacao="receita_local_ancestral_bloqueada",
            ).exists()
        )

    def test_cadastrar_despesa_escopo_regional_bloqueia_igreja_subordinada(self):
        self.client.force_login(self.usuario_regional)
        self._ativar_contexto_tesoureiro_regional()

        payload = {
            "igreja": str(self.congregacao.pk),
            "categoria": str(self.categoria_despesa.pk),
            "data": "2026-04-13",
            "descricao": "Despesa Regional Subordinada",
            "valor": "55.40",
            "conta_bancaria": str(self.conta_congregacao.pk),
            "observacao": "despesa_regional_subordinada",
        }

        response = self.client.post(reverse("financeiro:cadastrar_despesa"), data=payload)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Despesas.objects.filter(observacao="despesa_regional_subordinada").exists())

    def test_cadastrar_despesa_escopo_local_bloqueia_igreja_descendente(self):
        self.client.force_login(self.usuario_local)
        self._ativar_contexto_tesoureiro_local()

        payload = {
            "igreja": str(self.ponto_local.pk),
            "categoria": str(self.categoria_despesa.pk),
            "data": "2026-04-14",
            "descricao": "Despesa Local Descendente",
            "valor": "33.00",
            "conta_bancaria": str(self.conta_ponto_local.pk),
            "observacao": "despesa_local_descendente",
        }

        response = self.client.post(reverse("financeiro:cadastrar_despesa"), data=payload)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Despesas.objects.filter(observacao="despesa_local_descendente").exists())

    def test_cadastrar_despesa_escopo_local_bloqueia_igreja_ancestral_fora_do_escopo(self):
        self.client.force_login(self.usuario_local)
        self._ativar_contexto_tesoureiro_local()

        payload = {
            "igreja": str(self.regional.pk),
            "categoria": str(self.categoria_despesa.pk),
            "data": "2026-04-15",
            "descricao": "Despesa Local Bloqueada",
            "valor": "77.00",
            "conta_bancaria": str(self.conta_regional.pk),
            "observacao": "despesa_local_ancestral_bloqueada",
        }

        response = self.client.post(reverse("financeiro:cadastrar_despesa"), data=payload)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            Despesas.objects.filter(
                observacao="despesa_local_ancestral_bloqueada",
            ).exists()
        )

    # ------------------------------------------------------------------
    # Edição com escopo cruzado
    # ------------------------------------------------------------------

    def test_editar_receita_escopo_local_bloqueia_objeto_de_outra_igreja(self):
        self.client.force_login(self.usuario_local)
        self._ativar_contexto_tesoureiro_local()

        response = self.client.get(
            reverse("financeiro:editar_receita", args=[self.receita_regional.pk])
        )

        self.assertEqual(response.status_code, 404)

    def test_editar_receita_escopo_regional_bloqueia_objeto_subordinado(self):
        self.client.force_login(self.usuario_regional)
        self._ativar_contexto_tesoureiro_regional()

        response = self.client.get(reverse("financeiro:editar_receita", args=[self.receita_congregacao.pk]))

        self.assertEqual(response.status_code, 404)

    def test_editar_despesa_escopo_local_bloqueia_objeto_de_outra_igreja(self):
        self.client.force_login(self.usuario_local)
        self._ativar_contexto_tesoureiro_local()

        response = self.client.get(
            reverse("financeiro:editar_despesa", args=[self.despesa_regional.pk])
        )

        self.assertEqual(response.status_code, 404)

    def test_editar_despesa_escopo_regional_bloqueia_objeto_subordinado(self):
        self.client.force_login(self.usuario_regional)
        self._ativar_contexto_tesoureiro_regional()
        descricao_original = self.despesa_congregacao.descricao

        response = self.client.get(
            reverse("financeiro:editar_despesa", args=[self.despesa_congregacao.pk])
        )

        self.assertEqual(response.status_code, 404)
        self.despesa_congregacao.refresh_from_db()
        self.assertEqual(self.despesa_congregacao.descricao, descricao_original)

    # ------------------------------------------------------------------
    # Exclusão com escopo cruzado
    # ------------------------------------------------------------------

    def test_excluir_receita_escopo_local_bloqueia_objeto_de_outra_igreja(self):
        self.client.force_login(self.usuario_local)
        self._ativar_contexto_tesoureiro_local()

        response = self.client.post(
            reverse("financeiro:excluir_receita", args=[self.receita_regional.pk])
        )

        self.assertEqual(response.status_code, 404)
        self.assertTrue(Receitas.objects.filter(pk=self.receita_regional.pk).exists())

    def test_excluir_receita_escopo_regional_bloqueia_objeto_subordinado(self):
        self.client.force_login(self.usuario_regional)
        self._ativar_contexto_tesoureiro_regional()
        pk = self.receita_congregacao.pk

        response = self.client.post(
            reverse("financeiro:excluir_receita", args=[pk])
        )

        self.assertEqual(response.status_code, 404)
        self.assertTrue(Receitas.objects.filter(pk=pk).exists())

    def test_excluir_despesa_escopo_local_bloqueia_objeto_de_outra_igreja(self):
        self.client.force_login(self.usuario_local)
        self._ativar_contexto_tesoureiro_local()

        response = self.client.post(
            reverse("financeiro:excluir_despesa", args=[self.despesa_regional.pk])
        )

        self.assertEqual(response.status_code, 404)
        self.assertTrue(Despesas.objects.filter(pk=self.despesa_regional.pk).exists())

    # ------------------------------------------------------------------
    # Painéis de liderança - filtro hierárquico
    # ------------------------------------------------------------------

    def test_painel_lideranca_financeiro_global_sede_filtro_regional_mostra_rede_regional(self):
        self.client.force_login(self.usuario_ministerial)
        self._ativar_lideranca_financeira_global()
        session = self.client.session
        session["igreja_ativa_id"] = self.sede.pk
        session.save()

        response = self.client.get(
            reverse("financeiro:painel_lideranca_financeiro"),
            {"igreja_filtro": str(self.regional.pk), "periodo_filtro": "geral"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("Rede: Regional Perfis", response.context["titulo_dashboard"])
        self.assertEqual(response.context["allowed_churches_count"], 3)

    def test_painel_lideranca_financeiro_global_sede_filtro_folha_mostra_apenas_igreja(self):
        self.client.force_login(self.usuario_ministerial)
        self._ativar_lideranca_financeira_global()
        session = self.client.session
        session["igreja_ativa_id"] = self.sede.pk
        session.save()

        response = self.client.get(
            reverse("financeiro:painel_lideranca_financeiro"),
            {"igreja_filtro": str(self.ponto_local.pk), "periodo_filtro": "geral"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("Igreja: Ponto Local Perfis", response.context["titulo_dashboard"])
        self.assertEqual(response.context["allowed_churches_count"], 1)

    def test_painel_lideranca_secretaria_global_sede_filtro_regional_mostra_rede_regional(self):
        self.client.force_login(self.usuario_lider_secretaria)
        session = self.client.session
        session["igreja_ativa_id"] = self.sede.pk
        session.save()
        self._ativar_contexto(self.usuario_lider_secretaria, tipo='secretaria-ministerial')

        response = self.client.get(
            reverse("secretaria:painel_lideranca_secretaria"),
            {"igreja_filtro": str(self.regional.pk)},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("Rede: Regional Perfis", response.context["titulo_dashboard"])
        self.assertEqual(response.context["allowed_churches_count"], 3)

    def test_meu_perfil_exibe_aba_aluno_ebd_com_links_consolidados(self):
        associar_pessoa_usuario_coerente(self.membro_congregacao, self.usuario_local, operador=operador_tecnico_pessoa_usuario_para_teste(using=(self.membro_congregacao)._state.db))

        ano_letivo = AnoLetivo.objects.create(ano=2026, ativo=True)
        PeriodoEBD.objects.create(
            ano_letivo=ano_letivo, numero=2, tipo='trimestre',
            data_inicio=date(2026, 4, 1), data_fim=date(2026, 6, 30),
        )
        classe = Classe.objects.create(
            igreja=self.congregacao,
            nome="Classe Perfil Unificado",
            departamento="ADULTO",
        )
        turma = Turma.objects.create(
            nome="Turma Perfil Unificado",
            igreja=self.congregacao,
            classe=classe,
            ano_letivo=ano_letivo,
        )
        cadastro = CadastroAluno.objects.create(
            igreja=self.congregacao,
            pessoa=self.membro_congregacao,
            nome=self.membro_congregacao.nome,
            data_nascimento=self.membro_congregacao.nascimento,
        )
        matricula = Aluno.objects.create(
            cadastro=cadastro,
            turma=turma,
            nome=self.membro_congregacao.nome,
            data_nascimento=self.membro_congregacao.nascimento,
            ativo=True,
        )
        Frequencia.objects.create(
            aluno=matricula,
            data=date(2026, 4, 12),
            presente=True,
        )

        self.client.force_login(self.usuario_local)

        response = self.client.get(reverse("configuracao:meu_perfil"), {"aba": "ebd-aluno"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Hub do Perfil")
        self.assertContains(response, "Visão do Aluno EBD")
        self.assertContains(
            response,
            reverse("escola_biblica:aluno_detail", args=[matricula.pk]),
        )
        self.assertContains(
            response,
            reverse("escola_biblica:aluno_historico_consolidado", args=[matricula.pk]),
        )
        self.assertContains(response, "Turma Perfil Unificado")
        self.assertEqual(response.context["cadastro_ebd"], cadastro)
        self.assertEqual(response.context["matricula_referencia_ebd"], matricula)

    def test_perfil_usuario_exibe_hub_com_aba_ebd_do_usuario_alvo(self):
        associar_pessoa_usuario_coerente(self.membro_congregacao, self.usuario_local, operador=operador_tecnico_pessoa_usuario_para_teste(using=(self.membro_congregacao)._state.db))

        ano_letivo = AnoLetivo.objects.create(ano=2027, ativo=True)
        classe = Classe.objects.create(
            igreja=self.congregacao,
            nome="Classe Perfil Terceiro",
            departamento="ADULTO",
        )
        turma = Turma.objects.create(
            nome="Turma Perfil Terceiro",
            igreja=self.congregacao,
            classe=classe,
            ano_letivo=ano_letivo,
        )
        cadastro = CadastroAluno.objects.create(
            igreja=self.congregacao,
            pessoa=self.membro_congregacao,
            nome=self.membro_congregacao.nome,
            data_nascimento=self.membro_congregacao.nascimento,
        )
        matricula = Aluno.objects.create(
            cadastro=cadastro,
            turma=turma,
            nome=self.membro_congregacao.nome,
            data_nascimento=self.membro_congregacao.nascimento,
            ativo=True,
        )

        self.client.force_login(self.usuario_ministerial)
        self._ativar_contexto(self.usuario_ministerial, tipo='admin-ministerio')

        response = self.client.get(
            reverse("configuracao:perfil_usuario", args=[self.usuario_local.pk]),
            {"aba": "ebd-aluno"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f"Perfil de {self.usuario_local.username}")
        self.assertContains(response, "Visão do Aluno EBD")
        self.assertContains(
            response,
            reverse("escola_biblica:aluno_detail", args=[matricula.pk]),
        )
        self.assertContains(response, "Turma Perfil Terceiro")
        self.assertEqual(response.context["usuario"], self.usuario_local)
        self.assertEqual(response.context["cadastro_ebd"], cadastro)
        self.assertEqual(response.context["matricula_referencia_ebd"], matricula)

    def test_meu_perfil_exibe_aba_secretaria_com_dados_do_membro_vinculado(self):
        associar_pessoa_usuario_coerente(self.membro_congregacao, self.usuario_local, operador=operador_tecnico_pessoa_usuario_para_teste(using=(self.membro_congregacao)._state.db))
        self.membro_congregacao.telefone = "1111-1111"
        self.membro_congregacao.celular = "99999-1111"
        self.membro_congregacao.email = "membro_congregacao@example.com"
        self.membro_congregacao.save(update_fields=['telefone', 'celular', 'email'])

        self.client.force_login(self.usuario_local)

        response = self.client.get(reverse("configuracao:meu_perfil"), {"aba": "secretaria"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Cadastro da Secretaria")
        self.assertContains(response, self.congregacao.nome_igreja)
        self.assertContains(response, "membro_congregacao@example.com")
        self.assertContains(
            response,
            reverse("secretaria:detalhe_membro", args=[self.membro_congregacao.pk]),
        )
        self.assertEqual(response.context["membro_secretaria_obj"], self.membro_congregacao)

    def test_meu_perfil_resumo_exibe_hierarquia_pessoa_usuario_cadastroebd(self):
        """Testa que o Resumo exibe a hierarquia visual Pessoa → Usuário → Cadastro(s) EBD"""
        associar_pessoa_usuario_coerente(self.membro_congregacao, self.usuario_local, operador=operador_tecnico_pessoa_usuario_para_teste(using=(self.membro_congregacao)._state.db))

        ano_letivo = AnoLetivo.objects.create(ano=2026, ativo=True)
        classe = Classe.objects.create(
            igreja=self.congregacao,
            nome="Classe Hierarquia",
            departamento="ADULTO",
        )
        turma = Turma.objects.create(
            nome="Turma Hierarquia",
            igreja=self.congregacao,
            classe=classe,
            ano_letivo=ano_letivo,
        )
        cadastro = CadastroAluno.objects.create(
            igreja=self.congregacao,
            pessoa=self.membro_congregacao,
            nome=self.membro_congregacao.nome,
            data_nascimento=self.membro_congregacao.nascimento,
        )
        matricula = Aluno.objects.create(
            cadastro=cadastro,
            turma=turma,
            nome=self.membro_congregacao.nome,
            data_nascimento=self.membro_congregacao.nascimento,
            ativo=True,
        )

        self.client.force_login(self.usuario_local)

        response = self.client.get(reverse("configuracao:meu_perfil"))

        self.assertEqual(response.status_code, 200)
        # Valida que está na aba Resumo padrão
        self.assertEqual(response.context["aba_ativa"], "resumo")
        # Valida estrutura hierárquica: Pessoa (Membro)
        self.assertContains(response, "Hierarquia de Vínculo no Sistema")
        self.assertContains(response, "PESSOA")
        self.assertContains(response, self.membro_congregacao.nome)
        # Valida estrutura: Usuário
        self.assertContains(response, "USUÁRIO")
        self.assertContains(response, self.usuario_local.username)
        # Valida estrutura: Cadastro(s) EBD
        self.assertContains(response, "CADASTRO(S) EBD")
        self.assertContains(response, "Total: 1 cadastro(s)")
        self.assertContains(response, "Turma ativa:")
        self.assertContains(response, "Turma Hierarquia")
