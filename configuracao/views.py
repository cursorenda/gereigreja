from contas.contexto_atuacao_enforcement import (
    ADMIN_SECRETARIA_MINISTERIAL, contexto_ministerial_required,
    resposta_contexto_ministerial,
)
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth import get_user_model
from django.db.models import Q
from .forms import ConfiguracaoSistemaForm
from .models import ConfiguracaoSistema
from contas.constants import (
    ADMIN_MINISTERIO,
    PASTOR_LOCAL,
    SECRETARIO_LOCAL,
    user_is_admin,
)
from core.decorators import user_passes_test_or_403, admin_ministerio_required, verificar_assinatura_valida  # Importar decorator que lança 403 e assinatura
from configuracao.services_assinatura import (
    bloquear_ministerio_capacidade,
    contar_pessoas_ativas,
    erros_capacidade_plano,
    obter_pioneiro_compativel,
    checkout_confirmado,
    dias_restantes_graca,
    dias_restantes_trial,
    iniciar_trial,
    is_trial_ativo,
    listar_planos_para_ministerio,
    ministerio_pode_contratar_plano,
    ministerio_pode_criar_igreja,
    obter_limite_pessoas_ativas,
    obter_plano_efetivo_ministerio,
    consultar_dados_stripe_assinatura,
    recorrencia_paga_nao_conciliada,
    situacao_inadimplencia,
)
from configuracao.services_alteracoes_pagas import (
    registrar_checkout_confirmado, registrar_fatura_confirmada,
    revalidar_alteracao_paga, evento_de_assinatura_vigente,
)

# --- NOVA VIEW: Perfil de qualquer usuário (admin/gestor pode ver o perfil de outro usuário) ---
def _usuario_pode_ver_perfil(viewer, target_user):
    if viewer.is_superuser:
        return True
    if viewer == target_user:
        return True

    perfil_operador = getattr(viewer, 'perfil', None)
    perfil_alvo = getattr(target_user, 'perfil', None)
    if not perfil_operador or not perfil_alvo or perfil_operador.ministerio_id != perfil_alvo.ministerio_id:
        return False
    if viewer.groups.filter(name__in=[ADMIN_MINISTERIO, 'Gestor']).exists():
        return True

    try:
        from secretaria.models import MembroCargo

        membro_logado = getattr(viewer, 'membro_secretaria', None)
        if membro_logado:
            from core.utils import get_igrejas_selecionaveis

            igrejas = get_igrejas_selecionaveis(viewer, perfil_operador.ministerio).filter(
                ministerio_id=perfil_operador.ministerio_id,
            )
            pessoa_alvo = getattr(target_user, 'membro_secretaria', None)
            alvo_no_escopo = perfil_alvo.igrejas_permitidas.filter(pk__in=igrejas).exists() or (
                pessoa_alvo is not None and igrejas.filter(pk=pessoa_alvo.igreja_id).exists()
            )
            if not alvo_no_escopo:
                return False
            return MembroCargo.objects.filter(
                membro=membro_logado,
                cargo__is_ebd=True,
                data_fim__isnull=True,
            ).exists()
    except Exception:
        return False

    return False


def _montar_contexto_hub_perfil(request, usuario_alvo, perfil_usuario_obj, titulo_pagina):
    from collections import defaultdict
    from django.db.models import Avg, ExpressionWrapper, IntegerField
    from django.utils import timezone
    from escola_biblica.models import Aluno, Avaliacao, Frequencia, Licao, TransferenciaAluno, Turma
    from escola_biblica.utils import is_professor_ebd

    aba_ativa = request.GET.get('aba', 'resumo')
    abas_validas = {'resumo', 'acesso', 'secretaria', 'ebd-aluno', 'ebd-professor'}
    if aba_ativa not in abas_validas:
        aba_ativa = 'resumo'

    membro = getattr(usuario_alvo, 'membro_secretaria', None)
    hoje = timezone.now().date()
    secretaria_detalhe_url = None
    if membro:
        try:
            from secretaria.utils import get_allowed_churches_for_membros

            allowed_churches = get_allowed_churches_for_membros(request.user, perfil_usuario_obj.ministerio)
            if request.user.is_superuser or allowed_churches.filter(pk=membro.igreja_id).exists():
                secretaria_detalhe_url = reverse('secretaria:detalhe_membro', args=[membro.pk])
        except Exception:
            secretaria_detalhe_url = None

    is_professor = is_professor_ebd(membro) if membro else False
    licoes_ministradas = []
    turmas_professor = []
    stats_professor = {}
    proximas_licoes = []
    historico_licoes_ministradas = []
    if is_professor and membro:
        ano_atual = hoje.year
        licoes_ministradas = Licao.objects.filter(professor=membro, turma__ano_letivo__ano=ano_atual).order_by('-data')
        turmas_professor_qs = Turma.objects.filter(membros=membro, ano_letivo__ano=ano_atual)
        nomes_unicos = set()
        for turma in turmas_professor_qs:
            nome_normalizado = turma.nome.strip().lower()
            if nome_normalizado not in nomes_unicos:
                turmas_professor.append(turma)
                nomes_unicos.add(nome_normalizado)
        total_licoes = licoes_ministradas.count()
        avaliacoes = Avaliacao.objects.filter(licao__in=licoes_ministradas)
        media_nota = avaliacoes.aggregate(Avg('nota'))['nota__avg'] if avaliacoes.exists() else None
        freq_media = None
        if total_licoes > 0 and avaliacoes.exists():
            avaliacoes_com_cast = avaliacoes.annotate(
                participacao_int=ExpressionWrapper(models.F('participacao'), output_field=IntegerField())
            )
            freq_media = avaliacoes_com_cast.aggregate(freq=Avg('participacao_int'))['freq']
        proximas_licoes = licoes_ministradas.filter(data__gte=hoje).order_by('data')[:5]
        historico_licoes_ministradas = licoes_ministradas.filter(data__lte=hoje).order_by('-data')[:10]
        stats_professor = {
            'total_licoes': total_licoes,
            'media_nota': media_nota,
            'freq_media': freq_media,
        }

    cadastros_ebd = []
    cadastro_ebd = None
    matricula_referencia_ebd = None
    turmas_aluno = []
    proximas_licoes_aluno = []
    frequencia_aluno = None
    historico_licoes_aluno = []
    professores_turmas = {}
    total_transferencias_ebd = 0
    total_avaliacoes_ebd = 0
    ebd_vinculo_legado = False
    perfil_ebd_url = None
    historico_ebd_url = None
    if membro:
        alunos = Aluno.objects.select_related(
            'cadastro',
            'cadastro__pessoa',
            'turma',
            'turma__ano_letivo',
            'turma__classe',
        ).filter(cadastro__pessoa_id=membro.pk).order_by(
            '-ativo', '-turma__ano_letivo__ano', '-updated_at', '-id'
        )

        if not alunos.exists():
            alunos = Aluno.objects.select_related(
                'cadastro',
                'cadastro__pessoa',
                'turma',
                'turma__ano_letivo',
                'turma__classe',
            ).filter(
                cadastro__pessoa__isnull=True,
                cadastro__igreja_id=membro.igreja_id,
                nome__iexact=membro.nome,
            ).order_by('-ativo', '-turma__ano_letivo__ano', '-updated_at', '-id')
            ebd_vinculo_legado = alunos.exists()

        matriculas_ebd = list(alunos)
        if matriculas_ebd:
            matriculas_por_cadastro = defaultdict(list)
            for matricula in matriculas_ebd:
                matriculas_por_cadastro[matricula.cadastro_id].append(matricula)

            for matriculas_cadastro in matriculas_por_cadastro.values():
                cadastro_atual = matriculas_cadastro[0].cadastro
                matricula_referencia = cadastro_atual.get_matricula_referencia(
                    data_referencia=hoje,
                    matriculas=matriculas_cadastro,
                ) or matriculas_cadastro[0]
                cadastros_ebd.append({
                    'cadastro': cadastro_atual,
                    'matricula_referencia': matricula_referencia,
                    'matriculas': matriculas_cadastro,
                    'total_matriculas': len(matriculas_cadastro),
                    'possui_matricula_ativa': any(m.ativo for m in matriculas_cadastro),
                })

            cadastros_ebd.sort(
                key=lambda item: (
                    1 if item['matricula_referencia'] and item['matricula_referencia'].ativo else 0,
                    getattr(getattr(item['matricula_referencia'].turma, 'ano_letivo', None), 'ano', 0) if item['matricula_referencia'] else 0,
                    item['matricula_referencia'].id if item['matricula_referencia'] else 0,
                ),
                reverse=True,
            )

            cadastro_ebd = cadastros_ebd[0]['cadastro']
            matricula_referencia_ebd = cadastros_ebd[0]['matricula_referencia']

            turma_ids_ativas = []
            for matricula in matriculas_ebd:
                if matricula.ativo and matricula.turma_id not in turma_ids_ativas:
                    turma_ids_ativas.append(matricula.turma_id)
                    turmas_aluno.append(matricula.turma)

            if not turmas_aluno:
                for item in cadastros_ebd:
                    matricula_referencia = item['matricula_referencia']
                    if matricula_referencia and matricula_referencia.turma_id not in turma_ids_ativas:
                        turma_ids_ativas.append(matricula_referencia.turma_id)
                        turmas_aluno.append(matricula_referencia.turma)

            if turma_ids_ativas:
                proximas_licoes_aluno = list(
                    Licao.objects.filter(turma_id__in=turma_ids_ativas, data__gte=hoje)
                    .select_related('turma')
                    .order_by('data', 'id')[:5]
                )
                historico_licoes_aluno = list(
                    Licao.objects.filter(turma_id__in=turma_ids_ativas, data__lte=hoje)
                    .select_related('turma')
                    .order_by('-data', '-id')[:10]
                )
                professores_turmas = {turma.id: turma.get_professor_nome() for turma in turmas_aluno}

            cadastro_ids = [item['cadastro'].id for item in cadastros_ebd]
            frequencias_qs = Frequencia.objects.filter(aluno__cadastro_id__in=cadastro_ids)
            total_frequencias = frequencias_qs.count()
            if total_frequencias:
                presencas = frequencias_qs.filter(presente=True).count()
                frequencia_aluno = {
                    'total': total_frequencias,
                    'presentes': presencas,
                    'percentual': (presencas / total_frequencias * 100),
                }

            total_transferencias_ebd = TransferenciaAluno.objects.filter(aluno__cadastro_id__in=cadastro_ids).count()
            total_avaliacoes_ebd = Avaliacao.objects.filter(aluno__cadastro_id__in=cadastro_ids).count()

            if matricula_referencia_ebd:
                perfil_ebd_url = reverse('escola_biblica:aluno_detail', args=[matricula_referencia_ebd.pk])
                historico_ebd_url = reverse('escola_biblica:aluno_historico_consolidado', args=[matricula_referencia_ebd.pk])

    cargos_ativos = []
    if membro:
        try:
            from secretaria.models import MembroCargo
            cargos_ativos = MembroCargo.objects.filter(membro=membro, data_fim__isnull=True).select_related('cargo')
        except Exception:
            cargos_ativos = []

    return {
        'perfil_usuario': perfil_usuario_obj,
        'usuario': usuario_alvo,
        'titulo_pagina': titulo_pagina,
        'ministerio': perfil_usuario_obj.ministerio,
        'is_professor_ebd': is_professor,
        'licoes_ministradas': licoes_ministradas,
        'historico_licoes_ministradas': historico_licoes_ministradas,
        'turmas_professor': turmas_professor,
        'stats_professor': stats_professor,
        'proximas_licoes': proximas_licoes,
        'cargos_ativos': cargos_ativos,
        'turmas_aluno': turmas_aluno,
        'proximas_licoes_aluno': proximas_licoes_aluno,
        'frequencia_aluno': frequencia_aluno,
        'historico_licoes_aluno': historico_licoes_aluno,
        'professores_turmas': professores_turmas,
        'aba_ativa': aba_ativa,
        'cadastros_ebd': cadastros_ebd,
        'cadastro_ebd': cadastro_ebd,
        'matricula_referencia_ebd': matricula_referencia_ebd,
        'total_transferencias_ebd': total_transferencias_ebd,
        'total_avaliacoes_ebd': total_avaliacoes_ebd,
        'ebd_vinculo_legado': ebd_vinculo_legado,
        'perfil_ebd_url': perfil_ebd_url,
        'historico_ebd_url': historico_ebd_url,
        'membro_secretaria_obj': membro,
        'secretaria_detalhe_url': secretaria_detalhe_url,
    }


@login_required
def perfil_usuario(request, user_id):
    User = get_user_model()
    users = User.objects.all()
    if not request.user.is_superuser:
        perfil = getattr(request.user, 'perfil', None)
        users = users.filter(perfil__ministerio_id=perfil.ministerio_id) if perfil else users.none()
        if perfil:
            users = users.filter(
                Q(membro_secretaria__isnull=True)
                | Q(membro_secretaria__igreja__ministerio_id=perfil.ministerio_id)
            )
    user = get_object_or_404(users, id=user_id)
    if not user or not hasattr(user, 'perfil'):
        from django.contrib import messages
        messages.error(request, 'Usuário ou perfil não encontrado.')
        return redirect('configuracao:configuracao')

    if not _usuario_pode_ver_perfil(request.user, user):
        from django.contrib import messages
        messages.error(request, 'Você não tem permissão para visualizar o perfil deste usuário.')
        return redirect('configuracao:configuracao')

    # O fallback de acompanhamento EBD conserva seu guard próprio; esta fase
    # restringe a via administrativa de perfis, sem integrar contexto EBD.
    if request.user.pk != user.pk and request.user.groups.filter(
        name__in=[ADMIN_MINISTERIO, 'Gestor'],
    ).exists():
        resposta = resposta_contexto_ministerial(request)
        if resposta is not None:
            return resposta

    context = _montar_contexto_hub_perfil(
        request=request,
        usuario_alvo=user,
        perfil_usuario_obj=user.perfil,
        titulo_pagina=f"Perfil de {user.get_full_name() or user.username}",
    )
    return render(request, 'configuracao/perfil/meu_perfil.html', context)
from django.contrib.auth.decorators import login_required
from .forms import ConfiguracaoSistemaForm

# --- NOVA VIEW: Editar Configurações do Sistema (Notificações) ---
from django.contrib.auth.decorators import user_passes_test
from .models import ConfiguracaoSistema

def is_admin_ministerio(user):
    return user.is_authenticated and user.groups.filter(name=ADMIN_MINISTERIO).exists()


@login_required
@verificar_assinatura_valida
@admin_ministerio_required
@contexto_ministerial_required()
def configuracoes_ministerio(request):
    # Buscar o ministério do usuário logado
    perfil = getattr(request.user, 'perfil', None)
    ministerio = getattr(perfil, 'ministerio', None)

    categorias = []
    fornecedores = []
    contas_bancarias = []
    can_edit_finance = False
    notificacoes_form = None
    ebd_form = None
    portal_form = None
    carteirinha_form = None
    url_personalizar_carteirinha = None
    aba_ativa = request.POST.get('aba_ativa') or request.GET.get('aba') or 'fornecedores'
    if ministerio:
        from financeiro.models import CategoriaDespesa, Fornecedor, ContaBancaria
        from financeiro.utils import has_finance_edit_permission
        categorias = CategoriaDespesa.objects.filter(ministerio=ministerio)
        fornecedores = Fornecedor.objects.filter(ministerio=ministerio)
        igrejas = Igreja.objects.filter(ministerio=ministerio)
        contas_bancarias = ContaBancaria.objects.filter(igreja__in=igrejas)
        can_edit_finance = has_finance_edit_permission(request.user)
        config, _ = ConfiguracaoSistema.objects.get_or_create(ministerio=ministerio)


        import logging
        from .forms import ConfiguracaoNotificacoesForm, ConfiguracaoEBDForm, ConfiguracaoPortalForm, MinisterioCarteirinhaPoliticaForm
        logger = logging.getLogger("django")
        carteirinha_form = MinisterioCarteirinhaPoliticaForm(instance=ministerio)
        url_personalizar_carteirinha = reverse('configuracao:carteirinha_ministerio')
        # Notificações
        if request.method == 'POST' and request.POST.get('aba_ativa') == 'notificacoes':
            logger.info(f"POST recebido: {request.POST}")
            notificacoes_form = ConfiguracaoNotificacoesForm(request.POST, instance=config)
            if notificacoes_form.is_valid():
                notificacoes_form.save()
                config.refresh_from_db()
                messages.success(request, "Configurações de notificações atualizadas com sucesso!")
            else:
                logger.warning(f"Erros no formulário de notificações: {notificacoes_form.errors}")
                messages.error(request, f"Erros ao salvar: {notificacoes_form.errors}")
            notificacoes_form = ConfiguracaoNotificacoesForm(instance=config)
        else:
            notificacoes_form = ConfiguracaoNotificacoesForm(instance=config)

        # EBD
        if request.method == 'POST' and request.POST.get('aba_ativa') == 'ebd':
            ebd_form = ConfiguracaoEBDForm(request.POST, instance=config)
            if ebd_form.is_valid():
                ebd_form.save()
                messages.success(request, "Configuração da Escola Bíblica atualizada com sucesso!")
        else:
            ebd_form = ConfiguracaoEBDForm(instance=config)

        # Portal do Membro
        if request.method == 'POST' and request.POST.get('aba_ativa') == 'portal':
            portal_form = ConfiguracaoPortalForm(request.POST, instance=config)
            if portal_form.is_valid():
                portal_form.save()
                messages.success(request, "Links devocionais do portal atualizados com sucesso!")
        else:
            portal_form = ConfiguracaoPortalForm(instance=config)

        # Carteirinha Premium (política de emissão)
        if request.method == 'POST' and request.POST.get('aba_ativa') == 'carteirinha':
            carteirinha_form = MinisterioCarteirinhaPoliticaForm(request.POST, instance=ministerio)
            if carteirinha_form.is_valid():
                carteirinha_form.save()
                messages.success(request, "Política da carteirinha atualizada com sucesso!")
            else:
                messages.error(request, f"Erros ao salvar política da carteirinha: {carteirinha_form.errors}")

    context = {
        'categorias': categorias,
        'fornecedores': fornecedores,
        'contas_bancarias': contas_bancarias,
        'ministerio': ministerio,
        'can_edit_finance': can_edit_finance,
        'notificacoes_form': notificacoes_form,
        'ebd_form': ebd_form,
        'portal_form': portal_form,
        'carteirinha_form': carteirinha_form,
        'url_personalizar_carteirinha': url_personalizar_carteirinha,
        'aba_ativa': aba_ativa,
    }
    return render(request, 'configuracao/configuracoes_sistema.html', context)


@login_required
@verificar_assinatura_valida
@admin_ministerio_required
@contexto_ministerial_required()
def configuracoes_sistema_legacy_redirect(request):
    messages.info(request, 'As configurações foram movidas para Meu Ministério > Configurações do Ministério.')
    return redirect('configuracao:configuracoes_ministerio')
# configuracao/views.py
from django.shortcuts import render, redirect, get_object_or_404
from django.db import models
from django.contrib.auth.decorators import login_required
from django.contrib import messages
# Importar User e login
from django.contrib.auth import login
from django.contrib.auth.models import User
from django.db import transaction
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404, HttpResponseRedirect # Adicionado HttpResponseRedirect
from django.db.models import Prefetch, Q # Para buscas
import logging
from .models import Departamento, DepartamentoCapacidade, DepartamentoMinisterial, DepartamentoVinculo, Igreja, Ministerio, PerfilUsuario, Plano, AssinaturaMinisterio, ProgramacaoPadraoIgreja # Adicionado Plano e AssinaturaMinisterio
from contas.page_permissions import user_can_access_page
from django.conf import settings # Para pegar as chaves do Stripe
import stripe # Importar a biblioteca do Stripe
import django.db.utils # Import django utils
from decimal import Decimal
from datetime import date, timedelta
from .forms import IgrejaForm, MinisterioEditForm, IgrejaEditForm, MinisterioLogosForm, MinisterioCarteirinhaPoliticaForm, ProgramacaoPadraoIgrejaForm, DepartamentoCapacidadesForm, DepartamentoForm, DepartamentoMinisterialForm, DepartamentoVinculoForm # Adicionado IgrejaEditForm
from .utils import pode_editar_configuracao_org # Importa a função
from django.contrib.auth.decorators import user_passes_test
from django.urls import reverse
# Ajuste o import de get_allowed_churches_for_user se você a moveu para core.utils
from financeiro.utils import get_allowed_churches_for_user # Importar para set_active_church

from core.utils import get_igrejas_selecionaveis, get_ministerio_or_error # Importar de core.utils
from .models import AtualizacaoSistema


from django.utils import timezone # Movido para o topo do arquivo ou garantir que está importado
from datetime import timedelta # Movido para o topo do arquivo ou garantir que está importado

from core.decorators import verificar_assinatura_valida # Ou o caminho correto
from .forms import UserEditForm, PerfilUsuarioEditForm
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST
from django.utils.http import url_has_allowed_host_and_scheme
import json

from django.contrib.admin.views.decorators import staff_member_required
from configuracao.models import PerfilUsuario
import boto3
from django.shortcuts import render, redirect
from django.contrib import messages
from .models import PerfilUsuario

