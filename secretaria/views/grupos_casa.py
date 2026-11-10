"""
secretaria/views/grupos_casa.py
Views para grupos/casas: listagem, detalhe, criação, edição, agrupamento automático.
"""
import logging
import re

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST

from contas.contexto_atuacao_sessao import obter_contexto_atuacao_ativo
from core.decorators import page_access_required
from core.utils import get_ministerio_or_error
from secretaria.forms_grupocasa import GrupoCasaForm, VisitaGrupoCasaForm
from secretaria.models import AcompanhamentoVisita, GrupoCasa, Membro
from secretaria.utils import (
    agrupar_apply_from_preview,
    agrupar_preview_for_queryset,
    filter_people_by_name_or_nickname,
    get_allowed_churches_for_membros,
    has_membro_edit_permission,
    is_admin_org,
)

from secretaria.views._helpers import (
    get_request_scoped_churches, igrejas_da_atuacao_secretaria,
    is_admin_or_pastor, is_admin_or_pastor_local,
)

logger = logging.getLogger(__name__)


def _normalize_people_ids(raw_values):
    """Normaliza IDs vindos do POST aceitando separadores de locale (ex.: 1.120)."""
    ids = []
    for raw in raw_values:
        text = str(raw or '').strip()
        if not text:
            continue
        if not re.fullmatch(r'[0-9\.,\s-]+', text):
            continue
        digits = re.sub(r'\D', '', text)
        if digits:
            ids.append(digits)
    return list(dict.fromkeys(ids))


def _serialize_selected_people(people_qs):
    data = []
    for p in people_qs:
        tipo_nome = p.tipo_pessoa.nome if getattr(p, 'tipo_pessoa', None) else ''
        igreja_nome = p.igreja.nome_igreja if getattr(p, 'igreja', None) else ''
        extra = ' - '.join([x for x in [tipo_nome, igreja_nome] if x])
        data.append({
            'id': str(p.pk),
            'nome': p.nome,
            'extra': extra,
        })
    return data


@login_required
@page_access_required('secretaria_grupos_casa', navegacional=False)
@require_GET
def buscar_pessoas_grupo_casa(request):
    """Busca paginada de pessoas para vincular em Grupo/Casa, respeitando escopo do usuário."""
    ministerio = get_ministerio_or_error(request)
    allowed_churches = get_allowed_churches_for_membros(request.user, ministerio)
    scoped_churches = get_request_scoped_churches(request, allowed_churches)

    grupo_id = request.GET.get('grupo_id')
    status_permitidos = ['Ativo', 'Desligado', 'Em Disciplina']

    if grupo_id:
        grupo = get_object_or_404(GrupoCasa, pk=grupo_id)
        try:
            if not (request.igreja_ativa and allowed_churches.filter(pk=request.igreja_ativa.pk).exists()) and allowed_churches.exists():
                if not allowed_churches.filter(pk=grupo.igreja_id).exists() and not is_admin_org(request.user):
                    raise PermissionDenied('Sem permissão para buscar pessoas deste grupo')
        except PermissionDenied:
            raise Http404()

        base_qs = Membro.objects.filter(
            igreja_id=grupo.igreja_id,
            status_pessoa__nome__in=status_permitidos,
        )
    else:
        base_qs = Membro.objects.filter(
            igreja__in=scoped_churches,
            status_pessoa__nome__in=status_permitidos,
        )

    termo = (request.GET.get('q') or '').strip()
    if termo:
        base_qs = filter_people_by_name_or_nickname(base_qs, termo)

    somente_sem_vinculo = str(request.GET.get('somente_sem_vinculo', '')).strip().lower() in {'1', 'true', 'on', 'yes'}
    if somente_sem_vinculo:
        base_qs = base_qs.filter(grupo_casa__isnull=True)

    try:
        page = max(int(request.GET.get('page', 1)), 1)
    except (TypeError, ValueError):
        page = 1

    page_size = 25
    start = (page - 1) * page_size
    end = start + page_size

    selected_ids = set(_normalize_people_ids(request.GET.getlist('selected_ids')))

    total = base_qs.count()
    rows = list(
        base_qs
        .select_related('tipo_pessoa', 'igreja', 'grupo_casa')
        .order_by('nome')[start:end]
    )

    results = []
    for p in rows:
        tipo_nome = p.tipo_pessoa.nome if getattr(p, 'tipo_pessoa', None) else ''
        igreja_nome = p.igreja.nome_igreja if getattr(p, 'igreja', None) else ''
        extra = ' - '.join([x for x in [tipo_nome, igreja_nome] if x])
        grupo_vinculado = getattr(p, 'grupo_casa', None)
        possui_vinculo = bool(grupo_vinculado)
        vinculo_atual = bool(grupo_vinculado and grupo_id and str(grupo_vinculado.pk) == str(grupo_id))

        if possui_vinculo:
            grupo_nome = (grupo_vinculado.nome or '').strip() if grupo_vinculado else ''
            grupo_ref = grupo_nome or f'Rua {grupo_vinculado.rua}, {grupo_vinculado.numero}'
            vinculo_texto = f'Vinculado: {grupo_ref}'
        else:
            vinculo_texto = 'Sem vínculo'

        results.append({
            'id': str(p.pk),
            'nome': p.nome,
            'extra': extra,
            'possui_vinculo': possui_vinculo,
            'vinculo_atual': vinculo_atual,
            'vinculo_texto': vinculo_texto,
            'checked': str(p.pk) in selected_ids,
        })

    return JsonResponse({
        'results': results,
        'pagination': {
            'page': page,
            'page_size': page_size,
            'total': total,
            'has_prev': page > 1,
            'has_next': end < total,
        },
    })


