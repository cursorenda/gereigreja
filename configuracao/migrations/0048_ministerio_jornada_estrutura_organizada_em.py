# Generated manually (local) - NÃO aplicar no banco da aplicação.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('configuracao', '0047_ministerio_permite_congregacao_direto_sede'),
    ]

    operations = [
        migrations.AddField(
            model_name='ministerio',
            name='jornada_estrutura_organizada_em',
            field=models.DateTimeField(blank=True, help_text='Data/hora em que a primeira meta das Jornadas (Organize a estrutura da sua igreja) foi confirmada para este ministério.', null=True, verbose_name='Jornada: estrutura organizada em'),
        ),
    ]