# Configurar a chave da API do Stripe
stripe.api_key = settings.STRIPE_SECRET_KEY

@login_required
@verificar_assinatura_valida # Nosso novo decorator
def minha_view_protegida(request):
    ministerio = get_ministerio_or_error(request) # Ainda chama para obter o ministério e verificar ministerio.ativo
    # ... resto da view ...


logger = logging.getLogger(__name__)


# Função de teste de permissão (exemplo, adapte à sua lógica)
def pode_editar_configuracao_org(user):
    if not user.is_authenticated:
        return False
    # Exemplo: Admin da Ministério ou um grupo específico pode editar
    return user_is_admin(user) # ou outra lógica


## A função get_ministerio_or_error foi movida para core.utils.py ##


# --- View Principal de Configuração (Lista Igrejas) ---
@login_required
@contexto_ministerial_required(ADMIN_SECRETARIA_MINISTERIAL)
def configuracao_view(request):
    """
    View principal de configuração. Lista as igrejas do ministério do usuário logado.
    """
    try:
        perfil = request.user.perfil
        ministerio = perfil.ministerio
        if not ministerio:
            messages.error(request, "Seu usuário não está associado a nenhuma ministério.")
            # Se for superuser, talvez redirecionar para uma visão geral?
            if request.user.is_superuser:
                return redirect('admin:index') # Ex: para o admin do Django
            return redirect('secretaria:index')

        # Verifica se a ministério está ativa (opcional, mas recomendado)
        if not ministerio.ativo and not request.user.is_superuser:
            messages.warning(request, f'Seu ministério "{ministerio.nome}" ainda não foi aprovado. Algumas funcionalidades podem estar limitadas.')
            # Você pode decidir se limita o acesso aqui ou apenas mostra a mensagem

        igrejas = Igreja.objects.filter(ministerio=ministerio).order_by('tipo_igreja', 'nome_igreja')

        context = {
            'ministerio': ministerio,
            'igrejas': igrejas,
            'ministerio_ativo': ministerio.ativo # Passa o status para o template
        }
        return render(request, 'configuracao/igrejas/lista_igrejas.html', context)

    except PerfilUsuario.DoesNotExist:
        if request.user.is_superuser:
            messages.info(request, "Como Superusuário, você não tem uma ministério padrão. Use o painel Admin para gerenciar organizações.")
            return redirect('admin:index') # Redireciona superuser para o admin
        else:
            # Situação inesperada: usuário logado sem perfil.
            messages.error(request, "Erro crítico: Perfil de usuário não encontrado. Contate o suporte.")
            # Talvez deslogar o usuário? Ou redirecionar para uma página de erro?
            return redirect('secretaria:index') # Ou para o login?

    except Exception as e:
        messages.error(request, f"Ocorreu um erro inesperado ao carregar as configurações: {e}")
        import logging
        logger = logging.getLogger(__name__)
        logger.exception("Erro em configuracao_view") # Corrigido o nome da função no log
        return redirect('secretaria:index')

# --- Views Adicionais (CRUD de Igrejas) ---
@login_required
def lista_igrejas(request):
    """ Lista as igrejas do ministério do usuário logado. """
    ministerio = get_ministerio_or_error(request)
# --- NOVA VERIFICAÇÃO DE GRUPO ---
    grupos_usuario = list(request.user.groups.values_list('name', flat=True))
    logger.debug(f"Usuário {request.user.username} pertence aos grupos: {grupos_usuario}")
    if not user_is_admin(request.user):
        messages.error(request, "Você não tem permissão para gerenciar igrejas.")
        return redirect('secretaria:index') # Ou 'dashboard'

    resposta = resposta_contexto_ministerial(request)
    if resposta is not None:
        return resposta
        # --- FIM DA VERIFICAÇÃO ---
    
    
    try:
        igrejas_qs = Igreja.objects.filter(ministerio=ministerio).order_by('nome_igreja')

        # Filtro de busca (opcional)
        query = request.GET.get('q', '')
        if query:
            igrejas_qs = igrejas_qs.filter(
                Q(nome_igreja__icontains=query) |
                Q(cidade__icontains=query) |
                Q(pastor_local__icontains=query)
            )
        
        # Verificar se há membros cadastrados no ministério
        from secretaria.models import Membro
        tem_membros = Membro.objects.filter(igreja__ministerio=ministerio).exists()

        # Jornada 1 (entrada em Configurações do Ministério)
        jornada_estrutura_config = None
        try:
            from configuracao.services_estrutura_igrejas import avaliar_estrutura_para_jornada
            avaliacao_j = avaliar_estrutura_para_jornada(ministerio)
            concluida_em = getattr(ministerio, 'jornada_estrutura_organizada_em', None)
            jornada_estrutura_config = {
                'concluida': bool(concluida_em),
                'data': concluida_em,
                'pendencias': avaliacao_j.get('pendencias', []),
                'precisa_revisao': bool(concluida_em and (avaliacao_j.get('motivos_bloqueio') or avaliacao_j.get('pendencias'))),
                'url': reverse('configuracao:jornada_estrutura_igreja'),
            }
        except Exception:
            jornada_estrutura_config = None

        context = {
            'igrejas': igrejas_qs,
            'ministerio': ministerio,
            'current_q': query,
            'tem_membros': tem_membros,  # Adicionar flag
            'jornada_estrutura_config': jornada_estrutura_config,
        }
        return render(request, 'configuracao/igrejas/lista_igrejas.html', context)
    except Exception as e:
        logger.exception(f"Erro ao listar igrejas para ministério {ministerio.id}")
        messages.error(request, f"Ocorreu um erro ao listar as igrejas: {e}")
        return redirect('secretaria:dashboard')


@login_required
@admin_ministerio_required
@contexto_ministerial_required()
def gestao_departamentos_ministeriais(request):
    """Gestão mínima das definições departamentais do ministério em contexto."""
    from django.db.models import Count

    ministerio = get_ministerio_or_error(request)

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        if action == 'criar_departamento_ministerial':
            form = DepartamentoMinisterialForm(request.POST, ministerio=ministerio)
            if form.is_valid():
                from configuracao.services_gestao_departamentos import DepartamentoGestaoService

                try:
                    DepartamentoGestaoService.criar_definicao_ministerial(
                        ministerio=ministerio,
                        dados=form.cleaned_data,
                    )
                except ValidationError as exc:
                    messages.error(request, '; '.join(exc.messages))
                else:
                    messages.success(request, 'Departamento ministerial criado com sucesso.')
            else:
                messages.error(request, 'Não foi possível criar o departamento ministerial. Revise os campos informados.')
        elif action == 'editar_departamento_ministerial':
            departamento = get_object_or_404(
                DepartamentoMinisterial,
                pk=request.POST.get('departamento_ministerial_id'),
                ministerio=ministerio,
            )
            form = DepartamentoMinisterialForm(request.POST, instance=departamento, ministerio=ministerio)
            if form.is_valid():
                from configuracao.services_gestao_departamentos import DepartamentoGestaoService

                try:
                    DepartamentoGestaoService.atualizar_definicao_ministerial(
                        definicao=departamento,
                        ministerio=ministerio,
                        dados=form.cleaned_data,
                    )
                except ValidationError as exc:
                    messages.error(request, '; '.join(exc.messages))
                else:
                    messages.success(request, 'Departamento ministerial atualizado com sucesso.')
            else:
                messages.error(request, 'Não foi possível atualizar o departamento ministerial. Revise os campos informados.')
        return redirect('configuracao:gestao_departamentos_ministeriais')

    departamentos = DepartamentoMinisterial.objects.filter(ministerio=ministerio).annotate(
        total_igrejas_vinculadas=Count('departamentos_locais__igreja', distinct=True),
    ).order_by('ordem', 'nome')
    return render(
        request,
        'configuracao/departamentos/gestao_departamentos_ministeriais.html',
        {
            'ministerio': ministerio,
            'departamentos_ministeriais': departamentos,
            'departamento_ministerial_form': DepartamentoMinisterialForm(ministerio=ministerio),
        },
    )


def _usuario_pode_gerir_departamentos_locais(user):
    """Autoriza somente a gestao estrutural ministerial ou local de departamentos."""
    return user_is_admin(user) or user.groups.filter(
        name__in=[PASTOR_LOCAL, SECRETARIO_LOCAL],
    ).exists()


def _igrejas_para_gestao_departamentos(request, ministerio):
    """Reutiliza o escopo canônico de igrejas, limitado ao Ministério em contexto."""
    igrejas_permitidas = getattr(request, 'igrejas_permitidas', None)
    if igrejas_permitidas is None:
        igrejas_permitidas = get_igrejas_selecionaveis(
            request.user,
            ministerio=ministerio,
        )
    return igrejas_permitidas.filter(ministerio=ministerio)


def _usuario_pode_operar_equipe_departamento(user):
    """Operacao local explicita; administracao ministerial permanece readonly."""
    if user_is_admin(user):
        return False
    return user.groups.filter(name__in=[PASTOR_LOCAL, SECRETARIO_LOCAL]).exists()

@login_required
@user_passes_test_or_403(_usuario_pode_gerir_departamentos_locais)
def gestao_departamentos(request):
    """Tela operacional para gerir departamentos da igreja e habilitacao financeira por departamento."""
    from contas.contexto_atuacao_sessao import obter_contexto_atuacao_ativo

    contexto = obter_contexto_atuacao_ativo(request)
    # A policy canônica de equipe permanece independente da atuação.
    operacao_equipe = request.method == 'POST' and request.POST.get('action') in {
        'adicionar_vinculo_departamento', 'encerrar_vinculo_departamento',
    }
    if operacao_equipe and not _usuario_pode_operar_equipe_departamento(request.user):
        raise PermissionDenied('A operacao da equipe exige autorizacao local explicita.')
    gestao_estrutural = request.method == 'POST' or user_is_admin(request.user)
    if gestao_estrutural and not operacao_equipe:
        resposta = resposta_contexto_ministerial(request)
        if resposta is not None:
            return resposta
    ministerio = get_ministerio_or_error(request)

    allowed_churches = _igrejas_para_gestao_departamentos(request, ministerio)
    if not user_is_admin(request.user):
        if contexto is None and request.method in ('GET', 'HEAD'):
            return redirect('contas:contexto_atuacao')
        if (
            contexto is None or contexto.tipo not in {'pastor-local', 'secretario-local'}
            or contexto.ministerio_id != ministerio.pk
            or contexto.igreja_id != getattr(getattr(request, 'igreja_ativa', None), 'pk', None)
        ):
            raise PermissionDenied('A gestão de equipes exige atuação local compatível.')
        allowed_churches = allowed_churches.filter(pk=contexto.igreja_id)

    if not allowed_churches.exists():
        messages.error(request, 'Nenhuma igreja encontrada para gerenciar departamentos.')
        return redirect('configuracao:lista_igrejas')

    for candidato in (request.GET.get('igreja_id'), request.POST.get('igreja_id')):
        if candidato:
            try:
                permitido = allowed_churches.filter(pk=int(candidato)).exists()
            except (TypeError, ValueError):
                permitido = False
            if not permitido:
                raise Http404('Igreja fora do escopo da atuação.')
    igreja_id = request.GET.get('igreja_id') or request.POST.get('igreja_id')
    igreja_contexto = None

    if igreja_id:
        try:
            igreja_contexto = allowed_churches.filter(pk=int(igreja_id)).first()
        except (TypeError, ValueError):
            igreja_contexto = None
        if igreja_contexto is None:
            raise Http404('Igreja fora do escopo permitido.')

    if igreja_contexto is None and getattr(request, 'igreja_ativa', None):
        igreja_ativa = request.igreja_ativa
        if allowed_churches.filter(pk=igreja_ativa.pk).exists():
            igreja_contexto = igreja_ativa

    if igreja_contexto is None:
        igreja_contexto = allowed_churches.order_by('nome_igreja').first()

    if igreja_contexto is None:
        messages.error(request, 'Nao foi possivel determinar a igreja para gerenciamento de departamentos.')
        return redirect('configuracao:lista_igrejas')

    action_requisitada = (request.POST.get('action') or '').strip()
    from financeiro.models import (
        ContaBancaria,
        DepartamentoCaixa,
        DepartamentoFinanceiro,
        Despesas,
        FechamentoCaixa,
        Receitas,
        FundoDepartamental,
        PoliticaDepartamentoFinanceiro,
    )
    from django.db.models import Sum
    pode_gerir_financeiro_departamentos = user_is_admin(request.user)
    pode_operar_equipe_departamento = _usuario_pode_operar_equipe_departamento(request.user)
    sincronizar_padrao = pode_gerir_financeiro_departamentos and request.method in {'GET', 'HEAD'}
    if pode_gerir_financeiro_departamentos and request.method == 'POST' and action_requisitada in {
        'editar_departamento', 'confirmar_legado_departamento', 'salvar_financeiro_departamento',
    }:
        alvo_sincronizacao = Departamento.objects.filter(
            pk=request.POST.get('departamento_id'), igreja=igreja_contexto,
        )
        if action_requisitada == 'confirmar_legado_departamento':
            alvo_sincronizacao = alvo_sincronizacao.filter(
                classificacao=Departamento.CLASSIFICACAO_LEGADO_SUGERIDO,
                departamento_ministerial__isnull=True,
            )
        sincronizar_padrao = alvo_sincronizacao.exists()
    if sincronizar_padrao:
        from financeiro.services import DepartamentoFinanceiroService

        DepartamentoFinanceiroService.garantir_departamentos_padrao_para_igreja(igreja_contexto)

    if request.method == 'POST':
        action = action_requisitada

        if action == 'criar_departamento':
            raise PermissionDenied('Departamentos estruturais devem ser criados na Gestao Ministerial.')

        elif action == 'adicionar_vinculo_departamento':
            if not pode_operar_equipe_departamento:
                raise PermissionDenied('A operacao da equipe exige autorizacao local explicita.')
            departamento = get_object_or_404(
                Departamento,
                pk=request.POST.get('departamento_id'),
                igreja=igreja_contexto,
                ativo=True,
            )
            form_vinculo = DepartamentoVinculoForm(request.POST, igreja=igreja_contexto)
            if not form_vinculo.is_valid():
                if 'membro' in form_vinculo.errors or 'cargo' in form_vinculo.errors:
                    raise Http404('Membro ou cargo fora do escopo permitido.')
                messages.error(request, 'Nao foi possivel adicionar o membro. Revise a data informada.')
            else:
                from configuracao.services_departamentos import DepartamentoVinculoService

                try:
                    DepartamentoVinculoService.adicionar(
                        departamento=departamento,
                        membro=form_vinculo.cleaned_data['membro'],
                        cargo=form_vinculo.cleaned_data.get('cargo'),
                        usuario=request.user,
                        data_inicio=form_vinculo.cleaned_data.get('data_inicio'),
                    )
                except ValidationError as exc:
                    messages.error(request, '; '.join(exc.messages))
                else:
                    messages.success(request, 'Membro adicionado a equipe do departamento.')

        elif action == 'encerrar_vinculo_departamento':
            if not pode_operar_equipe_departamento:
                raise PermissionDenied('A operacao da equipe exige autorizacao local explicita.')
            vinculo = get_object_or_404(
                DepartamentoVinculo.objects.select_related('departamento'),
                pk=request.POST.get('vinculo_id'),
                departamento__igreja=igreja_contexto,
                departamento__ativo=True,
                data_fim__isnull=True,
            )
            from configuracao.services_departamentos import DepartamentoVinculoService

            try:
                DepartamentoVinculoService.encerrar(vinculo=vinculo, usuario=request.user)
            except ValidationError as exc:
                messages.error(request, '; '.join(exc.messages))
            else:
                messages.success(request, 'Vinculo encerrado e mantido no historico.')

        elif action == 'editar_departamento':
            departamento_id = request.POST.get('departamento_id')
            departamento = Departamento.objects.filter(pk=departamento_id, igreja=igreja_contexto).first()
            if not departamento:
                messages.error(request, 'Departamento nao encontrado para edicao.')
            elif departamento.departamento_ministerial_id:
                form_capacidades = DepartamentoCapacidadesForm(request.POST)
                if form_capacidades.is_valid():
                    from configuracao.services_gestao_departamentos import DepartamentoGestaoService

                    try:
                        DepartamentoGestaoService.atualizar_capacidades(
                            departamento=departamento,
                            igreja=igreja_contexto,
                            capacidades=form_capacidades.cleaned_data['capacidades'],
                        )
                    except ValidationError as exc:
                        messages.error(request, '; '.join(exc.messages))
                    else:
                        messages.success(request, f'Capacidades locais de "{departamento.nome_exibicao}" atualizadas com sucesso.')
                else:
                    messages.error(request, 'Nao foi possivel atualizar as capacidades locais.')
            else:
                form_edit = DepartamentoForm(
                    request.POST,
                    instance=departamento,
                    igreja=igreja_contexto,
                    permitir_editar_codigo=False,
                )
                if form_edit.is_valid():
                    atualizado = form_edit.save()
                    from configuracao.services_gestao_departamentos import DepartamentoGestaoService

                    try:
                        DepartamentoGestaoService.atualizar_capacidades(
                            departamento=atualizado,
                            igreja=igreja_contexto,
                            capacidades=form_edit.cleaned_data['capacidades'],
                        )
                    except ValidationError as exc:
                        messages.error(request, '; '.join(exc.messages))
                    else:
                        messages.success(request, f'Departamento "{atualizado.nome_exibicao}" atualizado com sucesso.')
                else:
                    messages.error(request, 'Nao foi possivel atualizar o departamento. Revise os campos informados.')

        elif action == 'confirmar_legado_departamento':
            departamento_id = request.POST.get('departamento_id')
            departamento = Departamento.objects.filter(
                pk=departamento_id,
                igreja=igreja_contexto,
                classificacao=Departamento.CLASSIFICACAO_LEGADO_SUGERIDO,
                departamento_ministerial__isnull=True,
            ).first()
            if not departamento:
                messages.error(request, 'Departamento legado nao encontrado para confirmacao.')
            else:
                from configuracao.services_gestao_departamentos import DepartamentoGestaoService

                try:
                    DepartamentoGestaoService.confirmar_legado(
                        departamento=departamento,
                        igreja=igreja_contexto,
                    )
                except ValidationError as exc:
                    messages.error(request, '; '.join(exc.messages))
                else:
                    messages.success(
                        request,
                        f'Departamento "{departamento.nome_exibicao}" confirmado como departamento da igreja.',
                    )

        elif action == 'ativar_departamento_ministerial':
            definicao = get_object_or_404(
                DepartamentoMinisterial.objects.exclude(codigo__in=['LOCAL', 'EVENTOS']),
                pk=request.POST.get('departamento_ministerial_id'),
                ministerio=igreja_contexto.ministerio,
                ativo=True,
            )
            from configuracao.services_gestao_departamentos import DepartamentoGestaoService

            try:
                departamento, _ = DepartamentoGestaoService.ativar_na_igreja(
                    definicao=definicao,
                    igreja=igreja_contexto,
                )
            except ValidationError as exc:
                messages.error(request, '; '.join(exc.messages))
            else:
                messages.success(request, f'Departamento "{departamento.nome_exibicao}" ativado na igreja.')

        elif action == 'desativar_departamento_ministerial':
            departamento = get_object_or_404(
                Departamento,
                pk=request.POST.get('departamento_id'),
                igreja=igreja_contexto,
                departamento_ministerial__isnull=False,
            )
            from configuracao.services_gestao_departamentos import DepartamentoGestaoService

            try:
                DepartamentoGestaoService.desativar_na_igreja(
                    departamento=departamento,
                    igreja=igreja_contexto,
                )
            except ValidationError as exc:
                messages.error(request, '; '.join(exc.messages))
            else:
                messages.success(request, f'Departamento "{departamento.nome_exibicao}" desativado na igreja.')

        elif action == 'salvar_financeiro_departamento':
            if not pode_gerir_financeiro_departamentos:
                raise PermissionDenied('Voce nao tem permissao para configurar o financeiro do departamento.')
            departamento_id = request.POST.get('departamento_id')
            departamento = Departamento.objects.filter(pk=departamento_id, igreja=igreja_contexto).first()
            if not departamento:
                messages.error(request, 'Departamento nao encontrado para configuracao financeira.')
            else:
                habilitar_financeiro = request.POST.get('habilitar_financeiro') == 'on'
                caixa_padrao_id = (request.POST.get('caixa_padrao_id') or '').strip()

                codigo = (departamento.codigo_interno or '').strip().upper()
                padroes = {
                    FundoDepartamental.CODIGO_LOCAL,
                    FundoDepartamental.CODIGO_EVENTOS,
                    FundoDepartamental.CODIGO_MISSOES,
                    FundoDepartamental.CODIGO_ASSISTENCIA,
                }

                fundo_departamental = None
                if codigo in padroes:
                    fundo_departamental, _ = FundoDepartamental.objects.get_or_create(
                        igreja=igreja_contexto,
                        codigo=codigo,
                        defaults={'nome_exibicao': departamento.nome_exibicao, 'ativo': True},
                    )

                dept_financeiro, _ = DepartamentoFinanceiro.objects.get_or_create(
                    igreja=igreja_contexto,
                    codigo_interno=codigo,
                    defaults={
                        'nome_exibicao': departamento.nome_exibicao,
                        'tipo_departamento': DepartamentoFinanceiro.TIPO_PADRAO
                        if departamento.tipo_departamento == Departamento.TIPO_PADRAO
                        else DepartamentoFinanceiro.TIPO_PERSONALIZADO,
                        'ordem_exibicao': departamento.ordem_exibicao,
                        'ativo': True,
                        'departamento': departamento,
                        'fundo_departamental': fundo_departamental,
                    },
                )

                dept_financeiro.nome_exibicao = departamento.nome_exibicao
                dept_financeiro.departamento = departamento
                dept_financeiro.ordem_exibicao = departamento.ordem_exibicao
                dept_financeiro.tipo_departamento = (
                    DepartamentoFinanceiro.TIPO_PADRAO
                    if departamento.tipo_departamento == Departamento.TIPO_PADRAO
                    else DepartamentoFinanceiro.TIPO_PERSONALIZADO
                )
                dept_financeiro.fundo_departamental = fundo_departamental
                dept_financeiro.ativo = habilitar_financeiro
                dept_financeiro.save()

                if caixa_padrao_id:
                    caixa_padrao = ContaBancaria.objects.filter(pk=caixa_padrao_id, igreja=igreja_contexto).first()
                    if caixa_padrao:
                        DepartamentoCaixa.objects.filter(
                            departamento=dept_financeiro,
                            is_padrao=True,
                        ).update(is_padrao=False)

                        vinculo_caixa, _ = DepartamentoCaixa.objects.get_or_create(
                            departamento=dept_financeiro,
                            conta_bancaria=caixa_padrao,
                            defaults={'is_padrao': True, 'ativo': True},
                        )
                        if not vinculo_caixa.ativo or not vinculo_caixa.is_padrao:
                            vinculo_caixa.ativo = True
                            vinculo_caixa.is_padrao = True
                            vinculo_caixa.save(update_fields=['ativo', 'is_padrao'])
                    else:
                        messages.warning(request, 'Caixa padrao informado nao pertence a igreja em contexto.')
                elif request.POST.get('limpar_caixa_padrao') == 'on':
                    DepartamentoCaixa.objects.filter(
                        departamento=dept_financeiro,
                        is_padrao=True,
                    ).update(is_padrao=False)

                politica, _ = PoliticaDepartamentoFinanceiro.objects.get_or_create(
                    departamento=dept_financeiro,
                    defaults={
                        'exige_nota_fiscal': False,
                        'exige_envio_contabilidade': False,
                        'permite_prestacao_local_simplificada': True,
                        'exige_aprovacao_para_saida': False,
                    },
                )

                politica.exige_nota_fiscal = request.POST.get('exige_nota_fiscal') == 'on'
                politica.exige_envio_contabilidade = request.POST.get('exige_envio_contabilidade') == 'on'
                politica.permite_prestacao_local_simplificada = request.POST.get('permite_prestacao_local_simplificada') == 'on'
                politica.exige_aprovacao_para_saida = request.POST.get('exige_aprovacao_para_saida') == 'on'
                politica.save()

                status = 'habilitada' if habilitar_financeiro else 'desabilitada'
                messages.success(
                    request,
                    f'Configuracao financeira do departamento "{departamento.nome_exibicao}" {status} com sucesso.',
                )

        return redirect(f"{reverse('configuracao:gestao_departamentos')}?igreja_id={igreja_contexto.id}")

    departamentos = list(
        Departamento.objects.filter(igreja=igreja_contexto)
        .exclude(classificacao=Departamento.CLASSIFICACAO_CONTEXTO_FINANCEIRO_SISTEMA)
        .prefetch_related('capacidades')
        .order_by('-ativo', 'ordem_exibicao', 'nome_exibicao')
    )
    departamentos_ministeriais_disponiveis = DepartamentoMinisterial.objects.filter(
        ministerio=igreja_contexto.ministerio,
        ativo=True,
    ).exclude(codigo__in=['LOCAL', 'EVENTOS']).exclude(
        pk__in=Departamento.objects.filter(
            igreja=igreja_contexto,
            departamento_ministerial__isnull=False,
        ).values('departamento_ministerial_id')
    ).order_by('ordem', 'nome')
    financeiros_qs = DepartamentoFinanceiro.objects.filter(igreja=igreja_contexto).select_related('departamento', 'politica')
    financeiros_map = {item.departamento_id: item for item in financeiros_qs if item.departamento_id}

    vinculos_equipe_qs = DepartamentoVinculo.objects.filter(
        departamento__in=departamentos,
        data_fim__isnull=True,
    ).select_related('membro', 'cargo').order_by('membro__nome')
    vinculos_equipe_map = {}
    for vinculo_equipe in vinculos_equipe_qs:
        vinculos_equipe_map.setdefault(vinculo_equipe.departamento_id, []).append(vinculo_equipe)

    contas_bancarias_disponiveis = list(
        ContaBancaria.objects.filter(igreja=igreja_contexto).order_by('nome_identificacao')
    )
    vinculos_caixa_qs = DepartamentoCaixa.objects.filter(
        departamento__igreja=igreja_contexto,
        ativo=True,
    ).select_related('conta_bancaria', 'departamento')

    caixas_por_departamento = {}
    caixa_padrao_por_departamento = {}
    for vinculo in vinculos_caixa_qs:
        caixas_por_departamento.setdefault(vinculo.departamento_id, []).append(vinculo)
        if vinculo.is_padrao:
            caixa_padrao_por_departamento[vinculo.departamento_id] = vinculo.conta_bancaria_id

    departamentos_detalhados = []
    departamentos_sem_movimentacao_recente = 0
    for departamento in departamentos:
        capacidades_ativas = {
            capacidade.capacidade
            for capacidade in departamento.capacidades.all()
            if capacidade.ativa
        }
        departamento_financeiro = financeiros_map.get(departamento.id)
        departamento_financeiro_id = departamento_financeiro.id if departamento_financeiro else None
        pendencias_aprovacao_count = 0
        pendencias_aprovacao_total = None
        receitas_total = Decimal('0')
        despesas_total = Decimal('0')
        saldo_departamento = Decimal('0')
        fechamentos_count = 0
        ultimo_fechamento = None
        fechamentos_igreja_count = 0
        ultimo_fechamento_igreja = None
        ultima_movimentacao_em = None
        status_saude = 'neutro'
        status_saude_label = 'Sem financeiro ativo'
        fechamentos_igreja_qs = FechamentoCaixa.objects.filter(igreja=igreja_contexto)
        fechamentos_igreja_count = fechamentos_igreja_qs.count()
        ultimo_fechamento_igreja = fechamentos_igreja_qs.order_by('-data_fechamento').first()
        if departamento_financeiro and departamento_financeiro.fundo_departamental_id:
            receitas_qs = Receitas.objects.filter(
                igreja=igreja_contexto,
                fundo_departamental=departamento_financeiro.fundo_departamental,
            )
            despesas_qs = Despesas.objects.filter(
                igreja=igreja_contexto,
                fundo_departamental=departamento_financeiro.fundo_departamental,
            )
            pendencias_qs = Despesas.objects.filter(
                igreja=igreja_contexto,
                fundo_departamental=departamento_financeiro.fundo_departamental,
                fechado=False,
                aprovacao_status=Despesas.APROVACAO_PENDENTE,
            )
            pendencias_aprovacao_count = pendencias_qs.count()
            pendencias_aprovacao_total = pendencias_qs.aggregate(total=Sum('valor'))['total'] or Decimal('0')
            receitas_total = receitas_qs.aggregate(total=Sum('valor'))['total'] or Decimal('0')
            despesas_total = despesas_qs.aggregate(total=Sum('valor'))['total'] or Decimal('0')
            saldo_departamento = receitas_total - despesas_total
            fechamentos_qs = FechamentoCaixa.objects.filter(
                igreja=igreja_contexto,
                fundo_departamental=departamento_financeiro.fundo_departamental,
            )
            fechamentos_count = fechamentos_qs.count()
            ultimo_fechamento = fechamentos_qs.order_by('-data_fechamento').first()
            ultima_receita = receitas_qs.order_by('-data', '-id').first()
            ultima_despesa = despesas_qs.order_by('-data', '-id').first()
            datas_movimentacao = [item.data for item in [ultima_receita, ultima_despesa] if item and item.data]
            ultima_movimentacao_em = max(datas_movimentacao) if datas_movimentacao else None

            hoje_contexto = date.today()
            if pendencias_aprovacao_count > 0:
                status_saude = 'critico'
                status_saude_label = 'Crítico'
            elif ultima_movimentacao_em and ultima_movimentacao_em < (hoje_contexto - timedelta(days=60)):
                status_saude = 'atencao'
                status_saude_label = 'Atenção'
                departamentos_sem_movimentacao_recente += 1
            elif ultima_movimentacao_em:
                status_saude = 'saudavel'
                status_saude_label = 'Saudável'
            else:
                status_saude = 'atencao'
                status_saude_label = 'Sem movimentação'
                departamentos_sem_movimentacao_recente += 1
        departamentos_detalhados.append(
            {
                'departamento': departamento,
                'capacidades_ativas': capacidades_ativas,
                'departamento_financeiro': departamento_financeiro,
                'caixas_vinculados': caixas_por_departamento.get(departamento_financeiro_id, []),
                'caixa_padrao_id': caixa_padrao_por_departamento.get(departamento_financeiro_id),
                'pendencias_aprovacao_count': pendencias_aprovacao_count,
                'pendencias_aprovacao_total': pendencias_aprovacao_total,
                'receitas_total': receitas_total,
                'despesas_total': despesas_total,
                'saldo_departamento': saldo_departamento,
                'fechamentos_count': fechamentos_count,
                'ultimo_fechamento': ultimo_fechamento,
                'fechamentos_igreja_count': fechamentos_igreja_count,
                'ultimo_fechamento_igreja': ultimo_fechamento_igreja,
                'ultima_movimentacao_em': ultima_movimentacao_em,
                'status_saude': status_saude,
                'status_saude_label': status_saude_label,
                'vinculos_equipe_ativos': vinculos_equipe_map.get(departamento.id, []),
            }
        )

    context = {
        'ministerio': ministerio,
        'igrejas_disponiveis': allowed_churches.order_by('nome_igreja'),
        'igreja_contexto': igreja_contexto,
        'departamentos_detalhados': departamentos_detalhados,
        'departamento_form': DepartamentoForm(igreja=igreja_contexto),
        'contas_bancarias_disponiveis': contas_bancarias_disponiveis,
        'departamentos_sem_movimentacao_recente': departamentos_sem_movimentacao_recente,
        'departamentos_ministeriais_disponiveis': departamentos_ministeriais_disponiveis,
        'pode_gerir_financeiro_departamentos': pode_gerir_financeiro_departamentos,
        'pode_operar_equipe_departamento': pode_operar_equipe_departamento,
        'departamento_vinculo_form': DepartamentoVinculoForm(igreja=igreja_contexto),
        'pode_acessar_pessoas': user_can_access_page(request.user, 'dashboard_secretaria', request=request, igreja=igreja_contexto),
        'pode_acessar_agenda': user_can_access_page(request.user, 'agenda', request=request, igreja=igreja_contexto),
        'pode_acessar_eventos': user_can_access_page(request.user, 'eventos', request=request, igreja=igreja_contexto),
        'pode_acessar_comunicacao': user_can_access_page(request.user, 'comunicacao', request=request, igreja=igreja_contexto),
        'pode_acessar_financeiro': user_can_access_page(request.user, 'financeiro', request=request, igreja=igreja_contexto),
    }
    return render(request, 'configuracao/departamentos/gestao_departamentos.html', context)


