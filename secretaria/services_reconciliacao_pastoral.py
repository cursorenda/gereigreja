"""Decisões explícitas e leitura de continuidade; nenhuma policy de autorização.

None representa PENDING por ausência de revisão atual, sem criar linha fictícia.
Incoerência de tenant é erro explícito, nunca PENDING ou RECONCILED válido.
Validade de geração não equivale a permissão ou responsabilidade pastoral.
"""

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Exists, F, Max, OuterRef, Q
from django.utils import timezone
from configuracao.models import Igreja, Ministerio

from .models import (
    EstadoReconciliacaoPastoral, Pessoa, PessoaUsuarioVinculo,
    ReconciliacaoPastoralIdentidade, ReconciliacaoPastoralIgreja,
    ResponsabilidadePastoral,
)


class ReconciliacaoPastoralInconsistente(ValidationError):
    pass


def _alias_persistido(objeto, nome, alias=None, modelo=None):
    if modelo is not None and not isinstance(objeto, modelo):
        raise ValidationError(f'{nome} exige objeto do modelo correto.')
    state = getattr(objeto, '_state', None)
    if state is None or state.adding or not state.db or not objeto.pk:
        raise ValidationError(f'{nome} exige objeto persistido explícito.')
    if alias is not None and state.db != alias:
        raise ValidationError(f'{nome} pertence a outro banco.')
    return state.db


def obter_reconciliacao_atual_identidade(pessoa, ministerio):
    """Revisão administrativa vigente; pode ser histórica para a geração atual."""
    alias = _alias_persistido(pessoa, 'Pessoa', modelo=Pessoa)
    _alias_persistido(ministerio, 'Ministério', alias, Ministerio)
    atual = ReconciliacaoPastoralIdentidade.objects.using(alias).select_related('pessoa__igreja').filter(
        pessoa_id=pessoa.pk, ministerio_id=ministerio.pk, substituida_em__isnull=True,
    ).first()
    if atual is not None and atual.pessoa.igreja.ministerio_id != atual.ministerio_id:
        raise ReconciliacaoPastoralInconsistente('O tenant atual da Pessoa diverge do Ministério revisado.')
    return atual


def reconciliacao_identidade_atualmente_valida(reconciliacao):
    """Uma consulta ao estado persistido, sem igualdade de User como fallback ABA."""
    alias = _alias_persistido(reconciliacao, 'Reconciliação', modelo=ReconciliacaoPastoralIdentidade)
    return reconciliacoes_identidade_atualmente_validas(alias).filter(pk=reconciliacao.pk).exists()


def reconciliacoes_identidade_atualmente_validas(alias):
    """Mesma prova canônica, disponível em lote para consumidores read-only."""
    mesmo_usuario = Q(vinculo_usuario_confirmado__usuario_id=F('pessoa__usuario_id')) | Q(
        vinculo_usuario_confirmado__usuario__isnull=True, pessoa__usuario__isnull=True,
    )
    mesmo_snapshot = Q(usuario_confirmado_id=F('vinculo_usuario_confirmado__usuario_id')) | Q(
        usuario_confirmado__isnull=True, vinculo_usuario_confirmado__usuario__isnull=True,
    )
    return ReconciliacaoPastoralIdentidade.objects.using(alias).filter(
        mesmo_usuario, mesmo_snapshot,
        estado=EstadoReconciliacaoPastoral.RECONCILED, substituida_em__isnull=True,
        vinculo_usuario_confirmado__isnull=False,
        vinculo_usuario_confirmado__fim__isnull=True,
        vinculo_usuario_confirmado__pessoa_id=F('pessoa_id'),
        ministerio_id=F('pessoa__igreja__ministerio_id'),
    )


def obter_reconciliacao_valida_identidade(pessoa, ministerio):
    atual = obter_reconciliacao_atual_identidade(pessoa, ministerio)
    return atual if atual is not None and reconciliacao_identidade_atualmente_valida(atual) else None


