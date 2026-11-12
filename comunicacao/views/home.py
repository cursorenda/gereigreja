from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from core.decorators import page_access_required, verificar_assinatura_valida
from contas.contexto_atuacao_sessao import obter_contexto_atuacao_ativo
from core.utils import get_ministerio_or_error

from ..selectors import obter_contexto_home_comunicacao


@login_required
@verificar_assinatura_valida
@page_access_required('comunicacao')
def home_comunicacao(request):
	"""Home da Comunicação com KPIs e atalhos de campanhas."""
	ministerio = get_ministerio_or_error(request)
	igreja_ativa = getattr(request, 'igreja_ativa', None)
	atuacao = obter_contexto_atuacao_ativo(request)
	contexto = obter_contexto_home_comunicacao(
		ministerio=ministerio, request=request, igreja_ativa=igreja_ativa,
		incluir_automacao_ministerial=bool(
			request.user.is_superuser or request.user.username.startswith('demo_')
			or (atuacao and atuacao.igreja_id is None)
		),
	)
	contexto['ministerio'] = ministerio
	contexto['igreja_ativa'] = igreja_ativa
	return render(request, 'comunicacao/home.html', contexto)
