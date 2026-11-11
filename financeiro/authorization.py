"""Políticas de escopo local para operações financeiras."""

from configuracao.models import Igreja


FORMAL_PAYABLE_DECISION_PERMISSION = 'financeiro.approve_contapagar'


def _get_explicit_finance_scope(user, ministerio):
    """Retorna somente igrejas explicitamente autorizadas no perfil do usuário."""
    if not getattr(user, 'is_authenticated', False) or not getattr(ministerio, 'pk', None):
        return Igreja.objects.none()

    perfil = getattr(user, 'perfil', None)
    if not perfil or perfil.ministerio_id != ministerio.pk:
        return Igreja.objects.none()

    return perfil.igrejas_permitidas.filter(ministerio_id=ministerio.pk)


def get_finance_read_scope(user, ministerio):
    """Retorna o escopo local explícito de leitura financeira do usuário."""
    return _get_explicit_finance_scope(user, ministerio)


def get_finance_write_scope(user, ministerio):
    """Retorna o escopo local explícito de escrita financeira do usuário."""
    return _get_explicit_finance_scope(user, ministerio)


def can_approve_payable(user):
    """Retorna se o usuário possui a capability formal de decisão de contas a pagar."""
    return bool(
        user
        and getattr(user, 'is_authenticated', False)
        and user.has_perm(FORMAL_PAYABLE_DECISION_PERMISSION)
    )


def get_finance_approval_scope(user, ministerio):
    """Retorna o escopo local explícito para decisões formais de contas a pagar."""
    return _get_explicit_finance_scope(user, ministerio)


def get_effective_finance_scope(request, ministerio=None, *, write=False):
    """Intersect canonical financial scope with the active acting context."""
    cache_key = f'_finance_effective_scope_{"write" if write else "read"}'
    if hasattr(request, cache_key):
        return getattr(request, cache_key)

    user = request.user
    if ministerio is None:
        perfil = getattr(user, 'perfil', None)
        ministerio = getattr(perfil, 'ministerio', None)

    if ministerio is None:
        scope = Igreja.objects.none()
    else:
        scope_factory = get_finance_write_scope if write else get_finance_read_scope
        canonical_scope = scope_factory(user, ministerio)
        from contas.contexto_atuacao_sessao import obter_contexto_atuacao_ativo

        contexto = obter_contexto_atuacao_ativo(request)

        if contexto is None:
            scope = canonical_scope
        elif contexto.ministerio_id != ministerio.pk:
            scope = Igreja.objects.none()
        elif contexto.tipo == 'tesoureiro':
            igreja_ativa_id = getattr(getattr(request, 'igreja_ativa', None), 'pk', None)
            if igreja_ativa_id != contexto.igreja_id:
                scope = Igreja.objects.none()
            else:
                scope = canonical_scope.filter(pk=contexto.igreja_id)
        elif contexto.tipo == 'tesouraria-ministerial':
            scope = canonical_scope.filter(ministerio_id=contexto.ministerio_id)
        else:
            scope = Igreja.objects.none()

    setattr(request, cache_key, scope)
    return scope
