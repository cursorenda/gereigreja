"""Primeira recorrência via Checkout; mudanças com proration exigem política própria.

A intenção deve estar commitada ANTES de chamar Stripe. Não envolver o serviço
em outra transação: um timeout não pode apagar a chave nem os parâmetros enviados.
Leituras e escritas Stripe ocorrem sem transação. Cada gravação local relê a
operação sob lock; retentativas concorrentes compartilham parâmetros e chaves.
"""
from contextlib import contextmanager
from copy import deepcopy
from datetime import timedelta
from urllib.parse import urlsplit

import stripe
from django.db import connection, transaction, OperationalError
from django.utils import timezone

from .models import AlteracaoAssinaturaPaga, AssinaturaMinisterio, EventoStripeProcessado, Ministerio, Plano
from .services_assinatura import bloquear_ministerio_capacidade, erros_capacidade_plano, ministerio_pode_contratar_plano


API_VERSION = '2025-06-30.basil'  # Contrato do SDK 12.3.0 instalado.
# Margem conservadora para retenção de idempotency keys (Stripe: >= 24h).
JANELA_RETRY = timedelta(hours=23)


class ContratacaoBloqueada(Exception):
    def __init__(self, mensagem, *, transitoria=False):
        super().__init__(mensagem)
        self.transitoria = transitoria


def validar_ciclo_nova_contratacao(ciclo):
    """Restrição da primeira release; não filtra confirmações históricas."""
    if ciclo != 'mensal':
        raise ContratacaoBloqueada('Novas contratações estão disponíveis somente no ciclo mensal.')


def validar_troca_gratuita_sem_recorrencia(ministerio, assinatura):
    """Gratuidade local não cancela a cobrança existente no provedor."""
    if assinatura and assinatura.id_transacao_gateway and not EventoStripeProcessado.objects.filter(
            ministerio=ministerio, tipo='customer.subscription.deleted', objeto_id=assinatura.id_transacao_gateway).exists():
        raise ContratacaoBloqueada('A recorrência Stripe existente precisa ser conciliada antes da troca gratuita. Nenhuma cobrança foi cancelada automaticamente; use a gestão da assinatura existente.')


def _lista(resultado):
    if hasattr(resultado, 'auto_paging_iter'):
        return list(resultado.auto_paging_iter())
    if resultado.get('has_more'):
        raise ContratacaoBloqueada('Inspeção comercial incompleta. Nenhuma nova recorrência foi criada.')
    return resultado.get('data') or []


def _validar_local(ministerio, plano, ciclo):
    validar_ciclo_nova_contratacao(ciclo)
    if ministerio.is_demo or not ministerio.ativo:
        raise ContratacaoBloqueada('Contratação indisponível para este Ministério.')
    if ciclo not in ('mensal', 'anual') or not ministerio_pode_contratar_plano(ministerio, plano):
        raise ContratacaoBloqueada('Plano ou ciclo indisponível para contratação neste Ministério.')
    preco = plano.preco_anual if ciclo == 'anual' else plano.preco_mensal
    price = plano.stripe_price_id_anual if ciclo == 'anual' else plano.stripe_price_id_mensal
    if not plano.ativo or not preco or preco <= 0 or not price:
        raise ContratacaoBloqueada('Preço recorrente não configurado para este plano e ciclo.')
    erros = erros_capacidade_plano(ministerio, plano)
    if erros:
        raise ContratacaoBloqueada(' '.join(erros))
    assinatura = AssinaturaMinisterio.objects.filter(ministerio=ministerio).first()
    if assinatura and assinatura.plano and assinatura.plano.preco_mensal > 0:
        if (assinatura.data_fim and assinatura.data_fim > timezone.now()) or assinatura.status != 'cancelada':
            raise ContratacaoBloqueada('A alteração de uma assinatura paga exige definição de proration, créditos e período. Nenhum checkout ou nova recorrência foi criado.')
    if ministerio.alteracoes_pagas.filter(estado_pagamento='confirmado', estado_ativacao__in=['pendente', 'excecao']).exists():
        raise ContratacaoBloqueada('Há pagamento aguardando regularização ou conciliação. Revalide sem nova cobrança.')
    return assinatura, price


