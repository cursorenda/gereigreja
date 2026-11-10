"""Derivação de atuações selecionáveis, sem ativação nem concessão de acesso."""

from dataclasses import dataclass

from django.contrib.auth import get_user_model

from configuracao.models import DepartamentoVinculo, Ministerio
from configuracao.services_assinatura import (
    assinatura_esta_regular,
    obter_assinatura_ministerio,
    usuario_pode_usar_modulo,
)
from core.utils import get_igrejas_selecionaveis

from .constants import (
    ADMIN_MINISTERIO,
    GRUPOS_TODOS,
    LIDERANCA_FINANCEIRA,
    LIDERANCA_SECRETARIA,
    MEMBRO_COMUM,
    PASTOR_LOCAL,
    PROFESSOR_EBD,
    SECRETARIO_LOCAL,
    TESOUREIRO,
    _get_cached_group_names,
    user_has_permission_level_or_higher,
)
from .page_permissions import _is_active_ebd_professor, user_can_access_page


@dataclass(frozen=True)
class ContextoAtuacao:
    tipo: str
    papel: str
    escopo_tipo: str
    escopo_id: int
    ministerio_id: int
    titulo: str
    destino: str
    igreja_id: int | None = None
    departamento_id: int | None = None
    subtitulo: str | None = None

    @property
    def chave(self):
        return f'{self.tipo}:{self.escopo_tipo}:{self.escopo_id}'


# A ordem do catálogo define a prioridade. Igrejas e departamentos são
# ordenados pelo PK, independentemente dos rótulos.
_PAPEIS_LOCAIS = (
    (PASTOR_LOCAL, 'pastor-local', 'Pastor Local', 'dashboard_secretaria', 'secretaria:index'),
    (SECRETARIO_LOCAL, 'secretario-local', 'Secretário Local', 'dashboard_secretaria', 'secretaria:index'),
    (TESOUREIRO, 'tesoureiro', 'Tesoureiro', 'financeiro', 'financeiro:painel_financeiro'),
)


def _resolver_ministerio(user, perfil, pessoa):
    ministerios = set(Ministerio.objects.filter(
        administrador_principal_id=user.pk,
    ).values_list('pk', flat=True)[:2])
    if perfil and perfil.ministerio_id:
        ministerios.add(perfil.ministerio_id)
    if pessoa and pessoa.igreja_id:
        ministerios.add(pessoa.igreja.ministerio_id)
    if len(ministerios) != 1:
        return None
    ministerio_id = ministerios.pop()
    if perfil and perfil.ministerio_id == ministerio_id:
        return perfil.ministerio if perfil.ministerio.ativo else None
    return Ministerio.objects.filter(pk=ministerio_id, ativo=True).first()


def _papeis_candidatos(user):
    papeis = _get_cached_group_names(user).intersection(GRUPOS_TODOS)
    if PROFESSOR_EBD not in papeis and _is_active_ebd_professor(user):
        papeis.add(PROFESSOR_EBD)
    return papeis


def _contexto_ministerial(ministerio, tipo, papel, titulo, destino):
    return ContextoAtuacao(
        tipo=tipo, papel=papel, escopo_tipo='ministerio', escopo_id=ministerio.pk,
        ministerio_id=ministerio.pk, titulo=titulo, destino=destino,
        subtitulo=ministerio.nome_fantasia,
    )


def _contextos_locais(user, perfil, ministerio, papeis):
    papeis_locais = [regra for regra in _PAPEIS_LOCAIS if regra[0] in papeis]
    if not perfil or not papeis_locais:
        return

    igrejas = list(get_igrejas_selecionaveis(user, ministerio).filter(
        pk__in=perfil.igrejas_permitidas.values('pk'),
    ).order_by('pk'))
    acessos = {}
    for papel, tipo, titulo, pagina, destino in papeis_locais:
        for igreja in igrejas:
            acesso = (pagina, igreja.pk)
            if acesso not in acessos:
                acessos[acesso] = user_can_access_page(user, pagina, igreja=igreja)
            if acessos[acesso]:
                yield ContextoAtuacao(
                    tipo=tipo, papel=papel, escopo_tipo='igreja', escopo_id=igreja.pk,
                    ministerio_id=ministerio.pk, igreja_id=igreja.pk,
                    titulo=titulo, subtitulo=igreja.nome_igreja, destino=destino,
                )


