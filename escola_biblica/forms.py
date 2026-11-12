from django import forms
from django.db.models import Prefetch, Q
from django.forms import BaseFormSet, formset_factory
from .models import Aluno, Turma, Frequencia, Licao, Avaliacao, Classe, OfertaClasse, Departamento, DEPARTAMENTOS_SUGERIDOS, TransferenciaAluno
from .services_escopo import (
    filtrar_alunos_por_igrejas, filtrar_classes_por_igrejas,
    filtrar_turmas_por_igrejas, igrejas_ebd_do_request,
)


def _get_request_scoped_churches(request):
    if request is None or not getattr(request, 'user', None) or not request.user.is_authenticated:
        return None

    return igrejas_ebd_do_request(request)

# Formulário para chamada de presença em lote
class ChamadaPresencaForm(forms.Form):
    aluno_id = forms.IntegerField(widget=forms.HiddenInput)
    nome = forms.CharField(label='Aluno', required=False, widget=forms.TextInput(attrs={'readonly': 'readonly', 'class': 'form-control-plaintext'}))
    presente = forms.BooleanField(label='Presente', required=False, initial=True)
    trouxe_biblia = forms.BooleanField(label='Bíblia', required=False, initial=False)
    trouxe_revista = forms.BooleanField(label='Revista', required=False, initial=False)
    trouxe_visitante = forms.BooleanField(label='Visitante', required=False, initial=False)
    trouxe_oferta = forms.BooleanField(label='Oferta', required=False, initial=False)

ChamadaPresencaFormSet = formset_factory(ChamadaPresencaForm, extra=0)

class ClasseForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        request = kwargs.pop('request', None)
        super().__init__(*args, **kwargs)

        igrejas = _get_request_scoped_churches(request)
        if 'igreja' in self.fields and igrejas is not None:
            self.fields['igreja'].queryset = igrejas.order_by('nome_igreja')
            if igrejas.count() == 1 and not self.instance.pk:
                self.fields['igreja'].initial = igrejas.first()

    class Meta:
        model = Classe
        fields = '__all__'


class AlunoForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        request = kwargs.pop('request', None)
        super().__init__(*args, **kwargs)

        igrejas = _get_request_scoped_churches(request)
        if igrejas is not None and 'turma' in self.fields:
            turmas = filtrar_turmas_por_igrejas(Turma.objects.all(), igrejas, request=request)
            if request is not None:
                from .services_permissoes import filtrar_turmas_para_usuario

                turmas = filtrar_turmas_para_usuario(turmas, request.user)
            self.fields['turma'].queryset = turmas.order_by('nome')

    class Meta:
        model = Aluno
        fields = ['nome', 'data_nascimento', 'turma', 'responsavel', 'telefone_responsavel', 'observacoes', 'ativo']

class TurmaForm(forms.ModelForm):
    class Meta:
        model = Turma
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        request = kwargs.pop('request', None)
        super().__init__(*args, **kwargs)
        # Filtra membros para mostrar apenas colaboradores com cargos de EBD ativos
        from secretaria.models import MembroCargo
        membros_ebd_ids = MembroCargo.objects.filter(
            cargo__is_ebd=True,
            data_fim__isnull=True
        ).values_list('membro_id', flat=True)
        if 'membros' in self.fields:
            queryset = self.fields['membros'].queryset.filter(chave__in=membros_ebd_ids).distinct()
            igrejas = _get_request_scoped_churches(request)
            if igrejas is not None:
                queryset = queryset.filter(igreja__in=igrejas).distinct()
            cargos_ativos = MembroCargo.objects.filter(
                cargo__is_ebd=True,
                data_fim__isnull=True,
            ).select_related('cargo')
            self.fields['membros'].queryset = queryset.prefetch_related(
                Prefetch('membrocargo_set', queryset=cargos_ativos),
            ).order_by('nome', 'chave')
            self.fields['membros'].label_from_instance = self._rotulo_colaborador_ebd
            widget_membros = forms.CheckboxSelectMultiple()
            widget_membros.choices = self.fields['membros'].choices
            self.fields['membros'].widget = widget_membros

        igrejas = _get_request_scoped_churches(request)
        if igrejas is not None:
            if 'igreja' in self.fields:
                self.fields['igreja'].queryset = igrejas.order_by('nome_igreja')
                if igrejas.count() == 1 and not self.instance.pk:
                    self.fields['igreja'].initial = igrejas.first()

            if 'classe' in self.fields:
                self.fields['classe'].queryset = filtrar_classes_por_igrejas(Classe.objects.all(), igrejas, request=request).order_by('nome')

    @staticmethod
    def _rotulo_colaborador_ebd(membro):
        cargos = sorted({
            vinculo.cargo.nome
            for vinculo in membro.membrocargo_set.all()
            if vinculo.cargo.is_ebd and vinculo.data_fim is None
        })
        return f"{membro.nome} — {', '.join(cargos)}" if cargos else membro.nome