def _preparar(ministerio_id, plano_id, ciclo, success_url, cancel_url):
    # Transação curta: a identidade da operação sobrevive a qualquer falha HTTP.
    with transaction.atomic():
        ministerio = bloquear_ministerio_capacidade(pk=ministerio_id)
        plano = Plano.objects.filter(pk=plano_id).first()
        if plano is None:
            raise ContratacaoBloqueada('Plano indisponível para contratação.')
        assinatura, price = _validar_local(ministerio, plano, ciclo)
        intent = ministerio.alteracoes_pagas.filter(estado_pagamento='aguardando').order_by('pk').first()
        if intent:
            if not intent.requisicao_checkout or intent.plano_solicitado_id != plano.pk or intent.ciclo_pagamento != ciclo:
                raise ContratacaoBloqueada('Há outra contratação em andamento. Conclua ou concilie a operação anterior.')
            if intent.estado_sincronizacao == 'excecao':
                raise ContratacaoBloqueada(intent.detalhe)
            _persistir_chaves(intent)
            return intent.pk
        intent = AlteracaoAssinaturaPaga.objects.create(ministerio=ministerio, plano_solicitado=plano,
            assinatura_anterior=assinatura, plano_anterior=assinatura.plano if assinatura else None,
            fim_anterior=assinatura.data_fim if assinatura else None,
            subscription_anterior_id=(assinatura.id_transacao_gateway or '') if assinatura else '',
            ciclo_pagamento=ciclo, checkout_tentado_em=timezone.now(),
            requisicao_checkout={'price': price, 'success_url': success_url, 'cancel_url': cancel_url})
        metadata = {'ministerio_id': str(ministerio.pk), 'plano_id': str(plano.pk),
            'ciclo_pagamento': ciclo, 'alteracao_paga_id': str(intent.pk)}
        intent.requisicao_checkout['customer_params'] = {'metadata': {'ministerio_id': str(ministerio.pk)}}
        intent.requisicao_checkout['session_params'] = dict(mode='subscription', payment_method_types=['card'],
            line_items=[{'price': price, 'quantity': 1}], success_url=success_url, cancel_url=cancel_url,
            client_reference_id=str(ministerio.pk), metadata=metadata,
            subscription_data={'metadata': metadata}, expires_at=int((intent.checkout_tentado_em + timedelta(hours=1)).timestamp()))
        intent.save(update_fields=['requisicao_checkout', 'atualizado_em'])
        _persistir_chaves(intent)
        return intent.pk


def exigir_http_sem_transacao():
    if any(not getattr(bloco, '_from_testcase', False) for bloco in connection.atomic_blocks):
        raise ContratacaoBloqueada('Comunicação Stripe exige transação ministerial encerrada.')


def _persistir_chaves(intent):
    chaves = {'customer': f'gi-customer-{intent.pk}-{int(intent.criado_em.timestamp())}',
              'checkout': f'gi-checkout-{intent.pk}-{int(intent.criado_em.timestamp())}'}
    existentes = intent.requisicao_checkout.get('idempotency_keys')
    if existentes is not None and existentes != chaves:
        raise ContratacaoBloqueada('Chaves comerciais divergentes. Conciliação obrigatória.')
    if existentes is None:
        intent.requisicao_checkout['idempotency_keys'] = chaves
        intent.save(update_fields=['requisicao_checkout', 'atualizado_em'])


@contextmanager
def _operacao_bloqueada(ministerio_id, intent_id):
    with transaction.atomic():
        ministerio = bloquear_ministerio_capacidade(pk=ministerio_id)
        intent = ministerio.alteracoes_pagas.select_for_update(of=('self',)).get(pk=intent_id)
        yield ministerio, intent


def _janela_valida(intent):
    if not intent.checkout_tentado_em or timezone.now() - intent.checkout_tentado_em >= JANELA_RETRY:
        raise ContratacaoBloqueada('Resultado antigo de contratação incerto. Concilie antes de tentar nova cobrança.')


