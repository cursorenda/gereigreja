"""Admin para modelos de membros, tipos, status, acompanhamento e histórico."""
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction

from core.admin_mixins import DataTransicaoHierarchyMixin

from .forms_admin_membros import MembroAdminForm
from .models import AcompanhamentoVisita, Membro, Pessoa, OrigemPessoaUsuarioVinculo, StatusHistorico, StatusPessoa, Tag, TipoPessoa
from .services_pessoa_usuario import associar_usuario_a_pessoa, desvincular_usuario_da_pessoa


class ErroAssociacaoMembroAdmin(ValidationError):
    """Falha local de associação, reapresentada somente após o rollback."""


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ('nome', 'cor', 'descricao')
    search_fields = ('nome', 'descricao')
    ordering = ('nome',)


@admin.register(TipoPessoa)
class TipoPessoaAdmin(admin.ModelAdmin):
    list_display = ('nome', 'descricao')
    search_fields = ('nome',)
    ordering = ('nome',)


@admin.register(StatusPessoa)
class StatusPessoaAdmin(admin.ModelAdmin):
    list_display = ('nome', 'cor_associada', 'descricao')
    list_filter = ()
    search_fields = ('nome',)
    ordering = ('nome',)


@admin.register(Membro)
class MembroAdmin(admin.ModelAdmin):
    form = MembroAdminForm
    list_display = (
        'nome', 'igreja', 'tipo_pessoa', 'status_pessoa',
        'genero', 'nascimento', 'telefone',
        'data_primeira_visita', 'origem_visita', 'responsavel_acompanhamento', 'status_acompanhamento'
    )
    list_filter = (
        'igreja', 'tipo_pessoa', 'status_pessoa', 'status_acompanhamento',
        'genero', 'estado_civil', 'nascimento', 'tags'
    )
    search_fields = ('nome', 'apelido', 'cpf', 'rg', 'origem_visita', 'observacoes_visita')
    filter_horizontal = ('tags',)

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        error = getattr(request, '_membro_association_error', None)
        return type('MembroAdminRequestForm', (form,), {'association_error': error})

    def changeform_view(self, request, object_id=None, form_url='', extra_context=None):
        # Django envolve POST em atomic. Só renderizamos o erro depois de sair
        # dessa transação, garantindo rollback também de save_related/logs.
        try:
            return super().changeform_view(request, object_id, form_url, extra_context)
        except ErroAssociacaoMembroAdmin:
            request._membro_association_error = 'Não foi possível alterar a associação. Recarregue e confira o vínculo e o motivo; legado sem histórico exige baseline separado.'
            return super().changeform_view(request, object_id, form_url, extra_context)

    def save_model(self, request, obj, form, change):
        with transaction.atomic():
            if change:
                observado = Pessoa.objects.values_list('usuario_id', flat=True).get(pk=obj.pk)
                destino = form.cleaned_data['usuario'] if form.alterar_usuario else None
                ids = sorted({pk for pk in (observado, request.user.pk, destino.pk if destino else None) if pk is not None})
                # Mesma ordem do serviço central: Users por PK -> Pessoa.
                list(get_user_model().objects.select_for_update().filter(pk__in=ids).order_by('pk'))
                atual = Pessoa.objects.select_for_update().get(pk=obj.pk)
                if atual.usuario_id != observado:
                    raise ErroAssociacaoMembroAdmin('A associação mudou durante a gravação.')
                obj.refresh_from_db(fields=['usuario'])
                campos = [field.name for field in obj._meta.concrete_fields if not field.primary_key and field.name != 'usuario']
                obj.save(update_fields=campos)
            else:
                # ModelForm exclui usuario; INSERT nasce sem conta, antes do serviço.
                super().save_model(request, obj, form, change)
            if form.alterar_usuario:
                destino = form.cleaned_data['usuario']
                kwargs = dict(pessoa=obj, operador=request.user, motivo=form.cleaned_data['motivo_alteracao_usuario'],
                              vinculo_esperado=form.vinculo_esperado_id, origem=OrigemPessoaUsuarioVinculo.ADMIN)
                try:
                    if destino is None:
                        desvincular_usuario_da_pessoa(**kwargs)
                    else:
                        associar_usuario_a_pessoa(usuario=destino, **kwargs)
                except ValidationError as exc:
                    raise ErroAssociacaoMembroAdmin('Associação rejeitada pelo serviço central.') from exc
                obj.refresh_from_db(fields=['usuario'])


@admin.register(AcompanhamentoVisita)
class AcompanhamentoVisitaAdmin(admin.ModelAdmin):
    list_display = ('membro', 'data', 'responsavel', 'tipo_contato', 'resultado')
    list_filter = ('tipo_contato', 'responsavel', 'data')
    search_fields = ('membro__nome', 'resultado', 'observacao')
    autocomplete_fields = ['membro', 'responsavel', 'visita_grupo_casa']
    ordering = ('-data',)
    list_per_page = 25


@admin.register(StatusHistorico)
class StatusHistoricoAdmin(DataTransicaoHierarchyMixin, admin.ModelAdmin):
    list_display = (
        'membro', 'tipo_pessoa_anterior', 'tipo_pessoa_novo',
        'status_pessoa_anterior', 'status_pessoa_novo',
        'data_transicao', 'registrado_por'
    )
    list_filter = ('data_transicao', 'registrado_por', 'tipo_pessoa_novo', 'status_pessoa_novo')
    search_fields = ('membro__nome', 'registrado_por__username')
    readonly_fields = ('data_transicao',)
    autocomplete_fields = [
        'membro', 'tipo_pessoa_anterior', 'tipo_pessoa_novo',
        'status_pessoa_anterior', 'status_pessoa_novo', 'registrado_por'
    ]
    ordering = ('-data_transicao',)