@require_POST
@csrf_protect
@staff_member_required
@page_access_required('secretaria_grupos_casa', navegacional=False)
def limpar_grupos_casa_vazios(request):
    """Remove grupos vazios apenas na igreja da atuação local."""
    contexto = obter_contexto_atuacao_ativo(request)
    if (
        contexto is None
        or contexto.tipo not in {'pastor-local', 'secretario-local'}
        or contexto.igreja_id != getattr(getattr(request, 'igreja_ativa', None), 'pk', None)
    ):
        raise PermissionDenied
    qs = GrupoCasa.objects.filter(
        igreja_id=contexto.igreja_id, igreja__ministerio_id=contexto.ministerio_id,
    ).annotate(num_pessoas=Count('pessoas'))
    empty_qs = qs.filter(num_pessoas=0)
    total = empty_qs.count()
    deleted = 0
    skipped = 0
    for g in empty_qs:
        if g.visitas.exists():
            skipped += 1
            continue
        g.delete()
        deleted += 1
    if deleted:
        messages.success(request, f"{deleted} grupo(s)/casa(s) vazios removidos com sucesso.")
    if skipped:
        messages.warning(request, f"{skipped} grupo(s)/casa(s) não removidos pois possuem visitas associadas.")
    if not deleted and not skipped:
        messages.info(request, "Nenhum grupo/casa vazio encontrado para remover.")
    return redirect('secretaria:lista_grupos_casa')


