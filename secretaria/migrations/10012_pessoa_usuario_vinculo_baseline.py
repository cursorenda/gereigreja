from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('secretaria', '10011_pessoa_usuario_vinculo'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RemoveConstraint(model_name='pessoausuariovinculo', name='puv_origem_valida'),
        migrations.AlterField(
            model_name='pessoausuariovinculo', name='origem',
            field=models.CharField(choices=[('BASELINE', 'Estado legado observado'), ('ADMIN', 'Administração'), ('MEMBRO', 'Membro'), ('BUILDER', 'Builder'), ('DEMO', 'Demo'), ('QA', 'QA local'), ('LOCAL_SEED', 'Seed local'), ('MAINTENANCE', 'Manutenção')], default='MAINTENANCE', max_length=12),
        ),
        migrations.AddConstraint(
            model_name='pessoausuariovinculo',
            constraint=models.CheckConstraint(condition=models.Q(origem__in=['BASELINE', 'ADMIN', 'MEMBRO', 'BUILDER', 'DEMO', 'QA', 'LOCAL_SEED', 'MAINTENANCE']), name='puv_origem_valida'),
        ),
    ]
