"""
secretaria/views/ajax.py
Views AJAX utilitárias: autocomplete de nomes e outros endpoints JSON menores.
"""
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from core.decorators import page_access_required
from secretaria.models import Membro
from secretaria.utils import filter_people_by_name_or_nickname, get_allowed_churches_for_membros


def _membros_da_igreja_ativa(request):
    # O guard já exige que a igreja ativa corresponda à atuação local integrada.
    igreja = getattr(request, 'igreja_ativa', None)
    if igreja is None:
        return Membro.objects.none()
    igrejas = get_allowed_churches_for_membros(request.user, igreja.ministerio)
    return Membro.objects.filter(igreja=igreja, igreja__in=igrejas)


@page_access_required('secretaria_pessoas', navegacional=False)
@require_GET
def autocomplete_nome(request):
    """Autocomplete geral de membros/visitantes pelo nome."""
    q = request.GET.get('q', '').strip()
    results = []
    if q and len(q) >= 1:
        membros = filter_people_by_name_or_nickname(
            _membros_da_igreja_ativa(request).select_related('tipo_pessoa'), q,
        ).order_by('nome')[:10]
        for m in membros:
            results.append({
                'id': m.pk,
                'nome': m.nome,
                'tipo_pessoa': m.tipo_pessoa.nome if getattr(m, 'tipo_pessoa', None) else '',
            })
    return JsonResponse({'results': results})


@page_access_required('secretaria_pessoas', navegacional=False)
@require_GET
def autocomplete_nome_membro(request):
    """Autocomplete de membros para uso em filtros de relatório."""
    termo = request.GET.get('q', '').strip()
    results = []
    if termo:
        membros = filter_people_by_name_or_nickname(_membros_da_igreja_ativa(request), termo)[:20]
        results = [{'id': m.pk, 'nome': m.nome} for m in membros]
    return JsonResponse({'results': results})
