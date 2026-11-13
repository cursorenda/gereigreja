"""Preparação explícita de vínculos de showcase; não concede acesso por contexto."""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import MultipleObjectsReturned, ValidationError
from django.db import transaction
from django.utils import timezone

from configuracao.models import DepartamentoVinculo, Igreja, Ministerio, PerfilUsuario
from configuracao.services_departamentos import DepartamentoVinculoService
from escola_biblica.models import AnoLetivo, Classe, Turma
from escola_biblica.services_escopo import resolver_igreja_turma
from secretaria.models import Cargo, MembroCargo, Pessoa, StatusPessoa, TipoPessoa

from . import constants as roles
from .contexto_atuacao import cargo_e_funcao_docente_ebd, resolver_contextos_atuacao
from .contexto_atuacao_sessao import _TIPOS_INTEGRADOS


GRUPOS_POR_CONTEXTO = {
    'admin-ministerio': roles.ADMIN_MINISTERIO,
    'secretaria-ministerial': roles.LIDERANCA_SECRETARIA,
    'tesouraria-ministerial': roles.LIDERANCA_FINANCEIRA,
    'pastor-local': roles.PASTOR_LOCAL,
    'secretario-local': roles.SECRETARIO_LOCAL,
    'tesoureiro': roles.TESOUREIRO,
    'equipe-eventos': roles.EQUIPE_EVENTOS,
    'superintendente-ebd': roles.SUPERINTENDENTE_EBD,
    'secretaria-ebd': roles.SECRETARIA_EBD,
    'professor-ebd': roles.PROFESSOR_EBD,
    'membro': roles.MEMBRO_COMUM,
}
_CONTEXTOS_COM_PESSOA = {'membro', 'professor-ebd', 'departamento'}


def _preparar_docencia(*, pessoa, igreja, turma=None):
    cargo, _ = Cargo.objects.get_or_create(nome='Professor EBD', defaults={'is_ebd': True})
    if not cargo_e_funcao_docente_ebd(cargo) or (
        cargo.grupo_permissao_id and cargo.grupo_permissao.name != roles.PROFESSOR_EBD
    ):
        raise ValidationError('O cargo Professor EBD existente é incompatível; não foi alterado.')
    # get_or_create falha diante de duplicidade, em vez de escolher um vínculo.
    MembroCargo.objects.get_or_create(
        membro=pessoa, cargo=cargo, data_fim__isnull=True,
        defaults={'data_inicio': timezone.localdate()},
    )
    ano, _ = AnoLetivo.objects.get_or_create(ano=timezone.localdate().year)
    if not ano.ativo:
        raise ValidationError('O ano letivo atual está inativo.')
    if turma is None:
        nome = f'Showcase {pessoa.usuario_id}'
        classe, _ = Classe.objects.get_or_create(
            igreja=igreja, nome=nome, defaults={'departamento': 'ADULTO'},
        )
        turma, _ = Turma.objects.get_or_create(
            igreja=igreja, classe=classe, ano_letivo=ano, nome=nome,
        )
    else:
        turma = Turma.objects.select_related('classe').get(pk=turma.pk)
        if turma.igreja_id != igreja.pk or turma.classe.igreja_id != igreja.pk or turma.ano_letivo_id != ano.pk:
            raise ValidationError('A turma docente informada deve ser da mesma igreja e ano atual.')
    turma.full_clean()
    # O M2M legado aponta ao proxy Membro; o PK é da mesma Pessoa canônica.
    turma.membros.add(pessoa.pk)
    if resolver_igreja_turma(turma) != igreja.pk:
        raise ValidationError('As fontes de identidade da turma são conflitantes.')


