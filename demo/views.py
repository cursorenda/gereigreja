from django.shortcuts import render, redirect
from django.contrib.auth import login
from django.contrib.auth.models import User
from django.contrib import messages
from django.core.management import call_command
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.views.decorators.http import require_http_methods, require_POST
from contas.contexto_atuacao_sessao import ativar_contexto_atuacao, limpar_contexto_atuacao, obter_contexto_atuacao_ativo
from .services import obter_identidade_demonstracao, contextos_demonstracao_validos


@never_cache
@ensure_csrf_cookie
@require_http_methods(['GET', 'POST'])
def demo_login_view(request):
    if request.method == 'POST':
        try:
            user = obter_identidade_demonstracao()
            contextos = contextos_demonstracao_validos(user)
        except (User.DoesNotExist, ValidationError):
            messages.error(request, 'Demonstração indisponível no momento. Tente novamente mais tarde.')
            return render(request, 'demo/demo_login.html', status=503)
        login(request, user, backend='django.contrib.auth.backends.ModelBackend')
        limpar_contexto_atuacao(request)
        if len(contextos) == 1:
            contexto = ativar_contexto_atuacao(request, contextos[0].chave)
            return redirect(contexto.url_destino)
        return redirect('contas:contexto_atuacao')
    return render(request, 'demo/demo_login.html')

# View para dashboard demo — redireciona para o dashboard real do sistema
def demo_dashboard_view(request):
    if not request.user.is_authenticated:
        return redirect('demo:demo_login')
    return redirect('contas:contexto_atuacao')

# View para trocar de perfil demo
@never_cache
@ensure_csrf_cookie
def demo_trocar_perfil_view(request):
    if not request.user.is_authenticated:
        return redirect('demo:demo_login')
    # URL histórica: trocar atuação nunca autentica outro User.
    return redirect('contas:contexto_atuacao')

# View para resetar dados demo (apenas admin demo)
@login_required
@require_POST
def demo_reset_view(request):
    from django.conf import settings
    from django.db import transaction
    from contas.contexto_atuacao_enforcement import avaliar_acesso_com_contexto, AcessoComContexto

    ministerio = getattr(getattr(request.user, 'perfil', None), 'ministerio', None)
    contexto = obter_contexto_atuacao_ativo(request)
    if (ministerio is None or not ministerio.is_demo or contexto is None
            or contexto.tipo != 'admin-ministerio' or contexto.ministerio_id != ministerio.pk
            or avaliar_acesso_com_contexto(request, 'configuracoes_sistema') is not AcessoComContexto.PERMITIDO):
        raise PermissionDenied('Reset exige autorização administrativa e atuação no tenant Demo.')
    with transaction.atomic():
        call_command('reset_demo', ministerio_id=ministerio.pk, settings=settings.SETTINGS_MODULE)
        call_command('popular_demo', ministerio_id=ministerio.pk, settings=settings.SETTINGS_MODULE)
    limpar_contexto_atuacao(request)
    messages.success(request, 'Dados fictícios restaurados.')
    return redirect('contas:contexto_atuacao')
