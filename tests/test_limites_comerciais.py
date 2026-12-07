"""Capacidade configurável por Ministério, sem banco ou gateway reais."""
from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from contas.constants import ADMIN_MINISTERIO
from configuracao.models import AssinaturaMinisterio, Igreja, LiberacaoPlanoMinisterio, Ministerio, PerfilUsuario, Plano
from configuracao.services_assinatura import contar_pessoas_ativas, ministerio_pode_adicionar_pessoa_ativa, ministerio_pode_criar_igreja, salvar_pessoa_com_capacidade
from secretaria.models import Pessoa, StatusPessoa, TipoPessoa


class LimitesComerciaisTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='limites-p37', password='Teste!973Forte')
        self.user.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        self.ministerio = Ministerio.objects.create(nome_fantasia='P37', administrador_principal=self.user, ativo=True)
        PerfilUsuario.objects.create(user=self.user, ministerio=self.ministerio)
        self.igreja = self.ministerio.igrejas.get()
        self.plano = Plano.objects.create(codigo_plano='atual', nome='crescimento', preco_mensal=90,
                                         limite_membros=2, limite_igrejas=2, liberado_publicamente=True, contratacao_publica_liberada=True)
        self.assinatura = AssinaturaMinisterio.objects.create(ministerio=self.ministerio, plano=self.plano,
                                                            status='ativa', data_inicio=timezone.now())
        self.ativo = StatusPessoa.objects.create(nome='Ativo')
        self.inativo = StatusPessoa.objects.create(nome='Inativo')
        self.tipo = TipoPessoa.objects.create(nome='Congregado')
        self.client.login(username=self.user.username, password='Teste!973Forte')
        self.client.post(reverse('contas:contexto_atuacao'), {
            'chave': f'admin-ministerio:ministerio:{self.ministerio.pk}',
        })
        self.billing = reverse('configuracao:gerenciar_assinatura')

    def pessoa(self, status=None, igreja=None):
        return Pessoa.objects.create(nome='Pessoa P37', igreja=igreja or self.igreja,
                                     status_pessoa=status or self.ativo, tipo_pessoa=self.tipo)

    def alternar_status(self, pessoa):
        return self.client.post(reverse('secretaria:alternar_status_membro', args=[pessoa.pk]))

    def test_alternancia_http_inativa_no_teto_e_preserva_historico(self):
        from secretaria.models import StatusHistorico
        pessoa = self.pessoa()
        self.pessoa()
        antigos = list(StatusHistorico.objects.filter(membro_id=pessoa.pk).order_by('pk').values())
        resposta = self.alternar_status(pessoa)
        self.assertRedirects(resposta, reverse('secretaria:lista_membros'), fetch_redirect_response=False)
        pessoa.refresh_from_db()
        self.assertEqual(pessoa.status_pessoa_id, self.inativo.pk)
        historico = StatusHistorico.objects.filter(membro_id=pessoa.pk).order_by('pk')
        self.assertEqual(list(historico.values())[:-1], antigos)
        self.assertEqual(historico.count(), len(antigos) + 1)
        self.assertEqual((historico.last().status_pessoa_anterior_id, historico.last().status_pessoa_novo_id),
                         (self.ativo.pk, self.inativo.pk))
        self.assertEqual(historico.last().registrado_por_id, self.user.pk)

    def test_alternancia_http_reativa_ultima_vaga(self):
        self.pessoa()
        pessoa = self.pessoa(self.inativo)
        self.alternar_status(pessoa)
        pessoa.refresh_from_db()
        self.assertEqual(pessoa.status_pessoa_id, self.ativo.pk)
        self.assertEqual(contar_pessoas_ativas(self.ministerio), 2)

    def test_alternancia_http_reativacao_no_teto_nao_grava_historico(self):
        from secretaria.models import StatusHistorico
        self.pessoa()
        self.pessoa()
        pessoa = self.pessoa(self.inativo)
        antes = list(StatusHistorico.objects.filter(membro_id=pessoa.pk).values())
        resposta = self.alternar_status(pessoa)
        pessoa.refresh_from_db()
        self.assertEqual(pessoa.status_pessoa_id, self.inativo.pk)
        self.assertEqual(list(StatusHistorico.objects.filter(membro_id=pessoa.pk).values()), antes)
        self.assertTrue(any('Limite de pessoas ativas' in str(m) for m in resposta.wsgi_request._messages))

    def test_alternancia_http_recusa_outro_ministerio(self):
        administrador = User.objects.create_user(username='outro-m112')
        outro = Ministerio.objects.create(nome_fantasia='Outro M112', administrador_principal=administrador, ativo=True)
        pessoa = self.pessoa(igreja=outro.igrejas.get())
        self.assertEqual(self.alternar_status(pessoa).status_code, 404)
        pessoa.refresh_from_db()
        self.assertEqual(pessoa.status_pessoa_id, self.ativo.pk)

    def test_alternancia_http_sem_permissao_de_modulo(self):
        pessoa = self.pessoa()
        self.plano.permite_modulo_secretaria = False
        self.plano.save(update_fields=['permite_modulo_secretaria'])
        self.assertEqual(self.alternar_status(pessoa).status_code, 403)
        pessoa.refresh_from_db()
        self.assertEqual(pessoa.status_pessoa_id, self.ativo.pk)

    def test_alternancia_http_falha_historico_reverte_status(self):
        from secretaria.models import StatusHistorico
        pessoa = self.pessoa()
        antes = list(StatusHistorico.objects.filter(membro_id=pessoa.pk).values())
        with patch.object(StatusHistorico, 'save', side_effect=RuntimeError('falha simulada no histórico')):
            self.alternar_status(pessoa)
        pessoa.refresh_from_db()
        self.assertEqual(pessoa.status_pessoa_id, self.ativo.pk)
        self.assertEqual(list(StatusHistorico.objects.filter(membro_id=pessoa.pk).values()), antes)

    def test_capacidade_pessoas_abaixo_no_e_acima_teto(self):
        self.assertTrue(ministerio_pode_adicionar_pessoa_ativa(self.ministerio, 2))
        self.pessoa()
        self.pessoa(self.inativo)
        self.assertTrue(ministerio_pode_adicionar_pessoa_ativa(self.ministerio))
        outra = Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Outra P37')
        self.pessoa(igreja=outra)
        self.assertEqual(contar_pessoas_ativas(self.ministerio), 2)
        self.assertFalse(ministerio_pode_adicionar_pessoa_ativa(self.ministerio))
        self.pessoa()
        self.assertFalse(ministerio_pode_adicionar_pessoa_ativa(self.ministerio))

    def test_capacidade_igrejas_abaixo_no_e_acima_teto(self):
        self.assertTrue(ministerio_pode_criar_igreja(self.ministerio))
        Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Segunda')
        self.assertFalse(ministerio_pode_criar_igreja(self.ministerio))
        Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Legado excedente')
        self.assertFalse(ministerio_pode_criar_igreja(self.ministerio))

    def test_contratacao_gratuita_rejeita_excesso_igrejas(self):
        Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Segunda')
        destino = Plano.objects.create(codigo_plano='pioneiro', nome='pioneiro', limite_membros=0, limite_igrejas=1,
                                      liberado_publicamente=True, contratacao_publica_liberada=True)
        resposta = self.client.post(self.billing, {'plano_id': destino.pk, 'ciclo_pagamento': 'mensal'})
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.plano_id, self.plano.pk)
        self.assertEqual(resposta.status_code, 302)
        self.assertIn('igrejas', ' '.join(str(m) for m in resposta.wsgi_request._messages))

    @patch('configuracao.views.stripe.checkout.Session.create')
    def test_checkout_pago_rejeita_excesso_pessoas_antes_gateway(self, checkout):
        self.pessoa()
        self.pessoa()
        destino = Plano.objects.create(codigo_plano='menor', nome='essencial', preco_mensal=20,
                                      limite_membros=1, limite_igrejas=0, stripe_price_id_mensal='price_ficticio',
                                      liberado_publicamente=True, contratacao_publica_liberada=True)
        self.client.post(self.billing, {'plano_id': destino.pk, 'ciclo_pagamento': 'mensal'})
        checkout.assert_not_called()
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.plano_id, self.plano.pk)

    def test_elegibilidade_gratuita_sem_fallback_numerico_e_com_igrejas(self):
        self.assertFalse(self.ministerio.verificar_elegibilidade_plano_gratuito())
        pioneiro = Plano.objects.create(codigo_plano='pioneiro', nome='pioneiro', limite_membros=0, limite_igrejas=1)
        self.assertTrue(self.ministerio.verificar_elegibilidade_plano_gratuito())
        Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Segunda')
        self.assertFalse(self.ministerio.verificar_elegibilidade_plano_gratuito())
        pioneiro.ativo = False
        pioneiro.save(update_fields=['ativo'])
        self.assertFalse(self.ministerio.verificar_elegibilidade_plano_gratuito())

    def test_reativacao_em_massa_rejeita_lote_inteiro_que_ultrapassa_teto(self):
        self.user.groups.add(Group.objects.get_or_create(name='Secretario Local')[0])
        self.user.perfil.igrejas_permitidas.add(self.igreja)
        self.client.post(reverse('contas:contexto_atuacao'), {'chave': f'secretario-local:igreja:{self.igreja.pk}'})
        self.pessoa()
        a, b = self.pessoa(self.inativo), self.pessoa(self.inativo)
        resposta = self.client.post(reverse('secretaria:bulk_edit_pessoas'), {
            'pessoa_ids': [a.pk, b.pk], 'status_pessoa': self.ativo.pk,
        })
        a.refresh_from_db()
        b.refresh_from_db()
        self.assertEqual((a.status_pessoa_id, b.status_pessoa_id), (self.inativo.pk, self.inativo.pk))
        self.assertIn(resposta.status_code, (200, 302))

    def test_gravacao_revalida_reativacao_e_preserva_edicao_inativacao(self):
        a, b = self.pessoa(), self.pessoa()
        pessoa = self.pessoa(self.inativo)
        pessoa.status_pessoa = self.ativo
        with self.assertRaisesMessage(ValidationError, 'Limite de pessoas ativas'):
            salvar_pessoa_com_capacidade(pessoa)
        pessoa.refresh_from_db()
        self.assertEqual(pessoa.status_pessoa_id, self.inativo.pk)
        a.nome = 'Correção permitida'
        salvar_pessoa_com_capacidade(a, update_fields=['nome'])
        b.status_pessoa = self.inativo
        salvar_pessoa_com_capacidade(b, update_fields=['status_pessoa'])
        pessoa.status_pessoa = self.ativo
        salvar_pessoa_com_capacidade(pessoa)
        self.assertEqual(contar_pessoas_ativas(self.ministerio), 2)

    def test_gravacao_considera_apenas_campos_realmente_persistidos(self):
        self.pessoa()
        self.pessoa()
        pessoa = self.pessoa(self.inativo)
        pessoa.nome = 'Correção de inativo'
        pessoa.status_pessoa = self.ativo
        salvar_pessoa_com_capacidade(pessoa, update_fields=['nome'])
        pessoa.refresh_from_db()
        self.assertEqual(pessoa.status_pessoa_id, self.inativo.pk)

    def test_transferencia_interna_nao_consume_segunda_vaga(self):
        pessoa = self.pessoa()
        self.pessoa()
        outra = Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Destino interno')
        pessoa.igreja = outra
        salvar_pessoa_com_capacidade(pessoa, update_fields=['igreja'])
        self.assertEqual(contar_pessoas_ativas(self.ministerio), 2)

    def test_outro_tenant_nao_consume_capacidade_deste_ministerio(self):
        outro = Ministerio.objects.create(nome_fantasia='Outro P37', administrador_principal=User.objects.create_user(username='outro-p37'), ativo=True)
        self.pessoa(igreja=outro.igrejas.get())
        self.assertEqual(contar_pessoas_ativas(self.ministerio), 0)
        self.assertTrue(ministerio_pode_adicionar_pessoa_ativa(self.ministerio, 2))

    def test_limites_zero_ilimitados_e_beta_usa_capacidade_configurada(self):
        self.plano.limite_membros = self.plano.limite_igrejas = 0
        self.plano.save(update_fields=['limite_membros', 'limite_igrejas'])
        self.assertTrue(ministerio_pode_adicionar_pessoa_ativa(self.ministerio, 10000))
        self.assertTrue(ministerio_pode_criar_igreja(self.ministerio))
        beta = Plano.objects.create(codigo_plano='beta-p37', nome='rede', limite_membros=1, limite_igrejas=1)
        LiberacaoPlanoMinisterio.objects.create(ministerio=self.ministerio, plano=beta, ativo=True, pode_visualizar=True, acesso_beta=True)
        self.pessoa()
        self.assertFalse(ministerio_pode_adicionar_pessoa_ativa(self.ministerio))
        self.assertFalse(ministerio_pode_criar_igreja(self.ministerio))

    def test_sem_plano_bloqueia_aumento_preserva_correcao_e_inativo(self):
        pessoa = self.pessoa()
        self.assinatura.delete()
        self.plano.delete()
        pessoa.nome = 'Nome corrigido'
        salvar_pessoa_com_capacidade(pessoa, update_fields=['nome'])
        inativo = Pessoa(nome='Inativa sem consumo', igreja=self.igreja, tipo_pessoa=self.tipo, status_pessoa=self.inativo)
        salvar_pessoa_com_capacidade(inativo)
        inativo.status_pessoa = self.ativo
        with self.assertRaises(ValidationError):
            salvar_pessoa_com_capacidade(inativo)
        self.assertFalse(ministerio_pode_criar_igreja(self.ministerio))

    @patch('configuracao.views.stripe.checkout.Session.create')
    def test_upgrade_pago_exige_sincronizacao_sem_criar_recorrencia(self, checkout):
        checkout.return_value.url = 'https://checkout.example.invalid/p37'
        self.pessoa()
        self.pessoa()
        destino = Plano.objects.create(codigo_plano='maior-p37', nome='rede', preco_mensal=200,
            limite_membros=3, limite_igrejas=3, stripe_price_id_mensal='price_p37',
            liberado_publicamente=True, contratacao_publica_liberada=True)
        resposta = self.client.post(self.billing, {'plano_id': destino.pk, 'ciclo_pagamento': 'mensal'})
        checkout.assert_not_called()
        self.assertEqual(resposta.url, self.billing)
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.plano_id, self.plano.pk)

    def test_igreja_nova_rejeitada_no_teto_sem_impedir_consulta(self):
        self.plano.limite_igrejas = 1
        self.plano.save(update_fields=['limite_igrejas'])
        resposta = self.client.post(reverse('configuracao:adicionar_igreja'), {'nome_igreja': 'Excedente'})
        self.assertEqual(resposta.status_code, 302)
        self.assertEqual(self.ministerio.igrejas.count(), 1)
        self.assertEqual(self.client.get(self.billing).status_code, 200)

    def test_pioneiro_excedente_nao_vence_por_consulta_nem_por_tempo(self):
        from datetime import timedelta
        self.plano.codigo_plano = 'pioneiro'
        self.plano.preco_mensal = 0
        self.plano.save(update_fields=['codigo_plano', 'preco_mensal'])
        self.assinatura.status = 'gratuita'
        self.assinatura.data_inicio = timezone.now() - timedelta(days=800)
        self.assinatura.save(update_fields=['status', 'data_inicio'])
        for _ in range(3):
            self.pessoa()
        self.assertEqual(self.client.get(self.billing).status_code, 200)
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.status, 'gratuita')
