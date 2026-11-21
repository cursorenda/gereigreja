"""5C1: regressões de escapes entre atuações, escopo e identidade pessoal."""
from tests.support.pessoa_usuario import (associar_pessoa_usuario_coerente, operador_tecnico_pessoa_usuario_para_teste)

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from comunicacao.models import AutomacaoAniversariantes, Aviso, WhatsAppConfiguracao, WhatsAppConfiguracaoGlobal, WhatsAppMensagemLog
from comunicacao.selectors import listar_agendamentos_aniversariantes, obter_automacao_aniversariantes
from configuracao.models import Plano
from contas.constants import ADMIN_MINISTERIO, LIDERANCA_SECRETARIA, PASTOR_LOCAL, SECRETARIO_LOCAL
from contas.tests import test_contexto_eventos as event_fixtures
from contas.views import _resolver_pessoa_lgpd
from secretaria.models import Membro, PresencaVisitanteEvento


class ContextoTransversalClosureTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        event_fixtures.ContextoEventosTests.setUpTestData.__func__(cls)
        Plano.objects.update(permite_modulo_comunicacao=True)
        cls.user.groups.add(Group.objects.get_or_create(name=PASTOR_LOCAL)[0])
        from tests.support.pastoral import pastor_explicito_para_teste
        pastor_explicito_para_teste(cls.user, [cls.church_a])

    def setUp(self):
        self.client.force_login(self.user)

    def activate(self, kind='pastor-local', church=None):
        local = kind not in ('admin-ministerio', 'secretaria-ministerial')
        scope = (church or self.church_a) if local else self.ministry
        key = f'{kind}:{"igreja" if local else "ministerio"}:{scope.pk}'
        response = self.client.post(reverse('contas:contexto_atuacao'), {'chave': key})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.session['contexto_atuacao'], key)

    def add_admin(self):
        self.user.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])

    def config(self, church):
        return WhatsAppConfiguracao.objects.create(
            ministerio=church.ministerio, igreja=church, numero_envio='5511999999999',
        )

    def test_events_context_cuts_accumulated_pastor_access(self):
        self.activate('equipe-eventos')
        for route in ('secretaria:registrar_presenca_visitante_evento',
                      'secretaria:imprimir_lista_membros', 'secretaria:central_visitacao',
                      'comunicacao:home'):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(reverse(route)).status_code, 403)
        self.assertFalse(AutomacaoAniversariantes.objects.exists())

    def _assert_residual_local_get_cannot_create_ministerial_automation(self, route):
        self.add_admin()
        self.activate()
        before = AutomacaoAniversariantes.objects.count()
        self.assertEqual(before, 0)
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse(route))
        self.assertEqual(AutomacaoAniversariantes.objects.count(), before)
        self.assertEqual(response.status_code, 403)
        self.assertFalse(any('comunicacao_automacaoaniversariantes' in q['sql'].lower() for q in queries))

    def test_residual_email_local_get_cannot_create_ministerial_automation(self):
        self._assert_residual_local_get_cannot_create_ministerial_automation('comunicacao:enviar_email_massa')

    def test_residual_whatsapp_local_get_cannot_create_ministerial_automation(self):
        self._assert_residual_local_get_cannot_create_ministerial_automation('comunicacao:enviar_whatsapp_massa')

    def test_residual_preview_local_get_cannot_create_ministerial_automation(self):
        self._assert_residual_local_get_cannot_create_ministerial_automation('comunicacao:visualizar_template_email_aniversario')

    def test_residual_local_page_cannot_reuse_global_automation_or_other_church_schedule(self):
        self.add_admin()
        self.activate()
        config = self.config(self.church_b)
        WhatsAppConfiguracao.objects.filter(pk=config.pk).update(ativo=True, auto_aniversariantes=True)
        AutomacaoAniversariantes.objects.create(ministerio=self.ministry, email_assunto_template='MINISTERIAL ONLY')
        before = list(AutomacaoAniversariantes.objects.values())
        for route in ('comunicacao:enviar_email_massa', 'comunicacao:enviar_whatsapp_massa', 'comunicacao:visualizar_template_email_aniversario'):
            with self.subTest(route=route), CaptureQueriesContext(connection) as queries:
                response = self.client.get(reverse(route))
            self.assertEqual(response.status_code, 403)
            self.assertFalse(any('comunicacao_automacaoaniversariantes' in q['sql'].lower() for q in queries))
            self.assertFalse(any('comunicacao_whatsappconfiguracao' in q['sql'].lower() for q in queries))
        self.assertEqual(list(AutomacaoAniversariantes.objects.values()), before)

    def automation_request(self):
        request = RequestFactory().get('/')
        request.user = get_user_model().objects.get(pk=self.user.pk)
        request.session = dict(self.client.session)
        request.igreja_ativa = self.church_a if request.session.get('igreja_ativa_id') == self.church_a.pk else None
        return request

    def test_residual_shared_helpers_reject_local_scope_before_reading_resource(self):
        self.add_admin()
        self.user.groups.add(Group.objects.get_or_create(name=SECRETARIO_LOCAL)[0])
        for kind in ('pastor-local', 'secretario-local', 'equipe-eventos'):
            self.activate(kind)
            for helper in (obter_automacao_aniversariantes, listar_agendamentos_aniversariantes):
                with self.subTest(kind=kind, helper=helper.__name__), CaptureQueriesContext(connection) as queries:
                    with self.assertRaises(PermissionDenied):
                        helper(ministerio=self.ministry, request=self.automation_request())
                self.assertFalse(any('comunicacao_automacaoaniversariantes' in q['sql'].lower() for q in queries))
        self.assertFalse(AutomacaoAniversariantes.objects.exists())

    def test_residual_shared_helper_rejects_another_ministry_and_forged_context(self):
        self.add_admin()
        self.activate('admin-ministerio')
        with self.assertRaises(PermissionDenied):
            obter_automacao_aniversariantes(ministerio=self.foreign_ministry, request=self.automation_request())
        request = self.automation_request()
        request.session['contexto_atuacao'] = f'admin-ministerio:ministerio:{self.foreign_ministry.pk}'
        with self.assertRaises(PermissionDenied):
            obter_automacao_aniversariantes(ministerio=self.ministry, request=request)
        self.assertFalse(AutomacaoAniversariantes.objects.exists())

    def test_residual_shared_helper_canonical_denial_precedes_mutation(self):
        self.add_admin()
        self.activate('admin-ministerio')
        Plano.objects.update(permite_modulo_comunicacao=False)
        with self.assertRaises(PermissionDenied):
            obter_automacao_aniversariantes(ministerio=self.ministry, request=self.automation_request())
        self.assertFalse(AutomacaoAniversariantes.objects.exists())

    def test_residual_ministerial_consumers_preserve_scope_and_idempotent_get(self):
        self.add_admin()
        self.activate('admin-ministerio')
        config = self.config(self.church_b)
        WhatsAppConfiguracao.objects.filter(pk=config.pk).update(ativo=True, auto_aniversariantes=True)
        for route in ('comunicacao:enviar_email_massa', 'comunicacao:enviar_whatsapp_massa',
                      'comunicacao:visualizar_template_email_aniversario', 'comunicacao:configurar_automacao_aniversariantes'):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assertEqual(response.status_code, 200)
                before = list(AutomacaoAniversariantes.objects.values())
                self.assertEqual(self.client.get(reverse(route)).status_code, 200)
                self.assertEqual(list(AutomacaoAniversariantes.objects.values()), before)
                self.assertEqual(AutomacaoAniversariantes.objects.filter(ministerio=self.ministry).count(), 1)
                self.assertFalse(AutomacaoAniversariantes.objects.filter(ministerio=self.foreign_ministry).exists())
                if route != 'comunicacao:visualizar_template_email_aniversario':
                    self.assertTrue(any('1 congregacao(oes)' in item['resumo'] for item in response.context['agendamentos_aniversario']))

    def test_reception_denied_post_has_no_attendance_write(self):
        self.activate('equipe-eventos')
        before = PresencaVisitanteEvento.objects.count()
        response = self.client.post(reverse('secretaria:ajax_registrar_presenca_evento'), {
            'evento': self.event_a.pk, 'membro': self.person_a.pk,
        })
        self.assertEqual(response.status_code, 403)
        self.assertEqual(PresencaVisitanteEvento.objects.count(), before)

    def test_pastor_authorized_local_surfaces_are_preserved(self):
        self.activate()
        for route in ('secretaria:registrar_presenca_visitante_evento',
                      'secretaria:imprimir_lista_membros', 'secretaria:central_visitacao',
                      'comunicacao:home'):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(reverse(route)).status_code, 200)
        response = self.client.get(reverse('secretaria:imprimir_lista_membros'))
        self.assertContains(response, self.person_a.nome)
        self.assertNotContains(response, self.person_b.nome)
        self.assertNotContains(response, self.foreign_person.nome)

    def test_secretary_authorized_local_surfaces_are_preserved(self):
        self.user.groups.remove(Group.objects.get(name=PASTOR_LOCAL))
        self.user.groups.add(Group.objects.get_or_create(name=SECRETARIO_LOCAL)[0])
        self.activate('secretario-local')
        for route in ('secretaria:registrar_presenca_visitante_evento',
                      'secretaria:imprimir_lista_membros', 'secretaria:central_visitacao'):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(reverse(route)).status_code, 200)

    def test_reception_objects_remain_church_and_tenant_scoped(self):
        self.activate()
        before = PresencaVisitanteEvento.objects.count()
        for event, person in ((self.event_b, self.person_b), (self.foreign_event, self.foreign_person)):
            with self.subTest(event=event.pk):
                self.assertEqual(self.client.get(reverse('secretaria:ajax_get_presencas_evento'), {'evento': event.pk}).status_code, 404)
                self.assertEqual(self.client.post(reverse('secretaria:ajax_registrar_presenca_evento'), {'evento': event.pk, 'membro': person.pk}).status_code, 404)
        self.assertEqual(PresencaVisitanteEvento.objects.count(), before)

    def test_ministerial_secretaria_access_remains_subject_to_policy(self):
        self.add_admin()
        self.church_a.tipo_igreja = 'sede'
        self.church_a.save(update_fields=['tipo_igreja'])
        self.activate('admin-ministerio')
        session = self.client.session
        session['igreja_ativa_id'] = self.church_a.pk
        session.save()
        for route in ('secretaria:registrar_presenca_visitante_evento',
                      'secretaria:imprimir_lista_membros', 'secretaria:central_visitacao'):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(reverse(route)).status_code, 200)

    def test_secretaria_ministerial_preserves_authorized_shared_surfaces(self):
        self.user.groups.add(Group.objects.get_or_create(name=LIDERANCA_SECRETARIA)[0])
        self.activate('secretaria-ministerial')
        session = self.client.session
        session['igreja_ativa_id'] = self.church_a.pk
        session.save()
        for route in ('secretaria:registrar_presenca_visitante_evento', 'secretaria:imprimir_lista_membros', 'secretaria:central_visitacao'):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(reverse(route)).status_code, 200)

    def test_local_home_counts_logs_notices_and_birthdays_are_scoped(self):
        self.add_admin()
        self.activate()
        Membro.objects.filter(pk__in=[self.person_a.pk, self.person_b.pk, self.foreign_person.pk]).update(nascimento=timezone.localdate())
        for church, text in ((self.church_a, 'LOCAL LOG'), (self.church_b, 'OTHER LOG'), (self.foreign_church, 'FOREIGN LOG')):
            self.config(church)
            WhatsAppMensagemLog.objects.create(ministerio=church.ministerio, igreja=church, mensagem=text, telefone_destino='5511000000000')
        for church, title in ((self.church_a, 'LOCAL NOTICE'), (self.church_b, 'OTHER NOTICE')):
            notice = Aviso.objects.create(ministerio=self.ministry, titulo=title, conteudo=title, publicado=True)
            notice.igrejas_destino.add(church)
        response = self.client.get(reverse('comunicacao:home'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['total_logs_ultimos_30_dias'], 1)
        self.assertEqual(response.context['configuracoes_whatsapp'], 1)
        self.assertEqual(sum(response.context['tendencia_enviados']), 1)
        self.assertEqual(list(response.context['logs_whatsapp_recentes'].values_list('mensagem', flat=True)), ['LOCAL LOG'])
        self.assertEqual(list(response.context['avisos_recentes'].values_list('titulo', flat=True)), ['LOCAL NOTICE'])
        self.assertEqual([p['nome'] for p in response.context['proximos_aniversariantes']], [self.person_a.nome])
        self.assertIsNone(response.context['automacao_aniversarios'])
        self.assertFalse(AutomacaoAniversariantes.objects.exists())

    def test_denied_home_does_not_create_or_update_automation(self):
        automation = AutomacaoAniversariantes.objects.create(ministerio=self.ministry, email_ativo=False)
        before = list(AutomacaoAniversariantes.objects.values())
        self.activate('equipe-eventos')
        for method in (self.client.get, self.client.post):
            self.assertEqual(method(reverse('comunicacao:home')).status_code, 403)
        self.assertEqual(list(AutomacaoAniversariantes.objects.values()), before)
        automation.refresh_from_db()
        self.assertFalse(automation.email_ativo)

    def test_canonical_denial_wins_over_compatible_context(self):
        self.activate()
        Plano.objects.update(permite_modulo_comunicacao=False)
        self.assertEqual(self.client.get(reverse('comunicacao:home')).status_code, 403)
        self.assertFalse(AutomacaoAniversariantes.objects.exists())

    def test_local_context_cannot_create_or_edit_global_waha(self):
        self.add_admin()
        self.activate()
        url = reverse('comunicacao:configurar_whatsapp_global')
        for method in (self.client.get, self.client.post):
            self.assertEqual(method(url).status_code, 403)
        self.assertFalse(WhatsAppConfiguracaoGlobal.objects.exists())
        config = WhatsAppConfiguracaoGlobal.objects.create(ministerio=self.ministry, ativo=False)
        before = list(WhatsAppConfiguracaoGlobal.objects.values())
        self.assertEqual(self.client.post(url, {'ativo': 'on'}).status_code, 403)
        self.assertEqual(list(WhatsAppConfiguracaoGlobal.objects.values()), before)

    def test_ministerial_waha_requires_canonical_admin_and_preserves_authorized_get(self):
        self.add_admin()
        self.activate('admin-ministerio')
        self.assertEqual(self.client.get(reverse('comunicacao:configurar_whatsapp_global')).status_code, 200)
        self.assertEqual(WhatsAppConfiguracaoGlobal.objects.filter(ministerio=self.ministry).count(), 1)
        self.assertFalse(WhatsAppConfiguracaoGlobal.objects.filter(ministerio=self.foreign_ministry).exists())

    def test_ministerial_home_keeps_ministry_scope_and_authorized_idempotent_get(self):
        self.add_admin()
        self.activate('admin-ministerio')
        for church in (self.church_a, self.church_b, self.foreign_church):
            WhatsAppMensagemLog.objects.create(ministerio=church.ministerio, igreja=church, telefone_destino='5511000000000', mensagem=church.nome_igreja)
        for _ in range(2):
            response = self.client.get(reverse('comunicacao:home'))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.context['total_logs_ultimos_30_dias'], 2)
            self.assertEqual(AutomacaoAniversariantes.objects.filter(ministerio=self.ministry).count(), 1)
        self.assertFalse(AutomacaoAniversariantes.objects.filter(ministerio=self.foreign_ministry).exists())

    def test_local_context_cannot_edit_ministerial_automation(self):
        self.add_admin()
        self.activate()
        for method in (self.client.get, self.client.post):
            self.assertEqual(method(reverse('comunicacao:configurar_automacao_aniversariantes')).status_code, 403)
        self.assertFalse(AutomacaoAniversariantes.objects.exists())

    def test_local_logs_page_intersects_context_even_with_admin_accumulated(self):
        self.add_admin()
        self.activate()
        for church in (self.church_a, self.church_b, self.foreign_church):
            WhatsAppMensagemLog.objects.create(ministerio=church.ministerio, igreja=church, telefone_destino='5511000000000', mensagem=church.nome_igreja)
        response = self.client.get(reverse('comunicacao:logs_whatsapp'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual([log.igreja_id for log in response.context['logs']], [self.church_a.pk])

    def test_qr_rejects_other_church_and_ministry_before_service_call(self):
        self.add_admin()
        self.activate()
        for church in (self.church_b, self.foreign_church):
            config = self.config(church)
            with self.subTest(church=church.pk), patch('comunicacao.views.whatsapp.get_waha_session_status') as status, patch('comunicacao.views.whatsapp.get_waha_qr_code') as qr:
                self.assertEqual(self.client.get(reverse('comunicacao:qr_code_whatsapp', args=[config.pk])).status_code, 404)
                status.assert_not_called()
                qr.assert_not_called()

    def test_qr_authorized_church_preserves_json(self):
        self.activate()
        config = self.config(self.church_a)
        with patch('comunicacao.views.whatsapp.get_waha_session_status', return_value='SCAN_QR_CODE'), patch('comunicacao.views.whatsapp.get_waha_qr_code', return_value='audit-qr'):
            response = self.client.get(reverse('comunicacao:qr_code_whatsapp', args=[config.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'status': 'SCAN_QR_CODE', 'qr': 'audit-qr'})

    def test_ministerial_qr_rejects_inconsistent_historical_tenant(self):
        self.add_admin()
        self.activate('admin-ministerio')
        config = self.config(self.foreign_church)
        WhatsAppConfiguracao.objects.filter(pk=config.pk).update(ministerio=self.ministry)
        with patch('comunicacao.views.whatsapp.get_waha_session_status') as status:
            self.assertEqual(self.client.get(reverse('comunicacao:qr_code_whatsapp', args=[config.pk])).status_code, 404)
            status.assert_not_called()

    def test_json_and_download_missing_context_never_redirect_to_selector(self):
        self.add_admin()
        for route in ('comunicacao:preview_email_destinatarios', 'comunicacao:preview_whatsapp_destinatarios',
                      'comunicacao:visualizar_template_email_massa', 'comunicacao:visualizar_template_email_aniversario',
                      'comunicacao:visualizar_template_password_reset', 'comunicacao:test_waha_health',
                      'configuracao:exportar_relatorio_permissions', 'secretaria:imprimir_lista_membros'):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assertEqual(response.status_code, 403)
                self.assertNotIn('Location', response)
        response = self.client.get(reverse('comunicacao:qr_code_whatsapp', args=[999999]))
        self.assertEqual(response.status_code, 403)

    def test_manipulated_context_is_not_an_authorization_source(self):
        self.add_admin()
        session = self.client.session
        session['contexto_atuacao'] = f'pastor-local:igreja:{self.foreign_church.pk}'
        session['igreja_ativa_id'] = self.church_a.pk
        session.save()
        for route in ('secretaria:registrar_presenca_visitante_evento', 'secretaria:central_visitacao',
                      'comunicacao:home', 'comunicacao:configurar_whatsapp_global'):
            with self.subTest(route=route):
                self.assertEqual(self.client.post(reverse(route)).status_code, 403)
        self.assertFalse(AutomacaoAniversariantes.objects.exists())
        self.assertFalse(WhatsAppConfiguracaoGlobal.objects.exists())

    def test_json_and_download_incompatible_context_never_redirect(self):
        self.add_admin()
        self.activate('equipe-eventos')
        for route in ('comunicacao:preview_email_destinatarios', 'comunicacao:preview_whatsapp_destinatarios',
                      'configuracao:exportar_relatorio_permissions', 'secretaria:imprimir_lista_membros'):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assertEqual(response.status_code, 403)
                self.assertNotIn('Location', response)
        with patch('comunicacao.views.whatsapp.get_waha_session_status') as status:
            response = self.client.get(reverse('comunicacao:qr_code_whatsapp', args=[999999]))
            self.assertEqual(response.status_code, 403)
            self.assertNotIn('Location', response)
            status.assert_not_called()

    def test_lgpd_direct_identity_wins_over_foreign_email_even_with_forged_context(self):
        self.user.email = 'audit-person@example.invalid'
        self.user.save(update_fields=['email'])
        self.foreign_person.email = self.user.email
        self.foreign_person.save(update_fields=['email'])
        session = self.client.session
        session['contexto_atuacao'] = f'admin-ministerio:ministerio:{self.foreign_ministry.pk}'
        session.save()
        response = self.client.get(reverse('contas:exportar_dados_json'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['membro']['nome_completo'], self.person_a.nome)
        self.assertNotContains(response, self.foreign_person.nome)

    def unlink_and_set_email(self):
        associar_pessoa_usuario_coerente(Membro.objects.get(pk=self.person_a.pk), None, operador=operador_tecnico_pessoa_usuario_para_teste(using=(Membro.objects.get(pk=self.person_a.pk))._state.db))
        Membro.objects.filter(pk=self.person_a.pk).update(email='')
        self.user.email = 'audit-fallback@example.invalid'
        self.user.save(update_fields=['email'])

    def test_lgpd_foreign_only_email_does_not_resolve(self):
        self.unlink_and_set_email()
        Membro.objects.filter(pk=self.foreign_person.pk).update(email=self.user.email)
        response = self.client.get(reverse('contas:exportar_dados_json'))
        self.assertIsNone(response.json()['membro'])
        self.assertIsNone(_resolver_pessoa_lgpd(self.user))

    def test_lgpd_unique_unlinked_tenant_email_is_preserved(self):
        self.unlink_and_set_email()
        Membro.objects.filter(pk=self.person_b.pk).update(email=self.user.email)
        self.assertEqual(self.client.get(reverse('contas:exportar_dados_json')).json()['membro']['nome_completo'], self.person_b.nome)

    def test_lgpd_ambiguous_or_other_user_email_does_not_resolve(self):
        self.unlink_and_set_email()
        Membro.objects.filter(pk__in=[self.person_a.pk, self.person_b.pk]).update(email=self.user.email)
        self.assertIsNone(self.client.get(reverse('contas:exportar_dados_json')).json()['membro'])
        Membro.objects.filter(pk=self.person_a.pk).update(email='')
        other = get_user_model().objects.create_user(username='audit-other-person')
        associar_pessoa_usuario_coerente(Membro.objects.get(pk=self.person_b.pk), other, operador=operador_tecnico_pessoa_usuario_para_teste(using=(Membro.objects.get(pk=self.person_b.pk))._state.db))
        self.assertIsNone(self.client.get(reverse('contas:exportar_dados_json')).json()['membro'])

    def test_lgpd_foreign_direct_link_blocks_same_tenant_email_fallback(self):
        self.unlink_and_set_email()
        associar_pessoa_usuario_coerente(Membro.objects.get(pk=self.foreign_person.pk), self.user, operador=operador_tecnico_pessoa_usuario_para_teste(using=(Membro.objects.get(pk=self.foreign_person.pk))._state.db))
        Membro.objects.filter(pk=self.person_b.pk).update(email=self.user.email)
        self.assertIsNone(self.client.get(reverse('contas:exportar_dados_json')).json()['membro'])

    def test_pdf_uses_the_same_safe_person_resolution(self):
        self.unlink_and_set_email()
        Membro.objects.filter(pk=self.foreign_person.pk).update(email=self.user.email)
        # Sem compressão, verificamos o conteúdo exportado sem parser extra.
        with patch('reportlab.rl_config.pageCompression', 0):
            response = self.client.get(reverse('contas:exportar_dados_pdf'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertNotIn(self.foreign_person.nome.encode(), response.content)
        Membro.objects.filter(pk=self.person_b.pk).update(email=self.user.email)
        with patch('reportlab.rl_config.pageCompression', 0):
            response = self.client.get(reverse('contas:exportar_dados_pdf'))
        self.assertIn(self.person_b.nome.encode(), response.content)
        self.assertNotIn(self.foreign_person.nome.encode(), response.content)
