"""5D1: regressões dos seis probes de equipes, identidade pessoal e avisos."""
from tests.support.pessoa_usuario import (associar_pessoa_usuario_coerente, operador_tecnico_pessoa_usuario_para_teste)

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from comunicacao.models import Aviso
from configuracao.models import Departamento, DepartamentoVinculo, Igreja, PerfilUsuario, Plano
from contas.constants import ADMIN_MINISTERIO, MEMBRO_COMUM, PASTOR_LOCAL, SECRETARIO_LOCAL
from secretaria.models import Pessoa
from notificacoes.models import Notificacao
from tests import test_contexto_transversal_closure as fixtures


class FinalContextEnforcementTests(TestCase):
    setUpTestData = classmethod(fixtures.ContextoTransversalClosureTests.setUpTestData.__func__)

    def setUp(self):
        self.client.force_login(self.user)
        self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('Network disabled in regression')))

    def activate(self, kind='pastor-local'):
        ministerial = kind in ('admin-ministerio', 'secretaria-ministerial', 'membro')
        scope = self.ministry if ministerial else self.church_a
        key = f'{kind}:{"ministerio" if ministerial else "igreja"}:{scope.pk}'
        response = self.client.post(reverse('contas:contexto_atuacao'), {'chave': key})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.session['contexto_atuacao'], key)

    def team_payload(self, church, person):
        department = Departamento.objects.get(igreja=church, codigo_interno='MISSOES')
        return {
            'action': 'adicionar_vinculo_departamento', 'igreja_id': church.pk,
            'departamento_id': department.pk, 'membro': person.pk, 'cargo': '',
            'data_inicio': timezone.localdate().isoformat(),
        }

    def test_probe_team_events_context_cannot_create_binding(self):
        self.activate('equipe-eventos')
        before = DepartamentoVinculo.objects.count()
        response = self.client.post(reverse('configuracao:gestao_departamentos'), self.team_payload(self.church_a, self.person_a))
        self.assertEqual(DepartamentoVinculo.objects.count(), before)
        self.assertEqual(response.status_code, 403)

    def test_probe_team_local_a_cannot_create_binding_b(self):
        self.user.perfil.igrejas_permitidas.add(self.church_b)
        self.activate()
        before = list(DepartamentoVinculo.objects.values())
        response = self.client.post(reverse('configuracao:gestao_departamentos'), self.team_payload(self.church_b, self.person_b))
        self.assertEqual(list(DepartamentoVinculo.objects.values()), before)
        self.assertIn(response.status_code, (403, 404))
        self.assertEqual(self.client.session['igreja_ativa_id'], self.church_a.pk)

    def foreign_identity(self, kind):
        associar_pessoa_usuario_coerente(Pessoa.objects.get(pk=self.person_a.pk), None, operador=operador_tecnico_pessoa_usuario_para_teste(using=(Pessoa.objects.get(pk=self.person_a.pk))._state.db))
        Pessoa.objects.filter(pk=self.person_a.pk).update(email='')
        self.user.first_name = 'FOREIGN CHANGE ATTEMPT'
        self.user.email = 'identity-cross-ministry@example.invalid'
        self.user.save(update_fields=['first_name', 'email'])
        Pessoa.objects.filter(pk=self.foreign_person.pk).update(email=self.user.email)
        self.user.groups.add(Group.objects.get_or_create(name=MEMBRO_COMUM)[0])
        if kind == 'pastor-local':
            # A geração foi explicitamente desvinculada: não é um login legado
            # sem histórico e não pode recuperar atuação pastoral por Group.
            key = f'pastor-local:igreja:{self.church_a.pk}'
            response = self.client.post(reverse('contas:contexto_atuacao'), {'chave': key})
            self.assertEqual(response.status_code, 302)
            self.assertNotEqual(self.client.session.get('contexto_atuacao'), key)
        else:
            self.activate(kind)
        before = Pessoa.objects.filter(pk=self.foreign_person.pk).values().get()
        response = self.client.get(reverse('contas:editar_meu_perfil'))
        sync = self.client.post(reverse('contas:sincronizar_dados_membro'))
        self.assertEqual(Pessoa.objects.filter(pk=self.foreign_person.pk).values().get(), before)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context['membro'])
        self.assertIn(sync.status_code, (302, 403))

    def test_probe_member_cannot_resolve_or_change_foreign_person(self):
        self.foreign_identity('membro')

    def test_probe_pastor_cannot_resolve_or_change_foreign_person(self):
        self.foreign_identity('pastor-local')

    def notice_payload(self, targets, title='Scoped notice'):
        return {'ministerio': self.ministry.pk, 'titulo': title, 'conteudo': 'Scoped content',
                'igrejas_destino': targets, 'data_expiracao': '', 'publicado': 'on'}

    def local_admin(self):
        from contas.constants import ADMIN_MINISTERIO

        self.user.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        self.activate()

    def test_probe_local_admin_cannot_publish_notice_b(self):
        self.local_admin()
        before = (Aviso.objects.count(), Notificacao.objects.count())
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse('comunicacao:criar_aviso'), self.notice_payload([self.church_b.pk]))
        self.assertEqual((Aviso.objects.count(), Notificacao.objects.count()), before)
        self.assertIn(response.status_code, (403, 404))

    def test_probe_local_admin_cannot_edit_notice_b(self):
        self.local_admin()
        notice = Aviso.objects.create(ministerio=self.ministry, titulo='B ONLY', conteudo='B', publicado=True)
        notice.igrejas_destino.add(self.church_b)
        before = Aviso.objects.filter(pk=notice.pk).values().get()
        response = self.client.get(reverse('comunicacao:editar_aviso', args=[notice.pk]))
        self.assertIn(response.status_code, (403, 404))
        self.assertEqual(Aviso.objects.filter(pk=notice.pk).values().get(), before)

    def test_team_authorized_pastor_and_secretary_create_own_binding(self):
        for role, kind in ((PASTOR_LOCAL, 'pastor-local'), (SECRETARIO_LOCAL, 'secretario-local')):
            with self.subTest(role=role):
                self.user.groups.add(Group.objects.get_or_create(name=role)[0])
                self.activate(kind)
                response = self.client.post(reverse('configuracao:gestao_departamentos'), self.team_payload(self.church_a, self.person_a))
                self.assertEqual(response.status_code, 302)
                binding = DepartamentoVinculo.objects.get(membro=self.person_a, data_fim__isnull=True)
                self.assertEqual(binding.departamento.igreja_id, self.church_a.pk)
                binding.delete()

    def test_team_ending_other_church_or_ministry_binding_is_denied(self):
        self.user.perfil.igrejas_permitidas.add(self.church_b)
        self.activate()
        for church, person in ((self.church_b, self.person_b), (self.foreign_church, self.foreign_person)):
            department = Departamento.objects.get(igreja=church, codigo_interno='MISSOES')
            binding = DepartamentoVinculo.objects.create(membro=person, departamento=department)
            for target_church in (self.church_a, church):
                with self.subTest(church=church.pk, posted=target_church.pk):
                    response = self.client.post(reverse('configuracao:gestao_departamentos'), {
                        'action': 'encerrar_vinculo_departamento', 'igreja_id': target_church.pk, 'vinculo_id': binding.pk,
                    })
                    self.assertEqual(response.status_code, 404)
                    binding.refresh_from_db()
                    self.assertIsNone(binding.data_fim)

    def test_team_rejects_member_missing_context_and_forged_role(self):
        self.user.groups.add(Group.objects.get_or_create(name=MEMBRO_COMUM)[0])
        self.activate('membro')
        payload = self.team_payload(self.church_a, self.person_a)
        self.assertEqual(self.client.post(reverse('configuracao:gestao_departamentos'), payload).status_code, 403)
        session = self.client.session
        session.pop('contexto_atuacao', None)
        session.save()
        self.assertEqual(self.client.post(reverse('configuracao:gestao_departamentos'), payload).status_code, 403)
        self.user.groups.remove(Group.objects.get(name=PASTOR_LOCAL))
        session = self.client.session
        session['contexto_atuacao'] = f'pastor-local:igreja:{self.church_a.pk}'
        session.save()
        self.assertEqual(self.client.post(reverse('configuracao:gestao_departamentos'), payload).status_code, 403)
        self.assertFalse(DepartamentoVinculo.objects.exists())

    def test_team_rejects_conflicting_query_and_post_church_before_writes(self):
        self.user.perfil.igrejas_permitidas.add(self.church_b)
        self.activate()
        response = self.client.post(reverse('configuracao:gestao_departamentos') + f'?igreja_id={self.church_a.pk}', self.team_payload(self.church_b, self.person_b))
        self.assertEqual(response.status_code, 404)
        self.assertFalse(DepartamentoVinculo.objects.exists())

    def test_team_ministerial_admin_read_is_preserved_without_granting_local_team_write(self):
        self.local_admin()
        self.activate('admin-ministerio')
        response = self.client.get(reverse('configuracao:gestao_departamentos'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.post(reverse('configuracao:gestao_departamentos'), self.team_payload(self.church_a, self.person_a)).status_code, 403)

    def test_personal_direct_identity_wins_and_syncs_only_own_person(self):
        self.user.email = 'direct-identity@example.invalid'
        self.user.first_name = 'Own synchronized name'
        self.user.save(update_fields=['email', 'first_name'])
        Pessoa.objects.filter(pk=self.foreign_person.pk).update(email=self.user.email)
        before_foreign = Pessoa.objects.filter(pk=self.foreign_person.pk).values().get()
        self.activate()
        response = self.client.get(reverse('contas:editar_meu_perfil'))
        self.assertEqual(response.context['membro'].pk, self.person_a.pk)
        self.assertEqual(response.context['membro_vinculo_tipo'], 'direto')
        self.client.post(reverse('contas:sincronizar_dados_membro'))
        self.person_a.refresh_from_db()
        self.assertEqual(self.person_a.nome, self.user.first_name)
        self.assertEqual(Pessoa.objects.filter(pk=self.foreign_person.pk).values().get(), before_foreign)

    def fallback_identity(self):
        associar_pessoa_usuario_coerente(Pessoa.objects.get(pk=self.person_a.pk), None, operador=operador_tecnico_pessoa_usuario_para_teste(using=(Pessoa.objects.get(pk=self.person_a.pk))._state.db))
        Pessoa.objects.filter(pk=self.person_a.pk).update(email='')
        self.user.email = 'fallback-identity@example.invalid'
        self.user.first_name = 'Unique owned identity'
        self.user.save(update_fields=['email', 'first_name'])

    def test_personal_unique_unlinked_same_tenant_email_remains_functional(self):
        self.fallback_identity()
        Pessoa.objects.filter(pk=self.person_b.pk).update(email=self.user.email)
        response = self.client.get(reverse('contas:editar_meu_perfil'))
        self.assertEqual(response.context['membro'].pk, self.person_b.pk)
        self.assertEqual(response.context['membro_vinculo_tipo'], 'email')
        self.client.post(reverse('contas:sincronizar_dados_membro'))
        self.person_b.refresh_from_db()
        self.assertEqual(self.person_b.nome, self.user.first_name)
        self.assertIsNone(self.person_b.usuario_id)

    def test_personal_ambiguous_and_other_user_fallback_have_no_writes(self):
        self.fallback_identity()
        Pessoa.objects.filter(pk__in=[self.person_a.pk, self.person_b.pk]).update(email=self.user.email)
        before = list(Pessoa.objects.values())
        self.assertIsNone(self.client.get(reverse('contas:editar_meu_perfil')).context['membro'])
        self.client.post(reverse('contas:sincronizar_dados_membro'))
        self.assertEqual(list(Pessoa.objects.values()), before)
        other_user = get_user_model().objects.create_user(username='other-identity-owner')
        Pessoa.objects.filter(pk=self.person_a.pk).update(email='')
        associar_pessoa_usuario_coerente(Pessoa.objects.get(pk=self.person_b.pk), other_user, operador=operador_tecnico_pessoa_usuario_para_teste(using=(Pessoa.objects.get(pk=self.person_b.pk))._state.db))
        before = list(Pessoa.objects.values())
        self.assertIsNone(self.client.get(reverse('contas:editar_meu_perfil')).context['membro'])
        self.client.post(reverse('contas:sincronizar_dados_membro'))
        self.assertEqual(list(Pessoa.objects.values()), before)

    def test_personal_foreign_direct_link_does_not_fallback_to_local_email(self):
        self.fallback_identity()
        associar_pessoa_usuario_coerente(Pessoa.objects.get(pk=self.foreign_person.pk), self.user, operador=operador_tecnico_pessoa_usuario_para_teste(using=(Pessoa.objects.get(pk=self.foreign_person.pk))._state.db))
        Pessoa.objects.filter(pk=self.person_b.pk).update(email=self.user.email)
        before = list(Pessoa.objects.values())
        self.assertIsNone(self.client.get(reverse('contas:editar_meu_perfil')).context['membro'])
        self.client.post(reverse('contas:sincronizar_dados_membro'))
        self.assertEqual(list(Pessoa.objects.values()), before)

    def test_notice_local_choices_and_valid_create_edit_delete(self):
        self.local_admin()
        form = self.client.get(reverse('comunicacao:criar_aviso')).context['form']
        self.assertEqual(list(form.fields['igrejas_destino'].queryset.values_list('pk', flat=True)), [self.church_a.pk])
        self.assertTrue(form.fields['igrejas_destino'].required)
        response = self.client.post(reverse('comunicacao:criar_aviso'), self.notice_payload([self.church_a.pk]))
        self.assertEqual(response.status_code, 302)
        notice = Aviso.objects.get(titulo='Scoped notice')
        self.assertEqual(list(notice.igrejas_destino.values_list('pk', flat=True)), [self.church_a.pk])
        response = self.client.post(reverse('comunicacao:editar_aviso', args=[notice.pk]), self.notice_payload([self.church_a.pk], title='Edited own notice'))
        self.assertEqual(response.status_code, 302)
        notice.refresh_from_db()
        self.assertEqual(notice.titulo, 'Edited own notice')
        self.assertEqual(self.client.post(reverse('comunicacao:excluir_aviso', args=[notice.pk])).status_code, 302)
        self.assertFalse(Aviso.objects.filter(pk=notice.pk).exists())

    def test_notice_local_rejects_global_mixed_and_foreign_targets_without_writes(self):
        self.local_admin()
        for targets in ([], [self.church_a.pk, self.church_b.pk], [self.foreign_church.pk], ['not-an-id']):
            with self.subTest(targets=targets):
                before = Aviso.objects.count()
                response = self.client.post(reverse('comunicacao:criar_aviso'), self.notice_payload(targets))
                self.assertEqual(response.status_code, 403)
                self.assertEqual(Aviso.objects.count(), before)

    def test_notice_local_cannot_edit_delete_global_shared_or_foreign_notice(self):
        self.local_admin()
        for ministry, targets in ((self.ministry, []), (self.ministry, [self.church_a, self.church_b]), (self.foreign_ministry, [self.foreign_church])):
            notice = Aviso.objects.create(ministerio=ministry, titulo='Outside local object scope', conteudo='Protected')
            notice.igrejas_destino.set(targets)
            before = Aviso.objects.filter(pk=notice.pk).values().get()
            for route in ('comunicacao:editar_aviso', 'comunicacao:excluir_aviso'):
                with self.subTest(ministry=ministry.pk, route=route):
                    self.assertEqual(self.client.get(reverse(route, args=[notice.pk])).status_code, 404)
                    self.assertEqual(self.client.post(reverse(route, args=[notice.pk]), self.notice_payload([self.church_a.pk])).status_code, 404)
                    self.assertEqual(Aviso.objects.filter(pk=notice.pk).values().get(), before)
                    self.assertEqual(set(notice.igrejas_destino.values_list('pk', flat=True)), {church.pk for church in targets})

    def test_notice_existing_local_object_cannot_be_retargeted_to_b(self):
        self.local_admin()
        notice = Aviso.objects.create(ministerio=self.ministry, titulo='Only A', conteudo='A')
        notice.igrejas_destino.add(self.church_a)
        response = self.client.post(reverse('comunicacao:editar_aviso', args=[notice.pk]), self.notice_payload([self.church_b.pk]))
        self.assertEqual(response.status_code, 403)
        notice.refresh_from_db()
        self.assertEqual(notice.titulo, 'Only A')
        self.assertEqual(list(notice.igrejas_destino.values_list('pk', flat=True)), [self.church_a.pk])

    def test_notice_ministerial_scope_is_preserved_even_with_admin_church_selected(self):
        self.local_admin()
        self.activate('admin-ministerio')
        self.assertEqual(self.client.session['igreja_ativa_id'], self.church_a.pk)
        form = self.client.get(reverse('comunicacao:criar_aviso')).context['form']
        self.assertEqual(set(form.fields['igrejas_destino'].queryset.values_list('pk', flat=True)), set(Igreja.objects.filter(ministerio=self.ministry).values_list('pk', flat=True)))
        self.assertFalse(form.fields['igrejas_destino'].required)
        self.assertEqual(self.client.post(reverse('comunicacao:criar_aviso'), self.notice_payload([], title='Ministry notice')).status_code, 302)
        notice = Aviso.objects.get(titulo='Ministry notice')
        self.assertEqual(self.client.get(reverse('comunicacao:editar_aviso', args=[notice.pk])).status_code, 200)
        self.assertEqual(self.client.post(reverse('comunicacao:criar_aviso'), self.notice_payload([self.church_a.pk, self.church_b.pk], title='Both churches')).status_code, 302)
        self.assertEqual(self.client.post(reverse('comunicacao:editar_aviso', args=[notice.pk]), self.notice_payload([self.church_b.pk], title='Ministerial edit')).status_code, 302)
        notice.refresh_from_db()
        self.assertEqual(notice.titulo, 'Ministerial edit')
        self.assertEqual(list(notice.igrejas_destino.values_list('pk', flat=True)), [self.church_b.pk])
        self.assertEqual(self.client.post(reverse('comunicacao:excluir_aviso', args=[notice.pk])).status_code, 302)
        self.assertFalse(Aviso.objects.filter(pk=notice.pk).exists())

    def test_notice_denials_do_not_bypass_canonical_policy_or_context(self):
        self.activate('equipe-eventos')
        self.assertEqual(self.client.post(reverse('comunicacao:criar_aviso'), self.notice_payload([self.church_a.pk])).status_code, 403)
        self.activate()
        Plano.objects.update(permite_modulo_comunicacao=False)
        self.assertEqual(self.client.post(reverse('comunicacao:criar_aviso'), self.notice_payload([self.church_a.pk])).status_code, 403)
        self.assertFalse(Aviso.objects.exists())

    def test_notice_author_choices_do_not_expose_or_accept_other_tenant_staff(self):
        self.local_admin()
        other = get_user_model().objects.create_user(username='foreign-notice-author', is_staff=True)
        PerfilUsuario.objects.create(user=other, ministerio=self.foreign_ministry)
        form = self.client.get(reverse('comunicacao:criar_aviso')).context['form']
        self.assertFalse(form.fields['autor'].queryset.filter(pk=other.pk).exists())
        payload = self.notice_payload([self.church_a.pk])
        payload['autor'] = other.pk
        response = self.client.post(reverse('comunicacao:criar_aviso'), payload)
        self.assertEqual(response.status_code, 200)
        self.assertIn('autor', response.context['form'].errors)
        self.assertFalse(Aviso.objects.exists())

    def test_notice_notifications_use_final_targets_without_cross_church_side_effect(self):
        self.local_admin()
        recipients = []
        for name, ministry, church in (('notice-local-a', self.ministry, self.church_a),
                                      ('notice-local-b', self.ministry, self.church_b),
                                      ('notice-foreign', self.foreign_ministry, self.foreign_church)):
            user = get_user_model().objects.create_user(username=name)
            profile = PerfilUsuario.objects.create(user=user, ministerio=ministry)
            profile.igrejas_permitidas.add(church)
            recipients.append(user)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse('comunicacao:criar_aviso'), self.notice_payload([self.church_a.pk]))
        self.assertEqual(response.status_code, 302)
        notice = Aviso.objects.get(titulo='Scoped notice')
        self.assertEqual(Notificacao.objects.filter(user=recipients[0], object_id=notice.pk, notification_type='aviso').count(), 1)
        self.assertFalse(Notificacao.objects.filter(user__in=recipients[1:], object_id=notice.pk, notification_type='aviso').exists())

    def test_notice_ministerial_notifications_preserve_tenant_audience(self):
        self.local_admin()
        self.activate('admin-ministerio')
        recipient = get_user_model().objects.create_user(username='notice-ministerial-recipient')
        PerfilUsuario.objects.create(user=recipient, ministerio=self.ministry)
        foreign = get_user_model().objects.create_user(username='notice-foreign-recipient')
        PerfilUsuario.objects.create(user=foreign, ministerio=self.foreign_ministry)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse('comunicacao:criar_aviso'), self.notice_payload([]))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Notificacao.objects.filter(user=recipient, notification_type='aviso').exists())
        self.assertFalse(Notificacao.objects.filter(user=foreign, notification_type='aviso').exists())

    def test_notice_target_save_failure_has_no_partial_notice_or_notification(self):
        self.local_admin()
        before = (Aviso.objects.count(), Notificacao.objects.count())
        with self.captureOnCommitCallbacks(execute=True), patch('comunicacao.forms.AvisoForm._save_m2m', side_effect=RuntimeError('target save failed')):
            response = self.client.post(reverse('comunicacao:criar_aviso'), self.notice_payload([self.church_a.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual((Aviso.objects.count(), Notificacao.objects.count()), before)
