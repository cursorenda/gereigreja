"""Filtros reutilizáveis de isolamento de dados da Escola Bíblica."""

from django.db.models import F, Max, Min, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce


def contexto_ebd_ativo(request):
    from contas.contexto_atuacao_sessao import TIPOS_EBD_LOCAIS, obter_contexto_atuacao_ativo

    if request is None or not hasattr(request, 'session'):
        return None
    if request.user.is_superuser or request.user.username.startswith('demo_'):
        return None
    contexto = obter_contexto_atuacao_ativo(request)
    return contexto if contexto is not None and contexto.tipo in TIPOS_EBD_LOCAIS else None


def gestao_ebd_permitida(request):
    """Interseção por request; a policy canônica acumulada permanece independente."""
    from .services_permissoes import usuario_pode_gerenciar_ebd

    contexto = contexto_ebd_ativo(request)
    return usuario_pode_gerenciar_ebd(request.user) and (
        contexto is None or contexto.tipo != 'professor-ebd'
    )


def _restringir_turmas_contexto(queryset, request):
    contexto = contexto_ebd_ativo(request)
    if contexto is not None and contexto.tipo == 'professor-ebd':
        from .services_permissoes import get_turmas_professor

        return queryset.filter(pk__in=get_turmas_professor(request.user))
    return queryset


def igrejas_ebd_do_request(request):
    """Recorte canônico, sem promover um gestor local sem vínculos a ministerial."""
    from core.utils import get_igrejas_selecionaveis, get_request_scoped_churches

    permitidas = get_igrejas_selecionaveis(request.user)
    materializadas = getattr(request, 'igrejas_permitidas', None)
    if materializadas is not None:
        permitidas = permitidas.filter(pk__in=materializadas)
    contexto = contexto_ebd_ativo(request)
    if contexto is not None:
        permitidas = permitidas.filter(pk=contexto.igreja_id, ministerio_id=contexto.ministerio_id)
    ativa_id = getattr(getattr(request, 'igreja_ativa', None), 'pk', None)
    ativa_id = ativa_id or getattr(request, 'session', {}).get('igreja_ativa_id')
    if ativa_id and permitidas.filter(pk=ativa_id).exists():
        return permitidas.filter(pk=ativa_id)
    return get_request_scoped_churches(request, permitidas)


def _com_igreja_coerente(queryset, *, diretas, relacionais):
    """Todas as fontes não nulas devem identificar UMA igreja, sem ordem arbitrária.

    Subqueries agregadas preservam a cardinalidade do queryset externo e seus
    aggregates/paginação. Min/Max iguais comprovam unicidade, não precedência.
    """
    fontes = [F(campo) for campo in diretas]
    for indice, caminho in enumerate(relacionais):
        base = queryset.model.objects.filter(pk=OuterRef('pk')).order_by().values('pk')
        for nome, agregado in (('min', Min), ('max', Max)):
            alias = f'_ebd_fonte_{indice}_{nome}'
            queryset = queryset.alias(**{
                alias: Subquery(base.annotate(valor=agregado(caminho)).values('valor')),
            })
            fontes.append(F(alias))
    queryset = queryset.alias(_ebd_igreja=Coalesce(*fontes))
    queryset = queryset.filter(_ebd_igreja__isnull=False)
    for fonte in fontes:
        queryset = queryset.filter(
            Q(**{f'{fonte.name}__isnull': True}) | Q(**{fonte.name: F('_ebd_igreja')}),
        )
    return queryset


def turmas_com_igreja_canonica(queryset):
    return _com_igreja_coerente(
        queryset, diretas=('igreja_id', 'classe__igreja_id'),
        relacionais=('membros__igreja_id',),
    )


def resolver_igreja_turma(turma):
    """ID efetivo ou None: registros ambíguos continuam armazenados, sem autorizar."""
    try:
        return turmas_com_igreja_canonica(type(turma).objects.filter(pk=turma.pk)).annotate(
            igreja_efetiva_id=F('_ebd_igreja'),
        ).values_list('igreja_efetiva_id', flat=True).get()
    except type(turma).DoesNotExist:
        return None


def aplicar_igreja_filtro_inicial(*, form, igreja_id):
    """Pré-seleciona uma igreja somente quando ela estiver disponível no formulário."""
    if not igreja_id or 'igreja' not in form.fields:
        return
    try:
        igreja_id = int(igreja_id)
    except (TypeError, ValueError):
        return
    if form.fields['igreja'].queryset.filter(pk=igreja_id).exists():
        form.fields['igreja'].initial = igreja_id


def filtrar_turmas_por_igrejas(queryset, igrejas, *, request=None):
    queryset = turmas_com_igreja_canonica(queryset).filter(_ebd_igreja__in=igrejas).distinct()
    return _restringir_turmas_contexto(queryset, request)


def filtrar_classes_por_igrejas(queryset, igrejas, *, request=None):
    queryset = _com_igreja_coerente(
        queryset, diretas=('igreja_id',),
        relacionais=('turma__igreja_id', 'turma__membros__igreja_id'),
    ).filter(_ebd_igreja__in=igrejas).distinct()
    contexto = contexto_ebd_ativo(request)
    if contexto is not None and contexto.tipo == 'professor-ebd':
        from .models import Turma

        queryset = queryset.filter(pk__in=filtrar_turmas_por_igrejas(
            Turma.objects.all(), igrejas, request=request,
        ).values('classe_id'))
    return queryset


def filtrar_alunos_por_igrejas(queryset, igrejas, *, request=None):
    from .models import Turma

    return queryset.filter(turma__in=filtrar_turmas_por_igrejas(Turma.objects.all(), igrejas, request=request)).distinct()


def filtrar_ofertas_por_igrejas(queryset, igrejas, *, request=None):
    from .models import Classe, Turma

    queryset = queryset.filter(
        Q(turma__in=filtrar_turmas_por_igrejas(Turma.objects.all(), igrejas))
        | Q(turma__isnull=True, classe__in=filtrar_classes_por_igrejas(Classe.objects.all(), igrejas))
    ).distinct()
    contexto = contexto_ebd_ativo(request)
    if contexto is not None and contexto.tipo == 'professor-ebd':
        queryset = queryset.filter(turma__in=filtrar_turmas_por_igrejas(Turma.objects.all(), igrejas, request=request))
    return queryset