def _contextos_departamentais(user, pessoa, ministerio):
    if not pessoa:
        return
    vinculos = DepartamentoVinculo.objects.filter(
        membro=pessoa, data_fim__isnull=True, departamento__igreja__ministerio=ministerio,
    ).select_related('departamento__igreja').order_by('departamento_id')
    for vinculo in vinculos:
        departamento = vinculo.departamento
        yield ContextoAtuacao(
            tipo='departamento', papel='Departamento',
            escopo_tipo='departamento', escopo_id=departamento.pk,
            ministerio_id=ministerio.pk, igreja_id=departamento.igreja_id,
            departamento_id=departamento.pk, titulo=departamento.nome_exibicao,
            subtitulo=departamento.igreja.nome_igreja, destino='configuracao:hub_departamento',
        )


def resolver_contextos_atuacao(user):
    """Retorna atuações elegíveis em ordem de catálogo, deduplicadas por chave."""
    if not getattr(user, 'is_authenticated', False) or user.is_superuser or user.pk is None:
        return ()

    # Uma instância nova evita reutilizar caches de grupos e relações entre resoluções.
    user = get_user_model()._default_manager.select_related(
        'perfil__ministerio', 'membro_secretaria__igreja',
    ).filter(pk=user.pk, is_active=True, is_superuser=False).first()
    if user is None:
        return ()
    perfil = getattr(user, 'perfil', None)
    pessoa = getattr(user, 'membro_secretaria', None)
    ministerio = _resolver_ministerio(user, perfil, pessoa)
    if ministerio is None:
        return ()

    # Mesmo guard global usado pelas rotas atuais. Cargo docente ou vínculo
    # departamental isolado não satisfaz necessariamente esse guard.
    if not user_has_permission_level_or_higher(user, MEMBRO_COMUM):
        return ()

    papeis = _papeis_candidatos(user)
    contextos = []
    admin = ADMIN_MINISTERIO in papeis or ministerio.administrador_principal_id == user.pk
    assinatura_regular = False
    if admin or LIDERANCA_FINANCEIRA in papeis:
        assinatura = obter_assinatura_ministerio(ministerio)
        assinatura_regular = assinatura_esta_regular(assinatura, ministerio)
    if admin and assinatura_regular:
        contextos.append(_contexto_ministerial(
            ministerio, 'admin-ministerio', ADMIN_MINISTERIO,
            'Administrador do Ministério', 'configuracao:centro_ministerial',
        ))
    if LIDERANCA_SECRETARIA in papeis and user_can_access_page(user, 'lideranca_secretaria'):
        contextos.append(_contexto_ministerial(
            ministerio, 'secretaria-ministerial', LIDERANCA_SECRETARIA,
            'Secretaria Ministerial', 'secretaria:painel_lideranca_secretaria',
        ))
    if (
        LIDERANCA_FINANCEIRA in papeis
        and assinatura_regular
        and usuario_pode_usar_modulo(user, 'financeiro')
        and user_can_access_page(user, 'lideranca_financeira')
    ):
        contextos.append(_contexto_ministerial(
            ministerio, 'tesouraria-ministerial', LIDERANCA_FINANCEIRA,
            'Tesouraria Ministerial', 'financeiro:painel_lideranca_financeiro',
        ))

    # Regional, EBD e equipes ainda não têm um destino com escopo comprovado.
    contextos.extend(_contextos_locais(user, perfil, ministerio, papeis))
    contextos.extend(_contextos_departamentais(user, pessoa, ministerio))
    if MEMBRO_COMUM in papeis:
        contextos.append(_contexto_ministerial(
            ministerio, 'membro', MEMBRO_COMUM, 'Meu Portal', 'secretaria:portal_membro',
        ))
    return tuple({contexto.chave: contexto for contexto in contextos}.values())


def obter_contexto_atuacao(user, chave):
    """Procura uma chave apenas entre as atuações rederivadas no servidor."""
    return next((ctx for ctx in resolver_contextos_atuacao(user) if ctx.chave == chave), None)
