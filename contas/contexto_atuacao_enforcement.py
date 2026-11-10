"""Restrição de entrada por atuação, aplicada após a autorização canônica."""

from enum import Enum, auto

from .contexto_atuacao_sessao import limpar_contexto_atuacao, obter_contexto_atuacao_ativo
from .page_permissions import user_can_access_page


class AcessoComContexto(Enum):
    PERMITIDO = auto()
    NEGADO_PELA_POLICY = auto()
    SEM_CONTEXTO = auto()
    CONTEXTO_INCOMPATIVEL = auto()


_SECRETARIA_LOCAL = frozenset({
    'dashboard_secretaria', 'secretaria_pessoas', 'secretaria_transferencias',
    'secretaria_cargos', 'secretaria_grupos_casa', 'secretaria_acompanhamentos',
    'secretaria_tags', 'secretaria_relatorios',
})
_PAGINAS_POR_TIPO = {
    'admin-ministerio': frozenset({'configuracoes_sistema'}),
    'secretaria-ministerial': frozenset({'lideranca_secretaria'}),
    'tesouraria-ministerial': frozenset({'lideranca_financeira'}),
    'pastor-local': _SECRETARIA_LOCAL,
    'secretario-local': _SECRETARIA_LOCAL,
    'tesoureiro': frozenset({'financeiro'}),
    'membro': frozenset(),
}
_PAGINAS_INTEGRADAS = frozenset().union(*_PAGINAS_POR_TIPO.values())


def avaliar_acesso_com_contexto(request, page_key):
    user = request.user
    if not user_can_access_page(user, page_key, request=request):
        return AcessoComContexto.NEGADO_PELA_POLICY
    if page_key not in _PAGINAS_INTEGRADAS or user.is_superuser or user.username.startswith('demo_'):
        return AcessoComContexto.PERMITIDO

    contexto = obter_contexto_atuacao_ativo(request)
    if contexto is None:
        return AcessoComContexto.SEM_CONTEXTO
    if contexto.igreja_id is not None and getattr(
        getattr(request, 'igreja_ativa', None), 'pk', None,
    ) != contexto.igreja_id:
        limpar_contexto_atuacao(request)
        return AcessoComContexto.CONTEXTO_INCOMPATIVEL
    if page_key not in _PAGINAS_POR_TIPO.get(contexto.tipo, ()):
        return AcessoComContexto.CONTEXTO_INCOMPATIVEL
    return AcessoComContexto.PERMITIDO
