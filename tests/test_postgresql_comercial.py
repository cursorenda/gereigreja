"""P3.13: preparados, não homologados. Executar só no alvo descartável autorizado."""
from datetime import timedelta
from io import BytesIO
from threading import Barrier, Event, Lock, Thread
from time import monotonic, sleep
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import Group, Permission, User
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection, connections, transaction
from django.test import Client, TransactionTestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook

from contas.constants import ADMIN_MINISTERIO
from configuracao.models import (
    AlteracaoAssinaturaPaga, AssinaturaMinisterio, EventoStripeProcessado,
    HistoricoAssinatura, Igreja, Ministerio, PerfilUsuario, Plano,
)
from configuracao.services_assinatura import bloquear_ministerio_capacidade, salvar_pessoa_com_capacidade
from secretaria.models import Pessoa, StatusHistorico, StatusPessoa, TipoPessoa


class RollbackSintetico(Exception):
    pass


@skipUnless(connection.vendor == 'postgresql' and getattr(settings, 'P313_HOMOLOGACAO', False),
            'Exige cluster P3.13 autorizado; não executar em SQLite ou PostgreSQL operacional.')
class ComercialPostgreSQLTests(TransactionTestCase):
    def setUp(self):
        rede = self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('HTTP externo proibido')))
        self.addCleanup(rede.assert_not_called)
        self.enterContext(patch('configuracao.views.stripe.Invoice.list', return_value=SimpleNamespace(data=[])))
        self.user = User.objects.create_user(username='p313_sintetico')
        self.user.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        self.ministerio = Ministerio.objects.create(nome_fantasia='P313 sintético', ativo=True,
                                                   administrador_principal=self.user)
        self.ministerio.stripe_customer_id = 'cus_p313_ficticio'
        self.ministerio.save(update_fields=['stripe_customer_id'])
        PerfilUsuario.objects.create(user=self.user, ministerio=self.ministerio)
        self.igreja = self.ministerio.igrejas.get()
        self.plano = Plano.objects.create(codigo_plano='p313_pago', nome='crescimento', preco_mensal=90,
            limite_membros=1, limite_igrejas=1, stripe_price_id_mensal='price_p313_ficticio')
        self.assinatura = AssinaturaMinisterio.objects.create(ministerio=self.ministerio, plano=self.plano,
            status='ativa', data_inicio=timezone.now(), id_transacao_gateway='sub_p313_ficticia')
        self.ativo = StatusPessoa.objects.get_or_create(nome='Ativo')[0]
        self.inativo = StatusPessoa.objects.get_or_create(nome='Inativo')[0]
        self.tipo = TipoPessoa.objects.get_or_create(nome='Congregado')[0]
        self.client.force_login(self.user)
        self.client.post(reverse('contas:contexto_atuacao'),
                         {'chave': f'admin-ministerio:ministerio:{self.ministerio.pk}'})

    def pessoa(self, nome, status=None):
        return Pessoa(nome=nome, igreja=self.igreja, tipo_pessoa=self.tipo, status_pessoa=status or self.ativo)

    def incluir(self, nome):
        try:
            salvar_pessoa_com_capacidade(self.pessoa(nome))
            return 'incluiu'
        except ValidationError:
            return 'limite'

    def serializar(self, primeira, segunda, *, rollback=False, lock_proprio=True):
        """Espera comprovada no servidor, conexões independentes e saída limitada."""
        self.reter, self.liberar = Event(), Event()
        tentou = Event()
        resultados, pids, sql_locks, duracoes = {}, {}, {'a': [], 'b': []}, {}

        def ator(nome, operacao):
            conn = connections['default']
            try:
                with conn.cursor() as cursor:
                    cursor.execute('SELECT pg_backend_pid()')
                    pids[nome] = cursor.fetchone()[0]

                def observar(execute, sql, params, many, context):
                    if 'FOR UPDATE' in sql or 'FOR NO KEY UPDATE' in sql:
                        sql_locks[nome].append(sql)
                        if nome == 'b' and 'configuracao_ministerio' in sql:
                            tentou.set()
                    inicio = monotonic()
                    try:
                        return execute(sql, params, many, context)
                    finally:
                        if nome == 'b' and 'configuracao_ministerio' in sql and 'FOR UPDATE' in sql:
                            duracoes['espera_sql'] = max(duracoes.get('espera_sql', 0), monotonic() - inicio)

                with conn.execute_wrapper(observar):
                    if nome == 'a' and lock_proprio:
                        with transaction.atomic():
                            bloquear_ministerio_capacidade(pk=self.ministerio.pk)
                            valor = operacao()
                            self.reter.set()
                            if not self.liberar.wait(8):
                                raise AssertionError('Primeira transação não foi liberada')
                            if rollback:
                                raise RollbackSintetico()
                            resultados[nome] = valor
                    else:
                        resultados[nome] = operacao()
            except RollbackSintetico:
                resultados[nome] = 'rollback'
            except BaseException as exc:
                resultados[nome] = exc
            finally:
                conn.close()

        threads = [Thread(target=ator, args=('a', primeira), daemon=True),
                   Thread(target=ator, args=('b', segunda), daemon=True)]
        try:
            threads[0].start()
            self.assertTrue(self.reter.wait(5), 'Ator A não alcançou o ponto de retenção')
            threads[1].start()
            self.assertTrue(tentou.wait(4), 'Ator B não tentou o lock ministerial')
            limite = monotonic() + 3
            bloqueado = False
            while monotonic() < limite:
                with connection.cursor() as cursor:
                    cursor.execute('SELECT wait_event_type, pg_blocking_pids(pid) FROM pg_stat_activity WHERE pid = %s', [pids['b']])
                    estado = cursor.fetchone()
                if estado and estado[0] == 'Lock' and pids['a'] in estado[1]:
                    bloqueado = True
                    break
                sleep(0.02)
            self.assertTrue(bloqueado, 'Espera de lock não comprovada no PostgreSQL')
            self.liberar.wait(0.15)  # Janela de latência simulada, sem HTTP.
        finally:
            self.liberar.set()
            for thread in threads:
                if thread.ident is not None:
                    thread.join(12)
            self.assertFalse(any(t.is_alive() for t in threads), 'Ator não terminou dentro do timeout')
        self.assertEqual(len(set(pids.values())), 2)
        for nome, valor in resultados.items():
            if isinstance(valor, BaseException):
                raise AssertionError(f'Falha no ator {nome}: {valor!r}') from valor
        self.assertEqual(set(resultados), {'a', 'b'})
        self.assertGreaterEqual(duracoes['espera_sql'], 0.1)
        print(f"P313 {self._testMethodName}: espera SQL={duracoes['espera_sql']:.3f}s; backend A={pids['a']}, B={pids['b']}")
        return resultados, sql_locks

    def test_duas_inclusoes_disputam_ultima_vaga(self):
        resultados, _ = self.serializar(lambda: self.incluir('Primeira sintética'),
                                         lambda: self.incluir('Segunda sintética'))
        self.assertEqual(resultados, {'a': 'incluiu', 'b': 'limite'})
        self.assertEqual(Pessoa.objects.filter(igreja=self.igreja, status_pessoa=self.ativo).count(), 1)

    def test_ministerios_distintos_nao_compartilham_lock_ou_permissao(self):
        dono = User.objects.create_user(username='p313_outro_sintetico')
        dono.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        outro = Ministerio.objects.create(nome_fantasia='Outro P313', administrador_principal=dono, ativo=True)
        PerfilUsuario.objects.create(user=dono, ministerio=outro)
        igreja = outro.igrejas.get()
        AssinaturaMinisterio.objects.create(ministerio=outro, plano=self.plano,
                                            status='ativa', data_inicio=timezone.now())
        terminou, resultados = Event(), []

        def incluir_outro():
            conn = connections['default']
            try:
                pessoa = Pessoa(nome='Outro tenant sintético', igreja=igreja,
                                tipo_pessoa=self.tipo, status_pessoa=self.ativo)
                salvar_pessoa_com_capacidade(pessoa, user=dono)
                resultados.append(pessoa.pk)
            except BaseException as exc:
                resultados.append(exc)
            finally:
                conn.close()
                terminou.set()

        thread = Thread(target=incluir_outro, daemon=True)
        try:
            with transaction.atomic():
                bloquear_ministerio_capacidade(pk=self.ministerio.pk)
                self.assertEqual(self.incluir('Primeiro tenant sintético'), 'incluiu')
                thread.start()
                self.assertTrue(terminou.wait(3), 'Outro Ministério ficou bloqueado pelo primeiro')
        finally:
            if thread.ident is not None:
                thread.join(12)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(resultados), 1)
        if isinstance(resultados[0], BaseException):
            raise resultados[0]
        self.assertEqual(Pessoa.objects.filter(igreja__ministerio=outro, status_pessoa=self.ativo).count(), 1)
        self.assertEqual(Pessoa.objects.filter(igreja__ministerio=self.ministerio, status_pessoa=self.ativo).count(), 1)
        resposta = self.client.post(reverse('secretaria:alternar_status_membro', args=[resultados[0]]))
        self.assertEqual(resposta.status_code, 404)
        self.assertEqual(Pessoa.objects.get(pk=resultados[0]).status_pessoa_id, self.ativo.pk)

    def test_igrejas_concorrentes_respeitam_teto_ministerial(self):
        self.plano.limite_igrejas = 2
        self.plano.save(update_fields=['limite_igrejas'])

        def primeira_igreja():
            from configuracao.services_assinatura import ministerio_pode_criar_igreja
            self.assertTrue(ministerio_pode_criar_igreja(self.ministerio))
            return Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Última vaga sintética').pk

        resultados, _ = self.serializar(primeira_igreja, lambda: self.client.post(
            reverse('configuracao:adicionar_igreja'), {'nome_igreja': 'Excedente sintética'}))
        self.assertEqual(resultados['b'].status_code, 302)
        self.assertTrue(any('Limite de igrejas' in str(m) for m in resultados['b'].wsgi_request._messages))
        self.assertEqual(self.ministerio.igrejas.count(), 2)
        self.assertFalse(Igreja.objects.filter(nome_igreja='Excedente sintética').exists())

    def test_contratacao_reconta_inclusoes_apos_esperar_lock(self):
        self.plano.limite_membros = 2
        self.plano.save(update_fields=['limite_membros'])
        destino = Plano.objects.create(codigo_plano='p313_menor', nome='essencial',
            limite_membros=1, limite_igrejas=1, liberado_publicamente=True, contratacao_publica_liberada=True)

        def incluir_duas():
            self.assertEqual(self.incluir('Inclusão A sintética'), 'incluiu')
            self.assertEqual(self.incluir('Inclusão B sintética'), 'incluiu')

        resultados, _ = self.serializar(incluir_duas, lambda: self.client.post(
            reverse('configuracao:gerenciar_assinatura'), {'plano_id': destino.pk, 'ciclo_pagamento': 'mensal'}))
        self.assertEqual(resultados['b'].status_code, 302)
        self.assertTrue(any('Limite de pessoas ativas' in str(m) for m in resultados['b'].wsgi_request._messages))
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.plano_id, self.plano.pk)

    def test_reativacao_e_importacao_disputam_ultima_vaga(self):
        self.user.user_permissions.add(Permission.objects.get(
            content_type__app_label='secretaria', codename='add_pessoa'))
        pessoa = self.pessoa('Reativação sintética', self.inativo)
        pessoa.save()

        def reativar():
            atual = Pessoa.objects.get(pk=pessoa.pk)
            atual.status_pessoa_id = self.ativo.pk
            salvar_pessoa_com_capacidade(atual)

        def importar():
            wb, dados = Workbook(), BytesIO()
            wb.active.append(['coluna'] * 16)
            wb.active.append(['11144477735', 'Importação sintética', '', '', '01/01/2000', 'M',
                self.igreja.nome_igreja, self.ativo.nome, self.tipo.nome, '', '', '', 'São Paulo', 'SP', '', ''])
            wb.save(dados)
            wb.close()
            arquivo = SimpleUploadedFile('p313.xlsx', dados.getvalue(),
                content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            return self.client.post(reverse('secretaria:importar_pessoas'), {'arquivo': arquivo})

        resultados, _ = self.serializar(reativar, importar)
        self.assertContains(resultados['b'], 'Limite de pessoas ativas')
        pessoa.refresh_from_db()
        self.assertEqual(pessoa.status_pessoa_id, self.ativo.pk)
        self.assertFalse(Pessoa.objects.filter(nome='Importação sintética').exists())

    def test_alternancia_rele_pessoa_depois_do_lock_ministerial(self):
        pessoa = self.pessoa('Alternância sintética')
        pessoa.save()
        antes = StatusHistorico.objects.filter(membro_id=pessoa.pk).count()

        def inativar():
            atual = Pessoa.objects.get(pk=pessoa.pk)
            atual.status_pessoa_id = self.inativo.pk
            salvar_pessoa_com_capacidade(atual)

        resultados, locks = self.serializar(inativar, lambda: self.client.post(
            reverse('secretaria:alternar_status_membro', args=[pessoa.pk])))
        self.assertEqual(resultados['b'].status_code, 302)
        pessoa.refresh_from_db()
        self.assertEqual(pessoa.status_pessoa_id, self.ativo.pk)
        self.assertEqual(StatusHistorico.objects.filter(membro_id=pessoa.pk).count(), antes + 2)
        self.assertIn('configuracao_ministerio', locks['b'][0])
        self.assertTrue(any('secretaria_pessoa' in sql for sql in locks['b'][1:]))

    def test_rollback_libera_vaga_sem_historico_fantasma(self):
        resultados, _ = self.serializar(lambda: self.incluir('Revertida sintética'),
            lambda: self.incluir('Confirmada sintética'), rollback=True)
        self.assertEqual(resultados, {'a': 'rollback', 'b': 'incluiu'})
        self.assertFalse(Pessoa.objects.filter(nome='Revertida sintética').exists())
        confirmada = Pessoa.objects.get(nome='Confirmada sintética')
        self.assertEqual(StatusHistorico.objects.filter(membro_id=confirmada.pk).count(), 1)

    def test_webhook_duplicado_concorrente_preserva_um_pagamento(self):
        agora = timezone.now()
        evento = {'id': 'evt_p313_ficticio', 'type': 'invoice.paid', 'created': int(agora.timestamp()),
            'data': {'object': {'id': 'in_p313_ficticia', 'customer': self.ministerio.stripe_customer_id,
                'subscription': 'sub_p313_ficticia', 'amount_paid': 9000, 'currency': 'brl',
                'lines': {'data': [{'price': {'id': 'price_p313_ficticio'}, 'period': {
                    'start': int((agora - timedelta(days=1)).timestamp()),
                    'end': int((agora + timedelta(days=29)).timestamp())}}]}}}}

        def webhook():
            return Client().post(reverse('configuracao:stripe_webhook'), '{}',
                content_type='application/json', HTTP_STRIPE_SIGNATURE='ficticia')

        with patch('configuracao.views.stripe.Webhook.construct_event', return_value=evento):
            resultados, _ = self.serializar(webhook, webhook)
        self.assertEqual([resultados[k].status_code for k in ('a', 'b')], [200, 200])
        self.assertEqual(EventoStripeProcessado.objects.filter(evento_id=evento['id']).count(), 1)
        self.assertEqual(AlteracaoAssinaturaPaga.objects.filter(stripe_invoice_id='in_p313_ficticia').count(), 1)
        self.assertEqual(HistoricoAssinatura.objects.filter(stripe_invoice_id='in_p313_ficticia', valor=90).count(), 1)

    def test_duas_resolucoes_reconciliam_renovacao_paga_uma_vez(self):
        from configuracao.services_alteracoes_pagas import registrar_confirmacao_paga
        from configuracao.services_assinatura import (
            assinatura_esta_regular, obter_assinatura_ministerio, ministerio_pode_usar_modulo,
            ministerio_pode_adicionar_pessoa_ativa,
        )
        inicio = timezone.now().replace(microsecond=0) - timedelta(minutes=1)
        fim = inicio + timedelta(days=31)
        self.assinatura.ciclo_pagamento = 'mensal'
        self.assinatura.data_inicio = inicio - timedelta(days=30)
        self.assinatura.data_fim = inicio
        self.assinatura.save(update_fields=['ciclo_pagamento', 'data_inicio', 'data_fim'])
        self.plano.permite_modulo_secretaria = True
        self.plano.permite_modulo_agenda = False
        self.plano.save(update_fields=['permite_modulo_secretaria', 'permite_modulo_agenda'])
        self.pessoa('Pessoa no limite').save()
        outro = Ministerio.objects.create(nome_fantasia='Tenant alheio à renovação', ativo=True,
            administrador_principal=User.objects.create_user(username='outro-renovacao-concorrente'))
        outro_antes = Ministerio.objects.filter(pk=outro.pk).values().get()
        grupos = list(self.user.groups.order_by('pk').values_list('pk', flat=True))
        with patch('configuracao.services_alteracoes_pagas.timezone.now', return_value=inicio - timedelta(seconds=1)):
            alteracao = registrar_confirmacao_paga(ministerio_id=self.ministerio.pk,
                plano_id=self.plano.pk, invoice_id='in_renovacao_concorrente',
                subscription_id=self.assinatura.id_transacao_gateway,
                customer_id=self.ministerio.stripe_customer_id, valor_minor=9000, moeda='brl',
                ciclo='mensal', periodo_inicio=inicio, periodo_fim=fim)
        self.assertEqual(alteracao.estado_ativacao, 'pendente')
        historico = list(HistoricoAssinatura.objects.filter(ministerio=self.ministerio).values())
        ativacoes, mutex = [], Lock()

        def resolver():
            conn = connections['default']
            def observar(execute, sql, params, many, context):
                if (sql.lstrip().upper().startswith('UPDATE')
                        and 'configuracao_alteracaoassinaturapaga' in sql
                        and 'ativada' in (params or ())):
                    with mutex:
                        ativacoes.append(conn.connection.get_backend_pid())
                return execute(sql, params, many, context)
            with conn.execute_wrapper(observar):
                tenant = Ministerio.objects.get(pk=self.ministerio.pk)
                regular = assinatura_esta_regular(obter_assinatura_ministerio(tenant), tenant)
                assinatura = obter_assinatura_ministerio(tenant)
                return (regular, assinatura.data_inicio, assinatura.data_fim,
                    ministerio_pode_usar_modulo(tenant, 'secretaria'),
                    ministerio_pode_usar_modulo(tenant, 'agenda'),
                    ministerio_pode_adicionar_pessoa_ativa(tenant))

        resultados, locks = self.serializar(resolver, resolver)
        esperado = (True, inicio, fim, True, False, False)
        self.assertEqual(resultados, {'a': esperado, 'b': esperado})
        self.assertEqual(len(ativacoes), 1)
        self.assertTrue(all('configuracao_ministerio' in locks[nome][0] for nome in ('a', 'b')))
        alteracao.refresh_from_db()
        self.assertEqual(alteracao.estado_ativacao, 'ativada')
        self.assertEqual(list(HistoricoAssinatura.objects.filter(ministerio=self.ministerio).values()), historico)
        self.assertEqual(HistoricoAssinatura.objects.filter(stripe_invoice_id='in_renovacao_concorrente').count(), 1)
        self.assertEqual(Ministerio.objects.filter(pk=outro.pk).values().get(), outro_antes)
        self.assertFalse(outro.alteracoes_pagas.exists())
        self.assertEqual(list(self.user.groups.order_by('pk').values_list('pk', flat=True)), grupos)

    def test_latencia_stripe_mock_nao_bloqueia_inclusao(self):
        iniciou, liberar, incluiu = Event(), Event(), Event()
        resultados = {}

        def lento(*args, **kwargs):
            self.assertFalse(connections['default'].in_atomic_block)
            iniciou.set()
            if not liberar.wait(8):
                raise AssertionError('Mock Stripe não foi liberado')
            return {'metadata': {}}

        def consultar():
            try:
                resultados['consulta'] = self.client.get(reverse('configuracao:gerenciar_assinatura'),
                    {'status': 'success', 'session_id': 'cs_p313_lenta'})
            except BaseException as exc:
                resultados['consulta'] = exc
            finally:
                connections['default'].close()

        def incluir():
            try:
                resultados['inclusao'] = self.incluir('Durante Stripe sintética')
            except BaseException as exc:
                resultados['inclusao'] = exc
            finally:
                connections['default'].close()
                incluiu.set()

        threads = [Thread(target=consultar, daemon=True), Thread(target=incluir, daemon=True)]
        with patch('configuracao.views.stripe.checkout.Session.retrieve', side_effect=lento):
            try:
                threads[0].start()
                self.assertTrue(iniciou.wait(5))
                threads[1].start()
                self.assertTrue(incluiu.wait(3), 'Inclusão ficou bloqueada pelo HTTP Stripe')
                self.assertEqual(resultados['inclusao'], 'incluiu')
            finally:
                liberar.set()
                for thread in threads:
                    if thread.ident is not None:
                        thread.join(12)
        self.assertFalse(any(t.is_alive() for t in threads))
        self.assertEqual(resultados['consulta'].status_code, 200)
        self.assertEqual(Pessoa.objects.filter(nome='Durante Stripe sintética').count(), 1)

    def preparar_checkout_pago(self):
        self.assinatura.delete()
        self.plano.liberado_publicamente = True
        self.plano.contratacao_publica_liberada = True
        self.plano.save(update_fields=['liberado_publicamente', 'contratacao_publica_liberada'])
        self.enterContext(patch('stripe.Customer.retrieve', return_value={
            'id': self.ministerio.stripe_customer_id, 'metadata': {'ministerio_id': str(self.ministerio.pk)}}))
        self.enterContext(patch('stripe.Subscription.list', return_value={'data': [], 'has_more': False}))
        self.enterContext(patch('stripe.Invoice.list', return_value={'data': [], 'has_more': False}))
        self.enterContext(patch('stripe.checkout.Session.list', return_value={'data': [], 'has_more': False}))

    def test_duas_requisicoes_mesma_intencao_compartilham_post_idempotente(self):
        self.preparar_checkout_pago()
        barreira, mutex = Barrier(2), Lock()
        parametros, objetos, resultados = [], {}, []

        def criar(**kwargs):
            self.assertFalse(connections['default'].in_atomic_block)
            with mutex:
                parametros.append(kwargs)
                sessao = objetos.setdefault(kwargs['idempotency_key'], {
                    'id': 'cs_p314_unica', 'customer': self.ministerio.stripe_customer_id,
                    'mode': 'subscription', 'status': 'open', 'url': 'https://checkout.stripe.com/c/pay/p314',
                    'metadata': kwargs['metadata']})
            barreira.wait(5)
            return sessao

        clientes = [Client(), Client()]
        for cliente in clientes:
            cliente.force_login(self.user)

        def contratar(cliente):
            try:
                resposta = cliente.post(reverse('configuracao:gerenciar_assinatura'),
                    {'plano_id': self.plano.pk, 'ciclo_pagamento': 'mensal'})
                resultados.append(resposta)
            except BaseException as exc:
                resultados.append(exc)
            finally:
                connections['default'].close()

        threads = [Thread(target=contratar, args=(cliente,), daemon=True) for cliente in clientes]
        with patch('stripe.checkout.Session.create', side_effect=criar):
            try:
                for thread in threads:
                    thread.start()
                for thread in threads:
                    thread.join(12)
            finally:
                barreira.abort()
        self.assertFalse(any(t.is_alive() for t in threads))
        self.assertEqual(len(parametros), 2)
        self.assertEqual(parametros[0], parametros[1])
        self.assertEqual(len(objetos), 1)
        self.assertEqual(AlteracaoAssinaturaPaga.objects.count(), 1)
        self.assertEqual(AlteracaoAssinaturaPaga.objects.get().stripe_checkout_id, 'cs_p314_unica')
        self.assertFalse(HistoricoAssinatura.objects.exists())
        self.assertFalse(AssinaturaMinisterio.objects.exists())
        for resposta in resultados:
            self.assertEqual(resposta.status_code, 302)
            self.assertEqual(resposta['Location'], 'https://checkout.stripe.com/c/pay/p314')

    def test_webhook_conclui_enquanto_resposta_checkout_ainda_esta_pendente(self):
        self.preparar_checkout_pago()
        iniciou, liberar = Event(), Event()
        remoto, resultado = {}, []

        def criar(**kwargs):
            self.assertFalse(connections['default'].in_atomic_block)
            remoto.update(id='cs_p314_webhook', customer=self.ministerio.stripe_customer_id,
                mode='subscription', status='open', url='https://checkout.stripe.com/c/pay/p314',
                metadata=kwargs['metadata'])
            iniciou.set()
            if not liberar.wait(8):
                raise AssertionError('HTTP não liberado')
            return dict(remoto)

        def contratar():
            try:
                resultado.append(self.client.post(reverse('configuracao:gerenciar_assinatura'),
                    {'plano_id': self.plano.pk, 'ciclo_pagamento': 'mensal'}))
            finally:
                connections['default'].close()

        thread = Thread(target=contratar, daemon=True)
        with patch('stripe.checkout.Session.create', side_effect=criar):
            try:
                thread.start()
                self.assertTrue(iniciou.wait(5))
                agora = timezone.now()
                pago = remoto | {'status': 'complete', 'payment_status': 'paid', 'amount_total': 9000,
                    'currency': 'brl', 'invoice': 'in_p314_webhook', 'subscription': {
                        'id': 'sub_p314_webhook', 'status': 'active', 'items': {'data': [{
                            'current_period_start': int(agora.timestamp()),
                            'current_period_end': int((agora + timedelta(days=30)).timestamp())}]}}}
                evento = {'id': 'evt_p314_webhook', 'type': 'checkout.session.completed',
                    'created': int(agora.timestamp()), 'data': {'object': pago}}
                with patch('stripe.Webhook.construct_event', return_value=evento):
                    resposta = Client().post(reverse('configuracao:stripe_webhook'), '{}',
                        content_type='application/json', HTTP_STRIPE_SIGNATURE='ficticia')
                self.assertEqual(resposta.status_code, 200)
                self.assertEqual(AlteracaoAssinaturaPaga.objects.get().estado_ativacao, 'ativada')
            finally:
                liberar.set()
                thread.join(12)
        self.assertFalse(thread.is_alive())
        self.assertEqual(resultado[0].status_code, 302)
        self.assertEqual(HistoricoAssinatura.objects.filter(stripe_invoice_id='in_p314_webhook').count(), 1)
