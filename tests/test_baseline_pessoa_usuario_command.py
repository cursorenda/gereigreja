from tests.support.pessoa_usuario import (
    forcar_divergencia_pessoa_usuario_para_teste,
)
import json
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from django.contrib.auth import get_user_model
from configuracao.models import Ministerio, PerfilUsuario
from contas.tests.test_pastoral_transition import PastoralTransitionFixture
from secretaria.models import Pessoa, PessoaUsuarioVinculo
from secretaria.services_baseline_pessoa_usuario import registrar_baseline_pessoa_usuario


class BaselinePessoaUsuarioCommandTests(PastoralTransitionFixture, TestCase):
    person = PastoralTransitionFixture.person_legacy
    def run_command(self, *args):
        output = StringIO()
        call_command('baseline_pessoa_usuario', *args, stdout=output)
        return output.getvalue()

    def apply_args(self, operator=None):
        return ('--pessoa-id', str(self.pessoa.pk), '--apply', '--operador-id', str(operator or self.owner.pk), '--motivo', 'Observação deliberada')

    def test_default_dry_run_no_database_changes(self):
        before = Pessoa.objects.values().get(pk=self.pessoa.pk)
        output = self.run_command('--pessoa-id', str(self.pessoa.pk))
        self.assertIn('READY', output)
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())
        self.assertEqual(Pessoa.objects.values().get(pk=self.pessoa.pk), before)

    def test_scope_required_in_dry_run_and_apply(self):
        for args in ((), ('--apply', '--operador-id', str(self.owner.pk), '--motivo', 'Deliberado')):
            with self.subTest(args=args), self.assertRaises(CommandError):
                self.run_command(*args)

    def test_json_contains_only_technical_identifiers_and_classification(self):
        raw = self.run_command('--pessoa-id', str(self.pessoa.pk), '--format', 'json')
        result = json.loads(raw)
        self.assertEqual(set(result), {'pessoa_id', 'usuario_id', 'estado', 'acao_proposta', 'motivo_conflito',
                                       'authorization_evaluated', 'authorization_status'})
        self.assertEqual((result['pessoa_id'], result['usuario_id']), (self.pessoa.pk, self.user.pk))
        for private in (self.pessoa.nome, self.user.username, self.user.email):
            self.assertNotIn(private, raw)

    def test_existing_history_reported_without_changes(self):
        registrar_baseline_pessoa_usuario(self.pessoa, self.owner, 'Inicial')
        output = self.run_command('--pessoa-id', str(self.pessoa.pk))
        self.assertIn('ALREADY_HAS_HISTORY', output)
        self.assertEqual(PessoaUsuarioVinculo.objects.count(), 1)

    def test_projection_conflict_reported(self):
        registrar_baseline_pessoa_usuario(self.pessoa, self.owner, 'Inicial')
        forcar_divergencia_pessoa_usuario_para_teste(Pessoa.objects.get(pk=self.pessoa.pk), usuario=None)
        output = self.run_command('--pessoa-id', str(self.pessoa.pk))
        self.assertIn('PROJECTION_CONFLICT', output)

    def test_apply_records_baseline_in_test_database(self):
        result = json.loads(self.run_command(*self.apply_args(), '--format', 'json'))
        self.assertEqual(result['estado'], 'BASELINE_RECORDED')
        link = PessoaUsuarioVinculo.objects.get()
        self.assertEqual((link.usuario_id, link.origem, link.criado_por_id), (self.user.pk, 'BASELINE', self.owner.pk))

    def test_invalid_or_unauthorized_operator_rejected(self):
        for operator in (999999, self.user.pk):
            with self.subTest(operator=operator), self.assertRaises(CommandError):
                self.run_command(*self.apply_args(operator))
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())

    def test_apply_requires_reason_and_operator(self):
        for args in (('--apply',), ('--apply', '--operador-id', str(self.owner.pk)), ('--apply', '--motivo', 'Motivo'), ('--apply', '--operador-id', str(self.owner.pk), '--motivo', '  ')):
            with self.subTest(args=args), self.assertRaises(CommandError):
                self.run_command('--pessoa-id', str(self.pessoa.pk), *args)
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())

    def test_apply_rejects_existing_history(self):
        self.run_command(*self.apply_args())
        with self.assertRaises(CommandError):
            self.run_command(*self.apply_args())
        self.assertEqual(PessoaUsuarioVinculo.objects.count(), 1)

    def test_unknown_person_rejected(self):
        with self.assertRaises(CommandError):
            self.run_command('--pessoa-id', '999999')

    def test_null_person_baseline_is_individual(self):
        selected, unselected = self.person(), self.person()
        self.assertIn('NO_USER', self.run_command('--pessoa-id', str(selected.pk)))
        self.run_command('--pessoa-id', str(selected.pk), '--apply', '--operador-id', str(self.owner.pk), '--motivo', 'Incorporação individual')
        self.assertIsNone(PessoaUsuarioVinculo.objects.get(pessoa=selected).usuario_id)
        self.assertFalse(PessoaUsuarioVinculo.objects.filter(pessoa=unselected).exists())

    def test_foreign_owner_denied_in_dry_run_and_apply(self):
        operator = get_user_model().objects.create_user(username='baseline-cli-foreign-owner')
        Ministerio.objects.create(nome_fantasia='CLI Ministério B', administrador_principal=operator, ativo=True)
        PerfilUsuario.objects.create(user=operator, ministerio=self.ministerio)
        for apply in (False, True):
            output = StringIO()
            args = ['--pessoa-id', str(self.pessoa.pk), '--operador-id', str(operator.pk)]
            if apply:
                args += ['--apply', '--motivo', 'Regressão CLI P1']
            with self.subTest(apply=apply), self.assertRaises(CommandError):
                call_command('baseline_pessoa_usuario', *args, stdout=output)
            self.assertNotIn('READY', output.getvalue())
            self.assertFalse(PessoaUsuarioVinculo.objects.exists())

    def test_authorized_owner_dry_run_does_not_write(self):
        before = Pessoa.objects.values().get(pk=self.pessoa.pk)
        output = self.run_command('--pessoa-id', str(self.pessoa.pk), '--operador-id', str(self.owner.pk))
        self.assertIn('READY', output)
        self.assertEqual(Pessoa.objects.values().get(pk=self.pessoa.pk), before)
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())

    def test_unknown_operator_dry_run_rejected(self):
        with self.assertRaises(CommandError):
            self.run_command('--pessoa-id', str(self.pessoa.pk), '--operador-id', '999999')
        self.assertFalse(PessoaUsuarioVinculo.objects.exists())