@login_required
@page_access_required('secretaria_grupos_casa')
def lista_grupos_casa(request):
    """Lista de GrupoCasa (casas/famílias) com escopo por igreja/ministerio."""
    ministerio = get_ministerio_or_error(request)
    allowed_churches = get_allowed_churches_for_membros(request.user, ministerio)

    if request.igreja_ativa and allowed_churches.filter(pk=request.igreja_ativa.pk).exists():
        qs = GrupoCasa.objects.filter(igreja=request.igreja_ativa)
    elif allowed_churches.exists():
        qs = GrupoCasa.objects.filter(igreja__in=allowed_churches)
    elif is_admin_org(request.user):
        qs = GrupoCasa.objects.filter(igreja__ministerio=ministerio)
    else:
        qs = GrupoCasa.objects.none()

    q = request.GET.get('q')
    if q:
        qs = qs.filter(Q(rua__icontains=q) | Q(nome__icontains=q) | Q(bairro__icontains=q) | Q(cep__icontains=q))

    qs = qs.order_by('rua', 'numero')
    can_agrupar = is_admin_or_pastor(request.user) or is_admin_or_pastor_local(request.user)
    try:
        can_edit_grupo = is_admin_or_pastor(request.user) or has_membro_edit_permission(request.user)
    except Exception:
        can_edit_grupo = is_admin_or_pastor(request.user)

    status_permitidos = ['Ativo', 'Desligado', 'Em Disciplina']
    grupos = list(qs.select_related('igreja', 'responsavel').prefetch_related('pessoas__status_pessoa'))
    for g in grupos:
        g.membros_permitidos = g.pessoas.filter(status_pessoa__nome__in=status_permitidos)

    context = {
        'grupos': grupos,
        'titulo_pagina': 'Grupos / Casas',
        'query': q,
        'ministerio': ministerio,
        'igreja_selecionada': str(request.igreja_ativa.pk) if hasattr(request, 'igreja_ativa') and request.igreja_ativa else (request.GET.get('igreja') or ''),
        'can_agrupar_grupos': can_agrupar,
        'can_edit_grupo': can_edit_grupo,
    }
    return render(request, 'secretaria/grupocasa_list.html', context)


def _igreja_para_agrupamento(request):
    contexto = obter_contexto_atuacao_ativo(request)
    igreja = getattr(request, 'igreja_ativa', None)
    if (
        contexto is None or contexto.tipo not in {'pastor-local', 'secretario-local'}
        or igreja is None or contexto.igreja_id != igreja.pk
        or contexto.ministerio_id != igreja.ministerio_id
        or not get_allowed_churches_for_membros(request.user, igreja.ministerio).filter(pk=igreja.pk).exists()
    ):
        raise PermissionDenied
    return igreja


def _pessoas_para_agrupamento(request):
    igreja = _igreja_para_agrupamento(request)
    return Membro.objects.filter(
        Q(rua__isnull=False) | Q(cep__isnull=False),
        igreja=igreja, status_pessoa__nome__in=('Ativo', 'Desligado', 'Em Disciplina'),
    ).order_by('rua', 'numero_casa', 'pk')


@require_GET
@page_access_required('secretaria_grupos_casa')
def agrupar_grupos_preview(request):
    """Preview das mudanças que o agrupamento faria por endereço."""
    people_qs = _pessoas_para_agrupamento(request)

    rows = agrupar_preview_for_queryset(people_qs.select_related('grupo_casa'))
    actionable_rows = [r for r in rows if r.get('is_actionable')]
    resolved_rows = [r for r in rows if r.get('suggested_action') == 'already_resolved']
    conflict_rows = [r for r in rows if r.get('suggested_action') == 'conflict_multiple_groups']
    ignored_rows = [
        r for r in rows
        if not r.get('is_actionable') and r.get('suggested_action') not in {'already_resolved', 'conflict_multiple_groups'}
    ]

    context = {
        'rows': actionable_rows,
        'resolved_rows': resolved_rows,
        'conflict_rows': conflict_rows,
        'ignored_rows': ignored_rows,
        'all_rows_count': len(rows),
        'to_apply_count': len(actionable_rows),
        'resolved_count': len(resolved_rows),
        'conflict_count': len(conflict_rows),
        'ignored_count': len(ignored_rows),
        'titulo_pagina': 'Preview: Agrupar Grupos / Casas por Endereço',
    }
    return render(request, 'secretaria/agrupar_grupos_preview.html', context)


