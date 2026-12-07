"""Opt-in do ensaio Stripe; nunca usar para produção ou banco local persistente."""
import os

if os.environ.get('GEREIGREJA_STRIPE_HOMOLOGACAO') != 'SOMENTE_TEST_MODE':
    raise RuntimeError('Configuração Stripe de homologação fechada por padrão.')

from .settings_test_postgresql import *  # noqa: E402,F401,F403
from .stripe_homologacao import validar_banco  # noqa: E402

STRIPE_HOMOLOGACAO = True
# A aplicação usa somente o banco sintético de teste, nunca o administrativo.
DATABASES['default']['NAME'] = P313_ALVO['test']
validar_banco(DATABASES, P313_ALVO)
DEBUG = False
ALLOWED_HOSTS = ['127.0.0.1']
MIDDLEWARE = ['core.stripe_homologacao.WebhookHomologacaoMiddleware', *MIDDLEWARE]
EMAIL_BACKEND = 'django.core.mail.backends.dummy.EmailBackend'
WAHA_BASE_URL = ''
STRIPE_SECRET_KEY = ''
STRIPE_WEBHOOK_SECRET = ''
STRIPE_PUBLISHABLE_KEY = ''
