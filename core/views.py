from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from notificacoes.models import NotificacaoEnviada
from contas.constants import ADMIN_MINISTERIO, PASTOR_REGIONAL
from core.decorators import user_passes_test_or_403  # Importar decorator que lança 403
from django.db.models import Q
from core.utils import get_ministerio_or_error

def is_admin_or_pastor(user):
    from contas.constants import user_has_permission_level_or_higher, PASTOR_LOCAL
    return user_has_permission_level_or_higher(user, PASTOR_LOCAL)

@login_required
@user_passes_test_or_403(is_admin_or_pastor)
def notificacoes_enviadas_view(request):
    notificacoes = NotificacaoEnviada.objects.all()
    if not request.user.is_superuser:
        ministerio = get_ministerio_or_error(request)
        notificacoes = notificacoes.filter(usuario__perfil__ministerio=ministerio).filter(
            Q(usuario__membro_secretaria__isnull=True)
            | Q(usuario__membro_secretaria__igreja__ministerio=ministerio)
        )
    notificacoes = notificacoes.order_by('-data_envio', '-pk')[:200]
    return render(request, 'core/notificacoes_enviadas.html', {'notificacoes': notificacoes})
