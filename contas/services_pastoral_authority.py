"""Decisão pastoral híbrida, read-only e sem cache persistente ou de sessão."""

from dataclasses import dataclass
from enum import StrEnum

from django.contrib.auth import get_user_model
from django.db.models import Count, Exists, OuterRef, Subquery

from configuracao.models import Igreja, Ministerio
from secretaria.models import (
    PessoaUsuarioVinculo, ReconciliacaoPastoralIdentidade, ReconciliacaoPastoralIgreja,
)
from secretaria.services_reconciliacao_pastoral import (
    reconciliacoes_identidade_atualmente_validas, reconciliacoes_igreja_atualmente_validas,
)


class EstadoPastoral(StrEnum):
    RECONCILED_VALID = 'RECONCILED_VALID'
    PENDING = 'PENDING'
    CONFLICT = 'CONFLICT'
    SUSPENDED = 'SUSPENDED'
    STALE = 'STALE'
    INVALID = 'INVALID'


@dataclass(frozen=True)
class DecisaoPastoral:
    allowed: bool
    source: str
    deny_reason: str | None
    identity_state: EstadoPastoral
    church_state: EstadoPastoral


def _estado(rows, valid_ids):
    if not rows:
        return EstadoPastoral.PENDING
    current = [r for r in rows if r.substituida_em is None]
    if not current:
        return EstadoPastoral.STALE
    if len(current) != 1:
        return EstadoPastoral.INVALID
    record = current[0]
    if record.estado in {'CONFLICT', 'SUSPENDED'}:
        return EstadoPastoral(record.estado)
    if record.estado != 'RECONCILED':
        return EstadoPastoral.INVALID
    return EstadoPastoral.RECONCILED_VALID if record.pk in valid_ids else EstadoPastoral.STALE


def _resumo_revisao(queryset, history, valid):
    current = history.filter(substituida_em__isnull=True)
    return queryset.annotate(
        _review_exists=Exists(history),
        _review_count=Subquery(current.order_by().values('igreja_id').annotate(n=Count('pk')).values('n')),
        _review_state=Subquery(current.values('estado')[:1]),
        _review_valid=Exists(valid),
        _pastor_person=Subquery(current.values('responsabilidade_pastoral_confirmada__pessoa_id')[:1]),
    )


def _estado_igreja(church):
    if not church._review_exists:
        return EstadoPastoral.PENDING
    if not church._review_count:
        return EstadoPastoral.STALE
    if church._review_count != 1:
        return EstadoPastoral.INVALID
    if church._review_state in {'CONFLICT', 'SUSPENDED'}:
        return EstadoPastoral(church._review_state)
    if church._review_state != 'RECONCILED':
        return EstadoPastoral.INVALID
    return EstadoPastoral.RECONCILED_VALID if church._review_valid else EstadoPastoral.STALE