@login_required
@admin_ministerio_required
@contexto_ministerial_required()
def adicionar_igreja(request):
    """ Cria uma nova igreja para a ministério do usuário. """
    ministerio = get_ministerio_or_error(request)

    if request.method == 'POST' and not ministerio_pode_criar_igreja(ministerio):
        plano = obter_plano_efetivo_ministerio(ministerio)
        limite = plano.limite_igrejas if plano else 1
        messages.error(request, f"Limite de igrejas do seu plano foi atingido ({limite}). Faça upgrade para adicionar mais igrejas.")
        return redirect('configuracao:gerenciar_assinatura')

    if request.method == 'POST':
        form = IgrejaForm(request.POST)
        if form.is_valid():
            igreja = form.save(commit=False)
            igreja.ministerio = ministerio # Associa ao ministério do usuário
            igreja.save()
            
            # Verificar se é a primeira igreja deste ministério
            total_igrejas = Igreja.objects.filter(ministerio=ministerio).count()
            
            if total_igrejas == 1:
                # Primeira igreja: redirecionar para cadastro de membro
                messages.success(request, f'✅ Igreja "{igreja.nome_igreja}" criada com sucesso! Agora cadastre seu primeiro membro para começar a usar o sistema.')
                return redirect('secretaria:cadastrar_membro')
            else:
                # Igrejas subsequentes: volta para lista
                messages.success(request, f'Igreja "{igreja.nome_igreja}" adicionada com sucesso!')
                return redirect('configuracao:lista_igrejas')
        else:
            messages.error(request, 'Por favor, corrija os erros no formulário.')
            # print("ERROS NO FORMULÁRIO:", form.errors.as_json()) # Removido para produção
    else:
        form = IgrejaForm()

    context = {
        'form': form,
        'ministerio': ministerio,
        'titulo_pagina': 'Adicionar Nova Igreja',
    }
    return render(request, 'configuracao/igrejas/form_igreja.html', context)

@login_required
@admin_ministerio_required
@contexto_ministerial_required()
def excluir_igreja(request, igreja_id):
    """ Exclui uma igreja (requer POST e confirmação). """
    pk = igreja_id
    ministerio = get_ministerio_or_error(request)
    igreja = get_object_or_404(Igreja, pk=pk, ministerio=ministerio)

    def _tem_dependencias_operacionais(igreja_obj):
        return (
            igreja_obj.membros.exists() or
            igreja_obj.receitas.exists() or
            igreja_obj.despesas.exists() or
            igreja_obj.contas_a_pagar_financeiro.exists() or
            igreja_obj.fechamentos_caixa.exists()
        )

    # --- VERIFICAÇÃO IMPORTANTE: Impedir exclusão se tiver dependências ---
    # Verificar se há membros, receitas, despesas, contas a pagar, etc. associados
    if _tem_dependencias_operacionais(igreja):
        messages.error(request, f'Não é possível excluir a igreja "{igreja.nome_igreja}", pois ela possui membros ou registros financeiros associados.')
        return redirect('configuracao:lista_igrejas')

    from configuracao.services_estrutura_igrejas import issues_exclusao_igreja
    issues_sub = issues_exclusao_igreja(igreja)
    if issues_sub:
        for msg in issues_sub:
            messages.error(request, msg)
        return redirect('configuracao:lista_igrejas')
    # --- FIM DA VERIFICAÇÃO ---

    if request.method == 'POST':
        try:
            with transaction.atomic():
                ministerio = bloquear_ministerio_capacidade(pk=ministerio.pk)
                igreja = get_object_or_404(Igreja, pk=pk, ministerio=ministerio)
                if _tem_dependencias_operacionais(igreja):
                    messages.error(request, f'Não é possível excluir a igreja "{igreja.nome_igreja}", pois ela possui membros ou registros financeiros associados.')
                    return redirect('configuracao:lista_igrejas')
                issues_sub = issues_exclusao_igreja(igreja)
                if issues_sub:
                    for msg in issues_sub:
                        messages.error(request, msg)
                    return redirect('configuracao:lista_igrejas')
                nome_igreja = igreja.nome_igreja
                igreja.delete()
            messages.success(request, f'Igreja "{nome_igreja}" excluída com sucesso!')
        except Exception as e:
            logger.exception(f"Erro ao excluir igreja {pk} para ministério {ministerio.id}")
            messages.error(request, f'Erro ao excluir igreja: {e}')
        return redirect('configuracao:lista_igrejas')
    else:
        # GET: Mostrar página de confirmação
        context = {'igreja': igreja, 'ministerio': ministerio}
        return render(request, 'configuracao/igrejas/confirmar_excluir_igreja.html', context)



# ==================================================
# ========= JORNADAS - PRIMEIRA META (ESTRUTURA) =========
# ==================================================
def _versao_identificacao_implantacao(ministerio):
    dt = ministerio.jornada_implantacao_atualizada_em
    return dt.isoformat() if dt else ''


def _label_choice(field_name, value):
    for k, label in Ministerio._meta.get_field(field_name).choices:
        if k == value:
            return label
    return ''


def _contexto_jornada_estrutura(request, ministerio, avaliacao, resumo, pendencias, motivos_bloqueio, pode_ir_secretaria, proxima_url_secretaria, url_gestao_ministerio, igreja_ativa_e_sede_ou_independente, pode_identificar_implantacao, *, resposta_selecionada='', mostrar_confirmacao=False):
    return {
        'ministerio': ministerio,
        'avaliacao': avaliacao,
        'resumo': resumo,
        'pendencias': pendencias,
        'motivos_bloqueio': motivos_bloqueio,
        'resposta_selecionada': resposta_selecionada,
        'mostrar_confirmacao': mostrar_confirmacao,
        'pode_ir_secretaria': pode_ir_secretaria,
        'proxima_url_secretaria': proxima_url_secretaria,
        'url_gestao_ministerio': url_gestao_ministerio,
        'igreja_ativa_e_sede_ou_independente': igreja_ativa_e_sede_ou_independente,
        'ja_concluida': bool(ministerio.jornada_estrutura_organizada_em),
        'pode_identificar_implantacao': pode_identificar_implantacao,
        'funcao_declarada_atual': ministerio.jornada_implantacao_funcao,
        'conduz_implantacao_atual': ministerio.jornada_implantacao_conduz,
        'funcao_declarada_choices': Ministerio._meta.get_field('jornada_implantacao_funcao').choices,
        'conduz_implantacao_choices': Ministerio._meta.get_field('jornada_implantacao_conduz').choices,
        'implantacao_identificada': bool(ministerio.jornada_implantacao_funcao and ministerio.jornada_implantacao_conduz),
        'implantacao_registrada_por': ministerio.jornada_implantacao_registrada_por,
        'implantacao_versao': _versao_identificacao_implantacao(ministerio),
        'funcao_persistida_label': _label_choice('jornada_implantacao_funcao', ministerio.jornada_implantacao_funcao),
        'conduz_persistida_label': _label_choice('jornada_implantacao_conduz', ministerio.jornada_implantacao_conduz),
        'funcao_digitada_label': '',
        'conduz_digitada_label': '',
        'destino_original': '',
    }