def _validar_pendente(ministerio, intent, ciclo):
    if intent.estado_sincronizacao == 'excecao':
        raise ContratacaoBloqueada(intent.detalhe)
    _, price = _validar_local(ministerio, intent.plano_solicitado, ciclo)
    if price != intent.requisicao_checkout['price']:
        raise ContratacaoBloqueada('Price alterado após a preparação. Parâmetros preservados; conciliação necessária.')
    if ministerio.stripe_customer_id and Ministerio.objects.filter(
            stripe_customer_id=ministerio.stripe_customer_id).exclude(pk=ministerio.pk).exists():
        raise ContratacaoBloqueada('Customer vinculado a mais de um Ministério. Conciliação obrigatória.')


def _retorno_local(intent):
    return intent.requisicao_checkout['cancel_url']


def _finalizar_sessao(ministerio_id, intent_id, sessao, ciclo):
    with _operacao_bloqueada(ministerio_id, intent_id) as (ministerio, intent):
        if intent.estado_pagamento == 'confirmado':
            return _retorno_local(intent)
        if intent.estado_pagamento == 'falhou':
            return None
        if sessao.get('customer') != ministerio.stripe_customer_id or sessao.get('mode') != 'subscription':
            raise ContratacaoBloqueada('Checkout com vínculo divergente. Necessária conciliação comercial.')
        metadata = sessao.get('metadata') or {}
        if metadata.get('alteracao_paga_id') and metadata['alteracao_paga_id'] != str(intent.pk):
            raise ContratacaoBloqueada('Checkout diverge da intenção comercial persistida.')
        if intent.stripe_checkout_id and intent.stripe_checkout_id != sessao.get('id'):
            raise ContratacaoBloqueada('Checkout divergente. Resultado anterior preservado para conciliação.')
        if intent.estado_sincronizacao == 'excecao':
            if not intent.stripe_checkout_id:
                intent.stripe_checkout_id = sessao['id']
                intent.save(update_fields=['stripe_checkout_id', 'atualizado_em'])
            return _retorno_local(intent)
        _salvar_sessao(intent, sessao)
        resultado = _resultado_sessao(intent, sessao, ministerio)
        # Sessão concluída segue para reconciliação do pagamento, mesmo quando
        # o consumo mudou. Não descartar nem ativar esse pagamento aqui.
        if sessao.get('status') == 'open':
            try:
                _validar_pendente(ministerio, intent, ciclo)
            except ContratacaoBloqueada as exc:
                intent.detalhe = f'Checkout preservado. {exc}'
                intent.save(update_fields=['detalhe', 'atualizado_em'])
                return _retorno_local(intent)
        return resultado


def _resultado_sessao(intent, sessao, ministerio):
    if sessao.get('customer') != ministerio.stripe_customer_id or sessao.get('mode') != 'subscription':
        raise ContratacaoBloqueada('Checkout com vínculo divergente. Necessária conciliação comercial.')
    if sessao.get('status') == 'expired':
        intent.estado_pagamento = 'falhou'
        intent.detalhe = 'Checkout expirado confirmado pelo provedor. Uma nova tentativa deve ser solicitada explicitamente.'
        intent.save(update_fields=['estado_pagamento', 'detalhe', 'atualizado_em'])
        return None
    if sessao.get('status') == 'complete':
        # Somente o fluxo de confirmação existente pode conceder direitos.
        return intent.requisicao_checkout['cancel_url'] + '?status=success&session_id=' + sessao['id']
    url = sessao.get('url') or ''
    destino = urlsplit(url)
    if sessao.get('status') != 'open' or destino.scheme != 'https' or destino.hostname != 'checkout.stripe.com':
        raise ContratacaoBloqueada('Estado do checkout não confirmado. Nenhuma nova recorrência foi criada.')
    return url


