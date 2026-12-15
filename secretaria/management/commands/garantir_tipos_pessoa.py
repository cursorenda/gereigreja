from django.core.management.base import BaseCommand, CommandError

from secretaria.services_tipos_pessoa import CANONICAL_TIPOS_PESSOA, garantir_tipos_pessoa_padrao


class Command(BaseCommand):
    help = (
        "Garante os tipos padrão de pessoa (Membro, Visitante, Congregado) sem criar duplicatas. "
        "Em caso de grafia divergente ou múltiplas correspondências, reporta conflito e não grava nada."
    )

    def handle(self, *args, **options):
        self.stdout.write(
            "Verificando tipos padrão de pessoa: " + ", ".join(CANONICAL_TIPOS_PESSOA)
        )
        result = garantir_tipos_pessoa_padrao()

        if result.conflicts:
            for conflict in result.conflicts:
                self.stderr.write(self.style.ERROR(f"CONFLITO: {conflict}"))
            raise CommandError(
                "Conflito detectado. Nenhuma alteração foi gravada nesta execução."
            )

        for nome in result.created:
            self.stdout.write(self.style.SUCCESS(f"Criado: {nome}"))
        for nome in result.existing:
            self.stdout.write(f"Já existia (exato): {nome}")

        if not result.created:
            self.stdout.write(self.style.SUCCESS("Nenhum tipo novo necessário."))
        else:
            self.stdout.write(self.style.SUCCESS(f"Concluído. Criados: {len(result.created)}."))
