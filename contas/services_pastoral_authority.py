"""Decisão pastoral híbrida, read-only e sem cache persistente ou de sessão."""

from dataclasses import dataclass
from enum import StrEnum

from django.contrib.auth import get_user_model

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
    user = get_user_model().objects.using(alias).select_related(
        'perfil__ministerio', 'membro_secretaria__igreja',
    ).filter(pk=user.pk, is_active=True, is_superuser=False).first()
    if user is None or not churches:
        return result
    churches = list(Igreja.objects.using(alias).filter(pk__in=result).select_related('ministerio'))
    profile = getattr(user, 'perfil', None)
    person = getattr(user, 'membro_secretaria', None)
    ministries = set(Ministerio.objects.using(alias).filter(administrador_principal=user).values_list('pk', flat=True))
    if profile:
        ministries.add(profile.ministerio_id)
    if person:
        ministries.add(person.igreja.ministerio_id)
    if profile is None or len(ministries) != 1 or profile.ministerio_id not in ministries:
        return result
    permitted = set(profile.igrejas_permitidas.using(alias).filter(
        ministerio_id=profile.ministerio_id,
    ).values_list('pk', flat=True))
    projection_invalid = False
    if person:
        links = list(PessoaUsuarioVinculo.objects.using(alias).filter(pessoa=person))
        current = [link for link in links if link.fim is None]
        projection_invalid = bool(links) and (len(current) != 1 or current[0].usuario_id != user.pk)
        identities = list(ReconciliacaoPastoralIdentidade.objects.using(alias).filter(pessoa=person))
        valid_identity_ids = set(reconciliacoes_identidade_atualmente_validas(alias).filter(
            pessoa=person,
        ).values_list('pk', flat=True))
    else:
        identities = list(ReconciliacaoPastoralIdentidade.objects.using(alias).filter(usuario_confirmado=user))
        valid_identity_ids = set()
        projection_invalid = PessoaUsuarioVinculo.objects.using(alias).filter(usuario=user).exists()
    identity_state = EstadoPastoral.INVALID if projection_invalid else _estado(identities, valid_identity_ids)
    if person and identity_state == EstadoPastoral.PENDING:
        # Mudar o User para uma Pessoa ainda não revisada não apaga a prova
        # histórica da identidade anterior nem reabre o fallback por ausência.
        if ReconciliacaoPastoralIdentidade.objects.using(alias).filter(
            usuario_confirmado=user,
        ).exclude(pessoa=person).exists():
            identity_state = EstadoPastoral.STALE
    rows = list(ReconciliacaoPastoralIgreja.objects.using(alias).filter(
        igreja_id__in=result,
    ).select_related('responsabilidade_pastoral_confirmada'))
    valid_church_ids = set(reconciliacoes_igreja_atualmente_validas(alias).filter(
        igreja_id__in=result,
    ).values_list('pk', flat=True))
    by_church = {c.pk: [] for c in churches}
    for row in rows:
        by_church[row.igreja_id].append(row)
    legacy_ids = None
    for church in churches:
        church_rows = by_church[church.pk]
        church_state = _estado(church_rows, valid_church_ids)
        reason = None
        allowed = False
        source = 'DENY'
        if (church.pk not in permitted or church.ministerio_id != profile.ministerio_id
                or not church.ministerio.ativo):
            reason = 'CHURCH_OUTSIDE_SCOPE'
        elif identity_state not in {EstadoPastoral.PENDING, EstadoPastoral.RECONCILED_VALID}:
            reason = 'IDENTITY_' + identity_state
        elif church_state not in {EstadoPastoral.PENDING, EstadoPastoral.RECONCILED_VALID}:
            reason = 'CHURCH_' + church_state
        elif identity_state != church_state:
            reason = 'MIXED_TRANSITION_STATE'
        elif identity_state == EstadoPastoral.RECONCILED_VALID:
            record = next(r for r in church_rows if r.substituida_em is None)
            responsibility = record.responsabilidade_pastoral_confirmada
            allowed = responsibility is not None and person is not None and responsibility.pessoa_id == person.pk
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
