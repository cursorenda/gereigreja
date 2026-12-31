"""Regressões B5A: a atuação restringe a autorização administrativa existente."""
from tests.support.pessoa_usuario import (associar_pessoa_usuario_coerente, criar_pessoa_com_usuario_coerente, operador_tecnico_pessoa_usuario_para_teste)

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.test import RequestFactory, TestCase
from django.urls import reverse

from configuracao.models import PerfilUsuario
from contas.constants import (
    ADMIN_MINISTERIO, LIDERANCA_FINANCEIRA, LIDERANCA_SECRETARIA,
    MEMBRO_COMUM, PASTOR_LOCAL, SECRETARIO_LOCAL, TESOUREIRO,
)
from contas.contexto_atuacao import resolver_contextos_atuacao
from contas.contexto_atuacao_enforcement import resposta_contexto_ministerial
from tests import test_transversal_security as transversal


class ContextoMinisterialAdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        # Mesmo cenário tenant-safe de D1–D5, sem herdar seus testes.
        transversal.TransversalSecurityTests.setUpTestData.__func__(cls)
        # AUTH N4: estrutura deve ser inequívoca para que church seja sede principal válida.
        # (o fixture base cria 2 sedes + auto-sede do ministério; ajustamos para sede única + regional)
        from configuracao.models import Igreja as _Igreja
        auto_sede = _Igreja.objects.filter(ministerio=cls.ministerio, tipo_igreja='sede').exclude(pk__in=[cls.church.pk, cls.other_church.pk]).first()
        if auto_sede:
            auto_sede.tipo_igreja = 'regional'
            auto_sede.igreja_superior = cls.church
            auto_sede.save(update_fields=['tipo_igreja', 'igreja_superior'])
        cls.other_church.tipo_igreja = 'regional'
        cls.other_church.igreja_superior = cls.church
        cls.other_church.save(update_fields=['tipo_igreja', 'igreja_superior'])
        for role in (SECRETARIO_LOCAL, TESOUREIRO, LIDERANCA_SECRETARIA, LIDERANCA_FINANCEIRA):
            cls.user.groups.add(Group.objects.get_or_create(name=role)[0])
        associar_pessoa_usuario_coerente(cls.person, cls.user, operador=operador_tecnico_pessoa_usuario_para_teste(using=(cls.person)._state.db))
        cls.target = get_user_model().objects.create_user(username='b5a-target', email='target@example.test')
        PerfilUsuario.objects.create(user=cls.target, ministerio=cls.ministerio)

    activate = transversal.TransversalSecurityTests.activate

    def setUp(self):
        self.client.force_login(self.user)
        self.admin()

    def admin(self):
        self.activate(f'admin-ministerio:ministerio:{self.ministerio.pk}')

    def routes(self):
        return [
            ('configuracao:configuracao', []),
            ('configuracao:detalhes_ministerio', []),
            ('configuracao:editar_ministerio', []),
            ('configuracao:configuracoes_ministerio', []),
            ('configuracao:lista_igrejas', []),
            ('configuracao:adicionar_igreja', []),
            ('configuracao:editar_igreja_config', [self.church.pk]),
            ('configuracao:gestao_departamentos', []),
            ('configuracao:gestao_departamentos_ministeriais', []),
            ('configuracao:gerenciar_assinatura', []),
            ('configuracao:perfil_usuario', [self.target.pk]),
            ('configuracao:auditoria_permissoes', []),
            ('contas:lista_usuarios', []),
            ('contas:enviar_convite', []),
            ('contas:editar_papeis_usuario', [self.target.pk]),
            ('contas:painel_permissoes_global', []),
            ('contas:painel_permissoes_regional', []),
            ('contas:painel_permissoes_local', []),
            ('contas:gestao_vinculos_hierarquicos', []),
            ('contas:listar_solicitacoes', []),
            ('contas:hub_permissoes', []),
            ('auditoria:painel_auditoria', []),
            ('auditoria:acumulacao_permissoes', []),
        ]

    def assert_admin_routes_denied(self, tipo):
        context = next(c for c in resolver_contextos_atuacao(self.user) if c.tipo == tipo)
        self.activate(context.chave, self.church if context.igreja_id else None)
        for name, args in self.routes():
            with self.subTest(context=tipo, route=name):
                self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 403)

    def test_admin_pastor_context_cannot_escape(self):
        self.assert_admin_routes_denied('pastor-local')

    def test_admin_member_context_cannot_escape(self):
        self.assert_admin_routes_denied('membro')

    def test_admin_treasurer_context_cannot_escape(self):
        self.assert_admin_routes_denied('tesoureiro')

    def test_admin_local_secretary_context_cannot_escape(self):
        self.assert_admin_routes_denied('secretario-local')

    def test_admin_local_secretary_context_denied_outside_principal_unit(self):
        # AUTH N4: estrutura ambígua (2 sedes) => unidade principal não inequívoca.
        # A atuação secretario-local acumulada não deve ser derivada.
        from configuracao.models import Igreja
        Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Sede Extra Ambigua', tipo_igreja='sede')
        contexts = resolver_contextos_atuacao(self.user)
        self.assertFalse(any(c.tipo == 'secretario-local' for c in contexts))

    def test_ministerial_treasury_does_not_grant_nonfinancial_administration(self):
        self.assert_admin_routes_denied('tesouraria-ministerial')

    def test_admin_context_preserves_legitimate_routes(self):
        for name, args in self.routes():
            with self.subTest(route=name):
                with patch('contas.contexto_atuacao_sessao.resolver_contextos_atuacao', wraps=resolver_contextos_atuacao) as resolver:
                    self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 200)
                self.assertLessEqual(resolver.call_count, 1)

    def test_no_context_navigational_get_selects_actuation(self):
        self.activate('')
        for name, args in self.routes():
            with self.subTest(route=name):
                response = self.client.get(reverse(name, args=args))
                self.assertRedirects(response, reverse('contas:contexto_atuacao'), fetch_redirect_response=False)

    def test_no_context_posts_deny_without_user_church_or_invite_mutation(self):
        from configuracao.models import Igreja
        from contas.models import Convite

        self.activate('')
        before = (Igreja.objects.count(), Convite.objects.count(), set(self.target.groups.values_list('pk', flat=True)))
        calls = [
            ('contas:alternar_status_usuario', [self.target.pk], {}),
            ('contas:enviar_link_reset_senha', [self.target.pk], {}),
            ('contas:editar_papeis_usuario', [self.target.pk], {'groups': []}),
            ('contas:enviar_convite', [], {'email_convidado': 'new@example.test'}),
            ('configuracao:adicionar_igreja', [], {'nome_igreja': 'FORBIDDEN'}),
            ('configuracao:editar_igreja_config', [self.church.pk], {'nome_igreja': 'FORBIDDEN'}),
        ]
        with patch('contas.views.enviar_email_seguro') as email:
            for name, args, data in calls:
                with self.subTest(route=name):
                    self.assertEqual(self.client.post(reverse(name, args=args), data).status_code, 403)
            email.assert_not_called()
        self.target.refresh_from_db()
        self.church.refresh_from_db()
        self.assertTrue(self.target.is_active)
        self.assertNotEqual(self.church.nome_igreja, 'FORBIDDEN')
        self.assertEqual(before, (Igreja.objects.count(), Convite.objects.count(), set(self.target.groups.values_list('pk', flat=True))))

    def test_admin_json_denies_without_selector_html(self):
        self.activate('')
        group = Group.objects.get(name=ADMIN_MINISTERIO)
        for name, args in [
            ('configuracao:comparar_usuario_grupo', [self.target.pk, group.pk]),
            ('auditoria:api_estatisticas', []),
        ]:
            response = self.client.get(reverse(name, args=args))
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response['Content-Type'], 'application/json')
            self.assertIn('error', response.json())

    def test_admin_context_preserves_tenant_object_denials(self):
        group = Group.objects.get(name=ADMIN_MINISTERIO)
        for name, args, method in [
            ('configuracao:perfil_usuario', [self.foreign_user.pk], 'get'),
            ('configuracao:comparar_usuario_grupo', [self.foreign_user.pk, group.pk], 'get'),
            ('configuracao:editar_igreja_config', [self.foreign_church.pk], 'get'),
            ('configuracao:excluir_igreja', [self.foreign_church.pk], 'post'),
            ('contas:enviar_link_reset_senha', [self.foreign_user.pk], 'post'),
            ('contas:alternar_status_usuario', [self.foreign_user.pk], 'post'),
            ('auditoria:detalhes_usuario', [self.foreign_user.pk], 'get'),
        ]:
            with self.subTest(route=name):
                self.assertEqual(getattr(self.client, method)(reverse(name, args=args)).status_code, 404)
        self.foreign_user.refresh_from_db()
        self.assertTrue(self.foreign_user.is_active)

    def test_secretary_context_preserves_shared_policy_but_not_admin_policy(self):
        self.user.groups.remove(Group.objects.get(name=ADMIN_MINISTERIO))
        self.activate(f'secretaria-ministerial:ministerio:{self.ministerio.pk}')
        for name in ('contas:lista_usuarios', 'contas:enviar_convite', 'configuracao:centro_ministerial'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        self.assertEqual(self.client.get(reverse('configuracao:editar_ministerio')).status_code, 403)

    def test_canonical_denial_overrides_forged_admin_context(self):
        from configuracao.views_permissions import auditoria_permissoes

        self.user.groups.clear()
        request = RequestFactory().get('/')
        request.user = get_user_model().objects.get(pk=self.user.pk)
        request.session = {'contexto_atuacao': f'admin-ministerio:ministerio:{self.ministerio.pk}'}
        with patch('contas.contexto_atuacao_enforcement.obter_contexto_atuacao_ativo') as context:
            with self.assertRaises(PermissionDenied):
                auditoria_permissoes(request)
            context.assert_not_called()

    def test_resolver_is_called_at_most_once_in_admin_request(self):
        with patch('contas.contexto_atuacao_sessao.resolver_contextos_atuacao', wraps=resolver_contextos_atuacao) as resolver:
            self.assertEqual(self.client.get(reverse('contas:lista_usuarios')).status_code, 200)
        self.assertLessEqual(resolver.call_count, 1)

    def test_billing_does_not_call_provider_under_incompatible_context(self):
        self.activate(f'pastor-local:igreja:{self.church.pk}', self.church)
        with patch('configuracao.views.stripe.billing_portal.Session.create') as provider:
            self.assertEqual(self.client.get(reverse('configuracao:billing_portal')).status_code, 403)
            provider.assert_not_called()

    def test_personal_and_geographic_routes_remain_neutral(self):
        self.activate(f'membro:ministerio:{self.ministerio.pk}')
        for name in ('configuracao:meus_departamentos', 'contas:minhas_solicitacoes', 'configuracao:api_buscar_cidades'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_only_superuser_bypasses_context_not_username_or_staff(self):
        request = RequestFactory().get('/')
        request.user = self.user
        request.session = {}
        request.user.is_superuser = True
        self.assertIsNone(resposta_contexto_ministerial(request))
        request.user.is_superuser = False
        request.user.username = 'demo_b5a'
        self.assertEqual(resposta_contexto_ministerial(request, navegacional=False).status_code, 403)
        request.user.username = 'ordinary_staff'
        request.user.is_staff = True
        self.assertEqual(resposta_contexto_ministerial(request, navegacional=False).status_code, 403)

    def test_center_ministerial_existing_context_gate_preserved(self):
        self.activate(f'pastor-local:igreja:{self.church.pk}', self.church)
        self.assertEqual(self.client.get(reverse('configuracao:centro_ministerial')).status_code, 403)
        self.admin()
        self.assertEqual(self.client.get(reverse('configuracao:centro_ministerial')).status_code, 200)

    def test_department_membership_does_not_grant_administration(self):
        from configuracao.models import Departamento, DepartamentoVinculo

        departamento = Departamento.objects.filter(igreja=self.church).first()
        DepartamentoVinculo.objects.create(departamento=departamento, membro=self.person)
        self.user.groups.set([Group.objects.get(name=MEMBRO_COMUM)])
        self.activate(f'membro:ministerio:{self.ministerio.pk}')
        self.assertEqual(self.client.get(reverse('configuracao:gestao_departamentos_ministeriais')).status_code, 403)
        self.assertEqual(self.client.post(reverse('configuracao:gestao_departamentos'), {
            'action': 'ativar_departamento_ministerial', 'igreja_id': self.church.pk,
        }).status_code, 403)

    def test_admin_status_and_hierarchy_mutations_remain_available(self):
        from contas.models import HierarquiaPermissoes

        vinculo = HierarquiaPermissoes.objects.create(
            usuario_superior=self.user, usuario_subordinado=self.target,
            nivel_superior=ADMIN_MINISTERIO, igreja=self.church,
        )
        self.assertEqual(self.client.post(reverse('contas:alternar_status_usuario', args=[self.target.pk])).status_code, 302)
        self.target.refresh_from_db()
        self.assertFalse(self.target.is_active)
        self.assertEqual(self.client.post(reverse('contas:inativar_vinculo_hierarquico', args=[vinculo.pk])).status_code, 302)
        vinculo.refresh_from_db()
        self.assertFalse(vinculo.ativo)

    def test_no_context_cannot_change_hierarchy_or_invite_status(self):
        from contas.models import Convite, HierarquiaPermissoes

        vinculo = HierarquiaPermissoes.objects.create(
            usuario_superior=self.user, usuario_subordinado=self.target,
            nivel_superior=ADMIN_MINISTERIO, igreja=self.church,
        )
        convite = Convite.objects.create(remetente=self.user, ministerio=self.ministerio, email_convidado='invite@example.test')
        self.activate('')
        for name, pk in [('contas:inativar_vinculo_hierarquico', vinculo.pk), ('contas:cancelar_convite', convite.pk)]:
            self.assertEqual(self.client.post(reverse(name, args=[pk])).status_code, 403)
        vinculo.refresh_from_db()
        convite.refresh_from_db()
        self.assertTrue(vinculo.ativo)
        self.assertEqual(convite.status, 'pendente')


class MinisterialBlockerFixTests(TestCase):
    """Somente os dois blockers do gate final; os 20 cenários B5A ficam intactos."""

    @classmethod
    def setUpTestData(cls):
        ContextoMinisterialAdminTests.setUpTestData.__func__(cls)

    activate = ContextoMinisterialAdminTests.activate

    def setUp(self):
        from configuracao.models import Departamento

        self.client.force_login(self.user)
        self.departamento = Departamento.objects.get(igreja=self.church, codigo_interno='MISSOES')
        Departamento.objects.filter(pk=self.departamento.pk).update(tipo_departamento=Departamento.TIPO_PERSONALIZADO)

    def test_department_denials_do_not_sync_or_change_objects(self):
        from configuracao.models import Departamento
        from financeiro.models import DepartamentoFinanceiro, FundoDepartamental

        before = (
            list(Departamento.objects.order_by('pk').values()),
            list(DepartamentoFinanceiro.objects.order_by('pk').values()),
            list(FundoDepartamental.objects.order_by('pk').values()),
        )
        for context in ('', f'pastor-local:igreja:{self.church.pk}', f'membro:ministerio:{self.ministerio.pk}'):
            self.activate(context, self.church if context.startswith('pastor-local') else None)
            for action in ('adicionar_vinculo_departamento', 'encerrar_vinculo_departamento', 'editar_departamento', 'salvar_financeiro_departamento'):
                with self.subTest(context=context, action=action):
                    with patch('financeiro.services.DepartamentoFinanceiroService.garantir_departamentos_padrao_para_igreja') as sync:
                        response = self.client.post(reverse('configuracao:gestao_departamentos'), {
                            'action': action, 'igreja_id': self.church.pk,
                            'departamento_id': self.departamento.pk, 'membro': self.person.pk,
                        })
                        self.assertEqual(response.status_code, 403)
                        sync.assert_not_called()
                    self.assertEqual(before, (
                        list(Departamento.objects.order_by('pk').values()),
                        list(DepartamentoFinanceiro.objects.order_by('pk').values()),
                        list(FundoDepartamental.objects.order_by('pk').values()),
                    ))

    def test_valid_admin_context_preserves_real_sync(self):
        from configuracao.models import Departamento

        self.activate(f'admin-ministerio:ministerio:{self.ministerio.pk}')
        response = self.client.get(reverse('configuracao:gestao_departamentos'), {'igreja_id': self.church.pk})
        self.assertEqual(response.status_code, 200)
        self.departamento.refresh_from_db()
        self.assertEqual(self.departamento.tipo_departamento, Departamento.TIPO_PADRAO)

    def test_invalid_post_object_does_not_sync_even_with_admin_context(self):
        from configuracao.models import Departamento

        foreign_department = Departamento.objects.filter(igreja=self.foreign_church).first()
        self.activate(f'admin-ministerio:ministerio:{self.ministerio.pk}')
        for action in ('editar_departamento', 'confirmar_legado_departamento', 'salvar_financeiro_departamento', 'criar_departamento'):
            with self.subTest(action=action):
                with patch('financeiro.services.DepartamentoFinanceiroService.garantir_departamentos_padrao_para_igreja') as sync:
                    response = self.client.post(reverse('configuracao:gestao_departamentos'), {
                        'action': action, 'igreja_id': self.church.pk, 'departamento_id': foreign_department.pk,
                    })
                    self.assertIn(response.status_code, (302, 403))
                    sync.assert_not_called()
        self.departamento.refresh_from_db()
        self.assertEqual(self.departamento.tipo_departamento, Departamento.TIPO_PERSONALIZADO)

    def lgpd(self, email='lgpd-safe@example.test'):
        self.target.email = email
        self.target.save(update_fields=['email'])
        self.target.groups.add(Group.objects.get_or_create(name=MEMBRO_COMUM)[0])
        self.client.force_login(self.target)
        response = self.client.get(reverse('contas:meus_dados_lgpd'))
        self.assertEqual(response.status_code, 200)
        return response

    def make_person(self, **kwargs):
        from secretaria.models import Membro

        return criar_pessoa_com_usuario_coerente(igreja=kwargs.get('church', self.church), usuario=kwargs.get('user'), email=kwargs.get('email', 'lgpd-safe@example.test'), nome='LGPD SAFE PERSON', tipo_pessoa=self.person.tipo_pessoa, status_pessoa=self.person.status_pessoa, modelo=Membro, operador=operador_tecnico_pessoa_usuario_para_teste(using=(kwargs.get('church', self.church))._state.db))

    def test_lgpd_prefers_direct_same_tenant_identity(self):
        direct = self.make_person(user=self.target, email='different@example.test')
        self.make_person()
        self.make_person(church=self.foreign_church)
        self.assertEqual(self.lgpd().context['membro'].pk, direct.pk)

    def test_lgpd_accepts_only_unique_unlinked_same_tenant_fallback(self):
        safe = self.make_person()
        self.make_person(church=self.foreign_church)
        self.assertEqual(self.lgpd().context['membro'].pk, safe.pk)
        safe.refresh_from_db()
        self.assertIsNone(safe.usuario_id)

    def test_lgpd_never_uses_foreign_email_match(self):
        self.make_person(church=self.foreign_church)
        self.assertIsNone(self.lgpd().context['membro'])

    def test_lgpd_rejects_ambiguous_same_tenant_email(self):
        self.make_person()
        self.make_person()
        self.assertIsNone(self.lgpd().context['membro'])

    def test_lgpd_rejects_fallback_already_linked_to_another_user(self):
        self.make_person(user=self.owner)
        self.assertIsNone(self.lgpd().context['membro'])

    def test_lgpd_foreign_direct_link_fails_closed_without_email_fallback(self):
        self.make_person(church=self.foreign_church, user=self.target)
        self.make_person()
        self.assertIsNone(self.lgpd().context['membro'])

    def test_lgpd_empty_email_does_not_associate_person(self):
        self.make_person(email='')
        self.assertIsNone(self.lgpd(email='').context['membro'])

    def test_lgpd_without_profile_does_not_associate_person(self):
        from contas.views import meus_dados_lgpd
        from django.http import HttpResponse

        self.make_person()
        self.target.perfil.delete()
        request = RequestFactory().get('/contas/meus-dados/')
        request.user = get_user_model().objects.get(pk=self.target.pk)
        with patch('contas.views.render', return_value=HttpResponse()) as render:
            self.assertEqual(meus_dados_lgpd(request).status_code, 200)
        self.assertIsNone(render.call_args.args[2]['membro'])
