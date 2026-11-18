"""Relatório somente leitura; nenhum candidato é convertido em autoridade."""

import json
from collections import Counter
from dataclasses import asdict

from django.core.management.base import BaseCommand, CommandError

from configuracao.models import Ministerio
from contas.services_pastoral_transition import CLASSIFICATIONS, auditar_fontes_pastorais


class Command(BaseCommand):
    help = 'Compara fontes pastorais de um Ministério, sem alterar dados ou autorização.'

    def add_arguments(self, parser):
        parser.add_argument('--ministerio-id', required=True, type=int)
        parser.add_argument('--format', choices=('human', 'json'), default='human')

    def handle(self, *args, **options):
        try:
            ministerio = Ministerio.objects.get(pk=options['ministerio_id'])
        except Ministerio.DoesNotExist as exc:
            raise CommandError('Ministério inexistente.') from exc
        resultados = auditar_fontes_pastorais(ministerio)
        contagens = Counter(item.classification for item in resultados)
        summary = {'TOTAL': len(resultados), **{key: contagens[key] for key in CLASSIFICATIONS}}
        if options['format'] == 'json':
            self.stdout.write(json.dumps({
                'ministerio_id': ministerio.pk,
                'identities': [asdict(item) for item in resultados],
                'summary': summary,
            }, sort_keys=True))
            return
        for item in resultados:
            self.stdout.write(' '.join(
                f'{key}={json.dumps(value)}' for key, value in asdict(item).items()
            ))
        self.stdout.write('SUMMARY ' + ' '.join(f'{key}={value}' for key, value in summary.items()))
