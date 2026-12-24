# context_onboarding.py
import logging
from contas.contexto_atuacao import obter_ministerio_exclusivo

from configuracao.models_onboarding import OnboardingStatus
from configuracao.utils_onboarding import (
    etapa_igreja_concluida,
    etapa_membros_concluida,
    etapa_configuracoes_concluida,
    etapa_usuarios_concluida,
)

logger = logging.getLogger("onboarding")


def _formatar_endereco(objeto, campos):
    partes = [str(getattr(objeto, campo, '') or '').strip() for campo in campos]
    return ', '.join(parte for parte in partes if parte) or 'Não informado'

def _pode_cadastrar_primeira_pessoa(request, ministerio, igreja):
    """Apenas apresenta o atalho se a rota e a igreja estiverem no escopo."""
    if not (ministerio and ministerio.ativo and igreja and igreja.ministerio_id == ministerio.pk):
        return False
    igreja_ativa = getattr(request, 'igreja_ativa', None)
    if igreja_ativa is not None and (igreja_ativa.ministerio_id != ministerio.pk or igreja_ativa.pk != igreja.pk):
        return False
    try:
        from contas.contexto_atuacao_enforcement import AcessoComContexto, avaliar_acesso_com_contexto
        from secretaria.utils import get_allowed_churches_for_membros, has_membro_edit_permission

        return (
            has_membro_edit_permission(request.user)
            and avaliar_acesso_com_contexto(request, 'secretaria_pessoas') is AcessoComContexto.PERMITIDO
            and get_allowed_churches_for_membros(request.user, ministerio_param=ministerio)
            .filter(pk=igreja.pk, ministerio=ministerio).exists()
        )
    except Exception:
        logger.exception("ONBOARDING PERMISSION CHECK ERROR")
        return False


def onboarding_context(request):
    mostrar_assistente = False
    onboarding_etapa = None
    ministerio_dados = None
    igreja_dados = None
    pode_cadastrar_primeira_pessoa = False
    if request.user.is_authenticated:
        try:
            ministerio = obter_ministerio_exclusivo(request.user)
            if ministerio is None or not ministerio.ativo:
                return {
                    'mostrar_assistente': False,
                    'onboarding_etapa': None,
                    'onboarding_ministerio_dados': None,
                    'onboarding_igreja_dados': None,
                    'onboarding_pode_cadastrar_primeira_pessoa': False,
                }
            onboarding, _ = OnboardingStatus.objects.get_or_create(usuario=request.user)
            if not etapa_igreja_concluida(request.user):
                onboarding_etapa = 1
            elif not etapa_membros_concluida(request.user):
                onboarding_etapa = 2
            elif not etapa_configuracoes_concluida(request.user):
                onboarding_etapa = 3
            elif not etapa_usuarios_concluida(request.user):
                onboarding_etapa = 4
            if onboarding_etapa:
                mostrar_assistente = True
            # Coleta dados do ministério para exibir na etapa 1
            perfil = getattr(request.user, 'perfil', None)
            if perfil and perfil.ministerio_id == ministerio.pk:
                ministerio_dados = {
                    'nome_fantasia': getattr(ministerio, 'nome_fantasia', ''),
                    'razao_social': getattr(ministerio, 'razao_social', ''),
                    'cnpj': getattr(ministerio, 'cnpj', ''),
                    'responsavel': getattr(ministerio, 'administrador_principal', None),
                    'email': getattr(ministerio, 'email', ''),
                    'telefone': getattr(ministerio, 'telefone', ''),
                    'endereco': _formatar_endereco(ministerio, ('rua', 'numero', 'complemento', 'bairro', 'cidade', 'estado')),
                }
                if ministerio_dados['responsavel']:
                    ministerio_dados['responsavel'] = str(ministerio_dados['responsavel'])
                # Coleta dados da igreja em contexto (prioriza igreja ativa da sessão).
                igrejas = getattr(ministerio, 'igrejas', None)
                if igrejas and igrejas.exists():
                    igreja = None
                    igreja_contexto_label = 'Igreja de referência do ministério'
                    contexto_ativo = False

                    igreja_ativa = getattr(request, 'igreja_ativa', None)
                    if igreja_ativa and getattr(igreja_ativa, 'ministerio_id', None) == ministerio.id:
                        igreja = igreja_ativa
                        igreja_contexto_label = 'Igreja selecionada no topo (contexto ativo)'
                        contexto_ativo = True
                    else:
                        igreja = igrejas.first()

                    igreja_dados = {
                        'id': igreja.id,
                        'nome_igreja': igreja.nome_igreja,
                        'contexto_label': igreja_contexto_label,
                        'contexto_ativo': contexto_ativo,
                        'tipo_igreja': igreja.get_tipo_igreja_display() if hasattr(igreja, 'get_tipo_igreja_display') else '',
                        'endereco': _formatar_endereco(igreja, ('rua', 'numero_casa', 'complemento', 'bairro_distrito', 'cidade', 'estado')),
                        'responsavel': igreja.pastor_local or '',
                        'telefone': igreja.telefone or '',
                        'email': igreja.email or '',
                        'cnpj': igreja.cnpj or '',
                        'data_fundacao': igreja.data_fundacao,
                    }
                    if mostrar_assistente:
                        pode_cadastrar_primeira_pessoa = _pode_cadastrar_primeira_pessoa(request, ministerio, igreja)
        except Exception:
            logger.exception("ONBOARDING CONTEXT PROCESSOR ERROR")
            mostrar_assistente = False
            onboarding_etapa = None
            ministerio_dados = None
            igreja_dados = None
            pode_cadastrar_primeira_pessoa = False
    logger.debug(
        "ONBOARDING CONTEXT user=%s mostrar_assistente=%s onboarding_etapa=%s",
        getattr(request.user, "username", None),
        mostrar_assistente,
        onboarding_etapa,
    )
    return {
        'mostrar_assistente': mostrar_assistente,
        'onboarding_etapa': onboarding_etapa,
        'onboarding_ministerio_dados': ministerio_dados,
        'onboarding_igreja_dados': igreja_dados,
        'onboarding_pode_cadastrar_primeira_pessoa': pode_cadastrar_primeira_pessoa,
    }
