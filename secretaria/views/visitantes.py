"""
secretaria/views/visitantes.py
Views de listagem, cadastro, presença e acompanhamento de visitantes.
"""
import logging
import re
import unicodedata
import uuid

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import EmptyPage, PageNotAnInteger, Paginator
from django.db import close_old_connections, models
from django.db.models import Count, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from configuracao.models import Igreja
from core.decorators import page_access_required, verificar_assinatura_valida
from core.utils import get_ministerio_or_error
from configuracao.services_assinatura import contar_pessoas_ativas, ministerio_pode_adicionar_pessoa_ativa, obter_limite_pessoas_ativas
from configuracao.services_assinatura import salvar_pessoa_com_capacidade
from eventos.models import Evento
from secretaria.forms import MembroForm
from secretaria.forms_acompanhamento import AcompanhamentoVisitaForm
from secretaria.forms_presenca_visitante_evento import PresencaVisitanteEventoForm
from secretaria.forms_grupocasa import VisitaGrupoCasaForm
from secretaria.models import (
    AcompanhamentoVisita, GrupoCasa, Membro, PresencaVisitanteEvento, StatusPessoa, TipoPessoa,
)
from secretaria.utils import get_allowed_churches_for_membros, is_admin_org
from secretaria.views.visitacao_metrics import build_visitacao_metrics

from secretaria.views._helpers import _membros_queryset_por_escopo, get_request_scoped_churches

logger = logging.getLogger(__name__)


def _igrejas_recepcao_permitidas(request):
    if request.user.is_superuser:
        return Igreja.objects.all()
    ministerio = get_ministerio_or_error(request)
    igrejas = get_allowed_churches_for_membros(request.user, ministerio).filter(ministerio=ministerio)
    from contas.contexto_atuacao_sessao import obter_contexto_atuacao_ativo

    contexto = obter_contexto_atuacao_ativo(request)
    if contexto is not None:
        if contexto.tipo == 'membro' or contexto.ministerio_id != ministerio.pk:
            raise PermissionDenied('A atuação ativa não permite operar a Recepção.')
        if contexto.igreja_id is not None:
            igrejas = igrejas.filter(pk=contexto.igreja_id)
    igreja_ativa = getattr(request, 'igreja_ativa', None)
    if igreja_ativa is not None:
        igrejas = igrejas.filter(pk=igreja_ativa.pk)
    return igrejas


def _normalize_posted_ids(raw_values):
    """Normaliza IDs vindos do POST, aceitando formatos localizados (ex.: 1.120)."""
    ids = []
    for raw in raw_values:
        text = str(raw or '').strip()
        if not text:
            continue
        # Aceita apenas dígitos com separadores comuns de locale.
        if not re.fullmatch(r'[0-9\.,\s-]+', text):
            continue
        digits = re.sub(r'\D', '', text)
        if digits:
            ids.append(digits)
    return list(dict.fromkeys(ids))


def _normalize_single_posted_id(raw):
    """Aceita PK decimal ou milhar pt-BR; rejeita outros formatos sem gerar 500."""
    text = str(raw or '').strip()
    if re.fullmatch(r'[0-9]+', text):
        return text
    if re.fullmatch(r'[1-9][0-9]{0,2}(?:\.[0-9]{3})+', text):
        return text.replace('.', '')
    return ''


