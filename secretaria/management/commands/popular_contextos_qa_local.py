"""Identidade dedicada de QA; o builder compartilhado permanece independente."""

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from secretaria.models import OrigemPessoaUsuarioVinculo, ResponsabilidadePastoral

from configuracao.models import Departamento, Igreja
from contas.contexto_atuacao_sessao import _TIPOS_INTEGRADOS
from contas.services_contextos import GRUPOS_POR_CONTEXTO, preparar_vinculos_contextos
from .popular_ambiente_local import (
    CONGREGACAO_NOME, DEPARTAMENTO_CODIGO, MINISTERIO_NOME, SEDE_NOME,
    _solicitar_senha_local, validar_ambiente_local,
)


QA_USERNAME = 'qa_contextos_local'
QA_CONTEXT_TYPES = _TIPOS_INTEGRADOS - {'pastor-local'}


def preparar_qa_local(*, password=None, permitir_settings_test=False):
    validar_ambiente_local(permitir_settings_test=permitir_settings_test)
    return _preparar_qa_local(password=password)


@transaction.atomic
def _preparar_qa_local(*, password):
    User = get_user_model()
    # AUTH N4: QA agrega admin+secretario_local; precisa de unidade principal inequívoca.
    # Usa a sede local (sede única no ministério local) em vez da congregação.
    ministerio_qs = Igreja.objects.filter(
        ministerio__nome_fantasia=MINISTERIO_NOME, ministerio__is_demo=False, tipo_igreja='sede',
    )
    if ministerio_qs.count() != 1:
        raise CommandError(
            'Estrutura ministerial ambígua: a preparação QA exige exatamente uma sede canônica.'
        )
    igreja = Igreja.objects.get(
        ministerio__nome_fantasia=MINISTERIO_NOME, ministerio__is_demo=False,
        nome_igreja=SEDE_NOME,
    )
    departamento = Departamento.objects.filter(igreja=igreja, codigo_interno=DEPARTAMENTO_CODIGO).first()
    if departamento is None:
        congregacao = Igreja.objects.get(
            ministerio__nome_fantasia=MINISTERIO_NOME, ministerio__is_demo=False,
            nome_igreja=CONGREGACAO_NOME,
        )
        depto_cong = Departamento.objects.get(igreja=congregacao, codigo_interno=DEPARTAMENTO_CODIGO)
        departamento, _ = Departamento.objects.get_or_create(
            igreja=igreja,
            codigo_interno=DEPARTAMENTO_CODIGO,
            defaults={
                'departamento_ministerial': depto_cong.departamento_ministerial,
                'nome_exibicao': depto_cong.nome_exibicao,
                'tipo_departamento': depto_cong.tipo_departamento,
                'classificacao': depto_cong.classificacao,
                'ativo': True,
            },
        )
    operador = User.objects.get(username='pastor_local_teste')
    operador_equipes = User.objects.get(username='secretario_local_teste')
    usuario, criado = User.objects.get_or_create(
        username=QA_USERNAME,
        defaults={'first_name': 'QA Contextos Local', 'email': 'qa_contextos_local@local.test'},
    )
    if criado:
        if not password:
            raise CommandError('Informe uma senha exclusivamente local para criar a identidade QA.')
        usuario.set_password(password)
        usuario.save(update_fields=['password'])
    usuario = User.objects.select_for_update().get(pk=usuario.pk)
    if ResponsabilidadePastoral.objects.filter(pessoa__usuario=usuario, data_fim__isnull=True).exists():
        raise CommandError('A identidade agregadora QA possui responsabilidade pastoral; exige revisão explícita.')
    # Somente esta identidade gerenciada converge os grupos do catálogo conhecido.
    # Grupos externos são preservados; o builder genérico continua sendo aditivo.
    grupos_desejados = {GRUPOS_POR_CONTEXTO[t] for t in QA_CONTEXT_TYPES if t in GRUPOS_POR_CONTEXTO}
    grupos_obsoletos = set(GRUPOS_POR_CONTEXTO.values()) - grupos_desejados
    usuario.groups.remove(*usuario.groups.filter(name__in=grupos_obsoletos))
    contextos = preparar_vinculos_contextos(
        usuario=usuario, igreja=igreja, tipos=QA_CONTEXT_TYPES,
        departamento=departamento, operador_equipes=operador_equipes,
        operador=operador, origem=OrigemPessoaUsuarioVinculo.QA,
    )
    if len(contextos) != 11 or {ctx.tipo for ctx in contextos} != QA_CONTEXT_TYPES:
        raise CommandError('A identidade QA contém vínculos adicionais ou cobertura diferente dos 11 tipos.')
    return usuario, contextos


class Command(BaseCommand):
    help = 'Prepara os 11 contextos agregados de qa_contextos_local; Pastor Local usa a identidade dedicada.'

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