@login_required
@contexto_ministerial_required()
def jornada_estrutura_igreja(request):
    '''Primeira meta das Jornadas: Organize a estrutura da sua igreja.'''
    from django.utils import timezone
    from configuracao.services_estrutura_igrejas import avaliar_estrutura_para_jornada

    if not is_admin_ministerio(request.user):
        messages.error(request, 'Apenas o Administrador do Ministério pode acessar esta etapa das Jornadas.')
        return redirect('secretaria:dashboard')

    ministerio = get_ministerio_or_error(request)
    avaliacao = avaliar_estrutura_para_jornada(ministerio)
    resumo = avaliacao['resumo']
    pendencias = avaliacao['pendencias']
    motivos_bloqueio = avaliacao['motivos_bloqueio']

    estrutura_confirmada_independente = bool(ministerio.jornada_estrutura_organizada_em) and resumo.get('tipo') == 'independente' and not pendencias
    pode_identificar_implantacao = estrutura_confirmada_independente

    # Próximo passo: Secretaria só quando igreja ativa for Sede/Independente e autorizada pelo destino.
    igreja_contexto = getattr(request, 'igreja_ativa', None)
    pode_ir_secretaria = False
    proxima_url_secretaria = None
    url_gestao_ministerio = reverse('configuracao:lista_igrejas')
    igreja_ativa_id_sessao = request.session.get('igreja_ativa_id')
    igreja_ativa_valida = bool(
        igreja_ativa_id_sessao
        and Igreja.objects.filter(pk=igreja_ativa_id_sessao, ministerio_id=ministerio.id).exists()
    )
    tipo_igreja_ativa = (getattr(igreja_contexto, 'tipo_igreja', '') or '').lower() if igreja_contexto else ''
    igreja_ativa_e_sede_ou_independente = tipo_igreja_ativa in ('sede', 'independente')
    if (
        igreja_contexto
        and getattr(igreja_contexto, 'ministerio_id', None) == ministerio.id
        and igreja_ativa_id_sessao == igreja_contexto.pk
        and igreja_ativa_valida
        and igreja_ativa_e_sede_ou_independente
    ):
        # mesma autorização do destino (atuação + igreja ativa + módulo/página)
        try:
            from contas.contexto_atuacao_enforcement import AcessoComContexto, avaliar_acesso_com_contexto
            decisao_secretaria = avaliar_acesso_com_contexto(request, 'dashboard_secretaria')
            if decisao_secretaria is AcessoComContexto.PERMITIDO:
                pode_ir_secretaria = True
                proxima_url_secretaria = reverse('secretaria:dashboard')
        except Exception:
            pode_ir_secretaria = False

    if request.method == 'POST':
        acoes = request.POST.getlist('acao')
        acao = (request.POST.get('acao') or '').strip()
        if 'manter_registro_implantacao_atual' in acoes:
            acao = 'manter_registro_implantacao_atual'
        if acao in ('salvar_identificacao_implantacao', 'manter_registro_implantacao_atual'):
            if not pode_identificar_implantacao:
                messages.error(request, 'Esta etapa está disponível apenas para Igreja Independente com estrutura confirmada.')
                return redirect('configuracao:jornada_estrutura_igreja')
            if acao == 'manter_registro_implantacao_atual':
                messages.info(request, 'Nenhuma alteração foi salva. O registro atual foi mantido.')
                return redirect('configuracao:jornada_estrutura_igreja')

            funcao = (request.POST.get('funcao_declarada') or '').strip()
            conduz = (request.POST.get('conduz_implantacao') or '').strip()
            versao_vista = (request.POST.get('versao_vista') or '').strip()
            destino_original = (
                request.POST.get('destino')
                or request.POST.get('destino_original')
                or 'continuar'
            ).strip()
            if destino_original not in ('convidar', 'continuar'):
                destino_original = 'continuar'
            funcoes_validas = {k for k, _ in Ministerio._meta.get_field('jornada_implantacao_funcao').choices}
            conduz_validos = {k for k, _ in Ministerio._meta.get_field('jornada_implantacao_conduz').choices}
            if funcao not in funcoes_validas or conduz not in conduz_validos:
                messages.error(request, 'Selecione sua função declarada e informe se você vai conduzir a implantação.')
                return redirect('configuracao:jornada_estrutura_igreja')

            with transaction.atomic():
                ministerio_locked = Ministerio.objects.select_for_update().get(pk=ministerio.pk)
                avaliacao_atual = avaliar_estrutura_para_jornada(ministerio_locked)
                resumo_atual = avaliacao_atual['resumo']
                pendencias_atual = avaliacao_atual['pendencias']
                pode_identificar_implantacao_atual = bool(ministerio_locked.jornada_estrutura_organizada_em) and resumo_atual.get('tipo') == 'independente' and not pendencias_atual
                if not pode_identificar_implantacao_atual:
                    messages.error(request, 'Esta etapa está disponível apenas para Igreja Independente com estrutura confirmada.')
                    return redirect('configuracao:jornada_estrutura_igreja')

                versao_atual = _versao_identificacao_implantacao(ministerio_locked)
                registro_existente = bool(ministerio_locked.jornada_implantacao_funcao and ministerio_locked.jornada_implantacao_conduz)
                autor_anterior = ministerio_locked.jornada_implantacao_registrada_por
                autor_anterior_id = getattr(autor_anterior, 'pk', None)
                autor_nome = ''
                if autor_anterior_id:
                    autor_nome = autor_anterior.get_full_name().strip() or autor_anterior.get_username()
                elif registro_existente:
                    autor_nome = 'um administrador anterior (não identificado)'

                def _render_conflito(msg, *, exigir_confirmacao=False, conflito_versao=False):
                    messages.warning(request, msg)
                    contexto_sub = _contexto_jornada_estrutura(request, ministerio_locked, avaliacao_atual, resumo_atual, pendencias_atual, avaliacao_atual['motivos_bloqueio'], pode_ir_secretaria, proxima_url_secretaria, url_gestao_ministerio, igreja_ativa_e_sede_ou_independente, pode_identificar_implantacao_atual)
                    contexto_sub.update({
                        'funcao_declarada_atual': funcao,
                        'conduz_implantacao_atual': conduz,
                        'funcao_digitada_label': _label_choice('jornada_implantacao_funcao', funcao),
                        'conduz_digitada_label': _label_choice('jornada_implantacao_conduz', conduz),
                        'confirmar_substituicao_identificacao': exigir_confirmacao,
                        'autor_registro_anterior': autor_nome,
                        'implantacao_versao': versao_atual,
                        'conflito_versao_identificacao': conflito_versao,
                        'destino_original': destino_original,
                    })
                    return render(request, 'configuracao/jornadas/estrutura_igreja.html', contexto_sub)

                if versao_vista != versao_atual:
                    return _render_conflito(
                        'Esta declaração foi atualizada enquanto você revisava. O registro atual foi preservado; confira abaixo o que está registrado e a resposta que você digitou antes de decidir.',
                        conflito_versao=True,
                    )

                eh_outro_autor = registro_existente and (autor_anterior_id != request.user.pk)
                confirmou_substituicao = request.POST.get('confirmar_substituicao') == '1'
                if eh_outro_autor and not confirmou_substituicao:
                    return _render_conflito(
                        f'Esta declaração já foi registrada por {autor_nome}. Revise os dados e confirme a atualização explícita para substituí-la.',
                        exigir_confirmacao=True,
                    )

                agora = timezone.now()
                atual_em = ministerio_locked.jornada_implantacao_atualizada_em
                if atual_em and agora <= atual_em:
                    agora = atual_em + timedelta(microseconds=1)

                ministerio_locked.jornada_implantacao_funcao = funcao
                ministerio_locked.jornada_implantacao_conduz = conduz
                ministerio_locked.jornada_implantacao_atualizada_em = agora
                ministerio_locked.jornada_implantacao_registrada_por = request.user
                ministerio_locked.save(update_fields=['jornada_implantacao_funcao', 'jornada_implantacao_conduz', 'jornada_implantacao_atualizada_em', 'jornada_implantacao_registrada_por'])

            if destino_original == 'convidar':
                messages.success(request, 'Identificação registrada. Você pode convidar alguém agora. O acesso só será liberado após atribuição por gestor autorizado.')
                return redirect('contas:enviar_convite')
            messages.success(request, 'Identificação registrada. Você pode revisar esta resposta quando precisar.')
            return redirect('configuracao:jornada_estrutura_igreja')

        resposta = (request.POST.get('resposta') or '').strip()
        confirmar = request.POST.get('confirmar') == '1'

        if resposta == 'parte_de_ministerio':
            # Terceira opção: orientar fluxo de vínculo autorizado existente; manter pendente.
            messages.info(
                request,
                'Esta igreja faz parte de um ministério existente. Solicite ao Administrador do Ministério da rede um convite/vínculo para a unidade correta. '
                'Enquanto o vínculo não for autorizado, esta meta permanece pendente.'
            )
            return redirect('configuracao:jornada_estrutura_igreja')

        if resposta not in ('independente', 'sede'):
            messages.error(request, 'Selecione uma opção para continuar.')
            return redirect('configuracao:jornada_estrutura_igreja')

        if not confirmar:
            # mostra resumo antes da confirmação (re-render com seleção)
            context = {
                'ministerio': ministerio,
                'avaliacao': avaliacao,
                'resumo': resumo,
                'pendencias': pendencias,
                'motivos_bloqueio': motivos_bloqueio,
                'resposta_selecionada': resposta,
                'mostrar_confirmacao': True,
                'pode_ir_secretaria': pode_ir_secretaria,
                'proxima_url_secretaria': proxima_url_secretaria,
                'url_gestao_ministerio': url_gestao_ministerio,
                'igreja_ativa_e_sede_ou_independente': igreja_ativa_e_sede_ou_independente,
                'ja_concluida': bool(ministerio.jornada_estrutura_organizada_em),
                'pode_identificar_implantacao': pode_identificar_implantacao,
                'funcao_declarada_atual': ministerio.jornada_implantacao_funcao,
                'conduz_implantacao_atual': ministerio.jornada_implantacao_conduz,
                'funcao_declarada_choices': Ministerio._meta.get_field('jornada_implantacao_funcao').choices,
                'conduz_implantacao_choices': Ministerio._meta.get_field('jornada_implantacao_conduz').choices,
                'implantacao_identificada': bool(ministerio.jornada_implantacao_funcao and ministerio.jornada_implantacao_conduz),
            }
            return render(request, 'configuracao/jornadas/estrutura_igreja.html', context)

        # Confirmação: revalidar no servidor estrutura, ministério e permissão do usuário.
        with transaction.atomic():
            ministerio_locked = Ministerio.objects.select_for_update().get(pk=ministerio.pk)
            # permissão (admin ministerio) já checada; contexto ministerial já resolvido
            avaliacao_atual = avaliar_estrutura_para_jornada(ministerio_locked)
            resumo_atual = avaliacao_atual['resumo']
            pendencias_atual = avaliacao_atual['pendencias']

            if resposta == 'independente':
                if not avaliacao_atual['pode_confirmar_independente']:
                    messages.error(request, 'Não foi possível confirmar como igreja independente. Revise a estrutura antes de concluir.')
                    context = {
                        'ministerio': ministerio_locked,
                        'avaliacao': avaliacao_atual,
                        'resumo': resumo_atual,
                        'pendencias': pendencias_atual,
                        'motivos_bloqueio': avaliacao_atual['motivos_bloqueio'],
                        'resposta_selecionada': resposta,
                        'mostrar_confirmacao': True,
                        'pode_ir_secretaria': pode_ir_secretaria,
                        'proxima_url_secretaria': proxima_url_secretaria,
                        'url_gestao_ministerio': url_gestao_ministerio,
                        'ja_concluida': bool(ministerio_locked.jornada_estrutura_organizada_em),
                    }
                    return render(request, 'configuracao/jornadas/estrutura_igreja.html', context, status=400)
            elif resposta == 'sede':
                if not avaliacao_atual['pode_confirmar_rede']:
                    messages.error(request, 'Não foi possível confirmar a estrutura do ministério. Revise os vínculos antes de concluir.')
                    context = {
                        'ministerio': ministerio_locked,
                        'avaliacao': avaliacao_atual,
                        'resumo': resumo_atual,
                        'pendencias': pendencias_atual,
                        'motivos_bloqueio': avaliacao_atual['motivos_bloqueio'],
                        'resposta_selecionada': resposta,
                        'mostrar_confirmacao': True,
                        'pode_ir_secretaria': pode_ir_secretaria,
                        'proxima_url_secretaria': proxima_url_secretaria,
                        'url_gestao_ministerio': url_gestao_ministerio,
                        'ja_concluida': bool(ministerio_locked.jornada_estrutura_organizada_em),
                    }
                    return render(request, 'configuracao/jornadas/estrutura_igreja.html', context, status=400)

            # idempotente
            if not ministerio_locked.jornada_estrutura_organizada_em:
                ministerio_locked.jornada_estrutura_organizada_em = timezone.now()
                ministerio_locked.save(update_fields=['jornada_estrutura_organizada_em'])

        messages.success(request, 'Estrutura confirmada. Esta meta foi concluída para o ministério.')
        return redirect('configuracao:jornada_estrutura_igreja')

    context = {
        'ministerio': ministerio,
        'avaliacao': avaliacao,
        'resumo': resumo,
        'pendencias': pendencias,
        'motivos_bloqueio': motivos_bloqueio,
        'resposta_selecionada': request.GET.get('resposta', ''),
        'mostrar_confirmacao': request.GET.get('confirmar') == '1',
        'pode_ir_secretaria': pode_ir_secretaria,
        'proxima_url_secretaria': proxima_url_secretaria,
        'url_gestao_ministerio': url_gestao_ministerio,
        'ja_concluida': bool(ministerio.jornada_estrutura_organizada_em),
        'pode_identificar_implantacao': pode_identificar_implantacao,
        'funcao_declarada_atual': ministerio.jornada_implantacao_funcao,
        'conduz_implantacao_atual': ministerio.jornada_implantacao_conduz,
        'funcao_declarada_choices': Ministerio._meta.get_field('jornada_implantacao_funcao').choices,
        'conduz_implantacao_choices': Ministerio._meta.get_field('jornada_implantacao_conduz').choices,
        'implantacao_identificada': bool(ministerio.jornada_implantacao_funcao and ministerio.jornada_implantacao_conduz),
        'implantacao_registrada_por': ministerio.jornada_implantacao_registrada_por,
        'implantacao_versao': _versao_identificacao_implantacao(ministerio),
        'confirmar_substituicao_identificacao': False,
        'autor_registro_anterior': '',
        'conflito_versao_identificacao': False,
    }
    return render(request, 'configuracao/jornadas/estrutura_igreja.html', context)

# ========= FIM: VIEWS PARA GERENCIAR IGREJAS =========
# ==================================================

# configuracao/views.py
# ... (imports e views existentes) ...

# ====================================================
# ========= INÍCIO: VIEWS PARA MEU MINISTÉRIO =========
# ====================================================

@login_required
@contexto_ministerial_required(ADMIN_SECRETARIA_MINISTERIAL)
def detalhes_ministerio(request):
    """ Exibe os detalhes do ministério do usuário logado. """
    # A função get_ministerio_or_error já busca a ministério correta
    # e trata os casos de erro (não logado, superuser, sem perfil, sem org)
    ministerio = get_ministerio_or_error(request)
    try:
        aba_ativa = request.POST.get('aba_ativa') or request.GET.get('aba') or 'dados'
        can_edit_logos = is_admin_ministerio(request.user)
        can_edit_carteirinha = is_admin_ministerio(request.user)
        logos_form = MinisterioLogosForm(instance=ministerio)
        carteirinha_form = MinisterioCarteirinhaPoliticaForm(instance=ministerio)

        if request.method == 'POST' and request.POST.get('aba_ativa') == 'logos':
            if not can_edit_logos:
                messages.error(request, 'Você não tem permissão para alterar os logos do ministério.')
                return redirect('configuracao:detalhes_ministerio')

            logos_form = MinisterioLogosForm(request.POST, request.FILES, instance=ministerio)
            if logos_form.is_valid():
                logos_form.save()
                messages.success(request, 'Logos de marketing atualizados com sucesso!')
                return redirect('configuracao:detalhes_ministerio')
            messages.error(request, 'Não foi possível salvar os logos. Revise os campos e tente novamente.')
            aba_ativa = 'logos'

        if request.method == 'POST' and request.POST.get('aba_ativa') == 'carteirinha':
            if not can_edit_carteirinha:
                messages.error(request, 'Você não tem permissão para alterar as políticas da carteirinha.')
                return redirect('configuracao:detalhes_ministerio')

            carteirinha_form = MinisterioCarteirinhaPoliticaForm(request.POST, instance=ministerio)
            if carteirinha_form.is_valid():
                carteirinha_form.save()
                messages.success(request, 'Política de emissão da carteirinha atualizada com sucesso!')
                return redirect('configuracao:detalhes_ministerio')
            messages.error(request, 'Não foi possível salvar a política da carteirinha. Revise os campos e tente novamente.')
            aba_ativa = 'carteirinha'

        context = {
            'ministerio': ministerio,
            'logos_form': logos_form,
            'can_edit_logos': can_edit_logos,
            'carteirinha_form': carteirinha_form,
            'can_edit_carteirinha': can_edit_carteirinha,
            'url_personalizar_carteirinha': reverse('configuracao:carteirinha_ministerio'),
            'aba_ativa': aba_ativa,
        }
        return render(request, 'configuracao/ministerio/detalhes_ministerio.html', context)
    except Exception as e:
        # Captura erro inesperado ao renderizar (menos provável aqui)
        logger.exception(f"Erro ao exibir detalhes do ministério {ministerio.id}")
        messages.error(request, f"Ocorreu um erro ao carregar os detalhes do ministério: {e}")
        return redirect('secretaria:dashboard') # Redireciona para o dashboard principal

# View para editar (a implementar depois)
# @login_required
# --- NOVA VIEW ---
@login_required
@admin_ministerio_required
@contexto_ministerial_required()
def editar_ministerio(request):
    """ Permite ao Admin do Minist. editar os dados da sua própria ministério. """
    ministerio = get_ministerio_or_error(request) # Pega a ministério do usuário
    if request.method == 'POST':
        try:
            with transaction.atomic():
                ministerio = bloquear_ministerio_capacidade(pk=ministerio.pk)
                form = MinisterioEditForm(request.POST, request.FILES, instance=ministerio)
                if form.is_valid():
                    form.save()
                    messages.success(request, 'Dados do ministério atualizados com sucesso!')
                    # Redireciona de volta para a página de detalhes
                    return redirect('configuracao:detalhes_ministerio')
                else:
                    messages.error(request, 'Por favor, corrija os erros no formulário.')
        except Exception as e:
            logger.exception(f"Erro ao salvar ministério {ministerio.id}")
            messages.error(request, f'Erro ao salvar dados do ministério: {e}')
            form = MinisterioEditForm(request.POST, request.FILES, instance=ministerio)
    else:
        # GET: Exibe o formulário preenchido com os dados atuais
        form = MinisterioEditForm(instance=ministerio)

    context = {
        'form': form,
        'ministerio': ministerio,
        'titulo_pagina': f'Editar Ministério: {ministerio.nome_fantasia}'
    }
    # Criaremos um novo template para este formulário
    return render(request, 'configuracao/ministerio/form_ministerio.html', context)
# --- FIM NOVA VIEW ---


@login_required
@verificar_assinatura_valida
def carteirinha_ministerio(request):
    from secretaria.views.carteirinha import _render_carteirinha_premium
    from secretaria.utils import is_secretaria_leader

    if not is_secretaria_leader(request.user):
        messages.error(request, 'Apenas Presidencia ou Secretaria Ministerial podem personalizar carteirinhas.')
        return redirect('secretaria:dashboard')

    resposta = resposta_contexto_ministerial(request, ADMIN_SECRETARIA_MINISTERIAL)
    if resposta is not None:
        return resposta

    return _render_carteirinha_premium(request)


