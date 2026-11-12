"""Restrição de entrada por atuação, aplicada após a autorização canônica."""

from enum import Enum, auto
from functools import wraps

from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import redirect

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
    'secretaria_tags', 'secretaria_relatorios', 'recepcao_visitantes',
})
_PAGINAS_OPERACIONAIS = frozenset({
    'agenda', 'eventos', 'comunicacao', 'comunicacao_massa',
})
_PAGINAS_POR_TIPO = {
    'admin-ministerio': frozenset({
        'configuracoes_sistema', 'centro_ministerial', 'dashboard_secretaria',
        'secretaria_transferencias', 'secretaria_pessoas',
        'secretaria_acompanhamentos', 'secretaria_grupos_casa', 'recepcao_visitantes',
    }) | _PAGINAS_OPERACIONAIS,
    'secretaria-ministerial': frozenset({
        'lideranca_secretaria', 'centro_ministerial', 'secretaria_pessoas',
        'secretaria_acompanhamentos', 'secretaria_grupos_casa', 'recepcao_visitantes',
    }) | _PAGINAS_OPERACIONAIS,
    'tesouraria-ministerial': frozenset({'lideranca_financeira'}),
    'pastor-local': _SECRETARIA_LOCAL | _PAGINAS_OPERACIONAIS,
    'secretario-local': _SECRETARIA_LOCAL | _PAGINAS_OPERACIONAIS,
    'tesoureiro': frozenset({'financeiro'}),
    'membro': frozenset({'portal_membro'}),
    'departamento': frozenset(),  # Hub pessoal possui guard próprio; nenhum módulo operacional.
    'superintendente-ebd': frozenset({'escola_biblica', 'escola_biblica_professor'}),
    'secretaria-ebd': frozenset({'escola_biblica', 'escola_biblica_professor'}),
    'professor-ebd': frozenset({'escola_biblica_professor'}),
    'equipe-eventos': frozenset({'eventos'}),
}
_PAGINAS_INTEGRADAS = frozenset().union(*_PAGINAS_POR_TIPO.values())


def restringir_acesso_com_contexto(request, page_key):
    """Aplica somente a restrição da atuação, após autorização canônica."""
    user = request.user
    if page_key not in _PAGINAS_INTEGRADAS or user.is_superuser or user.username.startswith('demo_'):
        return AcessoComContexto.PERMITIDO

    contexto = obter_contexto_atuacao_ativo(request)
    if contexto is None:
        return AcessoComContexto.SEM_CONTEXTO
    if contexto.escopo_tipo == 'igreja' and contexto.igreja_id is not None and getattr(
        getattr(request, 'igreja_ativa', None), 'pk', None,
    ) != contexto.igreja_id:
        limpar_contexto_atuacao(request)
        return AcessoComContexto.CONTEXTO_INCOMPATIVEL
    if page_key not in _PAGINAS_POR_TIPO.get(contexto.tipo, ()):
        return AcessoComContexto.CONTEXTO_INCOMPATIVEL
    return AcessoComContexto.PERMITIDO


def avaliar_acesso_com_contexto(request, page_key):
    user = request.user
    if not user_can_access_page(user, page_key, request=request):
        return AcessoComContexto.NEGADO_PELA_POLICY
    return restringir_acesso_com_contexto(request, page_key)


ADMIN_MINISTERIAL = frozenset({'admin-ministerio'})
ADMIN_SECRETARIA_MINISTERIAL = ADMIN_MINISTERIAL | {'secretaria-ministerial'}


def resposta_contexto_ministerial(request, tipos=ADMIN_MINISTERIAL, *, navegacional=True):
    """Restringe uma rota cuja autorização canônica já foi avaliada.

    Não consulta papéis para conceder acesso. O resolver memoizado revalida a
    atuação da sessão; o escopo do objeto continua sendo responsabilidade da view.
    """
    user = request.user
    if user.is_superuser or user.username.startswith('demo_'):
        return None
    contexto = obter_contexto_atuacao_ativo(request)
    if contexto is not None and contexto.tipo in tipos:
        perfil = getattr(user, 'perfil', None)
        if contexto.ministerio_id == getattr(perfil, 'ministerio_id', None):
            return None
    if not navegacional:
        return JsonResponse({'error': 'Atuação ministerial compatível obrigatória.'}, status=403)
    if contexto is None and request.method in ('GET', 'HEAD'):
        return redirect('contas:contexto_atuacao')
    raise PermissionDenied('A atuação ativa não permite esta administração ministerial.')


def contexto_ministerial_required(tipos=ADMIN_MINISTERIAL, *, navegacional=True):
    """Deve ficar dentro dos decorators de autorização canônica existentes."""
    def decorator(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            resposta = resposta_contexto_ministerial(request, tipos, navegacional=navegacional)
            if resposta is not None:
                return resposta
            return view(request, *args, **kwargs)
        return wrapped
    return decorator


def contexto_ebd_required(*, superintendencia=False):
    """Restrição adicional para rotas protegidas por guards canônicos de EBD."""
    def decorator(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            decisao = restringir_acesso_com_contexto(request, 'escola_biblica')
            if decisao is AcessoComContexto.SEM_CONTEXTO and request.method in ('GET', 'HEAD'):
                return redirect('contas:contexto_atuacao')
            if decisao is not AcessoComContexto.PERMITIDO:
                raise PermissionDenied('Atuação EBD compatível obrigatória.')
            if superintendencia and not (
                request.user.is_superuser or request.user.username.startswith('demo_')
            ):
                contexto = obter_contexto_atuacao_ativo(request)
                if contexto.tipo != 'superintendente-ebd':
                    raise PermissionDenied('Esta operação exige atuação de Superintendente EBD.')
            return view(request, *args, **kwargs)
        return wrapped
    return decorator
