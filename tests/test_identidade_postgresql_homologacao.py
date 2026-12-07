"""P3.15D.8L: cursores falsos; nenhum Django, SQL real ou conexão."""
from pathlib import Path
import unittest
from unittest.mock import Mock

import homologar_assinatura_existente as p


class IdentidadePostgreSQLTests(unittest.TestCase):
    def row(self, **changes):
        fields = {'banco': p.DB, 'role': 'p313_test', 'endereco': '127.0.0.1',
                  'porta': 55439, 'diretorio': str(Path(p.ROOT) / 'data'), 'cluster': p.CLUSTER}
        fields.update(changes)
        return tuple(fields.values())

    def atestar(self, row, eventos):
        cursor = Mock()
        cursor.fetchone.return_value = row
        return p.atestar_identidade_postgresql(cursor, eventos.append), cursor

    def test_host_correto_sem_mascara(self):
        eventos = []
        result, cursor = self.atestar(self.row(), eventos)
        self.assertEqual(result['endereco_normalizado'], '127.0.0.1')
        self.assertEqual(result['resultado'], 'aceito')
        self.assertEqual(eventos, [result])
        sql = cursor.execute.call_args.args[0]
        self.assertIn('host(inet_server_addr())', sql)
        self.assertNotIn('inet_server_addr()::text', sql)

    def test_host_correto_com_mascara_de_host(self):
        eventos = []
        result, _ = self.atestar(self.row(endereco='127.0.0.1/32'), eventos)
        self.assertEqual(result['endereco_recebido'], '127.0.0.1/32')
        self.assertEqual(result['endereco_normalizado'], '127.0.0.1')
        self.assertEqual(result['resultado'], 'aceito')

    def test_enderecos_nulos_ipv6_ou_divergentes_recusados(self):
        for address in (None, '', '::1', '::ffff:127.0.0.1', '127.0.0.2', '10.0.0.1',
                        '127.0.0.1/8', '127.0.0.0/24', '127.0.0.1/33', '127.0.0.1/32/erro',
                        '127.0.0.1:55439', '127.0.0.1 ', 2130706433):
            eventos = []
            with self.subTest(address=address), self.assertRaises(ValueError):
                self.atestar(self.row(endereco=address), eventos)
            self.assertEqual(eventos[-1]['resultado'], 'recusado')

    def test_porta_banco_role_cluster_e_diretorio_independentes(self):
        for changes in ({'porta': 5432}, {'porta': '55439'}, {'banco': 'outro_banco'},
                        {'role': 'postgres'}, {'cluster': '7714408141576184217'},
                        {'cluster': None}, {'diretorio': str(Path(p.ROOT) / 'outro')}):
            eventos = []
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.atestar(self.row(**changes), eventos)
            self.assertEqual(eventos[-1]['resultado'], 'recusado')

    def test_registro_nao_recebe_colunas_extras_ou_parametros(self):
        eventos = []
        with self.assertRaises(ValueError):
            self.atestar(self.row() + ('SEGREDO_FICTICIO_NAO_LOGAR',), eventos)
        self.assertNotIn('SEGREDO_FICTICIO_NAO_LOGAR', repr(eventos))

    def test_erro_de_consulta_nao_tem_fallback_de_aceitacao(self):
        eventos = []
        cursor = Mock()
        cursor.execute.side_effect = RuntimeError('SEGREDO_FICTICIO_NAO_LOGAR')
        with self.assertRaises(RuntimeError):
            p.atestar_identidade_postgresql(cursor, eventos.append)
        self.assertEqual(eventos, [{'tipo': 'identidade_postgresql', 'resultado': 'recusado',
                                  'motivo': 'consulta_falhou', 'erro_tipo': 'RuntimeError'}])

    def test_falha_ao_registrar_evidencia_nao_libera_acesso(self):
        cursor = Mock()
        cursor.fetchone.return_value = self.row()
        with self.assertRaises(OSError):
            p.atestar_identidade_postgresql(cursor, Mock(side_effect=OSError('ficticio')))

    def test_evidencia_so_tem_campos_permitidos_e_endereco_invalido_e_ocultado(self):
        eventos = []
        with self.assertRaises(ValueError):
            self.atestar(self.row(endereco='SEGREDO_FICTICIO_NAO_LOGAR'), eventos)
        self.assertNotIn('SEGREDO_FICTICIO_NAO_LOGAR', repr(eventos))
        self.assertEqual(set(eventos[0]), {'tipo', 'resultado', 'motivo', 'banco', 'role',
            'endereco_recebido', 'porta', 'system_identifier', 'diretorio_confere'})

    def test_fetch_falha_nao_libera_acesso(self):
        cursor = Mock()
        cursor.fetchone.side_effect = OSError('SEGREDO_FICTICIO_NAO_LOGAR')
        eventos = []
        with self.assertRaises(OSError):
            p.atestar_identidade_postgresql(cursor, eventos.append)
        self.assertEqual(eventos[0]['motivo'], 'consulta_falhou')
        self.assertNotIn('SEGREDO_FICTICIO_NAO_LOGAR', repr(eventos))

    def test_formato_incompleto_recusado(self):
        for row in (None, (), self.row()[:4], {'endereco': '127.0.0.1'}):
            with self.subTest(row_type=type(row).__name__), self.assertRaises(ValueError):
                self.atestar(row, [])