@login_required
@verificar_assinatura_valida
def centro_ministerial(request):
    """
    Dashboard premium do ministério com visão consolidada para presidência/admin.
    """
    from django.db.models import Count, Q, Sum
    from django.core.exceptions import PermissionDenied
    from django.shortcuts import redirect
    from django.utils import timezone
    from contas.contexto_atuacao_enforcement import (
        AcessoComContexto,
        restringir_acesso_com_contexto,
    )
    from secretaria.utils import is_secretaria_leader

    if not (is_admin_ministerio(request.user) or is_secretaria_leader(request.user)):
        messages.error(request, 'Acesso restrito a Presidencia, Secretaria Ministerial ou Admin do Ministerio.')
        return redirect('secretaria:dashboard')

    decisao_contexto = restringir_acesso_com_contexto(request, 'centro_ministerial')
    if (
        decisao_contexto is AcessoComContexto.SEM_CONTEXTO
        and request.method in ('GET', 'HEAD')
    ):
        return redirect('contas:contexto_atuacao')
    if decisao_contexto is not AcessoComContexto.PERMITIDO:
        raise PermissionDenied("A atuação ativa não permite acessar o Centro Ministerial.")

    ministerio = get_ministerio_or_error(request)

    from configuracao.models import Igreja
    from secretaria.models import Membro
    from financeiro.models import ContaPagar, Despesas, FechamentoCaixa
    from eventos.models import Evento
    from contas.models import Convite
    from configuracao.models import Departamento
    from financeiro.models import DepartamentoFinanceiro

    hoje = timezone.localdate()
    agora = timezone.now()
    em_7_dias = hoje + timedelta(days=7)

    igrejas_qs = Igreja.objects.filter(ministerio=ministerio)
    igrejas_total = igrejas_qs.count()
    igrejas_por_tipo = {
        item['tipo_igreja']: item['total']
        for item in igrejas_qs.values('tipo_igreja').annotate(total=Count('id'))
    }

    membros_qs = Membro.objects.filter(igreja__ministerio=ministerio)
    membros_total = membros_qs.count()
    membros_ativos = membros_qs.filter(status_pessoa__nome__iexact='Ativo').count()
    membros_inativos = max(membros_total - membros_ativos, 0)

    contas_pagar_qs = ContaPagar.objects.filter(ministerio=ministerio)
    contas_pendentes = contas_pagar_qs.filter(status='PEN').count()
    contas_vencidas = contas_pagar_qs.filter(status='PEN', data_vencimento__lt=hoje).count()
    contas_vencendo_7d = contas_pagar_qs.filter(
        status='PEN',
        data_vencimento__gte=hoje,
        data_vencimento__lte=em_7_dias,
    ).count()

    eventos_proximos_qs = Evento.objects.filter(
        igreja__ministerio=ministerio,
        status_evento='ativo',
        data_inicio__gte=agora,
        data_inicio__lte=agora + timedelta(days=15),
    ).select_related('igreja').order_by('data_inicio')

    convites_pendentes = Convite.objects.filter(
        ministerio=ministerio,
        status='pendente',
    ).count()

    igrejas_sem_pastor_local = igrejas_qs.filter(
        Q(pastor_local__isnull=True) | Q(pastor_local='')
    ).count()
    igrejas_sem_superior = igrejas_qs.filter(
        tipo_igreja__in=['regional', 'congregacao'],
        igreja_superior__isnull=True,
    ).count()

    ranking_igrejas = list(
        igrejas_qs.annotate(total_membros=Count('membros', distinct=True))
        .order_by('-total_membros', 'nome_igreja')[:8]
    )

    modulos_conectados = [
        {
            'titulo': 'Departamentos',
            'descricao': 'Estrutura organizacional central para criar, ativar e governar cada frente do ministério.',
            'icone': 'fa-layer-group',
            'rota': reverse('configuracao:gestao_departamentos'),
            'cta': 'Abrir Departamentos',
            'relacao': 'Base da operação do ministério.',
        },
        {
            'titulo': 'Secretaria',
            'descricao': 'Pessoas, vínculos, transferências, cargos e acompanhamento da igreja local.',
            'icone': 'fa-users',
            'rota': reverse('secretaria:dashboard'),
            'cta': 'Ir para Secretaria',
            'relacao': 'Conecta membros, equipes e liderança.',
        },
        {
            'titulo': 'Agenda e Eventos',
            'descricao': 'Programação, eventos, convites e celebrações com fluxo operacional unificado.',
            'icone': 'fa-calendar-check',
            'rota': reverse('agenda:agenda'),
            'cta': 'Abrir Agenda',
            'relacao': 'Cada departamento pode gerar eventos e escalas.',
        },
        {
            'titulo': 'Escola Bíblica',
            'descricao': 'Turmas, lições, frequência e acompanhamento de formação por igreja.',
            'icone': 'fa-book-open',
            'rota': reverse('escola_biblica:dashboard'),
            'cta': 'Abrir EBD',
            'relacao': 'Departamentos alimentam turmas e responsabilidades.',
        },
        {
            'titulo': 'Comunicação',
            'descricao': 'Avisos, campanhas, e-mail e WhatsApp com segmentação por contexto ministerial.',
            'icone': 'fa-comments',
            'rota': reverse('comunicacao:home'),
            'cta': 'Abrir Comunicação',
            'relacao': 'Distribui mensagens para membros e líderes.',
        },
        {
            'titulo': 'Financeiro',
            'descricao': 'Receitas, despesas, caixas e prestação de contas por igreja e departamento.',
            'icone': 'fa-landmark',
            'rota': reverse('financeiro:painel_financeiro'),
            'cta': 'Abrir Financeiro',
            'relacao': 'Camada de governança e prestação.',
        },
    ]

    departamentos_qs = Departamento.objects.filter(igreja__ministerio=ministerio)
    departamentos_financeiros_qs = DepartamentoFinanceiro.objects.filter(igreja__ministerio=ministerio)
    departamentos_total = departamentos_qs.count()
    departamentos_ativos = departamentos_qs.filter(ativo=True).count()
    departamentos_financeiros_ativos = departamentos_financeiros_qs.filter(ativo=True).count()
    igrejas_com_departamentos = igrejas_qs.filter(departamentos__isnull=False).distinct().count()
    despesas_pendentes_aprovacao_qs = Despesas.objects.filter(
        igreja__ministerio=ministerio,
        fechado=False,
        aprovacao_status=Despesas.APROVACAO_PENDENTE,
    )
    pendencias_aprovacao_departamental = despesas_pendentes_aprovacao_qs.count()
    valor_pendencias_aprovacao_departamental = despesas_pendentes_aprovacao_qs.aggregate(total=Sum('valor'))['total'] or Decimal('0')
    fechamentos_abertos_qs = FechamentoCaixa.objects.filter(igreja__ministerio=ministerio, status='aberto')
    fechamentos_abertos_count = fechamentos_abertos_qs.count()
    departamentos_sem_financeiro_ativo = max(departamentos_ativos - departamentos_financeiros_ativos, 0)
    ranking_departamentos_pendentes = list(
        departamentos_financeiros_qs.filter(fundo_departamental__isnull=False)
        .annotate(
            pendencias_qtd=Count(
                'fundo_departamental__despesas',
                filter=Q(
                    fundo_departamental__despesas__fechado=False,
                    fundo_departamental__despesas__aprovacao_status=Despesas.APROVACAO_PENDENTE,
                ),
                distinct=True,
            ),
            pendencias_total=Sum(
                'fundo_departamental__despesas__valor',
                filter=Q(
                    fundo_departamental__despesas__fechado=False,
                    fundo_departamental__despesas__aprovacao_status=Despesas.APROVACAO_PENDENTE,
                ),
            ),
        )
        .filter(pendencias_qtd__gt=0)
        .select_related('igreja', 'fundo_departamental')
        .order_by('-pendencias_qtd', '-pendencias_total', 'nome_exibicao')[:5]
    )

    pendencias = []
    if contas_vencidas > 0:
        pendencias.append({
            'nivel': 'critico',
            'icone': 'fa-exclamation-triangle',
            'titulo': 'Contas vencidas',
            'descricao': f'{contas_vencidas} conta(s) pendente(s) com vencimento expirado.',
            'acao_url': reverse('financeiro:lista_contas_pagar'),
            'acao_texto': 'Regularizar contas',
        })
    if contas_vencendo_7d > 0:
        pendencias.append({
            'nivel': 'atencao',
            'icone': 'fa-calendar-day',
            'titulo': 'Vencimentos da semana',
            'descricao': f'{contas_vencendo_7d} conta(s) vencem nos proximos 7 dias.',
            'acao_url': reverse('financeiro:lista_contas_pagar'),
            'acao_texto': 'Planejar pagamentos',
        })
    if igrejas_sem_pastor_local > 0:
        pendencias.append({
            'nivel': 'atencao',
            'icone': 'fa-user-slash',
            'titulo': 'Igrejas sem responsável local',
            'descricao': f'{igrejas_sem_pastor_local} igreja(s) sem Pastor Local informado.',
            'acao_url': reverse('configuracao:lista_igrejas'),
            'acao_texto': 'Atualizar estrutura',
        })
    if igrejas_sem_superior > 0:
        pendencias.append({
            'nivel': 'info',
            'icone': 'fa-project-diagram',
            'titulo': 'Estrutura hierarquica incompleta',
            'descricao': f'{igrejas_sem_superior} regional/congregacao sem igreja superior definida.',
            'acao_url': reverse('configuracao:lista_igrejas'),
            'acao_texto': 'Ajustar hierarquia',
        })
    if convites_pendentes > 0:
        pendencias.append({
            'nivel': 'info',
            'icone': 'fa-user-clock',
            'titulo': 'Convites pendentes',
            'descricao': f'{convites_pendentes} convite(s) aguardando aceite de usuario.',
            'acao_url': reverse('contas:lista_usuarios'),
            'acao_texto': 'Gerenciar convites',
        })
    if not pendencias:
        pendencias.append({
            'nivel': 'ok',
            'icone': 'fa-check-circle',
            'titulo': 'Operacao em dia',
            'descricao': 'Nenhuma pendencia critica detectada no momento.',
            'acao_url': reverse('secretaria:dashboard'),
            'acao_texto': 'Abrir dashboard local',
        })

    departamentos_principais = list(
        departamentos_qs.select_related('igreja')
        .order_by('igreja__nome_igreja', 'ordem_exibicao', 'nome_exibicao')[:6]
    )

    context = {
        'ministerio': ministerio,
        'igrejas_total': igrejas_total,
        'igrejas_por_tipo': igrejas_por_tipo,
        'membros_total': membros_total,
        'membros_ativos': membros_ativos,
        'membros_inativos': membros_inativos,
        'contas_pendentes': contas_pendentes,
        'contas_vencidas': contas_vencidas,
        'contas_vencendo_7d': contas_vencendo_7d,
        'eventos_proximos': list(eventos_proximos_qs[:8]),
        'convites_pendentes': convites_pendentes,
        'ranking_igrejas': ranking_igrejas,
        'modulos_conectados': modulos_conectados,
        'pendencias': pendencias,
        'atualizado_em': agora,
        'departamentos_total': departamentos_total,
        'departamentos_ativos': departamentos_ativos,
        'departamentos_financeiros_ativos': departamentos_financeiros_ativos,
        'igrejas_com_departamentos': igrejas_com_departamentos,
        'departamentos_principais': departamentos_principais,
        'pendencias_aprovacao_departamental': pendencias_aprovacao_departamental,
        'valor_pendencias_aprovacao_departamental': valor_pendencias_aprovacao_departamental,
        'fechamentos_abertos_count': fechamentos_abertos_count,
        'departamentos_sem_financeiro_ativo': departamentos_sem_financeiro_ativo,
        'ranking_departamentos_pendentes': ranking_departamentos_pendentes,
    }
    return render(request, 'configuracao/ministerio/centro_ministerial.html', context)

#     ministerio = get_ministerio_or_error(request)
#     # ... lógica GET/POST com MinisterioEditForm ...
#     pass

# ==================================================
# ========= FIM: VIEWS PARA MEU MINISTÉRIO =========
# ==================================================




@login_required
@user_passes_test_or_403(pode_editar_configuracao_org) # Proteja a view
def _render_editar_igreja_config_page(
    request,
    ministerio,
    igreja,
    form=None,
    programacao_form=None,
    status_code=200,
):
    if form is None:
        form = IgrejaEditForm(instance=igreja, ministerio=ministerio)
    if programacao_form is None:
        programacao_form = ProgramacaoPadraoIgrejaForm(igreja=igreja)

    from django.db.models import Count, Exists, OuterRef, Q
    from django.utils import timezone
    from escola_biblica.models import Classe, Frequencia, Turma
    ebd_classes_igreja = (
        Classe.objects.filter(igreja=igreja)
        .annotate(total_turmas=Count('turma', distinct=True))
        .order_by('nome')
    )
    hoje = timezone.localdate()
    chamada_hoje_subquery = Frequencia.objects.filter(
        aluno__turma_id=OuterRef('pk'),
        data=hoje,
    )
    ebd_turmas_igreja = (
        Turma.objects.filter(igreja=igreja)
        .select_related('classe', 'ano_letivo')
        .annotate(
            matriculados_ativos=Count('alunos', filter=Q(alunos__ativo=True), distinct=True),
            chamada_hoje=Exists(chamada_hoje_subquery),
        )
        .order_by('nome')
    )
    ebd_turmas_com_chamada_hoje = ebd_turmas_igreja.filter(chamada_hoje=True).count()
    ebd_turmas_pendentes_hoje = ebd_turmas_igreja.filter(chamada_hoje=False).count()

    context = {
        'form': form,
        'igreja': igreja,
        'titulo_pagina': f"Editar Igreja: {igreja.nome_igreja}",
        'cnpj_ministerio': ministerio.cnpj if hasattr(ministerio, 'cnpj') and ministerio.cnpj else '',
        'programacao_form': programacao_form,
        'programacoes_padrao': ProgramacaoPadraoIgreja.objects.filter(igreja=igreja).order_by('ordem', 'dia_semana', 'hora_inicio'),
        'ebd_classes_igreja': ebd_classes_igreja[:8],
        'ebd_classes_total': ebd_classes_igreja.count(),
        'ebd_turmas_igreja': ebd_turmas_igreja[:8],
        'ebd_turmas_total': ebd_turmas_igreja.count(),
        'ebd_turmas_com_chamada_hoje': ebd_turmas_com_chamada_hoje,
        'ebd_turmas_pendentes_hoje': ebd_turmas_pendentes_hoje,
    }
    return render(request, 'configuracao/igrejas/editar_igreja_config.html', context, status=status_code)


@login_required
@user_passes_test_or_403(pode_editar_configuracao_org) # Proteja a view
@contexto_ministerial_required()
def editar_igreja_config(request, igreja_id): # Renomeei para evitar conflito com outras views editar_igreja
    ministerio = get_ministerio_or_error(request) # Usar a função auxiliar
    # Garante que a igreja a ser editada pertence ao ministério do usuário
    igreja = get_object_or_404(Igreja, pk=igreja_id, ministerio=ministerio)

    if request.method == 'POST':
        with transaction.atomic():
            ministerio = bloquear_ministerio_capacidade(pk=ministerio.pk)
            igreja = get_object_or_404(Igreja, pk=igreja_id, ministerio=ministerio)
            form = IgrejaEditForm(request.POST, request.FILES, instance=igreja, ministerio=ministerio)
            if form.is_valid():
                form.save()
                messages.success(request, f"Dados da igreja '{igreja.nome_igreja}' atualizados com sucesso!")
                return redirect('configuracao:editar_igreja_config', igreja_id=igreja.id)

        messages.error(request, "Erro ao atualizar os dados da igreja. Verifique os campos.")
        return _render_editar_igreja_config_page(request, ministerio, igreja, form=form, status_code=400)

    return _render_editar_igreja_config_page(request, ministerio, igreja)


@login_required
@user_passes_test_or_403(pode_editar_configuracao_org)
@contexto_ministerial_required()
def adicionar_programacao_padrao_igreja(request, igreja_id):
    ministerio = get_ministerio_or_error(request)
    igreja = get_object_or_404(Igreja, pk=igreja_id, ministerio=ministerio)

    if request.method != 'POST':
        return redirect('configuracao:editar_igreja_config', igreja_id=igreja.id)

    form = ProgramacaoPadraoIgrejaForm(request.POST, igreja=igreja)
    if form.is_valid():
        programacao = form.save(commit=False)
        programacao.igreja = igreja
        programacao.save()

        from configuracao.services_programacao import sync_programacao_padrao
        sync_programacao_padrao(programacao)

        messages.success(request, 'Programação padrão cadastrada e sincronizada na agenda.')
        return redirect(f"{reverse('configuracao:editar_igreja_config', args=[igreja.id])}?aba=programacoes")

    messages.error(request, 'Não foi possível salvar a programação padrão. Veja abaixo os campos que precisam de ajuste.')
    form_igreja = IgrejaEditForm(instance=igreja, ministerio=ministerio)
    return _render_editar_igreja_config_page(
        request,
        ministerio,
        igreja,
        form=form_igreja,
        programacao_form=form,
        status_code=400,
    )


@login_required
@user_passes_test_or_403(pode_editar_configuracao_org)
@contexto_ministerial_required()
def excluir_programacao_padrao_igreja(request, igreja_id, programacao_id):
    ministerio = get_ministerio_or_error(request)
    igreja = get_object_or_404(Igreja, pk=igreja_id, ministerio=ministerio)
    programacao = get_object_or_404(ProgramacaoPadraoIgreja, pk=programacao_id, igreja=igreja)

    if request.method == 'POST':
        from eventos.models import Evento

        from eventos.services_mutations import delete_events

        delete_events(
            Evento.objects.filter(
                igreja=igreja,
                programacao_padrao=programacao,
                data_inicio__date__gte=timezone.localdate(),
                status_evento='ativo',
            ),
            using=programacao._state.db,
        )
        programacao.delete()
        messages.success(request, 'Programação padrão removida com sucesso.')

    return redirect(f"{reverse('configuracao:editar_igreja_config', args=[igreja.id])}?aba=programacoes")


@login_required
@user_passes_test_or_403(pode_editar_configuracao_org)
@contexto_ministerial_required()
def sincronizar_programacoes_padrao_igreja(request, igreja_id):
    ministerio = get_ministerio_or_error(request)
    igreja = get_object_or_404(Igreja, pk=igreja_id, ministerio=ministerio)

    if request.method == 'POST':
        from configuracao.services_programacao import sync_programacoes_igreja

        total = sync_programacoes_igreja(igreja)
        messages.success(request, f'Sincronização concluída. {total} programação(ões) processada(s).')

    return redirect(f"{reverse('configuracao:editar_igreja_config', args=[igreja.id])}?aba=programacoes")


# Adicione esta view ao seu c:\Gereigreja\configuracao\views.py
# Certifique-se de importar IgrejaEditForm (ou um IgrejaCreateForm se preferir)
# e outras dependências como login_required, user_passes_test, messages, redirect, etc.
# from django.utils import timezone # Adicionado para gerenciar_assinatura
# from .utils import pode_editar_configuracao_org (ou uma permissão similar)

@login_required
@user_passes_test_or_403(pode_editar_configuracao_org) # Use a permissão apropriada
@contexto_ministerial_required()
@transaction.atomic
def adicionar_igreja(request):
    ministerio = get_ministerio_or_error(request) # Usar a função auxiliar
    if request.method == 'POST':
        ministerio = bloquear_ministerio_capacidade(pk=ministerio.pk)

    if request.method == 'POST' and not ministerio_pode_criar_igreja(ministerio):
        plano = obter_plano_efetivo_ministerio(ministerio)
        limite = plano.limite_igrejas if plano else 'plano não configurado'
        messages.error(request, f"Limite de igrejas do seu plano foi atingido ({limite}). Faça upgrade para adicionar mais igrejas.")
        return redirect('configuracao:gerenciar_assinatura')

    if request.method == 'POST':
        # Se você usar IgrejaEditForm, ele tentará pegar uma 'instance'.
        # Para criação, é melhor não passar 'instance'.
        # Você pode criar um IgrejaCreateForm que não exija 'instance'
        # ou adaptar o IgrejaEditForm para lidar com criação.
        # Por simplicidade, vamos assumir que IgrejaEditForm pode ser usado para criar se instance=None
        form = IgrejaForm(request.POST, request.FILES, ministerio=ministerio) # Usando IgrejaForm para criação
        if form.is_valid():
            nova_igreja = form.save(commit=False)
            nova_igreja.ministerio = ministerio # Garante que a ministério está definida
            nova_igreja.save()
            # messages.success(request, f"Igreja '{nova_igreja.nome_igreja}' adicionada com sucesso!") # Comentado para evitar duplicidade
            return redirect('configuracao:lista_igrejas')
        else:
            messages.error(request, "Erro ao adicionar igreja. Verifique os campos.")
    else:
        form = IgrejaEditForm(ministerio=ministerio) # Formulário vazio para criação


    context = { # Corrigido: 'form' deve ser o objeto do formulário
        'form': form, # Corrigido
        'titulo_pagina': "Adicionar Nova Igreja",
        'ministerio': ministerio # Adicionado para o template ter acesso
    }
   
    # Você precisará de um template para adicionar igreja, ex: 'configuracao/igreja/adicionar_igreja.html'
    return render(request, 'configuracao/igrejas/form_igreja.html', context) # Reutilizando form_igreha.html




def _igrejas_operacionais_meus_departamentos(user):
    """Retorna o escopo aditivo de atalhos da visao pessoal de departamentos.

    Vínculos ativos continuam visíveis independentemente deste escopo. O conjunto
    abaixo limita somente atalhos operacionais e não usa o escopo hierárquico
    legado nem o seletor global de igrejas.
    """
    perfil = getattr(user, 'perfil', None) or getattr(user, 'perfil_usuario', None)
    if not perfil or not perfil.ministerio_id:
        return set()

    igrejas_ids = set()
    locais = perfil.igrejas_permitidas.filter(ministerio_id=perfil.ministerio_id)
    if user.groups.filter(name=SECRETARIO_LOCAL).exists():
        igrejas_ids.update(locais.values_list('pk', flat=True))
    elif user.groups.filter(name=PASTOR_LOCAL).exists():
        from contas.services_pastoral_authority import decidir_autoridade_pastoral
        igrejas_ids.update(pk for pk, d in decidir_autoridade_pastoral(user, locais).items() if d.allowed)

    if user_is_admin(user):
        igrejas_ids.update(
            Igreja.objects.filter(
                ministerio_id=perfil.ministerio_id,
                tipo_igreja__in=['sede', 'independente'],
            ).values_list('pk', flat=True)
        )

    return igrejas_ids


def _atalhos_permitidos_departamento(
    request,
    departamento,
    capacidades_ativas,
    igrejas_operacionais_ids,
    autorizacoes_cache,
):
    """Monta atalhos sem transformar vinculo ou capacidade em autorizacao."""
    igreja = departamento.igreja
    if igreja.pk not in igrejas_operacionais_ids:
        return []

    definicoes = {
        DepartamentoCapacidade.PESSOAS: ('dashboard_secretaria', 'Pessoas', 'secretaria:dashboard'),
        DepartamentoCapacidade.AGENDA: ('agenda', 'Agenda', 'agenda:agenda'),
        DepartamentoCapacidade.EVENTOS: ('eventos', 'Eventos', 'eventos:lista_eventos'),
        DepartamentoCapacidade.COMUNICACAO: ('comunicacao', 'Comunicacao', 'comunicacao:home'),
    }
    atalhos = []
    for capacidade, (pagina, rotulo, rota) in definicoes.items():
        if capacidade not in capacidades_ativas:
            continue
        chave_autorizacao = (pagina, igreja.pk)
        if chave_autorizacao not in autorizacoes_cache:
            autorizacoes_cache[chave_autorizacao] = user_can_access_page(
                request.user,
                pagina,
                request=request,
                igreja=igreja,
            )
        if autorizacoes_cache[chave_autorizacao]:
            atalhos.append({'rotulo': rotulo, 'url': reverse(rota)})

    chave_financeiro = ('financeiro', igreja.pk)
    if DepartamentoCapacidade.FINANCEIRO in capacidades_ativas:
        if chave_financeiro not in autorizacoes_cache:
            autorizacoes_cache[chave_financeiro] = user_can_access_page(
                request.user,
                'financeiro',
                request=request,
                igreja=igreja,
            )
        if not autorizacoes_cache[chave_financeiro]:
            return atalhos
        atalhos.append(
            {
                'rotulo': 'Financeiro',
                'url': f"{reverse('financeiro:painel_financeiro')}?igreja_filtro={igreja.pk}",
            }
        )
    return atalhos


