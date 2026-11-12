# c:\Gereigreja\comunicacao\signals.py
from django.db.models.signals import post_save
from django.db import transaction
from django.db.models import Q
from django.dispatch import receiver
from .models import Aviso
from notificacoes.models import Notificacao
from configuracao.models import PerfilUsuario # Para pegar todos os usuários do ministério
from django.urls import reverse # Para gerar a URL da notificação

@receiver(post_save, sender=Aviso)
def create_aviso_notification(sender, instance, created, **kwargs):
    if created and instance.publicado:
        # O M2M é gravado depois do primeiro save; só consumir o escopo final.
        transaction.on_commit(lambda aviso_id=instance.pk: _notificar_aviso_publicado(aviso_id))


def _notificar_aviso_publicado(aviso_id):
    aviso = Aviso.objects.filter(pk=aviso_id, publicado=True).first()
    if aviso is None:
        return
    perfis = PerfilUsuario.objects.filter(ministerio=aviso.ministerio, user__is_active=True)
    destinos = list(aviso.igrejas_destino.values_list('pk', flat=True))
    if destinos:
        perfis = perfis.filter(
            Q(igrejas_permitidas__pk__in=destinos)
            | Q(user__membro_secretaria__igreja_id__in=destinos),
        ).distinct()
    notification_url = reverse('comunicacao:detalhe_aviso', kwargs={'pk': aviso.pk})
    for perfil in perfis.exclude(user_id=aviso.autor_id):
        Notificacao.objects.create(
            user_id=perfil.user_id, ministerio=aviso.ministerio,
            message=f"Um novo aviso foi publicado: '{aviso.titulo}'",
            notification_type='aviso', url=notification_url, content_object=aviso,
        )


@receiver(post_save, sender='financeiro.Receitas')
def enviar_whatsapp_agradecimento_dizimo(sender, instance, created, **kwargs):
    # O agradecimento de dízimo passou a ser agendado no fechamento de caixa.
    return