@login_required
@verificar_assinatura_valida
def central_visitacao(request):
    """Hub da area de visitacao com entrada clara para trilhas individual e residencial."""
    from contas.page_permissions import user_can_access_page

    can_acompanhamentos = user_can_access_page(request.user, 'secretaria_acompanhamentos', request=request)
    can_grupos_casa = user_can_access_page(request.user, 'secretaria_grupos_casa', request=request)

    if not (can_acompanhamentos or can_grupos_casa):
        messages.error(request, 'Voce nao possui permissao para acessar a Central de Visitacao.')
        return redirect('secretaria:dashboard')

    from contas.contexto_atuacao_enforcement import AcessoComContexto, restringir_acesso_com_contexto

    pagina = 'secretaria_acompanhamentos' if can_acompanhamentos else 'secretaria_grupos_casa'
    decisao = restringir_acesso_com_contexto(request, pagina)
    if decisao is AcessoComContexto.SEM_CONTEXTO and request.method in ('GET', 'HEAD'):
        return redirect('contas:contexto_atuacao')
    if decisao is not AcessoComContexto.PERMITIDO:
        raise PermissionDenied('A atuação ativa não permite operar a Visitação.')

    ministerio = get_ministerio_or_error(request)
    allowed_churches = get_allowed_churches_for_membros(request.user, ministerio)
    scoped_churches = get_request_scoped_churches(request, allowed_churches)

    total_acompanhamentos = 0
    total_grupos = 0
    try:
        total_acompanhamentos = AcompanhamentoVisita.objects.filter(
            membro__igreja__in=scoped_churches
        ).count()
    except Exception:
        logger.exception('Falha ao contar acompanhamentos na central de visitacao')

    try:
        total_grupos = GrupoCasa.objects.filter(igreja__in=scoped_churches).count()
    except Exception:
        logger.exception('Falha ao contar grupos/casas na central de visitacao')

    periodo_visitacao = (request.GET.get('periodo_visitacao') or '3m').strip().lower()
    try:
        familias_sem_visita_meses = int(request.GET.get('familias_sem_visita_meses', 3))
    except (TypeError, ValueError):
        familias_sem_visita_meses = 3

    visitacao_metrics = build_visitacao_metrics(
        scoped_churches,
        periodo_key=periodo_visitacao,
        familias_sem_visita_meses=familias_sem_visita_meses,
        limite_familias=20,
    )

    # Formulario unico: particular (pessoa) ou familiar (grupo/casa)
    tipo_visita = (request.POST.get('tipo_visita') or request.GET.get('tipo_visita') or 'particular').strip().lower()
    if tipo_visita not in {'particular', 'familiar'}:
        tipo_visita = 'particular'

    pessoas_qs = Membro.objects.filter(igreja__in=scoped_churches).select_related('tipo_pessoa').order_by('nome')[:150]
    grupos_qs = GrupoCasa.objects.filter(igreja__in=scoped_churches).order_by('nome', 'rua')[:150]
    membros_grupo_selecionado = Membro.objects.none()

    acompanhamento_form = AcompanhamentoVisitaForm(prefix='particular')
    visita_familiar_form = VisitaGrupoCasaForm(prefix='familiar')
    membro_selecionado_id = ''
    grupo_selecionado_id = ''
    membros_visitados_ids = []

    if tipo_visita == 'familiar':
        grupo_selecionado_id = _normalize_single_posted_id(request.GET.get('grupo_casa_id'))
        if grupo_selecionado_id:
            membros_grupo_selecionado = Membro.objects.filter(
                grupo_casa_id=grupo_selecionado_id,
                igreja__in=scoped_churches,
                status_pessoa__nome__in=['Ativo', 'Desligado', 'Em Disciplina'],
            ).order_by('nome')

    if request.method == 'POST':
        tipo_visita = (request.POST.get('tipo_visita') or 'particular').strip().lower()
        if tipo_visita == 'particular' and can_acompanhamentos:
            membro_selecionado_id = _normalize_single_posted_id(request.POST.get('membro_id'))
            acompanhamento_form = AcompanhamentoVisitaForm(request.POST, prefix='particular')
            if not membro_selecionado_id:
                messages.error(request, 'Selecione uma pessoa para registrar visita particular.')
            elif acompanhamento_form.is_valid():
                membro = Membro.objects.filter(pk=membro_selecionado_id, igreja__in=scoped_churches).first()
                if not membro:
                    messages.error(request, 'Pessoa selecionada inválida para seu escopo.')
                else:
                    acompanhamento = acompanhamento_form.save(commit=False)
                    acompanhamento.membro = membro
                    acompanhamento.responsavel = request.user
                    acompanhamento.save()
                    messages.success(request, f'Visita particular registrada para {membro.nome}.')
                    return redirect('secretaria:central_visitacao')

        elif tipo_visita == 'familiar' and can_grupos_casa:
            grupo_selecionado_id = _normalize_single_posted_id(request.POST.get('grupo_casa_id'))
            membros_visitados_ids = _normalize_posted_ids(request.POST.getlist('membros_visitados'))
            visita_familiar_form = VisitaGrupoCasaForm(request.POST, prefix='familiar')
            acao_visita = (request.POST.get('acao_visita') or '').strip().lower()
            if not grupo_selecionado_id:
                messages.error(request, 'Selecione um grupo/casa para registrar visita familiar.')
            elif acao_visita == 'carregar_moradores':
                grupo = GrupoCasa.objects.filter(pk=grupo_selecionado_id, igreja__in=scoped_churches).first()
                if not grupo:
                    messages.error(request, 'Grupo/casa selecionado inválido para seu escopo.')
                else:
                    membros_grupo_selecionado = grupo.pessoas.filter(
                        status_pessoa__nome__in=['Ativo', 'Desligado', 'Em Disciplina']
                    ).order_by('nome')
                    messages.info(request, 'Moradores carregados. Selecione quem foi visitado e salve.')
            elif visita_familiar_form.is_valid():
                grupo = GrupoCasa.objects.filter(pk=grupo_selecionado_id, igreja__in=scoped_churches).first()
                if not grupo:
                    messages.error(request, 'Grupo/casa selecionado inválido para seu escopo.')
                else:
                    from django.db import transaction

                    membros_qs = grupo.pessoas.filter(status_pessoa__nome__in=['Ativo', 'Desligado', 'Em Disciplina']).order_by('nome')
                    membros_grupo_selecionado = membros_qs
                    membros_ids_manual = _normalize_posted_ids(request.POST.getlist('membros_visitados'))

                    if visita_familiar_form.cleaned_data.get('marcar_todos'):
                        membros_familia = list(membros_qs)
                    else:
                        membros_familia = list(membros_qs.filter(pk__in=membros_ids_manual))

                    if not membros_familia:
                        messages.error(request, 'Selecione pelo menos um morador visitado ou marque a opção para incluir todos.')
                        context = {
                            'titulo_pagina': 'Central de Visitacao',
                            'can_acompanhamentos': can_acompanhamentos,
                            'can_grupos_casa': can_grupos_casa,
                            'total_acompanhamentos': total_acompanhamentos,
                            'total_grupos': total_grupos,
                            'tipo_visita': tipo_visita,
                            'acompanhamento_form': acompanhamento_form,
                            'visita_familiar_form': visita_familiar_form,
                            'pessoas_qs': pessoas_qs,
                            'grupos_qs': grupos_qs,
                            'membro_selecionado_id': membro_selecionado_id,
                            'grupo_selecionado_id': grupo_selecionado_id,
                            'membros_grupo_selecionado': membros_grupo_selecionado,
                            'membros_visitados_ids': membros_visitados_ids,
                            'visitacao_metrics': visitacao_metrics,
                        }
                        return render(request, 'secretaria/central_visitacao.html', context)

                    with transaction.atomic():
                        visita = visita_familiar_form.save(commit=False)
                        visita.grupo_casa = grupo
                        visita.responsavel = request.user
                        visita.num_membros = len(membros_familia)
                        visita.save()

                        if membros_familia:
                            acompanhamentos = [
                                AcompanhamentoVisita(
                                    membro=p,
                                    responsavel=request.user,
                                    visita_grupo_casa=visita,
                                    tipo_contato='visita',
                                    resultado=visita_familiar_form.cleaned_data.get('resultado') or '',
                                    observacao=visita_familiar_form.cleaned_data.get('observacao') or '',
                                )
                                for p in membros_familia
                            ]
                            AcompanhamentoVisita.objects.bulk_create(acompanhamentos)
                    messages.success(request, f'Visita familiar registrada para {grupo.nome or "grupo/casa"}.')
                    return redirect('secretaria:central_visitacao')

    context = {
        'titulo_pagina': 'Central de Visitacao',
        'can_acompanhamentos': can_acompanhamentos,
        'can_grupos_casa': can_grupos_casa,
        'total_acompanhamentos': total_acompanhamentos,
        'total_grupos': total_grupos,
        'tipo_visita': tipo_visita,
        'acompanhamento_form': acompanhamento_form,
        'visita_familiar_form': visita_familiar_form,
        'pessoas_qs': pessoas_qs,
        'grupos_qs': grupos_qs,
        'membro_selecionado_id': membro_selecionado_id,
        'grupo_selecionado_id': grupo_selecionado_id,
        'membros_grupo_selecionado': membros_grupo_selecionado,
        'membros_visitados_ids': membros_visitados_ids,
        'visitacao_metrics': visitacao_metrics,
    }
    return render(request, 'secretaria/central_visitacao.html', context)