@login_required
@require_GET
def meus_departamentos(request):
    """Visao pessoal e somente leitura dos vinculos departamentais ativos."""
    pessoa = getattr(request.user, 'membro_secretaria', None)
    vinculos = []
    if pessoa is not None:
        capacidades_ativas_qs = DepartamentoCapacidade.objects.filter(ativa=True).order_by('capacidade')
        vinculos = list(
            DepartamentoVinculo.objects.filter(membro=pessoa, data_fim__isnull=True)
            .select_related('departamento__igreja__ministerio', 'cargo')
            .prefetch_related(
                Prefetch(
                    'departamento__capacidades',
                    queryset=capacidades_ativas_qs,
                    to_attr='capacidades_ativas_meus_departamentos',
                )
            )
            .order_by('departamento__igreja__nome_igreja', 'departamento__nome_exibicao')
        )

    itens = []
    for vinculo in vinculos:
        capacidades = vinculo.departamento.capacidades_ativas_meus_departamentos
        capacidades_codigos = {capacidade.capacidade for capacidade in capacidades}
        itens.append(
            {
                'vinculo': vinculo,
                'capacidades': capacidades,
                'capacidades_codigos': capacidades_codigos,
            }
        )

    igrejas_operacionais_ids = _igrejas_operacionais_meus_departamentos(request.user)

    autorizacoes_cache = {}
    for item in itens:
        item['atalhos'] = _atalhos_permitidos_departamento(
            request,
            item['vinculo'].departamento,
            item.pop('capacidades_codigos'),
            igrejas_operacionais_ids,
            autorizacoes_cache,
        )

    return render(
        request,
        'configuracao/departamentos/meus_departamentos.html',
        {'departamentos_itens': itens},
    )



@login_required
@require_GET
def hub_departamento(request, departamento_id):
    """Hub readonly resolvido exclusivamente pelo vinculo ativo do usuario."""
    from contas.contexto_atuacao_enforcement import AcessoComContexto, restringir_acesso_com_contexto
    from contas.contexto_atuacao_sessao import obter_contexto_atuacao_ativo

    contexto = obter_contexto_atuacao_ativo(request)
    pessoa = getattr(request.user, 'membro_secretaria', None)
    if pessoa is None:
        raise Http404()

    capacidades_ativas_qs = DepartamentoCapacidade.objects.filter(ativa=True).order_by('capacidade')
    vinculo = get_object_or_404(
        DepartamentoVinculo.objects.filter(
            membro=pessoa,
            data_fim__isnull=True,
            departamento_id=departamento_id,
            departamento__ativo=True,
            departamento__igreja_id=pessoa.igreja_id,
        )
        .select_related('departamento__igreja__ministerio', 'cargo')
        .prefetch_related(
            Prefetch(
                'departamento__capacidades',
                queryset=capacidades_ativas_qs,
                to_attr='capacidades_ativas_hub',
            )
        )
    )
    departamento = vinculo.departamento
    igreja = departamento.igreja
    if contexto is None:
        return redirect('contas:contexto_atuacao')
    if (
        contexto.tipo != 'departamento' or contexto.departamento_id != departamento.pk
        or contexto.ministerio_id != igreja.ministerio_id
    ):
        raise PermissionDenied('A atuação ativa não permite acessar este Hub departamental.')
    capacidades = departamento.capacidades_ativas_hub
    capacidades_codigos = {capacidade.capacidade for capacidade in capacidades}

    atalhos_igreja = []
    igreja_ativa = getattr(request, 'igreja_ativa', None)
    igreja_em_contexto = igreja_ativa is not None and igreja_ativa.pk == igreja.pk
    igrejas_operacionais_ids = _igrejas_operacionais_meus_departamentos(request.user)
    pode_trocar_contexto_igreja = False
    if not igreja_em_contexto:
        igrejas_selecionaveis = getattr(request, 'igrejas_permitidas', None)
        if igrejas_selecionaveis is None:
            igrejas_selecionaveis = get_igrejas_selecionaveis(request.user)
        pode_trocar_contexto_igreja = (
            igreja.pk in igrejas_operacionais_ids
            and igrejas_selecionaveis.filter(pk=igreja.pk).exists()
        )

    if igreja_em_contexto and igreja.pk in igrejas_operacionais_ids:
        definicoes = {
            DepartamentoCapacidade.PESSOAS: ('dashboard_secretaria', 'Pessoas', 'secretaria:dashboard'),
            DepartamentoCapacidade.AGENDA: ('agenda', 'Agenda', 'agenda:agenda'),
            DepartamentoCapacidade.EVENTOS: ('eventos', 'Eventos', 'eventos:lista_eventos'),
            DepartamentoCapacidade.COMUNICACAO: ('comunicacao', 'Comunicacao', 'comunicacao:home'),
        }
        for capacidade, (pagina, rotulo, rota) in definicoes.items():
            if capacidade in capacidades_codigos and user_can_access_page(
                request.user,
                pagina,
                request=request,
                igreja=igreja,
            ) and restringir_acesso_com_contexto(request, pagina) is AcessoComContexto.PERMITIDO:
                atalhos_igreja.append({'rotulo': rotulo, 'url': reverse(rota)})

    atalhos_financeiros = []
    if (
        igreja_em_contexto
        and igreja.pk in igrejas_operacionais_ids
        and departamento.ativo
        and DepartamentoCapacidade.FINANCEIRO in capacidades_codigos
        and user_can_access_page(
            request.user,
            'financeiro',
            request=request,
            igreja=igreja,
        )
        and restringir_acesso_com_contexto(request, 'financeiro') is AcessoComContexto.PERMITIDO
    ):
        from financeiro.models import DepartamentoFinanceiro

        departamento_financeiro = (
            DepartamentoFinanceiro.objects.filter(
                departamento=departamento,
                igreja=igreja,
                ativo=True,
                fundo_departamental__isnull=False,
            )
            .select_related('fundo_departamental')
            .first()
        )
        if departamento_financeiro is not None:
            fundo_id = departamento_financeiro.fundo_departamental_id
            atalhos_financeiros = [
                {
                    'rotulo': 'Receitas',
                    'url': f"{reverse('financeiro:lista_receitas')}?fundo_filtro={fundo_id}",
                },
                {
                    'rotulo': 'Despesas',
                    'url': f"{reverse('financeiro:lista_despesas')}?fundo_filtro={fundo_id}",
                },
                {
                    'rotulo': 'Pendencias',
                    'url': (
                        f"{reverse('financeiro:lista_despesas')}?fundo_filtro={fundo_id}"
                        '&aprovacao_status=PENDENTE'
                    ),
                },
                {
                    'rotulo': 'Fechamentos',
                    'url': (
                        f"{reverse('financeiro:lista_fechamentos_caixa')}"
                        f"?dept_filtro={departamento_financeiro.pk}"
                    ),
                },
            ]

    return render(
        request,
        'configuracao/departamentos/hub_departamento.html',
        {
            'vinculo': vinculo,
            'departamento': departamento,
            'igreja': igreja,
            'capacidades': capacidades,
            'atalhos_igreja': atalhos_igreja,
            'atalhos_financeiros': atalhos_financeiros,
            'pode_trocar_contexto_igreja': pode_trocar_contexto_igreja,
        },
    )

def _anotar_tipo_planos(planos, plano_efetivo, pessoas_ativas=0, igrejas_ativas=0):
    """Retorna lista de dicts com tipo e flags de limite excedido."""
    efetivo_ordem = plano_efetivo.ordem_liberacao if plano_efetivo else None
    efetivo_id = plano_efetivo.id if plano_efetivo else None
    primeiro_upgrade_encontrado = False
    resultado = []
    for p in planos:
        if p.id == efetivo_id:
            tipo = 'atual'
        elif efetivo_id is None:
            tipo = 'disponivel'
        elif efetivo_ordem is not None and p.ordem_liberacao > efetivo_ordem:
            if not primeiro_upgrade_encontrado:
                tipo = 'recomendado'
                primeiro_upgrade_encontrado = True
            else:
                tipo = 'upgrade'
        else:
            tipo = 'downgrade'
        excede_pessoas = bool(p.limite_membros and p.limite_membros > 0 and pessoas_ativas > p.limite_membros)
        excede_igrejas = bool(p.limite_igrejas and p.limite_igrejas > 0 and igrejas_ativas > p.limite_igrejas)
        resultado.append({
            'plano': p,
            'tipo': tipo,
            'excede_pessoas': excede_pessoas,
            'excede_igrejas': excede_igrejas,
            'excede_algum': excede_pessoas or excede_igrejas,
        })
    return resultado


@transaction.non_atomic_requests
@login_required
@admin_ministerio_required
@contexto_ministerial_required(regularizacao_comercial=True)
def gerenciar_assinatura(request):
    """
    Permite ao administrador do ministério visualizar os planos disponíveis,
    ver sua assinatura atual e escolher/alterar um plano.
    """
    ministerio = get_ministerio_or_error(request)
    if ministerio.is_demo:
        raise PermissionDenied('Operações de cobrança estão indisponíveis no ambiente Demo.')
    # A intenção paga deve ser commitada antes de chamadas externas. O serviço
    # gerencia seus próprios locks; não o incluir na transação de _gerenciar.
    if request.method == 'POST' and request.POST.get('plano_id'):
        from configuracao.services_contratacao_stripe import validar_ciclo_nova_contratacao, ContratacaoBloqueada
        try:
            validar_ciclo_nova_contratacao(request.POST.get('ciclo_pagamento'))
        except ContratacaoBloqueada as exc:
            messages.warning(request, str(exc))
            return redirect('configuracao:gerenciar_assinatura')
    if request.method == 'POST' and request.POST.get('plano_id') and not any(
            request.POST.get(chave) for chave in ('action', 'revalidar_alteracao', 'ativar_trial', 'ativar_cortesia')):
        from configuracao.services_contratacao_stripe import iniciar_contratacao_paga, ContratacaoBloqueada
        try:
            plano = Plano.objects.filter(pk=int(request.POST['plano_id'])).first()
            if plano and plano.preco_mensal > 0:
                if request.POST.get('stripe_coupon', '').strip():
                    raise ContratacaoBloqueada('Contratação com cupom requer conciliação comercial; nenhum desconto foi ignorado ou cobrado automaticamente.')
                retorno = request.build_absolute_uri(reverse('configuracao:gerenciar_assinatura'))
                url = iniciar_contratacao_paga(ministerio_id=ministerio.pk, plano_id=plano.pk,
                    ciclo=request.POST.get('ciclo_pagamento'), cancel_url=retorno,
                    success_url=retorno + '?status=success&session_id={CHECKOUT_SESSION_ID}')
                if url:
                    return redirect(url)
                messages.info(request, 'Checkout expirado confirmado. Solicite uma nova contratação se desejar continuar.')
                return redirect('configuracao:gerenciar_assinatura')
        except (ContratacaoBloqueada, ValueError) as exc:
            messages.warning(request, str(exc))
            return redirect('configuracao:gerenciar_assinatura')
    dados_stripe = None
    if request.method == 'GET':
        from configuracao.services_contratacao_stripe import ContratacaoBloqueada
        checkout_id = request.GET.get('session_id', '').strip() if request.GET.get('status') == 'success' else ''
        try:
            dados_stripe = consultar_dados_stripe_assinatura(ministerio, checkout_id)
        except ContratacaoBloqueada as exc:
            messages.warning(request, str(exc))
            return redirect('configuracao:gerenciar_assinatura')
    return _gerenciar_assinatura(request, ministerio, dados_stripe=dados_stripe)


