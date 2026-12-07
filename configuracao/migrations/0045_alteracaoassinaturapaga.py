from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('configuracao', '0044_eventostripeprocessado')]
    operations = [
        migrations.CreateModel(
            name='AlteracaoAssinaturaPaga',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('fim_anterior', models.DateTimeField(blank=True, null=True)),
                ('subscription_anterior_id', models.CharField(blank=True, default='', max_length=255)),
                ('stripe_checkout_id', models.CharField(blank=True, max_length=255, null=True, unique=True)),
                ('stripe_invoice_id', models.CharField(blank=True, max_length=255, null=True, unique=True)),
                ('stripe_subscription_id', models.CharField(blank=True, db_index=True, default='', max_length=255)),
                ('stripe_customer_id', models.CharField(blank=True, default='', max_length=255)),
                ('stripe_criado_em', models.PositiveBigIntegerField(default=0)),
                ('valor_minor', models.PositiveBigIntegerField(blank=True, null=True)),
                ('moeda', models.CharField(default='brl', max_length=3)),
                ('ciclo_pagamento', models.CharField(blank=True, default='', max_length=10)),
                ('periodo_inicio', models.DateTimeField(blank=True, null=True)),
                ('periodo_fim', models.DateTimeField(blank=True, null=True)),
                ('estado_pagamento', models.CharField(choices=[('aguardando', 'Aguardando confirmação'), ('confirmado', 'Confirmado'), ('falhou', 'Falhou')], default='aguardando', max_length=20)),
                ('estado_sincronizacao', models.CharField(choices=[('pendente', 'Pendente'), ('confirmada', 'Vínculo de cobrança confirmado'), ('excecao', 'Requer resolução comercial')], default='pendente', max_length=20)),
                ('estado_regularizacao', models.CharField(choices=[('pendente', 'Regularize o consumo'), ('compativel', 'Capacidade compatível'), ('vencida', 'Período pago vencido')], default='pendente', max_length=20)),
                ('estado_ativacao', models.CharField(choices=[('pendente', 'Aguardando ativação'), ('ativada', 'Ativada'), ('excecao', 'Requer resolução comercial')], default='pendente', max_length=20)),
                ('detalhe', models.TextField(blank=True, default='')),
                ('criado_em', models.DateTimeField(auto_now_add=True)),
                ('atualizado_em', models.DateTimeField(auto_now=True)),
                ('ativado_em', models.DateTimeField(blank=True, null=True)),
                ('ministerio', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='alteracoes_pagas', to='configuracao.ministerio')),
                ('plano_solicitado', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='configuracao.plano')),
                ('assinatura_anterior', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='configuracao.assinaturaministerio')),
                ('plano_anterior', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='configuracao.plano')),
            ],
        ),
        migrations.AddField(model_name='historicoassinatura', name='alteracao_paga',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='historicos', to='configuracao.alteracaoassinaturapaga')),
        migrations.AddField(model_name='historicoassinatura', name='stripe_invoice_id',
            field=models.CharField(blank=True, max_length=255, null=True, unique=True)),
    ]
