import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    # Preflight obrigatório: zero RECONCILED legadas sem estado confirmado.
    # Schema-only: não inferir gerações nem converter decisões antigas.
    dependencies = [('secretaria', '10014_reconciliacao_identidade_geracao')]

    operations = [
        migrations.AddField(
            model_name='reconciliacaopastoraligreja',
            name='responsabilidade_pastoral_confirmada',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                    related_name='reconciliacoes_igreja_confirmadas',
                                    to='secretaria.responsabilidadepastoral'),
        ),
        migrations.AddField(
            model_name='reconciliacaopastoraligreja',
            name='sem_responsavel_confirmado',
            field=models.BooleanField(default=False),
        ),
        migrations.AddConstraint(
            model_name='reconciliacaopastoraligreja',
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(estado='RECONCILED', responsabilidade_pastoral_confirmada__isnull=False, sem_responsavel_confirmado=False)
                    | models.Q(estado='RECONCILED', responsabilidade_pastoral_confirmada__isnull=True, sem_responsavel_confirmado=True)
                    | models.Q(estado__in=['CONFLICT', 'SUSPENDED'], responsabilidade_pastoral_confirmada__isnull=True, sem_responsavel_confirmado=False)
                ),
                name='rec_igreja_estado_confirmado',
            ),
        ),
    ]
