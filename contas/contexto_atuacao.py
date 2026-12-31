"""Derivação de atuações selecionáveis, sem ativação nem concessão de acesso."""

from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.db.models import Q
from django.urls import reverse

from configuracao.models import DepartamentoVinculo, Ministerio
from configuracao.services_assinatura import (
    assinatura_esta_regular,
    obter_assinatura_ministerio,
    usuario_pode_usar_modulo,
)
from core.utils import get_igrejas_selecionaveis

from .constants import (
    ADMIN_MINISTERIO,
    EQUIPE_EVENTOS,
    GRUPOS_TODOS,
    LIDERANCA_FINANCEIRA,
    LIDERANCA_SECRETARIA,
    MEMBRO_COMUM,
    PASTOR_LOCAL,
    PROFESSOR_EBD,
    SECRETARIA_EBD,
    SUPERINTENDENTE_EBD,
    SECRETARIO_LOCAL,
    TESOUREIRO,
    _get_cached_group_names,
    user_has_permission_level_or_higher,
)
from .page_permissions import (
    _is_active_ebd_professor,
    igreja_e_unidade_principal_do_ministerio,
    user_can_access_page,
    usuario_acumula_admin_ministerio_e_secretario_local,
)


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
    argumentos_destino: tuple[tuple[str, int], ...] = ()

    @property
    def chave(self):
        return f'{self.tipo}:{self.escopo_tipo}:{self.escopo_id}'

    @property
    def destino_kwargs(self):
        return dict(self.argumentos_destino)

    @property
    def url_destino(self):
        return reverse(self.destino, kwargs=self.destino_kwargs)


# A ordem do catálogo define a prioridade. Igrejas e departamentos são
# ordenados pelo PK, independentemente dos rótulos.
_PAPEIS_LOCAIS = (
    (PASTOR_LOCAL, 'pastor-local', 'Pastor Local', 'dashboard_secretaria', 'secretaria:index'),
    (SECRETARIO_LOCAL, 'secretario-local', 'Secretário Local', 'dashboard_secretaria', 'secretaria:index'),
    (TESOUREIRO, 'tesoureiro', 'Tesoureiro', 'financeiro', 'financeiro:painel_financeiro'),
    (EQUIPE_EVENTOS, 'equipe-eventos', 'Equipe de Eventos', 'eventos', 'eventos:lista_eventos'),
)


_NOMES_DOCENTES_EBD = frozenset({'professor ebd', 'professor de escola dominical'})


def cargo_e_funcao_docente_ebd(cargo):
    """Reconhecimento fechado para atuação, sem inferir docência por substring.

    Nomes existentes nos cadastros/testes EBD e no script versionado de cargos;
    is_ebd e grupo_permissao, isoladamente, não classificam função docente.
    """
    return cargo.is_ebd and ' '.join(cargo.nome.split()).casefold() in _NOMES_DOCENTES_EBD


def _resolver_ministerio(user, perfil, pessoa, *, incluir_inativo=False):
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
        return perfil.ministerio if incluir_inativo or perfil.ministerio.ativo else None
    queryset = Ministerio.objects.filter(pk=ministerio_id)
    if not incluir_inativo:
        queryset = queryset.filter(ativo=True)
    return queryset.first()


def obter_ministerio_exclusivo(user):
    """Identifica a organização para orientação, inclusive aprovação pendente.

    Reutiliza as fontes canônicas e rejeita conflitos. Não resolve atuação nem
    concede acesso: o resolver operacional continua exigindo Ministério ativo.
    """
    if not getattr(user, 'is_authenticated', False) or user.is_superuser or user.pk is None:
        return None
    usuario = get_user_model()._default_manager.select_related(
        'perfil__ministerio', 'membro_secretaria__igreja',
    ).filter(pk=user.pk, is_active=True, is_superuser=False).first()
    if usuario is None:
        return None
    return _resolver_ministerio(
        usuario, getattr(usuario, 'perfil', None),
        getattr(usuario, 'membro_secretaria', None), incluir_inativo=True,
    )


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