# ---------------------------------------------------------------------------
# Lista de visitantes
# ---------------------------------------------------------------------------

@login_required
@verificar_assinatura_valida
@page_access_required('recepcao_visitantes')
def lista_visitantes(request):
    query = request.GET.get('q', '').strip()
    status = request.GET.get('status', '')
    igreja_id = request.GET.get('igreja')
    visitantes = (
        _membros_queryset_por_escopo(request)
        .filter(tipo_pessoa__nome__iexact='Visitante')
        .order_by('-data_primeira_visita', 'nome', 'chave')
    )
    if query:
        visitantes = visitantes.filter(
            Q(nome__icontains=query) | Q(telefone__icontains=query) | Q(email__icontains=query)
        )
    if status:
        visitantes = visitantes.filter(status_acompanhamento=status)

    page = request.GET.get('page', 1)
    paginator = Paginator(visitantes, 20)
    try:
        visitantes_page = paginator.page(page)
    except PageNotAnInteger:
        visitantes_page = paginator.page(1)
    except EmptyPage:
        visitantes_page = paginator.page(paginator.num_pages)

    igreja_selecionada = str(igreja_id) if igreja_id else (
        str(request.igreja_ativa.pk) if hasattr(request, 'igreja_ativa') and request.igreja_ativa else '0'
    )

    if request.igreja_ativa:
        scope_label_visitantes = f"Igreja: {request.igreja_ativa.nome_igreja}"
    else:
        _igrejas_perm = getattr(request, 'igrejas_permitidas', None)
        _n_v = _igrejas_perm.count() if _igrejas_perm is not None else 0
        scope_label_visitantes = f"Consolidado ({_n_v} {'igrejas' if _n_v != 1 else 'igreja'})" if _n_v > 0 else "Consolidado"

    context = {
        'visitantes': visitantes_page,
        'query': query,
        'status': status,
        'igreja_id': igreja_id,
        'igreja_selecionada': igreja_selecionada,
        'scope_label': scope_label_visitantes,
        'titulo_pagina': 'Lista de Visitantes',
        'paginator': paginator,
        'page_obj': visitantes_page,
    }
    return render(request, 'secretaria/lista_visitantes.html', context)


# ---------------------------------------------------------------------------
# Autocomplete e busca de visitantes (AJAX)
# ---------------------------------------------------------------------------

@login_required
@page_access_required('recepcao_visitantes', navegacional=False)
def buscar_visitantes(request):
    termo = request.GET.get('q', '').strip()
    try:
        logger.info('buscar_visitantes called q=%s user=%s evento=%s', termo, getattr(request, 'user', None), request.GET.get('evento'))
    except Exception as exc:
        logger.debug('Falha ao registrar log inicial de buscar_visitantes: %s', exc)

    def remover_acentos(txt):
        return unicodedata.normalize('NFKD', txt).encode('ASCII', 'ignore').decode('ASCII') if txt else ''

    visitantes = []
    allowed_churches = _igrejas_recepcao_permitidas(request)
    evento_id = request.GET.get('evento')
    tipos_ids = []
    status_ids = []
    if evento_id:
        try:
            evento = get_object_or_404(Evento.objects.filter(igreja__in=allowed_churches), pk=evento_id)
            tipos_ids = list(evento.tipos_participantes.values_list('id', flat=True))
            status_ids = list(evento.status_participantes.values_list('id', flat=True))
        except Evento.DoesNotExist:
            pass
    if termo:
        termo_sem_acento = remover_acentos(termo.lower())
        membros = Membro.objects.filter(igreja__in=allowed_churches)
        if tipos_ids:
            membros = membros.filter(tipo_pessoa_id__in=tipos_ids)
        if status_ids:
            membros = membros.filter(status_pessoa_id__in=status_ids)
        for v in membros:
            nome = v.nome or ''
            apelido = v.apelido or ''
            if termo_sem_acento in remover_acentos(nome.lower()) or termo_sem_acento in remover_acentos(apelido.lower()):
                visitantes.append({
                    'id': (v.chave if getattr(v, 'chave', None) not in (None, '') else v.pk),
                    'pk': v.pk,
                    'chave': getattr(v, 'chave', v.pk),
                    'nome': v.nome,
                    'apelido': v.apelido,
                })
            if len(visitantes) >= 20:
                break

    if request.GET.get('debug') == '1':
        info = {
            'query': termo,
            'evento': evento_id,
            'count': len(visitantes),
            'visitantes': visitantes,
        }
        try:
            info['allowed_churches'] = str(allowed_churches)
        except Exception:
            info['allowed_churches'] = 'n/a'
        logger.debug('buscar_visitantes debug: %s', info)
        return JsonResponse(info, safe=False)

    logger.debug('buscar_visitantes q=%s results=%s', termo, len(visitantes))
    return JsonResponse(visitantes, safe=False)


# ---------------------------------------------------------------------------
# Registrar presença de visitante em evento
# ---------------------------------------------------------------------------