def registrar_reconciliacao_identidade(*, pessoa, estado, revisado_por, motivo,
                                      vinculo_usuario_confirmado=None, evidencias=None):
    """Única API suportada de decisão de identidade, sem selecionar operador/policy.

    O caller deve autorizar a manutenção antes da chamada. A Pessoa define o
    alias. Locks: Pessoa -> vínculo corrente -> revisão vigente. Não adquire
    locks explícitos de User; a associação mantém Users -> Pessoa -> vínculo.
    A geração explícita é a expectativa: nunca substituí-la silenciosamente.
    """
    alias = _alias_persistido(pessoa, 'Pessoa', modelo=Pessoa)
    _alias_persistido(revisado_por, 'Revisor', alias, get_user_model())
    if estado not in EstadoReconciliacaoPastoral.values:
        raise ValidationError('Estado de reconciliação inválido; PENDING é ausência.')
    if not isinstance(motivo, str) or not motivo.strip():
        raise ValidationError('Informe o motivo da revisão.')
    if vinculo_usuario_confirmado is not None:
        _alias_persistido(vinculo_usuario_confirmado, 'Geração confirmada', alias, PessoaUsuarioVinculo)
    if (estado == EstadoReconciliacaoPastoral.RECONCILED) != (vinculo_usuario_confirmado is not None):
        raise ValidationError('RECONCILED exige geração explícita; outros estados não confirmam geração.')
    try:
        with transaction.atomic(using=alias):
            atual_pessoa = Pessoa.objects.using(alias).select_for_update().get(pk=pessoa.pk)
            ministry_id = atual_pessoa.igreja.ministerio_id
            if ministry_id is None:
                raise ValidationError('Pessoa sem Ministério canônico.')
            revisor = get_user_model().objects.using(alias).get(pk=revisado_por.pk)
            if not revisor.is_active:
                raise ValidationError('Revisor inativo.')
            current = list(PessoaUsuarioVinculo.objects.using(alias).select_for_update().filter(
                pessoa_id=atual_pessoa.pk, fim__isnull=True,
            ))
            confirmado = None
            if estado == EstadoReconciliacaoPastoral.RECONCILED:
                if len(current) != 1 or current[0].pk != vinculo_usuario_confirmado.pk:
                    raise ReconciliacaoPastoralInconsistente('A geração esperada não é a corrente da Pessoa.')
                confirmado = current[0]
                if confirmado.usuario_id != atual_pessoa.usuario_id:
                    raise ReconciliacaoPastoralInconsistente('Projeção e geração corrente divergem.')
            history = ReconciliacaoPastoralIdentidade.objects.using(alias).filter(
                pessoa_id=atual_pessoa.pk, ministerio_id=ministry_id,
            )
            anteriores = list(history.select_for_update().filter(substituida_em__isnull=True))
            if len(anteriores) > 1:
                raise ReconciliacaoPastoralInconsistente('Mais de uma revisão vigente.')
            revision = (history.aggregate(last=Max('revisao'))['last'] or 0) + 1
            instante = timezone.now()
            if anteriores:
                anterior = anteriores[0]
                anterior.substituida_em = instante
                anterior.save(using=alias, update_fields=['substituida_em'])
            return ReconciliacaoPastoralIdentidade.objects.using(alias).create(
                pessoa=atual_pessoa, ministerio_id=ministry_id, estado=estado,
                revisao=revision, revisado_por=revisor, revisado_em=instante,
                motivo=motivo, evidencias={} if evidencias is None else evidencias,
                vinculo_usuario_confirmado=confirmado,
                usuario_confirmado_id=confirmado.usuario_id if confirmado is not None else None,
            )
    except IntegrityError as exc:
        raise ReconciliacaoPastoralInconsistente('Conflito de revisão; releia o estado.') from exc


def obter_reconciliacao_atual_igreja(igreja):
    alias = _alias_persistido(igreja, 'Igreja', modelo=Igreja)
    atual = ReconciliacaoPastoralIgreja.objects.using(alias).select_related('igreja').filter(
        igreja_id=igreja.pk, substituida_em__isnull=True,
    ).first()
    if atual is not None and atual.igreja.ministerio_id != atual.ministerio_revisado_id:
        raise ReconciliacaoPastoralInconsistente('O tenant atual da Igreja diverge do Ministério revisado.')
    return atual


def reconciliacao_igreja_atualmente_valida(reconciliacao):
    """Consulta persistida; mesma Pessoa não substitui a geração pastoral revisada."""
    alias = _alias_persistido(reconciliacao, 'Reconciliação', modelo=ReconciliacaoPastoralIgreja)
    return reconciliacoes_igreja_atualmente_validas(alias).filter(pk=reconciliacao.pk).exists()


def reconciliacoes_igreja_atualmente_validas(alias):
    """Prova de geração/ausência compartilhada com a autorização em lote."""
    responsabilidades = ResponsabilidadePastoral.objects.using(alias).filter(igreja_id=OuterRef('igreja_id'))
    return ReconciliacaoPastoralIgreja.objects.using(alias).filter(
        estado=EstadoReconciliacaoPastoral.RECONCILED,
        substituida_em__isnull=True, ministerio_revisado_id=F('igreja__ministerio_id'),
    ).annotate(
        ha_vigente=Exists(responsabilidades.filter(data_fim__isnull=True)),
        ha_posterior=Exists(responsabilidades.filter(created_at__gt=OuterRef('revisado_em'))),
    ).filter(
        Q(sem_responsavel_confirmado=False, responsabilidade_pastoral_confirmada__isnull=False,
          responsabilidade_pastoral_confirmada__igreja_id=F('igreja_id'),
          responsabilidade_pastoral_confirmada__data_fim__isnull=True,
          responsabilidade_pastoral_confirmada__pessoa__igreja__ministerio_id=F('ministerio_revisado_id'))
        | Q(sem_responsavel_confirmado=True, responsabilidade_pastoral_confirmada__isnull=True,
            ha_vigente=False, ha_posterior=False),
    )


