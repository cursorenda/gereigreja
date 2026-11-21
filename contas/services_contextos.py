"""Preparação explícita de vínculos de showcase; não concede acesso por contexto."""

from django.contrib.auth import get_user_model
from django.conf import settings
from django.contrib.auth.models import Group
from django.core.exceptions import MultipleObjectsReturned, ValidationError
from django.db import connection, transaction
from django.utils import timezone

from configuracao.models import DepartamentoVinculo, Igreja, Ministerio, PerfilUsuario
from configuracao.services_departamentos import DepartamentoVinculoService
from escola_biblica.models import AnoLetivo, Classe, Turma
from escola_biblica.services_escopo import resolver_igreja_turma
from secretaria.models import Cargo, MembroCargo, OrigemPessoaUsuarioVinculo, Pessoa, PessoaUsuarioVinculo, StatusPessoa, TipoPessoa
from secretaria.services_pessoa_usuario import associar_usuario_a_pessoa
from secretaria.models import ResponsabilidadePastoral, ReconciliacaoPastoralIdentidade, ReconciliacaoPastoralIgreja
from secretaria.services_responsabilidade_pastoral import designar_responsavel_pastoral
from secretaria.services_reconciliacao_pastoral import (
    reconciliacao_identidade_atualmente_valida, reconciliacao_igreja_atualmente_valida,
    registrar_reconciliacao_identidade, registrar_reconciliacao_igreja,
)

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


@transaction.atomic
def preparar_responsabilidade_pastoral_sintetica(*, pessoa, igreja, operador, motivo):
    """Converge uma fixture explícita sem substituir decisões pastorais existentes."""
    igreja = Igreja.objects.select_for_update().get(pk=igreja.pk)
    pessoa = Pessoa.objects.select_for_update().select_related('igreja').get(pk=pessoa.pk)
    if pessoa.igreja_id != igreja.pk:
        raise ValidationError('A Pessoa sintética deve pertencer à igreja preparada.')
    atual = ResponsabilidadePastoral.objects.filter(igreja=igreja, data_fim__isnull=True).first()
    if atual is not None:
        if atual.pessoa_id != pessoa.pk:
            raise ValidationError('A igreja já possui outro responsável; a fixture não pode substituí-lo.')
        return atual
    return designar_responsavel_pastoral(
        pessoa=pessoa, igreja=igreja, usuario=operador, motivo=motivo,
    )


