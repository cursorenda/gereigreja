from unittest.mock import patch
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection
from django.test import Client, RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from configuracao.models import AssinaturaMinisterio, Igreja, Ministerio, PerfilUsuario, Plano
from secretaria.models import AcompanhamentoVisita, GrupoCasa, Membro, StatusPessoa, TipoPessoa
from secretaria.services_pessoa_usuario import associar_usuario_a_pessoa

from contas.constants import ADMIN_MINISTERIO, PASTOR_LOCAL, TESOUREIRO
from contas.contexto_atuacao import resolver_contextos_atuacao
from contas.contexto_atuacao_enforcement import AcessoComContexto, avaliar_acesso_com_contexto
from contas.contexto_atuacao_sessao import CONTEXTO_ATUACAO_SESSION_KEY


class ContextoAtuacaoEnforcementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user_model = get_user_model()
        principal = user_model.objects.create_user(username='principal-enforcement')
        cls.user = user_model.objects.create_user(username='usuario-enforcement')
        cls.ministerio = Ministerio.objects.create(
            nome_fantasia='Ministério Enforcement', administrador_principal=principal, ativo=True,
        )
        # Estes testes isolam autorização/escopo; não simulam falta de plano.
        # Zero é ilimitado no catálogo sintético e não substitui os testes de teto.
        cls.plano = Plano.objects.create(
            codigo_plano='fixture_enforcement', nome='fixture_enforcement',
            preco_mensal=10, preco_anual=100, ativo=True,
            limite_membros=0, limite_igrejas=0,
            permite_modulo_secretaria=True, permite_modulo_financeiro=True,
            permite_modulo_agenda=False, permite_modulo_eventos=False,
            permite_modulo_escola_biblica=False, permite_modulo_comunicacao=False,
            permite_suporte_tickets=False, suporte_prioritario=False,
            is_visible=False, liberado_publicamente=False, contratacao_publica_liberada=False,
        )
        cls.assinatura = AssinaturaMinisterio.objects.create(
            ministerio=cls.ministerio, plano=cls.plano,
            status='ativa', data_inicio=timezone.now(),
        )
        cls.igreja_a = Igreja.objects.create(ministerio=cls.ministerio, nome_igreja='Igreja A')
        cls.igreja_b = Igreja.objects.create(ministerio=cls.ministerio, nome_igreja='Igreja B')
        cls.perfil = PerfilUsuario.objects.create(user=cls.user, ministerio=cls.ministerio)
        cls.perfil.igrejas_permitidas.add(cls.igreja_a, cls.igreja_b)
        cls.pastor = Group.objects.get_or_create(name=PASTOR_LOCAL)[0]
        cls.tesoureiro = Group.objects.get_or_create(name=TESOUREIRO)[0]
        cls.user.groups.add(cls.pastor, cls.tesoureiro)
        from tests.support.pastoral import pastor_explicito_para_teste
        pastor_explicito_para_teste(cls.user)

    def setUp(self):
        self.client.force_login(self.user)
        self.seletor = reverse('contas:contexto_atuacao')
        self.secretaria = reverse('secretaria:dashboard')
        self.financeiro = reverse('financeiro:painel_financeiro')
        self.chave_pastor = f'pastor-local:igreja:{self.igreja_a.pk}'
        self.chave_tesoureiro = f'tesoureiro:igreja:{self.igreja_a.pk}'
        self.troca_igreja = reverse('configuracao:set_active_church')

    def ativar(self, chave):
        resposta = self.client.post(self.seletor, {'chave': chave})
        self.assertEqual(resposta.status_code, 302)
        self.assertEqual(self.client.session[CONTEXTO_ATUACAO_SESSION_KEY], chave)

    def test_acesso_direto_reconcilia_renovacao_paga_sem_visitar_gestao(self):
        from configuracao.models import AlteracaoAssinaturaPaga, HistoricoAssinatura
        from configuracao.services_alteracoes_pagas import registrar_confirmacao_paga
        self.ministerio.stripe_customer_id = 'cus_enforcement_renovacao'
        self.ministerio.save(update_fields=['stripe_customer_id'])
        inicio = timezone.now().replace(microsecond=0) + timedelta(days=1)
        self.assinatura.id_transacao_gateway = 'sub_enforcement_renovacao'
        self.assinatura.ciclo_pagamento = 'mensal'
        self.assinatura.data_fim = inicio
        self.assinatura.save(update_fields=['id_transacao_gateway', 'data_fim', 'ciclo_pagamento'])
        self.ativar(self.chave_pastor)
        grupos = list(self.user.groups.order_by('pk').values_list('pk', flat=True))
        with patch('configuracao.services_alteracoes_pagas.timezone.now', return_value=inicio - timedelta(hours=1)):
            alteracao = registrar_confirmacao_paga(ministerio_id=self.ministerio.pk,
                plano_id=self.plano.pk, invoice_id='in_enforcement_renovacao',
                subscription_id='sub_enforcement_renovacao', customer_id='cus_enforcement_renovacao',
                valor_minor=1000, moeda='brl', ciclo='mensal', periodo_inicio=inicio,
                periodo_fim=inicio + timedelta(days=31))
        self.assertEqual(alteracao.estado_ativacao, 'pendente')
        with patch('requests.sessions.Session.request', side_effect=AssertionError('HTTP externo proibido')) as http, patch(
                'configuracao.services_alteracoes_pagas.timezone.now', return_value=inicio + timedelta(days=3)):
            resposta = self.client.get(self.secretaria)
            self.assertEqual(resposta.status_code, 200)
            self.assertEqual(self.client.get(self.secretaria).status_code, 200)
            http.assert_not_called()
        alteracao.refresh_from_db()
        self.assinatura.refresh_from_db()
        self.assertEqual(alteracao.estado_ativacao, 'ativada')
        self.assertEqual(self.assinatura.data_fim, alteracao.periodo_fim)
        self.assertEqual(AlteracaoAssinaturaPaga.objects.filter(ministerio=self.ministerio).count(), 1)
        self.assertEqual(HistoricoAssinatura.objects.filter(stripe_invoice_id='in_enforcement_renovacao').count(), 1)
        self.assertEqual(list(self.user.groups.order_by('pk').values_list('pk', flat=True)), grupos)
        self.assertFalse(self.plano.permite_modulo_agenda)

    def test_fixture_comercial_regular_sem_fabricar_atuacao(self):
        from configuracao.services_assinatura import assinatura_esta_regular, obter_plano_efetivo_ministerio
        from configuracao.models import AssinaturaMinisterio
        assinatura = AssinaturaMinisterio.objects.filter(ministerio=self.ministerio).first()
        self.assertIsNotNone(assinatura)
        self.assertTrue(assinatura_esta_regular(assinatura, self.ministerio))
        plano = obter_plano_efetivo_ministerio(self.ministerio)
        self.assertTrue(plano.permite_modulo_secretaria)
        self.assertTrue(plano.permite_modulo_financeiro)
        self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)
        self.assertFalse(self.user.is_superuser)
        self.assertEqual(set(self.user.groups.values_list('name', flat=True)), {PASTOR_LOCAL, TESOUREIRO})
        self.assertIn(self.chave_pastor, {c.chave for c in resolver_contextos_atuacao(self.user)})
        self.assertIn(self.chave_tesoureiro, {c.chave for c in resolver_contextos_atuacao(self.user)})

    def test_sem_plano_efetivo_nao_fabrica_atuacao_mesmo_com_grupos(self):
        from configuracao.services_assinatura import obter_plano_efetivo_ministerio, usuario_pode_usar_modulo
        self.assinatura.delete()
        self.assertIsNone(obter_plano_efetivo_ministerio(self.ministerio))
        self.assertFalse(usuario_pode_usar_modulo(self.user, 'secretaria'))
        self.assertFalse(usuario_pode_usar_modulo(self.user, 'financeiro'))
        self.assertEqual(resolver_contextos_atuacao(self.user), ())
        self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)

    def test_secretaria_comum_preserva_limite_de_igreja_com_admin_acumulado(self):
        self.user.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        tipo = TipoPessoa.objects.create(nome='Tipo Secretaria Comum')
        status, _ = StatusPessoa.objects.get_or_create(nome='Ativo')
        grupo_a = GrupoCasa.objects.create(igreja=self.igreja_a, nome='Grupo local A')
        grupo_b = GrupoCasa.objects.create(igreja=self.igreja_b, nome='Grupo local B')
        pessoa_a, pessoa_b = [
            Membro.objects.create(
                nome=f'Participante exclusivo {igreja.pk}', igreja=igreja,
                grupo_casa=grupo_a, tipo_pessoa=tipo, status_pessoa=status,
            )
            for igreja in (self.igreja_a, self.igreja_b)
        ]
        for pessoa in (pessoa_a, pessoa_b):
            associar_usuario_a_pessoa(
                pessoa, get_user_model().objects.create_user(username=f'participante-{pessoa.igreja_id}'),
                self.user, 'Fixture de associação controlada',
            )
        acompanhamento_a, acompanhamento_b = [
            AcompanhamentoVisita.objects.create(membro=pessoa, responsavel=self.user)
            for pessoa in (pessoa_a, pessoa_b)
        ]
        lote = reverse('secretaria:bulk_edit_pessoas')
        desvincular = reverse('secretaria:desvincular_usuario_membro')
        self.assertEqual(self.client.post(lote, {'pessoa_ids': [pessoa_a.pk]}).status_code, 403)
        self.assertEqual(self.client.post(desvincular, {'membro_id': pessoa_a.pk}).status_code, 403)
        self.ativar(self.chave_pastor)

        with patch(
            'contas.contexto_atuacao_sessao.resolver_contextos_atuacao',
            wraps=resolver_contextos_atuacao,
        ) as resolver:
            resposta = self.client.get(reverse('secretaria:detalhe_grupo_casa', args=[grupo_a.pk]))
        resolver.assert_called_once()
        self.assertContains(resposta, pessoa_a.nome)
        self.assertNotContains(resposta, pessoa_b.nome)
        self.assertEqual(self.client.get(reverse('secretaria:detalhe_grupo_casa', args=[grupo_b.pk])).status_code, 404)

        self.assertEqual(self.client.post(lote, {
            'pessoa_ids': [pessoa_a.pk, pessoa_b.pk], 'cidade': 'Edição em lote',
        }).status_code, 404)
        for pessoa in (pessoa_a, pessoa_b):
            pessoa.refresh_from_db()
            self.assertNotEqual(pessoa.cidade, 'Edição em lote')
        self.assertRedirects(
            self.client.post(lote, {'pessoa_ids': [pessoa_a.pk], 'cidade': 'Edição em lote'}),
            reverse('secretaria:lista_membros'), fetch_redirect_response=False,
        )
        pessoa_a.refresh_from_db()
        self.assertEqual(pessoa_a.cidade, 'Edição em lote')
        self.assertEqual(self.client.post(desvincular, {'membro_id': pessoa_b.pk}).status_code, 404)
        pessoa_b.refresh_from_db()
        self.assertIsNotNone(pessoa_b.usuario_id)
        self.assertTrue(self.client.post(desvincular, {'membro_id': pessoa_a.pk}).json()['success'])
        pessoa_a.refresh_from_db()
        self.assertIsNone(pessoa_a.usuario_id)

        resposta = self.client.get(reverse('secretaria:acompanhamentos_visita'))
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(
            list(resposta.context['acompanhamentos'].values_list('pk', flat=True)),
            [acompanhamento_a.pk],
        )
        resposta = self.client.get(reverse('secretaria:escolher_pessoa_para_acompanhamento'))
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(
            [pessoa.nome for pessoa in resposta.context['pessoas']],
            sorted([self.user.membro_secretaria.nome, pessoa_a.nome]),
        )

        for acao in ('ver', 'editar', 'excluir'):
            with self.subTest(acao=acao):
                rota = f'secretaria:{acao}_acompanhamento_visita'
                self.assertEqual(self.client.get(reverse(rota, args=[acompanhamento_a.pk])).status_code, 200)
                self.assertEqual(self.client.get(reverse(rota, args=[acompanhamento_b.pk])).status_code, 404)
                if acao != 'ver':
                    self.assertEqual(self.client.post(reverse(rota, args=[acompanhamento_b.pk])).status_code, 404)
        registro = 'secretaria:registrar_acompanhamento_visita'
        self.assertEqual(self.client.get(reverse(registro, args=[pessoa_a.pk])).status_code, 200)
        self.assertEqual(self.client.post(reverse(registro, args=[pessoa_b.pk])).status_code, 404)
        self.assertTrue(AcompanhamentoVisita.objects.filter(pk=acompanhamento_b.pk).exists())
        resposta = self.client.post(reverse(registro, args=[pessoa_a.pk]), {
            'data': '2026-11-10T15:00',
            'tipo_contato': 'visita',
            'resultado': 'Contato concluído',
            'observacao': 'Registro da igreja A',
        })
        self.assertEqual(resposta.status_code, 302)
        self.assertTrue(AcompanhamentoVisita.objects.filter(
            membro=pessoa_a, observacao='Registro da igreja A',
        ).exists())

        with patch('contas.page_permissions.usuario_pode_usar_modulo', return_value=False):
            self.assertEqual(self.client.post(desvincular, {'membro_id': pessoa_b.pk}).status_code, 403)

    def test_bulk_unlink_and_acompanhamento_writes_require_csrf(self):
        tipo = TipoPessoa.objects.create(nome='Tipo CSRF Secretaria')
        status = StatusPessoa.objects.get_or_create(nome='Ativo')[0]
        pessoa = Membro.objects.create(
            nome='Pessoa CSRF', igreja=self.igreja_a, tipo_pessoa=tipo,
            status_pessoa=status,
        )
        associar_usuario_a_pessoa(
            pessoa, get_user_model().objects.create_user(username='pessoa-csrf'),
            self.user, 'Fixture de associação controlada',
        )
        acompanhamento = AcompanhamentoVisita.objects.create(
            membro=pessoa, responsavel=self.user,
        )
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.user)
        self.assertEqual(cliente.get(self.seletor).status_code, 200)
        csrf = {'HTTP_X_CSRFTOKEN': cliente.cookies['csrftoken'].value}

        unlink = reverse('secretaria:desvincular_usuario_membro')
        bulk_edit = reverse('secretaria:bulk_edit_pessoas')
        self.assertEqual(cliente.get(unlink).status_code, 405)
        self.assertEqual(cliente.post(unlink, {'membro_id': pessoa.pk}).status_code, 403)
        self.assertEqual(cliente.post(bulk_edit, {'pessoa_ids': [pessoa.pk]}).status_code, 403)

        self.assertEqual(cliente.post(
            self.seletor, {'chave': self.chave_pastor}, **csrf,
        ).status_code, 302)
        self.assertEqual(cliente.post(
            bulk_edit, {'pessoa_ids': [pessoa.pk], 'cidade': 'Sem CSRF'},
        ).status_code, 403)
        pessoa.refresh_from_db()
        self.assertNotEqual(pessoa.cidade, 'Sem CSRF')
        self.assertEqual(cliente.post(unlink, {'membro_id': pessoa.pk}).status_code, 403)
        self.assertEqual(cliente.post(
            unlink, {'membro_id': pessoa.pk}, **csrf,
        ).status_code, 200)
        pessoa.refresh_from_db()
        self.assertIsNone(pessoa.usuario_id)

        excluir = reverse('secretaria:excluir_acompanhamento_visita', args=[acompanhamento.pk])
        self.assertEqual(cliente.get(excluir).status_code, 200)
        self.assertEqual(cliente.post(excluir).status_code, 403)
        self.assertTrue(AcompanhamentoVisita.objects.filter(pk=acompanhamento.pk).exists())
        self.assertEqual(cliente.post(excluir, **csrf).status_code, 302)
        self.assertFalse(AcompanhamentoVisita.objects.filter(pk=acompanhamento.pk).exists())

        registrar = reverse('secretaria:registrar_acompanhamento_visita', args=[pessoa.pk])
        dados = {
            'data': '2026-11-10T15:00',
            'tipo_contato': 'visita',
            'resultado': 'Contato concluído',
        }
        self.assertEqual(cliente.post(registrar, dados).status_code, 403)
        self.assertEqual(cliente.post(registrar, dados, **csrf).status_code, 302)
        self.assertTrue(AcompanhamentoVisita.objects.filter(membro=pessoa).exists())

    def test_reagrupar_exige_post_csrf_policy_e_objetos_da_igreja_ativa(self):
        self.user.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        tipo = TipoPessoa.objects.create(nome='Tipo Reagrupamento')
        status, _ = StatusPessoa.objects.get_or_create(nome='Ativo')
        grupo_a = GrupoCasa.objects.create(igreja=self.igreja_a, nome='Grupo A')
        grupo_b = GrupoCasa.objects.create(igreja=self.igreja_b, nome='Grupo B')
        for i in range(2):
            pessoa = Membro.objects.create(
                nome=f'Morador A {i}', igreja=self.igreja_a, grupo_casa=grupo_a,
                tipo_pessoa=tipo, status_pessoa=status,
            )
            Membro.objects.filter(pk=pessoa.pk).update(rua='Rua Reagrupamento', bairro_distrito='Bairro A')
        pessoa_b = Membro.objects.create(
            nome='Morador B', igreja=self.igreja_b, grupo_casa=grupo_b,
            tipo_pessoa=tipo, status_pessoa=status,
        )
        url_a = reverse('secretaria:reagrupar_grupo_casa', args=[grupo_a.pk])
        url_b = reverse('secretaria:reagrupar_grupo_casa', args=[grupo_b.pk])
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.user)
        self.assertEqual(cliente.get(self.seletor).status_code, 200)
        csrf = {'HTTP_X_CSRFTOKEN': cliente.cookies['csrftoken'].value}
        self.assertEqual(cliente.get(url_a).status_code, 405)
        self.assertEqual(cliente.post(url_a).status_code, 403)
        self.assertEqual(cliente.post(url_a, **csrf).status_code, 403)
        self.assertEqual(cliente.post(self.seletor, {'chave': self.chave_tesoureiro}, **csrf).status_code, 302)
        self.assertEqual(cliente.post(url_a, **csrf).status_code, 403)
        self.assertEqual(cliente.post(self.seletor, {'chave': self.chave_pastor}, **csrf).status_code, 302)
        self.assertEqual(cliente.post(url_b, **csrf).status_code, 404)
        self.assertEqual(cliente.post(url_a, {'pessoa_ids': pessoa_b.pk, 'grupo_id': grupo_b.pk}, **csrf).status_code, 400)
        Membro.objects.filter(pk=pessoa_b.pk).update(grupo_casa=grupo_a)
        self.assertEqual(cliente.post(url_a, **csrf).status_code, 400)
        Membro.objects.filter(pk=pessoa_b.pk).update(grupo_casa=grupo_b)
        with patch('contas.page_permissions.usuario_pode_usar_modulo', return_value=False):
            self.assertEqual(cliente.post(url_a, **csrf).status_code, 403)
        grupo_a.refresh_from_db()
        self.assertFalse(grupo_a.bairro)
        self.assertEqual(GrupoCasa.objects.count(), 2)

        self.assertEqual(cliente.post(self.seletor, {'chave': self.chave_pastor}, **csrf).status_code, 302)
        self.assertRedirects(
            cliente.post(url_a, **csrf), reverse('secretaria:detalhe_grupo_casa', args=[grupo_a.pk]),
            fetch_redirect_response=False,
        )
        grupo_a.refresh_from_db()
        grupo_b.refresh_from_db()
        pessoa_b.refresh_from_db()
        agrupado = GrupoCasa.objects.exclude(pk__in=[grupo_a.pk, grupo_b.pk]).get()
        self.assertEqual(agrupado.igreja_id, self.igreja_a.pk)
        self.assertEqual(agrupado.bairro, 'Bairro A')
        self.assertEqual(Membro.objects.filter(grupo_casa=grupo_a).count(), 2)
        self.assertFalse(grupo_b.bairro)
        self.assertEqual(pessoa_b.grupo_casa_id, grupo_b.pk)

    def test_aplicar_agrupamento_valida_metodo_csrf_policy_e_selecao_inteira(self):
        self.user.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        tipo = TipoPessoa.objects.create(nome='Tipo Agrupamento')
        status, _ = StatusPessoa.objects.get_or_create(nome='Ativo')
        grupo_b = GrupoCasa.objects.create(igreja=self.igreja_b, nome='Grupo B')
        for igreja in (self.igreja_a, self.igreja_b):
            for i in range(2):
                pessoa = Membro.objects.create(
                    nome=f'Pessoa {igreja.pk} {i}', igreja=igreja,
                    tipo_pessoa=tipo, status_pessoa=status,
                )
                # A fixture precisa de endereços ainda não processados pelos signals.
                Membro.objects.filter(pk=pessoa.pk).update(rua='Rua Agrupamento', numero_casa='12')
        aplicar = reverse('secretaria:agrupar_grupos_apply')
        previa = reverse('secretaria:agrupar_grupos_preview')
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.seletor).status_code, 200)
        csrf = {'HTTP_X_CSRFTOKEN': self.client.cookies['csrftoken'].value}
        self.assertEqual(self.client.get(aplicar).status_code, 405)
        self.assertEqual(self.client.post(aplicar).status_code, 403)
        self.assertEqual(self.client.post(aplicar, **csrf).status_code, 403)
        self.assertEqual(GrupoCasa.objects.count(), 1)

        def ativar_com_csrf(chave):
            self.assertEqual(self.client.post(self.seletor, {'chave': chave}, **csrf).status_code, 302)

        ativar_com_csrf(self.chave_tesoureiro)
        self.assertEqual(self.client.post(aplicar, **csrf).status_code, 403)
        ativar_com_csrf(f'pastor-local:igreja:{self.igreja_b.pk}')
        chave_b = self.client.get(previa).context['rows'][0]['row_key']
        ativar_com_csrf(self.chave_pastor)
        # Isola as gravações de auditoria comuns a qualquer GET autenticado.
        with (
            patch('auditoria.middleware.incrementar_contador_paginas'),
            patch('auditoria.middleware.registrar_pageview_usuario'),
            CaptureQueriesContext(connection) as consultas,
        ):
            resposta = self.client.get(previa)
        self.assertEqual(resposta.status_code, 200)
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(
            ('INSERT', 'UPDATE', 'DELETE'),
        ) for q in consultas))
        chave_a = resposta.context['rows'][0]['row_key']
        self.assertEqual({r['igreja_id'] for r in resposta.context['rows']}, {self.igreja_a.pk})
        for dados in (
            {'selected_rows': [chave_a, chave_b]},
            {'selected_rows': chave_a, 'grupo_id': grupo_b.pk, 'igreja_id': self.igreja_b.pk},
            {'selected_rows': chave_a, 'pessoa_ids': Membro.objects.filter(igreja=self.igreja_b).first().pk},
        ):
            self.assertEqual(self.client.post(aplicar, dados, **csrf).status_code, 400)
        self.assertEqual(GrupoCasa.objects.count(), 1)
        self.assertFalse(Membro.objects.filter(grupo_casa__isnull=False).exists())

        with patch('contas.page_permissions.usuario_pode_usar_modulo', return_value=False):
            self.assertEqual(self.client.post(aplicar, {'selected_rows': chave_a}, **csrf).status_code, 403)
        ativar_com_csrf(self.chave_pastor)
        self.assertRedirects(
            self.client.post(aplicar, {'selected_rows': chave_a}, **csrf),
            reverse('secretaria:lista_grupos_casa'), fetch_redirect_response=False,
        )
        grupo_a = GrupoCasa.objects.exclude(pk=grupo_b.pk).get()
        self.assertEqual(grupo_a.igreja_id, self.igreja_a.pk)
        self.assertEqual(Membro.objects.filter(igreja=self.igreja_a, grupo_casa=grupo_a).count(), 2)
        self.assertFalse(Membro.objects.filter(igreja=self.igreja_b, grupo_casa__isnull=False).exists())
        grupo_b.refresh_from_db()
        self.assertEqual(grupo_b.nome, 'Grupo B')

    def test_limpeza_de_grupos_exige_post_csrf_staff_policy_e_igreja_da_atuacao(self):
        self.user.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        vazio_a = GrupoCasa.objects.create(igreja=self.igreja_a, nome='Vazio A')
        vazio_b = GrupoCasa.objects.create(igreja=self.igreja_b, nome='Vazio B')
        ocupado = GrupoCasa.objects.create(igreja=self.igreja_a, nome='Ocupado A')
        Membro.objects.create(
            nome='Morador', igreja=self.igreja_a, grupo_casa=ocupado,
            tipo_pessoa=TipoPessoa.objects.create(nome='Tipo Limpeza'),
            status_pessoa=StatusPessoa.objects.create(nome='Status Limpeza'),
        )
        url = reverse('secretaria:limpar_grupos_casa_vazios')
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.user)
        self.assertEqual(cliente.get(self.seletor).status_code, 200)
        csrf = {'HTTP_X_CSRFTOKEN': cliente.cookies['csrftoken'].value}
        self.assertEqual(cliente.get(url).status_code, 405)
        self.assertEqual(cliente.post(url).status_code, 403)
        self.assertEqual(cliente.post(self.seletor, {'chave': self.chave_pastor}, **csrf).status_code, 302)
        resposta = cliente.post(url, **csrf)
        self.assertEqual(resposta.status_code, 302)
        self.assertIn(reverse('admin:login'), resposta.url)
        self.assertTrue(GrupoCasa.objects.filter(pk=vazio_a.pk).exists())

        get_user_model().objects.filter(pk=self.user.pk).update(is_staff=True)
        with patch('contas.page_permissions.usuario_pode_usar_modulo', return_value=False):
            self.assertEqual(cliente.post(url, **csrf).status_code, 403)
        sessao = cliente.session
        sessao.pop(CONTEXTO_ATUACAO_SESSION_KEY, None)
        sessao.save()
        self.assertEqual(cliente.post(url, **csrf).status_code, 403)
        self.assertTrue(GrupoCasa.objects.filter(pk=vazio_a.pk).exists())

        self.assertEqual(cliente.post(self.seletor, {'chave': self.chave_pastor}, **csrf).status_code, 302)
        self.assertRedirects(
            cliente.post(url, **csrf), reverse('secretaria:lista_grupos_casa'), fetch_redirect_response=False,
        )
        self.assertFalse(GrupoCasa.objects.filter(pk=vazio_a.pk).exists())
        self.assertTrue(GrupoCasa.objects.filter(pk=vazio_b.pk).exists())
        self.assertTrue(GrupoCasa.objects.filter(pk=ocupado.pk).exists())

    def test_pastor_permite_secretaria_oculta_financeiro_e_nega_url_direta(self):
        self.ativar(self.chave_pastor)
        with patch(
            'contas.contexto_atuacao_sessao.resolver_contextos_atuacao',
            wraps=resolver_contextos_atuacao,
        ) as resolver:
            with CaptureQueriesContext(connection):
                resposta = self.client.get(self.secretaria)
        resolver.assert_called_once()
        self.assertContains(resposta, f'href="{self.secretaria}"')
        self.assertNotContains(resposta, f'href="{self.financeiro}"')
        self.assertEqual(self.client.get(self.financeiro).status_code, 403)

    def test_tesoureiro_permite_financeiro_oculta_secretaria_e_nega_url_direta(self):
        self.ativar(self.chave_tesoureiro)
        resposta = self.client.get(self.financeiro)
        self.assertContains(resposta, f'href="{self.financeiro}"')
        self.assertNotContains(resposta, f'href="{self.secretaria}"')
        self.assertEqual(self.client.get(self.secretaria).status_code, 403)

    def test_sem_contexto_so_navegacao_redireciona(self):
        for metodo in (self.client.get, self.client.head):
            self.assertRedirects(metodo(self.financeiro), self.seletor, fetch_redirect_response=False)
        for metodo in (self.client.post, self.client.put, self.client.patch, self.client.delete):
            self.assertEqual(metodo(self.financeiro).status_code, 403)
        api = reverse('financeiro:api_caixas_por_igreja', args=[self.igreja_a.pk])
        self.assertEqual(self.client.get(api).status_code, 403)
        ajax = reverse('secretaria:buscar_pessoas_grupo_casa')
        self.assertEqual(self.client.get(ajax).status_code, 403)

    def test_grupo_revogado_limpa_contexto_e_outra_atuacao_nao_assume(self):
        self.ativar(self.chave_tesoureiro)
        self.user.groups.remove(self.tesoureiro)
        resposta = self.client.get(self.financeiro)
        self.assertRedirects(resposta, self.seletor, fetch_redirect_response=False)
        self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)

    def test_policy_canonica_negada_prevalece_sobre_contexto_salvo(self):
        self.ativar(self.chave_tesoureiro)
        request = RequestFactory().get(self.financeiro)
        request.user, request.igreja_ativa = self.user, self.igreja_a
        request.session = self.client.session
        with patch('contas.page_permissions.usuario_pode_usar_modulo', return_value=False):
            with patch('contas.contexto_atuacao_enforcement.obter_contexto_atuacao_ativo') as ativo:
                self.assertIs(avaliar_acesso_com_contexto(request, 'financeiro'), AcessoComContexto.NEGADO_PELA_POLICY)
                ativo.assert_not_called()
            self.assertEqual(self.client.get(self.financeiro).status_code, 403)

    def test_igreja_do_request_precisa_coincidir_com_contexto_local(self):
        self.ativar(self.chave_tesoureiro)
        request = RequestFactory().get(self.financeiro)
        request.user, request.igreja_ativa = self.user, self.igreja_a
        request.session = self.client.session
        self.assertIs(avaliar_acesso_com_contexto(request, 'financeiro'), AcessoComContexto.PERMITIDO)
        request.igreja_ativa = self.igreja_b
        self.assertIs(avaliar_acesso_com_contexto(request, 'financeiro'), AcessoComContexto.CONTEXTO_INCOMPATIVEL)
        self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, request.session)

        sessao = self.client.session
        sessao['igreja_ativa_id'] = self.igreja_b.pk
        sessao.save()
        self.assertRedirects(self.client.get(self.financeiro), self.seletor, fetch_redirect_response=False)
        self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)

    def test_detalhe_pessoa_exige_policy_e_igreja_da_atuacao(self):
        self.ativar(self.chave_pastor)
        tipo = TipoPessoa.objects.create(nome='Tipo Detalhe Contexto')
        status = StatusPessoa.objects.create(nome='Status Detalhe Contexto')
        pessoa_a, pessoa_b = (
            Membro.objects.create(
                nome=f'Pessoa da {igreja.nome_igreja}', igreja=igreja,
                tipo_pessoa=tipo, status_pessoa=status,
            )
            for igreja in (self.igreja_a, self.igreja_b)
        )
        url_a = reverse('secretaria:detalhe_membro', args=[pessoa_a.pk])
        url_b = reverse('secretaria:detalhe_membro', args=[pessoa_b.pk])
        self.assertEqual(self.client.get(url_a).status_code, 200)
        self.assertEqual(self.client.get(url_b).status_code, 404)
        with patch('contas.page_permissions.usuario_pode_usar_modulo', return_value=False):
            self.assertEqual(self.client.get(url_a).status_code, 403)

    def test_autocompletes_exigem_policy_e_contexto_sem_ampliar_igreja_por_grupo(self):
        self.user.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        tipo = TipoPessoa.objects.create(nome='Tipo Autocomplete Contexto')
        status = StatusPessoa.objects.create(nome='Status Autocomplete Contexto')
        pessoa_a = Membro.objects.create(
            nome='Pessoa Busca Igreja A', igreja=self.igreja_a, tipo_pessoa=tipo, status_pessoa=status,
        )
        Membro.objects.create(
            nome='Pessoa Busca Igreja B', igreja=self.igreja_b, tipo_pessoa=tipo, status_pessoa=status,
        )
        for nome in ('autocomplete_nome', 'autocomplete_nome_membro'):
            with self.subTest(nome=nome):
                url = reverse(f'secretaria:{nome}')
                sessao = self.client.session
                sessao.pop(CONTEXTO_ATUACAO_SESSION_KEY, None)
                sessao.save()
                self.assertEqual(self.client.get(url, {'q': 'Pessoa Busca'}).status_code, 403)
                self.ativar(self.chave_pastor)
                resposta = self.client.get(url, {'q': 'Pessoa Busca', 'igreja': self.igreja_b.pk})
                self.assertEqual(resposta.status_code, 200)
                self.assertEqual([p['id'] for p in resposta.json()['results']], [pessoa_a.pk])
                with patch('contas.page_permissions.usuario_pode_usar_modulo', return_value=False):
                    self.assertEqual(self.client.get(url, {'q': 'Pessoa Busca'}).status_code, 403)

    def test_troca_global_preserva_mesma_igreja_e_invalida_outra_ou_limpeza(self):
        self.ativar(self.chave_tesoureiro)
        dados = {'next': self.financeiro, 'igreja_id_selector': self.igreja_a.pk}
        self.assertRedirects(self.client.post(self.troca_igreja, dados), self.financeiro, fetch_redirect_response=False)
        self.assertEqual(self.client.session[CONTEXTO_ATUACAO_SESSION_KEY], self.chave_tesoureiro)
        for igreja in (self.igreja_b.pk, 'todas'):
            self.ativar(self.chave_tesoureiro)
            dados['igreja_id_selector'] = igreja
            resposta = self.client.post(self.troca_igreja, dados)
            self.assertRedirects(resposta, self.seletor, fetch_redirect_response=False)
            self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, self.client.session)
            self.assertEqual(self.client.session.get('igreja_ativa_id'), None if igreja == 'todas' else igreja)

    def test_troca_global_preserva_contexto_ministerial(self):
        self.user.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        chave = f'admin-ministerio:ministerio:{self.ministerio.pk}'
        self.ativar(chave)
        self.client.post(self.troca_igreja, {'igreja_id_selector': self.igreja_b.pk})
        self.assertEqual(self.client.session[CONTEXTO_ATUACAO_SESSION_KEY], chave)

    def test_rotas_pessoais_e_seletor_preservam_guards_originais(self):
        for nome in ('configuracao:meu_perfil', 'contas:contexto_atuacao', 'contas:meus_dados_lgpd'):
            with self.subTest(nome=nome):
                self.assertEqual(self.client.get(reverse(nome)).status_code, 200)
        self.assertEqual(self.client.post(reverse('contas:logout')).status_code, 302)
