"""Catálogo inicial aprovado na P3.9; execução explícita, nunca no cadastro."""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from .models import Plano


CODIGO_PIONEIRO = 'pioneiro'
CATALOGO_PIONEIRO = {
    'nome': 'pioneiro',  # Choice persistida; get_nome_display() retorna Pioneiro.
    'preco_mensal': Decimal('0.00'),
    'preco_anual': Decimal('0.00'),
    # Sem preço promocional: valores já explicitados na migration histórica 0017.
    'preco_de_mensal': Decimal('0.00'),
    'preco_de_anual': Decimal('0.00'),
    'limite_membros': 100,
    'limite_igrejas': 1,
    'permite_modulo_secretaria': True,
    'permite_modulo_agenda': True,
    'permite_modulo_eventos': True,
    'permite_modulo_escola_biblica': True,
    'permite_modulo_financeiro': True,
    'permite_modulo_comunicacao': False,
    'permite_suporte_tickets': True,
    'suporte_prioritario': False,
    'ativo': True,
    'is_visible': True,
    'liberado_publicamente': True,
    'contratacao_publica_liberada': True,
    'ordem_liberacao': 1,
}


def pioneiro_gratuito_valido(plano):
    """Validade para concessão, sem fixar limites/módulos de planos existentes."""
    return bool(plano and plano.codigo_plano == CODIGO_PIONEIRO and plano.ativo
        and plano.preco_mensal == 0 and plano.preco_anual == 0)


def _validar_cobertura_catalogo():
    # Campo comercial futuro exige decisão explícita antes de receber default.
    campos_comerciais = {
        campo.name for campo in Plano._meta.concrete_fields
        if campo.get_internal_type() == 'BooleanField'
        or campo.name.startswith(('preco_', 'limite_')) or campo.name == 'ordem_liberacao'
    }
    campos_comerciais.update(campo for campo, *_ in Plano.MODULOS_CONFIGURAVEIS + Plano.SUPORTES_CONFIGURAVEIS)
    ausentes = campos_comerciais.difference(CATALOGO_PIONEIRO)
    if ausentes:
        raise ValidationError('Catálogo Pioneiro sem decisão explícita para: ' + ', '.join(sorted(ausentes)))


@transaction.atomic
def inicializar_pioneiro():
    """Cria somente se ausente; preserva integralmente qualquer registro existente.

    A constraint única de codigo_plano arbitra criações simultâneas. O lock de
    linha protege diagnóstico de registro já existente, sem atualizá-lo.
    """
    _validar_cobertura_catalogo()
    try:
        plano, criado = Plano.objects.select_for_update().get_or_create(
            codigo_plano=CODIGO_PIONEIRO,
            defaults=dict(CATALOGO_PIONEIRO, descricao='', stripe_product_id=None,
                stripe_price_id_mensal=None, stripe_price_id_anual=None),
        )
    except Plano.MultipleObjectsReturned as exc:
        raise ValidationError('codigo_plano pioneiro duplicado. Corrija explicitamente a estrutura legada; nenhum plano foi alterado.') from exc
    except IntegrityError as exc:
        raise ValidationError('Há conflito de unicidade em codigo_plano ou nome do Pioneiro. Revisão administrativa necessária; nenhum plano foi sobrescrito.') from exc
    diferencas = [f'{campo}: atual={getattr(plano, campo)!r}, catálogo inicial={esperado!r}'
        for campo, esperado in CATALOGO_PIONEIRO.items() if getattr(plano, campo) != esperado]
    if diferencas:
        raise ValidationError('Pioneiro existente preservado; configuração difere do catálogo inicial. '
            'Exige revisão/correção administrativa explícita. ' + '; '.join(diferencas))
    return plano, criado
