"""Confirmação e ativação local. Este módulo não cria cobranças nem chama Stripe."""
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal
import re

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import AlteracaoAssinaturaPaga, AssinaturaMinisterio, EventoStripeProcessado, HistoricoAssinatura, Ministerio, Plano
from .services_assinatura import bloquear_ministerio_capacidade, erros_capacidade_plano


def _id(obj):
    return obj.get('id') if hasattr(obj, 'get') else obj


def _data(valor):
    return datetime.fromtimestamp(int(valor), tz=dt_timezone.utc) if valor else None


def _mesmo_periodo(alteracao, inicio, fim):
    return bool(inicio and fim and alteracao.periodo_inicio == inicio and alteracao.periodo_fim == fim)


def _avaliar(alteracao, ministerio):
    if alteracao.estado_pagamento != 'confirmado':
        return alteracao
    if alteracao.estado_ativacao == 'ativada':
        return alteracao
    agora = timezone.now()
    erros = erros_capacidade_plano(ministerio, alteracao.plano_solicitado)
    alteracao.estado_regularizacao = 'pendente' if erros else 'compativel'
    assinatura = AssinaturaMinisterio.objects.select_for_update(of=('self',)).filter(ministerio=ministerio).first()
    anterior_id = assinatura.id_transacao_gateway if assinatura else None
    anterior_cancelada = anterior_id and EventoStripeProcessado.objects.filter(
        ministerio=ministerio, tipo='customer.subscription.deleted', objeto_id=anterior_id).exists()
    anterior_cancelada = anterior_cancelada or bool(assinatura and assinatura.status == 'cancelada'
        and anterior_id and alteracao.requisicao_checkout.get('subscription_cancelada') == anterior_id)
    conflito = assinatura and ((anterior_id and anterior_id != alteracao.stripe_subscription_id and not anterior_cancelada)
        or (not anterior_id and assinatura.plano and assinatura.plano.preco_mensal > 0))
    if conflito:
        alteracao.estado_sincronizacao = 'excecao'
        alteracao.detalhe = 'Vínculos de cobrança não conciliados. Possível recorrência anterior; nenhuma suspensão ou cancelamento foi realizado.'
    if alteracao.stripe_subscription_id and (
            EventoStripeProcessado.objects.filter(ministerio=ministerio,
                tipo='customer.subscription.deleted', objeto_id=alteracao.stripe_subscription_id).exists()
            or (assinatura and assinatura.status == 'cancelada'
                and anterior_id == alteracao.stripe_subscription_id)):
        alteracao.estado_sincronizacao = 'excecao'
        alteracao.detalhe = 'Pagamento de recorrência encerrada ou marcada localmente como cancelada preservado. Requer conciliação comercial; não houve reativação automática.'
    if alteracao.periodo_fim and alteracao.periodo_fim <= agora:
        alteracao.estado_regularizacao = 'vencida'
        alteracao.estado_ativacao = 'excecao'
        alteracao.detalhe = 'Período pago vencido. Encaminhe para resolução comercial; não há ativação retroativa automática.'
    elif alteracao.estado_sincronizacao != 'confirmada':
        pass
    elif not alteracao.periodo_inicio or not alteracao.periodo_fim or alteracao.periodo_fim <= alteracao.periodo_inicio:
        alteracao.estado_sincronizacao = 'pendente'
        alteracao.detalhe = 'Período pago não confirmado. Aguardando informação comercial válida; nenhuma recorrência foi suspensa.'
    elif alteracao.periodo_inicio > agora:
        alteracao.detalhe = 'Pagamento preservado. Aguardando início do período pago para revalidação.'
    elif erros:
        alteracao.detalhe = 'Pagamento preservado. ' + ' '.join(erros)
    else:
        outra = ministerio.alteracoes_pagas.filter(estado_ativacao='ativada').exclude(pk=alteracao.pk).order_by('-periodo_inicio', '-stripe_criado_em').first()
        obsoleta = outra and (outra.periodo_inicio > alteracao.periodo_inicio or (
            outra.periodo_inicio == alteracao.periodo_inicio and outra.stripe_criado_em >= alteracao.stripe_criado_em))
        if obsoleta or conflito:
            alteracao.estado_sincronizacao = 'excecao'
            alteracao.detalhe = ('Confirmação anterior a outra ativação.' if obsoleta else
                'Vínculos de cobrança não conciliados. Possível recorrência anterior; nenhuma suspensão ou cancelamento foi realizado.')
        else:
            assinatura, _ = AssinaturaMinisterio.objects.update_or_create(ministerio=ministerio, defaults={
                'plano': alteracao.plano_solicitado, 'status': 'ativa',
                'data_inicio': alteracao.periodo_inicio, 'data_fim': alteracao.periodo_fim,
                'ciclo_pagamento': alteracao.ciclo_pagamento or 'mensal',
                'id_transacao_gateway': alteracao.stripe_subscription_id,
                'trial_ativo': False, 'periodo_cortesia_ativo': False,
                'tentativas_falha_pagamento': 0, 'data_fim_graca_inadimplencia': None,
            })
            alteracao.estado_ativacao = 'ativada'
            alteracao.ativado_em = agora
            alteracao.detalhe = 'Ativação local confirmada dentro do período pago. Nenhuma cobrança foi criada na revalidação.'
    alteracao.save()
    return alteracao


