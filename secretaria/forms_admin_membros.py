"""Formulário local do Admin: associação não participa de construct_instance."""

from django import forms
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db.models import Exists, OuterRef, Subquery

from .models import Membro, Pessoa, PessoaUsuarioVinculo


class MembroAdminForm(forms.ModelForm):
    usuario = forms.ModelChoiceField(queryset=get_user_model().objects.all(), required=False, label='Usuário do Sistema')
    motivo_alteracao_usuario = forms.CharField(required=False, label='Motivo da alteração de usuário', widget=forms.Textarea)
    vinculo_usuario_esperado = forms.CharField(widget=forms.HiddenInput)
    association_error = None
    token_salt = 'secretaria.membro-admin.associacao'

    class Meta:
        model = Membro
        fields = '__all__'
        # Campo auxiliar declarado acima, nunca atribuído à instância pelo ModelForm.
        exclude = ('usuario',)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        pessoa_id = self.instance.pk
        self._association_snapshot = self._ler_snapshot(pessoa_id)
        self.initial['usuario'] = self._association_snapshot['usuario_id']
        self.initial['vinculo_usuario_esperado'] = signing.dumps({
            'pessoa': pessoa_id, 'usuario': self._association_snapshot['usuario_id'],
            'vinculo': self._association_snapshot['vinculo_id'],
        }, salt=self.token_salt)

    @staticmethod
    def _ler_snapshot(pessoa_id):
        if pessoa_id is None:
            return {'usuario_id': None, 'vinculo_id': None}
        historico = PessoaUsuarioVinculo.objects.filter(pessoa_id=OuterRef('pk'))
        corrente = historico.filter(fim__isnull=True).order_by()
        # Uma única instrução SQL observa projeção e geração no mesmo snapshot,
        # inclusive quando não há histórico. Sem transação/locks no GET.
        snapshot = Pessoa.objects.filter(pk=pessoa_id).annotate(
            vinculo_id=Subquery(corrente.values('pk')[:1]),
            vinculo_usuario_id=Subquery(corrente.values('usuario_id')[:1]),
            tem_historico=Exists(historico),
        ).values('usuario_id', 'vinculo_id', 'vinculo_usuario_id', 'tem_historico').first()
        if snapshot is None:
            raise PermissionDenied('Pessoa indisponível; recarregue o formulário.')
        if snapshot['vinculo_id'] is not None:
            if snapshot['vinculo_usuario_id'] != snapshot['usuario_id']:
                raise PermissionDenied('Projeção e histórico de associação divergem; é necessária revisão administrativa.')
        elif snapshot['tem_historico']:
            raise PermissionDenied('Histórico de associação sem vínculo corrente; é necessária revisão administrativa.')
        return snapshot

    def clean(self):
        cleaned = super().clean()
        self.alterar_usuario = False
        if self.association_error:
            raise forms.ValidationError(self.association_error)
        token = cleaned.get('vinculo_usuario_esperado')
        if not token or 'usuario' not in cleaned:
            return cleaned
        try:
            esperado = signing.loads(token, salt=self.token_salt)
        except signing.BadSignature:
            raise forms.ValidationError('A referência da associação é inválida; recarregue o formulário.')
        if esperado.get('pessoa') != self.instance.pk:
            raise forms.ValidationError('A referência pertence a outra Pessoa; recarregue o formulário.')
        self.vinculo_esperado_id = esperado.get('vinculo')
        escolhido = cleaned['usuario']
        self.alterar_usuario = (escolhido.pk if escolhido else None) != esperado.get('usuario')
        if self.alterar_usuario:
            if not cleaned.get('motivo_alteracao_usuario'):
                self.add_error('motivo_alteracao_usuario', 'Informe o motivo da alteração de usuário.')
            if self.instance.pk:
                atual = PessoaUsuarioVinculo.objects.filter(pessoa_id=self.instance.pk, fim__isnull=True).first()
                if (atual.pk if atual else None) != self.vinculo_esperado_id:
                    self.add_error('usuario', 'A associação mudou; recarregue o formulário.')
                elif atual is not None and atual.usuario_id != esperado.get('usuario'):
                    self.add_error('usuario', 'A referência não corresponde ao User observado; recarregue o formulário.')
                elif atual is None and (esperado.get('usuario') is not None or self._association_snapshot['usuario_id'] is not None):
                    self.add_error('usuario', 'Associação legada sem histórico; requer baseline administrativo separado.')
        return cleaned
