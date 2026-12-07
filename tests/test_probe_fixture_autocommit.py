"""P3.15D.6E: preparação em SQLite em memória; nenhum cluster ou Stripe."""
from copy import deepcopy
import json
from unittest.mock import Mock

from django.db import connection, transaction
from django.test import TransactionTestCase

from tests import test_fixture_homologacao_http as base


class ProbeAutocommitTests(TransactionTestCase):
    setUp = base.FixtureHomologacaoHTTPTests.setUp
    cliente = base.FixtureHomologacaoHTTPTests.cliente

    def snapshot(self):
        from core.probe_fixture_homologacao import capturar_fixture
        return capturar_fixture(self.user, self.ministerio)

    def test_get_fora_de_atomic_200_com_apenas_gravacoes_tecnicas(self):
        from core.probe_fixture_homologacao import EscritasTecnicasProbe, comparar_fixture
        self.assertFalse(connection.in_atomic_block)
        self.assertTrue(connection.get_autocommit())
        before = self.snapshot()
        guard = EscritasTecnicasProbe(self.user.pk, self.ministerio.pk, before)
        with connection.execute_wrapper(guard):
            client = self.cliente(self.user)
            resposta = client.get(self.url)
        print(json.dumps({'etapa':'http_antes_dos_snapshots','url':self.url,'metodo':'GET',
                          'status':resposta.status_code,'redirect':resposta.get('Location')}))
        after = self.snapshot()
        resumo = comparar_fixture(before, after)
        print(json.dumps({'etapa':'probe_autocommit','url':self.url,'metodo':'GET',
            'status':resposta.status_code,'redirect':resposta.get('Location'),'tecnicas':resumo}))
        self.assertEqual(resposta.status_code, 200)
        self.assertIsNone(resposta.get('Location'))
        self.assertEqual(before['negocio'],after['negocio'])
        self.assertEqual(resumo['sessoes_novas'],1)
        self.assertEqual(resumo['auditorias_login_novas'],1)
        self.assertEqual(resumo['pageviews_novos'],1)
        self.assertFalse(guard.recusas)

    def test_atomic_real_reproduz_302_sem_alterar_guarda(self):
        from configuracao.services_contratacao_stripe import exigir_http_sem_transacao, ContratacaoBloqueada
        client = self.cliente(self.user)
        with transaction.atomic():
            with self.assertRaises(ContratacaoBloqueada): exigir_http_sem_transacao()
            resposta=client.get(self.url)
            print(json.dumps({'etapa':'probe_atomic_bloqueado','url':self.url,'status':resposta.status_code,
                              'redirect':resposta.get('Location')}))
            self.assertEqual(resposta.status_code,302)
            self.assertEqual(resposta['Location'],self.url)
            transaction.set_rollback(True)

    def test_snapshot_usa_pk_real_de_pessoa_e_detecta_alteracao_comercial(self):
        from core.probe_fixture_homologacao import comparar_fixture
        from core.stripe_homologacao import HomologacaoRecusada
        from secretaria.models import Pessoa,StatusPessoa,TipoPessoa
        pessoa=Pessoa.objects.create(nome='Pessoa sintetica',igreja=self.igreja,
            status_pessoa=StatusPessoa.objects.get_or_create(nome='Ativo')[0],
            tipo_pessoa=TipoPessoa.objects.get_or_create(nome='Congregado')[0])
        before=self.snapshot()
        self.assertEqual(before['negocio']['pessoas'][0]['pk'],pessoa.pk)
        self.plano.preco_mensal=11
        self.plano.save(update_fields=['preco_mensal'])
        with self.assertRaises(HomologacaoRecusada): comparar_fixture(before,self.snapshot())

    def test_snapshot_recusa_modificacao_de_registros_tecnicos_anteriores(self):
        from core.probe_fixture_homologacao import comparar_fixture
        from core.stripe_homologacao import HomologacaoRecusada
        self.cliente(self.user).get(self.url)
        before=self.snapshot();after=deepcopy(before)
        after['tecnicas']['auditorias_login'][0]['paginas_visitadas']+=1
        with self.assertRaises(HomologacaoRecusada): comparar_fixture(before,after)

    def test_guard_impede_comercial_permissoes_e_outro_usuario_antes_do_sql(self):
        from core.probe_fixture_homologacao import EscritasTecnicasProbe
        from core.stripe_homologacao import HomologacaoRecusada
        guard=EscritasTecnicasProbe(self.user.pk,self.ministerio.pk,self.snapshot())
        execute=Mock()
        for sql,params in [('UPDATE "configuracao_plano" SET "preco_mensal" = %s WHERE "id" = %s',(11,self.plano.pk)),
                ('INSERT INTO "auth_user_groups" ("user_id", "group_id") VALUES (%s,%s)',(self.user.pk,1)),
                ('UPDATE "auth_user" SET "is_superuser" = %s WHERE "id" = %s',(True,self.user.pk)),
                ('UPDATE "auth_user" SET "last_login" = %s WHERE "id" = %s',(None,self.user.pk+100)),
                ('DELETE FROM "django_session" WHERE "session_key" = %s',('chave_ficticia',)),
                ('INSERT INTO "configuracao_eventofunil" ("tipo", "ministerio_id") VALUES (%s,%s)',('pagamento_confirmado',self.ministerio.pk)),
                ('CREATE TABLE indevida (id int)',())]:
            with self.assertRaises(HomologacaoRecusada): guard(execute,sql,params,False,{})
        execute.assert_not_called()

    def test_guard_recusa_auditoria_de_outro_tenant_e_lista_de_params(self):
        from core.probe_fixture_homologacao import EscritasTecnicasProbe
        from core.stripe_homologacao import HomologacaoRecusada
        guard=EscritasTecnicasProbe(self.user.pk,self.ministerio.pk,self.snapshot());execute=Mock()
        with self.assertRaises(HomologacaoRecusada):
            guard(execute,'INSERT INTO "auditoria_auditsession" ("usuario_id", "ministerio_id") VALUES (%s,%s)',
                  (self.user.pk,self.ministerio.pk+1),False,{})
        with self.assertRaises(HomologacaoRecusada): guard(execute,'UPDATE "auth_user" SET "last_login" = %s',[],True,{})
        execute.assert_not_called()
