import subprocess
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from tests.support.pessoa_usuario_ast import encontrar_writers_pessoa_usuario


class PessoaUsuarioArchitectureTests(SimpleTestCase):
    def test_repository_has_no_unapproved_direct_writers(self):
        root = Path(settings.BASE_DIR)
        paths = subprocess.check_output(
            ['git', 'ls-files', '--cached', '--others', '--exclude-standard', '*.py'], cwd=root,
        ).decode().splitlines()
        errors = []
        for name in sorted(set(paths)):
            path = root / name
            if not path.is_file():
                continue
            errors.extend((name, line, reason) for line, reason in encontrar_writers_pessoa_usuario(
                path.read_text(encoding='utf-8-sig'), name,
            ))
        self.assertEqual(errors, [], '\n'.join(map(str, errors)))

    def test_detector_covers_direct_assignment_create_update_and_bulk(self):
        snippets = (
            'pessoa.usuario = user',
            'obj.usuario_id = user.pk',
            'Pessoa.objects.create(usuario=user)',
            'Pessoa.objects.filter(pk=1).update(usuario=None)',
            'Pessoa.objects.update(usuario_id=F("usuario_id"))',
            'Pessoa.objects.update(**{"usuario": user})',
            'Pessoa.objects.get_or_create(defaults={"usuario": user})',
            'Pessoa.objects.update_or_create(defaults={"usuario_id": 1})',
            'Pessoa.objects.bulk_update(objs, ["usuario"])',
            'Pessoa.objects.bulk_create([Pessoa(usuario=user)])',
            'Pessoa.objects.bulk_create(objs, update_conflicts=True, update_fields=["usuario_id"])',
            'from secretaria.models import Pessoa as P\np = P.objects.get(pk=1)\np.usuario = user',
            'qs = Pessoa.objects.filter(pk=1)\nqs.update(usuario=user)',
            'models.QuerySet.update(Pessoa.objects.filter(pk=1), usuario_id=1)',
        )
        for source in snippets:
            with self.subTest(source=source):
                self.assertTrue(encontrar_writers_pessoa_usuario(source, 'app/views.py'))

    def test_private_primitive_is_only_allowed_in_central_service(self):
        source = 'Pessoa.objects.using(alias)._update_usuario_projection(pessoa_pk=1)'
        self.assertTrue(encontrar_writers_pessoa_usuario(source, 'other/service.py'))
        self.assertFalse(encontrar_writers_pessoa_usuario(source, 'secretaria/services_pessoa_usuario.py'))
        for alias in ('fn = qs._update_usuario_projection\nfn()',
                      'fn = getattr(qs, "_update_usuario_projection")\nfn()'):
            with self.subTest(alias=alias):
                self.assertTrue(encontrar_writers_pessoa_usuario(alias, 'other/service.py'))

    def test_test_directory_is_not_a_blanket_bypass(self):
        self.assertTrue(encontrar_writers_pessoa_usuario('pessoa.usuario = user', 'tests/test_accidental.py'))
        source = 'with self.assertRaises(EscritaDiretaPessoaUsuario):\n    pessoa.usuario = user\n    pessoa.save()'
        self.assertFalse(encontrar_writers_pessoa_usuario(source, 'tests/test_negative.py'))

    def test_migration_directory_is_not_a_blanket_bypass(self):
        self.assertTrue(encontrar_writers_pessoa_usuario(
            'Pessoa.objects.update(usuario_id=1)', 'secretaria/migrations/9999_accidental.py',
        ))

    def test_product_cannot_import_special_test_support_as_bypass(self):
        source = 'from tests.support.pessoa_usuario import forcar_estado_legado_pessoa_usuario_para_teste'
        self.assertTrue(encontrar_writers_pessoa_usuario(source, 'app/service.py'))
        self.assertFalse(encontrar_writers_pessoa_usuario(source, 'tests/test_deliberate.py'))

    def test_unrelated_user_fields_and_non_user_updates_are_allowed(self):
        source = 'transferencia.usuario = user\nself.usuario = user\nPessoa.objects.update(telefone="1")\nPessoa.objects.bulk_update(objs, ["nome"])'
        self.assertFalse(encontrar_writers_pessoa_usuario(source, 'app/views.py'))