@transaction.atomic
def registrar_confirmacao_paga(*, ministerio_id, plano_id, checkout_id=None, invoice_id=None,
        subscription_id='', customer_id='', valor_minor=None, moeda='brl', ciclo='mensal',
        periodo_inicio=None, periodo_fim=None, stripe_criado_em=0, alteracao_id=None, bloqueio_comercial=''):
    ministerio = bloquear_ministerio_capacidade(pk=ministerio_id)
    plano_id = int(plano_id) if plano_id is not None else None
    checkout_id, invoice_id = checkout_id or None, invoice_id or None
    if not checkout_id and not invoice_id:
        raise ValidationError('A confirmação precisa identificar checkout ou fatura.')
    consulta = Q(pk__in=[])
    if checkout_id:
        consulta |= Q(stripe_checkout_id=checkout_id)
    if invoice_id:
        consulta |= Q(stripe_invoice_id=invoice_id)
    encontrados = list(AlteracaoAssinaturaPaga.objects.select_for_update(of=('self',)).filter(consulta))
    if any(a.ministerio_id != ministerio.pk for a in encontrados) or len(encontrados) > 1:
        raise PermissionDenied('Identificadores comerciais incompatíveis com o Ministério.')
    alteracao = encontrados[0] if encontrados else None
    if alteracao_id:
        intent = AlteracaoAssinaturaPaga.objects.select_for_update(of=('self',)).get(pk=int(alteracao_id), ministerio=ministerio)
        if ((invoice_id and intent.stripe_invoice_id == invoice_id) or (checkout_id and checkout_id == intent.stripe_checkout_id)
                or (not intent.stripe_invoice_id and (intent.estado_pagamento != 'confirmado'
                    or _mesmo_periodo(intent, periodo_inicio, periodo_fim)))):
            if alteracao and alteracao.pk != intent.pk:
                raise PermissionDenied('Confirmação diverge da intenção comercial persistida.')
            alteracao = intent
    if alteracao is None and invoice_id and subscription_id:
        # Completa o checkout recebido antes da fatura, sem misturar renovações.
        candidatos = list(ministerio.alteracoes_pagas.select_for_update(of=('self',)).filter(
            stripe_subscription_id=subscription_id, stripe_invoice_id__isnull=True,
            periodo_inicio=periodo_inicio, periodo_fim=periodo_fim)) if periodo_inicio and periodo_fim else []
        if len(candidatos) == 1:
            alteracao = candidatos[0]
    assinatura = AssinaturaMinisterio.objects.filter(ministerio=ministerio).first()
    if alteracao is None:
        alteracao = AlteracaoAssinaturaPaga(ministerio=ministerio, assinatura_anterior=assinatura,
            plano_anterior=assinatura.plano if assinatura else None,
            fim_anterior=assinatura.data_fim if assinatura else None,
            subscription_anterior_id=assinatura.id_transacao_gateway or '' if assinatura else '')
    fatos = dict(stripe_checkout_id=checkout_id, stripe_invoice_id=invoice_id,
        stripe_subscription_id=subscription_id or '', stripe_customer_id=customer_id or '',
        plano_solicitado_id=plano_id, valor_minor=valor_minor,
        periodo_inicio=periodo_inicio, periodo_fim=periodo_fim)
    for campo, valor in fatos.items():
        atual = getattr(alteracao, campo)
        if valor is not None and valor != '' and atual not in (None, '', valor):
            alteracao.estado_sincronizacao = 'excecao'
            alteracao.detalhe = f'Confirmação divergente para {campo}; recebido={valor}. Histórico preservado para resolução comercial.'
        if atual in (None, '') and valor not in (None, ''):
            setattr(alteracao, campo, valor)
    if customer_id and Ministerio.objects.filter(stripe_customer_id=customer_id).exclude(pk=ministerio.pk).exists():
        raise PermissionDenied('Customer já vinculado a outro Ministério.')
    if customer_id and not ministerio.stripe_customer_id:
        ministerio.stripe_customer_id = customer_id
        ministerio.save(update_fields=['stripe_customer_id'])
    elif customer_id and ministerio.stripe_customer_id != customer_id:
        alteracao.estado_sincronizacao = 'excecao'
        alteracao.detalhe = 'Customer divergente do vínculo ministerial. Pagamento preservado; conciliação obrigatória antes de ativar.'
    moeda_recebida = (moeda or 'brl').lower()
    if alteracao.estado_pagamento == 'confirmado':
        if alteracao.moeda != moeda_recebida or (ciclo and alteracao.ciclo_pagamento != ciclo):
            alteracao.estado_sincronizacao = 'excecao'
            alteracao.detalhe = 'Moeda ou ciclo divergente. Dados financeiros confirmados preservados para conciliação.'
    else:
        alteracao.moeda = moeda_recebida
        alteracao.ciclo_pagamento = ciclo or alteracao.ciclo_pagamento
    alteracao.estado_pagamento = 'confirmado'
    alteracao.stripe_criado_em = max(alteracao.stripe_criado_em, int(stripe_criado_em or 0))
    if bloqueio_comercial:
        alteracao.estado_sincronizacao = 'excecao'
        alteracao.detalhe = bloqueio_comercial
    if alteracao.estado_sincronizacao != 'excecao':
        alteracao.estado_sincronizacao = 'confirmada' if alteracao.stripe_subscription_id and alteracao.valor_minor is not None and alteracao.moeda == 'brl' else 'pendente'
        if alteracao.estado_sincronizacao == 'pendente':
            alteracao.detalhe = 'Dados financeiros ou vínculo Stripe incompletos. Pagamento registrado; nenhuma recorrência foi suspensa.'
    alteracao.save()
    legados = []
    if invoice_id:
        # O formato legado registra IDs em tokens delimitados, não por substring.
        padrao = re.compile(r'(?:^|[;\s])invoice_id=' + re.escape(invoice_id) + r'(?=;|\s|$)')
        legados = [h for h in HistoricoAssinatura.objects.filter(
            ministerio=ministerio, tipo='mensalidade', alteracao_paga__isnull=True)
            if h.stripe_invoice_id == invoice_id or padrao.search(h.observacao or '')]
        if legados and (len(legados) != 1 or legados[0].status != 'paga'
                or alteracao.valor_minor is None or legados[0].valor != Decimal(alteracao.valor_minor) / 100
                or legados[0].plano_id != alteracao.plano_solicitado_id):
            alteracao.estado_sincronizacao = 'excecao'
            alteracao.detalhe = 'Invoice encontrada no histórico legado com dados divergentes. Pagamento preservado para conciliação.'
            alteracao.save()
    if alteracao.valor_minor is not None and alteracao.moeda == 'brl' and not legados:
        historico, criado = HistoricoAssinatura.objects.get_or_create(alteracao_paga=alteracao, tipo='mensalidade', defaults={
            'ministerio': ministerio, 'plano': alteracao.plano_solicitado,
            'valor': Decimal(alteracao.valor_minor) / 100, 'status': 'paga',
            'data_inicio': alteracao.periodo_inicio or _data(stripe_criado_em) or alteracao.criado_em,
            'data_fim': alteracao.periodo_fim, 'stripe_invoice_id': alteracao.stripe_invoice_id,
            'observacao': f'Pagamento Stripe confirmado. Alteração paga {alteracao.pk}; sem nova cobrança na revalidação.',
        })
        if not criado and not historico.stripe_invoice_id and alteracao.stripe_invoice_id:
            historico.stripe_invoice_id = alteracao.stripe_invoice_id
            historico.save(update_fields=['stripe_invoice_id'])
    return _avaliar(alteracao, ministerio)