@login_required
@verificar_assinatura_valida
@page_access_required('recepcao_visitantes')
def registrar_presenca_visitante_evento(request):
    igrejas_recepcao = _igrejas_recepcao_permitidas(request)
    busca_evento = request.GET.get('busca_evento', '').strip()
    try:
        close_old_connections()
    except Exception as exc:
        logger.warning('registrar_presenca_visitante_evento: falha em close_old_connections: %s', exc)
    hoje = timezone.localdate()
    fim = hoje + timezone.timedelta(days=7)
    eventos_do_dia = Evento.objects.none()
    try:
        ministerio = get_ministerio_or_error(request)
        allowed_churches = get_allowed_churches_for_membros(request.user, ministerio)
    except Exception:
        ministerio = None
        allowed_churches = Evento.objects.none()

    filtro = request.GET.get('filtro_eventos', 'ultimos')
    try:
        ultimos_n = int(request.GET.get('ultimos_n', 3))
    except (TypeError, ValueError):
        ultimos_n = 3

    escola_qs_kwargs = None
    if hasattr(request, 'igreja_ativa') and request.igreja_ativa:
        try:
            if getattr(allowed_churches, 'filter', None) and allowed_churches.filter(pk=request.igreja_ativa.pk).exists():
                escola_qs_kwargs = {'igreja': request.igreja_ativa}
            elif hasattr(allowed_churches, '__contains__') and request.igreja_ativa in allowed_churches:
                escola_qs_kwargs = {'igreja': request.igreja_ativa}
        except Exception:
            escola_qs_kwargs = None

    if escola_qs_kwargs is None:
        if getattr(allowed_churches, 'exists', None) and allowed_churches.exists():
            escola_qs_kwargs = {'igreja__in': allowed_churches}
        elif ministerio and is_admin_org(request.user):
            escola_qs_kwargs = {'igreja__ministerio': ministerio}
        else:
            escola_qs_kwargs = None

    if escola_qs_kwargs is None:
        eventos_do_dia = Evento.objects.none()
    else:
        if filtro == 'ultimos':
            qs = Evento.objects.filter(**escola_qs_kwargs, data_inicio__date__lte=hoje)
            if busca_evento:
                qs = qs.filter(titulo__icontains=busca_evento)
            qs = qs.order_by('-data_inicio')[:ultimos_n]
            eventos_do_dia = sorted(list(qs), key=lambda e: e.data_inicio)
        elif filtro == 'sem_visitantes':
            qs = Evento.objects.annotate(presencas_count=Count('visitantes_presentes')).filter(
                **escola_qs_kwargs,
                presencas_count=0,
                data_inicio__date__lte=hoje,
            )
            if busca_evento:
                qs = qs.filter(titulo__icontains=busca_evento)
            eventos_do_dia = qs.order_by('data_inicio')
        else:
            qs = Evento.objects.filter(
                **escola_qs_kwargs,
                data_inicio__date__gte=hoje,
                data_inicio__date__lte=fim,
            )
            if busca_evento:
                qs = qs.filter(titulo__icontains=busca_evento)
            eventos_do_dia = qs.order_by('data_inicio')

    evento_id = request.GET.get('evento')
    evento_selecionado = None
    pessoas_presentes = []
    if evento_id:
        try:
            evento_selecionado = get_object_or_404(Evento.objects.filter(igreja__in=igrejas_recepcao), pk=evento_id)
            pessoas_presentes = PresencaVisitanteEvento.objects.filter(evento=evento_selecionado, membro__igreja=evento_selecionado.igreja).select_related('membro').order_by('-data_registro')
        except Evento.DoesNotExist:
            evento_selecionado = None
            pessoas_presentes = []
            messages.error(request, 'Evento selecionado não encontrado.')
        except Http404:
            raise
        except Exception as e:
            logger.exception('Erro ao carregar evento selecionado: %s', e)
            evento_selecionado = None
            pessoas_presentes = []
            messages.error(request, 'Erro ao carregar o evento selecionado. Verifique os logs.')

    if request.method == 'POST':
        try:
            trace_id = uuid.uuid4().hex[:8]
        except Exception:
            trace_id = 'na'
        try:
            logger.info('registrar_presenca_visitante_evento called trace=%s user=%s POST_keys=%s', trace_id, request.user, list(request.POST.keys()))
        except Exception:
            logger.info('registrar_presenca_visitante_evento called (could not format log)')

        form = PresencaVisitanteEventoForm(request.POST, request=request)
        if form.is_valid():
            membro = form.cleaned_data['membro']
            evento = form.cleaned_data['evento']
            get_object_or_404(Evento.objects.filter(igreja__in=igrejas_recepcao), pk=evento.pk)
            get_object_or_404(Membro.objects.filter(igreja=evento.igreja), pk=membro.pk)
            if PresencaVisitanteEvento.objects.filter(membro=membro, evento=evento).exists():
                messages.warning(request, f'A pessoa "{membro.nome}" já está registrada neste evento!')
            else:
                presenca = form.save(commit=False)
                presenca.responsavel_registro = request.user
                presenca.save()
                try:
                    logger.info('Presença salva: trace=%s presenca_pk=%s membro_chave=%s evento_id=%s', trace_id, presenca.pk, getattr(membro, 'chave', membro.pk), getattr(evento, 'pk', None))
                except Exception:
                    logger.info('Presença salva (could not format ids)')
                _sync_participacao_evento(request, evento, membro)
                messages.success(request, f'Presença de "{presenca.membro.nome}" registrada no evento!')
            try:
                return redirect(request.path + f'?evento={evento.id}')
            except Exception:
                return redirect('secretaria:registrar_presenca_visitante_evento')
        else:
            try:
                logger.warning('presenca form invalid: errors=%s; POST keys=%s', dict(form.errors), list(request.POST.keys()))
            except Exception:
                logger.warning('presenca form invalid; POST keys=%s', list(request.POST.keys()))
            messages.error(request, 'Erro ao registrar presença: verifique se a pessoa e o evento foram selecionados corretamente.')
    else:
        form = PresencaVisitanteEventoForm(request=request)
        if evento_selecionado:
            form.fields['evento'].initial = evento_selecionado.id

    context = {
        'form': form,
        'eventos_do_dia': eventos_do_dia,
        'evento_selecionado': evento_selecionado,
        'visitantes_presentes': pessoas_presentes,
        'titulo_pagina': 'Registrar Presença no Evento',
        'filtro_eventos': filtro,
        'ultimos_n': ultimos_n,
    }
    return render(request, 'secretaria/registrar_presenca_visitante_evento.html', context)


# ---------------------------------------------------------------------------
# AJAX: registrar presença
# ---------------------------------------------------------------------------

