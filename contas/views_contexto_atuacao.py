from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods

from .contexto_atuacao_sessao import (
    ativar_contexto_atuacao,
    contextos_integrados,
    obter_contexto_atuacao_ativo,
)


@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
@csrf_protect
def selecionar_contexto_atuacao(request):
    if request.user.is_superuser:
        return redirect('admin:index')
    if request.user.username.startswith('demo_'):
        return redirect('demo:demo_trocar_perfil')

    if request.method == 'POST':
        contexto = ativar_contexto_atuacao(request, request.POST.get('chave'))
        if contexto is not None:
            return redirect(contexto.destino)
        messages.error(request, 'Essa atuação não está disponível. Escolha uma atuação válida.')
        return redirect('contas:contexto_atuacao')

    contextos = contextos_integrados(request.user)
    obter_contexto_atuacao_ativo(request, contextos_revalidados=contextos)
    if not contextos:
        return redirect('contas:aguardando_acesso')
    return render(request, 'contas/contexto_atuacao.html', {'contextos_atuacao': contextos})
