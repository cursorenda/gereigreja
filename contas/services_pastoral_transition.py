"""Comparação observacional; não decide autorização nem reconcilia identidades."""

from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models import Q

from configuracao.models import Ministerio
from secretaria.models import Pessoa, ResponsabilidadePastoral
from secretaria.services_responsabilidade_pastoral import igrejas_sob_responsabilidade_pastoral

from .contexto_atuacao import resolver_contextos_pastorais_legados


CLASSIFICATIONS = ('MATCH', 'LEGACY_ONLY', 'EXPLICIT_ONLY', 'CONFLICT', 'NO_PERSON', 'NO_USER', 'EMPTY')


@dataclass(frozen=True)
class ComparacaoFontesPastorais:
    user_id: int | None
    pessoa_id: int | None
    ministerio_id: int
    legacy_church_ids: tuple[int, ...]
    explicit_active_church_ids: tuple[int, ...]
    closed_responsibility_ids: tuple[int, ...]
    legacy_only_church_ids: tuple[int, ...]
    explicit_only_church_ids: tuple[int, ...]
    common_church_ids: tuple[int, ...]
    classification: str
    reason_codes: tuple[str, ...]


def _comparar(*, user, pessoa, ministerio):
    reasons = []
    legacy = set()
    if user is not None:
        # O resolver revalida o User e todas as regras vigentes, sem sessão.
        legacy = {
            ctx.igreja_id for ctx in resolver_contextos_pastorais_legados(user)
            if ctx.tipo == 'pastor-local' and ctx.ministerio_id == ministerio.pk
        }
        if not user.is_active:
            reasons.append('USER_INACTIVE')
    else:
        reasons.append('NO_LINKED_USER')

    explicit = set()
    closed = ()
    if pessoa is None:
        reasons.append('CURRENT_PERSON_MISSING')
    else:
        # Histórico é informação de auditoria, não uma fonte de vigência.
        closed = tuple(ResponsabilidadePastoral.objects.filter(
            pessoa=pessoa, igreja__ministerio_id=ministerio.pk, data_fim__isnull=False,
        ).order_by('pk').values_list('pk', flat=True))
        if pessoa.igreja.ministerio_id != ministerio.pk:
            reasons.append('PERSON_TENANT_MISMATCH')
        # Para NO_USER, o conjunto ativo descreve o domínio, não um login.
        # O chamador de login só fornece a Pessoa atualmente ligada ao User.
        if user is None or user.is_active:
            explicit = set(igrejas_sob_responsabilidade_pastoral(pessoa=pessoa).filter(
                ministerio_id=ministerio.pk,
            ).values_list('pk', flat=True))

    if legacy:
        reasons.append('LEGACY_PRESENT')
    if explicit:
        reasons.append('EXPLICIT_PRESENT')
    if closed:
        reasons.append('CLOSED_HISTORY_PRESENT')

    # Ausência de identidade tem precedência classificatória; os conjuntos
    # continuam visíveis (um User sem Pessoa ainda pode ter contexto legado).
    if user is None:
        classification = 'NO_USER'
    elif pessoa is None:
        classification = 'NO_PERSON'
    elif legacy and explicit:
        classification = 'MATCH' if legacy == explicit else 'CONFLICT'
    elif legacy:
        classification = 'LEGACY_ONLY'
    elif explicit:
        classification = 'EXPLICIT_ONLY'
    else:
        classification = 'EMPTY'
    if classification == 'CONFLICT':
        reasons.append('SOURCE_SETS_DIFFER')

    return ComparacaoFontesPastorais(
        user_id=user.pk if user is not None else None,
        pessoa_id=pessoa.pk if pessoa is not None else None,
        ministerio_id=ministerio.pk,
        legacy_church_ids=tuple(sorted(legacy)),
        explicit_active_church_ids=tuple(sorted(explicit)),
        closed_responsibility_ids=closed,
        legacy_only_church_ids=tuple(sorted(legacy - explicit)),
        explicit_only_church_ids=tuple(sorted(explicit - legacy)),
        common_church_ids=tuple(sorted(legacy & explicit)),
        classification=classification,
        reason_codes=tuple(reasons),
    )


def comparar_fontes_pastorais(user, ministerio):
    """Snapshot materializado por User/Ministério, sem aplicar precedência.

    NO_PERSON prevalece sobre classificações de conjuntos, sem ocultá-los.
    Usuário inativo não possui fonte explícita ativa de login; seu histórico
    permanece auditável. Não reutiliza relações/grupos em cache do chamador.
    """
    ministerio = Ministerio.objects.get(pk=ministerio.pk)
    user_id = getattr(user, 'pk', None)
    if user_id is None:
        raise ValidationError('Informe um User persistido para comparar as fontes.')
    atual = get_user_model().objects.select_related('membro_secretaria__igreja').get(pk=user_id)
    return _comparar(user=atual, pessoa=getattr(atual, 'membro_secretaria', None), ministerio=ministerio)


def auditar_fontes_pastorais(ministerio):
    """Uma linha por login relacionado ao tenant e por Pessoa sem login.

    Inclui relações incoerentes quando há responsabilidade na Igreja do tenant,
    para não ocultar anomalias. Nunca inclui Igrejas de outros Ministérios nos
    conjuntos retornados. Não consulta usuários globalmente sem vínculo.
    """
    ministerio = Ministerio.objects.get(pk=ministerio.pk)
    users = get_user_model().objects.filter(
        Q(perfil__ministerio=ministerio)
        | Q(membro_secretaria__igreja__ministerio=ministerio)
        | Q(ministerios_administrados=ministerio)
        | Q(membro_secretaria__responsabilidades_pastorais__igreja__ministerio=ministerio)
    ).distinct().order_by('pk').select_related('membro_secretaria__igreja')
    resultados = [
        _comparar(user=user, pessoa=getattr(user, 'membro_secretaria', None), ministerio=ministerio)
        for user in users
    ]
    sem_login = Pessoa.objects.filter(
        usuario__isnull=True, responsabilidades_pastorais__igreja__ministerio=ministerio,
    ).distinct().order_by('pk').select_related('igreja')
    resultados.extend(_comparar(user=None, pessoa=pessoa, ministerio=ministerio) for pessoa in sem_login)
    return tuple(resultados)