def _gerenciar_assinatura(request, ministerio, *, capacidade_bloqueada=False, dados_stripe=None):
    ministerio.refresh_from_db()
    if not ministerio.ativo or ministerio.is_demo:
        raise PermissionDenied
    assinatura_atual = AssinaturaMinisterio.objects.filter(ministerio=ministerio).order_by('-data_inicio').first()
    agora = timezone.now()
    # POSTs e consultas com mutação comercial usam o mesmo lock das inclusões.
    # A decisão usa a mesma assinatura e instante das expirações abaixo. Depois
    # de esperar pelo lock, releia tudo; não reaproveite o snapshot anterior.
    mutacao = request.method == 'POST' or (
        request.GET.get('status') == 'success' and bool(request.GET.get('session_id', '').strip())
    )
    if not mutacao and assinatura_atual:
        mutacao = bool(
            (assinatura_atual.status == 'pendente_pagamento' and assinatura_atual.data_fim_graca_inadimplencia
             and agora > assinatura_atual.data_fim_graca_inadimplencia)
            or (assinatura_atual.trial_ativo and assinatura_atual.data_inicio_trial
                and agora >= assinatura_atual.data_inicio_trial + timedelta(days=assinatura_atual.dias_trial_totais or 14))
        )
    if mutacao and not capacidade_bloqueada:
        with transaction.atomic():
            ministerio = bloquear_ministerio_capacidade(pk=ministerio.pk)
            return _gerenciar_assinatura(request, ministerio, capacidade_bloqueada=True, dados_stripe=dados_stripe)

    # Reconciliacao de sucesso de checkout para cobrir atraso/falha de webhook.
    checkout_status = request.GET.get('status')
    checkout_session_id = request.GET.get('session_id', '').strip()
    if checkout_status == 'success' and checkout_session_id and dados_stripe and dados_stripe['checkout'] is not None:
        try:
            session = dados_stripe['checkout']
            metadata = session.get('metadata', {}) or {}
            if str(metadata.get('ministerio_id', '')) == str(ministerio.id):
                plano_id = metadata.get('plano_id')
                ciclo_pagamento = metadata.get('ciclo_pagamento')
                plano_checkout = Plano.objects.filter(id=plano_id).first()
                if plano_checkout and ciclo_pagamento in ('mensal', 'anual') and checkout_confirmado(session):
                    alteracao = registrar_checkout_confirmado(ministerio, session)
                    assinatura_atual = AssinaturaMinisterio.objects.filter(ministerio=ministerio).first()
                    messages.info(request, alteracao.detalhe)
        except Exception as exc:
            logger.warning(f"Falha na reconciliacao de checkout success para ministerio {ministerio.id}: {exc}")

    # --- VERIFICAR EXPIRAÇÃO DE GRACE PERIOD ---
    if (assinatura_atual and assinatura_atual.status == 'pendente_pagamento'
            and assinatura_atual.data_fim_graca_inadimplencia
            and not recorrencia_paga_nao_conciliada(assinatura_atual)):
        if agora > assinatura_atual.data_fim_graca_inadimplencia:
            # Grace period expirou: downgrade automático para Pioneiro
            plano_pioneiro, erros_pioneiro = obter_pioneiro_compativel(ministerio)
            if plano_pioneiro:
                assinatura_atual.plano = plano_pioneiro
                assinatura_atual.status = 'gratuita'
                assinatura_atual.tentativas_falha_pagamento = 0  # Reset contador
                assinatura_atual.data_fim_graca_inadimplencia = None
                assinatura_atual.data_fim = None
                assinatura_atual.save(update_fields=['plano', 'status', 'tentativas_falha_pagamento', 'data_fim_graca_inadimplencia', 'data_fim'])
                logger.info(f"Grace period expirado para {ministerio.nome_fantasia}. Downgrade para Pioneiro.")
                messages.info(request, "Seu período de carência expirou. Você foi downgradeado para o plano Pioneiro. Regularize seu pagamento para continuar com o plano anterior.")
            else:
                for erro in erros_pioneiro:
                    messages.warning(request, erro)

    # --- VERIFICAR EXPIRAÇÃO DE TRIAL ---
    if assinatura_atual and assinatura_atual.trial_ativo and assinatura_atual.data_inicio_trial:
        dias_trial = assinatura_atual.dias_trial_totais or 14
        data_fim_trial = assinatura_atual.data_inicio_trial + timedelta(days=dias_trial)
        if agora >= data_fim_trial and not recorrencia_paga_nao_conciliada(assinatura_atual):
            plano_pioneiro, erros_pioneiro = obter_pioneiro_compativel(ministerio)
            if plano_pioneiro:
                assinatura_atual.plano = plano_pioneiro
                assinatura_atual.status = 'gratuita'
                assinatura_atual.trial_ativo = False
                assinatura_atual.data_fim = None
                assinatura_atual.save(update_fields=['plano', 'status', 'trial_ativo', 'data_fim'])
                messages.info(request, "Seu trial de 14 dias terminou. Você foi movido para o plano Pioneiro.")
            else:
                for erro in erros_pioneiro:
                    messages.warning(request, erro)

    # Excesso legado bloqueia aumento de consumo; não vence assinatura gratuita.
    if assinatura_atual and assinatura_atual.status == 'gratuita' and assinatura_atual.plano and assinatura_atual.plano.preco_mensal == 0:
        for erro_capacidade in erros_capacidade_plano(ministerio, obter_plano_efetivo_ministerio(ministerio)):
            messages.warning(request, erro_capacidade)

    planos_disponiveis = listar_planos_para_ministerio(ministerio)

    # Fallback: se a assinatura está irregular, amplia a vitrine para facilitar
    # a regularização (inclusive quando só 1 plano veio da allowlist).
    status_irregular = not assinatura_atual or assinatura_atual.status not in ('ativa', 'gratuita')
    if status_irregular and len(planos_disponiveis) <= 1:
        planos_disponiveis = list(
            Plano.objects.filter(ativo=True, is_visible=True).order_by('ordem_liberacao', 'preco_mensal')
        )

    mostrar_opcao_cortesia = False
    mostrar_opcao_trial = False

    # Consulta histórico de mensalidades e cortesias
    historico_assinatura = ministerio.historicos_assinatura.select_related('plano').order_by('-data_inicio')

    if request.method == 'POST':
        if request.POST.get('action') == 'reduzir_consumo_pessoa':
            from secretaria.models import Pessoa, StatusPessoa
            from configuracao.services_assinatura import salvar_pessoa_com_capacidade
            try:
                pessoa = Pessoa.objects.select_related('igreja').get(
                    pk=int(request.POST.get('pessoa_id', '')), igreja__ministerio=ministerio)
            except (ValueError, Pessoa.DoesNotExist):
                raise Http404
            if not _pode_reduzir_consumo_pessoa(request.user, pessoa.igreja):
                raise PermissionDenied
            inativo = StatusPessoa.objects.filter(nome__iexact='Inativo').first()
            if inativo is None:
                messages.error(request, 'Status Inativo não configurado. Solicite correção administrativa.')
            else:
                pessoa.status_pessoa = inativo
                salvar_pessoa_com_capacidade(pessoa, update_fields=['status_pessoa'])
                messages.success(request, 'Pessoa inativada. Revalide a contratação durante o período pago.')
            return redirect('configuracao:gerenciar_assinatura')
        if request.POST.get('revalidar_alteracao'):
            from configuracao.models import AlteracaoAssinaturaPaga
            try:
                alteracao = revalidar_alteracao_paga(ministerio_id=ministerio.pk,
                    alteracao_id=int(request.POST['revalidar_alteracao']))
            except (AlteracaoAssinaturaPaga.DoesNotExist, ValueError):
                raise Http404
            messages.info(request, alteracao.detalhe)
            return redirect('configuracao:gerenciar_assinatura')
        if request.POST.get('action') == 'cancelar_assinatura':
            return redirect('configuracao:billing_portal')
        # --- LÓGICA PARA ATIVAR TRIAL DE 14 DIAS ---
        if request.POST.get('ativar_trial') == 'true':
            if assinatura_atual and assinatura_atual.data_inicio_trial:
                messages.warning(request, "Seu ministério já utilizou o período de trial anteriormente.")
                return redirect('configuracao:gerenciar_assinatura')

            assinatura_trial = iniciar_trial(ministerio)
            plano_nome = assinatura_trial.plano.get_nome_display() if assinatura_trial.plano else 'atual'
            messages.success(request, f"Trial de 14 dias ativado com sucesso no plano {plano_nome}!")
            return redirect('configuracao:gerenciar_assinatura')

        # --- LÓGICA PARA ATIVAR CORTESIA ---
        if request.POST.get('ativar_cortesia') == 'true':
            # Só permite cortesia se não há cortesia válida e houve pagamento após a última cortesia
            ultima_cortesia = ministerio.historicos_assinatura.filter(tipo='cortesia').order_by('-data_inicio').first()
            ultimo_pagamento = ministerio.historicos_assinatura.filter(tipo='mensalidade', status='paga').order_by('-data_inicio').first()
            pode_ativar = False
            if assinatura_atual and assinatura_atual.status == 'vencida' and not assinatura_atual.is_periodo_cortesia_valido():
                if not ultima_cortesia or (ultimo_pagamento and ultimo_pagamento.data_inicio > ultima_cortesia.data_fim):
                    pode_ativar = True
            if pode_ativar:
                assinatura_atual.periodo_cortesia_ativo = True
                assinatura_atual.data_inicio_cortesia = timezone.now()
                assinatura_atual.save()
                # Registrar evento no histórico
                from configuracao.models import HistoricoAssinatura
                HistoricoAssinatura.objects.create(
                    ministerio=ministerio,
                    plano=assinatura_atual.plano,
                    tipo='cortesia',
                    valor=0.00,
                    status='a_vencer',
                    data_inicio=assinatura_atual.data_inicio_cortesia,
                    data_fim=assinatura_atual.data_inicio_cortesia + timedelta(days=3),
                    observacao='Cortesia ativada automaticamente.'
                )
                messages.success(request, "Período de cortesia de 3 dias ativado! Você pode usar o sistema normalmente.")
                return redirect('configuracao:gerenciar_assinatura')
            else:
                messages.error(request, "Não foi possível ativar o período de cortesia. É necessário realizar um pagamento antes de ativar nova cortesia.")
            return redirect('configuracao:gerenciar_assinatura')
        # --- FIM LÓGICA CORTESIA ---
        plano_id_selecionado = request.POST.get('plano_id')
        ciclo_pagamento_selecionado = request.POST.get('ciclo_pagamento') # 'mensal' ou 'anual'
        stripe_coupon = request.POST.get('stripe_coupon', '').strip()
        
        if not plano_id_selecionado or not ciclo_pagamento_selecionado:
            messages.error(request, "Nenhum plano foi selecionado.")
            return redirect('configuracao:gerenciar_assinatura')
        
        try:
            plano_escolhido = Plano.objects.get(id=plano_id_selecionado, ativo=True)

            # Ignora a verificação de release/allowlist quando a assinatura está irregular,
            # pois o fallback já exibiu todos os planos visíveis para regularização.
            assinatura_irregular = not assinatura_atual or assinatura_atual.status not in ('ativa', 'gratuita')
            if not assinatura_irregular and not ministerio_pode_contratar_plano(ministerio, plano_escolhido):
                messages.error(request, "Este plano ainda não está liberado para contratação no seu ministério.")
                return redirect('configuracao:gerenciar_assinatura')

            erros_capacidade = erros_capacidade_plano(ministerio, plano_escolhido)
            if erros_capacidade:
                for erro_capacidade in erros_capacidade:
                    messages.error(request, erro_capacidade)
                return redirect('configuracao:gerenciar_assinatura')

            # Se o plano é gratuito, verifica limite de membros antes de ativar
            if plano_escolhido.preco_mensal == 0:
                from configuracao.services_pioneiro import pioneiro_gratuito_valido
                if plano_escolhido.codigo_plano == 'pioneiro' and not pioneiro_gratuito_valido(plano_escolhido):
                    messages.error(request, 'Pioneiro inválido para contratação gratuita. Contate a administração.')
                    return redirect('configuracao:gerenciar_assinatura')
                from configuracao.services_contratacao_stripe import validar_troca_gratuita_sem_recorrencia, ContratacaoBloqueada
                try:
                    validar_troca_gratuita_sem_recorrencia(ministerio, assinatura_atual)
                except ContratacaoBloqueada as exc:
                    messages.warning(request, str(exc))
                    return redirect('configuracao:gerenciar_assinatura')
                # Savepoint: a captura de erro abaixo ocorre após o rollback.
                with transaction.atomic():
                    assinatura, criada = AssinaturaMinisterio.objects.get_or_create(
                        ministerio=ministerio,
                        defaults={
                            'plano': plano_escolhido,
                            'data_inicio': timezone.now(),
                            'status': 'gratuita',
                            'ciclo_pagamento': ciclo_pagamento_selecionado,
                            'data_fim': None,
                        }
                    )
                    if not criada:
                        assinatura.plano = plano_escolhido
                        assinatura.data_inicio = timezone.now()
                        assinatura.status = 'gratuita'
                        assinatura.ciclo_pagamento = ciclo_pagamento_selecionado
                        assinatura.data_fim = None
                        assinatura.save()
                messages.success(request, "Plano gratuito ativado com sucesso!")
                return redirect('configuracao:gerenciar_assinatura')

            # P3.8C: somente lógica local segura. O adaptador de alteração da
            # recorrência existente ainda não está homologado; não criar outra.
            messages.warning(request, 'A alteração da cobrança precisa de sincronização com a assinatura existente. Nenhum checkout ou nova recorrência foi criado. Contate o suporte para esta operação comercial.')
            return redirect('configuracao:gerenciar_assinatura')

        except Plano.DoesNotExist:
            messages.error(request, "O plano selecionado não é válido ou não está mais disponível.")
            return redirect('configuracao:gerenciar_assinatura')
        except stripe.error.InvalidRequestError as e:
            logger.error(f"Erro de validação Stripe ao processar escolha de plano para ministério {ministerio.id}: {e}")
            if stripe_coupon:
                messages.error(request, "❌ Cupom inválido no Stripe. Revise o código promocional e tente novamente.")
            else:
                messages.error(request, "Não foi possível iniciar o checkout com o Stripe. Tente novamente.")
            return redirect('configuracao:gerenciar_assinatura')
        except Exception as e:
            logger.error(f"Erro ao processar escolha de plano para ministério {ministerio.id}: {e}")
            messages.error(request, "Ocorreu um erro ao processar sua solicitação. Tente novamente.")
            return redirect('configuracao:gerenciar_assinatura')
    
    # Lógica para mostrar opção de cortesia no GET
    if assinatura_atual and assinatura_atual.status == 'vencida' and not assinatura_atual.is_periodo_cortesia_valido():
        mostrar_opcao_cortesia = True

    if assinatura_atual and is_trial_ativo(assinatura_atual):
        trial_dias_restantes = dias_restantes_trial(assinatura_atual)
    else:
        trial_dias_restantes = None

    trial_ja_utilizado = bool(assinatura_atual and assinatura_atual.data_inicio_trial)
    if not trial_ja_utilizado:
        if not assinatura_atual or assinatura_atual.status in ('vencida', 'cancelada', 'pendente_pagamento'):
            mostrar_opcao_trial = True

    aviso_vencimento_proximo = False
    dias_para_vencer = None
    if assinatura_atual and assinatura_atual.data_fim and assinatura_atual.status == 'ativa':
        dias_para_vencer_calc = (assinatura_atual.data_fim - timezone.now()).days
        if 0 <= dias_para_vencer_calc <= 7:
            aviso_vencimento_proximo = True
            dias_para_vencer = dias_para_vencer_calc

    tempo_cortesia_restante = None
    if assinatura_atual and assinatura_atual.is_periodo_cortesia_valido():
        data_fim_cortesia = assinatura_atual.data_inicio_cortesia + timedelta(days=3)
        tempo_restante = data_fim_cortesia - timezone.now()
        if tempo_restante.total_seconds() > 0:
            tempo_cortesia_restante = {
                'dias': tempo_restante.days,
                'horas': tempo_restante.seconds // 3600,
                'minutos': (tempo_restante.seconds % 3600) // 60,
            }

    # Dados adicionais (plano efetivo, uso, faturas)
    plano_efetivo = obter_plano_efetivo_ministerio(ministerio)
    plano_assinatura = assinatura_atual.plano if assinatura_atual else None

    liberacao_ativa_plano_efetivo = None
    if plano_efetivo:
        liberacao_ativa_plano_efetivo = (
            ministerio.liberacoes_planos.filter(
                plano=plano_efetivo,
                ativo=True,
                pode_visualizar=True,
            )
            .order_by('-data_atualizacao', '-id')
            .first()
        )
    plano_efetivo_por_liberacao = bool(
        liberacao_ativa_plano_efetivo and (
            not plano_assinatura or plano_assinatura.id != plano_efetivo.id
        )
    )
    liberacao_beta_ativa = ministerio.liberacoes_planos.filter(
        ativo=True, acesso_beta=True, pode_visualizar=True
    ).exists()

    pessoas_ativas = contar_pessoas_ativas(ministerio)
    limite_pessoas = obter_limite_pessoas_ativas(ministerio)
    percentual_pessoas = 0
    if limite_pessoas and limite_pessoas > 0:
        percentual_pessoas = round((pessoas_ativas / limite_pessoas) * 100, 1)

    igrejas_ativas = ministerio.igrejas.count()
    limite_igrejas = plano_efetivo.limite_igrejas if plano_efetivo else 0
    percentual_igrejas = 0
    if limite_igrejas and limite_igrejas > 0:
        percentual_igrejas = round((igrejas_ativas / limite_igrejas) * 100, 1)

    grace_dias_restantes = dias_restantes_graca(assinatura_atual) if assinatura_atual else None

    invoices = (dados_stripe['invoices'] if dados_stripe
                and dados_stripe['customer_id'] == ministerio.stripe_customer_id else [])

    # Somente apresentação: as operações continuam revalidadas pelo serviço no POST.
    from configuracao.services_assinatura import assinatura_esta_regular
    from configuracao.services_contratacao_stripe import (
        ContratacaoBloqueada, _validar_local, validar_troca_gratuita_sem_recorrencia,
    )
    alteracoes_pagas = list(ministerio.alteracoes_pagas.select_related('plano_solicitado').order_by('-criado_em'))
    for alteracao in alteracoes_pagas:
        alteracao.capacidade_excedida = bool(
            alteracao.plano_solicitado and erros_capacidade_plano(ministerio, alteracao.plano_solicitado)
        )
    planos_regularizacao = [plano_efetivo] if plano_efetivo else []
    planos_regularizacao.extend(
        a.plano_solicitado for a in alteracoes_pagas
        if a.estado_pagamento == 'confirmado' and a.estado_ativacao == 'pendente'
        and a.plano_solicitado and a.periodo_fim and a.periodo_fim > agora
    )
    excesso_pessoas = any(
        p.limite_membros > 0 and pessoas_ativas > p.limite_membros
        for p in planos_regularizacao
    )
    # Fallback de acesso gratuito não equivale a assinatura já contratada.
    planos_com_tipo = _anotar_tipo_planos(
        planos_disponiveis, plano_efetivo if assinatura_atual else None, pessoas_ativas, igrejas_ativas,
    )
    for item in planos_com_tipo:
        plano = item['plano']
        atual_regular = bool(
            assinatura_atual and assinatura_atual.status in ('ativa', 'gratuita')
            and item['tipo'] == 'atual' and assinatura_esta_regular(assinatura_atual, ministerio)
        )
        for ciclo in ('mensal', 'anual'):
            disponivel = False
            if ciclo == 'mensal' and not atual_regular and not item['excede_algum']:
                try:
                    # O POST só despacha contratação paga com mensalidade positiva.
                    if plano.preco_mensal > 0 and getattr(plano, 'preco_' + ciclo) > 0:
                        _validar_local(ministerio, plano, ciclo)
                        disponivel = True
                    elif ciclo == 'mensal' and plano.preco_anual == 0:
                        validar_troca_gratuita_sem_recorrencia(ministerio, assinatura_atual)
                        # Mesmo fallback de regularização gratuita já usado no POST.
                        disponivel = status_irregular or ministerio_pode_contratar_plano(ministerio, plano)
                except ContratacaoBloqueada:
                    pass
            item[ciclo + '_disponivel'] = disponivel
        item['contratacao_disponivel'] = item['mensal_disponivel'] or item['anual_disponivel']

    context = {
        'ministerio': ministerio,
        'assinatura_atual': assinatura_atual,
        'planos_disponiveis': planos_disponiveis,
        'historico_assinatura': historico_assinatura,
        'titulo_pagina': "Assinatura",
        'aviso_vencimento_proximo': aviso_vencimento_proximo,
        'dias_para_vencer': dias_para_vencer,
        'mostrar_opcao_cortesia': mostrar_opcao_cortesia,
        'mostrar_opcao_trial': mostrar_opcao_trial,
        'trial_dias_restantes': trial_dias_restantes,
        'tempo_cortesia_restante': tempo_cortesia_restante,
        'plano_efetivo': plano_efetivo,
        'plano_assinatura': plano_assinatura,
        'plano_efetivo_por_liberacao': plano_efetivo_por_liberacao,
        'liberacao_beta_ativa': liberacao_beta_ativa,
        'pessoas_ativas': pessoas_ativas,
        'limite_pessoas': 'Não configurado' if limite_pessoas is None else (limite_pessoas or '∞'),
        'percentual_pessoas': percentual_pessoas,
        'igrejas_ativas': igrejas_ativas,
        'limite_igrejas': 'Não configurado' if plano_efetivo is None else (limite_igrejas or '∞'),
        'percentual_igrejas': percentual_igrejas,
        'grace_dias_restantes': grace_dias_restantes,
        'situacao_inadimplencia': situacao_inadimplencia(assinatura_atual),
        'invoices': invoices,
        'alteracoes_pagas': alteracoes_pagas,
        'pessoas_regularizacao': _pessoas_para_regularizacao(request.user, ministerio) if excesso_pessoas else [],
        'plano_efetivo_ordem': plano_efetivo.ordem_liberacao if plano_efetivo else 0,
        'plano_upgrade_recomendado_id': next(
            (p.id for p in planos_disponiveis
             if plano_efetivo and p.ordem_liberacao > plano_efetivo.ordem_liberacao),
            None
        ),
        'planos_com_tipo': planos_com_tipo,
    }
    return render(request, 'configuracao/assinatura/gerenciar_assinatura.html', context)


def _pode_reduzir_consumo_pessoa(user, igreja):
    """Só redução em billing: autoridade canônica preservada durante suspensão."""
    from contas.page_permissions import user_can_access_page, pode_acessar_secretaria
    from configuracao.services_assinatura import obter_assinatura_ministerio
    if user_can_access_page(user, 'secretaria_pessoas', igreja=igreja):
        return True
    plano = obter_plano_efetivo_ministerio(igreja.ministerio)
    return bool(user_is_admin(user) and plano and plano.permite_modulo_secretaria
        and situacao_inadimplencia(obter_assinatura_ministerio(igreja.ministerio)) == 'suspensa'
        and pode_acessar_secretaria(user, igreja=igreja))


def _pessoas_para_regularizacao(user, ministerio):
    from secretaria.models import Pessoa
    return [p for p in Pessoa.objects.filter(igreja__ministerio=ministerio,
        status_pessoa__nome__iexact='Ativo').select_related('igreja')
        if _pode_reduzir_consumo_pessoa(user, p.igreja)]


@login_required
@admin_ministerio_required
@contexto_ministerial_required(regularizacao_comercial=True)
def minha_assinatura(request):
    """Redireciona para a página unificada de assinatura."""
    return redirect('configuracao:gerenciar_assinatura')


def _minha_assinatura_legado(request):
    """Dashboard com detalhes completos da assinatura e histórico de faturas."""
    ministerio = get_ministerio_or_error(request)
    assinatura_atual = AssinaturaMinisterio.objects.filter(ministerio=ministerio).order_by('-data_inicio').first()
    plano_efetivo = obter_plano_efetivo_ministerio(ministerio)
    plano_assinatura = assinatura_atual.plano if assinatura_atual else None

    liberacao_ativa_plano_efetivo = None
    if plano_efetivo:
        liberacao_ativa_plano_efetivo = (
            ministerio.liberacoes_planos.filter(
                plano=plano_efetivo,
                ativo=True,
                pode_visualizar=True,
            )
            .order_by('-data_atualizacao', '-id')
            .first()
        )

    plano_efetivo_por_liberacao = bool(
        liberacao_ativa_plano_efetivo and (
            not plano_assinatura or plano_assinatura.id != plano_efetivo.id
        )
    )

    # Cálculo de limites e uso
    pessoas_ativas = contar_pessoas_ativas(ministerio)
    limite_pessoas = obter_limite_pessoas_ativas(ministerio)
    percentual_pessoas = 0
    if limite_pessoas and limite_pessoas > 0:
        percentual_pessoas = round((pessoas_ativas / limite_pessoas) * 100, 1)

    igrejas_ativas = ministerio.igrejas.count()
    limite_igrejas = plano_efetivo.limite_igrejas if plano_efetivo else 0
    percentual_igrejas = 0
    if limite_igrejas and limite_igrejas > 0:
        percentual_igrejas = round((igrejas_ativas / limite_igrejas) * 100, 1)

    # Dias restantes de grace period
    grace_dias_restantes = None
    trial_dias_restantes = None
    if assinatura_atual:
        from configuracao.services_assinatura import dias_restantes_graca
        grace_dias_restantes = dias_restantes_graca(assinatura_atual)
        trial_dias_restantes = dias_restantes_trial(assinatura_atual)

    # Listar faturas do Stripe (se houver customer_id)
    invoices = []
    if ministerio.stripe_customer_id:
        try:
            invoices = stripe.Invoice.list(customer=ministerio.stripe_customer_id, limit=10)
        except Exception as e:
            logger.warning(f"Erro ao buscar faturas do Stripe para {ministerio.id}: {e}")

    context = {
        'ministerio': ministerio,
        'assinatura_atual': assinatura_atual,
        'plano_efetivo': plano_efetivo,
        'plano_assinatura': plano_assinatura,
        'plano_efetivo_por_liberacao': plano_efetivo_por_liberacao,
        'pessoas_ativas': pessoas_ativas,
        'limite_pessoas': limite_pessoas if limite_pessoas else '∞',
        'percentual_pessoas': percentual_pessoas,
        'igrejas_ativas': igrejas_ativas,
        'limite_igrejas': limite_igrejas if limite_igrejas else '∞',
        'percentual_igrejas': percentual_igrejas,
        'grace_dias_restantes': grace_dias_restantes,
        'trial_dias_restantes': trial_dias_restantes,
        'invoices': invoices.data if invoices else [],
        'titulo_pagina': "Minha Assinatura",
    }

    return render(request, 'configuracao/assinatura/minha_assinatura.html', context)

# Adicionar ao final de c:\Gereigreja\configuracao\views.py

