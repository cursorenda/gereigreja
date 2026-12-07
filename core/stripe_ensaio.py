"""Correlação exclusiva da homologação. Nunca importar no webhook produtivo."""
from dataclasses import dataclass
from decimal import Decimal
import re
from urllib.parse import parse_qsl

from .stripe_homologacao import HomologacaoRecusada, EventoForaEnsaio, CorrelacaoPendente, API_VERSION


def catalogo_sintetico(run_id, price_id):
    """Receita local explícita; não cria nem altera objetos locais/remotos."""
    if not re.fullmatch(r'[a-f0-9]{12}', run_id) or not re.fullmatch(r'price_[A-Za-z0-9_]+', price_id):
        raise HomologacaoRecusada('Identificadores do catálogo sintético inválidos.')
    return dict(codigo_plano='p315d_' + run_id, nome='crescimento', preco_mensal=Decimal('10.00'),
        preco_anual=Decimal('0.00'), stripe_price_id_mensal=price_id, stripe_price_id_anual=None,
        limite_membros=2, limite_igrejas=1, ativo=True, is_visible=True,
        liberado_publicamente=True, contratacao_publica_liberada=True, ordem_liberacao=1,
        permite_modulo_secretaria=True, permite_modulo_agenda=False, permite_modulo_eventos=False,
        permite_modulo_escola_biblica=False, permite_modulo_financeiro=False,
        permite_modulo_comunicacao=False, permite_suporte_tickets=False, suporte_prioritario=False)


def _id(valor):
    return valor.get('id') if isinstance(valor, dict) else valor


def _formulario(dados, prefixo=''):
    if not isinstance(dados, (dict, list)):
        return {prefixo: str(dados)}
    resultado = {}
    itens = dados.items() if isinstance(dados, dict) else enumerate(dados)
    for chave, valor in itens:
        nome = f'{prefixo}[{chave}]' if prefixo else str(chave)
        resultado.update(_formulario(valor, nome))
    return resultado