@login_required
@page_access_required('recepcao_visitantes', navegacional=False)
@require_POST
def ajax_registrar_presenca_evento(request):
    """Endpoint AJAX para registrar presença e retornar JSON."""
    allowed_churches = _igrejas_recepcao_permitidas(request)
    try:
        try:
            close_old_connections()
        except Exception as exc:
            logger.warning('ajax_registrar_presenca_evento: falha em close_old_connections: %s', exc)
        try:
            trace_id = uuid.uuid4().hex[:8]
        except Exception:
            trace_id = 'na'
        try:
            logger.info('ajax_registrar_presenca_evento called trace=%s user=%s POST_keys=%s', trace_id, request.user, list(request.POST.keys()))
        except Exception as exc:
            logger.debug('ajax_registrar_presenca_evento: falha em log de entrada: %s', exc)

        evento_id = request.POST.get('evento') or request.POST.get('evento_id')
        membro_id = request.POST.get('membro') or request.POST.get('membro_id')
        if not evento_id or not membro_id:
            return JsonResponse({'error': 'Evento ou membro não informado.', 'trace_id': trace_id}, status=400)

        try:
            evento = get_object_or_404(Evento.objects.filter(igreja__in=allowed_churches), pk=evento_id)
        except Evento.DoesNotExist:
            return JsonResponse({'error': 'Evento não encontrado.', 'trace_id': trace_id}, status=404)

        membro = None
        try:
            membro_numeric = None
            try:
                membro_numeric = int(membro_id)
            except Exception:
                membro_numeric = None
            if membro_numeric is not None:
                membro = Membro.objects.filter(igreja=evento.igreja).filter(models.Q(pk=membro_numeric) | models.Q(chave=membro_numeric)).first()
            if not membro:
                membro = Membro.objects.filter(igreja=evento.igreja).filter(models.Q(pk=membro_id) | models.Q(chave=membro_id)).first()
        except Exception as e:
            logger.exception('Erro buscando membro para registrar presença: %s', e)
            membro = None

        if not membro:
            return JsonResponse({'error': f'Membro não encontrado (valor enviado: {membro_id}).', 'trace_id': trace_id}, status=404)

        if PresencaVisitanteEvento.objects.filter(membro=membro, evento=evento).exists():
            return JsonResponse({'exists': True, 'message': 'Presença já registrada.', 'trace_id': trace_id})

        presenca = PresencaVisitanteEvento(evento=evento, membro=membro, responsavel_registro=request.user)
        presenca.save()
        try:
            logger.info('Presença salva via AJAX: trace=%s presenca_pk=%s membro_chave=%s evento_id=%s', trace_id, presenca.pk, getattr(membro, 'chave', membro.pk), getattr(evento, 'pk', None))
        except Exception:
            logger.info('Presença salva via AJAX (could not format identifiers)')

        _sync_participacao_evento(request, evento, membro)

        hora = presenca.data_registro.strftime('%H:%M') if presenca.data_registro else ''
        presenca_data = {'id': presenca.pk, 'nome': membro.nome, 'apelido': getattr(membro, 'apelido', '') or '', 'hora': hora}
        try:
            presenca_html = render_to_string('secretaria/partials/_presenca_list_item.html', {
                'presenca_id': presenca.pk,
                'presenca_nome': membro.nome,
                'presenca_apelido': getattr(membro, 'apelido', '') or '',
                'presenca_hora': hora,
            }, request=request)
        except Exception as e:
            logger.exception('Erro renderizando presenca item: %s', e)
            presenca_html = ''
        return JsonResponse({'presenca': presenca_data, 'presenca_html': presenca_html, 'trace_id': trace_id})
    except (Http404, PermissionDenied):
        raise
    except Exception as e:
        logger.exception('Erro ajax_registrar_presenca_evento: %s', e)
        try:
            return JsonResponse({'error': str(e), 'trace_id': trace_id}, status=500)
        except Exception:
            return JsonResponse({'error': 'Erro interno', 'trace_id': 'na'}, status=500)


@login_required
@page_access_required('recepcao_visitantes', navegacional=False)
@require_GET
def ajax_get_presencas_evento(request):
    """Retorna fragmento HTML com as presenças do evento."""
    try:
        close_old_connections()
    except Exception as exc:
        logger.warning('ajax_get_presencas_evento: falha em close_old_connections: %s', exc)
    evento_id = request.GET.get('evento')
    if not evento_id:
        return JsonResponse({'error': 'evento não informado.'}, status=400)
    try:
        evento = get_object_or_404(Evento.objects.filter(igreja__in=_igrejas_recepcao_permitidas(request)), pk=evento_id)
    except Evento.DoesNotExist:
        return JsonResponse({'error': 'evento não encontrado.'}, status=404)
    presencas = PresencaVisitanteEvento.objects.filter(evento=evento, membro__igreja=evento.igreja).select_related('membro').order_by('-data_registro')
    try:
        html = render_to_string('secretaria/partials/_presencas_list.html', {'presencas': presencas}, request=request)
    except Exception as e:
        logger.exception('Erro renderizando partial de presenças: %s', e)
        return JsonResponse({'error': str(e)}, status=500)
    return JsonResponse({'html': html})


# ---------------------------------------------------------------------------
# Cadastrar visitante (completo)
# ---------------------------------------------------------------------------

