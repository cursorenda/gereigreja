from tests.support.pessoa_usuario import (
    associar_pessoa_usuario_coerente,
    criar_pessoa_com_usuario_coerente,
    criar_pessoa_legada_sem_historico_para_teste,
    operador_tecnico_pessoa_usuario_para_teste,
)
from dataclasses import FrozenInstanceError, asdict
from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from configuracao.models import Igreja, Ministerio, PerfilUsuario
from contas.constants import PASTOR_LOCAL, PASTOR_REGIONAL, ADMIN_MINISTERIO
from contas.contexto_atuacao import resolver_contextos_atuacao, resolver_contextos_pastorais_legados
from contas.services_pastoral_transition import comparar_fontes_pastorais, auditar_fontes_pastorais
from secretaria.models import Pessoa, ResponsabilidadePastoral, StatusPessoa, TipoPessoa
from secretaria.services_responsabilidade_pastoral import (
    designar_responsavel_pastoral, encerrar_responsabilidade_pastoral,
)


class PastoralTransitionFixture:
    def setUp(self):
        super().setUp()
        self.owner = get_user_model().objects.create_user(username='transition-owner')
        self.user = get_user_model().objects.create_user(username='transition-login', email='private@example.invalid')
        self.ministerio = Ministerio.objects.create(nome_fantasia='Transition', administrador_principal=self.owner, ativo=True)
        self.churches = [Igreja.objects.create(nome_igreja=f'Transition {i}', ministerio=self.ministerio) for i in range(3)]
        self.a, self.b, self.c = self.churches
        self.perfil = PerfilUsuario.objects.create(user=self.user, ministerio=self.ministerio)
        self.tipo = TipoPessoa.objects.create(nome='Transition tipo')
        self.status = StatusPessoa.objects.create(nome='Transition status')
        self.pessoa = self.person(self.user)
        # Somente disponibilidade comercial é isolada; resolver, escopo e
        # policy pastoral continuam reais.
        self.module = self.enterContext(patch('contas.page_permissions.usuario_pode_usar_modulo', return_value=True))

    def person(self, user=None, church=None):
        return criar_pessoa_com_usuario_coerente(usuario=user, igreja=church or self.a, nome='Nome privado não imprimir', tipo_pessoa=self.tipo, status_pessoa=self.status, modelo=Pessoa, operador=self.owner)

    def person_legacy(self, user=None, church=None):
        """Estado sem histórico necessário aos testes de baseline/serviço/W1."""
        return criar_pessoa_legada_sem_historico_para_teste(
            usuario=user, igreja=church or self.a, nome='Nome privado não imprimir',
            tipo_pessoa=self.tipo, status_pessoa=self.status,
        )

    def legacy(self, *churches, user=None, role=PASTOR_LOCAL):
        user = user or self.user
        user.groups.add(Group.objects.get_or_create(name=role)[0])
        user.perfil.igrejas_permitidas.set(churches)

    def designate(self, church=None, person=None):
        return designar_responsavel_pastoral(
            pessoa=person or self.pessoa, igreja=church or self.a,
            usuario=self.owner, data_inicio=date(2026, 1, 1),
        )

    def compare(self, user=None, ministry=None):
        return comparar_fontes_pastorais(user or self.user, ministry or self.ministerio)


