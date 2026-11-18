"""Leitura administrativa apenas: não comprova autorização ou continuidade de login.

None representa PENDING por ausência de revisão atual, sem criar linha fictícia.
Incoerência de tenant é erro explícito, nunca PENDING ou RECONCILED válido.
USER_ASSOCIATION_CONTINUITY_PROVEN=False
"""

from django.core.exceptions import ValidationError

from .models import ReconciliacaoPastoralIdentidade, ReconciliacaoPastoralIgreja


class ReconciliacaoPastoralInconsistente(ValidationError):
    pass


def obter_reconciliacao_atual_identidade(pessoa, ministerio):
    atual = ReconciliacaoPastoralIdentidade.objects.select_related('pessoa__igreja').filter(
        pessoa_id=pessoa.pk, ministerio_id=ministerio.pk, substituida_em__isnull=True,
    ).first()
    if atual is not None and atual.pessoa.igreja.ministerio_id != atual.ministerio_id:
        raise ReconciliacaoPastoralInconsistente('O tenant atual da Pessoa diverge do Ministério revisado.')
    return atual


def obter_reconciliacao_atual_igreja(igreja):
    atual = ReconciliacaoPastoralIgreja.objects.select_related('igreja').filter(
        igreja_id=igreja.pk, substituida_em__isnull=True,
    ).first()
    if atual is not None and atual.igreja.ministerio_id != atual.ministerio_revisado_id:
        raise ReconciliacaoPastoralInconsistente('O tenant atual da Igreja diverge do Ministério revisado.')
    return atual