def obter_reconciliacao_valida_igreja(igreja):
    atual = obter_reconciliacao_atual_igreja(igreja)
    return atual if atual is not None and reconciliacao_igreja_atualmente_valida(atual) else None


def registrar_reconciliacao_igreja(*, igreja, estado, revisado_por, motivo,
                                  responsabilidade_pastoral_confirmada=None,
                                  confirmar_sem_responsavel=False, evidencias=None):
    """Única API suportada de decisão de Igreja; caller autoriza a manutenção.

    Igreja serializa ausência e troca de responsável pelo serviço pastoral.
    Locks: Igreja -> responsabilidade vigente -> revisão vigente. Sem locks de
    Pessoa/User; nunca infere geração ou estado vazio para o caller.
    """
    alias = _alias_persistido(igreja, 'Igreja', modelo=Igreja)
    _alias_persistido(revisado_por, 'Revisor', alias, get_user_model())
    if responsabilidade_pastoral_confirmada is not None:
        _alias_persistido(responsabilidade_pastoral_confirmada, 'Geração pastoral', alias, ResponsabilidadePastoral)
    if estado not in EstadoReconciliacaoPastoral.values:
        raise ValidationError('Estado inválido; PENDING é ausência.')
    if type(confirmar_sem_responsavel) is not bool:
        raise ValidationError('A confirmação vazia exige um booleano explícito.')
    tem_responsabilidade = responsabilidade_pastoral_confirmada is not None
    if estado == EstadoReconciliacaoPastoral.RECONCILED:
        if tem_responsabilidade == confirmar_sem_responsavel:
            raise ValidationError('RECONCILED exige exatamente uma geração ou confirmação vazia explícita.')
    elif tem_responsabilidade or confirmar_sem_responsavel:
        raise ValidationError('Somente RECONCILED pode confirmar estado pastoral.')
    if not isinstance(motivo, str) or not motivo.strip():
        raise ValidationError('Informe o motivo da revisão.')
    try:
        with transaction.atomic(using=alias):
            atual_igreja = Igreja.objects.using(alias).select_for_update().get(pk=igreja.pk)
            revisor = get_user_model().objects.using(alias).get(pk=revisado_por.pk)
            if not revisor.is_active:
                raise ValidationError('Revisor inativo.')
            atuais = list(ResponsabilidadePastoral.objects.using(alias).select_for_update().filter(
                igreja_id=atual_igreja.pk, data_fim__isnull=True,
            ))
            confirmado = None
            if tem_responsabilidade:
                if len(atuais) != 1 or atuais[0].pk != responsabilidade_pastoral_confirmada.pk:
                    raise ReconciliacaoPastoralInconsistente('A geração pastoral esperada não é a vigente da Igreja.')
                confirmado = atuais[0]
            if confirmar_sem_responsavel and atuais:
                raise ReconciliacaoPastoralInconsistente('A Igreja possui responsabilidade vigente; estado vazio rejeitado.')
            history = ReconciliacaoPastoralIgreja.objects.using(alias).filter(igreja_id=atual_igreja.pk)
            anteriores = list(history.select_for_update().filter(substituida_em__isnull=True))
            if len(anteriores) > 1:
                raise ReconciliacaoPastoralInconsistente('Mais de uma revisão vigente.')
            revision = (history.aggregate(last=Max('revisao'))['last'] or 0) + 1
            instante = timezone.now()
            for anterior in anteriores:
                anterior.substituida_em = instante
                anterior.save(using=alias, update_fields=['substituida_em'])
            return ReconciliacaoPastoralIgreja.objects.using(alias).create(
                igreja=atual_igreja, ministerio_revisado_id=atual_igreja.ministerio_id,
                estado=estado, revisao=revision, revisado_por=revisor, revisado_em=instante,
                motivo=motivo, evidencias={} if evidencias is None else evidencias,
                responsabilidade_pastoral_confirmada=confirmado,
                sem_responsavel_confirmado=confirmar_sem_responsavel,
            )
    except IntegrityError as exc:
        raise ReconciliacaoPastoralInconsistente('Conflito de revisão; releia o estado.') from exc
