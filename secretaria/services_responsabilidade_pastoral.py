"""Fonte de domínio aditiva; nenhum consumidor de autorização usa este serviço."""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from configuracao.models import Igreja
from contas.constants import ADMIN_MINISTERIO, user_tem_grupo
from secretaria.models import Pessoa, ResponsabilidadePastoral


def _validar_operador(usuario, igreja):
    if not getattr(usuario, 'is_authenticated', False) or not usuario.is_active or not usuario.pk:
        raise ValidationError('Autoria exige usuário autenticado e ativo.')
    if usuario.is_superuser or igreja.ministerio.administrador_principal_id == usuario.pk:
        return
    perfil = getattr(usuario, 'perfil', None)
    if (
        perfil is None or perfil.ministerio_id != igreja.ministerio_id
        or not user_tem_grupo(usuario, ADMIN_MINISTERIO)
    ):
        raise ValidationError('A designação exige administração do mesmo Ministério.')


def _vigentes():
    # Fail closed se outra operação legada tornar as identidades incoerentes.
    return ResponsabilidadePastoral.objects.filter(
        data_fim__isnull=True, pessoa__igreja__ministerio_id=F('igreja__ministerio_id'),
    )


def obter_responsabilidade_pastoral_vigente(*, igreja):
    return _vigentes().select_related('pessoa', 'igreja').filter(igreja=igreja).first()


def pessoa_e_responsavel_pastoral_da_igreja(*, pessoa, igreja):
    return _vigentes().filter(pessoa=pessoa, igreja=igreja).exists()


def igrejas_sob_responsabilidade_pastoral(*, pessoa):
    return Igreja.objects.filter(pk__in=_vigentes().filter(pessoa=pessoa).values('igreja_id'))


@transaction.atomic
def designar_responsavel_pastoral(*, pessoa, igreja, usuario, data_inicio=None, motivo=''):
    igreja = Igreja.objects.select_for_update().get(pk=igreja.pk)
    _validar_operador(usuario, igreja)
    pessoa = Pessoa.objects.select_for_update().get(pk=pessoa.pk)
    if pessoa.igreja.ministerio_id != igreja.ministerio_id:
        raise ValidationError('Pessoa e igreja devem pertencer ao mesmo Ministério.')
    if ResponsabilidadePastoral.objects.filter(igreja=igreja, data_fim__isnull=True).exists():
        raise ValidationError('A igreja já possui responsável vigente; encerre-o explicitamente.')
    return ResponsabilidadePastoral.objects.create(
        pessoa=pessoa, igreja=igreja, criado_por=usuario,
        data_inicio=data_inicio or timezone.localdate(), motivo=motivo,
    )


@transaction.atomic
def encerrar_responsabilidade_pastoral(*, responsabilidade, usuario, data_fim=None):
    # Usa a igreja persistida, não uma alteração em memória do chamador.
    referencia = ResponsabilidadePastoral.objects.get(pk=responsabilidade.pk)
    igreja = Igreja.objects.select_for_update().get(pk=referencia.igreja_id)
    _validar_operador(usuario, igreja)
    Pessoa.objects.select_for_update().get(pk=referencia.pessoa_id)
    atual = ResponsabilidadePastoral.objects.select_for_update().get(pk=referencia.pk)
    if atual.data_fim is not None:
        raise ValidationError('Responsabilidade já encerrada; o histórico foi preservado.')
    atual.data_fim = data_fim or timezone.localdate()
    atual.encerrado_por = usuario
    atual.save()
    return atual
