"""Baseline individual e deliberado; dry-run por padrão, sem inferir autoridade."""

import json
from dataclasses import asdict

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from secretaria.services_baseline_pessoa_usuario import (
    analisar_baseline_pessoa_usuario, registrar_baseline_pessoa_usuario,
)


class Command(BaseCommand):
    help = 'Observa uma associação Pessoa/User legada; só grava com --apply e autoria explícita.'

    def add_arguments(self, parser):
        parser.add_argument('--pessoa-id', required=True, type=int)
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--operador-id', type=int)
        parser.add_argument('--motivo')
        parser.add_argument('--format', choices=('human', 'json'), default='human')

    def handle(self, *args, **options):
        if options['apply'] and (not options['operador_id'] or not (options['motivo'] or '').strip()):
            raise CommandError('--apply exige --operador-id e --motivo não vazio.')
        try:
            if options['apply']:
                # Nenhuma classificação prévia autoriza persistência: serviço
                # relê, bloqueia e valida tudo na transação de aplicação.
                vinculo = registrar_baseline_pessoa_usuario(options['pessoa_id'], options['operador_id'], options['motivo'])
                resultado = dict(pessoa_id=vinculo.pessoa_id, usuario_id=vinculo.usuario_id,
                                 estado='BASELINE_RECORDED', acao_proposta='RECORDED', motivo_conflito=None)
            else:
                resultado = asdict(analisar_baseline_pessoa_usuario(options['pessoa_id'], operador=options['operador_id']))
                # Só alcançado após o serviço validar o operador, quando informado.
                evaluated = options['operador_id'] is not None
                resultado.update(
                    authorization_evaluated=evaluated,
                    authorization_status='AUTHORIZED' if evaluated else 'NOT_EVALUATED',
                )
        except ValidationError as exc:
            raise CommandError('; '.join(exc.messages)) from exc
        if options['format'] == 'json':
            self.stdout.write(json.dumps(resultado, sort_keys=True))
        else:
            self.stdout.write(' '.join(f'{key}={json.dumps(value)}' for key, value in resultado.items()))
            if not options['apply']:
                self.stdout.write(
                    'Autorização do operador: VALIDADA (dry-run).'
                    if resultado['authorization_evaluated'] else
                    'Autorização do operador: NÃO AVALIADA (dry-run factual).'
                )
