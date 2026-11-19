from tests.support.pessoa_usuario import (
    forcar_divergencia_pessoa_usuario_para_teste,
    forcar_estado_legado_pessoa_usuario_para_teste,
)
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.forms import modelform_factory
from django.forms.widgets import MultiWidget
from django.test import RequestFactory, TestCase
from django.urls import reverse

from contas.contexto_atuacao import resolver_contextos_atuacao
from contas.tests.test_pastoral_transition import PastoralTransitionFixture
from configuracao.models import Igreja, Ministerio
from secretaria.admin_membros import MembroAdmin
from secretaria.forms_admin_membros import MembroAdminForm
from secretaria.models import Membro, Pessoa, PessoaUsuarioVinculo
from secretaria.services_pessoa_usuario import associar_usuario_a_pessoa, desvincular_usuario_da_pessoa


class WritersW1Tests(PastoralTransitionFixture, TestCase):
    person = PastoralTransitionFixture.person_legacy
    def setUp(self):
        super().setUp()
        self.owner.is_staff = self.owner.is_superuser = True
        self.owner.save(update_fields=['is_staff', 'is_superuser'])
        self.target = self.person()
        self.u1 = get_user_model().objects.create_user(username='w1-user-one')
        self.u2 = get_user_model().objects.create_user(username='w1-user-two')
        self.model_admin = MembroAdmin(Membro, admin.site)
        self.request = RequestFactory().post('/admin/secretaria/membro/')
        self.request.user = self.owner
        self.client.force_login(self.owner)
        session = self.client.session
        session['contexto_atuacao'] = f'admin-ministerio:ministerio:{self.ministerio.pk}'
        session.save()
        self.form_class = modelform_factory(Membro, form=MembroAdminForm, fields=(
            'nome', 'igreja', 'tipo_pessoa', 'status_pessoa', 'usuario',
            'motivo_alteracao_usuario', 'vinculo_usuario_esperado',
        ))

    def current(self):
        return PessoaUsuarioVinculo.objects.get(pessoa=self.target, fim__isnull=True)

    def associate(self, user=None, expected=None):
        return associar_usuario_a_pessoa(self.target, user or self.u1, self.owner, 'Preparação do teste', expected)

    def form(self, *, user=None, reason='', token=None, instance=None, name='Nome editado'):
        instance = instance or Membro.objects.get(pk=self.target.pk)
        token = token or self.form_class(instance=instance).initial['vinculo_usuario_esperado']
        return self.form_class(data=dict(nome=name, igreja=self.a.pk, tipo_pessoa=self.tipo.pk,
                                        status_pessoa=self.status.pk, usuario=user.pk if user else '',
                                        motivo_alteracao_usuario=reason, vinculo_usuario_esperado=token), instance=instance)

    def save(self, form):
        self.assertTrue(form.is_valid(), form.errors.as_json())
        obj = form.save(commit=False)
        self.model_admin.save_model(self.request, obj, form, change=True)
        return obj

    def assert_projection(self, user):
        self.target.refresh_from_db()
        self.assertEqual(self.target.usuario_id, user.pk if user else None)
        self.assertEqual(self.current().usuario_id, self.target.usuario_id)

    def local_operator(self):
        self.legacy(self.a)
        self.client.force_login(self.user)
        session = self.client.session
        session['contexto_atuacao'] = f'pastor-local:igreja:{self.a.pk}'
        session['igreja_ativa_id'] = self.a.pk
        session.save()

    def admin_post_data(self):
        url = reverse('admin:secretaria_membro_change', args=[self.target.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        form = response.context['adminform'].form
        data = {}
        for bound in form:
            value = bound.value()
            if value is None or value is False or getattr(bound.field.widget, 'input_type', None) == 'file':
                continue
            if isinstance(bound.field.widget, MultiWidget):
                values = value if isinstance(value, (list, tuple)) else bound.field.widget.decompress(value)
                for i, item in enumerate(values):
                    if item is not None:
                        data[f'{bound.name}_{i}'] = item
            else:
                data[bound.name] = value
        data['_save'] = 'Salvar'
        return url, data

    def test_admin_null_to_user_via_service(self):
        first = desvincular_usuario_da_pessoa(self.target, self.owner, 'Estado NULL')
        form = self.form(user=self.u1, reason='Associação deliberada')
        self.save(form)
        self.assert_projection(self.u1)
        self.assertEqual((self.current().revisao, self.current().origem, self.current().criado_por_id), (2, 'ADMIN', self.owner.pk))
        first.refresh_from_db()
        self.assertIsNotNone(first.fim)

    def test_admin_user_to_other_user_preserves_history(self):
        first = self.associate()
        form = self.form(user=self.u2, reason='Substituição deliberada')
        # O ModelForm não deve atribuir o auxiliar usuario à projeção.
        self.assertTrue(form.is_valid(), form.errors.as_json())
        self.assertEqual(form.instance.usuario_id, self.u1.pk)
        self.save(form)
        self.assert_projection(self.u2)
        first.refresh_from_db()
        self.assertEqual((first.usuario_id, first.encerrado_por_id), (self.u1.pk, self.owner.pk))
        self.assertEqual(self.current().motivo, 'Substituição deliberada')

    def test_admin_user_to_null(self):
        self.associate()
        self.save(self.form(reason='Remoção deliberada'))
        self.assert_projection(None)
        self.assertEqual(self.current().revisao, 2)

    def test_admin_unchanged_user_no_service_or_revision(self):
        first = self.associate()
        with patch('secretaria.admin_membros.associar_usuario_a_pessoa') as associate:
            self.save(self.form(user=self.u1))
        associate.assert_not_called()
        self.assertEqual(self.current().pk, first.pk)
        self.assert_projection(self.u1)

    def test_admin_stale_common_save_does_not_restore_null(self):
        first = desvincular_usuario_da_pessoa(self.target, self.owner, 'Estado NULL')
        stale = Membro.objects.get(pk=self.target.pk)
        token = self.form_class(instance=stale).initial['vinculo_usuario_esperado']
        link = self.associate(self.u2, first)
        self.save(self.form(instance=stale, token=token))
        self.assert_projection(self.u2)
        self.assertEqual(self.current().pk, link.pk)

    def test_admin_legacy_common_edit_without_history_still_works(self):
        self.target = self.pessoa
        self.save(self.form(user=self.user))
        self.target.refresh_from_db()
        self.assertEqual((self.target.nome, self.target.usuario_id), ('Nome editado', self.user.pk))
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())

    def test_admin_legacy_association_change_rejected_without_baseline(self):
        self.target = self.pessoa
        for user in (self.u2, None):
            form = self.form(user=user, reason='Operação deliberada')
            self.assertFalse(form.is_valid())
            self.assertIn('usuario', form.errors)
        self.pessoa.refresh_from_db()
        self.assertEqual(self.pessoa.usuario_id, self.user.pk)
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())

    def test_admin_reason_required_only_for_real_change(self):
        self.associate()
        self.assertTrue(self.form(user=self.u1).is_valid())
        for user in (self.u2, None):
            form = self.form(user=user)
            self.assertFalse(form.is_valid())
            self.assertIn('motivo_alteracao_usuario', form.errors)

    def test_admin_stale_expected_generation_rejects_aba(self):
        first = self.associate()
        instance = Membro.objects.get(pk=self.target.pk)
        token = self.form_class(instance=instance).initial['vinculo_usuario_esperado']
        second = self.associate(self.u2, first)
        self.associate(self.u1, second)
        form = self.form(user=self.u2, reason='Pedido obsoleto', token=token)
        self.assertFalse(form.is_valid())
        self.assert_projection(self.u1)

    def test_admin_tampered_expected_token_rejected(self):
        self.associate()
        self.assertFalse(self.form(user=self.u2, reason='Pedido', token='forged').is_valid())
        self.assert_projection(self.u1)

    def test_admin_service_failure_rolls_back_common_fields(self):
        self.associate()
        before = Pessoa.objects.values().get(pk=self.target.pk)
        form = self.form(user=self.u2, reason='Pedido')
        with patch('secretaria.admin_membros.associar_usuario_a_pessoa', side_effect=ValidationError('forced')):
            with self.assertRaises(ValidationError):
                self.save(form)
        self.assertEqual(Pessoa.objects.values().get(pk=self.target.pk), before)
        self.assertEqual(self.current().revisao, 1)

    def test_legacy_unlink_records_null_generation_and_author(self):
        first = self.associate()
        self.local_operator()
        response = self.client.post(reverse('secretaria:desvincular_usuario_membro'), {'membro_id': self.target.pk})
        self.assertEqual(response.status_code, 200, response.content)
        self.assert_projection(None)
        self.assertEqual((self.current().origem, self.current().criado_por_id), ('MEMBRO', self.user.pk))
        self.assertEqual(self.current().motivo, 'Desvinculação de usuário pela gestão de membro')
        first.refresh_from_db()
        self.assertEqual(first.encerrado_por_id, self.user.pk)

    def test_legacy_unlink_untracked_rejected_without_changes(self):
        self.local_operator()
        before = Pessoa.objects.values().get(pk=self.pessoa.pk)
        response = self.client.post(reverse('secretaria:desvincular_usuario_membro'), {'membro_id': self.pessoa.pk})
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(Pessoa.objects.values().get(pk=self.pessoa.pk), before)
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())

    def test_legacy_unlink_get_not_allowed(self):
        self.assertEqual(self.client.get(reverse('secretaria:desvincular_usuario_membro')).status_code, 405)

    def test_writer_does_not_cutover_resolver(self):
        self.legacy(self.a)
        before = resolver_contextos_atuacao(self.user)
        self.assertTrue(before)
        self.associate()
        self.save(self.form(user=self.u2, reason='Substituição'))
        self.assertEqual(resolver_contextos_atuacao(self.user), before)

    def test_actual_admin_form_excludes_projection_from_model_persistence(self):
        actual = self.model_admin.get_form(self.request, Membro.objects.get(pk=self.target.pk))
        self.assertIn('usuario', actual.base_fields)
        self.assertIn('usuario', actual._meta.exclude)

    def test_actual_admin_post_changes_association(self):
        self.associate()
        url, data = self.admin_post_data()
        data.update(usuario=str(self.u2.pk), nome='POST Admin', motivo_alteracao_usuario='Decisão via Admin')
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302, response.context['adminform'].form.errors.as_json() if response.status_code == 200 else response.status_code)
        self.assert_projection(self.u2)

    def test_actual_admin_service_error_renders_form_after_rollback(self):
        self.associate()
        before = Pessoa.objects.values().get(pk=self.target.pk)
        url, data = self.admin_post_data()
        data.update(usuario=str(self.u2.pk), nome='Não pode persistir', motivo_alteracao_usuario='Pedido')

        def change_then_fail(**kwargs):
            associar_usuario_a_pessoa(**kwargs)
            raise ValidationError('forced after central association')

        with patch('secretaria.admin_membros.associar_usuario_a_pessoa', side_effect=change_then_fail):
            response = self.client.post(url, data)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['adminform'].form.non_field_errors())
        self.assertEqual(Pessoa.objects.values().get(pk=self.target.pk), before)
        self.assertEqual(self.current().revisao, 1)

    def test_actual_admin_stale_form_common_edit_preserves_new_association(self):
        first = desvincular_usuario_da_pessoa(self.target, self.owner, 'Estado NULL')
        url, data = self.admin_post_data()
        current = self.associate(self.u2, first)
        data.update(nome='Edição comum após troca')
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302)
        self.assert_projection(self.u2)
        self.assertEqual(self.current().pk, current.pk)

    def test_admin_change_after_form_validation_rejected_atomically(self):
        first = self.associate()
        form = self.form(user=self.u2, reason='Pedido concorrente')
        self.assertTrue(form.is_valid(), form.errors.as_json())
        current = self.associate(self.u2, first)
        before = Pessoa.objects.values().get(pk=self.target.pk)
        with self.assertRaises(ValidationError):
            self.model_admin.save_model(self.request, form.save(commit=False), form, change=True)
        self.assertEqual(Pessoa.objects.values().get(pk=self.target.pk), before)
        self.assertEqual(self.current().pk, current.pk)

    def test_admin_new_person_association_only_via_service(self):
        instance = Membro(igreja=self.a, tipo_pessoa=self.tipo, status_pessoa=self.status)
        form = self.form(instance=instance, user=self.u1, reason='Nova Pessoa com conta')
        self.assertTrue(form.is_valid(), form.errors.as_json())
        obj = form.save(commit=False)
        self.assertIsNone(obj.usuario_id)
        self.model_admin.save_model(self.request, obj, form, change=False)
        self.assertEqual(obj.usuario_id, self.u1.pk)
        link = PessoaUsuarioVinculo.objects.get(pessoa_id=obj.pk)
        self.assertEqual((link.usuario_id, link.revisao, link.origem), (self.u1.pk, 1, 'ADMIN'))

    def test_admin_user_already_associated_rejected_without_partial_person_edit(self):
        self.associate()
        before = Pessoa.objects.values().get(pk=self.target.pk)
        form = self.form(user=self.user, reason='Conta ocupada')
        self.assertTrue(form.is_valid(), form.errors.as_json())
        with self.assertRaises(ValidationError):
            self.model_admin.save_model(self.request, form.save(commit=False), form, change=True)
        self.assertEqual(Pessoa.objects.values().get(pk=self.target.pk), before)
        self.assertEqual(self.current().revisao, 1)

    def test_legacy_unlink_other_local_church_denied(self):
        self.local_operator()
        other = self.person(church=self.b)
        response = self.client.post(reverse('secretaria:desvincular_usuario_membro'), {'membro_id': other.pk})
        self.assertEqual(response.status_code, 404)
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())

    def test_legacy_unlink_other_ministry_denied(self):
        self.local_operator()
        foreign_user = get_user_model().objects.create_user(username='w1-foreign-owner')
        foreign = Ministerio.objects.create(nome_fantasia='W1 outro Ministério', administrador_principal=foreign_user, ativo=True)
        church = Igreja.objects.create(nome_igreja='W1 outra Igreja', ministerio=foreign)
        other = self.person(user=self.u2, church=church)
        before = Pessoa.objects.values().get(pk=other.pk)
        response = self.client.post(reverse('secretaria:desvincular_usuario_membro'), {'membro_id': other.pk})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(Pessoa.objects.values().get(pk=other.pk), before)
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())

    def test_p1_initial_snapshot_refreshes_user_and_generation_together(self):
        first = desvincular_usuario_da_pessoa(self.target, self.owner, 'Estado NULL revisão 1')
        stale = Membro.objects.get(pk=self.target.pk)
        self.assertIsNone(stale.usuario_id)
        second = self.associate(self.u2, first)
        self.assertEqual(second.revisao, 2)
        displayed = self.form_class(instance=stale)
        payload = signing.loads(displayed.initial['vinculo_usuario_esperado'], salt=MembroAdminForm.token_salt)
        self.assertEqual(displayed.initial['usuario'], self.u2.pk)
        self.assertEqual(payload, {'pessoa': self.target.pk, 'usuario': self.u2.pk, 'vinculo': second.pk})
        self.assertEqual(displayed['usuario'].value(), self.u2.pk)

    def test_p1_refreshed_initial_snapshot_allows_deliberate_next_change(self):
        first = desvincular_usuario_da_pessoa(self.target, self.owner, 'Estado NULL revisão 1')
        stale = Membro.objects.get(pk=self.target.pk)
        second = self.associate(self.u2, first)
        displayed = self.form_class(instance=stale)
        self.assertEqual(displayed.initial['usuario'], self.u2.pk)
        token = displayed.initial['vinculo_usuario_esperado']
        third_user = get_user_model().objects.create_user(username='w1-snapshot-third')
        self.save(self.form(user=third_user, reason='Troca após observar U2', token=token, instance=stale))
        self.assert_projection(third_user)
        self.assertEqual(self.current().revisao, 3)
        second.refresh_from_db()
        self.assertIsNotNone(second.fim)

    def test_p1_projection_history_divergence_rejects_form_without_repair(self):
        first = self.associate()
        forcar_divergencia_pessoa_usuario_para_teste(Pessoa.objects.get(pk=self.target.pk), usuario=self.u2)
        before = Pessoa.objects.values().get(pk=self.target.pk)
        with self.assertRaisesMessage(PermissionDenied, 'Projeção e histórico de associação divergem'):
            self.form_class(instance=Membro.objects.get(pk=self.target.pk))
        self.assertEqual(Pessoa.objects.values().get(pk=self.target.pk), before)
        first.refresh_from_db()
        self.assertIsNone(first.fim)
        self.assertEqual(first.usuario_id, self.u1.pk)

    def test_p1_actual_admin_get_denies_divergent_snapshot(self):
        self.associate()
        forcar_divergencia_pessoa_usuario_para_teste(Pessoa.objects.get(pk=self.target.pk), usuario=self.u2)
        response = self.client.get(reverse('admin:secretaria_membro_change', args=[self.target.pk]))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(PessoaUsuarioVinculo.objects.count(), 1)

    def test_p1_untracked_legacy_stale_instance_displays_fresh_projection(self):
        stale = Membro.objects.get(pk=self.target.pk)
        self.assertIsNone(stale.usuario_id)
        # Simula writer legado ainda não migrado, sem fabricar histórico.
        forcar_estado_legado_pessoa_usuario_para_teste(Pessoa.objects.get(pk=self.target.pk), usuario=self.u1)
        displayed = self.form_class(instance=stale)
        payload = signing.loads(displayed.initial['vinculo_usuario_esperado'], salt=MembroAdminForm.token_salt)
        self.assertEqual(displayed.initial['usuario'], self.u1.pk)
        self.assertEqual(payload, {'pessoa': self.target.pk, 'usuario': self.u1.pk, 'vinculo': None})
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())
        self.save(self.form(user=self.u1, token=displayed.initial['vinculo_usuario_esperado'], instance=stale))
        self.target.refresh_from_db()
        self.assertEqual(self.target.usuario_id, self.u1.pk)
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())

    def test_p1_snapshot_is_one_select_without_transaction_or_row_locks(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        self.associate()
        instance = Membro.objects.get(pk=self.target.pk)
        with CaptureQueriesContext(connection) as queries:
            self.form_class(instance=instance)
        self.assertEqual(len(queries), 1)
        sql = queries[0]['sql'].upper()
        self.assertTrue(sql.lstrip().startswith('SELECT'))
        self.assertNotIn('FOR UPDATE', sql)

    def test_p1_signed_but_incoherent_observed_user_is_rejected(self):
        current = self.associate(self.u2)
        # Simula um token válido emitido pelo código anterior na janela P1.
        token = signing.dumps({'pessoa': self.target.pk, 'usuario': None, 'vinculo': current.pk},
                              salt=MembroAdminForm.token_salt)
        form = self.form(user=self.u1, reason='Troca com referência incoerente', token=token)
        self.assertFalse(form.is_valid())
        self.assertIn('usuario', form.errors)
        self.assert_projection(self.u2)
        self.assertEqual(self.current().pk, current.pk)
