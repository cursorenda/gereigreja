from unittest import skipUnless
from unittest.mock import patch
from io import StringIO

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import connection
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext
from django.http import HttpResponse
from django.contrib.messages.storage.fallback import FallbackStorage
from django.core.exceptions import PermissionDenied

from configuracao.models import Igreja, Ministerio, PerfilUsuario
from contas.constants import ADMIN_MINISTERIO, PASTOR_LOCAL, SECRETARIO_LOCAL
from contas.contexto_atuacao import resolver_contextos_atuacao, resolver_contextos_pastorais_legados
from contas.contexto_atuacao_sessao import ativar_contexto_atuacao, obter_contexto_atuacao_ativo
from contas.contexto_atuacao_enforcement import avaliar_acesso_com_contexto, AcessoComContexto
from contas.page_permissions import pode_acessar_secretaria
from contas.services_pastoral_authority import decidir_autoridade_pastoral, pode_exercer_pastorado
from contas.tests.test_pastoral_transition import PastoralTransitionFixture
from eventos.policies import can_close_event_financial_period
from secretaria.models import (
    Pessoa, PessoaUsuarioVinculo, ReconciliacaoPastoralIdentidade,
    ReconciliacaoPastoralIgreja, ResponsabilidadePastoral,
)
from secretaria.services_pessoa_usuario import associar_usuario_a_pessoa, desvincular_usuario_da_pessoa
from secretaria.services_reconciliacao_pastoral import registrar_reconciliacao_identidade, registrar_reconciliacao_igreja
from secretaria.services_responsabilidade_pastoral import encerrar_responsabilidade_pastoral
from tests.support.pessoa_usuario import forcar_divergencia_pessoa_usuario_para_teste
from tests import test_pessoa_usuario_multidb as multidb_fixtures


