# context_onboarding.py
import logging
from django.urls import reverse
from contas.contexto_atuacao import obter_ministerio_exclusivo

from contas.constants import ADMIN_MINISTERIO
from contas.contexto_atuacao_sessao import obter_contexto_atuacao_ativo
from configuracao.services_estrutura_igrejas import avaliar_estrutura_para_jornada

logger = logging.getLogger("onboarding")


def _formatar_endereco(objeto, campos):
    partes = [str(getattr(objeto, campo, '') or '').strip() for campo in campos]
    return ', '.join(parte for parte in partes if parte) or 'Não informado'


def _resumo_configuracoes(request, ministerio):
    """Consulta sem gravações; chamada apenas sob administração validada."""
    from configuracao.models import ConfiguracaoSistema
    from core.utils import get_igrejas_selecionaveis
    from escola_biblica.services_configuracao import (
        igreja_tem_override_ebd, obter_configuracao_ministerio_ebd,
        obter_dia_semana_ebd, obter_horario_ebd_formatado, obter_tipo_periodo_ebd,
    )

    igrejas = get_igrejas_selecionaveis(request.user, ministerio=ministerio)
    materializadas = getattr(request, 'igrejas_permitidas', None)
    if materializadas is not None:
        igrejas = igrejas.filter(pk__in=materializadas)
    ativa = getattr(request, 'igreja_ativa', None)
    if ativa is not None:
        if ativa.ministerio_id != ministerio.pk:
            return None
        igreja = igrejas.filter(pk=ativa.pk).first()
        if igreja is None:
            return None
    else:
        candidatas = list(igrejas[:2])
        igreja = candidatas[0] if len(candidatas) == 1 else None

    ministerial = obter_configuracao_ministerio_ebd(request)
    # A regra canônica seleciona o objeto inteiro, sem fallback por campo.
    # Não reutilizar cache de configuração do request, que pode ser de outra igreja.
    local = igreja_tem_override_ebd(igreja)
    config = igreja if local else ministerial
    dia = dict(ConfiguracaoSistema.DIAS_SEMANA).get(obter_dia_semana_ebd(config), 'Não definido')
    periodo = dict(ConfiguracaoSistema.EBD_PERIODO_CHOICES).get(obter_tipo_periodo_ebd(config), 'Não definido')
    if getattr(config, 'ebd_dia_semana', None) is None:
        dia += ' (padrão operacional)'
    if not getattr(config, 'ebd_periodo', None):
        periodo += ' (padrão operacional)'
    url_ministerio = reverse('configuracao:configuracoes_ministerio')
    return {
        'origem_ebd': ('Configuração local da igreja' if local else
                       'Configuração do ministério' if ministerial else 'Sem configuração gravada'),
        'igreja_nome': igreja.nome_igreja if igreja else '',
        'ebd_dia_semana': dia,
        'ebd_periodo': periodo,
        'ebd_horario': obter_horario_ebd_formatado(config),
        'notificar_eventos': getattr(ministerial, 'notificar_eventos', None),
        'notificar_aniversarios': getattr(ministerial, 'notificar_aniversarios', None),
        'url_ebd': (reverse('configuracao:editar_igreja_config', args=[igreja.pk]) + '?aba=ebd'
                    if igreja else reverse('configuracao:lista_igrejas')),
        'url_ebd_ministerio': url_ministerio + '?aba=ebd',
        'url_notificacoes': url_ministerio + '?aba=notificacoes',
    }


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
    pode_administrar = False
    estrutura_pendente = False
    estrutura_confirmada = False
    estrutura_requer_revisao = False
    identificacao_pendente = False
    orientar_convite = False
    primeira_pessoa_pendente = False
    configuracoes_dados = None
    escopo = ''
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
            # Coleta dados do ministério para exibir na etapa 1
            perfil = getattr(request.user, 'perfil', None)
            if perfil and perfil.ministerio_id == ministerio.pk:
                contexto = obter_contexto_atuacao_ativo(request) if hasattr(request, 'session') else None
                pode_administrar = bool(
                    contexto and contexto.tipo == 'admin-ministerio'
                    and contexto.ministerio_id == ministerio.pk
                    and request.user.groups.filter(name=ADMIN_MINISTERIO).exists()
                )
                if pode_administrar:
                    avaliacao = avaliar_estrutura_para_jornada(ministerio)
                    estrutura_confirmada = bool(ministerio.jornada_estrutura_organizada_em)
                    estrutura_tem_pendencias = bool(avaliacao.get('motivos_bloqueio'))
                    estrutura_requer_revisao = estrutura_confirmada and estrutura_tem_pendencias
                    # Compat: pendente = nunca confirmada OU confirmada mas com pend?ncias/bloqueio.
                    estrutura_pendente = (not estrutura_confirmada) or estrutura_tem_pendencias
                    if not estrutura_pendente and avaliacao.get('resumo', {}).get('tipo') == 'independente':
                        identificacao_pendente = not (ministerio.jornada_implantacao_funcao and ministerio.jornada_implantacao_conduz)
                        orientar_convite = (
                            ministerio.jornada_implantacao_conduz == 'nao'
                            and ministerio.jornada_implantacao_registrada_por_id == request.user.pk
                        )
                    try:
                        configuracoes_dados = _resumo_configuracoes(request, ministerio)
                    except Exception:
                        logger.exception('ONBOARDING CONFIGURACOES ERROR')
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
                    pode_cadastrar_primeira_pessoa = bool(contexto) and _pode_cadastrar_primeira_pessoa(request, ministerio, igreja)
                    if pode_cadastrar_primeira_pessoa:
                        from secretaria.models import Membro
                        primeira_pessoa_pendente = not Membro.objects.filter(igreja=igreja).exists()

                mostrar_assistente = bool(pode_administrar or pode_cadastrar_primeira_pessoa)
                if mostrar_assistente:
                    # Tópico recomendado, não uma etapa concluída pelo navegador.
                    onboarding_etapa = 2 if estrutura_pendente or identificacao_pendente else (4 if orientar_convite else 1)
                    escopo = f'{request.user.pk}:{ministerio.pk}:{(igreja_dados or {}).get("id", 0)}:{getattr(contexto, "tipo", "sem-contexto")}'
        except Exception:
            logger.exception("ONBOARDING CONTEXT PROCESSOR ERROR")
            mostrar_assistente = False
            onboarding_etapa = None
            ministerio_dados = None
            igreja_dados = None
            pode_cadastrar_primeira_pessoa = False
            pode_administrar = False
            estrutura_pendente = False
            estrutura_confirmada = False
            estrutura_requer_revisao = False
            identificacao_pendente = False
            orientar_convite = False
            primeira_pessoa_pendente = False
            configuracoes_dados = None
            escopo = ''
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
        'onboarding_pode_administrar': pode_administrar,
        'onboarding_configuracoes_dados': configuracoes_dados,
        'onboarding_estrutura_pendente': estrutura_pendente,
        'onboarding_estrutura_confirmada': estrutura_confirmada,
        'onboarding_estrutura_requer_revisao': estrutura_requer_revisao,
        'onboarding_identificacao_pendente': identificacao_pendente,
        'onboarding_orientar_convite': orientar_convite,
        'onboarding_primeira_pessoa_pendente': primeira_pessoa_pendente,
        'onboarding_url_jornada_estrutura': (
            reverse('configuracao:jornada_estrutura_igreja')
            if (
                pode_administrar
                and (getattr(getattr(request, 'resolver_match', None), 'app_name', '') == 'configuracao'
                     or 'configuracao' in (getattr(getattr(request, 'resolver_match', None), 'namespaces', None) or []))
            )
            else ''
        ),
        'onboarding_url_usuarios_acessos': (
            reverse('contas:lista_usuarios')
            if pode_administrar
            else ''
        ),
        'onboarding_escopo': escopo,
    }
