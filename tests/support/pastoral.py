"""Estado pastoral explícito para fixtures; nunca importar em produção."""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction

from configuracao.models import PerfilUsuario
from secretaria.models import Pessoa, PessoaUsuarioVinculo, StatusPessoa, TipoPessoa, ResponsabilidadePastoral, ReconciliacaoPastoralIgreja
from secretaria.services_reconciliacao_pastoral import (
    registrar_reconciliacao_identidade, registrar_reconciliacao_igreja,
    obter_reconciliacao_valida_identidade, obter_reconciliacao_valida_igreja,
)
from secretaria.services_responsabilidade_pastoral import designar_responsavel_pastoral, encerrar_responsabilidade_pastoral
from tests.support.pessoa_usuario import criar_pessoa_com_usuario_coerente, associar_pessoa_usuario_coerente


@transaction.atomic
def pastor_explicito_para_teste(usuario, igrejas=None, *, pessoa=None, suceder=False):
    """Factory opt-in: nenhum signal, patch de autorização ou sincronização por Group."""
    settings_module = str(settings.SETTINGS_MODULE or '')
    allowed_exact = {'core.settings_test', 'core.test_settings'}
    if not (settings_module in allowed_exact or settings_module.startswith('core.settings_test_')):
        raise ValidationError('Fixture pastoral exclusiva de banco de testes.')
    perfil = PerfilUsuario.objects.get(user=usuario)
    igrejas = list(igrejas if igrejas is not None else perfil.igrejas_permitidas.all())
    if not igrejas:
        raise ValidationError('Informe as Igrejas explícitas do pastor de teste.')
    owner = perfil.ministerio.administrador_principal
    person = pessoa or Pessoa.objects.filter(usuario=usuario).first()
    if person is not None and person.usuario_id is None:
        associar_pessoa_usuario_coerente(person, usuario, operador=owner)
    if person is None:
        tipo, _ = TipoPessoa.objects.get_or_create(nome='Fixture pastoral')
        status, _ = StatusPessoa.objects.get_or_create(nome='Ativo')
        person = criar_pessoa_com_usuario_coerente(usuario=usuario, operador=owner,
            igreja=igrejas[0], nome='Fixture pastoral técnica', tipo_pessoa=tipo, status_pessoa=status)
    link = PessoaUsuarioVinculo.objects.get(pessoa=person, fim__isnull=True)
    if obter_reconciliacao_valida_identidade(person, perfil.ministerio) is None:
        if person.reconciliacoes_pastorais.exists():
            raise ValidationError('Fixture não substitui decisão de identidade divergente.')
        registrar_reconciliacao_identidade(pessoa=person, estado='RECONCILED', revisado_por=owner,
            motivo='Reconciliação sintética reproduzível do dataset de teste.', vinculo_usuario_confirmado=link)
    for igreja in igrejas:
        current = ResponsabilidadePastoral.objects.filter(igreja=igreja, data_fim__isnull=True).first()
        sucedeu = False
        if current is not None and current.pessoa_id != person.pk:
            anterior = obter_reconciliacao_valida_igreja(igreja)
            if not suceder or anterior is None or anterior.responsabilidade_pastoral_confirmada_id != current.pk:
                raise ValidationError('Outro pastor explícito já ocupa a Igreja de teste.')
            encerrar_responsabilidade_pastoral(responsabilidade=current, usuario=owner)
            current = None
            sucedeu = True
        current = current or designar_responsavel_pastoral(pessoa=person, igreja=igreja, usuario=owner,
            motivo='Responsabilidade sintética reproduzível do dataset de teste.')
        review = obter_reconciliacao_valida_igreja(igreja)
        if review is None:
            if not sucedeu and ReconciliacaoPastoralIgreja.objects.filter(igreja=igreja).exists():
                raise ValidationError('Fixture não substitui revisão de Igreja divergente.')
            registrar_reconciliacao_igreja(igreja=igreja, estado='RECONCILED', revisado_por=owner,
                motivo='Reconciliação sintética reproduzível do dataset de teste.',
                responsabilidade_pastoral_confirmada=current)
        elif review.responsabilidade_pastoral_confirmada_id != current.pk:
            raise ValidationError('Fixture não substitui geração pastoral revisada.')
    usuario._state.fields_cache.pop('membro_secretaria', None)
    return person