class PastoralAuthorityTests(PastoralTransitionFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.legacy(self.a)

    def identity(self, state='RECONCILED', person=None):
        person = person or self.pessoa
        return registrar_reconciliacao_identidade(
            pessoa=person, estado=state, revisado_por=self.owner, motivo='Explicit identity review',
            vinculo_usuario_confirmado=PessoaUsuarioVinculo.objects.get(pessoa=person, fim__isnull=True)
            if state == 'RECONCILED' else None,
        )

    def church(self, responsibility=None, state='RECONCILED', church=None, empty=False):
        return registrar_reconciliacao_igreja(
            igreja=church or self.a, estado=state, revisado_por=self.owner, motivo='Explicit church review',
            responsabilidade_pastoral_confirmada=responsibility,
            confirmar_sem_responsavel=empty,
        )

    def reconciled(self):
        responsibility = self.designate()
        self.identity()
        self.church(responsibility)
        return responsibility

    def decision(self, church=None):
        church = church or self.a
        return decidir_autoridade_pastoral(self.user, [church])[church.pk]

    def close(self, responsibility):
        encerrar_responsabilidade_pastoral(responsabilidade=responsibility, usuario=self.owner)

    def test_pending_pending_reuses_official_legacy(self):
        result = self.decision()
        self.assertTrue(result.allowed)
        self.assertEqual(result.source, 'LEGACY_PENDING')
        self.assertEqual([c.igreja_id for c in resolver_contextos_pastorais_legados(self.user)], [self.a.pk])

    def test_pending_empty_does_not_grant_authority(self):
        self.user.groups.clear()
        self.assertFalse(self.decision().allowed)

    def test_reconciled_exact_owner_uses_only_explicit_proof(self):
        self.reconciled()
        with patch('contas.contexto_atuacao.resolver_contextos_pastorais_legados', side_effect=AssertionError('No fallback')):
            result = self.decision()
        self.assertTrue(result.allowed)
        self.assertEqual(result.source, 'EXPLICIT_RECONCILED')
        self.assertTrue(any(c.tipo == 'pastor-local' for c in resolver_contextos_atuacao(self.user)))

    def test_capability_group_is_not_automatically_created(self):
        self.reconciled()
        self.user.groups.remove(Group.objects.get(name=PASTOR_LOCAL))
        self.assertTrue(self.decision().allowed)
        self.assertFalse(any(c.tipo == 'pastor-local' for c in resolver_contextos_atuacao(self.user)))
        self.assertFalse(self.user.groups.filter(name=PASTOR_LOCAL).exists())

    def test_wrong_person_group_cannot_resurrect_authority(self):
        self.identity()
        self.church(self.designate(person=self.person()))
        self.assertFalse(self.decision().allowed)
        self.assertEqual(self.decision().deny_reason, 'NOT_EXPLICIT_PASTOR')
        self.assertFalse(pode_acessar_secretaria(self.user, igreja=self.a))
        self.assertFalse(can_close_event_financial_period(self.user, self.a))
        self.assertFalse(any(c.tipo == 'pastor-local' for c in resolver_contextos_atuacao(self.user)))

    def test_event_policy_keeps_explicit_scope_for_accumulated_admin_pastor(self):
        self.user.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        self.a.tipo_igreja = 'sede'
        self.a.save(update_fields=['tipo_igreja'])
        self.perfil.igrejas_permitidas.clear()
        self.assertFalse(can_close_event_financial_period(self.user, self.a))

    def test_both_mixed_states_fail_closed_even_with_legacy_and_responsibility(self):
        responsibility = self.designate()
        self.identity()
        self.assertEqual(self.decision().deny_reason, 'MIXED_TRANSITION_STATE')
        # Different church with genuinely pending identity: no automatic use of explicit responsibility.
        user = get_user_model().objects.create_user(username='pending-other-pastor')
        person = self.person(user=user, church=self.b)
        user.groups.add(Group.objects.get(name=PASTOR_LOCAL))
        profile = PerfilUsuario.objects.create(user=user, ministerio=self.ministerio)
        profile.igrejas_permitidas.add(self.b)
        second = self.designate(church=self.b, person=person)
        self.church(second, church=self.b)
        d = decidir_autoridade_pastoral(user, [self.b])[self.b.pk]
        self.assertFalse(d.allowed)
        self.assertEqual(d.deny_reason, 'MIXED_TRANSITION_STATE')

    def test_pending_responsibility_alone_does_not_grant_without_legacy(self):
        self.designate()
        self.user.groups.clear()
        self.assertFalse(self.decision().allowed)

    def test_identity_conflict_and_suspended_override_both_sources(self):
        responsibility = self.designate()
        self.church(responsibility)
        for state in ['CONFLICT', 'SUSPENDED']:
            self.identity(state)
            self.assertFalse(self.decision().allowed)
            self.assertEqual(self.decision().deny_reason, 'IDENTITY_' + state)

    def test_church_conflict_and_suspended_override_both_sources(self):
        self.designate()
        self.identity()
        for state in ['CONFLICT', 'SUSPENDED']:
            self.church(state=state)
            self.assertFalse(self.decision().allowed)
            self.assertEqual(self.decision().deny_reason, 'CHURCH_' + state)

    def test_empty_reconciled_church_blocks_legacy(self):
        self.identity()
        self.church(empty=True)
        self.assertFalse(self.decision().allowed)
        self.assertTrue(self.user.groups.filter(name=PASTOR_LOCAL).exists())

    def test_identity_aba_remains_denied_until_new_review(self):
        self.reconciled()
        first = PessoaUsuarioVinculo.objects.get(pessoa=self.pessoa, fim__isnull=True)
        second = associar_usuario_a_pessoa(self.pessoa, self.owner, self.owner, 'Temporary identity', first)
        associar_usuario_a_pessoa(self.pessoa, self.user, self.owner, 'Identity returns', second)
        self.assertFalse(self.decision().allowed)
        self.assertEqual(self.decision().deny_reason, 'IDENTITY_STALE')
        self.identity()
        self.assertTrue(self.decision().allowed)

    def test_pastoral_aba_remains_denied_until_new_review(self):
        first = self.reconciled()
        self.close(first)
        self.assertEqual(self.decision().deny_reason, 'CHURCH_STALE')
        second = self.designate(person=self.person())
        self.close(second)
        third = self.designate()
        self.assertFalse(self.decision().allowed)
        self.assertEqual(self.decision().deny_reason, 'CHURCH_STALE')
        self.church(third)
        self.assertTrue(self.decision().allowed)

    def test_projection_divergence_fails_closed_without_legacy(self):
        self.reconciled()
        other = get_user_model().objects.create_user(username='divergent-login')
        forcar_divergencia_pessoa_usuario_para_teste(self.pessoa, other)
        self.assertFalse(self.decision().allowed)

    def test_historical_only_identity_never_becomes_pending(self):
        record = self.identity()
        from django.utils import timezone
        record.substituida_em = timezone.now()
        record.save(update_fields=['substituida_em'])
        self.assertEqual(self.decision().deny_reason, 'IDENTITY_STALE')

    def test_moving_login_to_unreviewed_person_does_not_reopen_fallback(self):
        self.identity()
        old_link = PessoaUsuarioVinculo.objects.get(pessoa=self.pessoa, fim__isnull=True)
        desvincular_usuario_da_pessoa(self.pessoa, self.owner, 'Detach reviewed login', old_link)
        person = self.person()
        associar_usuario_a_pessoa(person, self.user, self.owner, 'Attach another person', None)
        self.assertFalse(self.decision().allowed)
        self.assertEqual(self.decision().deny_reason, 'IDENTITY_STALE')

    def test_scope_and_tenant_preserved(self):
        self.reconciled()
        self.perfil.igrejas_permitidas.clear()
        self.assertFalse(self.decision().allowed)
        self.assertEqual(self.decision().deny_reason, 'CHURCH_OUTSIDE_SCOPE')

    def test_session_memo_cannot_keep_stale_pastoral_context(self):
        responsibility = self.reconciled()
        request = RequestFactory().get('/')
        request.user = self.user
        request.session = {}
        request.igreja_ativa = self.a
        key = f'pastor-local:igreja:{self.a.pk}'
        self.assertIsNotNone(ativar_contexto_atuacao(request, key))
        self.assertIsNotNone(obter_contexto_atuacao_ativo(request))
        self.close(responsibility)
        self.assertIsNone(obter_contexto_atuacao_ativo(request))
        self.assertNotEqual(avaliar_acesso_com_contexto(request, 'secretaria_pessoas'), AcessoComContexto.PERMITIDO)
        self.assertIsNone(ativar_contexto_atuacao(request, key))

    def test_real_selector_and_sensitive_view_revalidate_authority(self):
        from contas.views_contexto_atuacao import selecionar_contexto_atuacao
        from core.decorators import page_access_required
        responsibility = self.reconciled()
        request = RequestFactory().post('/contas/contexto-de-atuacao/', {'chave': f'pastor-local:igreja:{self.a.pk}'})
        request.user = self.user
        request.session = {}
        request.igreja_ativa = self.a
        request._messages = FallbackStorage(request)
        from django.middleware.csrf import get_token
        token = get_token(request)
        request.COOKIES[settings.CSRF_COOKIE_NAME] = request.META['CSRF_COOKIE']
        request.POST = request.POST.copy()
        request.POST['csrfmiddlewaretoken'] = token
        self.assertEqual(selecionar_contexto_atuacao(request).status_code, 302)
        self.assertEqual(request.session['contexto_atuacao'], f'pastor-local:igreja:{self.a.pk}')

        @page_access_required('secretaria_pessoas', navegacional=False)
        def sensitive_view(request):
            return HttpResponse('Authorized')

        self.assertEqual(sensitive_view(request).status_code, 200)
        self.close(responsibility)
        with self.assertRaises(PermissionDenied):
            sensitive_view(request)
        self.assertEqual(selecionar_contexto_atuacao(request).status_code, 302)
        self.assertIsNone(obter_contexto_atuacao_ativo(request))

    def test_department_and_financial_sensitive_policies_reject_stale_group(self):
        from configuracao.services_departamentos import DepartamentoVinculoService
        from financeiro.views import _user_pode_aprovar_saida
        responsibility = self.reconciled()
        self.assertTrue(_user_pode_aprovar_saida(self.user, self.a))
        DepartamentoVinculoService._validar_usuario_operador(self.user, self.a)
        self.close(responsibility)
        self.assertFalse(_user_pode_aprovar_saida(self.user, self.a))
        with self.assertRaises(ValidationError):
            DepartamentoVinculoService._validar_usuario_operador(self.user, self.a)

    def test_independent_secretary_role_and_other_contexts_preserved(self):
        self.user.groups.add(Group.objects.get_or_create(name=SECRETARIO_LOCAL)[0])
        self.reconciled()
        original = {c.chave for c in resolver_contextos_atuacao(self.user) if c.tipo != 'pastor-local'}
        self.identity('SUSPENDED')
        self.assertEqual(original, {c.chave for c in resolver_contextos_atuacao(self.user) if c.tipo != 'pastor-local'})
        self.assertTrue(pode_acessar_secretaria(self.user, igreja=self.a))

    def test_decision_is_read_only_and_reconciliation_queries_are_batched(self):
        self.reconciled()
        churches = [self.a]
        for i in range(4):
            church = Igreja.objects.create(nome_igreja=f'Batch {i}', ministerio=self.ministerio)
            self.perfil.igrejas_permitidas.add(church)
            self.church(church=church, empty=True)
            churches.append(church)
        with CaptureQueriesContext(connection) as one:
            decidir_autoridade_pastoral(self.user, [self.a])
        with CaptureQueriesContext(connection) as many:
            decidir_autoridade_pastoral(self.user, churches)
        self.assertEqual(len(one), len(many))
        self.assertTrue(all(q['sql'].lstrip().upper().startswith('SELECT') for q in many))
        self.perfil.igrejas_permitidas.set([self.a])
        with CaptureQueriesContext(connection) as one_context:
            resolver_contextos_atuacao(self.user)
        self.perfil.igrejas_permitidas.set(churches)
        with CaptureQueriesContext(connection) as many_contexts:
            resolver_contextos_atuacao(self.user)
        def proof_queries(queries):
            return sum('reconciliacaopastoral' in q['sql'].lower() for q in queries)
        self.assertEqual(proof_queries(one_context), proof_queries(many_contexts))


class SyntheticPastoralIntegrationTests(TestCase):
    def test_demo_seed_and_qa_preserve_context_contracts_after_reconciliation(self):
        from secretaria.management.commands.popular_ambiente_local import preparar_ambiente_local
        from secretaria.management.commands.popular_contextos_qa_local import preparar_qa_local
        call_command('popular_demo', settings='core.settings_test', stdout=StringIO())
        preparar_ambiente_local(password='isolated-test-only', permitir_settings_test=True)
        from contas.tests.test_services_contextos import contratar_dataset_local_para_teste
        contratar_dataset_local_para_teste(Ministerio.objects.get(administrador_principal__username='admin_ministerio_local'))
        qa, _ = preparar_qa_local(password='isolated-test-only', permitir_settings_test=True)
        demo = get_user_model().objects.get(username='acesso_demonstracao')
        pastor = get_user_model().objects.get(username='pastor_local_teste')
        users = [demo, pastor, qa]
        other = {u.pk: {c.chave for c in resolver_contextos_atuacao(u) if c.tipo != 'pastor-local'} for u in users}
        for user in users:
            person = Pessoa.objects.get(usuario=user)
            owner = person.igreja.ministerio.administrador_principal
            registrar_reconciliacao_identidade(
                pessoa=person, estado='RECONCILED', revisado_por=owner, motivo='Synthetic identity review',
                vinculo_usuario_confirmado=PessoaUsuarioVinculo.objects.get(pessoa=person, fim__isnull=True))
        for user in [demo, pastor]:
            person = Pessoa.objects.get(usuario=user)
            registrar_reconciliacao_igreja(
                igreja=person.igreja, estado='RECONCILED', revisado_por=person.igreja.ministerio.administrador_principal,
                motivo='Synthetic church review', responsabilidade_pastoral_confirmada=ResponsabilidadePastoral.objects.get(pessoa=person, data_fim__isnull=True))
        qa.groups.add(Group.objects.get(name=PASTOR_LOCAL))
        self.assertEqual(len(resolver_contextos_atuacao(demo)), 8)
        self.assertEqual(len(resolver_contextos_atuacao(qa)), 11)
        self.assertFalse(any(c.tipo == 'pastor-local' for c in resolver_contextos_atuacao(qa)))
        for user in users:
            self.assertEqual(other[user.pk], {c.chave for c in resolver_contextos_atuacao(user) if c.tipo != 'pastor-local'})
        for user in [demo, pastor]:
            church = Pessoa.objects.get(usuario=user).igreja
            self.assertEqual(decidir_autoridade_pastoral(user, [church])[church.pk].source, 'EXPLICIT_RECONCILED')


@skipUnless('secondary' in settings.DATABASES, 'Use core.settings_test_multidb.')
class PastoralAuthorityMultiDBTests(TestCase):
    databases = {'default', 'secondary'} if 'secondary' in settings.DATABASES else {'default'}
    setUp = multidb_fixtures.PessoaUsuarioMultiDBTests.setUp

    def test_cross_db_same_pk_fails_closed(self):
        local_person, local_user, _, _ = self.records['default']
        foreign_person, _, _, _ = self.records['secondary']
        self.assertFalse(pode_exercer_pastorado(local_user, foreign_person.igreja))

    def test_secondary_explicit_path_never_reads_default(self):
        person, user, owner, _ = self.records['secondary']
        church = person.igreja
        Ministerio.objects.using('secondary').filter(pk=church.ministerio_id).update(ativo=True)
        profile = PerfilUsuario.objects.using('secondary').create(user=user, ministerio=church.ministerio)
        profile.igrejas_permitidas.add(church)
        from secretaria.services_pessoa_usuario import associar_usuario_a_pessoa
        link = associar_usuario_a_pessoa(person, user, owner, 'Secondary identity')
        responsibility = ResponsabilidadePastoral.objects.using('secondary').create(pessoa=person, igreja=church, criado_por=owner)
        registrar_reconciliacao_identidade(pessoa=person, estado='RECONCILED', revisado_por=owner,
                                          motivo='Secondary review', vinculo_usuario_confirmado=link)
        registrar_reconciliacao_igreja(igreja=church, estado='RECONCILED', revisado_por=owner,
                                     motivo='Secondary review', responsabilidade_pastoral_confirmada=responsibility)
        with self.assertNumQueries(0, using='default'):
            result = decidir_autoridade_pastoral(user, [church])[church.pk]
        self.assertTrue(result.allowed, result)
        self.assertEqual(result.source, 'EXPLICIT_RECONCILED')
