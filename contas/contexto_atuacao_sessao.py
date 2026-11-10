"""Ativação e leitura do contexto de atuação na sessão."""

from django.urls import NoReverseMatch, reverse

from .contexto_atuacao import obter_contexto_atuacao, resolver_contextos_atuacao


CONTEXTO_ATUACAO_SESSION_KEY = 'contexto_atuacao'
_TIPOS_LOCAIS = frozenset({'pastor-local', 'secretario-local', 'tesoureiro'})
_TIPOS_INTEGRADOS = _TIPOS_LOCAIS | {
    'admin-ministerio', 'secretaria-ministerial', 'tesouraria-ministerial', 'membro',
}


def _contexto_integrado(contexto):
    if contexto is None or contexto.tipo not in _TIPOS_INTEGRADOS:
        return False
    if contexto.tipo in _TIPOS_LOCAIS and (
        contexto.escopo_tipo != 'igreja' or not contexto.igreja_id
        or contexto.escopo_id != contexto.igreja_id
    ):
        return False
    try:
        reverse(contexto.destino)
    except NoReverseMatch:
        return False
    return True


def contextos_integrados(user):
    return tuple(ctx for ctx in resolver_contextos_atuacao(user) if _contexto_integrado(ctx))


def limpar_contexto_atuacao(request):
    request.session.pop(CONTEXTO_ATUACAO_SESSION_KEY, None)


def ativar_contexto_atuacao(request, chave):
    contexto = obter_contexto_atuacao(request.user, chave)
    if not _contexto_integrado(contexto):
        return None

    dados = {CONTEXTO_ATUACAO_SESSION_KEY: contexto.chave}
    if contexto.tipo in _TIPOS_LOCAIS:
        dados['igreja_ativa_id'] = contexto.igreja_id
    request.session.update(dados)
    return contexto


def obter_contexto_atuacao_ativo(request, *, contextos_revalidados=None):
    if CONTEXTO_ATUACAO_SESSION_KEY not in request.session:
        return None
    chave = request.session[CONTEXTO_ATUACAO_SESSION_KEY]
    if contextos_revalidados is None:
        contexto = obter_contexto_atuacao(request.user, chave)
    else:
        contexto = next((ctx for ctx in contextos_revalidados if ctx.chave == chave), None)
    if not _contexto_integrado(contexto) or (
        contexto.tipo in _TIPOS_LOCAIS
        and request.session.get('igreja_ativa_id') != contexto.igreja_id
    ):
        limpar_contexto_atuacao(request)
        return None
    return contexto