def _contextos_locais(user, perfil, ministerio, papeis, *, pastoral_legado=False):
    papeis_locais = [regra for regra in _PAPEIS_LOCAIS if regra[0] in papeis]
    if not perfil or not papeis_locais:
        return

    igrejas = list(get_igrejas_selecionaveis(user, ministerio).filter(
        pk__in=perfil.igrejas_permitidas.values('pk'),
    ).order_by('pk'))
    acessos = {}
    pastorais = None
    if not pastoral_legado and PASTOR_LOCAL in papeis:
        from .services_pastoral_authority import decidir_autoridade_pastoral
        pastorais = decidir_autoridade_pastoral(user, igrejas)
    for papel, tipo, titulo, pagina, destino in papeis_locais:
        for igreja in igrejas:
            if tipo == 'pastor-local':
                if pastorais is not None and not pastorais[igreja.pk].allowed:
                    continue
                from .page_permissions import pode_acessar_secretaria_legado, usuario_pode_usar_modulo as pode_usar_secretaria
                # O fallback já revalidou precisamente esta capability e escopo
                # pela fonte oficial nesta mesma resolução, sem cache de sessão.
                permitido = pastorais is not None and pastorais[igreja.pk].source == 'LEGACY_PENDING'
                if not permitido:
                    permitido = pode_acessar_secretaria_legado(user, igreja=igreja) and pode_usar_secretaria(user, 'secretaria')
                if permitido:
                    yield ContextoAtuacao(
                        tipo=tipo, papel=papel, escopo_tipo='igreja', escopo_id=igreja.pk,
                        ministerio_id=ministerio.pk, igreja_id=igreja.pk,
                        titulo=titulo, subtitulo=igreja.nome_igreja, destino=destino,
                    )
                continue
            acesso = (pagina, igreja.pk)
            if acesso not in acessos:
                acessos[acesso] = user_can_access_page(user, pagina, igreja=igreja)
            if acessos[acesso]:
                if (
                    tipo == 'secretario-local'
                    and usuario_acumula_admin_ministerio_e_secretario_local(user)
                    and not igreja_e_unidade_principal_do_ministerio(igreja)
                ):
                    continue
                yield ContextoAtuacao(
                    tipo=tipo, papel=papel, escopo_tipo='igreja', escopo_id=igreja.pk,
                    ministerio_id=ministerio.pk, igreja_id=igreja.pk,
                    titulo=titulo, subtitulo=igreja.nome_igreja, destino=destino,
                )


def resolver_contextos_pastorais_legados(user):
    """Fonte pastoral pré-cutover, reutilizada pela auditoria e pelo fallback.

    O legado ainda não possui contrato multi-db: alias secundário falha fechado.
    """
    if (not getattr(user, 'is_authenticated', False) or user.is_superuser
            or not user.pk or user._state.db != 'default'):
        return ()
    user = get_user_model().objects.select_related('perfil__ministerio', 'membro_secretaria__igreja').filter(
        pk=user.pk, is_active=True, is_superuser=False,
    ).first()
    if user is None or not user_has_permission_level_or_higher(user, MEMBRO_COMUM):
        return ()
    perfil = getattr(user, 'perfil', None)
    ministerio = _resolver_ministerio(user, perfil, getattr(user, 'membro_secretaria', None))
    if ministerio is None or PASTOR_LOCAL not in _papeis_candidatos(user):
        return ()
    return tuple(_contextos_locais(user, perfil, ministerio, {PASTOR_LOCAL}, pastoral_legado=True))