@login_required
@page_access_required('recepcao_visitantes')
def cadastrar_visitante(request):
    ministerio = get_ministerio_or_error(request)
    allowed_churches = get_allowed_churches_for_membros(request.user, ministerio)
    igreja_inicial_para_form = None
    try:
        tipo_visitante = TipoPessoa.objects.get(nome__iexact='Visitante')
    except TipoPessoa.DoesNotExist:
        messages.error(request, "Tipo de pessoa 'Visitante' não encontrado. Cadastre o tipo primeiro.")
        return redirect('secretaria:lista_visitantes')

    if not is_admin_org(request.user) and not allowed_churches.exists():
        messages.error(request, "Você não tem permissão para adicionar visitantes ou não está associado a nenhuma igreja específica.")
        return redirect('secretaria:lista_visitantes')

    if request.method == 'POST':
        form = MembroForm(
            request.POST, request.FILES,
            ministerio=ministerio,
            user=request.user,
            allowed_churches=allowed_churches,
            igreja_inicial=request.igreja_ativa,
        )
        if form.is_valid():
            try:
                visitante = form.save(commit=False)
                visitante.tipo_pessoa = tipo_visitante
                try:
                    status_ativo = StatusPessoa.objects.get(nome__iexact='Ativo')
                    if not ministerio_pode_adicionar_pessoa_ativa(ministerio):
                        limite = obter_limite_pessoas_ativas(ministerio)
                        total_ativos = contar_pessoas_ativas(ministerio)
                        messages.error(request, f'Limite de pessoas ativas do plano atingido ({total_ativos}/{limite}). Faça upgrade para cadastrar mais pessoas ativas.')
                        return redirect('secretaria:lista_visitantes')
                    visitante.status_pessoa = status_ativo
                except StatusPessoa.DoesNotExist:
                    messages.error(request, "Status 'Ativo' não encontrado. Cadastre o status primeiro.")
                    return redirect('secretaria:lista_visitantes')
                if not is_admin_org(request.user) and not allowed_churches.filter(pk=visitante.igreja_id).exists():
                    messages.error(request, "Erro: Igreja selecionada inválida para sua permissão.")
                else:
                    salvar_pessoa_com_capacidade(visitante, user=request.user)
                    messages.success(request, f"Visitante '{visitante.nome}' cadastrado com sucesso.")
                    if request.GET.get('opener') == 'recepcao':
                        import json
                        created_visitante = {
                            'id': visitante.pk,
                            'chave': getattr(visitante, 'chave', visitante.pk),
                            'nome': visitante.nome,
                            'apelido': visitante.apelido,
                        }
                        context = {
                            'form': form,
                            'ministerio': ministerio,
                            'titulo_pagina': 'Cadastrar Novo Visitante',
                            'created_visitante_json': json.dumps(created_visitante),
                        }
                        return render(request, 'secretaria/criar_visitante.html', context)
                    return redirect('secretaria:lista_visitantes')
            except Exception as e:
                logger.exception(f"Erro ao salvar novo visitante para ministério {ministerio.id}")
                messages.error(request, f"Ocorreu um erro ao salvar o visitante: {e}")
        else:
            messages.error(request, "Erro ao cadastrar visitante. Verifique os campos.")
    else:
        if request.igreja_ativa and allowed_churches.filter(pk=request.igreja_ativa.pk).exists():
            igreja_inicial_para_form = request.igreja_ativa
        elif allowed_churches.count() == 1:
            igreja_inicial_para_form = allowed_churches.first()
        form = MembroForm(
            ministerio=ministerio,
            user=request.user,
            allowed_churches=allowed_churches,
            igreja_inicial=igreja_inicial_para_form,
        )
        form.fields['tipo_pessoa'].initial = tipo_visitante.pk
        form.fields['tipo_pessoa'].widget = forms.HiddenInput()

    context = {
        'form': form,
        'ministerio': ministerio,
        'titulo_pagina': 'Cadastrar Novo Visitante',
    }
    return render(request, 'secretaria/criar_visitante.html', context)


# ---------------------------------------------------------------------------
# Criar visitante parcial (modal / AJAX)
# ---------------------------------------------------------------------------