def _salvar_sessao(intent, sessao):
    intent.stripe_checkout_id = sessao['id']
    intent.detalhe = 'Checkout aberto. Pagamento e ativação ainda não confirmados.'
    intent.save(update_fields=['stripe_checkout_id', 'detalhe', 'atualizado_em'])


def iniciar_contratacao_paga(*, ministerio_id, plano_id, ciclo, success_url, cancel_url):
    validar_ciclo_nova_contratacao(ciclo)
    exigir_http_sem_transacao()
    intent_id = _preparar(ministerio_id, plano_id, ciclo, success_url, cancel_url)
    try:
        with _operacao_bloqueada(ministerio_id, intent_id) as (ministerio, intent):
            if intent.estado_pagamento != 'aguardando':
                return _retorno_local(intent) if intent.estado_pagamento == 'confirmado' else None
            _validar_pendente(ministerio, intent, ciclo)
            customer_id = ministerio.stripe_customer_id or intent.stripe_customer_id
            params = deepcopy(intent.requisicao_checkout)
            if not customer_id:
                _janela_valida(intent)
        if not customer_id:
            customer = stripe.Customer.create(**params['customer_params'],
                idempotency_key=params['idempotency_keys']['customer'], stripe_version=API_VERSION)
            customer_id = customer['id']
            with _operacao_bloqueada(ministerio_id, intent_id) as (ministerio, intent):
                if intent.estado_pagamento != 'aguardando':
                    return _retorno_local(intent) if intent.estado_pagamento == 'confirmado' else None
                if intent.stripe_customer_id and intent.stripe_customer_id != customer_id:
                    raise ContratacaoBloqueada('Customer divergente da intenção. Conciliação obrigatória.')
                intent.stripe_customer_id = customer_id
                intent.save(update_fields=['stripe_customer_id', 'atualizado_em'])
        customer = stripe.Customer.retrieve(customer_id, stripe_version=API_VERSION)
        metadata = customer.get('metadata') or {}
        if customer.get('deleted') or (metadata.get('ministerio_id') and metadata['ministerio_id'] != str(ministerio_id)):
            raise ContratacaoBloqueada('Customer não pertence ao contexto comercial esperado.')
        if customer.get('balance') or any((customer.get('invoice_credit_balance') or {}).values()):
            raise ContratacaoBloqueada('Saldo ou crédito existente exige decisão comercial antes de uma nova contratação.')
        with _operacao_bloqueada(ministerio_id, intent_id) as (ministerio, intent):
            if intent.estado_pagamento != 'aguardando':
                return _retorno_local(intent) if intent.estado_pagamento == 'confirmado' else None
            if Ministerio.objects.filter(stripe_customer_id=customer_id).exclude(pk=ministerio.pk).exists():
                raise ContratacaoBloqueada('Customer vinculado a outro Ministério.')
            if ministerio.stripe_customer_id and ministerio.stripe_customer_id != customer_id:
                raise ContratacaoBloqueada('Customer alterado durante contratação. Conciliação necessária.')
            ministerio.stripe_customer_id = customer_id
            ministerio.save(update_fields=['stripe_customer_id'])
            intent.stripe_customer_id = customer_id
            intent.requisicao_checkout['session_params'].setdefault('customer', customer_id)
            if intent.requisicao_checkout['session_params']['customer'] != customer_id:
                raise ContratacaoBloqueada('Customer diverge dos parâmetros persistidos.')
            intent.save(update_fields=['stripe_customer_id', 'requisicao_checkout', 'atualizado_em'])
            conhecido = intent.stripe_checkout_id
            anterior_id = intent.subscription_anterior_id
            _validar_pendente(ministerio, intent, ciclo)
            if not conhecido:
                _janela_valida(intent)
        if conhecido:
            sessao = stripe.checkout.Session.retrieve(conhecido, stripe_version=API_VERSION)
            return _finalizar_sessao(ministerio_id, intent_id, sessao, ciclo)
        subs = _lista(stripe.Subscription.list(customer=customer_id, status='all', limit=100, stripe_version=API_VERSION))
        if any(s.get('status') not in ('canceled', 'incomplete_expired') for s in subs):
            raise ContratacaoBloqueada('Existe recorrência ou pagamento em andamento. Nenhum checkout ou nova recorrência foi criado.')
        if anterior_id:
            anterior = stripe.Subscription.retrieve(anterior_id, stripe_version=API_VERSION)
            if anterior.get('customer') != customer_id or anterior.get('status') != 'canceled':
                raise ContratacaoBloqueada('Assinatura anterior ainda não conciliada como cancelada.')
        if _lista(stripe.Invoice.list(customer=customer_id, status='open', limit=100, stripe_version=API_VERSION)):
            raise ContratacaoBloqueada('Há fatura pendente. Regularize a cobrança existente antes de contratar.')
        abertas = _lista(stripe.checkout.Session.list(customer=customer_id, status='open', limit=100, stripe_version=API_VERSION))
        proprias = [s for s in abertas if (s.get('metadata') or {}).get('alteracao_paga_id') == str(intent_id)]
        if len(proprias) == 1 and len([s for s in abertas if s.get('mode') == 'subscription']) == 1:
            return _finalizar_sessao(ministerio_id, intent_id, proprias[0], ciclo)
        if any(s.get('mode') == 'subscription' for s in abertas):
            raise ContratacaoBloqueada('Há checkout recorrente aberto sem vínculo local confirmado. Conciliação necessária.')
        with _operacao_bloqueada(ministerio_id, intent_id) as (ministerio, intent):
            if intent.estado_pagamento != 'aguardando':
                return _retorno_local(intent) if intent.estado_pagamento == 'confirmado' else None
            _validar_pendente(ministerio, intent, ciclo)
            conhecido = intent.stripe_checkout_id
            if not conhecido:
                _janela_valida(intent)
            if ministerio.stripe_customer_id != customer_id:
                raise ContratacaoBloqueada('Customer alterado após inspeção Stripe. Conciliação necessária.')
            if anterior_id:
                atual = AssinaturaMinisterio.objects.filter(ministerio=ministerio).first()
                if not atual or atual.id_transacao_gateway != anterior_id:
                    raise ContratacaoBloqueada('Assinatura anterior alterada após inspeção Stripe.')
                intent.requisicao_checkout['subscription_cancelada'] = anterior_id
                intent.save(update_fields=['requisicao_checkout', 'atualizado_em'])
            params = deepcopy(intent.requisicao_checkout)
        if conhecido:
            sessao = stripe.checkout.Session.retrieve(conhecido, stripe_version=API_VERSION)
        else:
            sessao = stripe.checkout.Session.create(**params['session_params'],
                idempotency_key=params['idempotency_keys']['checkout'], stripe_version=API_VERSION)
        return _finalizar_sessao(ministerio_id, intent_id, sessao, ciclo)
    except Exception as exc:
        transitoria = isinstance(exc, (stripe.error.APIConnectionError, stripe.error.APIError,
            stripe.error.RateLimitError, OperationalError)) or (
                isinstance(exc, stripe.error.StripeError) and getattr(exc, 'code', None) == 'idempotency_key_in_use')
        if isinstance(exc, ContratacaoBloqueada):
            mensagem = str(exc)
        elif transitoria:
            mensagem = 'Falha transitória na comunicação. A tentativa foi preservada; tente novamente sem iniciar outra contratação.'
        else:
            mensagem = 'Falha de configuração ou persistência comercial. A tentativa foi preservada para conciliação; não inicie outra cobrança.'
        with _operacao_bloqueada(ministerio_id, intent_id) as (ministerio, intent):
            if (intent.estado_pagamento == 'aguardando' and not intent.stripe_checkout_id
                    and intent.estado_sincronizacao != 'excecao'):
                intent.estado_sincronizacao = 'pendente' if transitoria else 'excecao'
                intent.detalhe = mensagem
                intent.save(update_fields=['estado_sincronizacao', 'detalhe', 'atualizado_em'])
        raise ContratacaoBloqueada(mensagem, transitoria=transitoria) from exc
