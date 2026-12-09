from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from contas.contexto_atuacao_sessao import obter_contexto_atuacao_ativo
from contas.constants import ADMIN_MINISTERIO, user_tem_grupo
from contas.page_permissions import user_can_access_page
from configuracao.models import Igreja
from core.decorators import page_access_required
from core.utils import get_igrejas_permitidas, get_igrejas_selecionaveis
from notificacoes.models import Notificacao

from .models import Membro, MembroCargo, Pessoa, TransferenciaMembro
from .transferencia_forms import TransferenciaMembroForm


def _get_igrejas_permitidas(request):
    if hasattr(request, 'igrejas_permitidas') and request.igrejas_permitidas is not None:
        return request.igrejas_permitidas
    return Igreja.objects.none()


def _igrejas_no_escopo_da_atuacao(request):
    contexto = obter_contexto_atuacao_ativo(request)
    if contexto is None:
        return Igreja.objects.none()

    igrejas = _get_igrejas_permitidas(request).filter(
        ministerio_id=contexto.ministerio_id,
    )
    if contexto.tipo in {'pastor-local', 'secretario-local'}:
        return igrejas.filter(pk=contexto.igreja_id)
    if contexto.tipo == 'admin-ministerio':
        return igrejas
    return Igreja.objects.none()


def _transferencias_no_escopo(request):
    igrejas = _igrejas_no_escopo_da_atuacao(request)
    return TransferenciaMembro.objects.filter(
        Q(igreja_origem__in=igrejas) | Q(igreja_destino__in=igrejas)
    )


def _transferencias_com_destino_no_escopo(request):
    return TransferenciaMembro.objects.filter(
        igreja_destino__in=_igrejas_no_escopo_da_atuacao(request)
    )


def _transferencias_com_origem_no_escopo(request):
    return TransferenciaMembro.objects.filter(
        igreja_origem__in=_igrejas_no_escopo_da_atuacao(request)
    )


def _pode_notificar_gestor(usuario, igreja):
    if user_can_access_page(usuario, 'secretaria_transferencias', igreja=igreja):
        return True
    if not user_tem_grupo(usuario, ADMIN_MINISTERIO):
        return False

    igreja_admin = get_igrejas_selecionaveis(usuario, igreja.ministerio).filter(
        tipo_igreja__in=('sede', 'independente'),
    ).first()
    return igreja_admin is not None and user_can_access_page(
        usuario,
        'secretaria_transferencias',
        igreja=igreja_admin,
    )


def _notificar_igreja_destino_sobre_transferencia(transferencia):
    """
    Cria notificações para usuários que podem aprovar na igreja destino.
    """
    User = get_user_model()
    ministerio = transferencia.igreja_destino.ministerio
    destinatarios = User.objects.filter(
        is_active=True,
        perfil__ministerio=ministerio,
    ).distinct()

    for usuario in destinatarios:
        if usuario == transferencia.usuario_solicitante:
            continue

        if not _pode_notificar_gestor(usuario, transferencia.igreja_destino):
            continue

        igrejas_usuario = get_igrejas_permitidas(usuario, ministerio)
        if not igrejas_usuario.filter(pk=transferencia.igreja_destino_id).exists():
            continue

        Notificacao.objects.create(
            user=usuario,
            ministerio=ministerio,
            message=(
                f"Nova solicitação de transferência para aprovação: "
                f"{transferencia.membro.nome} -> {transferencia.igreja_destino.nome_igreja}."
            ),
            notification_type='aviso',
            url='/secretaria/transferencias/',
        )


def _notificar_gestores_igreja(igreja, transferencia, mensagem, exclude_user=None):
    """Notifica gestores do escopo da igreja informada."""
    User = get_user_model()
    ministerio = igreja.ministerio
    destinatarios = User.objects.filter(is_active=True, perfil__ministerio=ministerio).distinct()

    for usuario in destinatarios:
        if exclude_user and usuario.pk == exclude_user.pk:
            continue
        if not _pode_notificar_gestor(usuario, igreja):
            continue
        igrejas_usuario = get_igrejas_permitidas(usuario, ministerio)
        if not igrejas_usuario.filter(pk=igreja.pk).exists():
            continue

        Notificacao.objects.create(
            user=usuario,
            ministerio=ministerio,
            message=mensagem,
            notification_type='aviso',
            url='/secretaria/transferencias/',
        )