@require_POST
@csrf_protect
@page_access_required('secretaria_grupos_casa', navegacional=False)
@transaction.atomic
def agrupar_grupos_apply(request):
    """Aplica o agrupamento (cria GrupoCasa e associa pessoas)."""
    people_qs = _pessoas_para_agrupamento(request)
    if request.POST.keys() - {'csrfmiddlewaretoken', 'selected_rows'}:
        return HttpResponseBadRequest('Seleção de agrupamento inválida.')
    selecionadas = set(request.POST.getlist('selected_rows'))
    rows = agrupar_preview_for_queryset(
        people_qs.select_related('grupo_casa').select_for_update(of=('self', 'pessoa_ptr')),
    )
    aplicaveis = {r['row_key']: r for r in rows if r['is_actionable']}
    if selecionadas - aplicaveis.keys():
        return HttpResponseBadRequest('Seleção de agrupamento inválida ou desatualizada.')
    to_apply = [r for chave, r in aplicaveis.items() if chave in selecionadas]
    igreja_id = request.igreja_ativa.pk
    grupos_ids = {r['target_group_id'] for r in to_apply if r['target_group_id']}
    grupos_validos = set(GrupoCasa.objects.select_for_update().filter(
        igreja_id=igreja_id, pk__in=grupos_ids,
    ).values_list('pk', flat=True))
    if grupos_validos != grupos_ids:
        return HttpResponseBadRequest('A seleção contém um grupo fora da igreja da atuação.')

    result = {'created': 0, 'updated': 0, 'skipped_existing': 0}
    if to_apply:
        result = agrupar_apply_from_preview(to_apply, igreja_atuacao_id=igreja_id)
        messages.success(
            request,
            (
                f"Agrupamento aplicado em {len(to_apply)} endereço(s): {result.get('created', 0)} grupos criados, "
                f"{result.get('updated', 0)} pessoas atualizadas e "
                f"{result.get('skipped_existing', 0)} vínculo(s) manual(is) preservado(s)."
            )
        )
    else:
        messages.info(request, 'Nenhum agrupamento com 2+ pessoas detectado; nada foi aplicado.')

    return redirect('secretaria:lista_grupos_casa')


@require_POST
@csrf_protect
@page_access_required('secretaria_grupos_casa', navegacional=False)
@transaction.atomic
def reagrupar_grupo_casa(request, grupo_id):
    """Reagrupar moradores do GrupoCasa por endereço."""
    igreja = _igreja_para_agrupamento(request)
    if request.POST.keys() - {'csrfmiddlewaretoken'}:
        return HttpResponseBadRequest('Seleção de reagrupamento inválida.')
    grupo = get_object_or_404(GrupoCasa.objects.select_for_update(), pk=grupo_id, igreja=igreja)
    if grupo.pessoas.exclude(igreja=igreja).exists():
        return HttpResponseBadRequest('O grupo contém pessoas fora da igreja da atuação.')
    people_qs = Membro.objects.select_for_update(of=('self', 'pessoa_ptr')).filter(
        grupo_casa=grupo, igreja=igreja,
        status_pessoa__nome__in=('Ativo', 'Desligado', 'Em Disciplina'),
    ).select_related('grupo_casa')
    people_qs = people_qs.filter(Q(rua__isnull=False) | Q(cep__isnull=False)).order_by('rua', 'numero_casa')

    rows = agrupar_preview_for_queryset(people_qs)
    to_apply = [r for r in rows if r.get('count', 0) >= 2]

    if to_apply:
        result = agrupar_apply_from_preview(to_apply, igreja_atuacao_id=igreja.pk)
        messages.success(
            request,
            (
                f"Reagrupamento aplicado: {result.get('created',0)} grupos criados, "
                f"{result.get('updated',0)} pessoas atualizadas e "
                f"{result.get('skipped_existing', 0)} vínculo(s) manual(is) preservado(s)."
            )
        )
    else:
        messages.info(request, 'Nenhum agrupamento com 2+ pessoas detectado para este grupo; nada foi aplicado.')

    return redirect('secretaria:detalhe_grupo_casa', grupo_id=grupo.id)