@transaction.atomic
def preparar_vinculos_contextos(*, usuario, igreja, tipos, departamento=None, operador_equipes=None, turma_docente=None):
    """Prepara somente fontes dos tipos pedidos e retorna o resolver real.

    Uso administrativo explícito em identidades fictícias dedicadas, nunca por
    view/API. O chamador fornece tenant/igreja elegíveis e o operador canônico de
    equipes. Não modifica planos, assinatura, guards, credenciais ou identidade.
    Vínculos/papéis existentes são preservados; subconjuntos podem coexistir com
    atuações anteriores. Prérequisito global de acesso continua sendo canônico.
    """
    desejados = frozenset(tipos)
    if not desejados or desejados - _TIPOS_INTEGRADOS:
        raise ValidationError('Informe tipos canônicos de contexto, sem tipos artificiais.')
    usuario = get_user_model().objects.select_for_update().get(pk=usuario.pk)
    igreja = Igreja.objects.select_related('ministerio').get(pk=igreja.pk)
    ministerio = igreja.ministerio
    if usuario.is_staff or usuario.is_superuser or not usuario.is_active:
        raise ValidationError('A identidade deve estar ativa, sem staff e sem superuser.')
    if not ministerio.ativo:
        raise ValidationError('O Ministério precisa estar ativo.')
    if Ministerio.objects.filter(administrador_principal=usuario).exclude(pk=ministerio.pk).exists():
        raise ValidationError('O usuário administra outro tenant.')
    if PerfilUsuario.objects.filter(user=usuario).exclude(ministerio=ministerio).exists():
        raise ValidationError('O perfil pertence a outro tenant.')
    if Igreja.objects.filter(usuarios_permitidos__user=usuario).exclude(ministerio=ministerio).exists():
        raise ValidationError('O perfil contém igreja permitida de outro tenant.')
    if Pessoa.objects.filter(usuario=usuario).exclude(igreja=igreja).exists():
        raise ValidationError('A Pessoa vinculada pertence a outra igreja; identidade preservada.')
    if 'departamento' in desejados:
        if departamento is None:
            raise ValidationError('Informe o Departamento canônico explicitamente.')
        departamento.refresh_from_db()
        definicao = departamento.departamento_ministerial
        if departamento.igreja_id != igreja.pk or not departamento.ativo or (
            definicao and (not definicao.ativo or definicao.ministerio_id != ministerio.pk)
        ):
            raise ValidationError('Departamento inativo ou incompatível com o tenant/igreja.')

    try:
        perfil, _ = PerfilUsuario.objects.get_or_create(user=usuario, defaults={'ministerio': ministerio})
        locais = desejados - {'admin-ministerio', 'secretaria-ministerial',
                             'tesouraria-ministerial', 'membro', 'departamento'}
        if locais:
            perfil.igrejas_permitidas.add(igreja)
        pessoa = None
        if desejados & _CONTEXTOS_COM_PESSOA:
            try:
                pessoa = Pessoa.objects.get(usuario=usuario)
            except Pessoa.DoesNotExist:
                tipo, _ = TipoPessoa.objects.get_or_create(nome='Membro')
                status, _ = StatusPessoa.objects.get_or_create(nome='Ativo')
                pessoa = Pessoa.objects.create(
                    usuario=usuario, igreja=igreja,
                    nome=usuario.get_full_name() or usuario.get_username(),
                    tipo_pessoa=tipo, status_pessoa=status,
                )
        if 'professor-ebd' in desejados:
            _preparar_docencia(pessoa=pessoa, igreja=igreja, turma=turma_docente)
        if 'departamento' in desejados and not DepartamentoVinculo.objects.filter(
            membro=pessoa, departamento=departamento, data_fim__isnull=True,
        ).exists():
            DepartamentoVinculoService.adicionar(
                departamento=departamento, membro=pessoa, usuario=operador_equipes,
            )
        for tipo in sorted(desejados):
            grupo = GRUPOS_POR_CONTEXTO.get(tipo)
            if grupo:
                usuario.groups.add(Group.objects.get_or_create(name=grupo)[0])
    except MultipleObjectsReturned as exc:
        raise ValidationError('Há vínculos ambíguos; a preparação foi revertida.') from exc

    contextos = resolver_contextos_atuacao(usuario)
    faltantes = desejados - {ctx.tipo for ctx in contextos}
    if faltantes:
        raise ValidationError(f'Policy, assinatura ou vínculos não permitem: {sorted(faltantes)}')
    return contextos
