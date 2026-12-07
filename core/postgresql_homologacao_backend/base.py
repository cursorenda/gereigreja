import os

from django.db.backends.postgresql.base import DatabaseWrapper as PostgreSQLWrapper

from core.postgresql_homologacao import preparar_alvo, validar_parametros, validar_identidade


class DatabaseWrapper(PostgreSQLWrapper):
    def get_new_connection(self, conn_params):
        alvo = preparar_alvo(os.environ)
        validar_parametros(conn_params, alvo, manutencao=self.settings_dict['NAME'] is None)
        conn = super().get_new_connection(conn_params)
        try:
            # Verificação somente leitura em TODA conexão, antes de qualquer ORM,
            # DDL ou fixture, inclusive a conexão administrativa do runner.
            with conn.cursor() as cursor:
                cursor.execute('SELECT system_identifier::text FROM pg_control_system()')
                cluster = cursor.fetchone()[0]
                cursor.execute('SHOW data_directory')
                diretorio = cursor.fetchone()[0]
            validar_identidade(cluster, diretorio, alvo)
            # Não deixar uma transação implícita aberta pela inspeção de identidade.
            conn.rollback()
        except BaseException:
            conn.close()
            raise
        return conn
