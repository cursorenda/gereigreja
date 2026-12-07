"""P3.15D.8N: validação estrutural sem PostgreSQL e sem HTTP."""
from dataclasses import replace
import unittest
from unittest.mock import Mock
import sqlite3

from django.apps import apps
from django.conf import settings
from django.db.migrations.loader import MigrationLoader
from django.db import models
from django.test import SimpleTestCase, override_settings

from core import consultas_fixture_homologacao as q
from homologar_assinatura_existente import RUN, CUSTOMER, SUB, INVOICE, PRICE, PRODUCT


class EstruturaConsultasFixtureTests(SimpleTestCase):
    def test_todas_as_consultas_e_metadados_reais(self):
        q.validar_metadados(apps)
        self.assertEqual(len(q.CONSULTAS), 15)
        for spec in q.CONSULTAS.values():
            with self.subTest(name=spec.nome):
                q.auditar_sql(spec)

    def test_migrations_em_memoria_sem_executor_ou_banco(self):
        with override_settings(MIGRATION_MODULES={}):
            loader = MigrationLoader(None)
            q.validar_metadados(loader.project_state().apps)
            for name in ('0044_eventostripeprocessado', '0045_alteracaoassinaturapaga', '0046_alteracao_checkout_duravel'):
                self.assertIn(('configuracao', name), loader.disk_migrations)
            # Cadeia explícita: após 0046 o estado deve conter as colunas auditadas.
            targets = [node for node in loader.graph.leaf_nodes() if node[0] != 'configuracao']
            targets.append(('configuracao', '0046_alteracao_checkout_duravel'))
            q.validar_metadados(loader.project_state(targets).apps)

    def test_coluna_id_inventada_em_pessoa_e_recusada(self):
        spec = q.CONSULTAS['pessoa']
        with self.assertRaisesRegex(ValueError, 'coluna_inexistente'):
            q.auditar_sql(spec, sql=spec.sql.replace('p.chave', 'p.id'))

    def test_pk_existente_mas_incorreta_e_recusada(self):
        spec = q.CONSULTAS['pessoa']
        with self.assertRaisesRegex(ValueError, 'pk_incorreta'):
            q.auditar_sql(spec, sql=spec.sql.replace('SELECT p.chave,', 'SELECT p.status_pessoa_id,'))

    def test_fk_com_nome_fisico_inventado_e_recusada(self):
        spec = q.CONSULTAS['pessoa']
        with self.assertRaisesRegex(ValueError, 'coluna_inexistente'):
            q.auditar_sql(spec, sql=spec.sql.replace('p.status_pessoa_id', 'p.status_id'))

    def test_join_nao_relacional_e_recusado(self):
        spec = q.CONSULTAS['pessoa']
        with self.assertRaisesRegex(ValueError, 'join_incorreto'):
            q.auditar_sql(spec, sql=spec.sql.replace('i.id=p.igreja_id', 'i.id=p.chave'))

    def test_filtro_ministerial_ausente_e_recusado(self):
        spec = q.CONSULTAS['pessoa']
        with self.assertRaisesRegex(ValueError, 'filtro_ministerial'):
            q.auditar_sql(spec, sql=spec.sql.replace('i.ministerio_id=%s', 'i.id=%s'))

    def test_parametros_de_outro_ministerio_e_sql_literal_recusados(self):
        spec = q.CONSULTAS['igrejas']
        with self.assertRaisesRegex(ValueError, 'parametros'):
            q.auditar_sql(spec, params=(2,))
        with self.assertRaises(ValueError):
            q.auditar_sql(spec, sql=spec.sql.replace('%s', '1'))

    def test_escritas_funcoes_e_contornos_recusados(self):
        spec = q.CONSULTAS['ministerio']
        for sql in ('DELETE FROM configuracao_ministerio',
                    spec.sql + '; DROP TABLE auth_user',
                    spec.sql + ' OR 1=1',
                    spec.sql.replace('m.id,', 'nextval(%s),'),
                    spec.sql + ' UNION SELECT 1', spec.sql + ' -- comentário'):
            with self.subTest(sql=sql), self.assertRaises(ValueError):
                q.auditar_sql(spec, sql=sql)

    def test_cardinalidade_e_largura_invalidas_recusadas(self):
        spec = q.CONSULTAS['ministerio']
        for rows in ([], [(1,)], [(1, True, 1, 'cus_fake')] * 2):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                q.validar_resultado(spec, rows)

    def test_transacao_read_only_e_obrigatoria(self):
        cursor = Mock()
        cursor.fetchone.return_value = ('off',)
        with self.assertRaisesRegex(ValueError, 'read_only'):
            q.executar_consulta(cursor, 'ministerio')
        cursor.execute.assert_called_once_with('SHOW transaction_read_only')

    def test_metadado_divergente_nao_tem_fallback(self):
        table = q.ESQUEMA['secretaria_pessoa']
        wrong = {**q.ESQUEMA, 'secretaria_pessoa': replace(table, pk='id')}
        with self.assertRaisesRegex(ValueError, 'pk_metadados'):
            q.validar_metadados(apps, esquema=wrong)

    def test_fk_metadados_com_destino_errado_e_recusada(self):
        table = q.ESQUEMA['secretaria_pessoa']
        wrong = {**q.ESQUEMA, 'secretaria_pessoa': replace(table,
            fks=(('igreja_id', ('configuracao_ministerio', 'id')),))}
        with self.assertRaisesRegex(ValueError, 'fk_metadados'):
            q.validar_metadados(apps, esquema=wrong)

    def test_modelos_one_to_one_conferidos_explicitamente(self):
        for registry in (apps,):
            self.assertTrue(registry.get_model('configuracao.PerfilUsuario')._meta.get_field('user').one_to_one)
            self.assertTrue(registry.get_model('configuracao.OnboardingStatus')._meta.get_field('usuario').one_to_one)


