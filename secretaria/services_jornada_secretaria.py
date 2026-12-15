from django.db import transaction
from django.utils import timezone

from secretaria.models import JornadaSecretariaProgresso, Membro


def get_progresso(igreja):
    """Leitura: não cria registro (estado inicial pode ser exibido sem gravar)."""
    if not igreja or not getattr(igreja, 'pk', None):
        return None
    return JornadaSecretariaProgresso.objects.filter(igreja=igreja).first()


def iniciar_revisao_ficha(*, igreja, membro, user):
    """Abrir uma ficha inicia a revisão (idempotente para mesma ficha/igreja)."""
    if not igreja or not membro or getattr(membro, 'igreja_id', None) != igreja.id:
        return None
    with transaction.atomic():
        progresso = JornadaSecretariaProgresso.objects.select_for_update().filter(igreja=igreja).first()
        if progresso is None:
            progresso = JornadaSecretariaProgresso.objects.create(igreja=igreja)
        updates = []
        if not progresso.igreja_confirmada_em:
            progresso.igreja_confirmada_em = timezone.now()
            updates.append('igreja_confirmada_em')
        # só marca início se ainda não conferiu; preserva início existente
        if not progresso.ficha_conferida_em and not progresso.ficha_revisao_iniciada_em:
            progresso.ficha_revisao_iniciada_em = timezone.now()
            progresso.ficha_revisao_membro = membro
            if getattr(user, 'is_authenticated', False):
                progresso.ficha_revisao_iniciada_por = user
            updates += ['ficha_revisao_iniciada_em', 'ficha_revisao_membro', 'ficha_revisao_iniciada_por']
        if updates:
            progresso.save(update_fields=updates + ['atualizado_em'])
        return progresso


def confirmar_ficha(*, igreja, membro, user):
    """Só conta quando a pessoa confirma \"Conferi a ficha\". Idempotente."""
    if not igreja or not membro or getattr(membro, 'igreja_id', None) != igreja.id:
        return None, 'Ficha inválida para a igreja em uso.'
    with transaction.atomic():
        progresso = JornadaSecretariaProgresso.objects.select_for_update().filter(igreja=igreja).first()
        if progresso is None:
            progresso = JornadaSecretariaProgresso.objects.create(igreja=igreja)
        now = timezone.now()
        updates = []
        if not progresso.igreja_confirmada_em:
            progresso.igreja_confirmada_em = now
            updates.append('igreja_confirmada_em')
        if not progresso.ficha_revisao_iniciada_em:
            progresso.ficha_revisao_iniciada_em = now
            progresso.ficha_revisao_membro = membro
            if getattr(user, 'is_authenticated', False):
                progresso.ficha_revisao_iniciada_por = user
            updates += ['ficha_revisao_iniciada_em', 'ficha_revisao_membro', 'ficha_revisao_iniciada_por']
        if not progresso.ficha_conferida_em:
            progresso.ficha_conferida_em = now
            progresso.ficha_conferida_membro = membro
            if getattr(user, 'is_authenticated', False):
                progresso.ficha_conferida_por = user
            updates += ['ficha_conferida_em', 'ficha_conferida_membro', 'ficha_conferida_por']
        if updates:
            progresso.save(update_fields=updates + ['atualizado_em'])
        return progresso, None
