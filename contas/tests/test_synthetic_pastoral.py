"""Builders gerenciados: provas explícitas, idempotência e rejeição de divergências."""
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase

from contas.contexto_atuacao import resolver_contextos_atuacao
from contas.services_pastoral_authority import decidir_autoridade_pastoral
from contas.tests.test_services_contextos import contratar_dataset_local_para_teste
from configuracao.models import AssinaturaMinisterio, Ministerio
from secretaria.management.commands.popular_ambiente_local import preparar_ambiente_local
from secretaria.management.commands.popular_contextos_qa_local import preparar_qa_local
from secretaria.models import (Pessoa, PessoaUsuarioVinculo, ReconciliacaoPastoralIdentidade,
                              ReconciliacaoPastoralIgreja, ResponsabilidadePastoral)
from secretaria.services_pessoa_usuario import associar_usuario_a_pessoa, desvincular_usuario_da_pessoa
from secretaria.services_reconciliacao_pastoral import registrar_reconciliacao_identidade, registrar_reconciliacao_igreja
from secretaria.services_responsabilidade_pastoral import encerrar_responsabilidade_pastoral


def sem_fallback():
    return patch('contas.contexto_atuacao.resolver_contextos_pastorais_legados',
                 side_effect=AssertionError('Builder não pode consultar fallback.'))


class SyntheticPastoralBuildersTests(TestCase):
    def build(self):
        call_command('popular_demo', settings='core.settings_test', stdout=StringIO())
        preparar_ambiente_local(password='isolated-test-only', permitir_settings_test=True)
        ministry = Ministerio.objects.get(administrador_principal__username='admin_ministerio_local')
        if not AssinaturaMinisterio.objects.filter(ministerio=ministry).exists():
            contratar_dataset_local_para_teste(ministry)
        preparar_qa_local(password='isolated-test-only', permitir_settings_test=True)

    def snapshot(self):
        return [list(m.objects.order_by('pk').values()) for m in (
            PessoaUsuarioVinculo, ReconciliacaoPastoralIdentidade,
            ReconciliacaoPastoralIgreja, ResponsabilidadePastoral)]

    def seed(self):
        user = get_user_model().objects.get(username='pastor_local_teste')
        person = Pessoa.objects.get(usuario=user)
        return person, person.igreja.ministerio.administrador_principal

    def test_fresh_and_rerun_without_fallback_preserve_exact_generations(self):
        with sem_fallback():
            self.build()
            for name, count, pastoral in [('acesso_demonstracao', 8, True),
                                          ('pastor_local_teste', 1, True), ('qa_contextos_local', 11, False)]:
                user = get_user_model().objects.get(username=name)
                contexts = resolver_contextos_atuacao(user)
                self.assertEqual(len(contexts), count)
                self.assertEqual(any(c.tipo == 'pastor-local' for c in contexts), pastoral)
                if pastoral:
                    church = Pessoa.objects.get(usuario=user).igreja
                    self.assertEqual(decidir_autoridade_pastoral(user, [church])[church.pk].source, 'EXPLICIT_RECONCILED')
                else:
                    self.assertFalse(ResponsabilidadePastoral.objects.filter(pessoa__usuario=user).exists())
            before = self.snapshot()
            self.build()
            self.assertEqual(before, self.snapshot())

    def test_identity_conflict_and_suspension_are_not_repaired(self):
        self.build()
        person, owner = self.seed()
        for state in ['CONFLICT', 'SUSPENDED']:
            registrar_reconciliacao_identidade(pessoa=person, estado=state,
                revisado_por=owner, motivo='Decisão deliberada do teste.')
            before = self.snapshot()
            with self.assertRaises(ValidationError):
                preparar_ambiente_local(password='isolated-test-only', permitir_settings_test=True)
            self.assertEqual(before, self.snapshot())

    def test_identity_aba_is_not_reconciled_by_rerun(self):
        self.build()
        person, owner = self.seed()
        user = person.usuario
        current = PessoaUsuarioVinculo.objects.get(pessoa=person, fim__isnull=True)
        ended = desvincular_usuario_da_pessoa(person, owner, 'Teste ABA', current)
        associar_usuario_a_pessoa(person, user, owner, 'Teste ABA retorno', ended)
        before = self.snapshot()
        with self.assertRaises(ValidationError):
            preparar_ambiente_local(password='isolated-test-only', permitir_settings_test=True)
        self.assertEqual(before, self.snapshot())

    def test_church_conflict_and_suspension_are_not_repaired(self):
        self.build()
        person, owner = self.seed()
        for state in ['CONFLICT', 'SUSPENDED']:
            registrar_reconciliacao_igreja(igreja=person.igreja, estado=state,
                revisado_por=owner, motivo='Decisão deliberada do teste.')
            before = self.snapshot()
            with self.assertRaises(ValidationError):
                preparar_ambiente_local(password='isolated-test-only', permitir_settings_test=True)
            self.assertEqual(before, self.snapshot())

    def test_ended_pastoral_generation_is_not_recreated_by_rerun(self):
        self.build()
        person, owner = self.seed()
        responsibility = ResponsabilidadePastoral.objects.get(pessoa=person, data_fim__isnull=True)
        encerrar_responsabilidade_pastoral(responsabilidade=responsibility, usuario=owner)
        before = self.snapshot()
        with self.assertRaises(ValidationError):
            preparar_ambiente_local(password='isolated-test-only', permitir_settings_test=True)
        self.assertEqual(before, self.snapshot())

    def test_stale_managed_identity_instance_cannot_provision_another_username(self):
        from contas.services_contextos import preparar_pastorado_sintetico
        self.build()
        person, owner = self.seed()
        person.usuario  # Relação em cache anterior à mudança persistida.
        get_user_model().objects.filter(pk=person.usuario_id).update(username='unmanaged-fixture')
        before = self.snapshot()
        with self.assertRaises(ValidationError):
            preparar_pastorado_sintetico(pessoa=person, igreja=person.igreja,
                                        operador=owner, dataset='local-seed')
        self.assertEqual(before, self.snapshot())

    def test_stale_active_operator_instance_is_revalidated(self):
        from contas.services_contextos import preparar_pastorado_sintetico
        self.build()
        person, owner = self.seed()
        get_user_model().objects.filter(pk=owner.pk).update(is_active=False)
        before = self.snapshot()
        with self.assertRaises(ValidationError):
            preparar_pastorado_sintetico(pessoa=person, igreja=person.igreja,
                                        operador=owner, dataset='local-seed')
        self.assertEqual(before, self.snapshot())
