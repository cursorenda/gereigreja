"""Integração da vitrine pública com os vínculos e contextos oficiais."""

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from escola_biblica.models import Turma

from contas.contexto_atuacao import resolver_contextos_atuacao
from contas.services_contextos import preparar_vinculos_contextos


DEMO_USERNAME = 'acesso_demonstracao'
DEMO_CONTEXT_TYPES = frozenset({
    'admin-ministerio', 'pastor-local', 'secretario-local', 'tesoureiro',
    'equipe-eventos', 'superintendente-ebd', 'professor-ebd', 'membro',
})


def obter_ou_criar_identidade_demonstracao():
    """Bootstrap local da identidade; não prepara tenant, permissões ou contextos."""
    usuario, criado = get_user_model().objects.get_or_create(
        username=DEMO_USERNAME,
        defaults={'first_name': 'Visitante GereIgreja', 'email': 'visitante@example.invalid'},
    )
    if criado:
        # Entrada pública explicitamente dedicada, sem credencial compartilhada.
        usuario.set_unusable_password()
        usuario.save(update_fields=['password'])
    get_user_model().objects.filter(pk=usuario.pk, email='showcase@example.invalid').update(email='visitante@example.invalid')
    return usuario


@transaction.atomic
def preparar_identidade_demonstracao(*, ministerio, igreja):
    if not ministerio.is_demo or not ministerio.ativo or igreja.ministerio_id != ministerio.pk:
        raise ValidationError('A vitrine exige tenant Demo ativo e igreja coerente.')
    usuario = obter_ou_criar_identidade_demonstracao()
    try:
        turma = Turma.objects.get(
            igreja=igreja, ano_letivo__ano=timezone.localdate().year, membros__usuario=usuario,
        )
    except Turma.DoesNotExist:
        turma = None
    except Turma.MultipleObjectsReturned as exc:
        raise ValidationError('Há múltiplas turmas da identidade Demo; nenhuma foi escolhida arbitrariamente.') from exc
    contextos = preparar_vinculos_contextos(
        usuario=usuario, igreja=igreja, tipos=DEMO_CONTEXT_TYPES, turma_docente=turma,
    )
    turma = Turma.objects.select_related('classe').get(
        igreja=igreja, ano_letivo__ano=timezone.localdate().year, membros__usuario=usuario,
    )
    # Somente rótulos da fixture dedicada; os IDs e referências são preservados.
    nome_tecnico = f'Showcase {usuario.pk}'
    if turma.classe.nome == nome_tecnico:
        turma.classe.nome = 'Bereanos'
        turma.classe.full_clean()
        turma.classe.save(update_fields=['nome', 'updated_at'])
    if turma.nome == nome_tecnico:
        turma.nome = 'Adultos — Estudo Bíblico'
        turma.save(update_fields=['nome', 'updated_at'])
    if len(contextos) != len(DEMO_CONTEXT_TYPES) or {ctx.tipo for ctx in contextos} != DEMO_CONTEXT_TYPES:
        raise ValidationError('A identidade Demo contém vínculos fora do conjunto comercial.')
    return usuario


def obter_identidade_demonstracao():
    """Identidade designada no servidor; nunca recebe um username do cliente."""
    return get_user_model().objects.get(
        username=DEMO_USERNAME, is_active=True, is_superuser=False, is_staff=False,
        perfil__ministerio__is_demo=True, perfil__ministerio__ativo=True,
    )


def contextos_demonstracao_validos(usuario):
    contextos = resolver_contextos_atuacao(usuario)
    if len(contextos) != len(DEMO_CONTEXT_TYPES) or {ctx.tipo for ctx in contextos} != DEMO_CONTEXT_TYPES:
        raise ValidationError('Os vínculos comerciais precisam ser preparados pelo comando.')
    return contextos
