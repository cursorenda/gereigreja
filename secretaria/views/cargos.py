"""
secretaria/views/cargos.py
Views para gerenciamento de cargos (criação, edição, exclusão, ocupantes).
"""
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.core.paginator import EmptyPage, PageNotAnInteger, Paginator
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from core.decorators import page_access_required, verificar_assinatura_valida
from core.utils import get_ministerio_or_error
from secretaria.forms import AssociarUsuarioMembroForm, CargoForm
from secretaria.models import Cargo, Membro, MembroCargo
from secretaria.utils import get_allowed_churches_for_membros

from secretaria.views._helpers import (
    _cargo_dentro_escopo_usuario,
    _filtrar_cargos_por_escopo_usuario,
    get_request_scoped_churches,
    _membros_queryset_por_escopo,
    _nomes_grupos_permitidos_para_cargos,
)

logger = logging.getLogger(__name__)


@login_required
@page_access_required('secretaria_cargos')
def gerenciar_ocupantes(request, cargo_id):
    cargo = get_object_or_404(Cargo, id=cargo_id)
    if not _cargo_dentro_escopo_usuario(request.user, cargo):
        raise PermissionDenied('Você não pode gerenciar ocupantes deste cargo.')

    membros_base_escopo = _membros_queryset_por_escopo(request)
    membros_selecionaveis_qs = membros_base_escopo.filter(
        Q(tipo_pessoa__nome='Membro') | Q(tipo_pessoa__nome='Obreiro'),
        status_pessoa__nome='Ativo',
    ).order_by('nome')
    membros = list(membros_selecionaveis_qs)

    ocupantes_atual = list(
        MembroCargo.objects.filter(
            cargo=cargo,
            data_fim__isnull=True,
            membro__in=membros_base_escopo,
        ).select_related('membro')
    )
    historico_ocupantes = list(
        MembroCargo.objects.filter(
            cargo=cargo,
            data_fim__isnull=False,
            membro__in=membros_base_escopo,
        ).select_related('membro').order_by('-data_fim')
    )

    membros_lookup_ids = {m.pk for m in membros}
    membros_lookup_ids.update(mc.membro_id for mc in ocupantes_atual if mc.membro_id)
    membros_lookup = list(Membro.objects.filter(pk__in=membros_lookup_ids).order_by('nome'))

    membros_lista = membros_base_escopo.filter(
        Q(tipo_pessoa__nome='Membro') | Q(tipo_pessoa__nome='Obreiro')
    ).order_by('nome')

    page = request.GET.get('page', 1)
    paginator = Paginator(membros_lista, 15)
    try:
        membros_page = paginator.page(page)
    except PageNotAnInteger:
        membros_page = paginator.page(1)
    except EmptyPage:
        membros_page = paginator.page(paginator.num_pages)

    if request.method == 'POST':
        ocupantes_ids = request.POST.get('ocupantes', '')
        ids = []
        vistos = set()
        if ocupantes_ids:
            raw_items = ocupantes_ids.split(',')
        else:
            raw_items = request.POST.getlist('ocupantes')
        for raw_id in (raw_items if isinstance(raw_items, list) else [raw_items]):
            normalized = str(raw_id).strip().replace('.', '').replace(',', '')
            if not normalized.isdigit():
                continue
            membro_id = int(normalized)
            if membro_id in vistos:
                continue
            vistos.add(membro_id)
            ids.append(membro_id)
        # Snapshot pre-lock: usado para detectar mudanca concorrente de igreja/status (ex.: transferencia).
        igrejas_prelock_por_membro = dict(
            membros_selecionaveis_qs.filter(pk__in=ids).values_list('pk', 'igreja_id')
        )

        with transaction.atomic():
            # Serializa a edi??o do conjunto de ocupantes deste cargo.
            # Ordem de lock: Cargo -> Membro(s) por PK -> releitura/valida??o.
            # Transfer?ncia usa TransferenciaMembro -> Membro (sem lock de Cargo),
            # portanto n?o inverte esta ordem de recursos compartilhados.
            cargo_bloqueado = Cargo.objects.select_for_update().get(pk=cargo.pk)

            ocupantes_atuais = list(
                MembroCargo.objects.filter(
                    cargo=cargo_bloqueado,
                    data_fim__isnull=True,
                    membro__in=membros_base_escopo,
                ).select_related('membro')
            )
            ids_atuais = [mc.membro_id for mc in ocupantes_atuais]

            ids_candidatos_lock = sorted(set(ids_atuais) | set(ids))
            membros_bloqueados = list(
                Membro.objects.select_for_update().filter(
                    pk__in=ids_candidatos_lock,
                ).order_by('pk')
            )
            membros_bloqueados_por_id = {m.pk: m for m in membros_bloqueados}

            # Releitura p?s-lock do conjunto (mudan?as concorrentes antes do lock do cargo).
            ocupantes_atuais = list(
                MembroCargo.objects.filter(
                    cargo=cargo_bloqueado,
                    data_fim__isnull=True,
                    membro__in=membros_base_escopo,
                ).select_related('membro')
            )
            ids_atuais = [mc.membro_id for mc in ocupantes_atuais]

            # Revalida??o p?s-lock da elegibilidade/autoriza??o (n?o reutiliza c?lculo pr?-lock).
            # Escopo real da requisi??o (igreja ativa/permiss?es) impede atribui??o concorrente
            # incompat?vel com mudan?a de igreja/status (ex.: transfer?ncia).
            candidatos_escopo = {
                m.pk: m
                for m in membros_base_escopo.filter(pk__in=ids).filter(
                    Q(tipo_pessoa__nome='Membro') | Q(tipo_pessoa__nome='Obreiro'),
                    status_pessoa__nome='Ativo',
                )
            }
            # Consulta adicional preserva compatibilidade com testes legados que patcham este ponto
            # e refor?a elegibilidade por tipo/status sem ampliar o escopo.
            elegiveis_estado = set(
                Membro.objects.filter(
                    pk__in=ids,
                    igreja__in=get_allowed_churches_for_membros(request.user),
                ).filter(
                    Q(tipo_pessoa__nome='Membro') | Q(tipo_pessoa__nome='Obreiro'),
                    status_pessoa__nome='Ativo',
                ).values_list('pk', flat=True)
            )
            selecionaveis_pos_lock = {
                pk: m for pk, m in candidatos_escopo.items()
                if pk in elegiveis_estado
            }
            if not _cargo_dentro_escopo_usuario(request.user, cargo_bloqueado):
                raise PermissionDenied('Voc? n?o pode gerenciar ocupantes deste cargo.')

            removidos = [mc for mc in ocupantes_atuais if mc.membro_id not in ids]
            novos_ids = [membro_id for membro_id in ids if membro_id not in ids_atuais]

            ids_invalidos = [membro_id for membro_id in novos_ids if membro_id not in selecionaveis_pos_lock]
            mudou_igreja_concorrente = [
                membro_id for membro_id in novos_ids
                if membro_id in membros_bloqueados_por_id
                and membro_id in igrejas_prelock_por_membro
                and membros_bloqueados_por_id[membro_id].igreja_id != igrejas_prelock_por_membro[membro_id]
            ]
            if ids_invalidos or mudou_igreja_concorrente:
                if mudou_igreja_concorrente:
                    messages.error(
                        request,
                        'N?o foi poss?vel adicionar o ocupante porque o membro mudou de igreja durante a opera??o '
                        '(poss?vel transfer?ncia). Atualize a p?gina e tente novamente. Nenhuma altera??o foi aplicada.',
                    )
                else:
                    messages.error(
                        request,
                        'N?o foi poss?vel atualizar os ocupantes porque a sele??o cont?m membro fora do escopo '
                        'ou que deixou de ser eleg?vel. Nenhuma altera??o foi aplicada.',
                    )
                return redirect('secretaria:gerenciar_ocupantes', cargo_id=cargo_bloqueado.id)

            ids_afetados = {mc.membro_id for mc in removidos} | set(novos_ids)
            ids_bloqueados = set(membros_bloqueados_por_id.keys())
            if not ids_afetados.issubset(ids_bloqueados):
                messages.error(
                    request,
                    'N?o foi poss?vel atualizar os ocupantes porque houve altera??o concorrente na sele??o. '
                    'Nenhuma altera??o foi aplicada.',
                )
                return redirect('secretaria:gerenciar_ocupantes', cargo_id=cargo_bloqueado.id)

            for mc in removidos:
                mc.data_fim = timezone.now().date()
                mc.save(update_fields=['data_fim'])

            for novo_id in novos_ids:
                if MembroCargo.objects.filter(
                    cargo=cargo_bloqueado,
                    membro_id=novo_id,
                    data_fim__isnull=True,
                ).exists():
                    continue
                membro = selecionaveis_pos_lock.get(novo_id) or membros_bloqueados_por_id.get(novo_id)
                if not membro:
                    messages.error(
                        request,
                        'N?o foi poss?vel atualizar os ocupantes porque a sele??o ficou inv?lida. '
                        'Nenhuma altera??o foi aplicada.',
                    )
                    return redirect('secretaria:gerenciar_ocupantes', cargo_id=cargo_bloqueado.id)
                MembroCargo.objects.create(
                    membro=membro,
                    cargo=cargo_bloqueado,
                    data_inicio=timezone.now().date(),
                )

        messages.success(request, 'Ocupantes do cargo atualizados com sucesso!')
        return redirect('secretaria:gerenciar_ocupantes', cargo_id=cargo_bloqueado.id)

    else:
        ocupantes_iniciais = [mc.membro_id for mc in ocupantes_atual]
        forms_list = []
        sugestoes = {}
        for membro in membros_page:
            form = AssociarUsuarioMembroForm(request.POST if request.method == 'POST' else None, prefix=str(membro.pk), membro=membro)
            sugestao_id = form.fields['sugestao_usuario_id'].initial
            sugestoes[membro.pk] = int(sugestao_id) if sugestao_id else None
            forms_list.append(form)
        return render(request, 'secretaria/gerenciar_ocupantes.html', {
            'cargo': cargo,
            'membros_page': membros_page,
            'forms_list': forms_list,
            'sugestoes': sugestoes,
            'ocupantes_iniciais': ocupantes_iniciais,
            'membros': membros,
            'membros_lookup': membros_lookup,
            'historico_ocupantes': historico_ocupantes,
        })


