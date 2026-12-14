from django.urls import path, include
from . import views
from .views_test_tag import test_tag_form_view
from .views_importacao import importar_pessoas


app_name = 'secretaria'

urlpatterns = [
    path('acompanhamento-visita/<int:acompanhamento_id>/ver/', views.ver_acompanhamento_visita, name='ver_acompanhamento_visita'),
    path('acompanhamento-visita/<int:acompanhamento_id>/editar/', views.editar_acompanhamento_visita, name='editar_acompanhamento_visita'),
    path('acompanhamento-visita/<int:acompanhamento_id>/excluir/', views.excluir_acompanhamento_visita, name='excluir_acompanhamento_visita'),
    path('visitacao/', views.central_visitacao, name='central_visitacao'),
    path('acompanhamentos-visita/escolher-pessoa/', views.escolher_pessoa_para_acompanhamento, name='escolher_pessoa_para_acompanhamento'),
    path('autocomplete_nome/', views.autocomplete_nome, name='autocomplete_nome'),
    # Página geral de acompanhamentos de visita
    path('acompanhamentos-visita/', views.lista_acompanhamentos_visita, name='acompanhamentos_visita'),
    path('', views.index, name='index'), # Esta URL agora será /sistema/
    path('dashboard/', views.dashboard, name='dashboard'),
    path('dashboard/exportar-csv/', views.exportar_dashboard_csv, name='exportar_dashboard_csv'),
    path('certificados/apresentacao/', views.certificado_apresentacao, name='certificado_apresentacao'),
    path('certificados/batismo/', views.certificado_batismo, name='certificado_batismo'),
    path('documentos/carta-recomendacao/', views.carta_recomendacao, name='carta_recomendacao'),
    path('documentos/carteirinha/premium-1/', views.carteirinha_premium_1, name='carteirinha_premium_1'),
    path('documentos/carteirinha/validar/<str:token>/', views.validar_carteirinha_qr, name='carteirinha_validar_qr'),
    path('pessoas/', views.lista_membros, name='lista_membros'),
    path('pessoas/', views.lista_membros, name='lista_pessoas'),  # Alias para compatibilidade de templates
    path('pessoas/imprimir/', views.imprimir_lista_membros, name='imprimir_lista_membros'),
    # Redirecionamento da URL antiga para a nova
    path('membros/', views.redirect_pessoas, name='redirect_pessoas'),  # Redirecionamento legado
    # Cadastro público via link único por igreja
    path('cadastro/igreja/<int:igreja_id>/', views.cadastro_publico_igreja, name='cadastro_publico_igreja'),
    # Etapa 1: Pré-cadastro (dados básicos)
    path('pessoas/pre-cadastro/', views.pre_cadastro, name='pre_cadastro'),
    # Etapa 2: Cadastro detalhado (dados adicionais)
    path('pessoas/cadastro-detalhado/<int:pessoa_id>/', views.cadastro_detalhado, name='cadastro_detalhado'),
    # Etapa 3: Cadastro complementar (histórico, tags, acompanhamento)
    path('pessoas/cadastro-complementar/<int:pessoa_id>/', views.cadastro_complementar, name='cadastro_complementar'),
    # Cadastro antigo: mantido por compatibilidade e redirecionado para o fluxo premium
    path('pessoas/cadastrar/', views.pre_cadastro, name='cadastrar_membro'),
    path('pessoas/cadastrar-premium/', views.cadastro_premium_multietapas, name='cadastrar_membro_premium'),
    path('pessoas/<int:membro_id>/visualizar/', views.detalhe_membro, name='detalhe_membro'),
    path('pessoas/<int:membro_id>/editar/', views.editar_membro, name='editar_membro'),
    path('pessoas/<int:membro_id>/jornada/conferir-ficha/', views.confirmar_ficha_jornada, name='confirmar_ficha_jornada'),
    path('pessoas/<int:membro_id>/alternar-status/', views.alternar_status_membro, name='alternar_status_membro'),
    path('pessoas/<int:membro_id>/ficha-impressao/', views.ficha_membro_impressao, name='ficha_membro_impressao'), # NOVA URL
    path('painel-lideranca-secretaria/', views.painel_lideranca_secretaria, name='painel_lideranca_secretaria'),
     # --- NOVA URL PARA ADICIONAR HISTÓRICO MANUAL ---
    path('pessoas/<int:membro_id>/historico/adicionar-manual/', views.adicionar_historico_status_manual, name='adicionar_historico_status_manual'),
    # --- URL PARA O PORTAL DO MEMBRO ---
    path('portal/', views.portal_membro, name='portal_membro'),

    path('ajax/autocomplete_nome_membro/', views.autocomplete_nome_membro, name='autocomplete_nome_membro'),
    # Salvar nota pessoal do usuário
    path('ajax/salvar-nota/', views.salvar_nota_usuario, name='salvar_nota_usuario'),
    # Relatório de reunião de membros
    path('relatorio/reuniao-membros/', views.relatorio_reuniao_membros, name='relatorio_reuniao_membros'),
    path('linha-do-tempo/', views.linha_do_tempo, name='linha_do_tempo'),
    # --- NOVA URL PARA LISTAGEM DE CARGOS ---
    path('cargos/', views.lista_cargos, name='lista_cargos'),
    path('cargos/novo/', views.criar_cargo, name='criar_cargo'),
    path('cargos/<int:cargo_id>/editar/', views.editar_cargo, name='editar_cargo'),
    path('cargos/<int:cargo_id>/excluir/', views.excluir_cargo, name='excluir_cargo'),
    path('cargos/<int:cargo_id>/ocupantes/', views.gerenciar_ocupantes, name='gerenciar_ocupantes'),
    # --- URL para registrar acompanhamento de visita ---
    path('pessoas/<int:membro_id>/acompanhamento-visita/', views.registrar_acompanhamento_visita, name='registrar_acompanhamento_visita'),
    # --- VISITANTES (removido: agora visitante é membro com tipo_pessoa=Visitante) ---
    path('recepcao-evento/', views.registrar_presenca_visitante_evento, name='registrar_presenca_visitante_evento'),
    path('ajax/buscar_visitantes/', views.buscar_visitantes, name='buscar_visitantes'),
    path('visitantes/', views.lista_visitantes, name='lista_visitantes'),
    path('visitantes/cadastrar/', views.cadastrar_visitante, name='cadastrar_visitante'),
    path('visitantes/criar-parcial/', views.criar_visitante_parcial, name='criar_visitante_parcial'),
    path('visitantes/registrar-presenca-ajax/', views.ajax_registrar_presenca_evento, name='ajax_registrar_presenca_evento'),
    path('visitantes/presencas-por-evento/', views.ajax_get_presencas_evento, name='ajax_get_presencas_evento'),
    path('autocomplete_nome/', views.autocomplete_nome, name='autocomplete_nome'),
    # URLs para Grupos/Casas
    path('grupos-casa/', views.lista_grupos_casa, name='lista_grupos_casa'),
    path('grupos-casa/limpar-vazios/', views.limpar_grupos_casa_vazios, name='limpar_grupos_casa_vazios'),
    path('grupos-casa/ajax/buscar-pessoas/', views.buscar_pessoas_grupo_casa, name='buscar_pessoas_grupo_casa'),
    path('grupos-casa/criar/', views.criar_grupo_casa, name='criar_grupo_casa'),
    path('grupos-casa/<int:grupo_id>/editar/', views.editar_grupo_casa, name='editar_grupo_casa'),
    path('grupos-casa/<int:grupo_id>/', views.detalhe_grupo_casa, name='detalhe_grupo_casa'),
    path('grupos-casa/<int:grupo_id>/reagrupar/', views.reagrupar_grupo_casa, name='reagrupar_grupo_casa'),
    path('grupos-casa/agrupar/preview/', views.agrupar_grupos_preview, name='agrupar_grupos_preview'),
    path('grupos-casa/agrupar/aplicar/', views.agrupar_grupos_apply, name='agrupar_grupos_apply'),
    path('tags/criar/', views.criar_tag, name='criar_tag'),
    path('tags/<int:tag_id>/editar/', views.editar_tag, name='editar_tag'),
    path('tags/<int:tag_id>/excluir/', views.excluir_tag, name='excluir_tag'),
    # URL de teste para o formulário de tags
    path('test-tag-form/', test_tag_form_view, name='test_tag_form'),
    # --- BULK EDIT PESSOAS ---
    path('pessoas/bulk-edit/', views.bulk_edit_pessoas, name='bulk_edit_pessoas'),
    path('ajax/desvincular_usuario_membro/', views.desvincular_usuario_membro, name='desvincular_usuario_membro'),
    path('pessoas/importar/', importar_pessoas, name='importar_pessoas'),

    # Transferência de membros entre igrejas do mesmo ministério
    path('', include('secretaria.transferencia_urls')),
    # URLs de equipe EBD / colaboradores
    path('', include('secretaria.urls_colaboradores')),

]
