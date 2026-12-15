from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods
from .contexto_atuacao import obter_ministerio_exclusivo
from .contexto_atuacao_enforcement import precisa_regularizacao_comercial

from django.utils.http import url_has_allowed_host_and_scheme
from django.urls import reverse


from .contexto_atuacao_sessao import (
    ativar_contexto_atuacao,
    contextos_integrados_da_requisicao,
    obter_contexto_atuacao_ativo,
    limpar_contexto_atuacao,
)


@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
@csrf_protect
def selecionar_contexto_atuacao(request):
    if request.user.is_superuser:
        return redirect('admin:index')

    ministerio = obter_ministerio_exclusivo(request.user)
    if ministerio is not None and not ministerio.ativo:
        limpar_contexto_atuacao(request)
        return redirect('contas:aguardando_aprovacao')

    if request.method == 'POST':
        contexto = ativar_contexto_atuacao(request, request.POST.get('chave'))
        if contexto is not None:
            next_url = request.session.pop('post_contexto_next', '')
            if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
                return redirect(next_url)
            return redirect(contexto.url_destino)
        messages.error(request, 'Essa atuação não está disponível. Escolha uma atuação válida.')
        return redirect('contas:contexto_atuacao')

    contextos = contextos_integrados_da_requisicao(request)
    obter_contexto_atuacao_ativo(request)
    if not contextos:
        if precisa_regularizacao_comercial(request.user):
            return redirect('configuracao:gerenciar_assinatura')
        return redirect('contas:aguardando_acesso')
    return render(request, 'contas/contexto_atuacao.html', {'contextos_atuacao': contextos})