@login_required
@require_POST
def set_active_church(request):
    from contas.contexto_atuacao_sessao import invalidar_contexto_ao_trocar_igreja

    requested_value = (request.POST.get('igreja_id_selector') or '').strip()
    previous_church_id = getattr(getattr(request, 'igreja_ativa', None), 'pk', None)
    perfil = getattr(request.user, 'perfil', None)
    ministerio_id = getattr(perfil, 'ministerio_id', None)
    redirect_url = request.POST.get('next', '')
    if not url_has_allowed_host_and_scheme(
        redirect_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        redirect_url = reverse('secretaria:dashboard')

    log_context = {
        'event': 'active_church_context_change',
        'user_id': request.user.pk,
        'ministerio_id': ministerio_id,
        'previous_church_id': previous_church_id,
        'requested_church_id': None,
        'new_church_id': previous_church_id,
    }

    if requested_value in ('', 'todas'):
        contexto_invalidado = invalidar_contexto_ao_trocar_igreja(request, None)
        request.session.pop('igreja_ativa_id', None)
        logger.info(
            "Contexto de igreja removido",
            extra={**log_context, 'new_church_id': None, 'result': 'cleared'},
        )
        messages.info(request, "Contexto de igreja removido.")
        if contexto_invalidado:
            return redirect('contas:contexto_atuacao')
        return HttpResponseRedirect(redirect_url)

    try:
        requested_church_id = int(requested_value)
    except (TypeError, ValueError):
        logger.warning("Troca de contexto de igreja negada", extra={**log_context, 'result': 'denied'})
        messages.error(request, "Igreja selecionada inválida ou não permitida.")
        return HttpResponseRedirect(redirect_url)

    allowed_churches = getattr(request, 'igrejas_permitidas', None)
    if allowed_churches is None:
        allowed_churches = get_igrejas_selecionaveis(request.user)
    igreja_selecionada = allowed_churches.filter(pk=requested_church_id).first()
    log_context['requested_church_id'] = requested_church_id

    if igreja_selecionada is None:
        logger.warning("Troca de contexto de igreja negada", extra={**log_context, 'result': 'denied'})
        messages.error(request, "Igreja selecionada inválida ou não permitida.")
        return HttpResponseRedirect(redirect_url)

    contexto_invalidado = invalidar_contexto_ao_trocar_igreja(request, igreja_selecionada.pk)
    request.session['igreja_ativa_id'] = igreja_selecionada.pk
    request.session.modified = True
    logger.info(
        "Contexto de igreja alterado",
        extra={**log_context, 'new_church_id': igreja_selecionada.pk, 'result': 'success'},
    )
    messages.success(request, f"Contexto alterado para a igreja: {igreja_selecionada.nome_igreja}.")
    if contexto_invalidado:
        return redirect('contas:contexto_atuacao')
    return HttpResponseRedirect(redirect_url)


@login_required
def lista_atualizacoes_sistema(request):
    """
    Exibe uma lista de todas as atualizações do sistema que foram publicadas.
    """
    # Apenas para garantir que o usuário está em uma ministério válida,
    # embora as atualizações sejam globais para o sistema.
    try:
        get_ministerio_or_error(request) # Valida a ministério do usuário
    except Exception: # Se get_ministerio_or_error levantar PermissionDenied ou Http404
        # Você pode decidir se quer permitir acesso mesmo sem ministério
        # ou redirecionar para o login/página de erro.
        # Por enquanto, vamos permitir, pois as atualizações são do sistema.
        pass


    atualizacoes = AtualizacaoSistema.objects.filter(publicado=True).order_by('-data_publicacao', '-versao')
    
    context = {
        'atualizacoes': atualizacoes,
        'titulo_pagina': "Novidades e Atualizações do Sistema",
    }
    return render(request, 'configuracao/lista_atualizacoes.html', context)

# --- NOVA VIEW PARA MEU PERFIL ---
@login_required
def meu_perfil(request):
    """
    Exibe e permite a edição do perfil do usuário logado.
    """
    logger.info(f"Usuário acessando meu_perfil: {request.user.username} (ID: {request.user.id})")

    # Tenta obter o PerfilUsuario associado ao usuário logado
    try:
        perfil_usuario = request.user.perfil
        logger.info(f"Perfil encontrado para o usuário: {perfil_usuario.id}")
        ministerio = perfil_usuario.ministerio
        logger.info(f"Ministério associada ao perfil: {ministerio.nome_fantasia} (ID: {ministerio.id})")

    except PerfilUsuario.DoesNotExist:
        # Caso o perfil não exista por algum motivo (improvável se o sistema estiver consistente)
        # Você pode criar um perfil aqui ou redirecionar/mostrar um erro.
        # Por simplicidade, vamos assumir que o perfil deve existir.
        messages.error(request, "Perfil de usuário não encontrado. Contate o suporte.")
        logger.error(f"Perfil não encontrado para o usuário: {request.user.username} (ID: {request.user.id})")

        return redirect('secretaria:index') # Ou outra página apropriada

    logger.debug(f"Usuário: {request.user}")
    logger.debug(f"PerfilUsuario: {perfil_usuario}")
    logger.debug(f"Ministério: {perfil_usuario.ministerio if perfil_usuario else None}")
    context = _montar_contexto_hub_perfil(
        request=request,
        usuario_alvo=request.user,
        perfil_usuario_obj=perfil_usuario,
        titulo_pagina="Meu Perfil",
    )
    return render(request, 'configuracao/perfil/meu_perfil.html', context)
# --- FIM NOVA VIEW ---

# --- NOVA VIEW PARA EDITAR MEU PERFIL ---
@login_required
def editar_meu_perfil(request):
    """
    Permite ao usuário logado editar seus dados básicos e do perfil.
    """
    user = request.user
    try:
        logger.info(f"Usuário acessando editar_meu_perfil: {request.user.username} (ID: {request.user.id})")

        perfil_usuario = user.perfil
    except PerfilUsuario.DoesNotExist:
        messages.error(request, "Perfil de usuário não encontrado. Contate o suporte.")
        return redirect('configuracao:meu_perfil') # Redireciona de volta para a página de visualização

    if request.method == 'POST':
       # request.FILES é necessário para o upload da foto_perfil
        user_form = UserEditForm(request.POST, instance=user)
        perfil_form = PerfilUsuarioEditForm(request.POST, request.FILES, instance=perfil_usuario)
       
        logger.debug(f"Usuário: {request.user}")
        logger.debug(f"PerfilUsuario: {perfil_usuario}")
        logger.debug(f"Ministério: {perfil_usuario.ministerio if perfil_usuario else None}")

        logger.debug(f"Usuário: {request.user}, PerfilUsuario: {perfil_usuario}")
        if perfil_usuario:
            logger.debug(f"Ministério: {perfil_usuario.ministerio}")
        else:
            logger.warning("PerfilUsuario não encontrado.")
        if user_form.is_valid() and perfil_form.is_valid():
            try:
                # with transaction.atomic(): # Garante que ambas as alterações sejam salvas ou nenhuma
                logger.info("Salvando user_form...")

                user_form.save()
                logger.info("user_form salvo com sucesso.")

                logger.info("Salvando perfil_form...")
                perfil_form.save()
                logger.info("perfil_form salvo com sucesso.")

                logger.info("Valor de perfil_usuario.foto_perfil atualizado.")

                messages.success(request, 'Seu perfil foi atualizado com sucesso!')
                return redirect('configuracao:meu_perfil') # Redireciona para a página de visualização do perfil
            except ValidationError as e:
                logger.error(f"Erro de validação ao salvar edição do perfil para usuário {user.username}: {e}")
                messages.error(request, "Ocorreu um erro de validação ao salvar seu perfil. Tente novamente.")

            # except Exception as e:
            #    logger.error(f"Erro ao salvar edição do perfil para usuário {user.username}: {e}")
            #    messages.error(request, "Ocorreu um erro ao salvar seu perfil. Tente novamente.")
            except Exception as e:
                logger.error(f"Erro ao salvar edição do perfil para usuário {user.username}: {e}")
                messages.error(request, "Ocorreu um erro ao salvar seu perfil. Tente novamente.")
        else:
            # Se um ou ambos os formulários forem inválidos
            if not user_form.is_valid():
                messages.error(request, 'Por favor, corrija os erros no formulário de dados da conta.')
            if not perfil_form.is_valid():
                messages.error(request, 'Por favor, corrija os erros no formulário de dados do perfil.')

    else: # GET request
        user_form = UserEditForm(instance=user)
        perfil_form = PerfilUsuarioEditForm(instance=perfil_usuario)

    context = {
        'user_form': user_form,
        'perfil_form': perfil_form,
        'titulo_pagina': "Editar Meu Perfil",
        'usuario': user,
        'perfil_usuario': perfil_usuario,

        'ministerio': perfil_usuario.ministerio # Adiciona a ministério ao contexto
    }
    return render(request, 'configuracao/perfil/editar_meu_perfil.html', context) # Crie este template
# --- FIM NOVA VIEW ---

@login_required
@admin_ministerio_required
@contexto_ministerial_required(regularizacao_comercial=True)
def abrir_billing_portal(request):
    """
    Cria uma sessão no Stripe Customer Portal e redireciona o cliente.
    Permite ao administrador do ministério gerenciar cartão, faturas e cancelamento
    diretamente na interface segura do Stripe.
    """
    ministerio = get_ministerio_or_error(request)
    if ministerio.is_demo:
        raise PermissionDenied('Operações de cobrança estão indisponíveis no ambiente Demo.')

    if not ministerio.stripe_customer_id:
        messages.warning(
            request,
            "Seu ministério ainda não possui uma assinatura paga vinculada ao Stripe. "
            "Assine um plano pago para acessar o portal de cobrança."
        )
        return redirect('configuracao:gerenciar_assinatura')

    # Validação local do identificador aprovado; recursos externos ainda precisam
    # de conferência administrativa. Nunca usar o portal padrão como fallback.
    import re
    configuracao_portal = getattr(settings, 'STRIPE_BILLING_PORTAL_CONFIGURATION_ID', '')
    if not isinstance(configuracao_portal, str) or not re.fullmatch(r'bpc_[A-Za-z0-9]+', configuracao_portal):
        messages.warning(request, 'Portal de cobrança indisponível. Consulte suas faturas e situação na gestão da assinatura ou contate o suporte.')
        return redirect('configuracao:gerenciar_assinatura')

    try:
        return_url = request.build_absolute_uri(reverse('configuracao:gerenciar_assinatura'))
        portal_session = stripe.billing_portal.Session.create(
            customer=ministerio.stripe_customer_id,
            configuration=configuracao_portal,
            return_url=return_url,
        )
        return redirect(portal_session.url, code=303)
    except stripe.error.InvalidRequestError as e:
        logger.error(f"Stripe billing portal error para ministério {ministerio.id}: {e}")
        messages.error(
            request,
            "Não foi possível abrir o portal de cobrança. "
            "Verifique se o Customer Portal está ativado no seu painel Stripe."
        )
        return redirect('configuracao:gerenciar_assinatura')
    except Exception as e:
        logger.error(f"Erro inesperado ao abrir billing portal para ministério {ministerio.id}: {e}")
        messages.error(request, "Ocorreu um erro ao abrir o portal de cobrança. Tente novamente.")
        return redirect('configuracao:gerenciar_assinatura')


@csrf_exempt
def stripe_webhook(request):
    payload = request.body
    sig_header = request.META.get('HTTP_STRIPE_SIGNATURE')
    event = None

    if not sig_header:
        logger.warning('Webhook Stripe recebido sem header de assinatura.')
        return HttpResponse(status=400)

    try:
        event = stripe.Webhook.construct_event(
            payload, sig_header, settings.STRIPE_WEBHOOK_SECRET
        )
    except ValueError as e:
        # Payload inválido
        return HttpResponse(status=400)
    except stripe.error.SignatureVerificationError as e:
        # Assinatura inválida
        return HttpResponse(status=400)

    # Recebimento idempotente: efeito comercial e recibo compartilham a transação.
    from configuracao.models import EventoStripeProcessado
    tipo = event.get('type')
    objeto = (event.get('data') or {}).get('object') or {}
    if tipo == 'checkout.session.completed':
        ministerio_id = (objeto.get('metadata') or {}).get('ministerio_id')
        if not ministerio_id:
            return HttpResponse(status=400)
        lookup = {'pk': ministerio_id}
    elif tipo in {'invoice.payment_failed', 'invoice.paid', 'customer.subscription.deleted', 'customer.subscription.updated'}:
        customer = objeto.get('customer')
        if not customer:
            return HttpResponse(status=400)
        lookup = {'stripe_customer_id': customer}
    else:
        return HttpResponse(status=200)
    evento_id = event.get('id')
    if not evento_id:
        return HttpResponse(status=400)
    try:
        with transaction.atomic():
            ministerio = bloquear_ministerio_capacidade(**lookup)
            recibo = EventoStripeProcessado.objects.filter(evento_id=evento_id).first()
            if recibo:
                return HttpResponse(status=200 if recibo.ministerio_id == ministerio.pk and recibo.tipo == tipo else 400)
            resposta = _processar_evento_stripe(event)
            if resposta.status_code == 200:
                EventoStripeProcessado.objects.create(evento_id=evento_id, ministerio=ministerio,
                    tipo=tipo, objeto_id=objeto.get('id') or '')
            elif resposta.status_code >= 400:
                transaction.set_rollback(True)
            return resposta
    except Ministerio.DoesNotExist:
        return HttpResponse(status=404)
    except Exception:
        logger.exception('Falha atômica no processamento do evento Stripe %s', evento_id)
        return HttpResponse(status=500)


def _processar_evento_stripe(event):

    # Lidar com o evento checkout.session.completed
    if event['type'] == 'checkout.session.completed':
        session = event['data']['object']
        if not checkout_confirmado(session):
            return HttpResponse(status=202)
        
        # Obter os metadados que enviamos
        metadata = session.get('metadata', {})
        ministerio_id = metadata.get('ministerio_id')
        plano_id = metadata.get('plano_id')
        ciclo_pagamento = metadata.get('ciclo_pagamento')
        stripe_coupon = metadata.get('stripe_coupon', '').strip()
        stripe_customer_id = session.get('customer')
        stripe_subscription_id = session.get('subscription')

        if not all([ministerio_id, plano_id, ciclo_pagamento]):
            logger.error(f"Webhook do Stripe com metadados faltando: {session.id}")
            return HttpResponse(status=400)

        try:
            with transaction.atomic():
                ministerio = bloquear_ministerio_capacidade(pk=ministerio_id)
                # Plano desativado após o checkout não pode apagar o pagamento.
                plano_escolhido = Plano.objects.get(id=plano_id)

                alteracao = registrar_checkout_confirmado(ministerio, session, event.get('created') or 0)

                # --- REGISTRAR USO DO CUPOM (se usado) ---
                if stripe_coupon:
                    try:
                        from configuracao.models import CodigoPromocional
                        cupom = CodigoPromocional.objects.get(codigo_stripe=stripe_coupon)
                        cupom.registrar_uso()
                        logger.info(f"Cupom {stripe_coupon} registrado como usado por {ministerio.nome_fantasia}")
                    except CodigoPromocional.DoesNotExist:
                        logger.warning('Cupom não cadastrado na confirmação %s; pagamento preservado, conciliação pendente.', session.get('id'))

                # --- FUNIL: checkout completo ---
                from configuracao.services_assinatura import registrar_evento_funil
                registrar_evento_funil(
                    'checkout_completo',
                    ministerio=ministerio,
                    plano=plano_escolhido,
                    ciclo_pagamento=ciclo_pagamento,
                    valor=Decimal(alteracao.valor_minor) / 100 if alteracao.valor_minor is not None else None,
                )

        except (Ministerio.DoesNotExist, Plano.DoesNotExist) as e:
            logger.error(f"Erro no webhook do Stripe: Ministério ou Plano não encontrado. Detalhes: {e}")
            return HttpResponse(status=404)
        except Exception as e:
            logger.error(f"Erro crítico ao processar webhook do Stripe: {e}")
            return HttpResponse(status=500)

    elif event['type'] == 'invoice.payment_failed':
        # Pagamento da fatura falhou — inicia grace period e notifica
        invoice = event['data']['object']
        stripe_customer_id = invoice.get('customer')
        stripe_subscription_id = invoice.get('subscription')
        if stripe_customer_id:
            try:
                with transaction.atomic():
                    ministerio = bloquear_ministerio_capacidade(stripe_customer_id=stripe_customer_id)
                    if not evento_de_assinatura_vigente(ministerio, invoice, event.get('created') or 0):
                        return HttpResponse(status=200)
                    assinatura = AssinaturaMinisterio.objects.filter(ministerio=ministerio).first()
                    if assinatura:
                        # Incrementar contador de falhas e registrar timestamp
                        if assinatura.status == 'cancelada' or not recorrencia_paga_nao_conciliada(assinatura):
                            return HttpResponse(status=200)
                        assinatura.tentativas_falha_pagamento += 1
                        assinatura.data_ultima_falha_pagamento = timezone.now()
                        
                        # Grace period: 7 dias para resolver o pagamento
                        # Falhas não representam cancelamento no provedor.
                        if assinatura.tentativas_falha_pagamento == 1:
                            # Primeira falha: inicia grace period
                            if assinatura.data_fim_graca_inadimplencia is None:
                                assinatura.data_fim_graca_inadimplencia = timezone.now() + timedelta(days=7)
                            assinatura.status = 'pendente_pagamento'
                            assinatura.save(update_fields=['status', 'tentativas_falha_pagamento', 'data_ultima_falha_pagamento', 'data_fim_graca_inadimplencia'])
                            
                            # Notificar ministério
                            from notificacoes.models import Notificacao
                            Notificacao.objects.create(
                                user=ministerio.administrador_principal,
                                ministerio=ministerio,
                                message='Falha de pagamento. Você tem 7 dias de carência para regularizar a assinatura.',
                                notification_type='alerta',
                                url=reverse('configuracao:gerenciar_assinatura'),
                            )
                            logger.warning(
                                f"Primeira falha de pagamento para {ministerio.nome_fantasia}. "
                                f"Grace period iniciado (7 dias). subscription={stripe_subscription_id}"
                            )
                        else:
                            # Falha seguinte durante grace period
                            assinatura.status = 'pendente_pagamento'
                            assinatura.save(update_fields=['status', 'tentativas_falha_pagamento', 'data_ultima_falha_pagamento'])
                            logger.warning(
                                f"Falha de pagamento #{assinatura.tentativas_falha_pagamento} para {ministerio.nome_fantasia}. "
                                f"subscription={stripe_subscription_id}"
                            )
            except Ministerio.DoesNotExist:
                logger.warning(f"invoice.payment_failed: customer {stripe_customer_id} não encontrado no banco.")
            except Exception as e:
                logger.error(f"Erro ao processar invoice.payment_failed: {e}")
                return HttpResponse(status=500)

    elif event['type'] == 'invoice.paid':
        invoice = event['data']['object']
        stripe_customer_id = invoice.get('customer')
        stripe_subscription_id = invoice.get('subscription')
        if stripe_customer_id:
            try:
                with transaction.atomic():
                    ministerio = bloquear_ministerio_capacidade(stripe_customer_id=stripe_customer_id)
                    alteracao = registrar_fatura_confirmada(ministerio, invoice, event.get('created') or 0)
                    from configuracao.services_assinatura import registrar_evento_funil
                    registrar_evento_funil('pagamento_confirmado', ministerio=ministerio,
                        plano=alteracao.plano_solicitado, ciclo_pagamento=alteracao.ciclo_pagamento,
                        valor=Decimal(alteracao.valor_minor) / 100 if alteracao.valor_minor is not None else None,
                        extra={'invoice_id': invoice.get('id') or '', 'subscription_id': stripe_subscription_id or ''})
            except Ministerio.DoesNotExist:
                logger.warning(f"invoice.paid: customer {stripe_customer_id} não encontrado no banco.")
            except Exception as e:
                logger.error(f"Erro ao processar invoice.paid: {e}")
                return HttpResponse(status=500)

    elif event['type'] == 'customer.subscription.deleted':
        # Assinatura cancelada definitivamente no Stripe
        subscription = event['data']['object']
        stripe_customer_id = subscription.get('customer')
        if stripe_customer_id:
            try:
                with transaction.atomic():
                    ministerio = bloquear_ministerio_capacidade(stripe_customer_id=stripe_customer_id)
                    if not evento_de_assinatura_vigente(ministerio, subscription, event.get('created') or 0):
                        return HttpResponse(status=200)
                    ministerio.alteracoes_pagas.filter(stripe_subscription_id=subscription.get('id'), estado_ativacao='pendente').update(
                        estado_sincronizacao='excecao', detalhe='Cancelamento da recorrência confirmado. Pagamento preservado; requer resolução comercial.')
                    assinatura = AssinaturaMinisterio.objects.filter(ministerio=ministerio).first()
                    if assinatura:
                        status_anterior = assinatura.status
                        plano_anterior = assinatura.plano
                        ciclo_anterior = assinatura.ciclo_pagamento
                        
                        # Downgrade automático para o plano Pioneiro (gratuito)
                        plano_pioneiro, erros_pioneiro = obter_pioneiro_compativel(ministerio)
                        if plano_pioneiro:
                            assinatura.plano = plano_pioneiro
                            assinatura.status = 'gratuita'
                            assinatura.data_fim = None
                            assinatura.save(update_fields=['plano', 'status', 'data_fim'])
                            logger.info(
                                f"Ministério '{ministerio.nome_fantasia}' downgradeado automaticamente para plano Pioneiro após cancelamento de assinatura."
                            )
                        else:
                            # Cancelamento confirmado, sem conceder fallback inválido.
                            assinatura.status = 'cancelada'
                            assinatura.save(update_fields=['status'])
                            logger.warning('Cancelamento sem fallback para Ministério %s: %s', ministerio.pk, erros_pioneiro)
                        from configuracao.services_assinatura import registrar_evento_funil
                        registrar_evento_funil(
                            'plano_cancelado',
                            ministerio=ministerio,
                            plano=plano_anterior,
                            ciclo_pagamento=ciclo_anterior,
                        )
            except Ministerio.DoesNotExist:
                logger.warning(f"customer.subscription.deleted: customer {stripe_customer_id} não encontrado no banco.")
            except Exception as e:
                logger.error(f"Erro ao processar customer.subscription.deleted: {e}")
                return HttpResponse(status=500)

    elif event['type'] == 'customer.subscription.updated':
        # Stripe renovou ou atualizou o status da assinatura
        subscription = event['data']['object']
        stripe_customer_id = subscription.get('customer')
        stripe_status = subscription.get('status')  # active, past_due, canceled, etc.
        # Mapeia status do Stripe para status interno
        STATUS_MAP = {
            'active': 'ativa',
            'past_due': 'vencida',
            'canceled': 'cancelada',
            'unpaid': 'vencida',
            'trialing': 'ativa',
        }
        status_interno = STATUS_MAP.get(stripe_status)
        if stripe_customer_id and status_interno:
            try:
                with transaction.atomic():
                    ministerio = bloquear_ministerio_capacidade(stripe_customer_id=stripe_customer_id)
                    if not evento_de_assinatura_vigente(ministerio, subscription, event.get('created') or 0):
                        return HttpResponse(status=200)
                    assinatura = AssinaturaMinisterio.objects.filter(ministerio=ministerio).first()
                    if assinatura:
                        status_anterior = assinatura.status
                        plano_anterior = assinatura.plano
                        ciclo_anterior = assinatura.ciclo_pagamento

                        # Somente pagamento comprovado altera plano ou período.
                        if status_interno == 'ativa':
                            status_interno = assinatura.status
                        elif stripe_status in ('past_due', 'unpaid'):
                            status_interno = ('pendente_pagamento' if assinatura.status != 'cancelada'
                                and recorrencia_paga_nao_conciliada(assinatura) else assinatura.status)
                        assinatura.status = status_interno
                        assinatura.save(update_fields=['status'])
                        from configuracao.services_assinatura import registrar_evento_funil

                        if status_interno == 'cancelada' and status_anterior != 'cancelada':
                            registrar_evento_funil(
                                'plano_cancelado',
                                ministerio=ministerio,
                                plano=assinatura.plano,
                                ciclo_pagamento=assinatura.ciclo_pagamento,
                            )

                        logger.info(
                            f"Assinatura do ministério '{ministerio.nome_fantasia}' atualizada: "
                            f"status={status_interno} via customer.subscription.updated."
                        )
            except Ministerio.DoesNotExist:
                logger.warning(f"customer.subscription.updated: customer {stripe_customer_id} não encontrado no banco.")
            except Exception as e:
                logger.error(f"Erro ao processar customer.subscription.updated: {e}")
                return HttpResponse(status=500)

    return HttpResponse(status=200)



@staff_member_required
def validar_imagens_perfil(request):
    try:
        resultados = []
        for perfil in PerfilUsuario.objects.filter(foto_perfil__isnull=False):
            status = '✅ OK'
            resultados.append({
                'usuario': perfil.user.get_full_name() or perfil.user.username,
                'ministerio': perfil.ministerio.nome_fantasia if perfil.ministerio else '',
                'imagem': perfil.foto_perfil,
                'status': status
            })
            
        context = {
            'title': 'Validação de Imagens de Perfil',
            'resultados': resultados,
        }
        
        if request.path.startswith('/admin/'):
            template_name = 'admin/configuracao/validar_imagens.html'
        else:
            template_name = 'configuracao/validacao_imagens_sistema.html'
            
        return render(request, template_name, context)
        
    except Exception as e:
        messages.error(request, str(e))
        if request.path.startswith('/admin/'):
            return redirect('admin:index')
        return redirect('dashboard')
