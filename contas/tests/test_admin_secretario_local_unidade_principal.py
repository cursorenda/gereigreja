from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from configuracao.models import AssinaturaMinisterio, Igreja, Ministerio, PerfilUsuario, Plano
from contas.constants import ADMIN_MINISTERIO, LIDERANCA_SECRETARIA, PASTOR_LOCAL, SECRETARIO_LOCAL, TESOUREIRO
from contas.contexto_atuacao import obter_contexto_atuacao, resolver_contextos_atuacao
from contas.contexto_atuacao_sessao import CONTEXTO_ATUACAO_SESSION_KEY
from contas.forms import EditarPapeisUsuarioForm
from contas.page_permissions import (
    igreja_e_unidade_principal_do_ministerio,
    pode_acessar_secretaria,
    user_can_access_page,
)
from secretaria.models import Membro, StatusPessoa, TipoPessoa

User = get_user_model()


class AdminSecretarioLocalUnidadePrincipalTests(TestCase):
    def setUp(self):
        self.g_admin, _ = Group.objects.get_or_create(name=ADMIN_MINISTERIO)
        self.g_sec, _ = Group.objects.get_or_create(name=SECRETARIO_LOCAL)
        self.g_pastor, _ = Group.objects.get_or_create(name=PASTOR_LOCAL)
        self.g_tes, _ = Group.objects.get_or_create(name=TESOUREIRO)
        self.g_secmin, _ = Group.objects.get_or_create(name=LIDERANCA_SECRETARIA)
        Group.objects.get_or_create(name='Superintendente EBD')
        Group.objects.get_or_create(name='Secretaria EBD')
        Group.objects.get_or_create(name='Professor EBD')
        Group.objects.get_or_create(name='Membro Comum')

        self.admin_principal = User.objects.create_user('owner', password='x')
        self.ministerio = Ministerio.objects.create(
            nome_fantasia='Min N4', administrador_principal=self.admin_principal, ativo=True,
        )
        # Ministerio pode auto-criar igreja sede; reutilizar a sede canônica existente.
        self.sede = Igreja.objects.filter(ministerio=self.ministerio, tipo_igreja='sede').order_by('id').first()
        if self.sede is None:
            self.sede = Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Sede N4', tipo_igreja='sede')
        # garantir unicidade de sede para o cenário base
        Igreja.objects.filter(ministerio=self.ministerio, tipo_igreja='sede').exclude(pk=self.sede.pk).delete()
        self.sede.refresh_from_db()
        self.regional = Igreja.objects.create(
            ministerio=self.ministerio, nome_igreja='Regional N4', tipo_igreja='regional', igreja_superior=self.sede,
        )
        self.congregacao = Igreja.objects.create(
            ministerio=self.ministerio, nome_igreja='Cong N4', tipo_igreja='congregacao', igreja_superior=self.regional,
        )
        self.plano = Plano.objects.create(
            codigo_plano='p_n4', nome='Plano N4', preco_mensal=0, ativo=True, is_visible=True,
            permite_modulo_secretaria=True, permite_modulo_agenda=True, permite_modulo_eventos=True,
            permite_modulo_escola_biblica=True, permite_modulo_financeiro=True,
            permite_modulo_comunicacao=False, permite_suporte_tickets=True, suporte_prioritario=False,
            limite_membros=100, limite_igrejas=10,
        )
        AssinaturaMinisterio.objects.create(
            ministerio=self.ministerio, plano=self.plano, status='ativa',
            data_inicio=timezone.now() - timedelta(days=10),
        )

    def _make_user(self, username, groups=(), igrejas=(), ministerio=None):
        u = User.objects.create_user(username=username, password='Senha12345!')
        if groups:
            u.groups.add(*groups)
        m = ministerio or self.ministerio
        p = PerfilUsuario.objects.create(user=u, ministerio=m)
        if igrejas:
            p.igrejas_permitidas.add(*igrejas)
        return u

    def _login_ativar_contexto(self, user, igreja, tipo_esperado=None):
        self.client.force_login(user)
        ctxs = resolver_contextos_atuacao(user)
        chosen = None
        for c in ctxs:
            if c.igreja_id == getattr(igreja, 'id', None) and (tipo_esperado is None or c.tipo == tipo_esperado):
                chosen = c
                break
        if chosen is None:
            for c in ctxs:
                if c.igreja_id == getattr(igreja, 'id', None):
                    chosen = c
                    break
        session = self.client.session
        if chosen:
            session[CONTEXTO_ATUACAO_SESSION_KEY] = chosen.chave
        session['igreja_ativa_id'] = igreja.id
        session['ministerio_ativo_id'] = self.ministerio.id
        session.save()
        return chosen

    def _statuses_secretaria(self):
        urls = {
            'dashboard': '/secretaria/dashboard/',
            'pessoas': '/secretaria/pessoas/',
            'cadastro_premium': '/secretaria/pessoas/cadastrar-premium/',
        }
        return {k: self.client.get(v, follow=False).status_code for k, v in urls.items()}

    # ---- 1. Fonte canonica / legados ----
    def test_sede_unica_valida_e_principal(self):
        self.assertTrue(igreja_e_unidade_principal_do_ministerio(self.sede))

    def test_duas_sedes_no_mesmo_ministerio_ambigua_nega(self):
        sede2 = Igreja(ministerio=self.ministerio, nome_igreja='Sede 2', tipo_igreja='regional', igreja_superior=self.sede)
        sede2.save()
        Igreja.objects.filter(pk=sede2.pk).update(tipo_igreja='sede', igreja_superior_id=None)
        sede2.refresh_from_db()
        self.assertFalse(igreja_e_unidade_principal_do_ministerio(self.sede))
        self.assertFalse(igreja_e_unidade_principal_do_ministerio(sede2))

    def test_sede_coexistindo_indevidamente_com_independente_ambigua_nega(self):
        m = Ministerio.objects.create(nome_fantasia='Min Amb', administrador_principal=self.admin_principal, ativo=True)
        sede = Igreja.objects.filter(ministerio=m, tipo_igreja='sede').order_by('id').first()
        indep = Igreja.objects.create(ministerio=m, nome_igreja='Regional Amb', tipo_igreja='regional', igreja_superior=sede)
        Igreja.objects.filter(pk=indep.pk).update(tipo_igreja='independente', igreja_superior_id=None)
        indep.refresh_from_db()
        self.assertTrue(Igreja.objects.filter(ministerio=m).count() == 2)
        self.assertFalse(igreja_e_unidade_principal_do_ministerio(sede))
        self.assertFalse(igreja_e_unidade_principal_do_ministerio(indep))

    def test_independente_unica_valida_e_principal(self):
        m = Ministerio.objects.create(nome_fantasia='Min Indep', administrador_principal=self.admin_principal, ativo=True)
        Igreja.objects.filter(ministerio=m).delete()  # remove sede auto-criada
        indep = Igreja.objects.create(ministerio=m, nome_igreja='Indep Unica', tipo_igreja='independente')
        self.assertTrue(igreja_e_unidade_principal_do_ministerio(indep))

    def test_independente_com_superior_indevida_nega(self):
        m = Ministerio.objects.create(nome_fantasia='Min IndepSup', administrador_principal=self.admin_principal, ativo=True)
        sede = Igreja.objects.filter(ministerio=m, tipo_igreja='sede').order_by('id').first()
        indep = Igreja.objects.create(ministerio=m, nome_igreja='Reg X', tipo_igreja='regional', igreja_superior=sede)
        Igreja.objects.filter(pk=indep.pk).update(tipo_igreja='independente', igreja_superior_id=sede.id)
        indep.refresh_from_db()
        self.assertFalse(igreja_e_unidade_principal_do_ministerio(indep))

    def test_independente_coexistindo_com_outras_unidades_nega(self):
        m = Ministerio.objects.create(nome_fantasia='Min Coex', administrador_principal=self.admin_principal, ativo=True)
        sede = Igreja.objects.filter(ministerio=m, tipo_igreja='sede').order_by('id').first()
        indep = Igreja.objects.create(ministerio=m, nome_igreja='Reg Coex', tipo_igreja='regional', igreja_superior=sede)
        Igreja.objects.filter(pk=indep.pk).update(tipo_igreja='independente', igreja_superior_id=None)
        indep.refresh_from_db()
        self.assertFalse(igreja_e_unidade_principal_do_ministerio(indep))

    # ---- R02 (AUTH.6/7): church=None nao pode conceder atalho de Secretario Local no acumulo ----
    def test_r02_acumulo_admin_sec_sem_unidade_principal_church_none_negado(self):
        """Acumulo Admin+Secretario Local sem unidade principal: church=None NAO concede por atalho secretario."""
        u = self._make_user('u_r02_sec', [self.g_admin, self.g_sec], [self.congregacao])
        self.assertFalse(user_can_access_page(u, 'dashboard_secretaria', igreja=None))
        self.assertFalse(pode_acessar_secretaria(u, request=None, igreja=None))

    def test_r02_acumulo_admin_sec_sem_vinculo_church_none_negado(self):
        """Acumulo sem vinculo em igreja alguma: avaliacao abstrata nega."""
        u = self._make_user('u_r02_novinc', [self.g_admin, self.g_sec], [])
        self.assertFalse(pode_acessar_secretaria(u, request=None, igreja=None))

    def test_r02_acumulo_admin_sec_pastor_sem_autoridade_pastoral_efetiva_church_none_negado(self):
        """
        RED/GREEN R02 (cenário pedido): Admin+Sec+PastorLocal, sem unidade principal e sem
        autoridade pastoral efetiva (grupo pastoral sem vínculo/sem prova). Não pode conceder.
        """
        # Grupo Pastor Local presente, mas sem igrejas_permitidas e sem designação pastoral.
        u = self._make_user('u_r02_asp_sem_past', [self.g_admin, self.g_sec, self.g_pastor], [])
        self.assertFalse(user_can_access_page(u, 'dashboard_secretaria', igreja=None))
        self.assertFalse(pode_acessar_secretaria(u, request=None, igreja=None))

    def test_r02_acumulo_admin_sec_pastor_com_autoridade_pastoral_legitima_preserva_pastor(self):
        """
        Mesma combinação com autoridade pastoral legítima: preserva SOMENTE permissões válidas.
        Secretário Local não ganha atalho em igreja não-principal; pastoral legítima segue regra própria.
        """
        from tests.support.pessoa_usuario import criar_pessoa_com_usuario_coerente, operador_tecnico_pessoa_usuario_para_teste
        from tests.support.pastoral import pastor_explicito_para_teste

        u = self._make_user('u_r02_asp_legit', [self.g_admin, self.g_sec, self.g_pastor], [self.congregacao])
        tipo, _ = TipoPessoa.objects.get_or_create(nome='Membro')
        status, _ = StatusPessoa.objects.get_or_create(nome='Ativo')
        pessoa = criar_pessoa_com_usuario_coerente(
            nome='Pastor Legit Congregacao', usuario=u, igreja=self.congregacao,
            tipo_pessoa=tipo, status_pessoa=status, modelo=Membro,
            operador=operador_tecnico_pessoa_usuario_para_teste(using='default'),
        )
        pastor_explicito_para_teste(u, [self.congregacao], pessoa=pessoa)

        # Acesso concreto na congregação é legítimo pelo ramo PASTORAL (não por secretário local).
        self.assertTrue(pode_acessar_secretaria(u, request=None, igreja=self.congregacao))
        # Não é unidade principal => atuação secretário local não deve existir para congregação.
        self.assertFalse(igreja_e_unidade_principal_do_ministerio(self.congregacao))
        ctxs_sec = [c for c in resolver_contextos_atuacao(u) if c.tipo == 'secretario-local']
        self.assertEqual(ctxs_sec, [])
        # Secretaria na congregação acessível (pastoral legítimo) - page access também.
        self.assertTrue(user_can_access_page(u, 'dashboard_secretaria', igreja=self.congregacao))
        # Admin ministerial NÃO ganha secretaria por "secretario local" em não-principal;
        # mas admin pode ter acesso próprio à SEDE por regra admin (separação de capacidades).
        # Garantimos apenas que não foi criado contexto secretario-local indevido.
        self.assertFalse(any(c.igreja_id == self.congregacao.id for c in ctxs_sec))

    def test_r02_acumulo_admin_sec_com_unidade_principal_church_none_permitido(self):
        """Controle positivo: com unidade principal vinculada, avaliacao abstrata pode considerar a atuacao secretario local."""
        u = self._make_user('u_r02_sede', [self.g_admin, self.g_sec], [self.sede])
        self.assertTrue(pode_acessar_secretaria(u, request=None, igreja=None))

    # ---- 2. Casos de negocio principais ----
    def test_admin_mais_secretario_local_sede_permitido(self):
        u = self._make_user('u_sede', [self.g_admin, self.g_sec], [self.sede])
        ctxs = [c for c in resolver_contextos_atuacao(u) if c.tipo == 'secretario-local']
        self.assertEqual([c.igreja_id for c in ctxs], [self.sede.id])
        self.assertTrue(user_can_access_page(u, 'dashboard_secretaria', igreja=self.sede))

    def test_admin_mais_secretario_local_independente_principal_permitido(self):
        m = Ministerio.objects.create(nome_fantasia='Min IndOk', administrador_principal=self.admin_principal, ativo=True)
        AssinaturaMinisterio.objects.create(
            ministerio=m, plano=self.plano, status='ativa', data_inicio=timezone.now() - timedelta(days=10),
        )
        Igreja.objects.filter(ministerio=m).delete()
        indep = Igreja.objects.create(ministerio=m, nome_igreja='Indep Ok', tipo_igreja='independente')
        u = self._make_user('u_ind', [self.g_admin, self.g_sec], [indep], ministerio=m)
        ctxs = [c for c in resolver_contextos_atuacao(u) if c.tipo == 'secretario-local']
        self.assertEqual([c.igreja_id for c in ctxs], [indep.id])
        self.assertTrue(user_can_access_page(u, 'dashboard_secretaria', igreja=indep))

    def test_admin_mais_secretario_local_regional_ou_congregacao_negado(self):
        u_reg = self._make_user('u_reg', [self.g_admin, self.g_sec], [self.regional])
        u_cong = self._make_user('u_cong', [self.g_admin, self.g_sec], [self.congregacao])
        self.assertEqual([c for c in resolver_contextos_atuacao(u_reg) if c.tipo == 'secretario-local'], [])
        self.assertEqual([c for c in resolver_contextos_atuacao(u_cong) if c.tipo == 'secretario-local'], [])
        self.assertFalse(user_can_access_page(u_reg, 'dashboard_secretaria', igreja=self.regional))
        self.assertFalse(user_can_access_page(u_cong, 'dashboard_secretaria', igreja=self.congregacao))

    def test_admin_mais_secretario_local_independente_nao_principal_negado(self):
        m = Ministerio.objects.create(nome_fantasia='Min IndNP', administrador_principal=self.admin_principal, ativo=True)
        sede = Igreja.objects.filter(ministerio=m, tipo_igreja='sede').order_by('id').first()
        indep = Igreja.objects.create(ministerio=m, nome_igreja='Reg NP', tipo_igreja='regional', igreja_superior=sede)
        Igreja.objects.filter(pk=indep.pk).update(tipo_igreja='independente', igreja_superior_id=None)
        indep.refresh_from_db()
        u = self._make_user('u_indnp', [self.g_admin, self.g_sec], [indep], ministerio=m)
        self.assertFalse(igreja_e_unidade_principal_do_ministerio(indep))
        self.assertEqual([c for c in resolver_contextos_atuacao(u) if c.tipo == 'secretario-local'], [])
        self.assertFalse(user_can_access_page(u, 'dashboard_secretaria', igreja=indep))

    def test_admin_vinculos_simultaneos_sede_e_congregacao_so_sede_para_secretario_local(self):
        u = self._make_user('u_mix', [self.g_admin, self.g_sec], [self.sede, self.congregacao])
        ctxs = [c for c in resolver_contextos_atuacao(u) if c.tipo == 'secretario-local']
        self.assertEqual([c.igreja_id for c in ctxs], [self.sede.id])
        self.assertTrue(user_can_access_page(u, 'dashboard_secretaria', igreja=self.sede))
        self.assertFalse(user_can_access_page(u, 'dashboard_secretaria', igreja=self.congregacao))

    def test_admin_sem_secretario_local_nao_recebe_atuacao_secretario_local(self):
        u = self._make_user('u_admin', [self.g_admin], [self.sede])
        self.assertEqual([c for c in resolver_contextos_atuacao(u) if c.tipo == 'secretario-local'], [])
        self.assertTrue(any(c.tipo == 'admin-ministerio' for c in resolver_contextos_atuacao(u)))
        self.assertTrue(user_can_access_page(u, 'dashboard_secretaria', igreja=self.sede))

    def test_secretario_local_legitimo_sem_admin_preservado(self):
        u = self._make_user('u_sec_puro', [self.g_sec], [self.congregacao])
        ctxs = [c for c in resolver_contextos_atuacao(u) if c.tipo == 'secretario-local']
        self.assertEqual([c.igreja_id for c in ctxs], [self.congregacao.id])
        self.assertTrue(user_can_access_page(u, 'dashboard_secretaria', igreja=self.congregacao))

    def test_secretaria_ministerial_inalterada(self):
        u = self._make_user('u_secmin', [self.g_secmin], [])
        ctxs = resolver_contextos_atuacao(u)
        self.assertTrue(any(c.tipo == 'secretaria-ministerial' for c in ctxs))
        self.assertFalse(any(c.tipo == 'secretario-local' for c in ctxs))

    # ---- 3. Selecao forcada / sessao / endpoints ----
    def test_selecao_forcada_contexto_incompativel_nao_ativa(self):
        u = self._make_user('u_forcado', [self.g_admin, self.g_sec], [self.regional])
        self.client.force_login(u)
        bad_key = f"secretario-local:igreja:{self.regional.id}"
        self.assertIsNone(obter_contexto_atuacao(u, bad_key))
        url = reverse('contas:contexto_atuacao')
        resp = self.client.post(url, {'chave': bad_key, 'next': '/secretaria/dashboard/'}, follow=False)
        self.assertIn(resp.status_code, (200, 302, 400, 403))
        session = self.client.session
        self.assertNotEqual(session.get(CONTEXTO_ATUACAO_SESSION_KEY), bad_key)
        resp2 = self.client.get('/secretaria/dashboard/', follow=False)
        self.assertIn(resp2.status_code, (302, 403))

    def test_contexto_previamente_selecionado_incompativel_e_limpo(self):
        u = self._make_user('u_stale', [self.g_admin, self.g_sec], [self.sede, self.congregacao])
        self.client.force_login(u)
        session = self.client.session
        session[CONTEXTO_ATUACAO_SESSION_KEY] = f"secretario-local:igreja:{self.congregacao.id}"
        session['igreja_ativa_id'] = self.congregacao.id
        session['ministerio_ativo_id'] = self.ministerio.id
        session.save()
        resp = self.client.get('/secretaria/dashboard/', follow=False)
        self.assertIn(resp.status_code, (302, 403))

    def test_endpoints_get_e_post_secretaria_negados_para_atuacao_incompativel(self):
        u = self._make_user('u_post', [self.g_admin, self.g_sec], [self.congregacao])
        self._login_ativar_contexto(u, self.congregacao)
        session = self.client.session
        session[CONTEXTO_ATUACAO_SESSION_KEY] = f"secretario-local:igreja:{self.congregacao.id}"
        session['igreja_ativa_id'] = self.congregacao.id
        session.save()
        r = self._statuses_secretaria()
        self.assertIn(r['dashboard'], (302, 403))
        self.assertIn(r['pessoas'], (302, 403))
        self.assertIn(r['cadastro_premium'], (302, 403))

        # POST tentativa de gravacao fora do escopo nao deve produzir efeito
        Tag = None
        before = 0
        try:
            from secretaria.models import Tag as _Tag
            Tag = _Tag
            before = Tag.objects.count()
        except Exception:
            Tag = None
        resp = self.client.post('/secretaria/tags/criar/', {'nome': 'TAG_NAO_DEVE', 'cor': '#ff0000'}, follow=False)
        self.assertIn(resp.status_code, (302, 403, 404, 405))
        if Tag is not None:
            self.assertEqual(Tag.objects.count(), before)

    def test_isolamento_entre_ministerios(self):
        outro_admin = User.objects.create_user('owner2', password='x')
        outro = Ministerio.objects.create(nome_fantasia='Min Outro', administrador_principal=outro_admin, ativo=True)
        sede_outro = Igreja.objects.create(ministerio=outro, nome_igreja='Sede Outro', tipo_igreja='sede')
        u = self._make_user('u_iso', [self.g_admin, self.g_sec], [self.sede])
        u.perfil.igrejas_permitidas.add(sede_outro)
        ctxs = [c for c in resolver_contextos_atuacao(u) if c.tipo == 'secretario-local']
        self.assertTrue(all(c.ministerio_id == self.ministerio.id for c in ctxs))
        self.assertFalse(any(c.igreja_id == sede_outro.id for c in ctxs))

    # ---- 4. Preservacao de outras capacidades ----
    def test_admin_secretario_local_pastor_local_preserva_capacidade_pastoral(self):
        # acumulo admin+sec_local NAO deve remover capacidade pastoral legitima
        u = self._make_user('u_pastor', [self.g_admin, self.g_sec, self.g_pastor], [self.congregacao])
        # atuacao secretario-local (acumulada) NAO deve ser derivada para congregacao nao-principal
        self.assertFalse(any(c.tipo == 'secretario-local' and c.igreja_id == self.congregacao.id for c in resolver_contextos_atuacao(u)))
        # mas o vinculo local do Pastor Local nao deve ser bloqueado pelo acumulo sec_local/admin
        from contas.page_permissions import pode_acessar_secretaria_legado
        self.assertTrue(pode_acessar_secretaria_legado(u, igreja=self.congregacao))
        # capacidade pastoral legítima (prova híbrida existente) permanece avaliada pelo seu próprio ramo
        self.assertTrue(pode_acessar_secretaria(u, igreja=self.congregacao))

    def test_admin_secretario_local_tesoureiro_preserva_tesouraria(self):
        u = self._make_user('u_tes', [self.g_admin, self.g_sec, self.g_tes], [self.congregacao])
        self.assertFalse(user_can_access_page(u, 'dashboard_secretaria', igreja=self.congregacao))
        ctxs = resolver_contextos_atuacao(u)
        self.assertTrue(any(c.tipo == 'tesoureiro' and c.igreja_id == self.congregacao.id for c in ctxs))

    def test_admin_secretario_local_papel_ministerial_preservado(self):
        u = self._make_user('u_min', [self.g_admin, self.g_sec, self.g_secmin], [self.congregacao])
        ctxs = resolver_contextos_atuacao(u)
        self.assertTrue(any(c.tipo == 'secretaria-ministerial' for c in ctxs))
        self.assertFalse(any(c.tipo == 'secretario-local' and c.igreja_id == self.congregacao.id for c in ctxs))

    # ---- 5. Admin principal por vinculo (sem grupo explicito no form) ----
    def test_admin_principal_por_vinculo_reconhecido_no_runtime(self):
        u = self.admin_principal
        u.groups.add(self.g_sec)
        p, _ = PerfilUsuario.objects.get_or_create(user=u, defaults={'ministerio': self.ministerio})
        p.ministerio = self.ministerio
        p.save()
        p.igrejas_permitidas.add(self.congregacao)
        self.assertFalse(user_can_access_page(u, 'dashboard_secretaria', igreja=self.congregacao))
        self.assertEqual([c for c in resolver_contextos_atuacao(u) if c.tipo == 'secretario-local' and c.igreja_id == self.congregacao.id], [])

    def test_form_nao_bloqueia_igreja_compartilhada_por_outra_atuacao_legitima(self):
        # Limitação de modelo: igrejas_permitidas é compartilhado. O form NÃO deve forçar remoção.
        form = EditarPapeisUsuarioForm(
            data={
                'grupos': [self.g_admin.id, self.g_sec.id, self.g_tes.id],
                'igrejas_permitidas': [self.congregacao.id],
            },
            ministerio=self.ministerio,
        )
        self.assertTrue(form.is_valid(), form.errors.as_json())


