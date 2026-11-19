"""Observação explícita da projeção legada; não comprova história ou autoridade."""

from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from contas.constants import ADMIN_MINISTERIO
from .models import OrigemPessoaUsuarioVinculo, Pessoa, PessoaUsuarioVinculo
from .services_pessoa_usuario import ConflitoAssociacaoUsuario, _pk


@dataclass(frozen=True)
class AnaliseBaselinePessoaUsuario:
    pessoa_id: int
    usuario_id: int | None
    estado: str
    acao_proposta: str
    motivo_conflito: str | None = None


def _analisar(pessoa):
    historico = PessoaUsuarioVinculo.objects.filter(pessoa_id=pessoa.pk)
    atual = historico.filter(fim__isnull=True).first()
    if atual is not None and atual.usuario_id != pessoa.usuario_id:
        estado, razao = 'PROJECTION_CONFLICT', 'PROJECTION_HISTORY_MISMATCH'
    elif atual is not None:
        estado, razao = 'ALREADY_HAS_HISTORY', 'HISTORY_EXISTS'
    elif historico.exists():
        estado, razao = 'INCONSISTENT', 'HISTORY_WITHOUT_CURRENT_LINK'
    elif pessoa.usuario_id is not None and (
        PessoaUsuarioVinculo.objects.filter(usuario_id=pessoa.usuario_id, fim__isnull=True).exclude(pessoa_id=pessoa.pk).exists()
        or Pessoa.objects.filter(usuario_id=pessoa.usuario_id).exclude(pk=pessoa.pk).exists()
    ):
        estado, razao = 'USER_CONFLICT', 'USER_CURRENT_ON_ANOTHER_PERSON'
    elif pessoa.usuario_id is not None and not get_user_model().objects.filter(pk=pessoa.usuario_id).exists():
        estado, razao = 'INCONSISTENT', 'USER_NOT_FOUND'
    else:
        return AnaliseBaselinePessoaUsuario(
            pessoa.pk, pessoa.usuario_id, 'NO_USER' if pessoa.usuario_id is None else 'READY', 'REGISTER_BASELINE',
        )
    return AnaliseBaselinePessoaUsuario(pessoa.pk, pessoa.usuario_id, estado, 'REJECT', razao)


def analisar_baseline_pessoa_usuario(pessoa, operador=None):
    """Sem operador, analisa só o estado; com operador, valida sua autoridade.

    Não escreve ou adquire locks; a aplicação sempre revalida na transação.
    """
    try:
        atual = Pessoa.objects.get(pk=_pk(pessoa, 'pessoa'))
    except Pessoa.DoesNotExist as exc:
        raise ValidationError('Pessoa inexistente.') from exc
    if operador is not None:
        try:
            operador = get_user_model().objects.get(pk=_pk(operador, 'operador'))
        except get_user_model().DoesNotExist as exc:
            raise ValidationError('Operador inexistente.') from exc
        _validar_operador(operador, atual)
    return _analisar(atual)


def _validar_operador(operador, pessoa):
    if not operador.is_active:
        raise ValidationError('Operador inativo.')
    try:
        ministerio = pessoa.igreja.ministerio
    except ObjectDoesNotExist as exc:
        raise ValidationError('Não foi possível determinar o Ministério da Pessoa.') from exc
    if ministerio is None or ministerio.pk is None:
        raise ValidationError('Não foi possível determinar o Ministério da Pessoa.')
    if operador.is_superuser or ministerio.administrador_principal_id == operador.pk:
        return
    perfil = getattr(operador, 'perfil', None)
    # Propriedade de outro tenant não equivale a pertencimento a este Group.
    if perfil is None or perfil.ministerio_id != ministerio.pk or not operador.groups.filter(name=ADMIN_MINISTERIO).exists():
        raise ValidationError('Baseline exige administração do mesmo Ministério.')


def registrar_baseline_pessoa_usuario(pessoa, operador, motivo):
    """Registra revisão 1 no instante observado, sem atualizar Pessoa.usuario.

    NULL é aceito somente pela seleção individual explícita do chamador.
    Qualquer histórico anterior impede nova observação inicial.
    """
    pessoa_id, operador_id = _pk(pessoa, 'pessoa'), _pk(operador, 'operador')
    if not isinstance(motivo, str) or not motivo.strip():
        raise ValidationError({'motivo': 'Informe o motivo explícito do baseline.'})
    try:
        with transaction.atomic():
            observado = Pessoa.objects.values_list('usuario_id', flat=True).get(pk=pessoa_id)
            ids = sorted({pk for pk in (observado, operador_id) if pk is not None})
            # Mesma ordem da associação normal: Users por PK -> Pessoa.
            # A Pessoa estável serializa inclusive a ausência de histórico.
            usuarios = {u.pk: u for u in get_user_model().objects.select_for_update().filter(pk__in=ids).order_by('pk')}
            if len(usuarios) != len(ids):
                raise ValidationError('User ou operador inexistente.')
            atual = Pessoa.objects.select_for_update().get(pk=pessoa_id)
            if atual.usuario_id != observado:
                raise ConflitoAssociacaoUsuario('PROJECTION_CHANGED_DURING_BASELINE')
            _validar_operador(usuarios[operador_id], atual)
            analise = _analisar(atual)
            if analise.acao_proposta != 'REGISTER_BASELINE':
                raise ConflitoAssociacaoUsuario(f'{analise.estado}: {analise.motivo_conflito}')
            return PessoaUsuarioVinculo.objects.create(
                pessoa=atual, usuario_id=atual.usuario_id, revisao=1, inicio=timezone.now(),
                criado_por_id=operador_id, motivo=motivo, origem=OrigemPessoaUsuarioVinculo.BASELINE,
            )
    except Pessoa.DoesNotExist as exc:
        raise ValidationError('Pessoa inexistente.') from exc
    except IntegrityError as exc:
        raise ConflitoAssociacaoUsuario('BASELINE_CONCURRENT_CONFLICT') from exc