class FrequenciaForm(forms.ModelForm):
    class Meta:
        model = Frequencia
        fields = '__all__'

class LicaoForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        request = kwargs.pop('request', None)
        super().__init__(*args, **kwargs)
        from secretaria.models import Membro, MembroCargo
        # Filtra membros que possuem cargo EBD ativo
        membros_ebd_ids = MembroCargo.objects.filter(
            cargo__is_ebd=True,
            data_fim__isnull=True
        ).values_list('membro_id', flat=True)
        igrejas = _get_request_scoped_churches(request)
        professores = Membro.objects.filter(chave__in=membros_ebd_ids)
        turmas = Turma.objects.all()
        if igrejas is not None:
            professores = professores.filter(igreja__in=igrejas).distinct()
            turmas = filtrar_turmas_por_igrejas(turmas, igrejas, request=request)

        if request is not None:
            from .services_permissoes import filtrar_turmas_para_usuario

            turmas = filtrar_turmas_para_usuario(turmas, request.user)

        self.fields['professor'].queryset = professores.order_by('nome')
        if 'turma' in self.fields:
            self.fields['turma'].queryset = turmas.order_by('nome')
        self.fields['professor'].label_from_instance = lambda obj: f"{obj}"  # Mostra nome completo do membro
    class Meta:
        model = Licao
        fields = ['turma', 'data', 'tema', 'descricao', 'material', 'observacoes', 'horario', 'status', 'professor']
        widgets = {
            'data': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'horario': forms.TimeInput(attrs={'type': 'time'}),
        }
    def clean_data(self):
        data = self.cleaned_data['data']
        # Garante que o campo data está no formato correto
        if data:
            return data.strftime('%Y-%m-%d')
        return data

class AvaliacaoForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        request = kwargs.pop('request', None)
        super().__init__(*args, **kwargs)

        aluno_queryset = Aluno.objects.filter(ativo=True)
        if self.instance.pk and self.instance.aluno_id:
            aluno_queryset = Aluno.objects.filter(Q(ativo=True) | Q(pk=self.instance.aluno_id))

        igrejas = _get_request_scoped_churches(request)
        turmas_professor = None
        if request is not None:
            from .services_permissoes import get_turmas_professor, usuario_pode_gerenciar_ebd

            if not usuario_pode_gerenciar_ebd(request.user):
                turmas_professor = get_turmas_professor(request.user)
        if igrejas is not None:
            if 'aluno' in self.fields:
                alunos = filtrar_alunos_por_igrejas(aluno_queryset, igrejas, request=request)
                if turmas_professor is not None:
                    alunos = alunos.filter(turma__in=turmas_professor)
                self.fields['aluno'].queryset = alunos.select_related('cadastro', 'turma').distinct().order_by('nome')
            if 'licao' in self.fields:
                licoes = Licao.objects.filter(turma__in=filtrar_turmas_por_igrejas(Turma.objects.all(), igrejas, request=request))
                if turmas_professor is not None:
                    licoes = licoes.filter(turma__in=turmas_professor)
                self.fields['licao'].queryset = licoes.distinct().order_by('-data', 'tema')

        if 'aluno' in self.fields:
            self.fields['aluno'].label_from_instance = lambda obj: f"{obj.cadastro.nome} - {obj.turma}{' (histórico)' if not obj.ativo else ''}"

    def clean(self):
        cleaned_data = super().clean()
        aluno = cleaned_data.get('aluno')
        licao = cleaned_data.get('licao')
        if not aluno or not licao or not aluno.cadastro_id:
            return cleaned_data

        if aluno.turma_id != licao.turma_id:
            raise forms.ValidationError(
                'Selecione um aluno matriculado na turma da licao.'
            )

        matricula_referencia = aluno.cadastro.get_matricula_referencia(data_referencia=licao.data)
        if matricula_referencia is not None and matricula_referencia.pk != aluno.pk:
            raise forms.ValidationError(
                f'Selecione a matrícula ativa do cadastro para a data da lição. Referência esperada: {matricula_referencia.turma}.'
            )

        return cleaned_data

    class Meta:
        model = Avaliacao
        fields = '__all__'



class OfertaClasseForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        request = kwargs.pop('request', None)
        super().__init__(*args, **kwargs)

        if 'classe' in self.fields:
            self.fields.pop('classe')

        igrejas = _get_request_scoped_churches(request)
        if igrejas is not None and 'turma' in self.fields:
            turmas = filtrar_turmas_por_igrejas(Turma.objects.all(), igrejas, request=request)
            if request is not None:
                from .services_permissoes import filtrar_turmas_para_usuario

                turmas = filtrar_turmas_para_usuario(turmas, request.user)
            self.fields['turma'].queryset = turmas.order_by('nome')

    class Meta:
        model = OfertaClasse
        fields = ['turma', 'data', 'valor', 'observacao']

class TransferenciaAlunoForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        request = kwargs.pop('request', None)
        super().__init__(*args, **kwargs)

        igrejas = _get_request_scoped_churches(request)
        if igrejas is not None:
            if 'aluno' in self.fields:
                self.fields['aluno'].queryset = filtrar_alunos_por_igrejas(Aluno.objects.all(), igrejas, request=request).order_by('nome')
            if 'turma_destino' in self.fields:
                turmas_destino = filtrar_turmas_por_igrejas(Turma.objects.all(), igrejas, request=request)
                if request is not None:
                    from .services_permissoes import filtrar_turmas_para_usuario

                    turmas_destino = filtrar_turmas_para_usuario(turmas_destino, request.user)
                self.fields['turma_destino'].queryset = turmas_destino.order_by('nome')

    class Meta:
        model = TransferenciaAluno
        fields = ['turma_destino', 'motivo']
        widgets = {
            'motivo': forms.TextInput(attrs={'placeholder': 'Motivo da transferência (opcional)'}),
        }


# Formulário para Departamento com sugestão de nomes
class DepartamentoForm(forms.ModelForm):
    class Meta:
        model = Departamento
        fields = '__all__'

    def get_suggested_names(self):
        return DEPARTAMENTOS_SUGERIDOS

class GerarCronogramaForm(forms.Form):
    turma = forms.ModelChoiceField(queryset=Turma.objects.all(), required=True)
    material = forms.CharField(required=False, widget=forms.TextInput())
    observacoes = forms.CharField(widget=forms.Textarea, required=False)
    status = forms.ChoiceField(choices=[('ativa', 'Ativa'), ('rascunho', 'Rascunho')], required=True)

    def __init__(self, *args, **kwargs):
        request = kwargs.pop('request', None)
        turmas = kwargs.pop('turmas', None)
        super().__init__(*args, **kwargs)

        if turmas is not None:
            self.fields['turma'].queryset = turmas.order_by('nome')
            return

        igrejas = _get_request_scoped_churches(request)
        if igrejas is not None:
            self.fields['turma'].queryset = filtrar_turmas_por_igrejas(Turma.objects.all(), igrejas, request=request).order_by('nome')