@page_access_required('secretaria_grupos_casa')
def detalhe_grupo_casa(request, grupo_id):
    """Detalhe de GrupoCasa; GET mostra membros e histórico de visitas, POST cria VisitaGrupoCasa."""
    ministerio = get_ministerio_or_error(request)
    igrejas = igrejas_da_atuacao_secretaria(request, get_allowed_churches_for_membros(request.user, ministerio))
    grupo = get_object_or_404(GrupoCasa, pk=grupo_id, igreja__in=igrejas)

    status_permitidos = ['Ativo', 'Desligado', 'Em Disciplina']
    membros = grupo.pessoas.filter(
        igreja__in=igrejas, status_pessoa__nome__in=status_permitidos,
    ).select_related('tipo_pessoa', 'status_pessoa')
    visitas = grupo.visitas.all().order_by('-data')[:50]

    if request.method == 'POST':
        form = VisitaGrupoCasaForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                visita = form.save(commit=False)
                visita.grupo_casa = grupo
                visita.responsavel = request.user
                visita.num_membros = membros.count()
                visita.save()
                if form.cleaned_data.get('marcar_todos'):
                    acompanhamentos = []
                    for p in membros:
                        acompanhamentos.append(AcompanhamentoVisita(
                            membro=p,
                            responsavel=request.user,
                            visita_grupo_casa=visita,
                            tipo_contato='visita',
                            resultado=form.cleaned_data.get('resultado') or '',
                            observacao=form.cleaned_data.get('observacao') or ''
                        ))
                    AcompanhamentoVisita.objects.bulk_create(acompanhamentos)
                messages.success(request, 'Visita registrada com sucesso!')
                return redirect('secretaria:detalhe_grupo_casa', grupo_id=grupo.id)
        else:
            messages.error(request, 'Erro ao registrar visita. Verifique os campos.')
    else:
        form = VisitaGrupoCasaForm()

    try:
        can_agrupar_local = is_admin_or_pastor(request.user)
    except Exception:
        can_agrupar_local = False

    context = {
        'grupo': grupo,
        'membros': membros,
        'visitas': visitas,
        'form': form,
        'titulo_pagina': f'Grupo / Casa: {grupo.nome or (grupo.rua or "")}',
        'ministerio': ministerio,
        'can_edit_grupo': (is_admin_or_pastor(request.user) or has_membro_edit_permission(request.user)),
        'can_agrupar_local': can_agrupar_local,
    }
    return render(request, 'secretaria/grupocasa_detail.html', context)


