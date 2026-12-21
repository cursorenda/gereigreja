# Generated manually (local) - NÃO aplicar no banco da aplicação.

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('configuracao', '0048_ministerio_jornada_estrutura_organizada_em'),
    ]

    operations = [
        migrations.AddField(
            model_name='ministerio',
            name='jornada_implantacao_funcao',
            field=models.CharField(blank=True, choices=[('pastor_responsavel', 'Pastor responsável pela igreja'), ('secretario', 'Secretário(a)'), ('tesoureiro', 'Tesoureiro(a)'), ('dirigente', 'Dirigente / líder local'), ('ajudando_implantacao', 'Estou ajudando na implantação'), ('outro', 'Outra função')], default='', help_text='Declaração informativa de quem está configurando a igreja. Não comprova autoridade pastoral e não concede permissões.', max_length=40, verbose_name='Jornada: função declarada na implantação'),
        ),
        migrations.AddField(
            model_name='ministerio',
            name='jornada_implantacao_conduz',
            field=models.CharField(blank=True, choices=[('sim', 'Sim, vou conduzir a implantação'), ('nao', 'Não vou conduzir a implantação')], default='', help_text='Indica se a pessoa que respondeu está conduzindo a implantação. Não nomeia outra pessoa e não concede permissões.', max_length=20, verbose_name='Jornada: conduz a implantação'),
        ),
        migrations.AddField(
            model_name='ministerio',
            name='jornada_implantacao_atualizada_em',
            field=models.DateTimeField(blank=True, help_text='Data/hora da última atualização da declaração de implantação (Jornada).', null=True, verbose_name='Jornada: identificação da implantação atualizada em'),
        ),
        migrations.AddField(
            model_name='ministerio',
            name='jornada_implantacao_registrada_por',
            field=models.ForeignKey(blank=True, help_text='Usuário que registrou/atualizou a declaração de implantação. Registro compartilhado do ministério; não concede permissões.', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='jornadas_implantacao_registradas', to=settings.AUTH_USER_MODEL, verbose_name='Jornada: identificação registrada por'),
        ),
    ]
