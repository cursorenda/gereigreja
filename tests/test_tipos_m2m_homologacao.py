"""8P: contratos históricos e físicos, sem executar migrations ou PostgreSQL."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock
import json

import django
from django.apps import apps
from django.conf import settings
from django.db.migrations.loader import MigrationLoader
from django.test import SimpleTestCase, override_settings

from core import consultas_fixture_homologacao as q


class TiposM2MHomologacaoTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        with override_settings(MIGRATION_MODULES={}):
            cls.loader = MigrationLoader(None)
            cls.historico = cls.loader.project_state().apps
            cls.criacao = cls.loader.project_state([('auth', '0001_initial')]).apps

    def contrato(self):
        return q.contrato_tipos_postgresql(apps, self.historico, self.criacao)

    def test_tres_divergencias_conhecidas_sem_igualdade_textual(self):
        contrato = self.contrato()
        self.assertEqual(len(contrato['tabelas']), 17)
        self.assertEqual(len(contrato['divergencias_conhecidas']), 3)
        for table in q.M2M_AUTH_HISTORICAS:
            with self.subTest(table=table):
                self.assertEqual(contrato['tabelas'][table]['tipos']['id'], 'int8')
                self.assertEqual(contrato['divergencias_conhecidas'][table],
                                 {'runtime': 'AutoField', 'historico': 'BigAutoField',
                                  'criacao': 'BigAutoField', 'sql_esperado': 'int8'})

    def test_origem_real_auto_created_e_configuracoes(self):
        self.assertEqual(django.VERSION[:3], (5, 2, 0))
        self.assertEqual(settings.DEFAULT_AUTO_FIELD, 'django.db.models.BigAutoField')
        self.assertEqual(apps.get_app_config('auth').default_auto_field,
                         'django.db.models.AutoField')
        for table, (owner, field) in q.M2M_AUTH_HISTORICAS.items():
            for registry, tipo in ((apps, 'AutoField'), (self.criacao, 'BigAutoField')):
                model = registry.get_model(owner)
                through = model._meta.get_field(field).remote_field.through
                self.assertIs(through._meta.auto_created, model)
                self.assertEqual(through._meta.db_table, table)
                self.assertEqual(through._meta.pk.get_internal_type(), tipo)

    def test_0043_0046_nao_originam_divergencia(self):
        for migration in ('0043_ministerio_is_demo', '0044_eventostripeprocessado',
                          '0045_alteracaoassinaturapaga', '0046_alteracao_checkout_duravel'):
            self.assertIn(('configuracao', migration), self.loader.graph.nodes)
            targets = [n for n in self.loader.graph.leaf_nodes() if n[0] != 'configuracao']
            targets.append(('configuracao', migration))
            registry = self.loader.project_state(targets).apps
            for table in q.M2M_AUTH_HISTORICAS:
                model = registry.get_model(q.ESQUEMA[table].modelo)
                self.assertEqual(model._meta.pk.get_internal_type(), 'BigAutoField')

    def test_falha_reconstrucao_nao_tem_fallback(self):
        broken = Mock()
        broken.get_model.side_effect = LookupError('historico_indisponivel')
        with self.assertRaises(LookupError):
            q.contrato_tipos_postgresql(apps, broken, self.criacao)

    def test_historico_de_criacao_incompativel_recusado(self):
        with self.assertRaises(ValueError):
            q.contrato_tipos_postgresql(apps, self.historico, apps)

    def test_divergencia_fora_da_lista_recusada(self):
        registry = Mock(wraps=self.historico)
        real = self.historico.get_model('secretaria.StatusPessoa')
        fields = list(real._meta.concrete_fields)
        changed = deepcopy(fields[0])
        changed.get_internal_type = lambda: 'AutoField'
        model = SimpleNamespace(_meta=SimpleNamespace(
            db_table=real._meta.db_table, pk=real._meta.pk,
            concrete_fields=[changed, *fields[1:]], get_field=real._meta.get_field,
            unique_together=real._meta.unique_together))
        registry.get_model.side_effect = lambda label: model if label == 'secretaria.StatusPessoa' else self.historico.get_model(label)
        with self.assertRaisesRegex(ValueError, 'tipo_historico_divergente'):
            q.contrato_tipos_postgresql(apps, registry, self.criacao)

    def test_stub_utiliza_default_global_sem_mudar_runtime(self):
        with override_settings(DEFAULT_AUTO_FIELD='django.db.models.AutoField', MIGRATION_MODULES={}):
            creation = MigrationLoader(None).project_state([('auth', '0001_initial')]).apps
            for table in q.M2M_AUTH_HISTORICAS:
                self.assertEqual(creation.get_model(q.ESQUEMA[table].modelo)._meta.pk.get_internal_type(),
                                 'AutoField')
        self.assertEqual(self.criacao.get_model('auth.User_groups')._meta.pk.get_internal_type(),
                         'BigAutoField')

    def test_0001_nao_declara_pk_propria_dos_throughs(self):
        initial = self.loader.disk_migrations[('auth', '0001_initial')]
        names = [getattr(op, 'name', None) for op in initial.operations]
        self.assertEqual(names, ['Permission', 'Group', 'User'])
        for owner, field in q.M2M_AUTH_HISTORICAS.values():
            name = owner.split('.')[1]
            operation = next(op for op in initial.operations if op.name == name)
            m2m = dict(operation.fields)[field]
            self.assertEqual(type(m2m).__name__, 'ManyToManyField')
            self.assertIsNone(m2m.remote_field.through)

    def fisico(self):
        contract = self.contrato()
        physical = {}
        for name, spec in q.ESQUEMA.items():
            physical[name] = {'tipos': dict(contract['tabelas'][name]['tipos']),
                              'pk': (spec.pk,), 'fks': dict(spec.fks),
                              'unicos': contract['tabelas'][name]['unicos']}
        return contract, physical

    def test_esquema_compativel(self):
        contract, physical = self.fisico()
        q.validar_tipos_fisicos(contract, physical)

    def test_contrato_json_para_supervisor_sem_django(self):
        contract, physical = self.fisico()
        q.validar_tipos_fisicos(json.loads(json.dumps(contract)), physical)

    def test_pk_ausente_coluna_fk_tipo_tabela_e_unicidade_invalidos(self):
        for defect in ('pk', 'coluna', 'fk', 'tipo', 'extra', 'ausente', 'unico'):
            with self.subTest(defect=defect):
                contract, physical = self.fisico()
                table = physical['auth_user_groups']
                if defect == 'pk': table['pk'] = ()
                elif defect == 'coluna': del table['tipos']['user_id']
                elif defect == 'fk': table['fks']['user_id'] = ('configuracao_ministerio', 'id')
                elif defect == 'tipo': table['tipos']['id'] = 'int4'
                elif defect == 'extra': physical['tabela_estranha'] = table
                elif defect == 'ausente': del physical['auth_user_groups']
                elif defect == 'unico': table['unicos'] = ()
                with self.assertRaises(ValueError): q.validar_tipos_fisicos(contract, physical)

    def test_tipo_sql_incompativel_nas_tres_tabelas(self):
        for name in q.M2M_AUTH_HISTORICAS:
            with self.subTest(table=name):
                contract, physical = self.fisico()
                physical[name]['tipos']['id'] = 'text'
                with self.assertRaises(ValueError): q.validar_tipos_fisicos(contract, physical)

    def test_coleta_exige_read_only_antes_de_select_catalogo(self):
        cursor = Mock()
        cursor.fetchone.return_value = ('off',)
        with self.assertRaisesRegex(ValueError, 'read_only'):
            q.inspecionar_tipos_postgresql(cursor, self.contrato())
        cursor.execute.assert_called_once_with('SHOW transaction_read_only')

    def cursor_fisico(self):
        contract = self.contrato()
        responses = []
        for table, spec in q.ESQUEMA.items():
            columns = [(c, t, 'pg_catalog', True)
                       for c, t in contract['tabelas'][table]['tipos'].items()]
            constraints = [('p', [spec.pk], None, None, [], True)]
            constraints.extend(('u', list(u), None, None, [], True)
                               for u in contract['tabelas'][table]['unicos'] if u != (spec.pk,))
            constraints.extend(('f', [c], 'public', target, [col], True)
                               for c, (target, col) in spec.fks)
            responses.extend([columns, constraints])
        cursor = Mock()
        cursor.fetchone.return_value = ('on',)
        cursor.fetchall.side_effect = responses
        return contract, cursor, responses

    def test_coleta_pg_catalog_completa_parametrizada(self):
        contract, cursor, _ = self.cursor_fisico()
        result = q.inspecionar_tipos_postgresql(cursor, contract)
        self.assertEqual(len(result), 17)
        calls = cursor.execute.call_args_list
        self.assertEqual(len(calls), 51)
        for call in calls:
            sql = call.args[0]
            if sql != 'SHOW transaction_read_only':
                self.assertTrue(sql.startswith('SELECT '))
                self.assertIn('pg_catalog.', sql)
                self.assertEqual(call.args[1][0], 'public')
                self.assertIn(call.args[1][1], q.ESQUEMA)
                self.assertNotIn('UPDATE', sql)

    def test_coleta_recusa_tipo_customizado_pk_nula_e_constraint_nao_validada(self):
        for defect in ('schema', 'pk_nula', 'constraint', 'tabela_ausente'):
            with self.subTest(defect=defect):
                contract, cursor, responses = self.cursor_fisico()
                if defect == 'schema': responses[0][0] = ('id', 'int8', 'public', True)
                elif defect == 'pk_nula': responses[0][0] = ('id', 'int8', 'pg_catalog', False)
                elif defect == 'constraint': responses[1][0] = ('p', ['id'], None, None, [], False)
                elif defect == 'tabela_ausente': responses[0].clear()
                cursor.fetchall.side_effect = responses
                with self.assertRaises(ValueError): q.inspecionar_tipos_postgresql(cursor, contract)

    def test_contrato_nao_altera_modelos_e_migrations(self):
        current = apps.get_model('auth.User_groups')._meta.pk
        historical = self.historico.get_model('auth.User_groups')._meta.pk
        self.contrato()
        self.assertEqual(current.get_internal_type(), 'AutoField')
        self.assertEqual(historical.get_internal_type(), 'BigAutoField')
