"""Somente cluster P3.13 explicitamente autorizado; nunca iniciar serviço aqui."""
import os
from .postgresql_homologacao import preparar_alvo, banco_descartavel, impedir_dotenv, impedir_arquivo_env

# A ausência da autorização interrompe o import antes dos settings comuns.
P313_ALVO = preparar_alvo(os.environ)
impedir_arquivo_env()
impedir_dotenv()

from .settings_test_migrations import *  # noqa: E402,F401,F403

P313_HOMOLOGACAO = True
DATABASES = {'default': banco_descartavel(P313_ALVO)}
DISPOSABLE_POSTGRES_TEST_DATABASES = (P313_ALVO['test'],)
TEST_RUNNER = 'core.testing_postgresql.HomologacaoPostgreSQLRunner'
