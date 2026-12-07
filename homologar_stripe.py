"""Lançador separado. Sem autorização explícita não consulta nem inicia nada."""
import argparse
import getpass
import os
import re
import sys


def validar_modo(args, ambiente):
    """Opt-in recorrente específico ao alvo e à execução, antes de Django."""
    if args.modo == 'inicial':
        if (args.execucao is not None or args.autorizar_recorrencia is not None
                or getattr(args, 'vincular_inicial', False) or getattr(args, 'receber_inicial', False)
                or getattr(args, 'chave_pipe_b2', False)):
            raise ValueError('Flags recorrentes não pertencem ao modo inicial.')
        return
    run = ambiente.get('GEREIGREJA_P313_RUN_ID', '')
    if (args.modo != 'recorrente' or not re.fullmatch(r'[a-f0-9]{12}', run)
            or run == 'a63388b04844'
            or not re.fullmatch(r'[a-f0-9]{12}', args.execucao or '')
            or args.conta != 'acct_1RgbCBAnZfni1bcX'
            or args.autorizar_recorrencia != f'EXECUTAR_RECORRENCIA_{run}_{args.execucao}'):
        raise ValueError('Autorização específica do ensaio recorrente ausente ou divergente.')
    pipe_b2 = getattr(args, 'chave_pipe_b2', False)
    if pipe_b2 and (not getattr(args, 'vincular_inicial', False) or args.execucao != 'b2d2ec763706'):
        raise ValueError('Pipe restrito à tentativa B2 de vinculação.')
    if getattr(args, 'vincular_inicial', False) and (run != '2b6ec7637706'
            or args.execucao != ('b2d2ec763706' if pipe_b2 else 'b1d2ec763706') or args.ministerio_id != 1 or args.plano_id != 2
            or args.price_id != 'price_1UhxGQAnZfni1bcXJM9d92jm'
            or ambiente.get('GEREIGREJA_P313_CLUSTER_ID') != '7715242240236219104'):
        raise ValueError('Vinculação inicial fora da identidade autorizada.')
    if getattr(args, 'receber_inicial', False) and (getattr(args, 'vincular_inicial', False)
            or run != '2b6ec7637706' or args.execucao != 'e1d2ec763706'
            or args.ministerio_id != 1 or args.plano_id != 2
            or args.price_id != 'price_1UhxGQAnZfni1bcXJM9d92jm'
            or ambiente.get('GEREIGREJA_P313_CLUSTER_ID') != '7715242240236219104'):
        raise ValueError('Recepção inicial fora da identidade autorizada.')


def receber_chave_b2(entrada, saida):
    """Protocolo privado: confirma recepção antes do start; nenhuma rede/SQL.

    EOF ou liberação inesperada recusam sem fallback para console. A chave
    existe somente na memória e nunca faz parte de erro ou confirmação.
    """
    linha = entrada.readline(4097)
    if not linha.endswith('\n') or len(linha) > 4096:
        raise ValueError('Entrada protegida ausente ou inválida.')
    chave = linha.removesuffix('\n').removesuffix('\r')
    if not re.fullmatch(r'sk_test_[A-Za-z0-9]+', chave):
        raise ValueError('Entrada protegida ausente ou inválida.')
    saida.write('C4_B2_CHAVE_RECEBIDA\n')
    saida.flush()
    if entrada.readline(64) != 'C4_B2_CONTINUAR\n':
        raise ValueError('Liberação protegida ausente.')
    return chave


def reservar_claim(root, modo, execucao=None):
    """Criação exclusiva; nunca remove ou sobrescreve antecedentes."""
    if modo == 'inicial' and execucao is None:
        nome = 'stripe.claim'
    elif modo == 'recorrente' and re.fullmatch(r'[a-f0-9]{12}', execucao or ''):
        nome = f'stripe-recorrente-{execucao}.claim'
    else:
        raise ValueError('Identificação da claim inválida.')
    with (root / nome).open('x', encoding='ascii') as arquivo:
        arquivo.write('Ensaio Stripe autorizado; preservar para inspecao.\n')


