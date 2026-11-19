"""B5B0-S1: regressões de escopo seguro e caracterização dos papéis acumulados.

Não são criados tipos de Contexto de Atuação nem substituídas as policies.
"""
from tests.support.pessoa_usuario import (criar_pessoa_com_usuario_coerente, operador_tecnico_pessoa_usuario_para_teste)

from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from configuracao.models import AssinaturaMinisterio, ConfiguracaoSistema, Igreja, Ministerio, PerfilUsuario, Plano
from contas.constants import ADMIN_MINISTERIO, PROFESSOR_EBD, SECRETARIA_EBD, SUPERINTENDENTE_EBD
from contas.page_permissions import user_can_access_page
from core.utils import get_igrejas_selecionaveis
from escola_biblica.forms import TurmaForm, _get_request_scoped_churches
from escola_biblica.models import (
    Aluno, AnoLetivo, Avaliacao, Classe, Frequencia, Licao, PeriodoEBD, Turma,
    _get_config_ebd_turma, _get_turma_ministerio,
)
from escola_biblica.services_dashboard import construir_assinatura_escopo_dashboard, construir_chave_cache_dashboard
from escola_biblica.services_escopo import filtrar_turmas_por_igrejas, resolver_igreja_turma
from escola_biblica.services_permissoes import (
    filtrar_queryset_por_turmas_do_usuario, filtrar_turmas_para_usuario,
    get_turmas_professor, pode_acessar_chamada_turma, pode_ver_aluno,
    usuario_pode_gerenciar_ebd,
)
from escola_biblica.utils import gerar_periodos_ebd
from escola_biblica.views import get_ebd_scope_churches
from secretaria.models import Cargo, Membro, MembroCargo, StatusPessoa, TipoPessoa


class EBDContextScopeCharacterizationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.owner = User.objects.create_user(username='char-owner')
        cls.foreign_owner = User.objects.create_user(username='char-foreign-owner')
        cls.ministerio = Ministerio.objects.create(nome_fantasia='CHAR MINISTRY', administrador_principal=cls.owner, ativo=True)
        cls.foreign_ministerio = Ministerio.objects.create(nome_fantasia='FOREIGN MINISTRY', administrador_principal=cls.foreign_owner, ativo=True)
        cls.church_a = Igreja.objects.create(ministerio=cls.ministerio, nome_igreja='CHAR CHURCH A', ebd_periodo='trimestre', ebd_dia_semana=6)
        cls.church_b = Igreja.objects.create(ministerio=cls.ministerio, nome_igreja='CHAR CHURCH B', ebd_periodo='trimestre', ebd_dia_semana=6)
        cls.foreign_church = Igreja.objects.create(ministerio=cls.foreign_ministerio, nome_igreja='FOREIGN CHURCH', ebd_periodo='trimestre', ebd_dia_semana=6)
        plan = Plano.objects.create(nome='pioneiro', preco_mensal=50, limite_membros=100, limite_igrejas=5)
        for ministry in (cls.ministerio, cls.foreign_ministerio):
            ConfiguracaoSistema.objects.get_or_create(ministerio=ministry)
            AssinaturaMinisterio.objects.create(
                ministerio=ministry, plano=plan, status='ativa',
                data_inicio=timezone.now() - timedelta(days=10),
                data_fim=timezone.now() + timedelta(days=30),
            )
        cls.year = AnoLetivo.objects.create(ano=date.today().year, ativo=True)
        for period in gerar_periodos_ebd(cls.year.ano, 'trimestre'):
            PeriodoEBD.objects.create(ano_letivo=cls.year, tipo='trimestre', **period)
        cls.classe_a = Classe.objects.create(nome='CHAR CLASS A', igreja=cls.church_a, departamento='ADULTO')
        cls.classe_other_a = Classe.objects.create(nome='CHAR OTHER CLASS A', igreja=cls.church_a, departamento='ADULTO')
        cls.classe_b = Classe.objects.create(nome='CHAR CLASS B', igreja=cls.church_b, departamento='ADULTO')
        cls.foreign_classe = Classe.objects.create(nome='FOREIGN CLASS', igreja=cls.foreign_church, departamento='ADULTO')
        cls.turma_a = Turma.objects.create(nome='CHAR OWN TURMA', igreja=cls.church_a, classe=cls.classe_a, ano_letivo=cls.year)
        cls.other_turma_a = Turma.objects.create(nome='CHAR OTHER TURMA A', igreja=cls.church_a, classe=cls.classe_other_a, ano_letivo=cls.year)
        cls.turma_b = Turma.objects.create(nome='CHAR TURMA B', igreja=cls.church_b, classe=cls.classe_b, ano_letivo=cls.year)
        cls.foreign_turma = Turma.objects.create(nome='FOREIGN TURMA', igreja=cls.foreign_church, classe=cls.foreign_classe, ano_letivo=cls.year)
        cls.teacher = User.objects.create_user(username='char-teacher')
        cls.manager = User.objects.create_user(username='char-manager')
        cls.empty_manager = User.objects.create_user(username='char-empty-manager')
        cls.foreign_manager = User.objects.create_user(username='char-foreign-manager')
        for user, ministry, churches, role in (
            (cls.owner, cls.ministerio, (), ADMIN_MINISTERIO),
            (cls.teacher, cls.ministerio, (cls.church_a,), PROFESSOR_EBD),
            (cls.manager, cls.ministerio, (cls.church_a,), SECRETARIA_EBD),
            (cls.empty_manager, cls.ministerio, (), SECRETARIA_EBD),
            (cls.foreign_manager, cls.foreign_ministerio, (cls.foreign_church,), SECRETARIA_EBD),
        ):
            profile = PerfilUsuario.objects.create(user=user, ministerio=ministry)
            profile.igrejas_permitidas.set(churches)
            user.groups.add(Group.objects.get_or_create(name=role)[0])
        kind = TipoPessoa.objects.create(nome='CHAR MEMBER')
        status = StatusPessoa.objects.create(nome='CHAR ACTIVE')
        cls.cargo = Cargo.objects.create(nome='Professor EBD', is_ebd=True)
        cls.teacher_person = criar_pessoa_com_usuario_coerente(nome='CHAR TEACHER A', usuario=cls.teacher, igreja=cls.church_a, tipo_pessoa=kind, status_pessoa=status, modelo=Membro, operador=operador_tecnico_pessoa_usuario_para_teste(using=(cls.church_a)._state.db))
        cls.teacher_b_person = Membro.objects.create(nome='CHAR TEACHER B', igreja=cls.church_b, tipo_pessoa=kind, status_pessoa=status)
        cls.foreign_teacher_person = Membro.objects.create(nome='FOREIGN TEACHER', igreja=cls.foreign_church, tipo_pessoa=kind, status_pessoa=status)
        for person in (cls.teacher_person, cls.teacher_b_person, cls.foreign_teacher_person):
            MembroCargo.objects.create(membro=person, cargo=cls.cargo, data_inicio=date.today() - timedelta(days=30))
        cls.turma_a.membros.add(cls.teacher_person)
        cls.turma_b.membros.add(cls.teacher_b_person)
        cls.foreign_turma.membros.add(cls.foreign_teacher_person)
        cls.aluno_a = Aluno.objects.create(nome='CHAR OWN STUDENT', turma=cls.turma_a)
        cls.other_aluno_a = Aluno.objects.create(nome='CHAR OTHER STUDENT A', turma=cls.other_turma_a)
        cls.aluno_b = Aluno.objects.create(nome='CHAR STUDENT B', turma=cls.turma_b)

    def setUp(self):
        cache.clear()
        self.login(self.teacher, self.church_a)

    def tearDown(self):
        cache.clear()

    def login(self, user, church=None):
        self.client.force_login(user)
        session = self.client.session
        if church is None:
            session.pop('igreja_ativa_id', None)
        else:
            session['igreja_ativa_id'] = church.pk
        from contas.contexto_atuacao import resolver_contextos_atuacao
        available = resolver_contextos_atuacao(user)
        context = next((ctx for ctx in available if ctx.igreja_id == getattr(church, 'pk', None) and ctx.tipo.endswith('-ebd')), None)
        session.pop('contexto_atuacao', None)
        if context is not None:
            session['contexto_atuacao'] = context.chave
        session.save()

    def request_without_materialized_scope(self, user):
        request = RequestFactory().get('/')
        request.user = get_user_model().objects.get(pk=user.pk)
        request.session = {}
        request.igreja_ativa = None
        return request

    @staticmethod
    def ids(objects):
        return {obj.pk for obj in objects}

    def test_a_absent_materialized_scope_fails_closed_for_empty_local_manager(self):
        request = self.request_without_materialized_scope(self.empty_manager)
        self.assertTrue(user_can_access_page(request.user, 'escola_biblica'))
        self.assertFalse(request.user.perfil.igrejas_permitidas.exists())
        self.assertFalse(get_igrejas_selecionaveis(request.user).exists())
        self.assertFalse(get_ebd_scope_churches(request).exists())
        self.assertFalse(_get_request_scoped_churches(request).exists())
        form = TurmaForm(request=request)
        self.assertFalse(form.fields['igreja'].queryset.exists())
        self.assertFalse(form.fields['classe'].queryset.exists())

    def test_a_materialized_empty_scope_and_normal_http_do_not_expand(self):
        request = self.request_without_materialized_scope(self.empty_manager)
        request.igrejas_permitidas = Igreja.objects.none()
        self.assertFalse(get_ebd_scope_churches(request).exists())
        self.assertFalse(_get_request_scoped_churches(request).exists())
        self.login(self.empty_manager)
        response = self.client.get(reverse('escola_biblica:get_professor_nome'), {'turma_id': self.turma_b.pk})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(response.has_header('Location'))
        before = Turma.objects.count()
        response = self.client.post(reverse('escola_biblica:turma_create'), {
            'nome': 'FORBIDDEN EMPTY SCOPE', 'igreja': self.church_b.pk,
            'classe': self.classe_b.pk, 'ano_letivo': self.year.pk,
        })
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Turma.objects.count(), before)

    def test_a_legitimate_ministerial_scope_is_distinct_from_empty_local_scope(self):
        request = self.request_without_materialized_scope(self.owner)
        request.igrejas_permitidas = get_igrejas_selecionaveis(request.user)
        self.assertEqual(self.ids(get_ebd_scope_churches(request)), self.ids(Igreja.objects.filter(ministerio=self.ministerio)))
        unmaterialized = self.request_without_materialized_scope(self.owner)
        self.assertEqual(self.ids(_get_request_scoped_churches(unmaterialized)), self.ids(Igreja.objects.filter(ministerio=self.ministerio)))
        self.assertEqual(self.ids(TurmaForm(request=unmaterialized).fields['igreja'].queryset), self.ids(Igreja.objects.filter(ministerio=self.ministerio)))

    def test_b_superintendent_role_expands_helpers_and_real_turma_list(self):
        user = get_user_model().objects.get(pk=self.teacher.pk)
        turmas = Turma.objects.filter(igreja=self.church_a)
        alunos = Aluno.objects.filter(turma__igreja=self.church_a)
        self.assertFalse(usuario_pode_gerenciar_ebd(user))
        self.assertEqual(self.ids(get_turmas_professor(user)), {self.turma_a.pk})
        self.assertEqual(self.ids(filtrar_turmas_para_usuario(turmas, user)), {self.turma_a.pk})
        self.assertEqual(self.ids(filtrar_queryset_por_turmas_do_usuario(queryset=alunos, user=user, campo_turma='turma')), {self.aluno_a.pk})
        response = self.client.get(reverse('escola_biblica:turma_list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.ids(response.context['turmas']), {self.turma_a.pk})
        self.teacher.groups.add(Group.objects.get_or_create(name=SUPERINTENDENTE_EBD)[0])
        self.login(self.teacher, self.church_a)
        user = get_user_model().objects.get(pk=self.teacher.pk)
        self.assertTrue(usuario_pode_gerenciar_ebd(user))
        self.assertEqual(self.ids(get_turmas_professor(user)), {self.turma_a.pk})
        self.assertEqual(self.ids(filtrar_turmas_para_usuario(turmas, user)), {self.turma_a.pk, self.other_turma_a.pk})
        self.assertEqual(self.ids(filtrar_queryset_por_turmas_do_usuario(queryset=alunos, user=user, campo_turma='turma')), {self.aluno_a.pk, self.other_aluno_a.pk})
        response = self.client.get(reverse('escola_biblica:turma_list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.ids(response.context['turmas']), {self.turma_a.pk, self.other_turma_a.pk})

    def test_b_admin_role_preserves_canonical_management_but_not_professor_scope_expansion(self):
        self.teacher.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        self.login(self.teacher, self.church_a)
        self.assertTrue(usuario_pode_gerenciar_ebd(get_user_model().objects.get(pk=self.teacher.pk)))
        response = self.client.get(reverse('escola_biblica:turma_list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.ids(response.context['turmas']), {self.turma_a.pk})

    def test_c_teacher_dashboard_matches_own_turma_scope(self):
        listing = self.client.get(reverse('escola_biblica:turma_list'))
        dashboard = self.client.get(reverse('escola_biblica:dashboard'))
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(dashboard.status_code, 200)
        self.assertEqual(self.ids(listing.context['turmas']), {self.turma_a.pk})
        self.assertEqual(self.ids(dashboard.context['turmas']), {self.turma_a.pk})
        self.assertEqual(self.ids(dashboard.context['alunos']), {self.aluno_a.pk})
        self.assertFalse(pode_ver_aluno(self.teacher, self.other_aluno_a))
        other_student = self.client.get(reverse('escola_biblica:aluno_detail', args=[self.other_aluno_a.pk]))
        self.assertEqual(other_student.status_code, 404)
        self.assertEqual(self.ids(dashboard.context['classes']), {self.classe_a.pk})
        self.assertEqual(dashboard.context['resumo_semanal']['turmas_previstas'], 1)
        self.assertNotContains(dashboard, self.other_aluno_a.nome)
        self.assertNotContains(dashboard, self.other_turma_a.nome)
        self.assertNotIn(self.turma_b.pk, self.ids(dashboard.context['turmas']))
        # O relatório gerencial tem uma policy distinta; Professor puro recebe deny.
        report = self.client.get(reverse('escola_biblica:relatorio_frequencia'))
        self.assertEqual(report.status_code, 403)

    def test_c_history_preserves_authorized_enrollment_without_destination_details(self):
        hoje = date.today()
        self.church_a.ebd_dia_semana = hoje.weekday()
        self.church_a.save(update_fields=['ebd_dia_semana'])
        source_lesson = Licao.objects.create(turma=self.turma_a, data=hoje, tema='OWN HISTORICAL LESSON')
        Frequencia.objects.create(aluno=self.aluno_a, data=hoje, presente=True)
        Avaliacao.objects.create(aluno=self.aluno_a, licao=source_lesson, nota=8)
        _, destination = self.aluno_a.transferir_para(self.other_turma_a, usuario_responsavel=self.manager)
        destination_lesson = Licao.objects.create(turma=self.other_turma_a, data=hoje, tema='PRIVATE DESTINATION LESSON')
        Frequencia.objects.create(aluno=destination, data=hoje, presente=False)
        Avaliacao.objects.create(aluno=destination, licao=destination_lesson, nota=3)
        self.assertFalse(pode_ver_aluno(self.teacher, destination))
        response = self.client.get(reverse('escola_biblica:aluno_historico_consolidado', args=[self.aluno_a.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['total_matriculas'], 1)
        self.assertContains(response, self.turma_a.nome)
        self.assertNotContains(response, self.other_turma_a.nome)
        self.assertEqual(response.context['total_transferencias'], 0)
        self.assertEqual(response.context['total_frequencias'], 1)
        self.assertEqual(response.context['total_avaliacoes'], 1)
        self.assertNotContains(response, destination_lesson.tema)
        denied = self.client.get(reverse('escola_biblica:aluno_historico_consolidado', args=[destination.pk]))
        self.assertRedirects(denied, reverse('escola_biblica:aluno_list'), fetch_redirect_response=False)

    def test_c_history_keeps_transfers_when_both_turmas_are_authorized(self):
        self.other_turma_a.membros.add(self.teacher_person)
        self.aluno_a.transferir_para(self.other_turma_a, usuario_responsavel=self.manager)
        response = self.client.get(reverse('escola_biblica:aluno_historico_consolidado', args=[self.aluno_a.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['total_matriculas'], 2)
        self.assertEqual(response.context['total_transferencias'], 1)
        self.assertContains(response, self.other_turma_a.nome)

    def test_d_denied_chamada_does_not_create_lessons(self):
        self.assertFalse(pode_acessar_chamada_turma(self.teacher, self.other_turma_a))
        before = set(Licao.objects.values_list('pk', flat=True))
        self.assertFalse(before)
        response = self.client.get(reverse('escola_biblica:chamada_presenca', args=[self.other_turma_a.pk]))
        self.assertEqual(response.status_code, 404)
        after = set(Licao.objects.values_list('pk', flat=True))
        self.assertEqual(after, before)
        self.assertFalse(Licao.objects.filter(turma=self.other_turma_a).exists())
        self.assertFalse(Licao.objects.filter(turma=self.turma_b).exists())
        self.assertFalse(Licao.objects.filter(turma=self.foreign_turma).exists())

    def test_d_authorized_chamada_syncs_only_authorized_target(self):
        self.assertFalse(Licao.objects.exists())
        response = self.client.get(reverse('escola_biblica:chamada_presenca', args=[self.turma_a.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(Licao.objects.filter(turma=self.turma_a).exists())
        self.assertFalse(Licao.objects.exclude(turma=self.turma_a).exists())

    def test_d_cross_tenant_chamada_has_no_side_effects(self):
        self.assertFalse(Licao.objects.exists())
        response = self.client.get(reverse('escola_biblica:chamada_presenca', args=[self.foreign_turma.pk]))
        self.assertEqual(response.status_code, 404)
        self.assertFalse(Licao.objects.exists())

    def test_e_explicit_and_coherent_legacy_sources_are_accepted(self):
        self.assertEqual(resolver_igreja_turma(self.turma_a), self.church_a.pk)
        legacy = Turma.objects.create(nome='COHERENT LEGACY', classe=self.classe_a, ano_letivo=self.year)
        legacy.membros.add(self.teacher_person)
        self.assertEqual(resolver_igreja_turma(legacy), self.church_a.pk)
        self.assertTrue(filtrar_turmas_por_igrejas(Turma.objects.filter(pk=legacy.pk), Igreja.objects.filter(pk=self.church_a.pk)).exists())

    def test_e_no_safe_source_fails_closed(self):
        classe = Classe.objects.create(nome='NO SOURCE', departamento='ADULTO')
        legacy = Turma.objects.create(nome='NO SOURCE', classe=classe, ano_letivo=self.year)
        self.assertIsNone(resolver_igreja_turma(legacy))
        self.assertFalse(filtrar_turmas_por_igrejas(Turma.objects.filter(pk=legacy.pk), Igreja.objects.all()).exists())

    def test_e_conflicting_explicit_turma_and_class_church_fail_closed(self):
        inconsistent = Turma.objects.create(nome='EXPLICIT CONFLICT', igreja=self.church_a, classe=self.classe_b, ano_letivo=self.year)
        self.assertIsNone(resolver_igreja_turma(inconsistent))
        self.assertFalse(filtrar_turmas_por_igrejas(Turma.objects.filter(pk=inconsistent.pk), Igreja.objects.all()).exists())

    def test_e_class_church_and_member_church_conflict_fails_closed(self):
        legacy = Turma.objects.create(nome='AMBIGUOUS CLASS A MEMBER B', classe=self.classe_a, ano_letivo=self.year)
        legacy.membros.add(self.teacher_b_person)
        legacy.full_clean()
        self.assertEqual(_get_turma_ministerio(legacy).pk, self.ministerio.pk)
        self.assertEqual(_get_config_ebd_turma(legacy).pk, self.church_a.pk)
        self.assertFalse(filtrar_turmas_por_igrejas(Turma.objects.filter(pk=legacy.pk), Igreja.objects.filter(pk=self.church_a.pk)).exists())
        self.assertFalse(filtrar_turmas_por_igrejas(Turma.objects.filter(pk=legacy.pk), Igreja.objects.filter(pk=self.church_b.pk)).exists())
        self.assertIsNone(resolver_igreja_turma(legacy))

    def test_e_null_church_class_conflicting_ministries_fails_closed(self):
        classe = Classe.objects.create(nome='LEGACY NO CHURCH', departamento='ADULTO')
        legacy = Turma.objects.create(nome='AMBIGUOUS MINISTRIES', classe=classe, ano_letivo=self.year)
        legacy.membros.add(self.teacher_person, self.foreign_teacher_person)
        legacy.full_clean()
        self.assertEqual(set(legacy.membros.values_list('igreja__ministerio_id', flat=True)), {self.ministerio.pk, self.foreign_ministerio.pk})
        self.assertIsNone(resolver_igreja_turma(legacy))
        for church in (self.church_a, self.foreign_church):
            self.assertFalse(filtrar_turmas_por_igrejas(Turma.objects.filter(pk=legacy.pk), Igreja.objects.filter(pk=church.pk)).exists())

    def test_e_legacy_conflict_is_excluded_from_real_foreign_tenant_list(self):
        legacy = Turma.objects.create(nome='CLASS FROM ANOTHER MINISTRY', classe=self.classe_a, ano_letivo=self.year)
        legacy.membros.add(self.foreign_teacher_person)
        legacy.full_clean()
        self.assertEqual(_get_turma_ministerio(legacy).pk, self.ministerio.pk)
        self.login(self.foreign_manager, self.foreign_church)
        response = self.client.get(reverse('escola_biblica:turma_list'))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(legacy.pk, self.ids(response.context['turmas']))
        self.assertNotContains(response, legacy.nome)

    def test_f_cache_key_distinguishes_ministry_and_effective_scope(self):
        kwargs = dict(versao=1, usuario_id=self.teacher.pk, igreja_id=self.church_a.pk, ministerio_id=self.ministerio.pk, tipo_periodo='trimestre', ano_letivo='', periodo='', data_relatorio='')
        def key():
            user = get_user_model().objects.get(pk=self.teacher.pk)
            turmas = filtrar_turmas_para_usuario(Turma.objects.filter(igreja=self.church_a), user)
            signature = construir_assinatura_escopo_dashboard(usuario=user, igrejas=Igreja.objects.filter(pk=self.church_a.pk), turmas=turmas)
            return construir_chave_cache_dashboard(**kwargs, assinatura_escopo=signature)
        teacher_key = key()
        self.teacher.groups.add(Group.objects.get_or_create(name=SUPERINTENDENTE_EBD)[0])
        superintendent_key = key()
        self.teacher.groups.add(Group.objects.get_or_create(name=SECRETARIA_EBD)[0])
        secretary_key = key()
        self.assertNotEqual(teacher_key, superintendent_key)
        self.assertNotEqual(teacher_key, secretary_key)
        kwargs['ministerio_id'] = self.foreign_ministerio.pk
        self.assertNotEqual(secretary_key, key())

    def test_f_cached_manager_dashboard_is_not_reused_after_role_removal(self):
        group = Group.objects.get_or_create(name=SUPERINTENDENTE_EBD)[0]
        self.teacher.groups.add(group)
        self.login(self.teacher, self.church_a)
        managerial = self.client.get(reverse('escola_biblica:dashboard'))
        self.assertContains(managerial, self.other_turma_a.nome)
        self.teacher.groups.remove(group)
        self.login(self.teacher, self.church_a)
        teacher = self.client.get(reverse('escola_biblica:dashboard'))
        self.assertEqual(teacher.status_code, 200)
        self.assertNotContains(teacher, self.other_turma_a.nome)
        self.assertNotContains(teacher, self.other_aluno_a.nome)

    def test_g_authorized_json_with_secretary_actuation_returns_professor_for_own_church(self):
        self.login(self.manager, self.church_a)
        self.assertEqual(self.client.session['contexto_atuacao'], f'secretaria-ebd:igreja:{self.church_a.pk}')
        response = self.client.get(reverse('escola_biblica:get_professor_nome'), {'turma_id': self.turma_a.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/json')
        self.assertEqual(response.json(), {'professor': self.teacher_person.nome})

    def test_g_explicit_church_and_tenant_objects_are_not_returned_outside_scope(self):
        self.login(self.manager, self.church_a)
        for turma in (self.turma_b, self.foreign_turma):
            with self.subTest(turma=turma.pk):
                response = self.client.get(reverse('escola_biblica:get_professor_nome'), {'turma_id': turma.pk})
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.json(), {'professor': ''})
                self.assertFalse(response.has_header('Location'))

    def test_g_professor_policy_denial_does_not_navigate_to_selector(self):
        self.assertFalse(user_can_access_page(self.teacher, 'escola_biblica'))
        response = self.client.get(reverse('escola_biblica:get_professor_nome'), {'turma_id': self.turma_a.pk})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(response.has_header('Location'))

    def test_g_legacy_cross_ministry_turma_is_denied_by_json_scope(self):
        legacy = Turma.objects.create(nome='JSON LEGACY FOREIGN CLASS', classe=self.classe_a, ano_letivo=self.year)
        legacy.membros.add(self.foreign_teacher_person)
        legacy.full_clean()
        self.login(self.foreign_manager, self.foreign_church)
        response = self.client.get(reverse('escola_biblica:get_professor_nome'), {'turma_id': legacy.pk})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {'professor': ''})
        self.assertFalse(response.has_header('Location'))
        self.assertNotEqual(_get_turma_ministerio(legacy).pk, self.foreign_manager.perfil.ministerio_id)