def _append_observacao(transferencia, observacao):
    texto = (observacao or '').strip()
    if not texto:
        return
    if transferencia.observacao:
        transferencia.observacao = f"{transferencia.observacao}\n{texto}"
    else:
        transferencia.observacao = texto


def _parse_int_or_none(value):
    if value in (None, ''):
        return None
    try:
        return int(value)
    except (TypeError, ValueError, ValidationError):
        return None


@page_access_required('secretaria_transferencias', navegacional=True)
def solicitar_transferencia(request):
    igrejas_origem = _igrejas_no_escopo_da_atuacao(request)

    # Em POST, o campo membro pode vir desabilitado no form (não enviado);
    # por isso mantemos fallback para o membro_id da querystring.
    membro_id_raw = request.POST.get('membro') or request.GET.get('membro_id')
    membro_id = _parse_int_or_none(membro_id_raw)
    membro = None

    if membro_id_raw and membro_id is None:
        messages.error(request, 'ID de membro inválido para solicitar transferência.')
        return redirect('secretaria:lista_membros')

    if membro_id is not None:
        membro_qs = Membro.objects.select_related('igreja', 'igreja__ministerio')
        membro_qs = membro_qs.filter(igreja__in=igrejas_origem)
        membro = get_object_or_404(membro_qs, pk=membro_id)

    if request.method == 'POST':
        form = TransferenciaMembroForm(
            request.POST,
            user=request.user,
            membro=membro,
            igrejas_origem=igrejas_origem,
        )
        if form.is_valid():
            membro_id = form.cleaned_data['membro'].pk
            with transaction.atomic():
                membro_atual = get_object_or_404(
                    Membro.objects.select_for_update(of=('self',)).select_related('igreja', 'igreja__ministerio')
                    .filter(igreja__in=igrejas_origem),
                    pk=membro_id,
                )
                igreja_destino = get_object_or_404(
                    Igreja.objects.select_for_update(of=('self',)),
                    pk=form.cleaned_data['igreja_destino'].pk,
                )
                if (
                    igreja_destino.pk == membro_atual.igreja_id
                    or igreja_destino.ministerio_id != membro_atual.igreja.ministerio_id
                ):
                    form.add_error(
                        'igreja_destino',
                        'A igreja de destino deve ser diferente da origem e pertencer ao mesmo Ministério.',
                    )
                elif TransferenciaMembro.objects.filter(
                    membro_id=membro_atual.pk,
                    status=TransferenciaMembro.STATUS_AGUARDANDO,
                ).exists():
                    form.add_error(
                        None,
                        'Já existe uma transferência pendente para este membro.',
                    )
                else:
                    transferencia = form.save(commit=False)
                    transferencia.membro = membro_atual
                    transferencia.igreja_origem = membro_atual.igreja
                    transferencia.igreja_destino = igreja_destino
                    transferencia.usuario_solicitante = request.user
                    transferencia.status = TransferenciaMembro.STATUS_AGUARDANDO
                    transferencia.save()

            if not form.errors:
                _notificar_igreja_destino_sobre_transferencia(transferencia)
                Notificacao.objects.create(
                    user=request.user,
                    ministerio=transferencia.igreja_origem.ministerio,
                    message=(
                        f"Solicitação registrada: {transferencia.membro.nome} -> "
                        f"{transferencia.igreja_destino.nome_igreja}. Aguardando aprovação."
                    ),
                    notification_type='info',
                    url='/secretaria/transferencias/',
                )

                messages.success(request, 'Solicitação de transferência criada com sucesso.')
                return redirect('secretaria:lista_transferencias')
    else:
        form = TransferenciaMembroForm(
            user=request.user,
            membro=membro,
            igrejas_origem=igrejas_origem,
        )

    return render(
        request,
        'secretaria/transferencia_form.html',
        {
            'form': form,
            'membro': membro,
        },
    )