class BaselineOutputP2Tests(PastoralTransitionFixture, TestCase):
    person = PastoralTransitionFixture.person_legacy
    def dry_run(self, *, operator=False, fmt='json'):
        models = (Pessoa, PessoaUsuarioVinculo, get_user_model(), get_user_model().groups.through,
                  PerfilUsuario, PerfilUsuario.igrejas_permitidas.through)
        before = [list(model.objects.order_by('pk').values()) for model in models]
        output = StringIO()
        args = ['--pessoa-id', str(self.pessoa.pk), '--format', fmt]
        if operator:
            args += ['--operador-id', str(self.owner.pk)]
        call_command('baseline_pessoa_usuario', *args, stdout=output)
        self.assertEqual([list(model.objects.order_by('pk').values()) for model in models], before)
        return output.getvalue()

    def test_json_without_operator_is_factual_and_not_authorized(self):
        result = json.loads(self.dry_run())
        self.assertEqual(result['estado'], 'READY')
        self.assertEqual(result['acao_proposta'], 'REGISTER_BASELINE')
        self.assertIs(result['authorization_evaluated'], False)
        self.assertEqual(result['authorization_status'], 'NOT_EVALUATED')

    def test_json_with_validated_operator_separates_authorization(self):
        result = json.loads(self.dry_run(operator=True))
        self.assertEqual(result['estado'], 'READY')
        self.assertEqual(result['acao_proposta'], 'REGISTER_BASELINE')
        self.assertIs(result['authorization_evaluated'], True)
        self.assertEqual(result['authorization_status'], 'AUTHORIZED')

    def test_human_without_operator_explicitly_not_evaluated(self):
        output = self.dry_run(fmt='human')
        self.assertIn('Autorização do operador: NÃO AVALIADA (dry-run factual).', output)
        self.assertIn('authorization_evaluated=false', output)
        self.assertIn('authorization_status="NOT_EVALUATED"', output)
        self.assertNotIn('VALIDADA', output)

    def test_human_with_operator_explicitly_validated(self):
        output = self.dry_run(operator=True, fmt='human')
        self.assertIn('Autorização do operador: VALIDADA (dry-run).', output)
        self.assertIn('authorization_evaluated=true', output)
        self.assertIn('authorization_status="AUTHORIZED"', output)
        self.assertNotIn('NÃO AVALIADA', output)

    def test_outputs_differ_while_factual_classification_stays_equal(self):
        factual = json.loads(self.dry_run())
        validated = json.loads(self.dry_run(operator=True))
        self.assertNotEqual(factual, validated)
        self.assertEqual(
            {key: value for key, value in factual.items() if not key.startswith('authorization_')},
            {key: value for key, value in validated.items() if not key.startswith('authorization_')},
        )
        self.assertNotEqual(self.dry_run(fmt='human'), self.dry_run(operator=True, fmt='human'))