@login_required
@page_access_required('secretaria_grupos_casa')
def criar_grupo_casa(request):
    """Cria um novo GrupoCasa. Se houver `request.igreja_ativa`, vincula automaticamente."""
    ministerio = get_ministerio_or_error(request)
    allowed_churches = get_allowed_churches_for_membros(request.user, ministerio)
    scoped_churches = get_request_scoped_churches(request, allowed_churches)

    if request.method == 'POST':
        pessoas_ids_raw = request.POST.getlist('pessoas_ids')
    else:
        pessoas_ids_raw = request.GET.getlist('pessoas_ids')
        pessoa_id_single = (request.GET.get('pessoa_id') or '').strip()
        if pessoa_id_single:
            pessoas_ids_raw.append(pessoa_id_single)

    pessoas_ids_selecionadas = pessoas_ids_raw
    pessoas_ids_selecionadas = _normalize_people_ids(pessoas_ids_selecionadas)

    pessoas_selecionadas_qs = Membro.objects.filter(
        pk__in=pessoas_ids_selecionadas,
        igreja__in=scoped_churches,
    ).select_related('tipo_pessoa', 'igreja').order_by('nome')

    if request.method == 'POST':
        form = GrupoCasaForm(request.POST)
        if form.is_valid():
            grupo = form.save(commit=False)
            if hasattr(request, 'igreja_ativa') and request.igreja_ativa and scoped_churches.filter(pk=request.igreja_ativa.pk).exists():
                grupo.igreja = request.igreja_ativa
            else:
                try:
                    if getattr(scoped_churches, 'count', None) and scoped_churches.count() == 1:
                        grupo.igreja = scoped_churches.first()
                except Exception as exc:
                    logger.warning('criar_grupo_casa: falha ao inferir igreja única permitida: %s', exc)
            grupo.responsavel = request.user
            if not getattr(grupo, 'igreja', None):
                messages.error(request, 'Não foi possível determinar a igreja para o novo grupo. Verifique sua seleção de igreja/permissões.')
            else:
                from django.db import transaction

                with transaction.atomic():
                    grupo.save()
                    if pessoas_ids_selecionadas:
                        pessoas_para_vincular = Membro.objects.filter(
                            pk__in=pessoas_ids_selecionadas,
                            igreja_id=grupo.igreja_id,
                        )
                        pessoas_para_vincular.update(grupo_casa=grupo)

                if pessoas_ids_selecionadas:
                    messages.success(request, f'Grupo/Casa criado e {len(pessoas_ids_selecionadas)} pessoa(s) vinculada(s) com sucesso!')
                else:
                    messages.success(request, 'Grupo/Casa criado com sucesso!')
                return redirect('secretaria:detalhe_grupo_casa', grupo_id=grupo.id)
    else:
        initial_data = {}

        # Permite sobrescrever por query string quando necessário.
        query_initial_map = {
            'nome': 'nome',
            'rua': 'rua',
            'numero': 'numero',
            'complemento': 'complemento',
            'bairro': 'bairro',
            'cidade': 'cidade',
            'estado': 'estado',
            'cep': 'cep',
            'referencia': 'referencia',
        }
        for query_key, form_key in query_initial_map.items():
            value = (request.GET.get(query_key) or '').strip()
            if value:
                initial_data[form_key] = value

        # Se veio de "Corrigir vínculo" com pessoa(s) pré-selecionada(s),
        # pré-preenche o endereço com base no primeiro cadastro disponível.
        if pessoas_selecionadas_qs.exists():
            pessoa_ref = pessoas_selecionadas_qs.first()
            auto_initial = {
                'rua': (getattr(pessoa_ref, 'rua', None) or '').strip(),
                'numero': (getattr(pessoa_ref, 'numero_casa', None) or '').strip(),
                'complemento': (getattr(pessoa_ref, 'complemento', None) or '').strip(),
                'bairro': (getattr(pessoa_ref, 'bairro_distrito', None) or '').strip(),
                'cidade': (getattr(pessoa_ref, 'cidade', None) or '').strip(),
                'estado': (getattr(pessoa_ref, 'estado', None) or '').strip(),
                'cep': (getattr(pessoa_ref, 'cep', None) or '').strip(),
            }
            for key, value in auto_initial.items():
                if value and not initial_data.get(key):
                    initial_data[key] = value

            # Sugere nome premium e legível quando vier de vínculo individual.
            if not initial_data.get('nome'):
                nome_ref = (getattr(pessoa_ref, 'nome', None) or '').strip()
                primeiro_nome = nome_ref.split(' ')[0] if nome_ref else 'Responsável'
                rua_ref = auto_initial.get('rua', '')
                numero_ref = auto_initial.get('numero', '')
                if rua_ref:
                    endereco_curto = rua_ref.title()
                    if numero_ref:
                        endereco_curto = f"{endereco_curto}, {numero_ref}"
                    initial_data['nome'] = f"Casa do {primeiro_nome} — {endereco_curto}"
                else:
                    initial_data['nome'] = f"Casa do {primeiro_nome}"

        form = GrupoCasaForm(initial=initial_data)

    context = {
        'form': form,
        'titulo_pagina': 'Criar Novo Grupo / Casa',
        'ministerio': ministerio,
        'pessoas_ids_selecionadas': pessoas_ids_selecionadas,
        'selected_people_seed': _serialize_selected_people(pessoas_selecionadas_qs),
        'modo_vincular_pessoas': True,
    }
    return render(request, 'secretaria/grupocasa_form.html', context)


