"""B5B2: atuação local de Eventos sem concessão de autorização canônica."""
from tests.support.pessoa_usuario import (criar_pessoa_com_usuario_coerente, operador_tecnico_pessoa_usuario_para_teste)

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from configuracao.models import AssinaturaMinisterio, Igreja, Ministerio, PerfilUsuario, Plano
from contas.constants import ADMIN_MINISTERIO, EQUIPE_EVENTOS, MEMBRO_COMUM
from contas.contexto_atuacao import resolver_contextos_atuacao
from contas.contexto_atuacao_sessao import obter_contexto_atuacao_ativo
from contas.page_permissions import user_can_access_page
from eventos.models import Evento, EventoSessao, ParticipacaoEvento
from secretaria.models import Membro, StatusPessoa, TipoPessoa


class ContextoEventosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.owner = User.objects.create_user(username='event-context-owner')
        foreign_owner = User.objects.create_user(username='event-foreign-owner')
        cls.user = User.objects.create_user(username='event-context-user')
        cls.empty = User.objects.create_user(username='event-no-binding')
        cls.member = User.objects.create_user(username='event-no-role')
        cls.ministry = Ministerio.objects.create(nome_fantasia='Event Context Ministry', administrador_principal=cls.owner, ativo=True)
        cls.foreign_ministry = Ministerio.objects.create(nome_fantasia='Foreign Events', administrador_principal=foreign_owner, ativo=True)
        cls.church_a = Igreja.objects.create(nome_igreja='Event Church A', ministerio=cls.ministry)
        cls.church_b = Igreja.objects.create(nome_igreja='Event Church B', ministerio=cls.ministry)
        cls.foreign_church = Igreja.objects.create(nome_igreja='Foreign Event Church', ministerio=cls.foreign_ministry)
        plan = Plano.objects.create(nome='pioneiro', preco_mensal=50, limite_membros=100, limite_igrejas=10)
        AssinaturaMinisterio.objects.create(
            ministerio=cls.ministry, plano=plan, status='ativa',
            data_inicio=timezone.now() - timedelta(days=2), data_fim=timezone.now() + timedelta(days=30),
        )
        cls.team_group = Group.objects.get_or_create(name=EQUIPE_EVENTOS)[0]
        for user, churches, role in (
            (cls.user, (cls.church_a,), EQUIPE_EVENTOS),
            (cls.empty, (), EQUIPE_EVENTOS),
            (cls.member, (cls.church_a,), MEMBRO_COMUM),
        ):
            profile = PerfilUsuario.objects.create(user=user, ministerio=cls.ministry)
            profile.igrejas_permitidas.set(churches)
            user.groups.add(Group.objects.get_or_create(name=role)[0])
        kind = TipoPessoa.objects.get_or_create(nome='Membro')[0]
        status = StatusPessoa.objects.get_or_create(nome='Ativo')[0]
        cls.person_a = criar_pessoa_com_usuario_coerente(nome='Event Person A', igreja=cls.church_a, usuario=cls.user, tipo_pessoa=kind, status_pessoa=status, modelo=Membro, operador=operador_tecnico_pessoa_usuario_para_teste(using=(cls.church_a)._state.db))
        cls.person_b = Membro.objects.create(nome='Event Person B', igreja=cls.church_b, tipo_pessoa=kind, status_pessoa=status)
        cls.foreign_person = Membro.objects.create(nome='Foreign Event Person', igreja=cls.foreign_church, tipo_pessoa=kind, status_pessoa=status)
        cls.event_a = Evento.objects.create(igreja=cls.church_a, titulo='Only Event A', tipo='festa', local='Hall A', data_inicio=timezone.now())
        cls.event_b = Evento.objects.create(igreja=cls.church_b, titulo='Only Event B', tipo='festa', data_inicio=timezone.now())
        cls.foreign_event = Evento.objects.create(igreja=cls.foreign_church, titulo='Foreign Event', tipo='festa', data_inicio=timezone.now())
        cls.event_a.tipos_participantes.add(kind)
        cls.event_a.status_participantes.add(status)

    def setUp(self):
        self.client.force_login(self.user)

    def keys(self, user=None):
        return [ctx.chave for ctx in resolver_contextos_atuacao(user or self.user) if ctx.tipo == 'equipe-eventos']

    def select(self, church=None):
        church = church or self.church_a
        response = self.client.post(reverse('contas:contexto_atuacao'), {'chave': f'equipe-eventos:igreja:{church.pk}'})
        self.assertRedirects(response, reverse('eventos:lista_eventos'), fetch_redirect_response=False)
        self.assertEqual(self.client.session['igreja_ativa_id'], church.pk)
        self.assertEqual(self.client.session['contexto_atuacao'], f'equipe-eventos:igreja:{church.pk}')

    def request(self):
        request = RequestFactory().get('/')
        request.user = get_user_model().objects.get(pk=self.user.pk)
        request.session = {'igreja_ativa_id': self.church_a.pk, 'contexto_atuacao': f'equipe-eventos:igreja:{self.church_a.pk}'}
        request.igreja_ativa = self.church_a
        return request

    def payload(self, church=None, title='Created Event'):
        return {
            'igreja': (church or self.church_a).pk, 'titulo': title, 'tipo': 'festa',
            'local': 'New Hall', 'status_operacional': 'planejamento',
            'data_inicio': timezone.localtime(timezone.now() + timedelta(days=1)).strftime('%Y-%m-%dT%H:%M'),
            'quantidade_dias': 1, 'hora_termino': '23:59', 'frequencia': 'nenhuma', 'intervalo': 1,
        }

    def test_real_role_profile_and_church_produce_one_context_without_event_dependency(self):
        self.assertEqual(self.keys(), [f'equipe-eventos:igreja:{self.church_a.pk}'])
        context, = resolver_contextos_atuacao(self.user)
        self.assertEqual(context.tipo, 'equipe-eventos')
        self.assertEqual(reverse(context.destino), reverse('eventos:lista_eventos'))
        self.assertEqual(self.keys(self.empty), [])
        self.assertEqual(self.keys(self.member), [])
        Evento.objects.filter(pk=self.event_a.pk).delete()
        self.assertEqual(self.keys(), [f'equipe-eventos:igreja:{self.church_a.pk}'])

    def test_two_explicit_churches_produce_distinct_deterministic_cards(self):
        self.user.perfil.igrejas_permitidas.add(self.church_b, self.foreign_church)
        expected = [f'equipe-eventos:igreja:{church.pk}' for church in (self.church_a, self.church_b)]
        self.assertEqual(self.keys(), expected)
        self.assertEqual(self.keys(), expected)
        self.assertEqual(len(resolver_contextos_atuacao(self.user)), 2)
        self.assertRedirects(self.client.get(reverse('eventos:lista_eventos')), reverse('contas:contexto_atuacao'), fetch_redirect_response=False)
        self.select(self.church_b)
        response = self.client.get(reverse('eventos:lista_eventos'))
        self.assertContains(response, self.event_b.titulo)
        self.assertNotContains(response, self.event_a.titulo)

    def test_similar_group_names_do_not_derive_team_context_even_with_admin_policy(self):
        admin = Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0]
        for name in ('Auxiliar de Eventos', 'Equipe de Cerimonial de Eventos', 'Coordenador de outro módulo'):
            with self.subTest(group=name):
                similar = Group.objects.get_or_create(name=name)[0]
                self.user.groups.set([admin, similar])
                self.assertTrue(user_can_access_page(get_user_model().objects.get(pk=self.user.pk), 'eventos'))
                self.assertEqual(self.keys(), [])

    def test_group_removal_revokes_and_revalidates_session(self):
        self.select()
        self.user.groups.remove(self.team_group)
        self.assertEqual(self.keys(), [])
        self.assertIsNone(obter_contexto_atuacao_ativo(self.request()))

    def test_church_removal_revokes_and_revalidates_session(self):
        self.select()
        self.user.perfil.igrejas_permitidas.clear()
        request = self.request()
        self.assertIsNone(obter_contexto_atuacao_ativo(request))
        self.assertNotIn('contexto_atuacao', request.session)

    def test_inactive_user_revokes_active_session(self):
        self.select()
        get_user_model().objects.filter(pk=self.user.pk).update(is_active=False)
        self.assertEqual(self.keys(), [])
        request = self.request()
        self.assertIsNone(obter_contexto_atuacao_ativo(request))
        self.assertNotIn('contexto_atuacao', request.session)

    def test_policy_revocation_invalidates_active_session(self):
        self.select()
        with patch('contas.contexto_atuacao.user_can_access_page', return_value=False):
            self.assertEqual(self.keys(), [])
            request = self.request()
            self.assertIsNone(obter_contexto_atuacao_ativo(request))
            self.assertNotIn('contexto_atuacao', request.session)

    def test_inactive_ministry_revokes_active_session(self):
        self.select()
        self.ministry.ativo = False
        self.ministry.save(update_fields=['ativo'])
        self.assertEqual(self.keys(), [])
        request = self.request()
        self.assertIsNone(obter_contexto_atuacao_ativo(request))
        self.assertNotIn('contexto_atuacao', request.session)

    def test_activation_syncs_church_and_switch_or_clear_invalidates(self):
        self.user.perfil.igrejas_permitidas.add(self.church_b)
        for target in (self.church_b.pk, 'todas'):
            self.select()
            self.client.post(reverse('configuracao:set_active_church'), {'igreja_id_selector': target})
            self.assertNotIn('contexto_atuacao', self.client.session)

    def test_exactly_one_total_context_autoactivates_at_login(self):
        self.assertEqual(len(resolver_contextos_atuacao(self.user)), 1)
        self.user.set_password('event-context-test')
        self.user.save(update_fields=['password'])
        self.client.logout()
        response = self.client.post(reverse('contas:login'), {'username': self.user.username, 'password': 'event-context-test'})
        self.assertRedirects(response, reverse('eventos:lista_eventos'), fetch_redirect_response=False)
        self.assertEqual(self.client.session['contexto_atuacao'], f'equipe-eventos:igreja:{self.church_a.pk}')
        self.assertEqual(self.client.session['igreja_ativa_id'], self.church_a.pk)

    def test_multiple_contexts_require_selection_and_posts_have_no_writes(self):
        self.user.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        self.assertEqual(len(resolver_contextos_atuacao(self.user)), 2)
        self.assertRedirects(self.client.get(reverse('eventos:lista_eventos')), reverse('contas:contexto_atuacao'), fetch_redirect_response=False)
        before = (Evento.objects.count(), EventoSessao.objects.count(), ParticipacaoEvento.objects.count())
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(self.client.post(reverse('eventos:criar_evento'), self.payload()).status_code, 403)
            self.assertEqual(self.client.post(reverse('eventos:marcar_presenca', args=[self.event_a.pk]), {}).status_code, 403)
        self.assertEqual(before, (Evento.objects.count(), EventoSessao.objects.count(), ParticipacaoEvento.objects.count()))
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT INTO "EVENTOS_', 'UPDATE "EVENTOS_', 'DELETE FROM "EVENTOS_')) for q in queries))

    def test_admin_accumulation_does_not_expand_event_church_or_ministerial_access(self):
        self.user.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        self.user.perfil.igrejas_permitidas.add(self.church_b)
        self.select()
        self.assertTrue(user_can_access_page(get_user_model().objects.get(pk=self.user.pk), 'centro_ministerial'))
        response = self.client.get(reverse('eventos:lista_eventos'))
        self.assertContains(response, self.event_a.titulo)
        self.assertNotContains(response, self.event_b.titulo)
        self.assertNotContains(response, self.foreign_event.titulo)
        self.assertEqual(self.client.get(reverse('configuracao:centro_ministerial')).status_code, 403)
        self.assertEqual(self.client.get(reverse('eventos:detalhe_evento', args=[self.event_b.pk])).status_code, 404)

    def test_admin_context_preserves_event_access_without_requiring_team_context_for_church(self):
        self.user.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        self.assertEqual(self.keys(), [f'equipe-eventos:igreja:{self.church_a.pk}'])
        self.select()
        self.assertEqual(self.client.get(reverse('eventos:detalhe_evento', args=[self.event_b.pk])).status_code, 404)
        admin_key = f'admin-ministerio:ministerio:{self.ministry.pk}'
        self.client.post(reverse('contas:contexto_atuacao'), {'chave': admin_key})
        self.assertEqual(self.client.session['contexto_atuacao'], admin_key)
        self.client.post(reverse('configuracao:set_active_church'), {'igreja_id_selector': self.church_b.pk})
        self.assertEqual(self.client.session['contexto_atuacao'], admin_key)
        self.assertEqual(self.client.session['igreja_ativa_id'], self.church_b.pk)
        response = self.client.get(reverse('eventos:lista_eventos'))
        self.assertContains(response, self.event_b.titulo)
        self.assertEqual(self.client.get(reverse('eventos:detalhe_evento', args=[self.event_b.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('eventos:editar_evento', args=[self.event_b.pk])).status_code, 200)
        self.assertEqual(self.keys(), [f'equipe-eventos:igreja:{self.church_a.pk}'])

    def test_direct_edit_delete_attendance_deny_incompatible_context_for_local_event(self):
        self.user.groups.add(Group.objects.get_or_create(name=MEMBRO_COMUM)[0])
        self.select()
        member_key = f'membro:ministerio:{self.ministry.pk}'
        self.client.post(reverse('contas:contexto_atuacao'), {'chave': member_key})
        self.assertEqual(self.client.session['contexto_atuacao'], member_key)
        before = ParticipacaoEvento.objects.count()
        for route in ('editar_evento', 'excluir_evento', 'marcar_presenca'):
            with self.subTest(route=route):
                url = reverse(f'eventos:{route}', args=[self.event_a.pk])
                self.assertEqual(self.client.get(url).status_code, 403)
                self.assertEqual(self.client.post(url, {}).status_code, 403)
        self.assertTrue(Evento.objects.filter(pk=self.event_a.pk).exists())
        self.assertEqual(ParticipacaoEvento.objects.count(), before)

    def test_cross_church_and_ministry_crud_presence_export_are_denied_without_mutation(self):
        self.user.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        self.select()
        before = ParticipacaoEvento.objects.count()
        for event in (self.event_b, self.foreign_event):
            for route in ('detalhe_evento', 'editar_evento', 'excluir_evento', 'marcar_presenca', 'exportar_participantes_excel'):
                with self.subTest(event=event.pk, route=route):
                    url = reverse(f'eventos:{route}', args=[event.pk])
                    self.assertEqual(self.client.get(url).status_code, 404)
                    if route in ('editar_evento', 'excluir_evento', 'marcar_presenca'):
                        self.assertEqual(self.client.post(url, {}).status_code, 404)
        self.assertEqual(ParticipacaoEvento.objects.count(), before)
        self.assertTrue(Evento.objects.filter(pk=self.event_b.pk).exists())
        self.assertTrue(Evento.objects.filter(pk=self.foreign_event.pk).exists())

    def test_local_crud_and_form_scope_preserve_authorized_flow(self):
        self.select()
        response = self.client.get(reverse('eventos:criar_evento'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.context['form'].fields['igreja'].queryset.values_list('pk', flat=True)), {self.church_a.pk})
        self.assertEqual(self.client.post(reverse('eventos:criar_evento'), self.payload()).status_code, 302)
        event = Evento.objects.get(titulo='Created Event')
        self.assertEqual(event.igreja_id, self.church_a.pk)
        self.assertEqual(self.client.get(reverse('eventos:detalhe_evento', args=[event.pk])).status_code, 200)
        self.assertEqual(self.client.post(reverse('eventos:editar_evento', args=[event.pk]), self.payload(title='Edited Event')).status_code, 302)
        event.refresh_from_db()
        self.assertEqual(event.titulo, 'Edited Event')
        self.assertEqual(self.client.post(reverse('eventos:excluir_evento', args=[event.pk])).status_code, 302)
        self.assertFalse(Evento.objects.filter(pk=event.pk).exists())

    def test_form_rejects_forged_church_with_admin_accumulated(self):
        self.user.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        self.select()
        for church in (self.church_b, self.foreign_church):
            response = self.client.post(reverse('eventos:criar_evento'), self.payload(church=church, title='Forbidden Event'))
            self.assertEqual(response.status_code, 200)
            self.assertIn('igreja', response.context['form'].errors)
            self.assertFalse(Evento.objects.filter(titulo='Forbidden Event').exists())

    def test_local_attendance_is_preserved(self):
        self.select()
        url = reverse('eventos:marcar_presenca', args=[self.event_a.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        participation = ParticipacaoEvento.objects.get(evento=self.event_a, membro=self.person_a)
        response = self.client.post(url, {'sessao': participation.sessao_id, 'presentes': [participation.pk]})
        self.assertEqual(response.status_code, 302)
        participation.refresh_from_db()
        self.assertEqual(participation.status, 'PRESENTE')

    def test_ajax_requires_context_without_selector_redirect(self):
        self.user.perfil.igrejas_permitidas.add(self.church_b)
        for route in ('autocomplete_convidados', 'autocomplete_responsaveis', 'contar_participantes_criterios', 'listar_participantes_criterios'):
            response = self.client.get(reverse(f'eventos:{route}'), {'igreja': self.church_a.pk})
            self.assertEqual(response.status_code, 403)
            self.assertFalse(response.has_header('Location'))

    def test_ajax_intersects_context_church_even_with_admin(self):
        self.user.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        self.select()
        response = self.client.get(reverse('eventos:autocomplete_convidados'), {'igreja': self.church_a.pk, 'filtro': 'todos'})
        self.assertEqual(response.status_code, 200)
        self.assertIn(str(self.person_a.pk), response.json()['ids'])
        self.assertNotIn(str(self.person_b.pk), response.json()['ids'])
        for church in (self.church_b, self.foreign_church):
            for route, status in (('autocomplete_convidados', 403), ('contar_participantes_criterios', 404), ('listar_participantes_criterios', 403)):
                response = self.client.get(reverse(f'eventos:{route}'), {'igreja': church.pk})
                self.assertEqual(response.status_code, status)
                self.assertFalse(response.has_header('Location'))
            responsible = self.client.get(reverse('eventos:autocomplete_responsaveis'), {'igreja': church.pk})
            self.assertEqual(responsible.status_code, 200)
            self.assertEqual(responsible.json()['responsaveis'], [])
            self.assertIn('error', responsible.json())
            self.assertFalse(responsible.has_header('Location'))

    def test_manipulated_context_never_grants_policy_or_church(self):
        self.client.force_login(self.member)
        session = self.client.session
        session.update({'contexto_atuacao': f'equipe-eventos:igreja:{self.church_a.pk}', 'igreja_ativa_id': self.church_a.pk})
        session.save()
        self.assertEqual(self.client.post(reverse('eventos:criar_evento'), self.payload()).status_code, 403)
        self.client.force_login(self.user)
        session = self.client.session
        session.update({'contexto_atuacao': f'equipe-eventos:igreja:{self.church_b.pk}', 'igreja_ativa_id': self.church_b.pk})
        session.save()
        self.assertEqual(self.client.post(reverse('eventos:criar_evento'), self.payload()).status_code, 403)
        self.assertNotIn('contexto_atuacao', self.client.session)

    def test_canonical_denial_overrides_valid_context(self):
        self.select()
        with patch('contas.page_permissions.usuario_pode_usar_modulo', return_value=False):
            self.assertEqual(self.client.post(reverse('eventos:criar_evento'), self.payload()).status_code, 403)
        self.assertFalse(Evento.objects.filter(titulo='Created Event').exists())

    def test_menu_and_direct_urls_use_backend_context_enforcement(self):
        self.user.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        self.select()
        response = self.client.get(reverse('eventos:lista_eventos'))
        self.assertContains(response, reverse('eventos:lista_eventos'))
        self.assertNotContains(response, 'href="' + reverse('configuracao:centro_ministerial') + '"')
        self.assertEqual(self.client.get(reverse('configuracao:centro_ministerial')).status_code, 403)
        session = self.client.session
        session['contexto_atuacao'] = f'admin-ministerio:ministerio:{self.ministry.pk}'
        session.save()
        # A atuação Admin existente conserva sua compatibilidade prévia com Eventos.
        self.assertEqual(self.client.get(reverse('eventos:lista_eventos')).status_code, 200)

    def test_superuser_keeps_existing_technical_access(self):
        get_user_model().objects.filter(pk=self.user.pk).update(is_superuser=True)
        self.assertEqual(resolver_contextos_atuacao(get_user_model().objects.get(pk=self.user.pk)), ())
        self.assertEqual(self.client.get(reverse('eventos:detalhe_evento', args=[self.foreign_event.pk])).status_code, 200)