class CursorSQLiteReadOnly:
    """Adapta só placeholders e SHOW para testar SELECTs; não emula PostgreSQL."""
    def __init__(self, conn):
        self.conn = conn
        self.rows = []

    def execute(self, sql, params=()):
        if sql == 'SHOW transaction_read_only':
            readonly = self.conn.execute('PRAGMA query_only').fetchone()[0]
            self.rows = [('on' if readonly else 'off',)]
        else:
            self.rows = self.conn.execute(sql.replace('%s', '?'), params).fetchall()

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows


class CompilacaoConsultasEmMemoriaTests(SimpleTestCase):
    def setUp(self):
        self.assertEqual(settings.SETTINGS_MODULE, 'core.settings_test')
        self.conn = sqlite3.connect(':memory:')
        self.addCleanup(self.conn.close)
        self.conn.execute('PRAGMA foreign_keys=ON')
        for name, spec in q.ESQUEMA.items():
            model = apps.get_model(spec.modelo)
            fields = {field.column: field for field in model._meta.concrete_fields}
            definitions = []
            for column in spec.colunas:
                field = fields[column]
                numeric = field.is_relation or isinstance(field, (models.IntegerField, models.BooleanField))
                dtype = 'INTEGER' if numeric else ('NUMERIC' if field.get_internal_type() == 'DecimalField' else 'TEXT')
                suffix = ' PRIMARY KEY' if field.primary_key else (' UNIQUE' if field.unique else '')
                definitions.append(f'"{column}" {dtype}{suffix}')
            for column, (target, target_column) in spec.fks:
                definitions.append(f'FOREIGN KEY("{column}") REFERENCES "{target}"("{target_column}") DEFERRABLE INITIALLY DEFERRED')
            self.conn.execute(f'CREATE TABLE "{name}" (' + ','.join(definitions) + ')')
        self.seed()
        self.conn.commit()
        self.conn.execute('PRAGMA query_only=ON')
        self.cursor = CursorSQLiteReadOnly(self.conn)

    def insert(self, table, **fields):
        names = ','.join('"' + name + '"' for name in fields)
        self.conn.execute(f'INSERT INTO "{table}" ({names}) VALUES (' + ','.join('?' for _ in fields) + ')', tuple(fields.values()))

    def seed(self):
        for ident in (1, 2):
            self.insert('auth_user', id=ident, username='p315d_' + RUN if ident == 1 else 'outro', is_active=1, is_superuser=0)
            self.insert('configuracao_ministerio', id=ident, ativo=1, administrador_principal_id=ident,
                        stripe_customer_id=CUSTOMER if ident == 1 else 'cus_outro')
            self.insert('configuracao_perfilusuario', id=ident, user_id=ident, ministerio_id=ident)
            self.insert('configuracao_igreja', id=ident, ministerio_id=ident)
            self.insert('configuracao_onboardingstatus', id=ident, usuario_id=ident, etapa_atual=1,
                        etapas_concluidas='[]', data_inicio='2026-12-01', data_ultima_acao='2026-12-01')
        self.insert('secretaria_statuspessoa', id=1, nome='Ativo')
        self.insert('secretaria_statuspessoa', id=2, nome='Inativo')
        self.insert('secretaria_pessoa', chave=1, igreja_id=1, status_pessoa_id=1)
        self.insert('secretaria_pessoa', chave=2, igreja_id=2, status_pessoa_id=1)
        self.insert('secretaria_pessoa', chave=3, igreja_id=1, status_pessoa_id=2)
        self.insert('configuracao_plano', id=2, codigo_plano='p315d_' + RUN, ativo=1, preco_mensal=10,
                    limite_membros=2, limite_igrejas=1, stripe_price_id_mensal=PRICE, stripe_product_id=PRODUCT,
                    permite_modulo_secretaria=1, permite_modulo_agenda=0, permite_modulo_eventos=0,
                    permite_modulo_financeiro=0, permite_modulo_escola_biblica=0, permite_modulo_comunicacao=0)
        for ident in (1, 2):
            # Mesmo plano nos dois Ministérios: o JOIN do catálogo também deve isolar.
            self.insert('configuracao_assinaturaministerio', id=ident, ministerio_id=ident, plano_id=2,
                        status='ativa', ciclo_pagamento='mensal', id_transacao_gateway=SUB if ident == 1 else 'sub_outro',
                        data_inicio='2026-12-02', data_fim='2027-01-02')
            self.insert('configuracao_alteracaoassinaturapaga', id=ident, ministerio_id=ident, plano_solicitado_id=2,
                        stripe_customer_id=CUSTOMER if ident == 1 else 'cus_outro',
                        stripe_subscription_id=SUB if ident == 1 else 'sub_outro',
                        stripe_invoice_id=INVOICE if ident == 1 else 'in_outro', valor_minor=1000, moeda='brl',
                        estado_pagamento='confirmado', estado_ativacao='ativada', periodo_inicio='2026-12-02', periodo_fim='2027-01-02')
            self.insert('configuracao_historicoassinatura', id=ident, ministerio_id=ident, plano_id=2, alteracao_paga_id=ident,
                        stripe_invoice_id=INVOICE if ident == 1 else 'in_outro', status='paga', valor=10,
                        data_inicio='2026-12-02', data_fim='2027-01-02')
        for ident, ministry in ((1, 1), (2, 1), (3, 2)):
            self.insert('configuracao_eventostripeprocessado', id=ident, ministerio_id=ministry,
                        evento_id='evt_' + str(ident), tipo='invoice.paid', objeto_id=INVOICE if ministry == 1 else 'in_outro')
        self.insert('auth_group', id=1, name='Admin Ministerio')
        self.insert('auth_group', id=2, name='Somente outro Ministerio')
        self.insert('auth_permission', id=1)
        self.insert('auth_user_groups', id=1, user_id=1, group_id=1)
        self.insert('auth_user_groups', id=2, user_id=2, group_id=2)
        self.insert('auth_group_permissions', id=1, group_id=1, permission_id=1)
        self.insert('auth_user_user_permissions', id=1, user_id=2, permission_id=1)

    def test_todas_as_15_consultas_compilam_e_executam(self):
        self.results = {}
        for name in q.CONSULTAS:
            with self.subTest(name=name):
                self.results[name] = q.executar_consulta(self.cursor, name)
        self.assertEqual(len(self.results), 15)
        self.assertEqual(self.results['ministerio'], [(1, 1, 1, CUSTOMER)])
        self.assertEqual(self.results['pessoa'], [(1, 1, 'Ativo')])
        self.assertEqual(self.results['catalogo_stripe_local'], [(PRODUCT, PRICE)])

    def test_outro_ministerio_e_inativos_nao_entram_nos_resultados(self):
        for name in ('igrejas', 'assinatura', 'alteracao', 'historico', 'onboarding'):
            with self.subTest(name=name):
                rows = q.executar_consulta(self.cursor, name)
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0][0], 1)
        self.assertEqual(q.executar_consulta(self.cursor, 'consumo'), [(1,)])
        self.assertEqual(q.executar_consulta(self.cursor, 'grupos'), [('Admin Ministerio',)])
        self.assertEqual(q.executar_consulta(self.cursor, 'permissoes_diretas'), [])
        self.assertEqual(q.executar_consulta(self.cursor, 'permissoes_grupos'), [(1, 'Admin Ministerio', 1)])

    def test_contraprova_sql_antigo_falha_no_esquema_real_derivado(self):
        sql = q.CONSULTAS['pessoa'].sql.replace('p.chave', 'p.id')
        with self.assertRaisesRegex(sqlite3.OperationalError, 'p.id'):
            self.cursor.execute(sql, q.CONSULTAS['pessoa'].params)

    def test_consultas_nao_modificam_registros_e_banco_recusa_escrita(self):
        before = list(self.conn.iterdump())
        for name in q.CONSULTAS:
            q.executar_consulta(self.cursor, name)
        self.assertEqual(before, list(self.conn.iterdump()))
        with self.assertRaises(sqlite3.OperationalError):
            self.conn.execute('UPDATE secretaria_pessoa SET status_pessoa_id=2 WHERE chave=1')

    def test_regressao_dos_vinculos_comerciais_da_fixture(self):
        result = {name: q.executar_consulta(self.cursor, name) for name in q.CONSULTAS}
        self.assertEqual(result['plano'][0][:7], (2, 'p315d_' + RUN, 1, 10, 2, 1, PRICE))
        self.assertEqual(result['assinatura'][0][1:5], (2, 'ativa', 'mensal', SUB))
        self.assertEqual(result['alteracao'][0][:9], (1, 2, CUSTOMER, SUB, INVOICE, 1000, 'brl', 'confirmado', 'ativada'))
        self.assertEqual(result['historico'][0][:6], (1, 2, 1, INVOICE, 'paga', 10))
        self.assertEqual(result['usuario_perfil'], [(1, 'p315d_' + RUN, 1, 0, 1, 1)])
        self.assertEqual(result['onboarding'][0][:2], (1, 1))
        self.assertEqual(len(result['eventos']), 2)
