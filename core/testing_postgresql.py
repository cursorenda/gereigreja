"""Runner opt-in: não reutiliza nem apaga bancos de teste automaticamente."""
import os

from django.conf import settings
from django.db import connections
from django.test.runner import DiscoverRunner


class HomologacaoPostgreSQLRunner(DiscoverRunner):
    def setup_databases(self, **kwargs):
        if not settings.P313_HOMOLOGACAO or settings.MIGRATION_MODULES != {} or self.parallel != 1:
            raise RuntimeError('Exige settings P3.13, migrations reais e --parallel=1.')
        conn = connections['default']
        if conn.settings_dict['ENGINE'] != 'core.postgresql_homologacao_backend':
            raise RuntimeError('Backend de proteção obrigatório.')
        if (conn.settings_dict['NAME'] != settings.P313_ALVO['admin']
                or conn.settings_dict['TEST']['NAME'] != settings.P313_ALVO['test']):
            raise RuntimeError('Nomes de bancos divergentes do alvo autorizado.')
        # Exclusão entre runners antes de qualquer conexão. A marca persiste
        # inclusive após falha; um novo ensaio exige alvo novo, sem auto-limpeza.
        claim = settings.P313_ALVO['root'] / 'runner.claim'
        fd = os.open(claim, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        with conn._nodb_cursor() as cursor:
            cursor.execute('SELECT 1 FROM pg_database WHERE datname = %s', [settings.P313_ALVO['test']])
            if cursor.fetchone():
                raise RuntimeError('Banco de teste já existe. Não será reutilizado ou apagado; autorize um alvo novo.')
        self.keepdb = True
        return super().setup_databases(**kwargs)

    def teardown_databases(self, old_config, **kwargs):
        # Reter para inspeção; remoção do cluster fica manual e requer autorização.
        self.keepdb = True
        return super().teardown_databases(old_config, **kwargs)
