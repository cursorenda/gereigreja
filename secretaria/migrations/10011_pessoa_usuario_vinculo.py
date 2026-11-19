import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('secretaria', '10010_reconciliacao_pastoral'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='PessoaUsuarioVinculo',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('revisao', models.PositiveIntegerField()),
                ('inicio', models.DateTimeField(default=django.utils.timezone.now)),
                ('fim', models.DateTimeField(blank=True, null=True)),
                ('motivo', models.TextField()),
                ('origem', models.CharField(choices=[('ADMIN', 'Administração'), ('MEMBRO', 'Membro'), ('BUILDER', 'Builder'), ('DEMO', 'Demo'), ('QA', 'QA local'), ('LOCAL_SEED', 'Seed local'), ('MAINTENANCE', 'Manutenção')], default='MAINTENANCE', max_length=12)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('criado_por', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='associacoes_pessoa_criadas', to=settings.AUTH_USER_MODEL)),
                ('encerrado_por', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='associacoes_pessoa_encerradas', to=settings.AUTH_USER_MODEL)),
                ('pessoa', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='vinculos_usuario', to='secretaria.pessoa')),
                ('usuario', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='vinculos_pessoa', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'ordering': ['pessoa_id', 'revisao'],
                'constraints': [
                    models.UniqueConstraint(condition=models.Q(fim__isnull=True), fields=('pessoa',), name='uniq_puv_pessoa_corrente'),
                    models.UniqueConstraint(condition=models.Q(fim__isnull=True, usuario__isnull=False), fields=('usuario',), name='uniq_puv_usuario_corrente'),
                    models.UniqueConstraint(fields=('pessoa', 'revisao'), name='uniq_puv_pessoa_revisao'),
                    models.CheckConstraint(condition=models.Q(revisao__gt=0), name='puv_revisao_positiva'),
                    models.CheckConstraint(condition=models.Q(fim__isnull=True) | models.Q(fim__gte=models.F('inicio')), name='puv_datas_validas'),
                    models.CheckConstraint(condition=models.Q(fim__isnull=True, encerrado_por__isnull=True) | models.Q(fim__isnull=False, encerrado_por__isnull=False), name='puv_encerramento_com_autoria'),
                    models.CheckConstraint(condition=models.Q(origem__in=['ADMIN', 'MEMBRO', 'BUILDER', 'DEMO', 'QA', 'LOCAL_SEED', 'MAINTENANCE']), name='puv_origem_valida'),
                ],
            },
        ),
    ]