@dataclass(frozen=True)
class EscopoEnsaio:
    run_id: str
    conta: str
    ministerio_id: int
    plano_id: int
    price_id: str
    recorrente: bool = False
    invoice_inicial_apenas: bool = False

    def __post_init__(self):
        if (not re.fullmatch(r'[a-f0-9]{12}', self.run_id)
                or not re.fullmatch(r'acct_[A-Za-z0-9]+', self.conta)
                or not re.fullmatch(r'price_[A-Za-z0-9_]+', self.price_id)
                or type(self.ministerio_id) is not int or self.ministerio_id <= 0
                or type(self.plano_id) is not int or self.plano_id <= 0):
            raise HomologacaoRecusada('Escopo do ensaio inválido.')
        if type(self.recorrente) is not bool:
            raise HomologacaoRecusada('Modalidade do ensaio inválida.')
        if type(self.invoice_inicial_apenas) is not bool or (self.invoice_inicial_apenas and (
                not self.recorrente or self.run_id != '2b6ec7637706' or self.ministerio_id != 1
                or self.plano_id != 2 or self.price_id != 'price_1UhxGQAnZfni1bcXJM9d92jm')):
            raise HomologacaoRecusada('Recepção inicial fora do alvo autorizado.')
        if self.recorrente and (self.run_id == 'a63388b04844'
                or self.conta != 'acct_1RgbCBAnZfni1bcX'):
            raise HomologacaoRecusada('Ensaio recorrente fora do alvo independente autorizado.')

    def _recusar_c3(self, *identificadores):
        if self.recorrente and any(isinstance(valor, str) and valor in {
                'cus_VjduSuvUE2bUt2', 'sub_1UiAgbAnZfni1bcXtGk6llsx',
                'in_1UiAgZAnZfni1bcXy5FzJDzB', 'pi_3UiAgZAnZfni1bcX1IXTgTmS'
                } for valor in identificadores):
            raise HomologacaoRecusada('Identificador reservado à C3.')

    def validar_recorrencia(self, consultar=None):
        """Atesta fixture existente; só SELECTs e GETs injetados, sem provisionar.

        A intenção pode aguardar a reentrega assinada da Invoice inicial real.
        Nenhum pagamento ou direito é fabricado para completar antecedentes.
        """
        from configuracao.models import AssinaturaMinisterio, HistoricoAssinatura
        from configuracao.services_assinatura import erros_capacidade_plano
        if not self.recorrente:
            raise HomologacaoRecusada('Modo recorrente não selecionado.')
        intent, customer = self._intencao()
        ministerio, plano = intent.ministerio, intent.plano_solicitado
        self._recusar_c3(customer, intent.stripe_subscription_id, intent.stripe_invoice_id)
        if (not ministerio.ativo or ministerio.is_demo
                or not ministerio.nome_fantasia.startswith('P315D ' + self.run_id)
                or any(getattr(plano, k) != v for k, v in catalogo_sintetico(self.run_id, self.price_id).items())
                or erros_capacidade_plano(ministerio, plano)
                or not re.fullmatch(r'cus_[A-Za-z0-9_]+', customer)
                or not re.fullmatch(r'sub_[A-Za-z0-9_]+', intent.stripe_subscription_id or '')
                or not re.fullmatch(r'in_[A-Za-z0-9_]+', intent.stripe_invoice_id or '')
                or intent.estado_pagamento not in {'aguardando', 'confirmado'}
                or intent.estado_sincronizacao == 'excecao'):
            raise HomologacaoRecusada('Fixture recorrente incompleta ou incompatível.')
        assinatura = AssinaturaMinisterio.objects.filter(ministerio=ministerio).first()
        if assinatura and (assinatura.plano_id != plano.pk
                or assinatura.id_transacao_gateway != intent.stripe_subscription_id
                or assinatura.ciclo_pagamento != 'mensal' or assinatura.status == 'cancelada'):
            raise HomologacaoRecusada('Assinatura local não corresponde à recorrência.')
        if assinatura and intent.estado_pagamento != 'confirmado':
            raise HomologacaoRecusada('Assinatura local sem antecedente de pagamento confirmado.')
        if intent.estado_pagamento == 'confirmado' and (
                intent.valor_minor != 1000 or intent.moeda != 'brl'
                or not intent.periodo_inicio or not intent.periodo_fim
                or HistoricoAssinatura.objects.filter(ministerio=ministerio,
                    alteracao_paga=intent, stripe_invoice_id=intent.stripe_invoice_id,
                    status='paga', valor=10, plano_id=plano.pk,
                    data_inicio=intent.periodo_inicio, data_fim=intent.periodo_fim).count() != 1):
            raise HomologacaoRecusada('Histórico inicial confirmado não comprovado.')
        if (ministerio.alteracoes_pagas.exclude(stripe_subscription_id__in=['', intent.stripe_subscription_id]).exists()
                or ministerio.alteracoes_pagas.exclude(stripe_customer_id__in=['', customer]).exists()):
            raise HomologacaoRecusada('Outros vínculos financeiros impedem o ensaio exclusivo.')
        if consultar is None:
            return
        remoto = consultar('/v1/customers/' + customer)
        sub = consultar('/v1/subscriptions/' + intent.stripe_subscription_id)
        invoice = consultar('/v1/invoices/' + intent.stripe_invoice_id)
        for objeto, tipo, ident in ((remoto, 'customer', customer),
                (sub, 'subscription', intent.stripe_subscription_id),
                (invoice, 'invoice', intent.stripe_invoice_id)):
            if (objeto.get('object') != tipo or objeto.get('id') != ident
                    or objeto.get('livemode') is not False):
                raise HomologacaoRecusada('Objeto remoto divergente ou fora de Test Mode.')
        clock = _id(remoto.get('test_clock'))
        if (not isinstance(clock, str) or not re.fullmatch(r'clock_[A-Za-z0-9_]+', clock)
                or _id(sub.get('test_clock')) != clock
                or _id(sub.get('customer')) != customer
                or _id(invoice.get('customer')) != customer
                or sub.get('status') not in {'active', 'past_due', 'unpaid'}
                or (remoto.get('metadata') or {}).get('run_id') != self.run_id
                or (sub.get('metadata') or {}).get('run_id') != self.run_id):
            raise HomologacaoRecusada('Clock, Customer, RUN_ID ou Subscription não comprovados.')
        self._metadata(sub.get('metadata') or {}, intent, obrigatoria=True)
        itens = (sub.get('items') or {}).get('data') or []
        linhas = (invoice.get('lines') or {}).get('data') or []
        detalhes = (invoice.get('parent') or {}).get('subscription_details') or {}
        antigo, novo = _id(invoice.get('subscription')), _id(detalhes.get('subscription'))
        if (antigo and novo and antigo != novo) or (antigo or novo) != sub['id']:
            raise HomologacaoRecusada('Invoice não pertence à Subscription autorizada.')
        if (len(itens) != 1 or _id(itens[0].get('price')) != self.price_id
                or len(linhas) != 1 or invoice.get('status') != 'paid'
                or invoice.get('currency') != 'brl' or type(invoice.get('amount_paid')) is not int
                or invoice['amount_paid'] != 1000):
            raise HomologacaoRecusada('Invoice inicial ou itens incompatíveis com o ensaio.')
        linha = linhas[0]
        price = _id(linha.get('price')) or ((linha.get('pricing') or {}).get('price_details') or {}).get('price')
        periodo = linha.get('period') or {}
        if (price != self.price_id or linha.get('proration')
                or ((linha.get('parent') or {}).get('subscription_item_details') or {}).get('proration')
                or type(periodo.get('start')) is not int or type(periodo.get('end')) is not int
                or periodo['start'] >= periodo['end']):
            raise HomologacaoRecusada('Price ou período da Invoice não comprovado.')
        if intent.estado_pagamento == 'confirmado' and (
                intent.valor_minor != invoice['amount_paid'] or intent.moeda != invoice['currency']
                or not intent.periodo_inicio or not intent.periodo_fim
                or int(intent.periodo_inicio.timestamp()) != periodo['start']
                or int(intent.periodo_fim.timestamp()) != periodo['end']):
            raise HomologacaoRecusada('Pagamento remoto diverge dos antecedentes locais.')
        atual, customer_atual = self._intencao()
        if (customer_atual != customer or atual.pk != intent.pk
                or atual.stripe_subscription_id != sub['id'] or atual.stripe_invoice_id != invoice['id']):
            raise HomologacaoRecusada('Fixture mudou durante a atestação remota.')
        self.validar_recorrencia()

    def vincular_recorrencia(self, consultar):
        """Somente vínculos comprovados por GET autenticado; nunca pagamento/direitos.

        O lançador atesta conta e banco antes desta operação. Rede fora dos locks;
        Ministério precede intenção, com revalidação local dentro da transação.
        """
        from copy import deepcopy
        from django.db import transaction
        from configuracao.models import Ministerio, AlteracaoAssinaturaPaga, AssinaturaMinisterio, HistoricoAssinatura
        from configuracao.services_contratacao_stripe import exigir_http_sem_transacao
        from configuracao.services_assinatura import erros_capacidade_plano
        customer = 'cus_VkGyNAXZ9fw4pK'
        subscription = 'sub_1UimuRAnZfni1bcXifrLMMOV'
        invoice_id = 'in_1UimuRAnZfni1bcX1T3CJmuv'
        clock = 'clock_1UimHiAnZfni1bcXmztXx58D'
        if (not self.recorrente or self.run_id != '2b6ec7637706'
                or self.conta != 'acct_1RgbCBAnZfni1bcX' or self.ministerio_id != 1
                or self.plano_id != 2 or self.price_id != 'price_1UhxGQAnZfni1bcXJM9d92jm'):
            raise HomologacaoRecusada('Vinculação fora do alvo autorizado.')

        def validar_local(intent, ministerio):
            self._validar_intencao(intent)
            req = intent.requisicao_checkout
            if (intent.pk != 1 or req.get('ensaio') != self._marca(1)
                    or not isinstance(req.get('session_params'), dict)
                    or not ministerio.ativo or ministerio.is_demo
                    or ministerio.nome_fantasia != 'P315D 2b6ec7637706 — Renovação C4'
                    or any(getattr(intent.plano_solicitado, k) != v
                           for k, v in catalogo_sintetico(self.run_id, self.price_id).items())
                    or erros_capacidade_plano(ministerio, intent.plano_solicitado)
                    or intent.estado_pagamento != 'aguardando' or intent.estado_ativacao != 'pendente'
                    or intent.estado_sincronizacao != 'pendente'
                    or intent.valor_minor is not None or intent.periodo_inicio is not None
                    or intent.periodo_fim is not None or intent.ativado_em is not None
                    or AssinaturaMinisterio.objects.filter(ministerio_id=1).exists()
                    or HistoricoAssinatura.objects.filter(ministerio_id=1).exists()
                    or AlteracaoAssinaturaPaga.objects.filter(ministerio_id=1).exclude(pk=1).exists()):
                raise HomologacaoRecusada('Antecedentes locais incompatíveis com vinculação.')
            for atual, esperado in ((ministerio.stripe_customer_id, customer),
                    (intent.stripe_customer_id, customer), (req['session_params'].get('customer'), customer),
                    (intent.stripe_subscription_id, subscription), (intent.stripe_invoice_id, invoice_id)):
                if atual not in (None, '', esperado):
                    raise HomologacaoRecusada('Vínculo anterior divergente; não sobrescrever.')

        intent = AlteracaoAssinaturaPaga.objects.select_related('ministerio', 'plano_solicitado').get(pk=1)
        validar_local(intent, intent.ministerio)
        exigir_http_sem_transacao()
        remoto = consultar('/v1/customers/' + customer)
        sub = consultar('/v1/subscriptions/' + subscription)
        invoice = consultar('/v1/invoices/' + invoice_id)
        for obj, tipo, ident in ((remoto, 'customer', customer), (sub, 'subscription', subscription),
                                 (invoice, 'invoice', invoice_id)):
            if obj.get('object') != tipo or obj.get('id') != ident or obj.get('livemode') is not False:
                raise HomologacaoRecusada('Objeto remoto fora do alvo Test Mode.')
        self._metadata(sub.get('metadata') or {}, intent, obrigatoria=True)
        details = (invoice.get('parent') or {}).get('subscription_details') or {}
        self._metadata(details.get('metadata') or {}, intent, obrigatoria=True)
        items = sub.get('items') or {}
        lines = invoice.get('lines') or {}
        if (remoto.get('metadata', {}).get('run_id') != self.run_id
                or str(remoto.get('metadata', {}).get('ministerio_id')) != '1'
                or sub.get('metadata', {}).get('run_id') != self.run_id
                or details.get('metadata', {}).get('run_id') != self.run_id
                or any(_id(obj.get('test_clock')) != clock for obj in (remoto, sub, invoice))
                or any(_id(obj.get('customer')) != customer for obj in (sub, invoice))
                or _id(details.get('subscription')) != subscription
                or invoice.get('subscription') not in (None, subscription)
                or _id(sub.get('latest_invoice')) != invoice_id
                or sub.get('status') != 'active' or sub.get('collection_method') != 'charge_automatically'
                or sub.get('cancel_at_period_end') is not False or sub.get('canceled_at') is not None
                or sub.get('ended_at') is not None or sub.get('trial_end') is not None
                or invoice.get('status') != 'paid' or invoice.get('billing_reason') != 'subscription_create'
                or invoice.get('amount_paid') != 1000 or invoice.get('amount_due') != 1000
                or invoice.get('amount_remaining') != 0 or invoice.get('currency') != 'brl'
                or items.get('has_more') is not False or lines.get('has_more') is not False
                or len(items.get('data', [])) != 1 or len(lines.get('data', [])) != 1):
            raise HomologacaoRecusada('Vínculos, estado ou paginação remotos incompatíveis.')
        item, linha = items['data'][0], lines['data'][0]
        self._metadata(linha.get('metadata') or {}, intent, obrigatoria=True)
        price = _id(linha.get('price')) or ((linha.get('pricing') or {}).get('price_details') or {}).get('price')
        proration = linha.get('proration', ((linha.get('parent') or {}).get('subscription_item_details') or {}).get('proration'))
        if ((linha.get('metadata') or {}).get('run_id') != self.run_id
                or _id(item.get('price')) != self.price_id or price != self.price_id
                or item.get('quantity') != 1 or linha.get('quantity') != 1
                or type(item.get('quantity')) is not int or type(linha.get('quantity')) is not int
                or linha.get('amount') != 1000 or linha.get('currency') != 'brl'
                or proration is not False
                or linha.get('period') != {'start': 1793534400, 'end': 1796126400}
                or item.get('current_period_start') != 1793534400
                or item.get('current_period_end') != 1796126400
                or sub.get('billing_cycle_anchor') != 1793534400):
            raise HomologacaoRecusada('Price, quantidade, valor ou período incompatível.')
        for obj in (sub, invoice):
            if obj.get('discounts') or obj.get('default_tax_rates') or (obj.get('automatic_tax') or {}).get('enabled') is not False:
                raise HomologacaoRecusada('Descontos ou tributação fora do ensaio autorizado.')
        with transaction.atomic():
            ministerio = Ministerio.objects.select_for_update().get(pk=1)
            intent = AlteracaoAssinaturaPaga.objects.select_for_update(of=('self',)).select_related('plano_solicitado').get(pk=1)
            validar_local(intent, ministerio)
            if Ministerio.objects.filter(stripe_customer_id=customer).exclude(pk=1).exists():
                raise HomologacaoRecusada('Customer já associado a outro Ministério.')
            req = deepcopy(intent.requisicao_checkout)
            req['session_params']['customer'] = customer
            ministerio.stripe_customer_id = customer
            ministerio.save(update_fields=['stripe_customer_id'])
            intent.stripe_customer_id = customer
            intent.stripe_subscription_id = subscription
            intent.stripe_invoice_id = invoice_id
            intent.requisicao_checkout = req
            intent.save(update_fields=['stripe_customer_id', 'stripe_subscription_id', 'stripe_invoice_id',
                                       'requisicao_checkout', 'atualizado_em'])
            self.validar_recorrencia()
        return {'run_id': self.run_id, 'intencao_id': 1, 'estado_pagamento': 'aguardando',
                'customer': customer, 'subscription': subscription, 'invoice': invoice_id}

    def _marca(self, intent_id):
        return {'run_id': self.run_id, 'conta': self.conta, 'ministerio_id': self.ministerio_id,
                'plano_id': self.plano_id, 'price_id': self.price_id, 'intencao_id': intent_id}

    def validar_inicio(self):
        from configuracao.models import Ministerio, Plano, AssinaturaMinisterio
        from configuracao.services_assinatura import erros_capacidade_plano
        ministerio = Ministerio.objects.get(pk=self.ministerio_id)
        plano = Plano.objects.get(pk=self.plano_id)
        receita = catalogo_sintetico(self.run_id, self.price_id)
        if (not ministerio.ativo or ministerio.is_demo or ministerio.stripe_customer_id
                or not ministerio.nome_fantasia.startswith('P315D ' + self.run_id)
                or ministerio.alteracoes_pagas.exists()
                or AssinaturaMinisterio.objects.filter(ministerio=ministerio).exists()
                or any(getattr(plano, k) != v for k, v in receita.items())
                or erros_capacidade_plano(ministerio, plano)):
            raise HomologacaoRecusada('Fixture inicial não corresponde ao ensaio autorizado.')

    def validar_price_remoto(self, price):
        from configuracao.models import Plano
        plano = Plano.objects.get(pk=self.plano_id)
        recurring = price.get('recurring') or {}
        if (price.get('object') != 'price' or price.get('id') != self.price_id
                or price.get('livemode') is not False or price.get('active') is not True
                or price.get('type') != 'recurring' or price.get('currency') != 'brl'
                or price.get('billing_scheme') != 'per_unit'
                or type(price.get('unit_amount')) is not int or price['unit_amount'] != 1000
                or recurring.get('interval') != 'month' or recurring.get('interval_count') != 1
                or recurring.get('usage_type') != 'licensed' or recurring.get('trial_period_days')
                or price.get('transform_quantity') or price.get('custom_unit_amount')
                or not plano.stripe_product_id or _id(price.get('product')) != plano.stripe_product_id):
            raise HomologacaoRecusada('Price remoto não corresponde ao catálogo de teste aprovado.')

    def _validar_intencao(self, intent):
        if (intent.ministerio_id != self.ministerio_id or intent.plano_solicitado_id != self.plano_id
                or intent.ciclo_pagamento != 'mensal'
                or intent.requisicao_checkout.get('price') != self.price_id
                or intent.plano_solicitado.stripe_price_id_mensal != self.price_id):
            raise HomologacaoRecusada('Intenção ou Price fora do ensaio.')

    def preparar_envio(self, method, caminho, headers, dados):
        """Grava só a marca do ensaio no JSON existente, antes do HTTP.

        Não altera parâmetros Stripe, assinatura, pagamento ou política financeira.
        Ministério precede intenção; a transação termina antes do transporte.
        """
        from django.db import transaction
        if self.recorrente:
            raise HomologacaoRecusada('Modo recorrente não autoriza escritas Stripe pela aplicação.')
        from configuracao.models import AlteracaoAssinaturaPaga
        from configuracao.services_assinatura import bloquear_ministerio_capacidade
        from configuracao.services_contratacao_stripe import exigir_http_sem_transacao
        exigir_http_sem_transacao()
        if method.lower() != 'post' or caminho not in ('/v1/customers', '/v1/checkout/sessions'):
            raise HomologacaoRecusada('Escrita fora da primeira contratação do ensaio.')
        tipo = 'customer' if caminho == '/v1/customers' else 'checkout'
        chave = {k.lower(): v for k, v in headers.items()}.get('idempotency-key', '')
        match = re.fullmatch(r'gi-' + tipo + r'-(\d+)-(\d+)', chave)
        if not match:
            raise HomologacaoRecusada('Tentativa sem identidade idempotente comprovada.')
        if isinstance(dados, (str, bytes)):
            pares = parse_qsl(dados.decode() if isinstance(dados, bytes) else dados, keep_blank_values=True)
            if len(dict(pares)) != len(pares):
                raise HomologacaoRecusada('Parâmetros repetidos no ensaio.')
            recebido = dict(pares)
        else:
            recebido = _formulario(dados)
        with transaction.atomic():
            bloquear_ministerio_capacidade(pk=self.ministerio_id)
            intent = AlteracaoAssinaturaPaga.objects.select_for_update(of=('self',)).get(
                pk=int(match[1]), ministerio_id=self.ministerio_id)
            self._validar_intencao(intent)
            req = intent.requisicao_checkout
            if (chave != req.get('idempotency_keys', {}).get(tipo)
                    or recebido != _formulario(req.get(tipo.replace('checkout', 'session') + '_params', {}))):
                raise HomologacaoRecusada('Parâmetros divergem da intenção persistida.')
            marca = self._marca(intent.pk)
            if req.get('ensaio') not in (None, marca):
                raise HomologacaoRecusada('Intenção pertence a outro ensaio.')
            if AlteracaoAssinaturaPaga.objects.filter(ministerio_id=self.ministerio_id,
                    requisicao_checkout__ensaio__run_id=self.run_id).exclude(pk=intent.pk).exists():
                raise HomologacaoRecusada('Já existe outra intenção neste ensaio.')
            if 'ensaio' not in req:
                if intent.estado_pagamento != 'aguardando':
                    raise HomologacaoRecusada('Não associar pagamentos anteriores ao ensaio.')
                req['ensaio'] = marca
                intent.save(update_fields=['requisicao_checkout', 'atualizado_em'])

    def _intencao(self):
        from configuracao.models import AlteracaoAssinaturaPaga
        intents = list(AlteracaoAssinaturaPaga.objects.select_related('ministerio', 'plano_solicitado').filter(
            ministerio_id=self.ministerio_id, requisicao_checkout__ensaio__run_id=self.run_id)[:2])
        if len(intents) != 1:
            raise HomologacaoRecusada('Intenção única do ensaio não comprovada.')
        intent = intents[0]
        self._validar_intencao(intent)
        if intent.requisicao_checkout.get('ensaio') != self._marca(intent.pk):
            raise HomologacaoRecusada('RUN_ID ou conta divergente da marca persistida.')
        customer = intent.ministerio.stripe_customer_id
        if (not customer or intent.stripe_customer_id != customer
                or intent.requisicao_checkout.get('session_params', {}).get('customer') != customer):
            raise HomologacaoRecusada('Customer não conciliado na intenção do ensaio.')
        return intent, customer

    def _metadata(self, metadata, intent, *, obrigatoria=False):
        if not isinstance(metadata, dict):
            raise HomologacaoRecusada('Metadata incompatível.')
        esperado = {'ministerio_id': str(self.ministerio_id), 'plano_id': str(self.plano_id),
                    'alteracao_paga_id': str(intent.pk), 'ciclo_pagamento': 'mensal', 'run_id': self.run_id}
        if any(chave in metadata and str(metadata[chave]) != valor for chave, valor in esperado.items()):
            raise EventoForaEnsaio('Metadata pertence a outro contexto.')
        if obrigatoria and any(str(metadata.get(chave, '')) != esperado[chave]
                for chave in ('ministerio_id', 'plano_id', 'alteracao_paga_id', 'ciclo_pagamento')):
            raise HomologacaoRecusada('Relacionamento sem metadata suficiente.')

    def validar_evento(self, evento, consultar_subscription):
        """Somente leituras locais/remotas. Nunca registra recibo ou pagamento."""
        if self.invoice_inicial_apenas and (evento.get('type') != 'invoice.paid'
                or ((evento.get('data') or {}).get('object') or {}).get('id') != 'in_1UimuRAnZfni1bcX1T3CJmuv'):
            raise EventoForaEnsaio('Somente Invoice inicial autorizada nesta execução.')
        intent, customer = self._intencao()
        if (evento.get('livemode') is not False or evento.get('api_version') != API_VERSION
                or evento.get('account') not in (None, self.conta)
                or evento.get('context') not in (None, self.conta)):
            raise HomologacaoRecusada('Conta, modo ou versão incompatível com o ensaio.')
        obj = (evento.get('data') or {}).get('object') or {}
        self._recusar_c3(obj.get('id'), _id(obj.get('customer')),
            _id(obj.get('subscription')),
            _id(((obj.get('parent') or {}).get('subscription_details') or {}).get('subscription')))
        if obj.get('livemode') is not False:
            raise HomologacaoRecusada('Objeto fora do modo de teste.')
        if _id(obj.get('customer')) != customer:
            raise EventoForaEnsaio('Objeto de outro Customer.')
        self._metadata(obj.get('metadata') or {}, intent)
        tipo = evento.get('type')
        if self.recorrente and tipo == 'checkout.session.completed':
            raise HomologacaoRecusada('Checkout não pertence ao ensaio recorrente.')
        correlacao_pendente = False
        if tipo == 'checkout.session.completed':
            if obj.get('currency') != 'brl' or type(obj.get('amount_total')) is not int or obj['amount_total'] != 1000:
                raise HomologacaoRecusada('Valor ou moeda fora do primeiro pagamento de teste.')
            if obj.get('object') != 'checkout.session' or obj.get('mode') != 'subscription':
                raise HomologacaoRecusada('Modalidade de Checkout incompatível.')
            if intent.stripe_checkout_id and obj.get('id') != intent.stripe_checkout_id:
                raise EventoForaEnsaio('Checkout de outra intenção.')
            if not intent.stripe_checkout_id:
                self._metadata(obj.get('metadata') or {}, intent, obrigatoria=True)
            subscription = obj.get('subscription')
        elif tipo in ('invoice.paid', 'invoice.payment_failed'):
            if obj.get('object') != 'invoice':
                raise HomologacaoRecusada('Payload não corresponde a Invoice.')
            if obj.get('currency') != 'brl' or (tipo == 'invoice.paid' and (
                    type(obj.get('amount_paid')) is not int or obj['amount_paid'] != 1000)):
                raise HomologacaoRecusada('Valor ou moeda da Invoice fora do ensaio.')
            detalhes = (obj.get('parent') or {}).get('subscription_details') or {}
            antigo, novo = _id(obj.get('subscription')), _id(detalhes.get('subscription'))
            if antigo and novo and antigo != novo:
                raise HomologacaoRecusada('Vínculos contraditórios de Invoice.')
            subscription = antigo or novo
            self._metadata(detalhes.get('metadata') or {}, intent)
            self._metadata((obj.get('subscription_details') or {}).get('metadata') or {}, intent)
            if not intent.stripe_subscription_id and obj.get('id') != intent.stripe_invoice_id:
                # O handler financeiro também precisa conseguir resolver a mesma
                # intenção sem enriquecer/reescrever o corpo assinado. Caso
                # contrário, aguardar Checkout e reentregar a fatura depois.
                metadata_fatura = detalhes.get('metadata') or (obj.get('subscription_details') or {}).get('metadata') or {}
                try:
                    self._metadata(metadata_fatura, intent, obrigatoria=True)
                except EventoForaEnsaio:
                    raise
                except HomologacaoRecusada:
                    correlacao_pendente = True
            linhas = (obj.get('lines') or {}).get('data') or []
            if len(linhas) != 1:
                raise HomologacaoRecusada('Invoice composta ou sem Price comprovado.')
            linha = linhas[0]
            price = _id(linha.get('price')) or ((linha.get('pricing') or {}).get('price_details') or {}).get('price')
            if price != self.price_id or linha.get('proration') or (
                    (linha.get('parent') or {}).get('subscription_item_details') or {}).get('proration'):
                raise HomologacaoRecusada('Price/proration fora do ensaio.')
        elif tipo in ('customer.subscription.updated', 'customer.subscription.deleted'):
            if obj.get('object') != 'subscription':
                raise HomologacaoRecusada('Payload não corresponde a Subscription.')
            subscription = obj
        else:
            raise HomologacaoRecusada('Evento não selecionado para o ensaio.')
        sid = _id(subscription)
        if not isinstance(sid, str) or not re.fullmatch(r'sub_[A-Za-z0-9_]+', sid):
            raise HomologacaoRecusada('Subscription não comprovada.')
        if intent.stripe_subscription_id and intent.stripe_subscription_id != sid:
            raise EventoForaEnsaio('Subscription de outra intenção.')
        sub = subscription if isinstance(subscription, dict) else consultar_subscription(sid)
        if (sub.get('id') != sid or sub.get('object') != 'subscription'
                or sub.get('livemode') is not False or _id(sub.get('customer')) != customer):
            raise HomologacaoRecusada('Relacionamento remoto incompatível.')
        self._metadata(sub.get('metadata') or {}, intent, obrigatoria=not bool(intent.stripe_subscription_id))
        itens = (sub.get('items') or {}).get('data') or []
        if len(itens) != 1 or _id(itens[0].get('price')) != self.price_id:
            raise HomologacaoRecusada('Itens da Subscription fora do plano de teste.')
        # Releitura após eventual HTTP. O handler existente fará seus próprios locks.
        atual, customer_atual = self._intencao()
        if atual.pk != intent.pk or customer_atual != customer:
            raise HomologacaoRecusada('Escopo alterado durante a verificação.')
        if correlacao_pendente:
            raise CorrelacaoPendente('Evento provado pelo Customer/Subscription; aguardar vínculo local e reentregar.')
