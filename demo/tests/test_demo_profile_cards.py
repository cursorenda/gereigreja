"""A vitrine usa a identidade única, o resolver, o seletor e os guards reais."""

from io import StringIO
import re
from unittest.mock import patch

from django.contrib.auth import SESSION_KEY, get_user_model
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from configuracao.models import Igreja, Ministerio, PerfilUsuario
from contas.contexto_atuacao import resolver_contextos_atuacao
from demo.services import DEMO_CONTEXT_TYPES, DEMO_USERNAME, obter_identidade_demonstracao
from eventos.models import Evento
from financeiro.models import Receitas, Despesas
from notificacoes.models import Notificacao, NotificacaoEnviada
from secretaria.models import Pessoa, MembroCargo
from escola_biblica.models import Classe, Turma


class UnifiedDemoContextTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('popular_demo', settings='core.settings_test', stdout=StringIO())
        cls.user = obter_identidade_demonstracao()

    def setUp(self):
        self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('External request blocked')))

    def enter(self):
        response = self.client.post(reverse('demo:demo_login'))
        self.assertRedirects(response, reverse('contas:contexto_atuacao'), fetch_redirect_response=False)
        self.assertEqual(self.client.session[SESSION_KEY], str(self.user.pk))

    def counts(self):
        return tuple(model.objects.count() for model in (
            get_user_model(), PerfilUsuario, Pessoa, MembroCargo, Igreja,
            Classe, Turma, Evento, Receitas, Despesas, Notificacao, NotificacaoEnviada,
            get_user_model().groups.through, Turma.membros.through,
        ))

    def test_public_entry_has_one_action_and_no_parallel_profile_catalog(self):
        response = self.client.get(reverse('demo:demo_login'))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'name="perfil"')
        self.assertNotContains(response, 'demo-contexto-card')
        self.assertContains(response, 'Entrar na demonstração')

    def test_csrf_is_required_before_login(self):
        client = Client(enforce_csrf_checks=True)
        url = reverse('demo:demo_login')
        self.assertEqual(client.post(url).status_code, 403)
        response = client.get(url)
        token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', response.content.decode()).group(1)
        self.assertEqual(client.post(url, {'csrfmiddlewaretoken': token}).status_code, 302)
        self.assertEqual(client.session[SESSION_KEY], str(self.user.pk))

    def test_profile_or_username_input_cannot_choose_legacy_or_foreign_user(self):
        for target in ('demo_admin', 'demo_membro', 'foreign-user'):
            response = self.client.post(reverse('demo:demo_login'), {'perfil': target, 'username': target})
            self.assertEqual(response.status_code, 302)
            self.assertEqual(self.client.session[SESSION_KEY], str(self.user.pk))

    def test_real_resolver_template_and_exact_commercial_subset(self):
        self.enter()
        response = self.client.get(reverse('contas:contexto_atuacao'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'contas/contexto_atuacao.html')
        self.assertTemplateNotUsed(response, 'demo/_perfil_selector_cards.html')
        real = resolver_contextos_atuacao(self.user)
        self.assertEqual(tuple(response.context['contextos_atuacao']), real)
        self.assertEqual(len(real), 8)
        self.assertEqual({ctx.tipo for ctx in real}, DEMO_CONTEXT_TYPES)

    def test_all_commercial_cards_preserve_user_and_open_real_destination(self):
        self.enter()
        for context in resolver_contextos_atuacao(self.user):
            with self.subTest(tipo=context.tipo):
                response = self.client.post(reverse('contas:contexto_atuacao'), {'chave': context.chave})
                self.assertRedirects(response, context.url_destino, fetch_redirect_response=False)
                self.assertEqual(self.client.session[SESSION_KEY], str(self.user.pk))
                self.assertEqual(self.client.session['contexto_atuacao'], context.chave)
                destination = self.client.get(context.url_destino, follow=True)
                self.assertEqual(destination.status_code, 200)
                self.assertNotIn(reverse('demo:demo_trocar_perfil'), [url for url, _ in destination.redirect_chain])

    def test_old_switch_url_no_longer_authenticates_another_user(self):
        self.enter()
        response = self.client.post(reverse('demo:demo_trocar_perfil'), {'perfil': 'membro'})
        self.assertRedirects(response, reverse('contas:contexto_atuacao'), fetch_redirect_response=False)
        self.assertEqual(self.client.session[SESSION_KEY], str(self.user.pk))

    def test_identity_has_no_staff_superuser_prefix_or_shared_password(self):
        self.assertFalse(self.user.is_staff)
        self.assertFalse(self.user.is_superuser)
        self.assertFalse(self.user.username.startswith('demo_'))
        self.assertFalse(self.user.has_usable_password())
        self.assertEqual(self.user.username, DEMO_USERNAME)

    def test_population_reuses_shared_builder_and_is_idempotent(self):
        from contas.services_contextos import preparar_vinculos_contextos

        before = self.counts()
        with patch('demo.services.preparar_vinculos_contextos', wraps=preparar_vinculos_contextos) as builder:
            call_command('popular_demo', settings='core.settings_test', stdout=StringIO())
        self.assertEqual(builder.call_count, 1)
        self.assertEqual(builder.call_args.kwargs['tipos'], DEMO_CONTEXT_TYPES)
        self.assertEqual(self.counts(), before)
        self.assertEqual(obter_identidade_demonstracao().pk, self.user.pk)

    def test_reset_repopulation_preserves_identity_contexts_and_legacy_references(self):
        user_ids = set(get_user_model().objects.values_list('pk', flat=True))
        keys = [ctx.chave for ctx in resolver_contextos_atuacao(self.user)]
        ministry_id = self.user.perfil.ministerio_id
        call_command('reset_demo', ministerio_id=ministry_id, settings='core.settings_test', stdout=StringIO())
        call_command('popular_demo', ministerio_id=ministry_id, settings='core.settings_test', stdout=StringIO())
        self.assertEqual(obter_identidade_demonstracao().pk, self.user.pk)
        self.assertEqual([ctx.chave for ctx in resolver_contextos_atuacao(self.user)], keys)
        self.assertEqual(set(get_user_model().objects.values_list('pk', flat=True)), user_ids)
        self.enter()
        self.assertEqual(self.client.get(reverse('contas:contexto_atuacao')).status_code, 200)

    def test_canonical_context_restriction_is_not_bypassed_by_demo_tenant(self):
        self.enter()
        member = next(ctx for ctx in resolver_contextos_atuacao(self.user) if ctx.tipo == 'membro')
        self.client.post(reverse('contas:contexto_atuacao'), {'chave': member.chave})
        self.assertEqual(self.client.get(reverse('configuracao:centro_ministerial')).status_code, 403)

    def test_cross_tenant_keys_and_event_objects_are_denied(self):
        foreign_owner = get_user_model().objects.create_user(username='foreign-owner')
        ministry = Ministerio.objects.create(nome_fantasia='FOREIGN DEMO TEST', administrador_principal=foreign_owner, ativo=True)
        church = Igreja.objects.get(ministerio=ministry)
        self.enter()
        response = self.client.post(reverse('contas:contexto_atuacao'), {'chave': f'equipe-eventos:igreja:{church.pk}'})
        self.assertEqual(response.status_code, 302)
        self.assertNotIn('contexto_atuacao', self.client.session)
        context = next(ctx for ctx in resolver_contextos_atuacao(self.user) if ctx.tipo == 'equipe-eventos')
        self.client.post(reverse('contas:contexto_atuacao'), {'chave': context.chave})
        self.assertNotIn(church.pk, self.user.perfil.igrejas_permitidas.values_list('pk', flat=True))
        before = dict(self.client.session)
        response = self.client.post(reverse('configuracao:set_active_church'), {'igreja_id_selector': church.pk})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.session['igreja_ativa_id'], before['igreja_ativa_id'])
        self.assertEqual(self.client.session['contexto_atuacao'], before['contexto_atuacao'])
        event = Evento.objects.create(igreja=church, titulo='Foreign event', tipo='culto', data_inicio=timezone.now())
        self.assertEqual(self.client.get(reverse('eventos:detalhe_evento', args=[event.pk])).status_code, 404)

    def test_demo_stripe_paths_deny_before_external_calls(self):
        self.enter()
        context = next(ctx for ctx in resolver_contextos_atuacao(self.user) if ctx.tipo == 'admin-ministerio')
        self.client.post(reverse('contas:contexto_atuacao'), {'chave': context.chave})
        with patch('configuracao.views.stripe.checkout.Session.retrieve') as retrieve, \
             patch('configuracao.views.stripe.checkout.Session.create') as create, \
             patch('configuracao.views.stripe.billing_portal.Session.create') as portal:
            url = reverse('configuracao:gerenciar_assinatura')
            self.assertEqual(self.client.get(url, {'status': 'success', 'session_id': 'fake'}).status_code, 403)
            self.assertEqual(self.client.post(url, {'plano_id': '1', 'ciclo_pagamento': 'mensal'}).status_code, 403)
            self.assertEqual(self.client.get(reverse('configuracao:billing_portal')).status_code, 403)
            retrieve.assert_not_called(); create.assert_not_called(); portal.assert_not_called()

    def test_reset_requires_post_csrf_and_effective_admin_context(self):
        self.enter()
        url = reverse('demo:demo_reset')
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url).status_code, 403)
        context = next(ctx for ctx in resolver_contextos_atuacao(self.user) if ctx.tipo == 'admin-ministerio')
        self.client.post(reverse('contas:contexto_atuacao'), {'chave': context.chave})
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(url).status_code, 403)
        response = self.client.post(url)
        self.assertRedirects(response, reverse('contas:contexto_atuacao'), fetch_redirect_response=False)
        self.assertEqual(self.client.session[SESSION_KEY], str(self.user.pk))

    def test_public_reset_cannot_target_another_demo_tenant(self):
        owner = get_user_model().objects.create_user(username='other-demo-owner')
        ministry = Ministerio.objects.create(nome_fantasia='OTHER DEMO', administrador_principal=owner,
                                             ativo=True, is_demo=True)
        church = Igreja.objects.get(ministerio=ministry)
        event = Evento.objects.create(igreja=church, titulo='Keep other demo', tipo='culto', data_inicio=timezone.now())
        self.enter()
        context = next(ctx for ctx in resolver_contextos_atuacao(self.user) if ctx.tipo == 'admin-ministerio')
        self.client.post(reverse('contas:contexto_atuacao'), {'chave': context.chave})
        response = self.client.post(reverse('demo:demo_reset'), {'ministerio_id': ministry.pk})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Evento.objects.filter(pk=event.pk, igreja=church).exists())
