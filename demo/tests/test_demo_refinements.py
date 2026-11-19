"""Fase 2C: atuação visível, ações docentes e dados comerciais determinísticos."""
from tests.support.pessoa_usuario import (criar_pessoa_com_usuario_coerente, operador_tecnico_pessoa_usuario_para_teste)

from io import StringIO
import re
from unittest.mock import patch

from django.contrib.auth import SESSION_KEY, get_user_model
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from configuracao.models import Igreja, PerfilUsuario
from contas.constants import SECRETARIA_EBD
from contas.contexto_atuacao import resolver_contextos_atuacao
from demo.services import DEMO_CONTEXT_TYPES, obter_identidade_demonstracao
from escola_biblica.models import Aluno, Classe, Frequencia, Licao, Turma
from secretaria.models import Pessoa


class DemoRefinementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('popular_demo', settings='core.settings_test', stdout=StringIO())
        cls.user = obter_identidade_demonstracao()
        cls.church = cls.user.perfil.igrejas_permitidas.get()
        cls.own = Turma.objects.get(membros__usuario=cls.user, ano_letivo__ano=timezone.localdate().year)
        other_class = Classe.objects.create(igreja=cls.church, nome='Jovens da comunidade')
        cls.unlinked = Turma.objects.create(igreja=cls.church, classe=other_class,
                                            ano_letivo=cls.own.ano_letivo, nome='Jovens')
        cls.other_church = Igreja.objects.create(ministerio=cls.church.ministerio, nome_igreja='Comunidade distante')
        foreign_class = Classe.objects.create(igreja=cls.other_church, nome='Adultos de outra igreja')
        cls.other = Turma.objects.create(igreja=cls.other_church, classe=foreign_class,
                                         ano_letivo=cls.own.ano_letivo, nome='Turma distante')

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('No external requests')))
        self.client.post(reverse('demo:demo_login'))

    def activate(self, kind):
        context = next(ctx for ctx in resolver_contextos_atuacao(self.user) if ctx.tipo == kind)
        response = self.client.post(reverse('contas:contexto_atuacao'), {'chave': context.chave})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.session[SESSION_KEY], str(self.user.pk))
        return context

    def test_welcome_role_follows_secretary_pastor_switch_for_same_user(self):
        # Tenant normal: a correção não depende do modo Demo.
        ministry = self.church.ministerio
        ministry.is_demo = False
        ministry.save(update_fields=['is_demo'])
        for kind, expected, wrong in (('secretario-local', 'Secretário Local', 'Pastor Local'),
                                       ('pastor-local', 'Pastor Local', 'Secretário Local')):
            with self.subTest(context=kind):
                context = self.activate(kind)
                response = self.client.get(context.url_destino)
                self.assertEqual(response.status_code, 200)
                role = re.search(r'id="atuacao-atual"[^>]*>([^<]+)</span>', response.content.decode())
                self.assertIsNotNone(role)
                self.assertEqual(role.group(1).strip(), expected)
                self.assertNotIn(wrong, role.group(1))
                self.assertEqual(self.client.session[SESSION_KEY], str(self.user.pk))

    def test_professor_ui_hides_structural_actions_and_keeps_call(self):
        self.activate('professor-ebd')
        response = self.client.get(reverse('escola_biblica:turma_list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual({t.pk for t in response.context['turmas']}, {self.own.pk})
        self.assertNotContains(response, reverse('escola_biblica:turma_create'))
        self.assertNotContains(response, reverse('escola_biblica:turma_edit', args=[self.own.pk]))
        self.assertNotContains(response, reverse('escola_biblica:turma_delete', args=[self.own.pk]))
        self.assertContains(response, reverse('escola_biblica:chamada_presenca', args=[self.own.pk]))

    def test_professor_backend_rejects_structural_get_and_post_without_writes(self):
        self.activate('professor-ebd')
        before = list(Turma.objects.order_by('pk').values())
        for name, args in (('turma_create', []), ('turma_edit', [self.own.pk]), ('turma_delete', [self.own.pk])):
            for method in ('get', 'post'):
                with self.subTest(action=name, method=method):
                    response = getattr(self.client, method)(reverse('escola_biblica:' + name, args=args), {'nome': 'Forbidden'})
                    self.assertEqual(response.status_code, 403)
        self.assertEqual(list(Turma.objects.order_by('pk').values()), before)

    def test_professor_call_denies_unlinked_same_church_and_other_church(self):
        self.activate('professor-ebd')
        own_response = self.client.get(reverse('escola_biblica:chamada_presenca', args=[self.own.pk]))
        self.assertEqual(own_response.status_code, 200)
        before = (Licao.objects.count(), Frequencia.objects.count())
        for turma in (self.unlinked, self.other):
            for method in ('get', 'post'):
                response = getattr(self.client, method)(reverse('escola_biblica:chamada_presenca', args=[turma.pk]))
                self.assertEqual(response.status_code, 404)
        self.assertEqual((Licao.objects.count(), Frequencia.objects.count()), before)

    def test_professor_can_record_attendance_only_for_linked_class(self):
        self.activate('professor-ebd')
        student = Aluno.objects.create(turma=self.own, nome='Aluno da comunidade')
        url = reverse('escola_biblica:chamada_presenca', args=[self.own.pk])
        page = self.client.get(url)
        selected = page.context['data']
        self.assertTrue(selected)
        response = self.client.post(url, {
            'data': selected, 'form-TOTAL_FORMS': '1', 'form-INITIAL_FORMS': '0',
            'form-MIN_NUM_FORMS': '0', 'form-MAX_NUM_FORMS': '1000',
            'form-0-aluno_id': str(student.pk), 'form-0-nome': student.nome,
            'form-0-presente': 'on',
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Frequencia.objects.filter(aluno=student, data=selected, presente=True).exists())

    def test_professor_keeps_own_lesson_edit_but_not_management_wizard(self):
        self.activate('professor-ebd')
        page = self.client.get(reverse('escola_biblica:chamada_presenca', args=[self.own.pk]))
        lesson = page.context['licao_do_dia']
        self.assertIsNotNone(lesson)
        edit_url = reverse('escola_biblica:licao_edit', args=[lesson.pk])
        self.assertContains(page, edit_url)
        self.assertEqual(self.client.get(edit_url).status_code, 200)
        self.assertNotContains(page, reverse('escola_biblica:gerar_cronograma_wizard'))
        for route in ('gerar_cronograma_wizard', 'copiar_periodo_selecao', 'abrir_novo_periodo'):
            self.assertEqual(self.client.post(reverse('escola_biblica:' + route)).status_code, 403)

    def test_superintendent_ui_and_backend_remain_available_after_context_switch(self):
        self.activate('professor-ebd')
        self.activate('superintendente-ebd')
        page = self.client.get(reverse('escola_biblica:turma_list'))
        self.assertEqual({t.pk for t in page.context['turmas']}, {self.own.pk, self.unlinked.pk})
        for name, args in (('turma_create', []), ('turma_edit', [self.unlinked.pk]), ('turma_delete', [self.unlinked.pk])):
            url = reverse('escola_biblica:' + name, args=args)
            self.assertContains(page, url)
            self.assertEqual(self.client.get(url).status_code, 200)
        response = self.client.post(reverse('escola_biblica:turma_create'), {
            'nome': 'Turma Comunhão', 'igreja': self.church.pk,
            'classe': self.unlinked.classe_id, 'ano_letivo': self.own.ano_letivo_id,
        })
        self.assertEqual(response.status_code, 302)
        created = Turma.objects.get(nome='Turma Comunhão')
        response = self.client.post(reverse('escola_biblica:turma_edit', args=[created.pk]), {
            'nome': 'Turma Comunhão Renovada', 'igreja': self.church.pk,
            'classe': self.unlinked.classe_id, 'ano_letivo': self.own.ano_letivo_id,
        })
        self.assertEqual(response.status_code, 302)
        created.refresh_from_db()
        self.assertEqual(created.nome, 'Turma Comunhão Renovada')
        self.assertEqual(self.client.post(reverse('escola_biblica:turma_delete', args=[created.pk])).status_code, 302)
        self.assertFalse(Turma.objects.filter(pk=created.pk).exists())
        self.activate('professor-ebd')
        page = self.client.get(reverse('escola_biblica:turma_list'))
        self.assertNotContains(page, reverse('escola_biblica:turma_create'))

    def test_secretary_ebd_does_not_inherit_delete_from_accumulated_superintendent(self):
        self.user.groups.add(Group.objects.get_or_create(name=SECRETARIA_EBD)[0])
        self.activate('secretaria-ebd')
        page = self.client.get(reverse('escola_biblica:turma_list'))
        self.assertContains(page, reverse('escola_biblica:turma_create'))
        self.assertNotContains(page, reverse('escola_biblica:turma_delete', args=[self.own.pk]))
        self.assertEqual(self.client.post(reverse('escola_biblica:turma_delete', args=[self.own.pk])).status_code, 403)

    def test_demo_uses_commercial_names_and_population_keeps_pks(self):
        before = (self.own.pk, self.own.classe_id, Pessoa.objects.filter(igreja__ministerio=self.church.ministerio).count())
        self.assertNotIn('Showcase', self.own.nome)
        self.assertNotIn('Showcase', self.own.classe.nome)
        call_command('popular_demo', settings='core.settings_test', stdout=StringIO())
        again = Turma.objects.get(membros__usuario=self.user, ano_letivo__ano=timezone.localdate().year)
        self.assertEqual((again.pk, again.classe_id, Pessoa.objects.filter(igreja__ministerio=self.church.ministerio).count()), before)
        self.assertEqual({ctx.tipo for ctx in resolver_contextos_atuacao(self.user)}, DEMO_CONTEXT_TYPES)

    def test_legacy_technical_labels_are_renamed_in_place_without_financial_side_effects(self):
        from financeiro.models import ContaBancaria, Despesas, Receitas
        from eventos.models import Evento

        Turma.objects.filter(pk=self.own.pk).update(nome=f'Showcase {self.user.pk}')
        Classe.objects.filter(pk=self.own.classe_id).update(nome=f'Showcase {self.user.pk}')
        Igreja.objects.filter(pk=self.church.pk).update(nome_igreja='Igreja Sede DEMO')
        before = (
            tuple(ContaBancaria.objects.order_by('pk').values_list('pk', 'saldo_atual')),
            tuple(Receitas.objects.order_by('pk').values_list('pk', 'valor', 'data', 'igreja_id', 'conta_bancaria_id')),
            tuple(Despesas.objects.order_by('pk').values_list('pk', 'valor', 'data', 'igreja_id', 'conta_bancaria_id')),
            tuple(Evento.objects.order_by('pk').values_list('pk', 'igreja_id', 'data_inicio')),
        )
        for _ in range(2):
            call_command('popular_demo', settings='core.settings_test', stdout=StringIO())
        self.own.refresh_from_db()
        self.church.refresh_from_db()
        self.assertEqual(self.own.nome, 'Adultos — Estudo Bíblico')
        self.assertEqual(self.own.classe.nome, 'Bereanos')
        self.assertEqual(self.church.nome_igreja, 'Igreja Esperança')
        after = (
            tuple(ContaBancaria.objects.order_by('pk').values_list('pk', 'saldo_atual')),
            tuple(Receitas.objects.order_by('pk').values_list('pk', 'valor', 'data', 'igreja_id', 'conta_bancaria_id')),
            tuple(Despesas.objects.order_by('pk').values_list('pk', 'valor', 'data', 'igreja_id', 'conta_bancaria_id')),
            tuple(Evento.objects.order_by('pk').values_list('pk', 'igreja_id', 'data_inicio')),
        )
        self.assertEqual(after, before)

    def test_seed_does_not_overwrite_manual_display_names(self):
        Turma.objects.filter(pk=self.own.pk).update(nome='Estudo da Carta aos Romanos')
        call_command('popular_demo', settings='core.settings_test', stdout=StringIO())
        self.own.refresh_from_db()
        self.assertEqual(self.own.nome, 'Estudo da Carta aos Romanos')

    def test_fixture_account_does_not_merge_with_signal_created_default_account(self):
        from financeiro.models import ContaBancaria

        default, _ = ContaBancaria.objects.get_or_create(
            igreja=self.church, nome_identificacao='Caixa Principal',
            defaults={'tipo': 'caixa_fisico', 'saldo_inicial': 10},
        )
        fixture = ContaBancaria.objects.get(igreja=self.church, nome_identificacao='Caixa de Contribuições')
        fixture_balance = fixture.saldo_atual
        call_command('popular_demo', settings='core.settings_test', stdout=StringIO())
        default.refresh_from_db(); fixture.refresh_from_db()
        self.assertEqual(default.nome_identificacao, 'Caixa Principal')
        self.assertNotEqual(default.pk, fixture.pk)
        self.assertEqual(fixture.saldo_atual, fixture_balance)

    def test_non_teacher_collaborator_is_not_authorized_as_teacher(self):
        collaborator = get_user_model().objects.create_user(username='neutral-collaborator')
        profile = PerfilUsuario.objects.create(user=collaborator, ministerio=self.church.ministerio)
        profile.igrejas_permitidas.add(self.church)
        person = criar_pessoa_com_usuario_coerente(usuario=collaborator, igreja=self.church, nome='Colaborador', tipo_pessoa=self.user.membro_secretaria.tipo_pessoa, status_pessoa=self.user.membro_secretaria.status_pessoa, modelo=Pessoa, operador=operador_tecnico_pessoa_usuario_para_teste(using=(self.church)._state.db))
        self.own.membros.add(person.pk)
        self.assertNotIn('professor-ebd', {ctx.tipo for ctx in resolver_contextos_atuacao(collaborator)})