@transaction.atomic
def revalidar_alteracao_paga(*, ministerio_id, alteracao_id):
    ministerio = bloquear_ministerio_capacidade(pk=ministerio_id)
    alteracao = AlteracaoAssinaturaPaga.objects.select_for_update(of=('self',)).get(pk=alteracao_id, ministerio=ministerio)
    return _avaliar(alteracao, ministerio)


@transaction.atomic
def registrar_falha_sincronizacao(*, ministerio_id, alteracao_id, motivo):
    ministerio = bloquear_ministerio_capacidade(pk=ministerio_id)
    alteracao = ministerio.alteracoes_pagas.select_for_update(of=('self',)).get(pk=alteracao_id)
    alteracao.estado_sincronizacao = 'excecao'
    alteracao.detalhe = f'Falha de sincronização: {motivo}. Nenhuma suspensão de recorrência foi confirmada.'
    alteracao.save(update_fields=['estado_sincronizacao', 'detalhe', 'atualizado_em'])
    return alteracao


def registrar_checkout_confirmado(ministerio, session, evento_criado=0):
    sub = session.get('subscription') or {}
    invoice = sub.get('latest_invoice') or {} if hasattr(sub, 'get') else {}
    linhas = (invoice.get('lines') or {}).get('data') or [] if hasattr(invoice, 'get') else []
    periodo = (linhas[0].get('period') or {}) if linhas else {}
    itens = (sub.get('items') or {}).get('data') or [] if hasattr(sub, 'get') else []
    item = itens[0] if len(itens) == 1 else {}
    inicio = (sub.get('current_period_start') if hasattr(sub, 'get') else None) or item.get('current_period_start') or periodo.get('start')
    fim = (sub.get('current_period_end') if hasattr(sub, 'get') else None) or item.get('current_period_end') or periodo.get('end')
    return registrar_confirmacao_paga(ministerio_id=ministerio.pk,
        plano_id=(session.get('metadata') or {}).get('plano_id'), checkout_id=session.get('id'),
        invoice_id=_id(session.get('invoice')) or _id(invoice), subscription_id=_id(sub),
        customer_id=_id(session.get('customer')), valor_minor=session.get('amount_total'),
        moeda=session.get('currency') or 'brl', ciclo=(session.get('metadata') or {}).get('ciclo_pagamento'),
        periodo_inicio=_data(inicio), periodo_fim=_data(fim),
        alteracao_id=(session.get('metadata') or {}).get('alteracao_paga_id'),
        stripe_criado_em=evento_criado or session.get('created') or 0)


