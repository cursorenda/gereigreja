import json
from unittest import skipUnless
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import serializers
from django.core.files.base import ContentFile
from django.db import models
from django.db.models.deletion import ProtectedError
from django.db.migrations.state import ProjectState
from django.apps import apps
from django.test import TestCase

from secretaria.models import Pessoa, Membro, PessoaUsuarioVinculo
from secretaria.pessoa_usuario_guards import EscritaDiretaPessoaUsuario
from secretaria.services_pessoa_usuario import associar_usuario_a_pessoa, ConflitoAssociacaoUsuario
from tests import test_pessoa_usuario_support as support_fixtures
from tests import test_pessoa_usuario_multidb as multidb_fixtures
from tests.support.pessoa_usuario import (
    criar_pessoa_com_usuario_coerente,
    criar_pessoa_legada_sem_historico_para_teste,
    forcar_divergencia_pessoa_usuario_para_teste,
)


class PessoaUsuarioGuardsTests(TestCase):
    setUp = support_fixtures.PessoaUsuarioSupportTests.setUp
    normal = support_fixtures.PessoaUsuarioSupportTests.normal

    def test_create_with_user_is_rejected_before_insert(self):
        for model in (Pessoa, Membro):
            with self.subTest(model=model), self.assertRaises(EscritaDiretaPessoaUsuario):
                model.objects.create(usuario=self.user, **self.fields)
        self.assertFalse(Pessoa.objects.exists())

    def test_base_managers_reject_direct_association_update_without_filtering_reads(self):
        person = self.normal()
        for model in (Pessoa, Membro):
            for manager_name in ('objects', '_default_manager', '_base_manager'):
                manager = getattr(model, manager_name)
                with self.subTest(model=model, manager=manager_name):
                    self.assertTrue(manager.filter(pk=person.pk).exists())
                    self.assertEqual(manager.select_related('usuario').get(pk=person.pk).usuario, self.user)
                    for field in ('usuario', 'usuario_id'):
                        with self.assertNumQueries(0), self.assertRaises(EscritaDiretaPessoaUsuario):
                            manager.filter(pk=person.pk).update(**{field: None})
                        with self.assertNumQueries(0), self.assertRaises(EscritaDiretaPessoaUsuario):
                            manager.bulk_update([person], [field])
                        with self.assertNumQueries(0), self.assertRaises(EscritaDiretaPessoaUsuario):
                            manager.bulk_create([model(**self.fields)], update_conflicts=True,
                                                update_fields=[field], unique_fields=['chave'])
                    with self.assertNumQueries(0), self.assertRaises(EscritaDiretaPessoaUsuario):
                        manager.bulk_create([model(usuario=self.user, **self.fields)])
        person.refresh_from_db()
        self.assertEqual(person.usuario_id, self.user.pk)

    def test_direct_save_change_and_attname_are_rejected(self):
        person = self.normal()
        for field in ('usuario', 'usuario_id'):
            for model in (Pessoa, Membro):
                obj = model.objects.get(pk=person.pk)
                with self.subTest(field=field, model=model), self.assertRaises(EscritaDiretaPessoaUsuario):
                    if field == 'usuario':
                        obj.usuario = self.operator
                    else:
                        obj.usuario_id = self.operator.pk
                    obj.save(update_fields=[field])
        person.refresh_from_db()
        self.assertEqual(person.usuario_id, self.user.pk)

    def test_stale_full_save_cannot_restore_previous_user(self):
        person = self.normal()
        first = PessoaUsuarioVinculo.objects.get(pessoa=person, fim__isnull=True)
        associar_usuario_a_pessoa(person, self.operator, self.operator, 'G2 troca explícita', first)
        person.telefone = '111'
        with self.assertRaises(EscritaDiretaPessoaUsuario):
            person.save()
        person.refresh_from_db()
        self.assertEqual(person.usuario_id, self.operator.pk)
        self.assertNotEqual(person.telefone, '111')

    def test_non_user_update_fields_ignore_stale_user_in_memory(self):
        person = self.normal()
        first = PessoaUsuarioVinculo.objects.get(pessoa=person, fim__isnull=True)
        associar_usuario_a_pessoa(person, self.operator, self.operator, 'G2 troca explícita', first)
        person.telefone = '222'
        with self.assertNumQueries(1):
            person.save(update_fields=['telefone'])
        person.refresh_from_db()
        self.assertEqual((person.usuario_id, person.telefone), (self.operator.pk, '222'))

    def test_coherent_full_save_and_legacy_full_save_are_allowed(self):
        person = criar_pessoa_legada_sem_historico_para_teste(usuario=self.user, **self.fields)
        person.telefone = '333'
        person.save()
        person.refresh_from_db()
        self.assertEqual((person.usuario_id, person.telefone), (self.user.pk, '333'))
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())
        other = get_user_model().objects.create_user(username='g2-coherent-full')
        coherent = criar_pessoa_com_usuario_coerente(usuario=other, operador=self.operator, **self.fields)
        coherent.telefone = '334'
        coherent.save()
        coherent.save(update_fields=['usuario_id'])
        coherent.refresh_from_db()
        self.assertEqual((coherent.usuario_id, coherent.telefone), (other.pk, '334'))
        self.assertEqual(PessoaUsuarioVinculo.objects.filter(pessoa=coherent).count(), 1)

    def test_legacy_direct_change_still_fails(self):
        person = criar_pessoa_legada_sem_historico_para_teste(usuario=self.user, **self.fields)
        with self.assertRaises(EscritaDiretaPessoaUsuario):
            person.usuario = self.operator
            person.save()

    def test_deferred_user_is_not_loaded_or_written_on_regular_save(self):
        person = self.normal()
        for queryset in (Pessoa.objects.only('telefone'), Pessoa.objects.defer('usuario')):
            obj = queryset.get(pk=person.pk)
            self.assertNotIn('usuario_id', obj.__dict__)
            obj.telefone = '444'
            obj.save()
            self.assertNotIn('usuario_id', obj.__dict__)
        person.refresh_from_db()
        self.assertEqual(person.usuario_id, self.user.pk)

    def test_explicit_pk_does_not_bypass_real_row_validation(self):
        person = self.normal()
        with self.assertRaises(EscritaDiretaPessoaUsuario):
            clone = Pessoa(pk=person.pk, usuario=self.operator, **self.fields)
            clone.save()
        with self.assertRaises(EscritaDiretaPessoaUsuario):
            new = Pessoa(pk=900001, usuario=self.operator, **self.fields)
            new.save(force_insert=True)
        self.assertFalse(Pessoa.objects.filter(pk=900001).exists())

    def test_explicit_missing_pk_without_user_can_be_inserted(self):
        person = Pessoa(pk=900002, **self.fields)
        person.save()
        self.assertTrue(Pessoa.objects.filter(pk=person.pk, usuario__isnull=True).exists())

    def test_guard_precedes_photo_side_effects(self):
        person = self.normal()
        person.foto = ContentFile(b'G2 uncommitted photo', name='g2-photo.png')
        with patch('secretaria.models.prepare_pessoa_photo') as materialize:
            with self.assertRaises(EscritaDiretaPessoaUsuario):
                person.usuario_id = self.operator.pk
                person.save()
            materialize.assert_not_called()

    def test_queryset_update_blocks_both_field_names_and_expressions(self):
        person = self.normal()
        for model in (Pessoa, Membro):
            for field in ('usuario', 'usuario_id'):
                for value in (None, self.operator.pk, models.F('usuario_id'),
                              models.Subquery(Pessoa.objects.values('usuario_id')[:1])):
                    with self.subTest(model=model, field=field, value=value), self.assertRaises(EscritaDiretaPessoaUsuario):
                        model.objects.filter(pk=person.pk).update(**{field: value})
        person.refresh_from_db()
        self.assertEqual(person.usuario_id, self.user.pk)

    def test_non_user_queryset_updates_and_bulk_updates_are_allowed(self):
        person = self.normal()
        Pessoa.objects.filter(pk=person.pk).update(telefone='555')
        person.nome = 'Nome G2 atualizado'
        Pessoa.objects.bulk_update([person], ['nome'])
        person.refresh_from_db()
        self.assertEqual((person.usuario_id, person.telefone, person.nome),
                         (self.user.pk, '555', 'Nome G2 atualizado'))

    def test_bulk_update_user_is_blocked_for_proxy_and_model(self):
        person = self.normal()
        for model in (Pessoa, Membro):
            for field in ('usuario', 'usuario_id'):
                with self.subTest(model=model, field=field), self.assertRaises(EscritaDiretaPessoaUsuario):
                    model.objects.bulk_update([person], [field])

    def test_bulk_create_user_is_blocked_before_any_query(self):
        for model in (Pessoa, Membro):
            with self.subTest(model=model), self.assertNumQueries(0), self.assertRaises(EscritaDiretaPessoaUsuario):
                model.objects.bulk_create([model(usuario=self.user, **self.fields)])

    def test_bulk_create_null_is_allowed(self):
        for model in (Pessoa, Membro):
            created = model.objects.bulk_create([model(**self.fields)])
            self.assertIsNone(created[0].usuario_id)
        self.assertEqual(Pessoa.objects.count(), 2)

    def test_bulk_upsert_user_field_is_blocked_even_for_null_input(self):
        for field in ('usuario', 'usuario_id'):
            with self.subTest(field=field), self.assertNumQueries(0), self.assertRaises(EscritaDiretaPessoaUsuario):
                Pessoa.objects.bulk_create([Pessoa(**self.fields)], update_conflicts=True,
                                           update_fields=[field], unique_fields=['chave'])

    def test_bulk_upsert_non_user_field_preserves_existing_projection(self):
        person = self.normal()
        Pessoa.objects.bulk_create(
            [Pessoa(pk=person.pk, telefone='558', **self.fields)],
            update_conflicts=True, update_fields=['telefone'], unique_fields=['chave'],
        )
        person.refresh_from_db()
        self.assertEqual((person.usuario_id, person.telefone), (self.user.pk, '558'))

    def test_get_or_create_creation_with_user_is_blocked(self):
        with self.assertRaises(EscritaDiretaPessoaUsuario):
            Pessoa.objects.get_or_create(nome='G2 get create', defaults={**self.fields, 'usuario': self.user})
        self.assertFalse(Pessoa.objects.exists())

    def test_get_or_create_existing_is_read_and_create_defaults_user_is_blocked(self):
        person = self.normal()
        found, created = Pessoa.objects.get_or_create(pk=person.pk)
        self.assertFalse(created)
        self.assertEqual(found.usuario_id, self.user.pk)
        with self.assertRaises(EscritaDiretaPessoaUsuario):
            Pessoa.objects.update_or_create(pk=900009, defaults={'telefone': '000'},
                                            create_defaults={**self.fields, 'usuario': self.operator})
        self.assertFalse(Pessoa.objects.filter(pk=900009).exists())

    def test_update_or_create_change_with_user_is_blocked(self):
        person = self.normal()
        with self.assertRaises(EscritaDiretaPessoaUsuario):
            Pessoa.objects.update_or_create(pk=person.pk, defaults={'usuario': self.operator})
        Pessoa.objects.update_or_create(pk=person.pk, defaults={'telefone': '666'})
        person.refresh_from_db()
        self.assertEqual((person.usuario_id, person.telefone), (self.user.pk, '666'))

    def test_update_or_create_creation_with_user_is_also_blocked(self):
        with self.assertRaises(EscritaDiretaPessoaUsuario):
            Pessoa.objects.update_or_create(nome='G2 new upsert', defaults={**self.fields, 'usuario': self.user})
        self.assertFalse(Pessoa.objects.exists())

    def test_cas_mismatch_rolls_back_history_and_projection(self):
        from secretaria.services_pessoa_usuario import _atualizar_projecao
        person = self.normal()
        first = PessoaUsuarioVinculo.objects.get(pessoa=person)

        # Preserve the previously observed value for the real compare-and-set.
        def stale_expected(pessoa, usuario_id, instante):
            corrupt_then_compare_person = Pessoa.objects.get(pk=pessoa.pk)
            forcar_divergencia_pessoa_usuario_para_teste(corrupt_then_compare_person, self.operator)
            _atualizar_projecao(pessoa, usuario_id, instante)

        with patch('secretaria.services_pessoa_usuario._atualizar_projecao', side_effect=stale_expected):
            with self.assertRaises(ConflitoAssociacaoUsuario):
                associar_usuario_a_pessoa(person, self.operator, self.operator, 'G2 CAS', first)
        person.refresh_from_db()
        first.refresh_from_db()
        self.assertEqual(person.usuario_id, self.user.pk)
        self.assertIsNone(first.fim)
        self.assertEqual(PessoaUsuarioVinculo.objects.count(), 1)

    def test_raw_deserialization_rejects_model_proxy_user_and_null(self):
        for label in ('secretaria.pessoa', 'secretaria.membro'):
            for user_id in (None, self.user.pk):
                data = [{'model': label, 'pk': 900003, 'fields': {
                    'nome': 'G2 raw', 'igreja': self.fields['igreja'].pk,
                    'tipo_pessoa': self.fields['tipo_pessoa'].pk,
                    'status_pessoa': self.fields['status_pessoa'].pk, 'usuario': user_id,
                }}]
                obj = next(serializers.deserialize('json', json.dumps(data)))
                with self.subTest(label=label, user_id=user_id), self.assertRaises(EscritaDiretaPessoaUsuario):
                    obj.save()
        self.assertFalse(Pessoa.objects.exists())

    def test_raw_null_cannot_erase_existing_projection(self):
        person = self.normal()
        with self.assertRaises(EscritaDiretaPessoaUsuario):
            person.usuario = None
            models.Model.save_base(person, raw=True, using='default')
        person.refresh_from_db()
        self.assertEqual(person.usuario_id, self.user.pk)

    def test_historical_rendered_model_is_not_intercepted(self):
        historical = ProjectState.from_apps(apps).apps.get_model('secretaria', 'Pessoa')
        # Explicit historical model context, not an application write bypass.
        old = historical.objects.create(usuario_id=self.user.pk, nome='G2 historical',
                                        igreja_id=self.fields['igreja'].pk,
                                        tipo_pessoa_id=self.fields['tipo_pessoa'].pk,
                                        status_pessoa_id=self.fields['status_pessoa'].pk)
        models.Model.save_base(old, raw=True, using='default')
        self.assertEqual(Pessoa.objects.get(pk=old.pk).usuario_id, self.user.pk)

    def test_user_deactivation_allowed_but_legacy_current_link_protects_delete(self):
        person = criar_pessoa_legada_sem_historico_para_teste(usuario=self.user, **self.fields)
        self.user.is_active = False
        self.user.save(update_fields=['is_active'])
        user_pk = self.user.pk
        with self.assertRaises(ProtectedError):
            self.user.delete()
        person.refresh_from_db()
        self.assertEqual(person.usuario_id, user_pk)
        self.assertTrue(get_user_model().objects.filter(pk=user_pk, is_active=False).exists())
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())


