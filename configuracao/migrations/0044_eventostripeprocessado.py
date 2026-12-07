from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('configuracao', '0043_ministerio_is_demo')]
    operations = [
        migrations.CreateModel(
            name='EventoStripeProcessado',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('evento_id', models.CharField(max_length=255, unique=True)),
                ('tipo', models.CharField(max_length=100)),
                ('objeto_id', models.CharField(blank=True, default='', max_length=255)),
                ('processado_em', models.DateTimeField(auto_now_add=True)),
                ('ministerio', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='eventos_stripe_processados', to='configuracao.ministerio')),
            ],
        ),
    ]
