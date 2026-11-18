import json
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command, CommandError
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from configuracao.models import Ministerio, PerfilUsuario
from secretaria.models import Pessoa, ResponsabilidadePastoral
from contas.tests.test_pastoral_transition import PastoralTransitionFixture


class AuditPastoralResponsibilitiesTests(PastoralTransitionFixture, TestCase):
    def run_command(self, **kwargs):
        output = StringIO()
        call_command('audit_pastoral_responsibilities', ministerio_id=self.ministerio.pk, stdout=output, **kwargs)
        return output.getvalue()

    def prepare_report(self):
        self.legacy(self.a)
        self.designate()
        conflict = get_user_model().objects.create_user(username='conflict-login')
        PerfilUsuario.objects.create(user=conflict, ministerio=self.ministerio)
        person = self.person(conflict)
        self.legacy(self.c, user=conflict)
        self.designate(self.b, person)
        orphan = self.person()
        self.designate(self.c, orphan)
        return orphan

    def test_unknown_ministry_is_command_error(self):
        with self.assertRaisesMessage(CommandError, 'Ministério inexistente'):
            call_command('audit_pastoral_responsibilities', ministerio_id=999999, stdout=StringIO())

    def test_ministry_scope_is_required(self):
        with self.assertRaises(CommandError):
            call_command('audit_pastoral_responsibilities', stdout=StringIO())

    def test_json_report_and_summary(self):
        orphan = self.prepare_report()
        report = json.loads(self.run_command(format='json'))
        self.assertEqual(report['summary'], {
            'TOTAL': 4, 'MATCH': 1, 'CONFLICT': 1, 'NO_PERSON': 1, 'NO_USER': 1,
            'EMPTY': 0, 'LEGACY_ONLY': 0, 'EXPLICIT_ONLY': 0,
        })
        row = next(r for r in report['identities'] if r['pessoa_id'] == orphan.pk)
        self.assertIsNone(row['user_id'])
        self.assertEqual(row['classification'], 'NO_USER')
        self.assertEqual(report['ministerio_id'], self.ministerio.pk)

    def test_human_output_uses_technical_ids_without_pii(self):
        self.prepare_report()
        text = self.run_command()
        for expected in ('user_id=', 'pessoa_id=', 'reason_codes=', 'SUMMARY TOTAL=4', 'MATCH=1', 'CONFLICT=1'):
            self.assertIn(expected, text)
        for private in (self.pessoa.nome, self.user.email, self.user.username, self.ministerio.nome_fantasia):
            self.assertNotIn(private, text)

    def test_command_is_read_only_including_memberships(self):
        self.prepare_report()
        models = (
            get_user_model(), Pessoa, PerfilUsuario, ResponsabilidadePastoral, Group,
            get_user_model().groups.through, PerfilUsuario.igrejas_permitidas.through,
        )
        before = [list(model.objects.order_by('pk').values()) for model in models]
        with CaptureQueriesContext(connection) as queries:
            self.run_command(format='json')
        after = [list(model.objects.order_by('pk').values()) for model in models]
        self.assertEqual(before, after)
        self.assertTrue(all(q['sql'].lstrip().upper().startswith('SELECT') for q in queries))

    def test_other_tenant_is_not_audited(self):
        other = get_user_model().objects.create_user(username='foreign-audit')
        ministry = Ministerio.objects.create(nome_fantasia='Foreign audit', administrador_principal=other)
        PerfilUsuario.objects.create(user=other, ministerio=ministry)
        ids = [r['user_id'] for r in json.loads(self.run_command(format='json'))['identities']]
        self.assertNotIn(other.pk, ids)

    def test_no_user_with_only_closed_history_remains_auditable(self):
        from secretaria.services_responsabilidade_pastoral import encerrar_responsabilidade_pastoral

        orphan = self.person()
        record = self.designate(self.b, orphan)
        encerrar_responsabilidade_pastoral(responsabilidade=record, usuario=self.owner)
        row = next(r for r in json.loads(self.run_command(format='json'))['identities'] if r['pessoa_id'] == orphan.pk)
        self.assertEqual(row['classification'], 'NO_USER')
        self.assertEqual(row['explicit_active_church_ids'], [])
        self.assertEqual(row['closed_responsibility_ids'], [record.pk])

    def test_unexpected_errors_are_not_hidden_in_success_report(self):
        with patch('contas.management.commands.audit_pastoral_responsibilities.auditar_fontes_pastorais', side_effect=RuntimeError('broken')):
            with self.assertRaisesMessage(RuntimeError, 'broken'):
                self.run_command()