def _contextos_departamentais(user, pessoa, ministerio):
    if not pessoa or pessoa.usuario_id != user.pk:
        return
    vinculos = DepartamentoVinculo.objects.filter(
        membro=pessoa, data_fim__isnull=True, departamento__igreja__ministerio=ministerio,
        departamento__igreja_id=pessoa.igreja_id, departamento__ativo=True,
    ).filter(
        Q(departamento__departamento_ministerial__isnull=True)
        | Q(departamento__departamento_ministerial__ministerio=ministerio,
            departamento__departamento_ministerial__ativo=True),
    ).select_related('departamento__igreja').order_by('departamento_id')
    for vinculo in vinculos:
        departamento = vinculo.departamento
        yield ContextoAtuacao(
            tipo='departamento', papel='Departamento',
            escopo_tipo='departamento', escopo_id=departamento.pk,
            ministerio_id=ministerio.pk, igreja_id=departamento.igreja_id,
            departamento_id=departamento.pk, titulo=f'Departamento — {departamento.nome_exibicao}',
            subtitulo=departamento.igreja.nome_igreja, destino='configuracao:hub_departamento',
            argumentos_destino=(('departamento_id', departamento.pk),),
        )


def _contextos_ebd(user, perfil, ministerio, papeis):
    """Papéis locais reais; Group docente isolado nunca produz uma atuação."""
    if not perfil or perfil.user_id != user.pk:
        return
    igrejas = get_igrejas_selecionaveis(user, ministerio).filter(
        pk__in=perfil.igrejas_permitidas.values('pk'),
    ).order_by('pk')
    for papel, tipo, titulo in (
        (SUPERINTENDENTE_EBD, 'superintendente-ebd', 'Superintendente EBD'),
        (SECRETARIA_EBD, 'secretaria-ebd', 'Secretaria EBD'),
    ):
        if papel in papeis:
            for igreja in igrejas:
                if user_can_access_page(user, 'escola_biblica', igreja=igreja):
                    yield ContextoAtuacao(
                        tipo=tipo, papel=papel, escopo_tipo='igreja', escopo_id=igreja.pk,
                        ministerio_id=ministerio.pk, igreja_id=igreja.pk,
                        titulo=titulo, subtitulo=igreja.nome_igreja,
                        destino='escola_biblica:dashboard',
                    )
    if PROFESSOR_EBD not in papeis:
        return
    pessoa = getattr(user, 'membro_secretaria', None)
    if pessoa is None or not any(
        cargo_e_funcao_docente_ebd(vinculo.cargo)
        for vinculo in pessoa.membrocargo_set.filter(data_fim__isnull=True).select_related('cargo')
    ):
        return
    from escola_biblica.models import Turma
    from escola_biblica.services_escopo import filtrar_turmas_por_igrejas

    turmas = filtrar_turmas_por_igrejas(Turma.objects.filter(membros=pessoa), igrejas)
    # A identidade é a mesma da S1. Não há fallback por Group ou primeiro membro.
    for igreja in igrejas:
        if (
            filtrar_turmas_por_igrejas(turmas, [igreja.pk]).exists()
            and user_can_access_page(user, 'escola_biblica_professor', igreja=igreja)
        ):
            yield ContextoAtuacao(
                tipo='professor-ebd', papel=PROFESSOR_EBD,
                escopo_tipo='igreja', escopo_id=igreja.pk, ministerio_id=ministerio.pk,
                igreja_id=igreja.pk, titulo='Professor EBD', subtitulo=igreja.nome_igreja,
                destino='escola_biblica:turma_list',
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

    # Regional e demais equipes permanecem fora da integração.
    contextos.extend(_contextos_locais(user, perfil, ministerio, papeis))
    contextos.extend(_contextos_ebd(user, perfil, ministerio, papeis))
    contextos.extend(_contextos_departamentais(user, pessoa, ministerio))
    if MEMBRO_COMUM in papeis:
        contextos.append(_contexto_ministerial(
            ministerio, 'membro', MEMBRO_COMUM, 'Meu Portal', 'secretaria:portal_membro',
        ))
    return tuple({contexto.chave: contexto for contexto in contextos}.values())


def obter_contexto_atuacao(user, chave):
    """Procura uma chave apenas entre as atuações rederivadas no servidor."""
    return next((ctx for ctx in resolver_contextos_atuacao(user) if ctx.chave == chave), None)