def decidir_autoridade_pastoral(user, igrejas):
    """Uma matriz para todas as Igrejas solicitadas; provas carregadas em lote.

    Os objetos persistidos definem o alias. Escopo de perfil/tenant é condição
    necessária; capabilities e contexto ativo continuam responsabilidade dos
    consumidores. Não há seleção automática de papel nem alteração de vínculos.
    """
    churches = list(igrejas)
    denied = DecisaoPastoral(False, 'DENY', 'INVALID_INPUT', EstadoPastoral.INVALID, EstadoPastoral.INVALID)
    result = {getattr(c, 'pk', None): denied for c in churches}
    state = getattr(user, '_state', None)
    if (not isinstance(user, get_user_model()) or state.adding or not state.db or not user.pk):
        return result
    alias = state.db
    if any(not isinstance(c, Igreja) or c._state.adding or c._state.db != alias or not c.pk for c in churches):
        return result
    links = PessoaUsuarioVinculo.objects.using(alias).filter(pessoa_id=OuterRef('membro_secretaria__pk'))
    user = get_user_model().objects.using(alias).select_related(
        'perfil__ministerio', 'membro_secretaria__igreja',
    ).annotate(
        _other_owner=Exists(Ministerio.objects.using(alias).filter(
            administrador_principal_id=OuterRef('pk'),
        ).exclude(pk=OuterRef('perfil__ministerio_id'))),
        _has_links=Exists(links),
        _current_link_count=Subquery(links.filter(fim__isnull=True).order_by().values('pessoa_id').annotate(
            n=Count('pk'),
        ).values('n')),
        _coherent_link=Exists(links.filter(fim__isnull=True, usuario_id=OuterRef('pk'))),
        _has_user_links=Exists(PessoaUsuarioVinculo.objects.using(alias).filter(usuario_id=OuterRef('pk'))),
        _other_identity=Exists(ReconciliacaoPastoralIdentidade.objects.using(alias).filter(
            usuario_confirmado_id=OuterRef('pk'),
        ).exclude(pessoa_id=OuterRef('membro_secretaria__pk'))),
    ).filter(pk=user.pk, is_active=True, is_superuser=False).first()
    if user is None or not churches:
        return result
    profile = getattr(user, 'perfil', None)
    person = getattr(user, 'membro_secretaria', None)
    if (profile is None or user._other_owner
            or (person is not None and person.igreja.ministerio_id != profile.ministerio_id)):
        return result
    projection_invalid = False
    if person:
        projection_invalid = user._has_links and (user._current_link_count != 1 or not user._coherent_link)
        identities = list(ReconciliacaoPastoralIdentidade.objects.using(alias).filter(pessoa=person).annotate(
            _valid=Exists(reconciliacoes_identidade_atualmente_validas(alias).filter(pk=OuterRef('pk'))),
        ))
        valid_identity_ids = {r.pk for r in identities if r._valid}
    else:
        identities = list(ReconciliacaoPastoralIdentidade.objects.using(alias).filter(usuario_confirmado=user))
        valid_identity_ids = set()
        projection_invalid = user._has_user_links
    identity_state = EstadoPastoral.INVALID if projection_invalid else _estado(identities, valid_identity_ids)
    if person and identity_state == EstadoPastoral.PENDING:
        # Mudar o User para uma Pessoa ainda não revisada não apaga a prova
        # histórica da identidade anterior nem reabre o fallback por ausência.
        if user._other_identity:
            identity_state = EstadoPastoral.STALE
    churches = list(_resumo_revisao(
        Igreja.objects.using(alias).filter(pk__in=result).select_related('ministerio').annotate(
            _permitted=Exists(Igreja.objects.using(alias).filter(
                pk=OuterRef('pk'), usuarios_permitidos__pk=profile.pk,
            )),
        ),
        ReconciliacaoPastoralIgreja.objects.using(alias).filter(igreja_id=OuterRef('pk')),
        reconciliacoes_igreja_atualmente_validas(alias).filter(igreja_id=OuterRef('pk')),
    ))
    legacy_ids = None
    for church in churches:
        church_state = _estado_igreja(church)
        reason = None
        allowed = False
        source = 'DENY'
        if (not church._permitted or church.ministerio_id != profile.ministerio_id
                or not church.ministerio.ativo):
            reason = 'CHURCH_OUTSIDE_SCOPE'
        elif identity_state not in {EstadoPastoral.PENDING, EstadoPastoral.RECONCILED_VALID}:
            reason = 'IDENTITY_' + identity_state
        elif church_state not in {EstadoPastoral.PENDING, EstadoPastoral.RECONCILED_VALID}:
            reason = 'CHURCH_' + church_state
        elif identity_state != church_state:
            reason = 'MIXED_TRANSITION_STATE'
        elif identity_state == EstadoPastoral.RECONCILED_VALID:
            allowed = person is not None and church._pastor_person == person.pk
            source = 'EXPLICIT_RECONCILED' if allowed else 'DENY'
            reason = None if allowed else 'NOT_EXPLICIT_PASTOR'
        else:
            if legacy_ids is None:
                from .contexto_atuacao import resolver_contextos_pastorais_legados
                legacy_ids = {ctx.igreja_id for ctx in resolver_contextos_pastorais_legados(user)}
            allowed = church.pk in legacy_ids
            source = 'LEGACY_PENDING' if allowed else 'DENY'
            reason = None if allowed else 'NO_LEGACY_AUTHORITY'
        result[church.pk] = DecisaoPastoral(allowed, source, reason, identity_state, church_state)
    return result


def pode_exercer_pastorado(user, igreja):
    if igreja is None:
        return False
    return decidir_autoridade_pastoral(user, [igreja])[igreja.pk].allowed


def possui_autoridade_pastoral(user):
    state = getattr(user, '_state', None)
    if state is None or state.adding or not state.db:
        return False
    churches = Igreja.objects.using(state.db).filter(usuarios_permitidos__user_id=user.pk)
    return any(d.allowed for d in decidir_autoridade_pastoral(user, churches).values())
