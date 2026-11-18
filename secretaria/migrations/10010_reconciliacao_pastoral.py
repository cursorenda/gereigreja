import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('configuracao', '0043_ministerio_is_demo'),
        ('secretaria', '10009_responsabilidade_pastoral'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='ReconciliacaoPastoralIdentidade',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('estado', models.CharField(choices=[('RECONCILED', 'Revisão concluída'), ('CONFLICT', 'Conflito reconhecido'), ('SUSPENDED', 'Confirmação suspensa')], max_length=10)),
                ('revisao', models.PositiveIntegerField()),
                ('revisado_em', models.DateTimeField(default=django.utils.timezone.now)),
                ('motivo', models.TextField()),
                ('evidencias', models.JSONField(blank=True, default=dict)),
                ('substituida_em', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('ministerio', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='reconciliacoes_pastorais_identidades', to='configuracao.ministerio')),
                ('pessoa', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='reconciliacoes_pastorais', to='secretaria.pessoa')),
                ('revisado_por', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='%(class)s_revisadas', to=settings.AUTH_USER_MODEL)),
                ('usuario_confirmado', models.ForeignKey(blank=True, help_text='Snapshot administrativo; não prova continuidade da associação Pessoa/User.', null=True, on_delete=django.db.models.deletion.PROTECT, related_name='reconciliacoes_pastorais_confirmadas', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'ordering': ['pessoa_id', 'ministerio_id', '-revisao'],
                'constraints': [
                    models.CheckConstraint(condition=models.Q(revisao__gt=0), name='rec_ident_rev_positiva'),
                    models.CheckConstraint(condition=models.Q(estado__in=['RECONCILED', 'CONFLICT', 'SUSPENDED']), name='rec_ident_estado_valido'),
                    models.CheckConstraint(condition=models.Q(substituida_em__isnull=True) | models.Q(substituida_em__gte=models.F('revisado_em')), name='rec_ident_datas_validas'),
                    models.UniqueConstraint(condition=models.Q(substituida_em__isnull=True), fields=('pessoa', 'ministerio'), name='uniq_rec_ident_atual'),
                    models.UniqueConstraint(fields=('pessoa', 'ministerio', 'revisao'), name='uniq_rec_ident_revisao'),
                ],
            },
        ),
        migrations.CreateModel(
            name='ReconciliacaoPastoralIgreja',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('estado', models.CharField(choices=[('RECONCILED', 'Revisão concluída'), ('CONFLICT', 'Conflito reconhecido'), ('SUSPENDED', 'Confirmação suspensa')], max_length=10)),
                ('revisao', models.PositiveIntegerField()),
                ('revisado_em', models.DateTimeField(default=django.utils.timezone.now)),
                ('motivo', models.TextField()),
                ('evidencias', models.JSONField(blank=True, default=dict)),
                ('substituida_em', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('igreja', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='reconciliacoes_pastorais', to='configuracao.igreja')),
                ('ministerio_revisado', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='reconciliacoes_pastorais_igrejas', to='configuracao.ministerio')),
                ('revisado_por', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='%(class)s_revisadas', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'ordering': ['igreja_id', '-revisao'],
                'constraints': [
                    models.CheckConstraint(condition=models.Q(revisao__gt=0), name='rec_igreja_rev_positiva'),
                    models.CheckConstraint(condition=models.Q(estado__in=['RECONCILED', 'CONFLICT', 'SUSPENDED']), name='rec_igreja_estado_valido'),
                    models.CheckConstraint(condition=models.Q(substituida_em__isnull=True) | models.Q(substituida_em__gte=models.F('revisado_em')), name='rec_igreja_datas_validas'),
                    models.UniqueConstraint(condition=models.Q(substituida_em__isnull=True), fields=('igreja',), name='uniq_rec_igreja_atual'),
                    models.UniqueConstraint(fields=('igreja', 'revisao'), name='uniq_rec_igreja_revisao'),
                ],
            },
        ),
    ]