@transaction.atomic
def preparar_pastorado_sintetico(*, pessoa, igreja, operador, dataset):
    """Conclui somente o dataset fictício explicitamente gerenciado; nunca repara revisão."""
    if any(obj._state.adding or obj._state.db != 'default' for obj in (pessoa, igreja, operador)):
        raise ValidationError('Provisionamento sintético exige objetos persistidos no banco padrão.')
    igreja = Igreja.objects.select_for_update().get(pk=igreja.pk)
    pessoa = Pessoa.objects.select_for_update().get(pk=pessoa.pk)
    operador = get_user_model().objects.get(pk=operador.pk)
    if not pessoa.usuario_id or not operador.is_active:
        raise ValidationError('Identidade sintética ou operador inativo/inexistente.')
    if dataset == 'demo':
        valido = (igreja.ministerio.is_demo and igreja.ministerio.ativo
                  and igreja.ministerio.nome_fantasia == 'DEMONSTRAÇÃO'
                  and pessoa.usuario.username == 'acesso_demonstracao'
                  and operador.username == 'gereigreja_demo_owner')
    elif dataset == 'local-seed':
        from secretaria.management.commands.popular_ambiente_local import (
            MINISTERIO_NOME, CONGREGACAO_NOME, validar_ambiente_local,
        )
        validar_ambiente_local(permitir_settings_test=True)
        valido = (not igreja.ministerio.is_demo and igreja.ministerio.ativo
                  and igreja.ministerio.nome_fantasia == MINISTERIO_NOME
                  and igreja.nome_igreja == CONGREGACAO_NOME
                  and pessoa.usuario.username == 'pastor_local_teste'
                  and operador.username == 'admin_ministerio_local')
    else:
        valido = dataset == 'test-fixture' and settings.SETTINGS_MODULE.startswith('core.settings_test')
    if not valido or igreja.ministerio.administrador_principal_id != operador.pk:
        raise ValidationError('Dataset ou operador pastoral sintético incompatível.')
    link = PessoaUsuarioVinculo.objects.get(pessoa=pessoa, fim__isnull=True)
    if link.usuario_id is None or link.usuario_id != pessoa.usuario_id or pessoa.igreja_id != igreja.pk:
        raise ValidationError('A geração sintética não corresponde à identidade local.')
    identidades = list(ReconciliacaoPastoralIdentidade.objects.filter(pessoa=pessoa))
    igrejas = list(ReconciliacaoPastoralIgreja.objects.filter(igreja=igreja))
    for historico, valido_atual in (
        (identidades, reconciliacao_identidade_atualmente_valida),
        (igrejas, reconciliacao_igreja_atualmente_valida),
    ):
        atuais = [r for r in historico if r.substituida_em is None]
        if historico and (len(atuais) != 1 or not valido_atual(atuais[0])):
            raise ValidationError('Revisão sintética divergente; exige decisão explícita separada.')
    if identidades and next(r for r in identidades if r.substituida_em is None).vinculo_usuario_confirmado_id != link.pk:
        raise ValidationError('A geração Pessoa/User sintética foi alterada.')
    responsabilidade = preparar_responsabilidade_pastoral_sintetica(
        pessoa=pessoa, igreja=igreja, operador=operador,
        motivo=f'Responsabilidade sintética reproduzível do dataset {dataset}.',
    )
    if igrejas and next(r for r in igrejas if r.substituida_em is None).responsabilidade_pastoral_confirmada_id != responsabilidade.pk:
        raise ValidationError('A Igreja confirma outra geração pastoral.')
    motivo = f'Reconciliação sintética reproduzível do dataset {dataset}; builder=canonical-context; classification=EXPLICIT_RECONCILED.'
    evidencias = {'person_user_link_ids': [link.pk], 'responsibility_ids': [responsabilidade.pk],
                  'canonical_reviewed_church_ids': [igreja.pk]}
    if not identidades:
        registrar_reconciliacao_identidade(pessoa=pessoa, estado='RECONCILED', revisado_por=operador,
            motivo=motivo, vinculo_usuario_confirmado=link, evidencias=evidencias)
    if not igrejas:
        registrar_reconciliacao_igreja(igreja=igreja, estado='RECONCILED', revisado_por=operador,
            motivo=motivo, responsabilidade_pastoral_confirmada=responsabilidade, evidencias=evidencias)
    return responsabilidade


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
def preparar_vinculos_contextos(*, usuario, igreja, tipos, operador,
                               origem=OrigemPessoaUsuarioVinculo.BUILDER, pessoa=None,
                               departamento=None, operador_equipes=None, turma_docente=None,
                               dataset_pastoral=None):
    """Prepara somente fontes dos tipos pedidos e retorna o resolver real.

    Uso administrativo explícito em identidades fictícias dedicadas, nunca por
    view/API. O chamador fornece tenant/igreja elegíveis e o operador canônico de
    equipes, além do operador explícito da associação. Pessoa opcional é uma
    referência explícita por PK, nunca identificada por nome ou e-mail.
    Não modifica planos, assinatura, guards ou credenciais.
    Vínculos/papéis existentes são preservados; subconjuntos podem coexistir com
    atuações anteriores. Prérequisito global de acesso continua sendo canônico.
    """
    desejados = frozenset(tipos)
    if not desejados or desejados - _TIPOS_INTEGRADOS:
        raise ValidationError('Informe tipos canônicos de contexto, sem tipos artificiais.')
    motivos = {
        OrigemPessoaUsuarioVinculo.BUILDER: 'Preparação controlada de vínculos de contexto',
        OrigemPessoaUsuarioVinculo.DEMO: 'Preparação controlada do contexto Demo',
        OrigemPessoaUsuarioVinculo.QA: 'Preparação controlada do contexto QA',
        OrigemPessoaUsuarioVinculo.LOCAL_SEED: 'Preparação controlada do ambiente local',
    }
    if origem not in motivos:
        raise ValidationError('Origem incompatível com a preparação controlada de contexto.')
    if not getattr(usuario, 'pk', None):
        raise ValidationError('Informe a identidade persistida explicitamente.')
    if not getattr(operador, 'pk', None):
        raise ValidationError('Informe o operador explícito da preparação.')
    ids = sorted({usuario.pk, operador.pk})
    # O builder não altera chaves de User: preservar serialização sem bloquear
    # o KEY SHARE das FKs de operações pastorais que já bloquearam Igreja.
    usuarios = {u.pk: u for u in get_user_model().objects.select_for_update(
        no_key=connection.features.has_select_for_no_key_update,
    ).filter(pk__in=ids).order_by('pk')}
    if len(usuarios) != len(ids) or not usuarios[operador.pk].is_active:
        raise ValidationError('O operador deve existir e estar ativo.')
    usuario, operador = usuarios[usuario.pk], usuarios[operador.pk]
    # A operação inteira precisa de rollback. Bloquear a Igreja antes da Pessoa
    # evita inverter a ordem pastoral ao entrar depois no serviço de equipes.
    igreja = Igreja.objects.select_for_update().get(pk=igreja.pk)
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
        if desejados & _CONTEXTOS_COM_PESSOA or dataset_pastoral is not None:
            if pessoa is not None:
                pessoa = Pessoa.objects.select_for_update().get(pk=pessoa.pk)
                if pessoa.igreja_id != igreja.pk or pessoa.usuario_id not in (None, usuario.pk):
                    raise ValidationError('A Pessoa explícita pertence a outra igreja ou identidade.')
            else:
                try:
                    pessoa = Pessoa.objects.select_for_update().get(usuario=usuario)
                except Pessoa.DoesNotExist:
                    tipo, _ = TipoPessoa.objects.get_or_create(nome='Membro')
                    status, _ = StatusPessoa.objects.get_or_create(nome='Ativo')
                    pessoa = Pessoa.objects.create(
                        igreja=igreja, nome=usuario.get_full_name() or usuario.get_username(),
                        tipo_pessoa=tipo, status_pessoa=status,
                    )
            if pessoa.usuario_id is not None and not PessoaUsuarioVinculo.objects.filter(pessoa=pessoa).exists():
                raise ValidationError('Associação legada sem histórico: baseline controlado necessário, em operação separada.')
            atual = PessoaUsuarioVinculo.objects.filter(pessoa=pessoa, fim__isnull=True).first()
            if atual is not None and atual.usuario_id != pessoa.usuario_id:
                raise ValidationError('Projeção e vínculo corrente divergem; preparação abortada sem reparo.')
            vinculo = associar_usuario_a_pessoa(
                pessoa, usuario, operador, motivos[origem],
                vinculo_esperado=atual.pk if atual else None, origem=origem,
            )
            pessoa = vinculo.pessoa
        if dataset_pastoral is not None:
            if 'pastor-local' not in desejados:
                raise ValidationError('Dataset pastoral exige solicitação explícita do contexto pastoral.')
            preparar_pastorado_sintetico(pessoa=pessoa, igreja=igreja, operador=operador,
                                        dataset=dataset_pastoral)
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
