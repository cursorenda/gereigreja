from django.test import TestCase
from django.contrib.auth.models import User
from django.db import connection
from django.utils import timezone

from configuracao.models import Ministerio


class JornadaImplantacao0050DbDefaultTests(TestCase):
    def _criar_ministerio_via_orm(self, sufixo):
        admin = User.objects.create_user(username=f'admin_{sufixo}@exemplo.com', password='x')
        return Ministerio.objects.create(nome_fantasia=f'Min {sufixo}', administrador_principal=admin, ativo=False)

    def test_codigo_novo_cadastra_ministerio_normalmente(self):
        ministerio = self._criar_ministerio_via_orm('novo')
        ministerio.refresh_from_db()
        self.assertEqual(ministerio.jornada_implantacao_funcao, '')
        self.assertEqual(ministerio.jornada_implantacao_conduz, '')
        self.assertIsNone(ministerio.jornada_implantacao_atualizada_em)
        self.assertIsNone(ministerio.jornada_implantacao_registrada_por_id)

    def test_insert_omitindo_campos_novos_simula_codigo_antigo(self):
        # Simula INSERT do código 2a77903 que não conhece os campos 0049.
        admin = User.objects.create_user(username='admin_oldsql@exemplo.com', password='x')
        table = Ministerio._meta.db_table
        omitted = {
            'id',
            'jornada_implantacao_funcao',
            'jornada_implantacao_conduz',
            'jornada_implantacao_atualizada_em',
            'jornada_implantacao_registrada_por_id',
        }
        with connection.cursor() as cursor:
            cols_info = connection.introspection.get_table_description(cursor, table)
        # get_table_description returns objects with .name
        col_names = [c.name for c in cols_info if c.name not in omitted]
        # Build values from an ORM-created instance so required columns have valid values.
        base = self._criar_ministerio_via_orm('baseval')
        base_row = {}
        for f in Ministerio._meta.concrete_fields:
            if f.column not in col_names:
                continue
            val = getattr(base, f.attname)
            # normalize file/image fields to DB-storable value
            if hasattr(val, 'name'):
                val = val.name
            base_row[f.column] = val
        # Override identifying fields
        base_row['nome_fantasia'] = 'Min SQL Antigo'
        base_row['administrador_principal_id'] = admin.id
        if 'codigo_unico' in base_row:
            base_row['codigo_unico'] = f'OLD-{admin.id}'
        if 'slug' in base_row:
            base_row['slug'] = f'old-{admin.id}'

        cols = [c for c in col_names if c in base_row]
        vals = [base_row[c] for c in cols]
        placeholders = ', '.join(['%s'] * len(cols))
        col_sql = ', '.join([connection.ops.quote_name(c) for c in cols])
        with connection.cursor() as cursor:
            cursor.execute(
                f'INSERT INTO {connection.ops.quote_name(table)} ({col_sql}) VALUES ({placeholders})',
                vals,
            )

        ministerio = Ministerio.objects.get(nome_fantasia='Min SQL Antigo')
        self.assertEqual(ministerio.jornada_implantacao_funcao, '')
        self.assertEqual(ministerio.jornada_implantacao_conduz, '')
        self.assertIsNone(ministerio.jornada_implantacao_atualizada_em)
        self.assertIsNone(ministerio.jornada_implantacao_registrada_por_id)

    def test_defaults_persistem_e_declaracao_existente_preservada(self):
        ministerio = self._criar_ministerio_via_orm('preservado')
        user = ministerio.administrador_principal
        ministerio.jornada_implantacao_funcao = 'secretario'
        ministerio.jornada_implantacao_conduz = 'sim'
        ministerio.jornada_implantacao_registrada_por = user
        ministerio.jornada_implantacao_atualizada_em = timezone.now()
        ministerio.save()
        ministerio.refresh_from_db()
        self.assertEqual(ministerio.jornada_implantacao_funcao, 'secretario')
        self.assertEqual(ministerio.jornada_implantacao_conduz, 'sim')
        self.assertEqual(ministerio.jornada_implantacao_registrada_por_id, user.id)
        self.assertIsNotNone(ministerio.jornada_implantacao_atualizada_em)

        outro = self._criar_ministerio_via_orm('novo2')
        self.assertEqual(outro.jornada_implantacao_funcao, '')
        self.assertEqual(outro.jornada_implantacao_conduz, '')
        self.assertIsNone(outro.jornada_implantacao_atualizada_em)
        self.assertIsNone(outro.jornada_implantacao_registrada_por_id)