@page_access_required('secretaria_transferencias', navegacional=True)
def lista_transferencias(request):
    transferencias = _transferencias_no_escopo(request).select_related(
        'membro',
        'igreja_origem',
        'igreja_destino',
        'usuario_solicitante',
        'usuario_aprovador',
    )

    igrejas_permitidas_ids = list(
        _igrejas_no_escopo_da_atuacao(request).values_list('id', flat=True)
    )

    return render(
        request,
        'secretaria/transferencia_list.html',
        {
            'transferencias': transferencias,
            'igrejas_permitidas_ids': igrejas_permitidas_ids,
        },
    )


@page_access_required('secretaria_transferencias', navegacional=True)
def aprovar_transferencia(request, pk):
    if request.method == 'POST':
        with transaction.atomic():
            transferencia = get_object_or_404(
                _transferencias_com_destino_no_escopo(request)
                .select_for_update(of=('self',))
                .select_related('igreja_origem', 'igreja_destino'),
                pk=pk,
            )
            if transferencia.status != TransferenciaMembro.STATUS_AGUARDANDO:
                messages.warning(request, 'A transferência já foi processada anteriormente.')
                return redirect('secretaria:lista_transferencias')

            membro = get_object_or_404(
                Membro.objects.select_for_update(of=('self',)).select_related('igreja'),
                pk=transferencia.membro_id,
            )
            if (
                membro.igreja_id != transferencia.igreja_origem_id
                or transferencia.igreja_origem.ministerio_id
                != transferencia.igreja_destino.ministerio_id
                or membro.igreja.ministerio_id
                != transferencia.igreja_origem.ministerio_id
            ):
                messages.error(
                    request,
                    'A solicitação está obsoleta ou possui igrejas incompatíveis e não pode ser aprovada.',
                )
                return redirect('secretaria:lista_transferencias')

            ocupacoes_ativas = list(
                MembroCargo.objects.filter(
                    membro_id=membro.pk,
                    data_fim__isnull=True,
                ).order_by('id')
            )
            if ocupacoes_ativas:
                messages.error(
                    request,
                    'Não foi possível aprovar a transferência porque o membro possui cargos ativos. '
                    'Solicite a regularização dessas ocupações no gerenciamento de cargos antes de tentar novamente. '
                    'A transferência permanece pendente.',
                )
                return redirect('secretaria:lista_transferencias')

            Pessoa.objects.filter(pk=membro.pk).update(
                igreja_id=transferencia.igreja_destino_id,
            )
            transferencia.status = TransferenciaMembro.STATUS_APROVADA
            transferencia.data_aprovacao = timezone.now()
            transferencia.usuario_aprovador = request.user
            transferencia.save(update_fields=['status', 'data_aprovacao', 'usuario_aprovador'])

        Notificacao.objects.create(
            user=transferencia.usuario_solicitante,
            ministerio=transferencia.igreja_destino.ministerio,
            message=(
                f"Transferência aprovada: {transferencia.membro.nome} foi recebido em "
                f"{transferencia.igreja_destino.nome_igreja}."
            ),
            notification_type='sucesso',
            url='/secretaria/transferencias/',
        )

        messages.success(request, 'Transferência aprovada e membro movido para a igreja de destino.')
        return redirect('secretaria:lista_transferencias')

    transferencia = get_object_or_404(
        _transferencias_com_destino_no_escopo(request).select_related(
            'membro', 'igreja_origem', 'igreja_destino',
        ),
        pk=pk,
    )
    return render(
        request,
        'secretaria/transferencia_aprovar.html',
        {'transferencia': transferencia},
    )