def registrar_fatura_confirmada(ministerio, invoice, evento_criado=0):
    detalhes = ((invoice.get('parent') or {}).get('subscription_details') or {})
    sub_id = _id(invoice.get('subscription')) or _id(detalhes.get('subscription')) or ''
    linhas = (invoice.get('lines') or {}).get('data') or []
    linha = linhas[0] if linhas else {}
    periodo = linha.get('period') or {}
    price = linha.get('price') or {'id': ((linha.get('pricing') or {}).get('price_details') or {}).get('price')}
    plano = Plano.objects.filter(Q(stripe_price_id_mensal=price.get('id')) | Q(stripe_price_id_anual=price.get('id'))).first() if price.get('id') else None
    anterior = ministerio.alteracoes_pagas.filter(stripe_subscription_id=sub_id).order_by('-criado_em').first() if sub_id else None
    assinatura = AssinaturaMinisterio.objects.filter(ministerio=ministerio, id_transacao_gateway=sub_id).first() if sub_id else None
    plano_id = plano.pk if plano else (anterior.plano_solicitado_id if anterior else (assinatura.plano_id if assinatura else None))
    if price.get('id') and plano is None:
        plano_id = None
    metadata = detalhes.get('metadata') or (invoice.get('subscription_details') or {}).get('metadata') or {}
    if plano_id is None and not price.get('id') and metadata.get('plano_id'):
        plano_id = Plano.objects.filter(pk=metadata['plano_id']).values_list('pk', flat=True).first()
    composta = len(linhas) > 1 or linha.get('proration') or ((linha.get('parent') or {}).get('subscription_item_details') or {}).get('proration')
    return registrar_confirmacao_paga(ministerio_id=ministerio.pk, plano_id=plano_id,
        invoice_id=invoice.get('id'), subscription_id=sub_id, customer_id=_id(invoice.get('customer')),
        valor_minor=invoice.get('amount_paid'), moeda=invoice.get('currency') or 'brl',
        periodo_inicio=_data(periodo.get('start')), periodo_fim=_data(periodo.get('end')),
        ciclo='anual' if (price.get('recurring') or {}).get('interval') == 'year' or (plano and plano.stripe_price_id_anual == price.get('id')) else 'mensal',
        alteracao_id=metadata.get('alteracao_paga_id'),
        bloqueio_comercial=('Pagamento preservado. Fatura composta ou com proration exige conciliação comercial antes de ativar.' if composta else
            'Pagamento preservado. Price não identificado exige conciliação comercial antes de ativar.' if price.get('id') and plano is None else ''),
        stripe_criado_em=evento_criado or invoice.get('created') or 0)


def evento_de_assinatura_vigente(ministerio, objeto, evento_criado=0):
    """Eventos antigos ou de outra recorrência não alteram os direitos vigentes."""
    assinatura = AssinaturaMinisterio.objects.filter(ministerio=ministerio).first()
    sub_id = _id(objeto.get('subscription')) or _id(((objeto.get('parent') or {}).get('subscription_details') or {}).get('subscription')) or objeto.get('id') or ''
    if not assinatura or not sub_id or assinatura.id_transacao_gateway != sub_id:
        ministerio.alteracoes_pagas.filter(stripe_subscription_id=sub_id, estado_ativacao='pendente').update(
            estado_sincronizacao='excecao', detalhe='Evento de recorrência não vigente. Requer conciliação; assinatura atual preservada.')
        return False
    if objeto.get('id') and ministerio.alteracoes_pagas.filter(stripe_invoice_id=objeto['id'], estado_pagamento='confirmado').exists():
        return False
    ultima = ministerio.alteracoes_pagas.filter(estado_ativacao='ativada', stripe_subscription_id=sub_id).order_by('-stripe_criado_em').first()
    return not (ultima and evento_criado and ultima.stripe_criado_em > evento_criado)
