import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('configuracao', '0043_ministerio_is_demo'),
        ('secretaria', '10008_pessoa_naturalidade_cidade'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='ResponsabilidadePastoral',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('data_inicio', models.DateField(default=django.utils.timezone.localdate)),
                ('data_fim', models.DateField(blank=True, null=True)),
                ('motivo', models.TextField(blank=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('criado_por', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='responsabilidades_pastorais_criadas', to=settings.AUTH_USER_MODEL)),
                ('encerrado_por', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='responsabilidades_pastorais_encerradas', to=settings.AUTH_USER_MODEL)),
                ('igreja', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='responsabilidades_pastorais', to='configuracao.igreja')),
                ('pessoa', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='responsabilidades_pastorais', to='secretaria.pessoa')),
            ],
            options={
                'ordering': ['igreja_id', '-data_inicio', '-pk'],
                'constraints': [
                    models.UniqueConstraint(condition=models.Q(data_fim__isnull=True), fields=('igreja',), name='uniq_pastoral_vigente_igreja'),
                    models.CheckConstraint(condition=models.Q(data_fim__isnull=True) | models.Q(data_fim__gte=models.F('data_inicio')), name='pastoral_datas_validas'),
                    models.CheckConstraint(condition=models.Q(data_fim__isnull=True, encerrado_por__isnull=True) | models.Q(data_fim__isnull=False, encerrado_por__isnull=False), name='pastoral_encerramento_autoria'),
                ],
            },
        ),
    ]