@login_required
@page_access_required('recepcao_visitantes', navegacional=False)
def criar_visitante_parcial(request):
    """Retorna o formulário parcial do visitante para uso em modal (GET) ou cria via AJAX (POST→JSON)."""
    try:
        close_old_connections()
    except Exception as exc:
        logger.warning('criar_visitante_parcial: falha em close_old_connections: %s', exc)
    ministerio = get_ministerio_or_error(request)
    allowed_churches = _igrejas_recepcao_permitidas(request)

    if request.method == 'POST':
        is_ajax = bool(request.headers.get('x-requested-with') == 'XMLHttpRequest')
        logger.debug('criar_visitante_parcial called via POST; is_ajax=%s; POST keys=%s', is_ajax, list(request.POST.keys()))

        try:
            tipo_visitante = TipoPessoa.objects.get(nome__iexact='Visitante')
        except TipoPessoa.DoesNotExist:
            return JsonResponse({'error': "Tipo 'Visitante' não encontrado."}, status=400)

        try:
            default_status = StatusPessoa.objects.filter(nome__iexact='Ativo').first() or StatusPessoa.objects.first()
        except Exception as exc:
            logger.warning('criar_visitante_parcial: falha ao buscar status padrão: %s', exc)
            default_status = None

        data = request.POST.copy()
        auto_submit_flag = data.get('auto_submit_presenca') or request.GET.get('auto_submit_presenca')
        evento_id_for_auto = data.get('evento') or request.GET.get('evento')
        evento_auto = None
        if auto_submit_flag and evento_id_for_auto:
            evento_auto = get_object_or_404(
                Evento.objects.filter(igreja__in=allowed_churches), pk=evento_id_for_auto,
            )
            if data.get('igreja') and str(data['igreja']) != str(evento_auto.igreja_id):
                raise PermissionDenied('Visitante e evento devem pertencer à mesma igreja.')
            data['igreja'] = str(evento_auto.igreja_id)
        data['tipo_pessoa'] = str(tipo_visitante.pk)
        if default_status:
            data['status_pessoa'] = str(default_status.pk)
        try:
            if not data.get('igreja') or str(data.get('igreja')).strip() == '':
                data['igreja'] = str(request.igreja_ativa.pk) if hasattr(request, 'igreja_ativa') and request.igreja_ativa else ''
        except Exception as exc:
            logger.warning('criar_visitante_parcial: falha ao injetar igreja ativa no payload: %s', exc)

        if data.get('igreja'):
            get_object_or_404(allowed_churches, pk=data['igreja'])

        try:
            if not data.get('genero'):
                data['genero'] = 'M'
            if not data.get('estado_civil'):
                data['estado_civil'] = 'Solteiro'
            if not data.get('escolaridade'):
                data['escolaridade'] = 'Sem Escolaridade'
        except Exception as exc:
            logger.warning('criar_visitante_parcial: falha ao injetar defaults de campos obrigatórios: %s', exc)

        try:
            form = MembroForm(
                data, request.FILES,
                ministerio=ministerio,
                user=request.user,
                allowed_churches=allowed_churches,
                igreja_inicial=request.igreja_ativa,
            )
        except Exception as e:
            try:
                payload = {k: request.POST.getlist(k) for k in request.POST.keys()}
                SENSITIVE_KEYS = {'senha', 'password', 'ssn', 'cpf', 'rg'}
                def _sanitize(v):
                    try:
                        return [str(x)[:200] for x in v] if isinstance(v, list) else str(v)[:200]
                    except Exception:
                        return '[unserializable]'
                sanitized = {k: _sanitize(v) for k, v in payload.items() if k.lower() not in SENSITIVE_KEYS}
                logger.debug('visitante create - form_init_error - user=%s exception=%s post=%s', request.user, e, sanitized)
            except Exception:
                logger.debug('visitante create - failed to log form_init_error', exc_info=True)
            logger.exception('Erro ao instanciar MembroForm na criar_visitante_parcial: %s', e)
            return JsonResponse({'error': 'Erro interno ao preparar o formulário. Verifique os logs.'}, status=500)

        if form.is_valid():
            visitante = form.save(commit=False)
            visitante.tipo_pessoa = tipo_visitante
            if default_status and not visitante.status_pessoa:
                if not ministerio_pode_adicionar_pessoa_ativa(ministerio):
                    limite = obter_limite_pessoas_ativas(ministerio)
                    total_ativos = contar_pessoas_ativas(ministerio)
                    return JsonResponse({
                        'error': f'Limite de pessoas ativas do plano atingido ({total_ativos}/{limite}). Faça upgrade para cadastrar mais pessoas ativas.'
                    }, status=400)
                visitante.status_pessoa = default_status
            try:
                salvar_pessoa_com_capacidade(visitante, user=request.user)
            except Exception as e:
                logger.exception('Erro ao salvar visitante via AJAX: %s', e)
                return JsonResponse({'error': str(e)}, status=400)

            persisted = False
            try:
                persisted = Membro.objects.filter(pk=visitante.pk).exists()
            except Exception as e:
                logger.exception('Erro verificando persistência do visitante: %s', e)
            logger.info('Visitante criado via AJAX: %s (id=%s) persisted=%s', visitante.nome, visitante.pk, persisted)

            created = {
                'id': visitante.pk,
                'chave': getattr(visitante, 'chave', visitante.pk),
                'id_str': str(getattr(visitante, 'pk', '')),
                'chave_str': str(getattr(visitante, 'chave', getattr(visitante, 'pk', ''))),
                'nome': visitante.nome,
                'apelido': visitante.apelido or '',
            }

            # Auto-registro de presença
            auto_submit_flag = (data.get('auto_submit_presenca') or request.POST.get('auto_submit_presenca') or request.GET.get('auto_submit_presenca'))
            evento_id_for_auto = (data.get('evento') or request.POST.get('evento') or request.GET.get('evento'))
            presenca_payload = None
            presenca_html = ''
            if auto_submit_flag and evento_id_for_auto:
                try:
                    from eventos.models import ParticipacaoEvento, EventoSessao
                    from django.utils import timezone as _tz
                    evento_obj = evento_auto
                    presenca_obj = PresencaVisitanteEvento(evento=evento_obj, membro=visitante, responsavel_registro=request.user)
                    presenca_obj.save()
                    sessao_id = None
                    try:
                        sessao_val = data.get('sessao') or request.POST.get('sessao') or request.GET.get('sessao')
                        sessao_id = int(sessao_val) if sessao_val else None
                    except Exception:
                        sessao_id = None
                    _sync_participacao_evento(request, evento_obj, visitante, sessao_id=sessao_id)
                    hora = presenca_obj.data_registro.strftime('%H:%M') if getattr(presenca_obj, 'data_registro', None) else ''
                    presenca_payload = {
                        'id': presenca_obj.pk,
                        'nome': visitante.nome,
                        'apelido': getattr(visitante, 'apelido', '') or '',
                        'hora': hora,
                    }
                    try:
                        presenca_html = render_to_string('secretaria/partials/_presenca_list_item.html', {
                            'presenca_id': presenca_obj.pk,
                            'presenca_nome': visitante.nome,
                            'presenca_apelido': getattr(visitante, 'apelido', '') or '',
                            'presenca_hora': hora,
                        }, request=request)
                    except Exception:
                        presenca_html = ''
                except Exception:
                    logger.exception('Erro criando presença automaticamente após criar visitante via AJAX')

            resp = {'visitante': created, 'saved': True, 'found_in_db': bool(persisted)}
            if presenca_payload:
                resp.update({'presenca': presenca_payload, 'presenca_html': presenca_html})
            return JsonResponse(resp)
        else:
            errors = {k: [str(e) for e in v] for k, v in form.errors.items()}
            try:
                errors_html = render_to_string('secretaria/partials/_visitante_form.html', {'form': form, 'ministerio': ministerio}, request=request)
            except Exception:
                errors_html = ''
            try:
                logger.warning('Form inválido ao criar visitante via AJAX: %s; POST keys: %s', errors, list(request.POST.keys()))
            except Exception:
                logger.warning('Form inválido ao criar visitante via AJAX: %s', errors)
            return JsonResponse({'errors': errors, 'errors_html': errors_html}, status=400)

    # GET → render partial
    try:
        igreja_inicial_for_form = (
            request.igreja_ativa if hasattr(request, 'igreja_ativa') and request.igreja_ativa
            else (allowed_churches.first() if allowed_churches and getattr(allowed_churches, 'exists', None) and allowed_churches.exists() else None)
        )
    except Exception:
        igreja_inicial_for_form = None

    q = request.GET.get('q')
    form_init_kwargs = {
        'ministerio': ministerio,
        'user': request.user,
        'allowed_churches': allowed_churches,
        'igreja_inicial': igreja_inicial_for_form,
    }
    if q:
        form_init_kwargs['initial'] = {'nome': q}
    try:
        form = MembroForm(**form_init_kwargs)
    except Exception as e:
        logger.exception('Erro ao instanciar MembroForm (GET) na criar_visitante_parcial: %s', e)
        try:
            form = MembroForm(ministerio=ministerio, user=request.user, allowed_churches=allowed_churches, igreja_inicial=igreja_inicial_for_form)
        except Exception:
            try:
                form = MembroForm(ministerio=ministerio, user=request.user, allowed_churches=allowed_churches)
            except Exception:
                form = MembroForm()

    if q:
        try:
            form.initial['nome'] = q
            if 'nome' in form.fields:
                form.fields['nome'].initial = q
        except Exception as exc:
            logger.warning('criar_visitante_parcial: falha ao preencher nome inicial: %s', exc)

    try:
        tipo_visitante = TipoPessoa.objects.get(nome__iexact='Visitante')
    except TipoPessoa.DoesNotExist:
        tipo_visitante = None
    try:
        default_status = StatusPessoa.objects.filter(nome__iexact='Ativo').first() or StatusPessoa.objects.first()
    except Exception as exc:
        logger.warning('criar_visitante_parcial: falha ao buscar status padrão (GET): %s', exc)
        default_status = None

    try:
        if hasattr(request, 'igreja_ativa') and request.igreja_ativa and 'igreja' in form.fields:
            igreja_field_qs = form.fields['igreja'].queryset
            try:
                if not igreja_field_qs.filter(pk=request.igreja_ativa.pk).exists():
                    form.fields['igreja'].queryset = igreja_field_qs.filter(pk__in=allowed_churches)
            except Exception as exc:
                logger.warning('criar_visitante_parcial: falha ao ajustar queryset de igreja: %s', exc)
                try:
                    form.fields['igreja'].queryset = allowed_churches.filter(pk=request.igreja_ativa.pk)
                except Exception as exc2:
                    logger.warning('criar_visitante_parcial: falha no fallback de queryset de igreja: %s', exc2)
            try:
                if not form.initial.get('igreja'):
                    form.initial['igreja'] = request.igreja_ativa
            except Exception as exc:
                logger.warning('criar_visitante_parcial: falha ao setar igreja inicial: %s', exc)
    except Exception as exc:
        logger.warning('criar_visitante_parcial: falha ao preparar campo de igreja: %s', exc)

    return render(request, 'secretaria/partials/_visitante_form.html', {
        'form': form,
        'ministerio': ministerio,
        'tipo_visitante_id': tipo_visitante.pk if tipo_visitante else '',
        'default_status_id': default_status.pk if default_status else '',
        'igreja_inicial_id': (igreja_inicial_for_form.pk if igreja_inicial_for_form else ''),
        'igreja_inicial_name': (getattr(igreja_inicial_for_form, 'nome_igreja', str(igreja_inicial_for_form)) if igreja_inicial_for_form else ''),
    })


