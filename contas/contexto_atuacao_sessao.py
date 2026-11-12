"""Ativação e leitura do contexto de atuação na sessão."""

from django.urls import NoReverseMatch

from .contexto_atuacao import obter_contexto_atuacao, resolver_contextos_atuacao


CONTEXTO_ATUACAO_SESSION_KEY = 'contexto_atuacao'
CONTEXTO_MEMBRO_PESSOA_SESSION_KEY = 'contexto_membro_pessoa'
TIPOS_EBD_LOCAIS = frozenset({'superintendente-ebd', 'secretaria-ebd', 'professor-ebd'})
_TIPOS_LOCAIS = frozenset({'pastor-local', 'secretario-local', 'tesoureiro', 'equipe-eventos'}) | TIPOS_EBD_LOCAIS
_TIPOS_INTEGRADOS = _TIPOS_LOCAIS | {
    'admin-ministerio', 'secretaria-ministerial', 'tesouraria-ministerial', 'membro', 'departamento',
}


def _contexto_integrado(contexto):
    if contexto is None or contexto.tipo not in _TIPOS_INTEGRADOS:
        return False
    if contexto.tipo in _TIPOS_LOCAIS and (
        contexto.escopo_tipo != 'igreja' or not contexto.igreja_id
        or contexto.escopo_id != contexto.igreja_id
    ):
        return False
    if contexto.tipo == 'departamento' and (
        contexto.escopo_tipo != 'departamento' or not contexto.departamento_id
        or contexto.escopo_id != contexto.departamento_id
    ):
        return False
    try:
        return bool(contexto.url_destino)
    except NoReverseMatch:
        return False


def contextos_integrados(user):
    return tuple(ctx for ctx in resolver_contextos_atuacao(user) if _contexto_integrado(ctx))


def contextos_integrados_da_requisicao(request):
    if not hasattr(request, '_contextos_atuacao_disponiveis'):
        request._contextos_atuacao_disponiveis = contextos_integrados(request.user)
    return request._contextos_atuacao_disponiveis


def _invalidar_memo(request):
    if hasattr(request, '_contexto_atuacao_ativo'):
        del request._contexto_atuacao_ativo


def limpar_contexto_atuacao(request):
    request.session.pop(CONTEXTO_ATUACAO_SESSION_KEY, None)
    _invalidar_memo(request)


def ativar_contexto_atuacao(request, chave):
    contexto = obter_contexto_atuacao(request.user, chave)
    if not _contexto_integrado(contexto):
        return None

    dados = {CONTEXTO_ATUACAO_SESSION_KEY: contexto.chave}
    if contexto.tipo in _TIPOS_LOCAIS:
        dados['igreja_ativa_id'] = contexto.igreja_id
    request.session.update(dados)
    if contexto.tipo == 'membro':
        from secretaria.models import Pessoa

        pessoa_id = Pessoa.objects.filter(
            usuario_id=request.user.pk,
            igreja__ministerio_id=contexto.ministerio_id,
        ).values_list('pk', flat=True).first()
        if pessoa_id is not None:
            request.session[CONTEXTO_MEMBRO_PESSOA_SESSION_KEY] = {
                'source': 'linked',
                'pessoa_id': pessoa_id,
            }
    _invalidar_memo(request)
    return contexto


def obter_contexto_atuacao_ativo(request):
    if hasattr(request, '_contexto_atuacao_ativo'):
        return request._contexto_atuacao_ativo

    contexto = None
    if CONTEXTO_ATUACAO_SESSION_KEY in request.session:
        chave = request.session[CONTEXTO_ATUACAO_SESSION_KEY]
        contextos = contextos_integrados_da_requisicao(request)
        contexto = next((ctx for ctx in contextos if ctx.chave == chave), None)
        if contexto is None or (
            contexto.tipo in _TIPOS_LOCAIS
            and request.session.get('igreja_ativa_id') != contexto.igreja_id
        ):
            limpar_contexto_atuacao(request)
            contexto = None
    request._contexto_atuacao_ativo = contexto
    return contexto


def invalidar_contexto_ao_trocar_igreja(request, igreja_id):
    contexto = obter_contexto_atuacao_ativo(request)
    if contexto is None or contexto.tipo not in _TIPOS_LOCAIS or contexto.igreja_id == igreja_id:
        return False
    limpar_contexto_atuacao(request)
    return True