@login_required
@verificar_assinatura_valida
@page_access_required('secretaria_cargos')
def excluir_cargo(request, cargo_id):
    cargo = get_object_or_404(Cargo, id=cargo_id)
    if not _cargo_dentro_escopo_usuario(request.user, cargo):
        raise PermissionDenied('Você não pode excluir este cargo.')
    ocupantes = MembroCargo.objects.filter(cargo=cargo).select_related('membro')

    if request.method == 'POST':
        if ocupantes.exists():
            messages.error(request, 'Este cargo possui vínculos de ocupação e não pode ser excluído.')
            return redirect('secretaria:excluir_cargo', cargo_id=cargo.id)

        cargo.delete()
        messages.success(request, 'Cargo excluído com sucesso!')
        return redirect('secretaria:lista_cargos')

    return render(request, 'secretaria/excluir_cargo.html', {'cargo': cargo, 'ocupantes': ocupantes})


@login_required
@verificar_assinatura_valida
@page_access_required('secretaria_cargos')
def criar_cargo(request):
    grupos_permitidos = _nomes_grupos_permitidos_para_cargos(request.user)
    if request.method == 'POST':
        form = CargoForm(request.POST)
        if 'grupo_permissao' in form.fields and grupos_permitidos is not None:
            form.fields['grupo_permissao'].queryset = Group.objects.filter(name__in=grupos_permitidos).order_by('name')
        if form.is_valid():
            form.save()
            messages.success(request, 'Cargo criado com sucesso!')
            return redirect('secretaria:lista_cargos')
    else:
        form = CargoForm()
        if 'grupo_permissao' in form.fields and grupos_permitidos is not None:
            form.fields['grupo_permissao'].queryset = Group.objects.filter(name__in=grupos_permitidos).order_by('name')
    return render(request, 'secretaria/criar_cargo.html', {'form': form})


