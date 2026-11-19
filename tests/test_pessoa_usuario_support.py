from unittest import skipUnless

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase

from configuracao.models import Igreja, Ministerio
from secretaria.models import Pessoa, PessoaUsuarioVinculo, StatusPessoa, TipoPessoa
from tests import test_pessoa_usuario_multidb as multidb_fixtures
from tests.support.pessoa_usuario import (
    associar_pessoa_usuario_coerente, criar_pessoa_com_usuario_coerente,
    criar_pessoa_legada_sem_historico_para_teste,
    forcar_divergencia_pessoa_usuario_para_teste,
    forcar_estado_legado_pessoa_usuario_para_teste,
    operador_tecnico_pessoa_usuario_para_teste,
)


class PessoaUsuarioSupportTests(TestCase):
    def setUp(self):
        self.operator = operador_tecnico_pessoa_usuario_para_teste(using='default')
        self.user = get_user_model().objects.create_user(username='g1-beneficiary')
        ministry = Ministerio.objects.create(nome_fantasia='G1 ministry', administrador_principal=self.operator)
        church = Igreja.objects.create(nome_igreja='G1 church', ministerio=ministry)
        self.fields = dict(igreja=church, nome='G1 pessoa',
                           tipo_pessoa=TipoPessoa.objects.create(nome='G1 tipo'),
                           status_pessoa=StatusPessoa.objects.create(nome='G1 status'))

    def normal(self):
        return criar_pessoa_com_usuario_coerente(usuario=self.user, operador=self.operator, **self.fields)

    def test_normal_prepares_real_generation_with_explicit_technical_actor(self):
        person = self.normal()
        link = PessoaUsuarioVinculo.objects.get(pessoa=person)
        self.assertEqual((person.usuario_id, link.usuario_id, link.criado_por_id, link.revisao),
                         (self.user.pk, self.user.pk, self.operator.pk, 1))
        self.assertEqual(link.origem, 'MAINTENANCE')
        self.assertFalse(self.operator.has_usable_password())
        self.assertFalse(self.operator.groups.exists())
        self.assertFalse(self.operator.user_permissions.exists())
        self.assertFalse(self.operator.is_staff)

    def test_coherent_transition_is_idempotent_and_unlink_is_audited(self):
        person = self.normal()
        first = associar_pessoa_usuario_coerente(person, self.user, operador=self.operator)
        self.assertEqual(PessoaUsuarioVinculo.objects.count(), 1)
        second = associar_pessoa_usuario_coerente(person, None, operador=self.operator)
        self.assertEqual(second.revisao, first.revisao + 1)
        self.assertIsNone(person.usuario_id)

    def test_null_fixture_does_not_fabricate_history(self):
        person = criar_pessoa_com_usuario_coerente(operador=self.operator, **self.fields)
        self.assertIsNone(person.usuario_id)
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())

    def test_user_id_cannot_bypass_central_association_through_kwargs(self):
        before = Pessoa.objects.count()
        with self.assertRaises(ValidationError):
            criar_pessoa_com_usuario_coerente(
                usuario_id=self.user.pk, operador=self.operator, **self.fields,
            )
        self.assertEqual(Pessoa.objects.count(), before)

    def test_legacy_helper_preserves_absence_of_history(self):
        person = criar_pessoa_legada_sem_historico_para_teste(usuario=self.user, **self.fields)
        self.assertEqual(person.usuario_id, self.user.pk)
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())
        with self.assertRaises(ValidationError):
            associar_pessoa_usuario_coerente(person, self.user, operador=self.operator)
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())

    def test_legacy_helper_refuses_to_erase_existing_history(self):
        person = self.normal()
        with self.assertRaises(ValidationError):
            forcar_estado_legado_pessoa_usuario_para_teste(person, None)
        person.refresh_from_db()
        self.assertEqual(person.usuario_id, self.user.pk)

    def test_corruption_helper_explicitly_preserves_conflicting_history(self):
        person = self.normal()
        forcar_divergencia_pessoa_usuario_para_teste(person, None)
        self.assertIsNone(person.usuario_id)
        self.assertEqual(PessoaUsuarioVinculo.objects.get(pessoa=person).usuario_id, self.user.pk)

    def test_corruption_helper_requires_existing_history(self):
        person = criar_pessoa_legada_sem_historico_para_teste(**self.fields)
        with self.assertRaises(ValidationError):
            forcar_divergencia_pessoa_usuario_para_teste(person, self.user)

    def test_failed_normal_creation_does_not_leave_orphan(self):
        self.normal()
        before = Pessoa.objects.count()
        with self.assertRaises(ValidationError):
            self.normal()
        self.assertEqual(Pessoa.objects.count(), before)

    def test_technical_operator_is_reused_without_granting_roles(self):
        self.assertEqual(operador_tecnico_pessoa_usuario_para_teste(using='default').pk, self.operator.pk)
        self.assertFalse(hasattr(self.operator, 'perfil'))


@skipUnless('secondary' in settings.DATABASES, 'Use core.settings_test_multidb.')
class PessoaUsuarioSupportMultiDBTests(TestCase):
    databases = {'default', 'secondary'} if 'secondary' in settings.DATABASES else {'default'}
    setUp = multidb_fixtures.PessoaUsuarioMultiDBTests.setUp

    def test_normal_helper_uses_secondary_without_default_queries(self):
        with self.assertNumQueries(0, using='default'):
            link = associar_pessoa_usuario_coerente(self.person, self.target, operador=self.owner)
            self.assertEqual(link._state.db, 'secondary')
            self.assertEqual(self.person.usuario_id, self.target.pk)

    def test_helpers_reject_bare_ids_even_when_pk_exists_in_both_aliases(self):
        for operation in (
            lambda: associar_pessoa_usuario_coerente(self.person, self.records['default'][1].pk, operador=self.owner),
            lambda: forcar_estado_legado_pessoa_usuario_para_teste(self.person, self.records['default'][1].pk),
        ):
            with self.subTest(operation=operation), self.assertRaises(ValidationError):
                operation()
        self.person.refresh_from_db()
        self.assertIsNone(self.person.usuario_id)

    def test_special_helper_rejects_cross_db_object_with_coincident_pk(self):
        with self.assertRaises(ValidationError):
            forcar_estado_legado_pessoa_usuario_para_teste(self.person, self.records['default'][1])
        self.person.refresh_from_db()
        self.assertIsNone(self.person.usuario_id)

    def test_null_creation_also_rejects_cross_db_operator(self):
        before = Pessoa.objects.using('secondary').count()
        with self.assertRaises(ValidationError):
            criar_pessoa_com_usuario_coerente(
                operador=self.records['default'][2], using='secondary',
                igreja=self.person.igreja, nome='G1 operador incompatível',
                tipo_pessoa=self.person.tipo_pessoa, status_pessoa=self.person.status_pessoa,
            )
        self.assertEqual(Pessoa.objects.using('secondary').count(), before)

    def test_creation_rejects_cross_db_target_and_rolls_back_person(self):
        before = Pessoa.objects.using('secondary').count()
        with self.assertRaises(ValidationError):
            criar_pessoa_com_usuario_coerente(
                usuario=self.records['default'][1], operador=self.owner, using='secondary',
                igreja=self.person.igreja, nome='G1 cross-db',
                tipo_pessoa=self.person.tipo_pessoa, status_pessoa=self.person.status_pessoa,
            )
        self.assertEqual(Pessoa.objects.using('secondary').count(), before)