def main(argv=None):
    parser = argparse.ArgumentParser(description='Ensaio isolado Stripe Test Mode, nunca Live Mode.')
    parser.add_argument('--conta', required=True, help='Identificador não secreto acct_ autorizado')
    parser.add_argument('--ministerio-id', type=int, required=True, help='Ministério sintético autorizado')
    parser.add_argument('--plano-id', type=int, required=True, help='Plano sintético autorizado')
    parser.add_argument('--price-id', required=True, help='Price mensal de teste autorizado')
    parser.add_argument('--autorizar-rede', choices=['CONECTAR_SOMENTE_STRIPE_TEST_MODE'], required=True)
    parser.add_argument('--modo', choices=['inicial', 'recorrente'], default='inicial')
    parser.add_argument('--execucao', help='Identificador novo de 12 caracteres hexadecimais')
    parser.add_argument('--autorizar-recorrencia', help='Autorização operacional específica de RUN_ID e execução')
    parser.add_argument('--vincular-inicial', action='store_true', help='Somente vincular IDs comprovados; não abre listener')
    parser.add_argument('--receber-inicial', action='store_true', help='Somente evento invoice.paid da Invoice inicial autorizada')
    parser.add_argument('--chave-pipe-b2', action='store_true', help='Entrada privada exclusiva da tentativa B2')
    args = parser.parse_args(argv)
    # Nenhum import de settings/SDK, prompt, arquivo ou socket antes do opt-in.
    if os.environ.get('GEREIGREJA_STRIPE_HOMOLOGACAO') != 'SOMENTE_TEST_MODE':
        parser.error('Confirmação de ambiente ausente.')
    try:
        validar_modo(args, os.environ)
    except ValueError as exc:
        parser.error(str(exc))
    from core.postgresql_homologacao import impedir_arquivo_env, impedir_dotenv
    impedir_arquivo_env()
    impedir_dotenv()
    from core.stripe_homologacao import (
        ConfiguracaoTeste, TransporteTeste, HomologacaoRecusada, API_VERSION,
        enviar_https_teste, instalar_contexto, instalar_guarda_rede,
        instalar_logs_sanitizados, validar_banco,
    )
    instalar_guarda_rede()
    try:
        chave_b2 = receber_chave_b2(sys.stdin, sys.stdout) if args.chave_pipe_b2 else None
        # Não permite settings herdados nem aceita comandos manage.py genéricos.
        if os.environ.get('DJANGO_SETTINGS_MODULE') not in (None, 'core.settings_stripe_homologacao'):
            raise HomologacaoRecusada('Settings herdados divergentes.')
        os.environ['DJANGO_SETTINGS_MODULE'] = 'core.settings_stripe_homologacao'
        import django
        from unittest.mock import patch
        from django.db.backends.base.base import BaseDatabaseWrapper
        with patch.object(BaseDatabaseWrapper, 'ensure_connection', side_effect=RuntimeError('SQL durante setup recusado')):
            django.setup()
        from django.conf import settings
        validar_banco(settings.DATABASES, settings.P313_ALVO)
        from core.stripe_ensaio import EscopoEnsaio
        ensaio = EscopoEnsaio(settings.P313_ALVO['run'], args.conta,
                              args.ministerio_id, args.plano_id, args.price_id,
                              recorrente=args.modo == 'recorrente', invoice_inicial_apenas=args.receber_inicial)
        if args.modo == 'recorrente':
            if not args.vincular_inicial:
                ensaio.validar_recorrencia()
            reservar_claim(settings.P313_ALVO['root'], args.modo, args.execucao)
        else:
            ensaio.validar_inicio()
        if not args.chave_pipe_b2 and not sys.stdin.isatty():
            raise HomologacaoRecusada('Entrada segura de credenciais exige terminal interativo.')
        config = ConfiguracaoTeste(chave_b2 if args.chave_pipe_b2 else getpass.getpass('Chave secreta exclusiva de teste: '),
                                   ('whsec_SemListenerNaVinculacao' if args.vincular_inicial else
                                    getpass.getpass('Segredo exclusivo do webhook de teste: ')), args.conta)
        instalar_logs_sanitizados(config)
        # Exclusão durável entre lançadores; não reutilizar alvo após crash.
        if args.modo == 'inicial':
            reservar_claim(settings.P313_ALVO['root'], args.modo)
        transporte = TransporteTeste(config, enviar_https_teste)
        transporte.ensaio = ensaio
        transporte.confirmar_conta(autorizacao=args.conta)
        corpo_price, status_price, _ = transporte.request('get',
            'https://api.stripe.com/v1/prices/' + ensaio.price_id,
            {'Authorization': 'Bearer ' + config.chave, 'Stripe-Version': API_VERSION})
        if status_price != 200:
            raise HomologacaoRecusada('Price remoto não confirmado.')
        ensaio.validar_price_remoto(transporte._json(corpo_price))
        if args.modo == 'recorrente':
            def consultar(caminho):
                corpo, status, _ = transporte.request('get', 'https://api.stripe.com' + caminho,
                    {'Authorization': 'Bearer ' + config.chave, 'Stripe-Version': API_VERSION})
                if status != 200:
                    raise HomologacaoRecusada('Antecedente remoto não confirmado.')
                return transporte._json(corpo)
            if args.vincular_inicial:
                import json
                print('C4_VINCULACAO_JSON=' + json.dumps(ensaio.vincular_recorrencia(consultar)))
                return 0
            ensaio.validar_recorrencia(consultar)
        instalar_contexto(config, transporte)
        from django.core.management import call_command
        print('Conta e versão confirmadas; servidor somente em 127.0.0.1:8000.')
        call_command('runserver', '127.0.0.1:8000', use_reloader=False)
        return 0
    except (Exception, KeyboardInterrupt):
        # Não imprimir exceção/traceback que possa conter credenciais ou payloads.
        print('Homologação interrompida com segurança. Nenhuma configuração alternativa foi usada.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