# ---------------------------------------------------------------------------
# Acompanhamento de visita
# ---------------------------------------------------------------------------

@page_access_required('secretaria_acompanhamentos')
def registrar_acompanhamento_visita(request, membro_id):
    from ._helpers import igrejas_da_atuacao_secretaria

    ministerio = get_ministerio_or_error(request)
    allowed_churches = igrejas_da_atuacao_secretaria(
        request, get_allowed_churches_for_membros(request.user, ministerio),
    )
    membro = get_object_or_404(Membro, pk=membro_id, igreja__in=allowed_churches)
    if request.method == 'POST':
        form = AcompanhamentoVisitaForm(request.POST)
        if form.is_valid():
            acompanhamento = form.save(commit=False)
            acompanhamento.membro = membro
            acompanhamento.responsavel = request.user
            acompanhamento.save()
            messages.success(request, 'Acompanhamento registrado com sucesso!')
            return redirect('secretaria:editar_membro', membro_id=membro_id)
    else:
        now = timezone.localtime(timezone.now()).replace(second=0, microsecond=0)
        initial = {'data': now.strftime('%Y-%m-%dT%H:%M')}
        form = AcompanhamentoVisitaForm(initial=initial)
        acompanhamentos = AcompanhamentoVisita.objects.filter(membro=membro).order_by('-data')
        context = {
            'form': form,
            'membro': membro,
            'acompanhamentos': acompanhamentos,
        }
        return render(request, 'secretaria/registrar_acompanhamento_visita.html', context)
    return render(request, 'secretaria/registrar_acompanhamento_visita.html', {
        'form': form, 'membro': membro,
        'acompanhamentos': AcompanhamentoVisita.objects.filter(membro=membro).order_by('-data'),
    }, status=400)


# ---------------------------------------------------------------------------
# Utilitário interno: sincronizar ParticipacaoEvento
# ---------------------------------------------------------------------------

def _sync_participacao_evento(request, evento, membro, sessao_id=None):
    """Sincroniza a presença com ParticipacaoEvento. Não levanta exceção em caso de falha."""
    try:
        from eventos.models import ParticipacaoEvento, EventoSessao
        from django.utils import timezone as _tz
        if sessao_id is None:
            try:
                sessao_id = int(request.POST.get('sessao')) if request.POST.get('sessao') else None
            except Exception:
                sessao_id = None

        if sessao_id:
            parts = ParticipacaoEvento.objects.filter(evento=evento, membro=membro, sessao__pk=sessao_id)
        else:
            parts = ParticipacaoEvento.objects.filter(evento=evento, membro=membro)

        if parts.exists():
            parts.update(status='PRESENTE', confirmado_em=_tz.now(), justificativa_falta='')
        else:
            sessao_obj = None
            if sessao_id:
                try:
                    sessao_obj = EventoSessao.objects.get(pk=sessao_id, evento=evento)
                except Exception:
                    sessao_obj = None
            ParticipacaoEvento.objects.create(
                evento=evento, membro=membro, sessao=sessao_obj,
                papel='PARTICIPANTE', status='PRESENTE', confirmado_em=_tz.now(),
            )
    except Exception:
        logger.exception('Erro ao sincronizar ParticipacaoEvento')
