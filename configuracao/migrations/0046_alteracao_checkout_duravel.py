from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('configuracao', '0045_alteracaoassinaturapaga')]
    operations = [
        migrations.AddField(model_name='alteracaoassinaturapaga', name='requisicao_checkout',
            field=models.JSONField(blank=True, default=dict)),
        migrations.AddField(model_name='alteracaoassinaturapaga', name='checkout_tentado_em',
            field=models.DateTimeField(blank=True, null=True)),
    ]
