from tests.support.pessoa_usuario import (
    associar_pessoa_usuario_coerente,
    criar_pessoa_com_usuario_coerente,
    operador_tecnico_pessoa_usuario_para_teste,
)
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from configuracao.models import Igreja, Ministerio, PerfilUsuario
from contas.constants import ADMIN_MINISTERIO, MEMBRO_COMUM, PASTOR_LOCAL, TESOUREIRO
from contas.contexto_atuacao import resolver_contextos_atuacao
from financeiro.models import Receitas
from secretaria.models import Cargo, Membro, MembroCargo, Pessoa, StatusPessoa, TipoPessoa, TransferenciaMembro
from notificacoes.models import Notificacao
from secretaria.transferencia_views import _pode_notificar_gestor


User = get_user_model()


class TransferenciaContextoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.administrador = User.objects.create_user(username='transfer-admin')
        cls.ministerio = Ministerio.objects.create(
            nome_fantasia='Ministério Transferência',
            administrador_principal=cls.administrador,
            ativo=True,
        )
        cls.igreja_a = Igreja.objects.create(
            ministerio=cls.ministerio,
            nome_igreja='Igreja Transferência A',
        )
        cls.igreja_b = Igreja.objects.create(
            ministerio=cls.ministerio,
            nome_igreja='Igreja Transferência B',
        )
        cls.igreja_c = Igreja.objects.create(
            ministerio=cls.ministerio,
            nome_igreja='Igreja Transferência C',
        )
        cls.outro_ministerio = Ministerio.objects.create(
            nome_fantasia='Outro Ministério Transferência',
            administrador_principal=User.objects.create_user(username='transfer-admin-outro'),
            ativo=True,
        )
        cls.igreja_outro_ministerio = Igreja.objects.create(
            ministerio=cls.outro_ministerio,
            nome_igreja='Igreja de Outro Ministério',
        )
        cls.tipo_pessoa = TipoPessoa.objects.create(nome='Membro Transferência')
        cls.status_pessoa = StatusPessoa.objects.create(nome='Ativo Transferência')
        cls.pastor_group = Group.objects.get_or_create(name=PASTOR_LOCAL)[0]
        cls.member_group = Group.objects.get_or_create(name=MEMBRO_COMUM)[0]
        cls.treasurer_group = Group.objects.get_or_create(name=TESOUREIRO)[0]

    def setUp(self):
        self.user = User.objects.create_user(
            username='pastor-transferencia',
            email='pastor-transferencia@example.test',
            password='test-password',
        )
        self.user.groups.add(self.pastor_group, self.member_group, self.treasurer_group)
        self.perfil = PerfilUsuario.objects.create(
            user=self.user,
            ministerio=self.ministerio,
        )
        self.perfil.igrejas_permitidas.add(self.igreja_a, self.igreja_b, self.igreja_c)
        from tests.support.pastoral import pastor_explicito_para_teste
        pastor_explicito_para_teste(self.user)
        self.client.force_login(self.user)
        self.ativar_contexto(self.igreja_a)
        self.modulo_patch = patch(
            'contas.page_permissions.usuario_pode_usar_modulo',
            return_value=True,
        )
        self.modulo_patch.start()
        self.addCleanup(self.modulo_patch.stop)

    def criar_pessoa(self, nome, igreja, usuario=None, email=''):
        return criar_pessoa_com_usuario_coerente(nome=nome, igreja=igreja, tipo_pessoa=self.tipo_pessoa, status_pessoa=self.status_pessoa, usuario=usuario, email=email, modelo=Membro, operador=operador_tecnico_pessoa_usuario_para_teste(using=(igreja)._state.db))

    def criar_transferencia(self, pessoa, origem, destino, solicitante=None, status=None):
        return TransferenciaMembro.objects.create(
            membro=pessoa,
            igreja_origem=origem,
            igreja_destino=destino,
            usuario_solicitante=solicitante or self.user,
            status=status or TransferenciaMembro.STATUS_AGUARDANDO,
            motivo='Mudança de congregação',
        )

    def ativar_contexto(self, igreja):
        session = self.client.session
        session['contexto_atuacao'] = f'pastor-local:igreja:{igreja.pk}'
        session['igreja_ativa_id'] = igreja.pk
        session.save()

    def test_lista_restringe_transferencias_a_igreja_da_atuacao(self):
        pessoa_a = self.criar_pessoa('Pessoa A', self.igreja_a)
        pessoa_b = self.criar_pessoa('Pessoa B', self.igreja_b)
        transferencia_no_escopo = self.criar_transferencia(
            pessoa_a,
            self.igreja_a,
            self.igreja_b,
        )
        transferencia_fora_do_escopo = self.criar_transferencia(
            pessoa_b,
            self.igreja_b,
            self.igreja_c,
        )

        with patch(
            'contas.contexto_atuacao_sessao.resolver_contextos_atuacao',
            wraps=resolver_contextos_atuacao,
        ) as resolver:
            response = self.client.get(reverse('secretaria:lista_transferencias'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            list(response.context['transferencias']),
            [transferencia_no_escopo],
        )
        self.assertNotIn(
            transferencia_fora_do_escopo,
            response.context['transferencias'],
        )
        resolver.assert_called_once()

    def test_solicitacao_rejeita_origem_fora_da_atuacao_e_aceita_origem_local(self):
        pessoa_a = self.criar_pessoa('Pessoa A', self.igreja_a)
        pessoa_b = self.criar_pessoa('Pessoa B', self.igreja_b)
        url = reverse('secretaria:solicitar_transferencia')

        resposta_fora = self.client.get(url, {'membro_id': pessoa_b.pk})
        self.assertEqual(resposta_fora.status_code, 404)
        resposta_post_fora = self.client.post(
            f'{url}?membro_id={pessoa_b.pk}',
            {
                'igreja_destino': self.igreja_c.pk,
                'motivo': 'Mudança',
                'observacao': '',
            },
        )
        self.assertEqual(resposta_post_fora.status_code, 404)
        self.assertFalse(TransferenciaMembro.objects.filter(membro=pessoa_b).exists())

        resposta_local = self.client.post(
            f'{url}?membro_id={pessoa_a.pk}',
            {
                'igreja_destino': self.igreja_b.pk,
                'motivo': 'Mudança',
                'observacao': '',
            },
        )

        self.assertEqual(resposta_local.status_code, 302)
        transferencia = TransferenciaMembro.objects.get(membro=pessoa_a)
        self.assertEqual(transferencia.igreja_origem_id, self.igreja_a.pk)
        self.assertEqual(transferencia.igreja_destino_id, self.igreja_b.pk)

    def test_solicitacao_rejeita_destino_de_outro_ministerio(self):
        pessoa_a = self.criar_pessoa('Pessoa A', self.igreja_a)
        url = reverse('secretaria:solicitar_transferencia')

        response = self.client.post(
            f'{url}?membro_id={pessoa_a.pk}',
            {
                'igreja_destino': self.igreja_outro_ministerio.pk,
                'motivo': 'Mudança',
                'observacao': '',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(TransferenciaMembro.objects.exists())

    def test_ausencia_de_contexto_encaminha_get_e_nega_post(self):
        session = self.client.session
        session.pop('contexto_atuacao', None)
        session.save()
        url = reverse('secretaria:lista_transferencias')

        self.assertEqual(self.client.get(url).status_code, 302)
        self.assertEqual(self.client.post(url).status_code, 403)

    def test_aprovacao_exige_igreja_de_destino_na_atuacao(self):
        pessoa = self.criar_pessoa('Pessoa A', self.igreja_a)
        transferencia = self.criar_transferencia(pessoa, self.igreja_a, self.igreja_b)
        url = reverse('secretaria:aprovar_transferencia', args=[transferencia.pk])

        self.assertEqual(self.client.post(url).status_code, 404)
        self.assertEqual(
            TransferenciaMembro.objects.get(pk=transferencia.pk).status,
            TransferenciaMembro.STATUS_AGUARDANDO,
        )

        self.ativar_contexto(self.igreja_b)
        response = self.client.post(url)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            TransferenciaMembro.objects.get(pk=transferencia.pk).status,
            TransferenciaMembro.STATUS_APROVADA,
        )
        self.assertEqual(Pessoa.objects.get(pk=pessoa.pk).igreja_id, self.igreja_b.pk)
        self.assertEqual(self.client.post(url).status_code, 302)
        self.assertEqual(Pessoa.objects.get(pk=pessoa.pk).igreja_id, self.igreja_b.pk)

    def test_recusa_exige_igreja_de_destino_na_atuacao(self):
        pessoa = self.criar_pessoa('Pessoa A', self.igreja_a)
        transferencia = self.criar_transferencia(pessoa, self.igreja_a, self.igreja_b)
        url = reverse('secretaria:recusar_transferencia', args=[transferencia.pk])

        self.assertEqual(self.client.post(url).status_code, 404)

        self.ativar_contexto(self.igreja_b)
        response = self.client.post(url, {'motivo': 'Dados incorretos'})

        self.assertEqual(response.status_code, 302)
        transferencia.refresh_from_db()
        self.assertEqual(transferencia.status, TransferenciaMembro.STATUS_RECUSADA)

    def test_aprovacao_rejeita_transferencia_obsoleta(self):
        pessoa = self.criar_pessoa('Pessoa A', self.igreja_a)
        transferencia = self.criar_transferencia(pessoa, self.igreja_a, self.igreja_b)
        Pessoa.objects.filter(pk=pessoa.pk).update(igreja_id=self.igreja_c.pk)
        self.ativar_contexto(self.igreja_b)

        response = self.client.post(
            reverse('secretaria:aprovar_transferencia', args=[transferencia.pk]),
        )

        self.assertEqual(response.status_code, 302)
        pessoa.refresh_from_db()
        transferencia.refresh_from_db()
        self.assertEqual(pessoa.igreja_id, self.igreja_c.pk)
        self.assertEqual(transferencia.status, TransferenciaMembro.STATUS_AGUARDANDO)

    def test_aprovacao_reverte_movimento_da_pessoa_se_status_nao_for_gravado(self):
        pessoa = self.criar_pessoa('Pessoa A', self.igreja_a)
        transferencia = self.criar_transferencia(pessoa, self.igreja_a, self.igreja_b)
        self.ativar_contexto(self.igreja_b)

        with patch(
            'secretaria.transferencia_views.TransferenciaMembro.save',
            side_effect=RuntimeError('falha simulada ao salvar status'),
        ):
            with self.assertRaises(RuntimeError):
                self.client.post(
                    reverse('secretaria:aprovar_transferencia', args=[transferencia.pk]),
                )

        pessoa.refresh_from_db()
        transferencia.refresh_from_db()
        self.assertEqual(pessoa.igreja_id, self.igreja_a.pk)
        self.assertEqual(transferencia.status, TransferenciaMembro.STATUS_AGUARDANDO)

    def test_cancelamento_exige_contexto_da_origem(self):
        pessoa = self.criar_pessoa('Pessoa A', self.igreja_a)
        transferencia = self.criar_transferencia(pessoa, self.igreja_a, self.igreja_b)
        url = reverse('secretaria:cancelar_transferencia', args=[transferencia.pk])

        self.ativar_contexto(self.igreja_b)
        self.assertEqual(self.client.post(url).status_code, 404)

        self.ativar_contexto(self.igreja_a)
        self.assertEqual(self.client.post(url).status_code, 302)
        transferencia.refresh_from_db()
        self.assertEqual(transferencia.status, TransferenciaMembro.STATUS_CANCELADA)

    def test_contexto_membro_nao_pode_operar_transferencia_por_papel_acumulado(self):
        pessoa = self.criar_pessoa('Pessoa A', self.igreja_a)
        transferencia = self.criar_transferencia(pessoa, self.igreja_a, self.igreja_b)
        session = self.client.session
        session['contexto_atuacao'] = f'membro:ministerio:{self.ministerio.pk}'
        session.save()

        response = self.client.post(
            reverse('secretaria:cancelar_transferencia', args=[transferencia.pk]),
        )

        self.assertEqual(response.status_code, 403)
        transferencia.refresh_from_db()
        self.assertEqual(transferencia.status, TransferenciaMembro.STATUS_AGUARDANDO)

    def criar_cargo(self, nome='Diácono 17T1'):
        return Cargo.objects.create(nome=nome)

    def criar_ocupacao_ativa(self, membro, cargo=None, data_inicio=None):
        return MembroCargo.objects.create(
            membro=membro,
            cargo=cargo or self.criar_cargo(),
            data_inicio=data_inicio or timezone.localdate(),
            data_fim=None,
        )

    def test_aprovacao_bloqueia_quando_membro_possui_ocupacao_ativa(self):
        pessoa = self.criar_pessoa('Pessoa Com Cargo', self.igreja_a)
        transferencia = self.criar_transferencia(pessoa, self.igreja_a, self.igreja_b)
        ocupacao = self.criar_ocupacao_ativa(pessoa)
        self.ativar_contexto(self.igreja_b)

        response = self.client.post(
            reverse('secretaria:aprovar_transferencia', args=[transferencia.pk]),
            follow=True,
        )

        pessoa.refresh_from_db()
        transferencia.refresh_from_db()
        ocupacao.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(pessoa.igreja_id, self.igreja_a.pk)
        self.assertEqual(transferencia.status, TransferenciaMembro.STATUS_AGUARDANDO)
        self.assertIsNone(transferencia.data_aprovacao)
        self.assertIsNone(transferencia.usuario_aprovador)
        self.assertIsNone(ocupacao.data_fim)
        self.assertFalse(
            Notificacao.objects.filter(
                user=self.user,
                message__icontains='Transferência aprovada',
            ).exists()
        )
        mensagens = [m.message for m in response.context['messages']]
        self.assertTrue(any('possui cargos ativos' in m for m in mensagens))
        self.assertTrue(any('transferência permanece pendente' in m.lower() for m in mensagens))

    def test_aprovacao_bloqueia_quando_membro_possui_multiplas_ocupacoes_ativas(self):
        pessoa = self.criar_pessoa('Pessoa Multi Cargo', self.igreja_a)
        transferencia = self.criar_transferencia(pessoa, self.igreja_a, self.igreja_b)
        ocupacao_1 = self.criar_ocupacao_ativa(pessoa, self.criar_cargo('Cargo A 17T1'))
        ocupacao_2 = self.criar_ocupacao_ativa(pessoa, self.criar_cargo('Cargo B 17T1'))
        self.ativar_contexto(self.igreja_b)

        response = self.client.post(
            reverse('secretaria:aprovar_transferencia', args=[transferencia.pk]),
        )

        pessoa.refresh_from_db()
        transferencia.refresh_from_db()
        ocupacao_1.refresh_from_db()
        ocupacao_2.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(pessoa.igreja_id, self.igreja_a.pk)
        self.assertEqual(transferencia.status, TransferenciaMembro.STATUS_AGUARDANDO)
        self.assertIsNone(ocupacao_1.data_fim)
        self.assertIsNone(ocupacao_2.data_fim)

    def test_aprovacao_permite_quando_ocupacao_esta_encerrada(self):
        pessoa = self.criar_pessoa('Pessoa Cargo Encerrado', self.igreja_a)
        transferencia = self.criar_transferencia(pessoa, self.igreja_a, self.igreja_b)
        ocupacao = MembroCargo.objects.create(
            membro=pessoa,
            cargo=self.criar_cargo('Cargo Encerrado 17T1'),
            data_inicio=timezone.localdate(),
            data_fim=timezone.localdate(),
        )
        self.ativar_contexto(self.igreja_b)

        response = self.client.post(
            reverse('secretaria:aprovar_transferencia', args=[transferencia.pk]),
        )

        pessoa.refresh_from_db()
        transferencia.refresh_from_db()
        ocupacao.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(pessoa.igreja_id, self.igreja_b.pk)
        self.assertEqual(transferencia.status, TransferenciaMembro.STATUS_APROVADA)
        self.assertEqual(ocupacao.data_fim, timezone.localdate())

    def test_aprovacao_bloqueada_pode_ser_regularizada_e_aprovada_depois(self):
        pessoa = self.criar_pessoa('Pessoa Regularizada', self.igreja_a)
        transferencia = self.criar_transferencia(pessoa, self.igreja_a, self.igreja_b)
        ocupacao = self.criar_ocupacao_ativa(pessoa, self.criar_cargo('Cargo Regularizar 17T1'))
        self.ativar_contexto(self.igreja_b)

        primeira = self.client.post(
            reverse('secretaria:aprovar_transferencia', args=[transferencia.pk]),
        )
        pessoa.refresh_from_db()
        transferencia.refresh_from_db()
        self.assertEqual(primeira.status_code, 302)
        self.assertEqual(pessoa.igreja_id, self.igreja_a.pk)
        self.assertEqual(transferencia.status, TransferenciaMembro.STATUS_AGUARDANDO)

        ocupacao.data_fim = timezone.localdate()
        ocupacao.save(update_fields=['data_fim'])

        segunda = self.client.post(
            reverse('secretaria:aprovar_transferencia', args=[transferencia.pk]),
        )
        pessoa.refresh_from_db()
        transferencia.refresh_from_db()
        ocupacao.refresh_from_db()
        self.assertEqual(segunda.status_code, 302)
        self.assertEqual(pessoa.igreja_id, self.igreja_b.pk)
        self.assertEqual(transferencia.status, TransferenciaMembro.STATUS_APROVADA)
        self.assertIsNotNone(ocupacao.data_fim)
        self.assertEqual(
            TransferenciaMembro.objects.filter(pk=transferencia.pk).count(),
            1,
        )

    def test_usuario_sem_atuacao_no_destino_nao_consulta_nem_altera_cargos_ao_aprovar(self):
        pessoa = self.criar_pessoa('Pessoa Sem Acesso Cargo', self.igreja_a)
        transferencia = self.criar_transferencia(pessoa, self.igreja_a, self.igreja_b)
        ocupacao = self.criar_ocupacao_ativa(pessoa, self.criar_cargo('Cargo Protegido 17T1'))
        self.ativar_contexto(self.igreja_a)  # origem, não destino (sem escopo de aprovação no destino)

        response = self.client.post(
            reverse('secretaria:aprovar_transferencia', args=[transferencia.pk]),
        )

        pessoa.refresh_from_db()
        transferencia.refresh_from_db()
        ocupacao.refresh_from_db()
        self.assertEqual(response.status_code, 404)
        self.assertEqual(pessoa.igreja_id, self.igreja_a.pk)
        self.assertEqual(transferencia.status, TransferenciaMembro.STATUS_AGUARDANDO)
        self.assertIsNone(ocupacao.data_fim)

    def test_cancelamento_e_recusa_preservados_com_ocupacao_ativa(self):
        pessoa_cancelar = self.criar_pessoa('Pessoa Cancela Cargo', self.igreja_a)
        transf_cancelar = self.criar_transferencia(pessoa_cancelar, self.igreja_a, self.igreja_b)
        ocup_cancelar = self.criar_ocupacao_ativa(pessoa_cancelar, self.criar_cargo('Cargo Cancela 17T1'))
        self.ativar_contexto(self.igreja_a)
        resp_cancelar = self.client.post(
            reverse('secretaria:cancelar_transferencia', args=[transf_cancelar.pk]),
        )
        transf_cancelar.refresh_from_db()
        ocup_cancelar.refresh_from_db()
        self.assertEqual(resp_cancelar.status_code, 302)
        self.assertEqual(transf_cancelar.status, TransferenciaMembro.STATUS_CANCELADA)
        self.assertIsNone(ocup_cancelar.data_fim)

        pessoa_recusar = self.criar_pessoa('Pessoa Recusa Cargo', self.igreja_a)
        transf_recusar = self.criar_transferencia(pessoa_recusar, self.igreja_a, self.igreja_b)
        ocup_recusar = self.criar_ocupacao_ativa(pessoa_recusar, self.criar_cargo('Cargo Recusa 17T1'))
        self.ativar_contexto(self.igreja_b)
        resp_recusar = self.client.post(
            reverse('secretaria:recusar_transferencia', args=[transf_recusar.pk]),
        )
        transf_recusar.refresh_from_db()
        ocup_recusar.refresh_from_db()
        self.assertEqual(resp_recusar.status_code, 302)
        self.assertEqual(transf_recusar.status, TransferenciaMembro.STATUS_RECUSADA)
        self.assertIsNone(ocup_recusar.data_fim)

    def test_policy_canonica_negar_ebd_mesmo_com_contexto(self):
        ebd_user = User.objects.create_user(username='superintendente-transferencia')
        ebd_group = Group.objects.get_or_create(name='Superintendente EBD')[0]
        ebd_user.groups.add(ebd_group)
        perfil = PerfilUsuario.objects.create(user=ebd_user, ministerio=self.ministerio)
        perfil.igrejas_permitidas.add(self.igreja_a)
        ebd_client = Client()
        ebd_client.force_login(ebd_user)
        session = ebd_client.session
        session['contexto_atuacao'] = f'pastor-local:igreja:{self.igreja_a.pk}'
        session['igreja_ativa_id'] = self.igreja_a.pk
        session.save()

        response = ebd_client.get(reverse('secretaria:lista_transferencias'))

        self.assertEqual(response.status_code, 403)

    def test_admin_ministerio_usa_escopo_organizacional_com_policy_canonica(self):
        self.igreja_a.tipo_igreja = 'sede'
        self.igreja_a.save(update_fields=['tipo_igreja'])
        admin_user = User.objects.create_user(username='admin-ministerio-transferencia')
        admin_group = Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0]
        admin_user.groups.add(admin_group)
        PerfilUsuario.objects.create(user=admin_user, ministerio=self.ministerio)
        admin_client = Client()
        admin_client.force_login(admin_user)
        session = admin_client.session
        session['contexto_atuacao'] = f'admin-ministerio:ministerio:{self.ministerio.pk}'
        session['igreja_ativa_id'] = self.igreja_a.pk
        session.save()

        with patch(
            'contas.contexto_atuacao.assinatura_esta_regular',
            return_value=True,
        ):
            response = admin_client.get(reverse('secretaria:lista_transferencias'))

        self.assertEqual(response.status_code, 200)

    def test_admin_ministerio_recebe_notificacao_se_policy_permitir_contexto_compativel(self):
        self.igreja_a.tipo_igreja = 'sede'
        self.igreja_a.save(update_fields=['tipo_igreja'])
        admin_user = User.objects.create_user(username='admin-notificacao-transferencia')
        admin_group = Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0]
        admin_user.groups.add(admin_group)
        PerfilUsuario.objects.create(user=admin_user, ministerio=self.ministerio)

        self.assertTrue(_pode_notificar_gestor(admin_user, self.igreja_b))

        Igreja.objects.filter(ministerio=self.ministerio).update(tipo_igreja='regional')
        self.assertFalse(_pode_notificar_gestor(admin_user, self.igreja_b))

    def test_portal_reflete_nova_igreja_sem_migrar_historico_financeiro(self):
        pessoa = self.criar_pessoa('Pessoa Transferida', self.igreja_a)
        transferencia = self.criar_transferencia(pessoa, self.igreja_a, self.igreja_b)
        receita = Receitas.objects.create(
            igreja=self.igreja_a,
            membro=pessoa,
            data=timezone.localdate(),
            valor=Decimal('42.00'),
        )
        self.ativar_contexto(self.igreja_b)
        response = self.client.post(
            reverse('secretaria:aprovar_transferencia', args=[transferencia.pk]),
        )
        self.assertEqual(response.status_code, 302)

        membro_user = User.objects.create_user(
            username='membro-transferido',
            email='membro-transferido@example.test',
        )
        membro_user.groups.add(self.member_group)
        perfil = PerfilUsuario.objects.create(user=membro_user, ministerio=self.ministerio)
        perfil.igrejas_permitidas.add(self.igreja_a, self.igreja_b)
        associar_pessoa_usuario_coerente(pessoa, membro_user, operador=operador_tecnico_pessoa_usuario_para_teste(using=(pessoa)._state.db))
        portal_client = Client()
        portal_client.force_login(membro_user)
        session = portal_client.session
        session['contexto_atuacao'] = f'membro:ministerio:{self.ministerio.pk}'
        session['igreja_ativa_id'] = self.igreja_a.pk
        session.save()

        portal = portal_client.get(reverse('secretaria:portal_membro'))

        self.assertEqual(portal.status_code, 200)
        self.assertEqual(portal.context['igreja_contexto'].pk, self.igreja_b.pk)
        receita.refresh_from_db()
        self.assertEqual(receita.igreja_id, self.igreja_a.pk)
        self.assertEqual(receita.membro_id, pessoa.pk)

    def test_post_sem_csrf_e_rejeitado(self):
        pessoa = self.criar_pessoa('Pessoa A', self.igreja_a)
        transferencia = self.criar_transferencia(pessoa, self.igreja_a, self.igreja_b)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        session = client.session
        session['contexto_atuacao'] = f'pastor-local:igreja:{self.igreja_b.pk}'
        session['igreja_ativa_id'] = self.igreja_b.pk
        session.save()

        response = client.post(
            reverse('secretaria:aprovar_transferencia', args=[transferencia.pk]),
        )

        self.assertEqual(response.status_code, 403)
        transferencia.refresh_from_db()
        self.assertEqual(transferencia.status, TransferenciaMembro.STATUS_AGUARDANDO)
