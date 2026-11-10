from django import template
from contas.constants import user_has_permission_level_or_higher, HIERARQUIA_GRUPOS
from contas.contexto_atuacao_enforcement import AcessoComContexto, avaliar_acesso_com_contexto
from contas.page_permissions import user_can_access_any, user_can_access_page

register = template.Library()

@register.filter
def tem_permissao_hierarquica(user, required_group):
    """
    Uso: {% if user|tem_permissao_hierarquica:'Admin Ministerio' %}
    Retorna True se o usuário tem permissão igual ou superior ao grupo exigido.
    """
    return user_has_permission_level_or_higher(user, required_group)


@register.filter
def get_permission_level(group_name):
    """
    Retorna o nível hierárquico do grupo (1-14).
    Uso: {% with nivel=grupo.name|get_permission_level %}
    """
    return HIERARQUIA_GRUPOS.get(group_name, "N/A")


@register.simple_tag(takes_context=True)
def user_can_access(context, user, page_key):
    request = context.get('request')
    return user_can_access_page(user, page_key, request=request)


@register.simple_tag(takes_context=True)
def user_can_access_any_tag(context, user, *page_keys):
    request = context.get('request')
    return user_can_access_any(user, *page_keys, request=request)


@register.simple_tag(takes_context=True)
def menu_permite_pagina(context, *page_keys):
    request = context['request']
    return any(
        avaliar_acesso_com_contexto(request, key) is AcessoComContexto.PERMITIDO
        for key in page_keys
    )
