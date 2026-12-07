from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from configuracao.services_pioneiro import inicializar_pioneiro


class Command(BaseCommand):
    help = 'Inicializa explicitamente o Pioneiro aprovado, sem sobrescrever planos existentes nem chamar Stripe.'

    def handle(self, *args, **options):
        try:
            plano, criado = inicializar_pioneiro()
        except ValidationError as exc:
            raise CommandError('; '.join(exc.messages)) from exc
        resultado = 'criado' if criado else 'preservado (já configurado)'
        self.stdout.write(self.style.SUCCESS(f'Plano Pioneiro {resultado}. ID={plano.pk}; codigo_plano=pioneiro.'))
