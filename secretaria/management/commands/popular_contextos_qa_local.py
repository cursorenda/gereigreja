"""Identidade dedicada de QA; o builder compartilhado permanece independente."""

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from secretaria.models import OrigemPessoaUsuarioVinculo

from configuracao.models import Departamento, Igreja
from contas.contexto_atuacao_sessao import _TIPOS_INTEGRADOS
from contas.services_contextos import preparar_vinculos_contextos
from .popular_ambiente_local import (
    CONGREGACAO_NOME, DEPARTAMENTO_CODIGO, MINISTERIO_NOME,
    _solicitar_senha_local, validar_ambiente_local,
)


QA_USERNAME = 'qa_contextos_local'


def preparar_qa_local(*, password=None, permitir_settings_test=False):
    validar_ambiente_local(permitir_settings_test=permitir_settings_test)
    return _preparar_qa_local(password=password)


@transaction.atomic
def _preparar_qa_local(*, password):
    User = get_user_model()
    igreja = Igreja.objects.get(
        ministerio__nome_fantasia=MINISTERIO_NOME, ministerio__is_demo=False,
        nome_igreja=CONGREGACAO_NOME,
    )
    departamento = Departamento.objects.get(igreja=igreja, codigo_interno=DEPARTAMENTO_CODIGO)
    operador = User.objects.get(username='pastor_local_teste')
    usuario, criado = User.objects.get_or_create(
        username=QA_USERNAME,
        defaults={'first_name': 'QA Contextos Local', 'email': 'qa_contextos_local@local.test'},
    )
    if criado:
        if not password:
            raise CommandError('Informe uma senha exclusivamente local para criar a identidade QA.')
        usuario.set_password(password)
        usuario.save(update_fields=['password'])
    contextos = preparar_vinculos_contextos(
        usuario=usuario, igreja=igreja, tipos=_TIPOS_INTEGRADOS,
        departamento=departamento, operador_equipes=operador,
        operador=operador, origem=OrigemPessoaUsuarioVinculo.QA,
    )
    if len(contextos) != 12 or {ctx.tipo for ctx in contextos} != _TIPOS_INTEGRADOS:
        raise CommandError('A identidade QA contém vínculos adicionais ou cobertura diferente dos 12 tipos.')
    return usuario, contextos


class Command(BaseCommand):
    help = 'Prepara os 12 contextos reais de qa_contextos_local no SQLite local já provisionado.'

    def handle(self, *args, **options):
        validar_ambiente_local()
        password = None
        if not get_user_model().objects.filter(username=QA_USERNAME).exists():
            password = _solicitar_senha_local()
        try:
            usuario, contextos = preparar_qa_local(password=password)
        except (ValidationError, Igreja.DoesNotExist, Departamento.DoesNotExist,
                get_user_model().DoesNotExist) as exc:
            raise CommandError(f'Preparação abortada sem alterações: {exc}') from exc
        self.stdout.write(f'username={usuario.username}; is_superuser={usuario.is_superuser}; is_staff={usuario.is_staff}')
        self.stdout.write(f'context_count={len(contextos)}')
        for contexto in contextos:
            self.stdout.write(f'{contexto.chave} | {contexto.titulo}')