@page_access_required('secretaria_transferencias', navegacional=True)
def recusar_transferencia(request, pk):
    if request.method == 'POST':
        motivo = request.POST.get('motivo', '').strip()
        with transaction.atomic():
            transferencia = get_object_or_404(
                _transferencias_com_destino_no_escopo(request)
                .select_for_update(of=('self',))
                .select_related('membro', 'igreja_origem', 'igreja_destino', 'usuario_solicitante'),
                pk=pk,
            )
            if transferencia.status != TransferenciaMembro.STATUS_AGUARDANDO:
                messages.warning(request, 'A transferência já foi processada anteriormente.')
                return redirect('secretaria:lista_transferencias')

            transferencia.status = TransferenciaMembro.STATUS_RECUSADA
            transferencia.data_aprovacao = timezone.now()
            transferencia.usuario_aprovador = request.user
            _append_observacao(
                transferencia,
                f"[Recusa] {motivo}" if motivo else "[Recusa] Sem motivo informado",
            )
            transferencia.save(
                update_fields=['status', 'data_aprovacao', 'usuario_aprovador', 'observacao'],
            )

        mensagem = (
            f"Transferência recusada por {transferencia.igreja_destino.nome_igreja}: "
            f"{transferencia.membro.nome}."
        )
        if motivo:
            mensagem += f" Motivo: {motivo}"

        Notificacao.objects.create(
            user=transferencia.usuario_solicitante,
            ministerio=transferencia.igreja_destino.ministerio,
            message=mensagem,
            notification_type='alerta',
            url='/secretaria/transferencias/',
        )

        _notificar_gestores_igreja(
            transferencia.igreja_origem,
            transferencia,
            mensagem,
            exclude_user=transferencia.usuario_solicitante,
        )

        messages.success(request, 'Transferência recusada e origem notificada.')
        return redirect('secretaria:lista_transferencias')

    transferencia = get_object_or_404(
        _transferencias_com_destino_no_escopo(request).select_related(
            'membro', 'igreja_origem', 'igreja_destino', 'usuario_solicitante',
        ),
        pk=pk,
    )
    return render(
        request,
        'secretaria/transferencia_recusar.html',
        {'transferencia': transferencia},
    )


@page_access_required('secretaria_transferencias', navegacional=True)
def cancelar_transferencia(request, pk):
    if request.method == 'POST':
        motivo = request.POST.get('motivo', '').strip()
        with transaction.atomic():
            transferencia = get_object_or_404(
                _transferencias_com_origem_no_escopo(request)
                .select_for_update(of=('self',))
                .select_related('membro', 'igreja_origem', 'igreja_destino', 'usuario_solicitante'),
                pk=pk,
            )
            ministerio = transferencia.igreja_origem.ministerio
            igrejas_usuario = get_igrejas_permitidas(request.user, ministerio)
            pode_cancelar = (
                request.user.pk == transferencia.usuario_solicitante_id
                or request.user.is_superuser
                or igrejas_usuario.filter(pk=transferencia.igreja_origem_id).exists()
            )
            if not pode_cancelar:
                raise PermissionDenied
            if transferencia.status != TransferenciaMembro.STATUS_AGUARDANDO:
                messages.warning(request, 'A transferência já foi processada anteriormente.')
                return redirect('secretaria:lista_transferencias')

            transferencia.status = TransferenciaMembro.STATUS_CANCELADA
            transferencia.data_aprovacao = timezone.now()
            transferencia.usuario_aprovador = request.user
            _append_observacao(
                transferencia,
                f"[Cancelamento] {motivo}" if motivo else "[Cancelamento] Sem motivo informado",
            )
            transferencia.save(
                update_fields=['status', 'data_aprovacao', 'usuario_aprovador', 'observacao'],
            )

        mensagem = (
            f"Transferência cancelada na origem ({transferencia.igreja_origem.nome_igreja}): "
            f"{transferencia.membro.nome}."
        )
        if motivo:
            mensagem += f" Motivo: {motivo}"

        _notificar_gestores_igreja(
            transferencia.igreja_destino,
            transferencia,
            mensagem,
            exclude_user=request.user,
        )

        messages.success(request, 'Transferência cancelada e destino notificado.')
        return redirect('secretaria:lista_transferencias')

    transferencia = get_object_or_404(
        _transferencias_com_origem_no_escopo(request).select_related(
            'membro', 'igreja_origem', 'igreja_destino', 'usuario_solicitante',
        ),
        pk=pk,
    )
    ministerio = transferencia.igreja_origem.ministerio
    igrejas_usuario = get_igrejas_permitidas(request.user, ministerio)
    if (
        request.user.pk != transferencia.usuario_solicitante_id
        and not request.user.is_superuser
        and not igrejas_usuario.filter(pk=transferencia.igreja_origem_id).exists()
    ):
        raise PermissionDenied

    return render(
        request,
        'secretaria/transferencia_cancelar.html',
        {'transferencia': transferencia},
    )