@login_required
@verificar_assinatura_valida
@page_access_required('secretaria_cargos')
def editar_cargo(request, cargo_id):
    cargo = get_object_or_404(Cargo, id=cargo_id)
    if not _cargo_dentro_escopo_usuario(request.user, cargo):
        raise PermissionDenied('Você não pode editar este cargo.')

    grupos_permitidos = _nomes_grupos_permitidos_para_cargos(request.user)
    if request.method == 'POST':
        form = CargoForm(request.POST, instance=cargo)
        if 'grupo_permissao' in form.fields and grupos_permitidos is not None:
            form.fields['grupo_permissao'].queryset = Group.objects.filter(name__in=grupos_permitidos).order_by('name')
        if form.is_valid():
            form.save()
            messages.success(request, 'Cargo atualizado com sucesso!')
            return redirect('secretaria:lista_cargos')
    else:
        form = CargoForm(instance=cargo)
        if 'grupo_permissao' in form.fields and grupos_permitidos is not None:
            form.fields['grupo_permissao'].queryset = Group.objects.filter(name__in=grupos_permitidos).order_by('name')
    return render(request, 'secretaria/editar_cargo.html', {'form': form, 'cargo': cargo})


@login_required
@verificar_assinatura_valida
@page_access_required('secretaria_cargos')
def lista_cargos(request):
    nome_cargo = request.GET.get('nome_cargo', '').strip()
    grupo_permissao_id = request.GET.get('grupo_permissao', '').strip()
    ocupante = request.GET.get('ocupante', '').strip()

    ministerio = get_ministerio_or_error(request)
    allowed_churches = getattr(request, 'igrejas_permitidas', None)
    if allowed_churches is None:
        allowed_churches = get_allowed_churches_for_membros(request.user, ministerio)
    igrejas_filtro = get_request_scoped_churches(request, allowed_churches)

    cargos = Cargo.objects.all().prefetch_related('membrocargo_set__membro', 'grupo_permissao')
    cargos = _filtrar_cargos_por_escopo_usuario(request.user, cargos)

    if nome_cargo:
        cargos = cargos.filter(nome__icontains=nome_cargo)

    if grupo_permissao_id:
        cargos = cargos.filter(grupo_permissao_id=grupo_permissao_id)

    if ocupante:
        cargos = cargos.filter(
            membrocargo__data_fim__isnull=True,
            membrocargo__membro__nome__icontains=ocupante,
            membrocargo__membro__igreja__in=igrejas_filtro,
        ).distinct()

    cargos = cargos.order_by('nome')
    cargos_list = list(cargos)
    igrejas_filtro_ids = set(igrejas_filtro.values_list('pk', flat=True))

    if hasattr(request, 'igreja_ativa') and request.igreja_ativa:
        for cargo in cargos_list:
            cargo.ocupantes = [
                mc.membro for mc in cargo.membrocargo_set.all()
                if (
                    mc.membro
                    and mc.data_fim is None
                    and mc.membro.igreja_id == request.igreja_ativa.id
                )
            ]
            cargo.igreja = request.igreja_ativa
    else:
        for cargo in cargos_list:
            cargo.ocupantes = [
                mc.membro
                for mc in cargo.membrocargo_set.all()
                if (
                    mc.membro
                    and mc.data_fim is None
                    and mc.membro.igreja_id in igrejas_filtro_ids
                )
            ]
            cargo.igreja = cargo.ocupantes[0].igreja if cargo.ocupantes else None

    igreja_selecionada = str(request.igreja_ativa.pk) if hasattr(request, 'igreja_ativa') and request.igreja_ativa else '0'
    grupos_permitidos = _nomes_grupos_permitidos_para_cargos(request.user)
    grupos_permissao_qs = Group.objects.order_by('name')
    if grupos_permitidos is not None:
        grupos_permissao_qs = grupos_permissao_qs.filter(name__in=grupos_permitidos)

    context = {
        'cargos': cargos_list,
        'grupos_permissao': grupos_permissao_qs,
        'igreja_selecionada': igreja_selecionada,
        'scope_label': f'Igreja: {request.igreja_ativa.nome_igreja}' if hasattr(request, 'igreja_ativa') and request.igreja_ativa else None,
    }
    return render(request, 'secretaria/lista_cargos.html', context)
