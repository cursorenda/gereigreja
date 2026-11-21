"""Integração da vitrine pública com os vínculos e contextos oficiais."""

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from configuracao.models import Igreja, Ministerio, PerfilUsuario
from escola_biblica.models import Turma
from secretaria.models import OrigemPessoaUsuarioVinculo, Pessoa

from contas.contexto_atuacao import resolver_contextos_atuacao
from contas.services_contextos import preparar_vinculos_contextos, preparar_responsabilidade_pastoral_sintetica


DEMO_USERNAME = 'acesso_demonstracao'
DEMO_OWNER_USERNAME = 'gereigreja_demo_owner'
DEMO_CONTEXT_TYPES = frozenset({
    'admin-ministerio', 'pastor-local', 'secretario-local', 'tesoureiro',
    'equipe-eventos', 'superintendente-ebd', 'professor-ebd', 'membro',
})


@transaction.atomic
def obter_ou_criar_proprietario_demonstracao():
    """Identidade estrutural dedicada; colisões não são convertidas em silêncio."""
    usuario, criado = get_user_model().objects.get_or_create(
        username=DEMO_OWNER_USERNAME,
        defaults={'first_name': 'Proprietário técnico Demo', 'email': 'demo.owner@example.invalid',
                  'is_active': True, 'is_staff': False, 'is_superuser': False},
    )
    if criado:
        usuario.set_unusable_password()
        usuario.save(update_fields=['password'])
    usuario = get_user_model().objects.select_for_update().get(pk=usuario.pk)
    if (not usuario.is_active or usuario.is_staff or usuario.is_superuser
            or usuario.has_usable_password() or usuario.groups.exists()
            or usuario.user_permissions.exists()):
        raise ValidationError('A identidade proprietária existente não atende ao contrato técnico.')
    if PerfilUsuario.objects.filter(user=usuario).exists() or Pessoa.objects.filter(usuario=usuario).exists():
        raise ValidationError('A identidade técnica não pode reutilizar perfil ou Pessoa de outro fluxo.')
    if Ministerio.objects.filter(administrador_principal=usuario).exclude(
        nome_fantasia='DEMONSTRAÇÃO', is_demo=True,
    ).exists():
        raise ValidationError('A identidade técnica já administra outro tenant.')
    return usuario


@transaction.atomic
def preparar_propriedade_demonstracao(*, ministerio):
    """Transfere somente a propriedade atual; mantém todas as FKs históricas."""
    atual = Ministerio.objects.select_for_update().select_related('administrador_principal').get(pk=ministerio.pk)
    if atual.nome_fantasia != 'DEMONSTRAÇÃO' or not atual.is_demo or not atual.ativo:
        raise ValidationError('A propriedade técnica exige a vitrine Demo oficial ativa.')
    proprietario = obter_ou_criar_proprietario_demonstracao()
    if atual.administrador_principal_id != proprietario.pk and atual.administrador_principal.username not in {
        'admin_demo', DEMO_USERNAME,
    }:
        raise ValidationError('Proprietário atual não reconhecido; exige revisão explícita.')
    legado = get_user_model().objects.select_for_update().filter(username='admin_demo').first()
    if legado is not None:
        if (legado.is_superuser
                or Ministerio.objects.filter(administrador_principal=legado).exclude(pk=atual.pk).exists()
                or PerfilUsuario.objects.filter(user=legado).exclude(ministerio=atual).exists()
                or Igreja.objects.filter(usuarios_permitidos__user=legado).exclude(ministerio=atual).exists()
                or Pessoa.objects.filter(usuario=legado).exclude(igreja__ministerio=atual).exists()):
            raise ValidationError('Identidade histórica incompatível ou vinculada a outro tenant; operação revertida.')
    if atual.administrador_principal_id != proprietario.pk:
        Ministerio.objects.filter(pk=atual.pk).update(administrador_principal=proprietario)
    if legado is not None and (legado.is_active or legado.is_staff):
        # Flags operacionais atuais, sem save/signals nem reescrita de autoria.
        get_user_model().objects.filter(pk=legado.pk).update(is_active=False, is_staff=False)
    ministerio.administrador_principal = proprietario
    return proprietario


def obter_ou_criar_identidade_demonstracao():
    """Bootstrap local da identidade; não prepara tenant, permissões ou contextos."""
    usuario, criado = get_user_model().objects.get_or_create(
        username=DEMO_USERNAME,
        defaults={'first_name': 'Visitante GereIgreja', 'email': 'visitante@example.invalid'},
    )
    if criado or usuario.has_usable_password():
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
        operador=ministerio.administrador_principal, origem=OrigemPessoaUsuarioVinculo.DEMO,
        dataset_pastoral='demo',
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
    proprietario = obter_ou_criar_proprietario_demonstracao()
    ministerio.refresh_from_db()
    if ministerio.administrador_principal_id != proprietario.pk:
        raise ValidationError('A responsabilidade sintética exige o proprietário técnico da Demo.')
    preparar_responsabilidade_pastoral_sintetica(
        pessoa=Pessoa.objects.get(usuario=usuario), igreja=igreja, operador=proprietario,
        motivo='Responsabilidade pastoral sintética do dataset Demo, criada para que o contexto Pastor Local exercite a mesma arquitetura de autorização do domínio real.',
    )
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