@login_required
@page_access_required('secretaria_grupos_casa')
def editar_grupo_casa(request, grupo_id):
    """Editar um GrupoCasa existente."""
    ministerio = get_ministerio_or_error(request)
    allowed_churches = get_allowed_churches_for_membros(request.user, ministerio)
    scoped_churches = get_request_scoped_churches(request, allowed_churches)
    grupo = get_object_or_404(GrupoCasa, pk=grupo_id)

    try:
        if not (request.igreja_ativa and allowed_churches.filter(pk=request.igreja_ativa.pk).exists()) and allowed_churches.exists():
            if not allowed_churches.filter(pk=grupo.igreja_id).exists() and not is_admin_org(request.user):
                raise PermissionDenied('Sem permissão para editar este grupo')
    except PermissionDenied:
        raise Http404()

    pessoas_ids_selecionadas = request.POST.getlist('pessoas_ids') if request.method == 'POST' else [
        str(pk) for pk in grupo.pessoas.values_list('pk', flat=True)
    ]
    pessoas_ids_selecionadas = _normalize_people_ids(pessoas_ids_selecionadas)

    pessoas_selecionadas_qs = Membro.objects.filter(
        pk__in=pessoas_ids_selecionadas,
        igreja_id=grupo.igreja_id,
    ).select_related('tipo_pessoa', 'igreja').order_by('nome')

    if request.method == 'POST':
        form = GrupoCasaForm(request.POST, instance=grupo)
        if form.is_valid():
            grupo_editado = form.save(commit=False)
            try:
                if not is_admin_org(request.user) and getattr(grupo_editado, 'igreja', None) and not scoped_churches.filter(pk=grupo_editado.igreja_id).exists():
                    messages.error(request, 'Igreja selecionada inválida para sua permissão.')
                else:
                    from django.db import transaction

                    with transaction.atomic():
                        grupo_editado.save()

                        ids_selecionados = pessoas_ids_selecionadas
                        pessoas_selecionadas_qs = Membro.objects.filter(
                            pk__in=ids_selecionados,
                            igreja_id=grupo_editado.igreja_id,
                        )

                        # Remove vínculos antigos não selecionados
                        Membro.objects.filter(grupo_casa=grupo_editado).exclude(
                            pk__in=pessoas_selecionadas_qs.values_list('pk', flat=True)
                        ).update(grupo_casa=None)

                        # Aplica vínculos selecionados
                        pessoas_selecionadas_qs.update(grupo_casa=grupo_editado)

                    messages.success(request, 'Grupo/Casa e vínculo de pessoas atualizados com sucesso!')
                    return redirect('secretaria:detalhe_grupo_casa', grupo_id=grupo.id)
            except Exception as e:
                logger.exception('Erro ao salvar grupo: %s', e)
                messages.error(request, f'Erro ao salvar o grupo: {e}')
    else:
        form = GrupoCasaForm(instance=grupo)

    context = {
        'form': form,
        'titulo_pagina': f'Editar Grupo / Casa: {grupo.nome or grupo.rua}',
        'ministerio': ministerio,
        'grupo': grupo,
        'pessoas_ids_selecionadas': pessoas_ids_selecionadas,
        'selected_people_seed': _serialize_selected_people(pessoas_selecionadas_qs),
        'modo_vincular_pessoas': True,
    }
    return render(request, 'secretaria/grupocasa_form.html', context)
