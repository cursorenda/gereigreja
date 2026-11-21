"""Regressões dos blockers D1–D5, sem ampliar o catálogo de atuações."""
from tests.support.pessoa_usuario import (associar_pessoa_usuario_coerente, operador_tecnico_pessoa_usuario_para_teste)

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from configuracao.models import AssinaturaMinisterio, Igreja, Ministerio, PerfilUsuario, Plano
from contas.constants import ADMIN_MINISTERIO, MEMBRO_COMUM, PASTOR_LOCAL
from eventos.forms import EventoForm
from eventos.models import Evento, ParticipacaoEvento
from notificacoes.models import NotificacaoEnviada
from secretaria.models import Membro, PresencaVisitanteEvento, StatusPessoa, TipoPessoa


class TransversalSecurityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.owner = User.objects.create_user(username='security-owner')
        cls.user = User.objects.create_user(username='security-operator')
        cls.foreign_user = User.objects.create_user(username='security-foreign')
        cls.ministerio = Ministerio.objects.create(
            nome_fantasia='Security Ministry', administrador_principal=cls.owner, ativo=True,
        )
        cls.foreign_ministerio = Ministerio.objects.create(
            nome_fantasia='Foreign Ministry', administrador_principal=cls.foreign_user, ativo=True,
        )
        cls.church = Igreja.objects.create(
            ministerio=cls.ministerio, nome_igreja='Local Church', tipo_igreja='sede',
        )
        cls.other_church = Igreja.objects.create(
            ministerio=cls.ministerio, nome_igreja='Other Church', tipo_igreja='sede',
        )
        cls.foreign_church = Igreja.objects.create(
            ministerio=cls.foreign_ministerio, nome_igreja='Foreign Church', tipo_igreja='sede',
        )
        cls.perfil = PerfilUsuario.objects.create(user=cls.user, ministerio=cls.ministerio)
        cls.perfil.igrejas_permitidas.add(cls.church)
        PerfilUsuario.objects.create(user=cls.foreign_user, ministerio=cls.foreign_ministerio)
        for role in (ADMIN_MINISTERIO, PASTOR_LOCAL, MEMBRO_COMUM):
            cls.user.groups.add(Group.objects.get_or_create(name=role)[0])
        plano, _ = Plano.objects.get_or_create(
            nome='pioneiro', defaults={
                'codigo_plano': 'pioneiro', 'ativo': True,
                'permite_modulo_eventos': True, 'permite_modulo_secretaria': True,
            },
        )
        AssinaturaMinisterio.objects.update_or_create(
            ministerio=cls.ministerio,
            defaults={
                'plano': plano, 'status': 'ativa', 'data_inicio': timezone.now(),
                'data_fim': timezone.now() + timezone.timedelta(days=30),
            },
        )
        tipo, _ = TipoPessoa.objects.get_or_create(nome='Visitante')
        status, _ = StatusPessoa.objects.get_or_create(nome='Ativo')
        cls.person = Membro.objects.create(
            igreja=cls.church, nome='LOCAL PERSON', tipo_pessoa=tipo, status_pessoa=status,
        )
        cls.foreign_person = Membro.objects.create(
            igreja=cls.foreign_church, nome='FOREIGN PERSON', tipo_pessoa=tipo, status_pessoa=status,
        )
        cls.event = Evento.objects.create(
            igreja=cls.church, titulo='Local Event', data_inicio=timezone.now(),
        )
        cls.foreign_event = Evento.objects.create(
            igreja=cls.foreign_church, titulo='Foreign Event', data_inicio=timezone.now(),
        )
        from tests.support.pastoral import pastor_explicito_para_teste
        pastor_explicito_para_teste(cls.user, pessoa=cls.person)

    def setUp(self):
        self.client.force_login(self.user)
        self.activate(f'pastor-local:igreja:{self.church.pk}', self.church)

    def activate(self, key, church=None):
        session = self.client.session
        session['contexto_atuacao'] = key
        if church is None:
            session.pop('igreja_ativa_id', None)
        else:
            session['igreja_ativa_id'] = church.pk
        session.save()

    def test_event_cross_tenant_mutations_are_denied_without_writes(self):
        before = ParticipacaoEvento.objects.count()
        for route in ('editar_evento', 'excluir_evento', 'marcar_presenca'):
            with self.subTest(route=route):
                response = self.client.post(reverse(f'eventos:{route}', args=[self.foreign_event.pk]))
                self.assertEqual(response.status_code, 404)
                self.assertTrue(Evento.objects.filter(pk=self.foreign_event.pk).exists())
                self.assertEqual(ParticipacaoEvento.objects.count(), before)

    def test_event_same_tenant_other_church_is_denied_under_local_context(self):
        evento = Evento.objects.create(
            igreja=self.other_church, titulo='Other Event', data_inicio=timezone.now(),
        )
        response = self.client.post(reverse('eventos:excluir_evento', args=[evento.pk]))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(Evento.objects.filter(pk=evento.pk).exists())

    def test_event_authorized_local_flow_is_preserved(self):
        for route in ('editar_evento', 'marcar_presenca', 'detalhe_evento'):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(reverse(f'eventos:{route}', args=[self.event.pk])).status_code, 200)
        response = self.client.post(reverse('eventos:excluir_evento', args=[self.event.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Evento.objects.filter(pk=self.event.pk).exists())

    def test_event_detail_and_export_are_scoped_before_lookup(self):
        for route in ('detalhe_evento', 'exportar_participantes_excel'):
            self.assertEqual(self.client.get(reverse(f'eventos:{route}', args=[self.foreign_event.pk])).status_code, 404)

    def test_guest_autocomplete_has_no_global_fallback(self):
        self.activate(f'admin-ministerio:ministerio:{self.ministerio.pk}')
        response = self.client.get(reverse('eventos:autocomplete_convidados'))
        self.assertEqual(response.status_code, 200)
        self.assertIn(str(self.person.pk), response.json()['ids'])
        self.assertNotIn(str(self.foreign_person.pk), response.json()['ids'])

    def test_guest_autocomplete_rejects_forged_church(self):
        response = self.client.get(reverse('eventos:autocomplete_convidados'), {'igreja': self.foreign_church.pk})
        self.assertEqual(response.status_code, 403)
        response = self.client.get(reverse('eventos:autocomplete_convidados'), {'igreja': self.church.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['ids'], [str(self.person.pk)])

    def test_guest_autocomplete_empty_scope_is_empty(self):
        self.activate(f'admin-ministerio:ministerio:{self.ministerio.pk}')
        with patch('core.utils.get_igrejas_selecionaveis', return_value=Igreja.objects.none()):
            response = self.client.get(reverse('eventos:autocomplete_convidados'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['ids'], [])

    def test_event_form_rejects_foreign_church_and_guests(self):
        request = RequestFactory().get('/')
        request.user = self.user
        request.igreja_ativa = self.church
        form = EventoForm(request=request)
        self.assertFalse(form.fields['igreja'].queryset.filter(pk=self.foreign_church.pk).exists())
        with self.assertRaises(ValidationError):
            form.fields['convidados'].clean([self.foreign_person.pk])

    def test_reception_policy_denial_is_not_a_selector_redirect(self):
        self.user.groups.clear()
        self.user.groups.add(Group.objects.get(name=MEMBRO_COMUM))
        self.activate(f'membro:ministerio:{self.ministerio.pk}', self.church)
        for url in (
            reverse('secretaria:buscar_visitantes'),
            reverse('secretaria:criar_visitante_parcial'),
            reverse('secretaria:ajax_get_presencas_evento'),
        ):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 403)
            self.assertNotIn('Location', response)

    def test_member_context_with_accumulated_admin_cannot_use_reception(self):
        self.activate(f'membro:ministerio:{self.ministerio.pk}', self.church)
        response = self.client.post(reverse('secretaria:ajax_registrar_presenca_evento'), {
            'evento': self.event.pk, 'membro': self.person.pk,
        })
        self.assertEqual(response.status_code, 403)
        self.assertFalse(PresencaVisitanteEvento.objects.exists())

    def test_reception_cross_tenant_write_and_alias_are_denied(self):
        for url in (
            reverse('secretaria:ajax_registrar_presenca_evento'),
            '/sistema/visitantes/ajax-registrar-presenca-evento/',
        ):
            response = self.client.post(url, {'evento': self.foreign_event.pk, 'membro': self.foreign_person.pk})
            self.assertEqual(response.status_code, 404)
        self.assertFalse(PresencaVisitanteEvento.objects.exists())
        self.assertFalse(ParticipacaoEvento.objects.exists())

    def test_reception_rejects_foreign_person_for_local_event(self):
        response = self.client.post(reverse('secretaria:ajax_registrar_presenca_evento'), {
            'evento': self.event.pk, 'membro': self.foreign_person.pk,
        })
        self.assertEqual(response.status_code, 404)
        self.assertFalse(PresencaVisitanteEvento.objects.exists())

    def test_reception_foreign_event_read_is_denied(self):
        response = self.client.get(reverse('secretaria:ajax_get_presencas_evento'), {'evento': self.foreign_event.pk})
        self.assertEqual(response.status_code, 404)

    def test_reception_local_flow_and_corrupt_presence_filter(self):
        response = self.client.post(reverse('secretaria:ajax_registrar_presenca_evento'), {
            'evento': self.event.pk, 'membro': self.person.pk,
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(PresencaVisitanteEvento.objects.filter(evento=self.event, membro=self.person).exists())
        PresencaVisitanteEvento.objects.create(evento=self.event, membro=self.foreign_person)
        response = self.client.get(reverse('secretaria:ajax_get_presencas_evento'), {'evento': self.event.pk})
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'FOREIGN PERSON')

    def test_partial_creation_cannot_auto_register_foreign_event(self):
        before = Membro.objects.count()
        for url in (reverse('secretaria:criar_visitante_parcial'), '/sistema/visitantes/criar-parcial/'):
            response = self.client.post(url, {
                'nome': 'Do not create', 'auto_submit_presenca': '1', 'evento': self.foreign_event.pk,
            })
            self.assertEqual(response.status_code, 404)
        self.assertEqual(Membro.objects.count(), before)

    def test_reception_search_has_no_debug_global_fallback(self):
        response = self.client.get(reverse('secretaria:buscar_visitantes'), {
            'q': 'FOREIGN', 'force_global': '1', 'recepcao': '1',
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

    def test_partial_creation_rejects_church_outside_effective_scope(self):
        before = Membro.objects.count()
        for igreja in (self.foreign_church, self.other_church):
            response = self.client.post(reverse('secretaria:criar_visitante_parcial'), {
                'nome': 'Do not create', 'igreja': igreja.pk,
            })
            self.assertEqual(response.status_code, 404)
        self.assertEqual(Membro.objects.count(), before)

    def test_policy_denial_overrides_saved_context(self):
        with patch('contas.contexto_atuacao_enforcement.user_can_access_page', return_value=False):
            response = self.client.get(reverse('eventos:autocomplete_convidados'))
        self.assertEqual(response.status_code, 403)

    def test_permission_compare_and_profile_reject_foreign_identity(self):
        self.activate(f'admin-ministerio:ministerio:{self.ministerio.pk}')
        group = Group.objects.get(name=ADMIN_MINISTERIO)
        urls = (
            reverse('configuracao:comparar_usuario_grupo', args=[self.foreign_user.pk, group.pk]),
            reverse('configuracao:perfil_usuario', args=[self.foreign_user.pk]),
        )
        for url in urls:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 404)
            self.assertNotContains(response, self.foreign_user.username, status_code=404)

    def test_permission_compare_and_profile_allow_local_identity(self):
        self.activate(f'admin-ministerio:ministerio:{self.ministerio.pk}')
        group = Group.objects.get(name=ADMIN_MINISTERIO)
        self.assertEqual(self.client.get(reverse(
            'configuracao:comparar_usuario_grupo', args=[self.user.pk, group.pk],
        )).status_code, 200)
        self.assertEqual(self.client.get(reverse('configuracao:perfil_usuario', args=[self.user.pk])).status_code, 200)

    def test_conflicting_person_and_profile_tenants_fail_closed(self):
        self.activate(f'admin-ministerio:ministerio:{self.ministerio.pk}')
        target = get_user_model().objects.create_user(username='security-conflicting')
        PerfilUsuario.objects.create(user=target, ministerio=self.ministerio)
        pessoa = Membro.objects.get(pk=self.foreign_person.pk)
        associar_pessoa_usuario_coerente(pessoa, target, operador=operador_tecnico_pessoa_usuario_para_teste(using=(pessoa)._state.db))
        group = Group.objects.get(name=ADMIN_MINISTERIO)
        for url in (
            reverse('configuracao:perfil_usuario', args=[target.pk]),
            reverse('configuracao:comparar_usuario_grupo', args=[target.pk, group.pk]),
        ):
            self.assertEqual(self.client.get(url).status_code, 404)
        NotificacaoEnviada.objects.create(
            usuario=target, tipo='outro', titulo='CONFLICTING NOTICE',
            mensagem='hidden', destinatario='conflicting@example.test',
        )
        response = self.client.get(reverse('notificacoes_enviadas'))
        self.assertEqual(list(response.context['notificacoes']), [])

    def test_sent_notifications_filter_tenant_before_limit(self):
        local = NotificacaoEnviada.objects.create(
            usuario=self.user, tipo='outro', titulo='LOCAL NOTICE', mensagem='local', destinatario='local@example.test',
        )
        NotificacaoEnviada.objects.bulk_create([
            NotificacaoEnviada(usuario=self.foreign_user, tipo='outro', titulo='FOREIGN NOTICE',
                               mensagem='FOREIGN SECRET', destinatario='foreign@example.test')
            for _ in range(205)
        ])
        NotificacaoEnviada.objects.create(
            tipo='outro', titulo='UNATTRIBUTABLE', mensagem='hidden', destinatario='local@example.test',
        )
        response = self.client.get(reverse('notificacoes_enviadas'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['notificacoes']), [local])
        self.assertNotContains(response, 'FOREIGN SECRET')
        self.assertNotContains(response, 'UNATTRIBUTABLE')

    def test_sent_notifications_limit_is_200_with_safe_tenant(self):
        records = NotificacaoEnviada.objects.bulk_create([
            NotificacaoEnviada(usuario=self.user, tipo='outro', titulo=str(i), mensagem='local', destinatario='local@example.test')
            for i in range(205)
        ])
        response = self.client.get(reverse('notificacoes_enviadas'))
        self.assertEqual(set(n.pk for n in response.context['notificacoes']), set(n.pk for n in records[-200:]))

    def test_superuser_retains_technical_notification_visibility(self):
        technical = get_user_model().objects.create_superuser(username='security-technical')
        notice = NotificacaoEnviada.objects.create(
            usuario=self.foreign_user, tipo='outro', titulo='Technical view', mensagem='foreign', destinatario='foreign@example.test',
        )
        self.client.force_login(technical)
        response = self.client.get(reverse('notificacoes_enviadas'))
        self.assertEqual(list(response.context['notificacoes']), [notice])