class PastoralTransitionComparatorTests(PastoralTransitionFixture, TestCase):
    def test_match(self):
        self.legacy(self.a)
        self.designate()
        result = self.compare()
        self.assertEqual(result.classification, 'MATCH')
        self.assertEqual(result.common_church_ids, (self.a.pk,))
        self.assertEqual(result.legacy_only_church_ids, ())
        self.assertEqual(result.explicit_only_church_ids, ())

    def test_legacy_only(self):
        self.legacy(self.a)
        result = self.compare()
        self.assertEqual(result.classification, 'LEGACY_ONLY')
        self.assertEqual(result.legacy_church_ids, (self.a.pk,))
        self.assertEqual(result.explicit_active_church_ids, ())

    def test_explicit_only_without_group_or_allowed_church(self):
        self.designate()
        result = self.compare()
        self.assertEqual(result.classification, 'EXPLICIT_ONLY')
        self.assertEqual(result.explicit_active_church_ids, (self.a.pk,))
        self.assertEqual(resolver_contextos_atuacao(self.user), ())

    def test_conflict_disjoint_churches(self):
        self.legacy(self.a)
        self.designate(self.b)
        result = self.compare()
        self.assertEqual(result.classification, 'CONFLICT')
        self.assertEqual(result.legacy_only_church_ids, (self.a.pk,))
        self.assertEqual(result.explicit_only_church_ids, (self.b.pk,))
        self.assertEqual(result.common_church_ids, ())

    def test_conflict_subset_keeps_both_sources_without_union(self):
        self.legacy(self.c, self.a, self.b)
        self.designate()
        result = self.compare()
        self.assertEqual(result.classification, 'CONFLICT')
        self.assertEqual(result.legacy_church_ids, tuple(sorted(c.pk for c in self.churches)))
        self.assertEqual(result.explicit_active_church_ids, (self.a.pk,))
        self.assertEqual(result.legacy_only_church_ids, (self.b.pk, self.c.pk))
        self.assertIn('SOURCE_SETS_DIFFER', result.reason_codes)

    def test_no_person_keeps_legacy_visible(self):
        user = get_user_model().objects.create_user(username='transition-no-person')
        PerfilUsuario.objects.create(user=user, ministerio=self.ministerio)
        self.legacy(self.a, user=user)
        result = self.compare(user)
        self.assertEqual(result.classification, 'NO_PERSON')
        self.assertIsNone(result.pessoa_id)
        self.assertEqual(result.legacy_church_ids, (self.a.pk,))

    def test_empty_does_not_infer_from_person_church_or_legacy_text(self):
        self.a.pastor_local = self.pessoa.nome
        self.a.pastor_regional = self.pessoa.nome
        self.a.save(update_fields=['pastor_local', 'pastor_regional'])
        result = self.compare()
        self.assertEqual(result.classification, 'EMPTY')
        self.assertEqual(result.explicit_active_church_ids, ())

    def test_closed_is_history_not_active_and_legacy_is_preserved(self):
        self.legacy(self.a)
        original = resolver_contextos_pastorais_legados(self.user)
        record = self.designate()
        self.assertEqual(self.compare().classification, 'MATCH')
        encerrar_responsabilidade_pastoral(responsabilidade=record, usuario=self.owner)
        result = self.compare()
        self.assertEqual(result.classification, 'LEGACY_ONLY')
        self.assertEqual(result.closed_responsibility_ids, (record.pk,))
        self.assertEqual(result.explicit_active_church_ids, ())
        self.assertEqual(resolver_contextos_pastorais_legados(self.user), original)

    def test_conflicting_explicit_does_not_change_returned_contexts(self):
        self.legacy(self.a)
        original = resolver_contextos_pastorais_legados(self.user)
        self.designate(self.b)
        self.assertEqual(self.compare().classification, 'CONFLICT')
        self.assertEqual(resolver_contextos_pastorais_legados(self.user), original)

    def test_cross_tenant_incoherence_is_excluded(self):
        record = self.designate()
        owner = get_user_model().objects.create_user(username='foreign-owner')
        ministry = Ministerio.objects.create(nome_fantasia='Foreign', administrador_principal=owner)
        foreign = Igreja.objects.create(nome_igreja='Foreign branch', ministerio=ministry)
        Pessoa.objects.filter(pk=self.pessoa.pk).update(igreja=foreign)
        result = self.compare()
        self.assertEqual(result.explicit_active_church_ids, ())
        self.assertIn('PERSON_TENANT_MISMATCH', result.reason_codes)
        self.assertTrue(ResponsabilidadePastoral.objects.filter(pk=record.pk).exists())

    def test_other_ministry_never_leaks_church_ids(self):
        self.legacy(self.a)
        self.designate()
        ministry = Ministerio.objects.create(nome_fantasia='Other query', administrador_principal=self.owner)
        result = self.compare(ministry=ministry)
        self.assertEqual(result.legacy_church_ids, ())
        self.assertEqual(result.explicit_active_church_ids, ())
        self.assertEqual(result.closed_responsibility_ids, ())

    def test_no_user_is_domain_only_and_never_attached_to_login(self):
        orphan = self.person()
        self.designate(self.b, orphan)
        rows = auditar_fontes_pastorais(self.ministerio)
        row = next(r for r in rows if r.pessoa_id == orphan.pk)
        self.assertEqual(row.classification, 'NO_USER')
        self.assertIsNone(row.user_id)
        self.assertEqual(row.explicit_active_church_ids, (self.b.pk,))
        self.assertEqual(self.compare().explicit_active_church_ids, ())
        self.assertEqual(resolver_contextos_atuacao(self.user), ())

    def test_regional_does_not_expand_descendants(self):
        self.legacy(self.a, role=PASTOR_REGIONAL)
        self.b.igreja_superior = self.a
        self.b.save(update_fields=['igreja_superior'])
        self.designate()
        self.assertEqual(self.compare().explicit_active_church_ids, (self.a.pk,))
        self.assertEqual(self.compare().legacy_church_ids, ())

    def test_president_does_not_expand_descendants(self):
        associar_pessoa_usuario_coerente(self.pessoa, self.owner, operador=operador_tecnico_pessoa_usuario_para_teste(using=(self.pessoa)._state.db))
        self.owner.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        PerfilUsuario.objects.create(user=self.owner, ministerio=self.ministerio)
        self.designate()
        self.assertEqual(self.compare(self.owner).explicit_active_church_ids, (self.a.pk,))
        self.assertEqual(self.compare(self.owner).legacy_church_ids, ())

    def test_inactive_user_is_reloaded_instead_of_trusting_stale_instance(self):
        self.legacy(self.a)
        self.designate()
        get_user_model().objects.filter(pk=self.user.pk).update(is_active=False)
        result = self.compare()
        self.assertEqual(result.classification, 'EMPTY')
        self.assertEqual(result.explicit_active_church_ids, ())
        self.assertIn('USER_INACTIVE', result.reason_codes)

    def test_current_user_association_is_reloaded(self):
        self.designate()
        self.compare()  # Populate any caller-side relations before rebinding.
        new = get_user_model().objects.create_user(username='new-pastoral-login')
        associar_pessoa_usuario_coerente(Pessoa.objects.get(pk=self.pessoa.pk), new, operador=operador_tecnico_pessoa_usuario_para_teste(using=(Pessoa.objects.get(pk=self.pessoa.pk))._state.db))
        self.assertEqual(self.compare().classification, 'NO_PERSON')
        self.assertEqual(self.compare(new).explicit_active_church_ids, (self.a.pk,))

    def test_legacy_policy_is_not_simplified(self):
        self.legacy(self.a)
        self.designate()
        self.module.return_value = False
        result = self.compare()
        self.assertEqual(result.legacy_church_ids, ())
        self.assertEqual(result.classification, 'EXPLICIT_ONLY')

    def test_result_is_frozen_and_materialized(self):
        self.legacy(self.a)
        result = self.compare()
        with self.assertRaises(FrozenInstanceError):
            result.classification = 'MATCH'
        with self.assertNumQueries(0):
            values = asdict(result)
            self.assertIsInstance(values['legacy_church_ids'], tuple)

    def test_observation_only_executes_reads_and_does_not_modify_caller(self):
        self.legacy(self.a)
        self.designate()
        original_attributes = self.user.__dict__.copy()
        with CaptureQueriesContext(connection) as queries:
            self.compare()
        self.assertTrue(queries)
        self.assertTrue(all(q['sql'].lstrip().upper().startswith('SELECT') for q in queries))
        self.assertEqual(self.user.__dict__, original_attributes)