@skipUnless('secondary' in settings.DATABASES, 'Use core.settings_test_multidb.')
class PessoaUsuarioGuardsMultiDBTests(TestCase):
    databases = {'default', 'secondary'} if 'secondary' in settings.DATABASES else {'default'}
    setUp = multidb_fixtures.PessoaUsuarioMultiDBTests.setUp

    def test_secondary_service_save_and_queryset_guards(self):
        with self.assertNumQueries(0, using='default'):
            link = associar_usuario_a_pessoa(self.person, self.target, self.owner, 'G2 secondary')
            self.person.refresh_from_db()
            self.person.telefone = '777'
            self.person.save()
            self.assertEqual(link._state.db, 'secondary')
            with self.assertRaises(EscritaDiretaPessoaUsuario):
                self.person.usuario = self.other
                self.person.save()
            with self.assertRaises(EscritaDiretaPessoaUsuario):
                Pessoa.objects.using('secondary').filter(pk=self.person.pk).update(usuario=None)
        self.records['default'][0].refresh_from_db()
        self.assertIsNone(self.records['default'][0].usuario_id)

    def test_secondary_special_helper_still_prepares_divergence(self):
        link = associar_usuario_a_pessoa(self.person, self.target, self.owner, 'G2 secondary')
        with self.assertNumQueries(0, using='default'):
            forcar_divergencia_pessoa_usuario_para_teste(self.person, None)
        self.assertIsNone(self.person.usuario_id)
        self.assertEqual(PessoaUsuarioVinculo.objects.using('secondary').get(pk=link.pk).usuario_id, self.target.pk)
