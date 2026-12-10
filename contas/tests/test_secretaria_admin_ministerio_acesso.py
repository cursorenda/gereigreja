from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.utils import timezone

from configuracao.models import AssinaturaMinisterio, Igreja, Ministerio, PerfilUsuario, Plano
from contas.constants import ADMIN_MINISTERIO, MEMBRO_COMUM
from contas.contexto_atuacao import resolver_contextos_atuacao
from contas.page_permissions import user_can_access_page
from secretaria.models import Membro, StatusPessoa, TipoPessoa


User = get_user_model()


class SecretariaAdminMinisterioAcessoTests(TestCase):
    def setUp(self):
        self.group_admin, _ = Group.objects.get_or_create(name=ADMIN_MINISTERIO)
        self.group_membro, _ = Group.objects.get_or_create(name=MEMBRO_COMUM)
        self.admin = User.objects.create_user('adminp', password='x')
        self.ministerio = Ministerio.objects.create(
            nome_fantasia='Min Teste', administrador_principal=self.admin, ativo=True,
        )
        self.igreja_indep = Igreja.objects.create(
            ministerio=self.ministerio, nome_igreja='Igreja Indep', tipo_igreja='independente',
        )
        self.igreja_sede = Igreja.objects.create(
            ministerio=self.ministerio, nome_igreja='Igreja Sede', tipo_igreja='sede',
        )
        self.igreja_regional = Igreja.objects.create(
            ministerio=self.ministerio, nome_igreja='Igreja Regional', tipo_igreja='regional',
        )
        self.igreja_congregacao = Igreja.objects.create(
            ministerio=self.ministerio, nome_igreja='Igreja Cong', tipo_igreja='congregacao',
        )
        self.user = User.objects.create_user('gabrieltest', password='Test12345!')
        self.user.groups.add(self.group_admin)
        self.perfil = PerfilUsuario.objects.create(user=self.user, ministerio=self.ministerio)
        if hasattr(self.perfil, 'igreja_ativa_id'):
            self.perfil.igreja_ativa = self.igreja_indep
            self.perfil.save(update_fields=['igreja_ativa'])
        self.perfil.igrejas_permitidas.add(self.igreja_indep, self.igreja_sede, self.igreja_regional, self.igreja_congregacao)
        self.plano = Plano.objects.create(
            codigo_plano='pioneiro_t', nome='Pioneiro T', preco_mensal=0, ativo=True, is_visible=True,
            permite_modulo_secretaria=True, permite_modulo_agenda=True, permite_modulo_eventos=True,
            permite_modulo_escola_biblica=True, permite_modulo_financeiro=True,
            permite_modulo_comunicacao=False, permite_suporte_tickets=True, suporte_prioritario=False,
            limite_membros=100, limite_igrejas=1,
        )
        self.assinatura = AssinaturaMinisterio.objects.create(
            ministerio=self.ministerio, plano=self.plano, status='ativa',
            data_inicio=timezone.now() - timedelta(days=10),
        )

    def _login_contexto(self, igreja, papel_hint='admin'):
        self.client.force_login(self.user)
        ctxs = resolver_contextos_atuacao(self.user)
        chosen = None
        for x in ctxs:
            if x.igreja_id == igreja.id and papel_hint.lower() in (x.papel or '').lower():
                chosen = x; break
        if not chosen:
            for x in ctxs:
                if x.igreja_id == igreja.id:
                    chosen = x; break
        if not chosen and ctxs:
            chosen = ctxs[0]
        session = self.client.session
        if chosen:
            session['contexto_atuacao'] = chosen.chave
        session['igreja_ativa_id'] = igreja.id
        session['ministerio_ativo_id'] = self.ministerio.id
        session.save()
        return chosen

    def _get_statuses(self, igreja):
        self._login_contexto(igreja)
        urls = {
            'dashboard': '/secretaria/',
            'pessoas': '/secretaria/pessoas/',
            'cargos': '/secretaria/cargos/',
            'relatorio': '/secretaria/relatorio/reuniao-membros/',
            'tag_criar': '/secretaria/tags/criar/',
        }
        return {name: self.client.get(url, follow=False).status_code for name, url in urls.items()}

    def test_admin_ministerio_independente_acessa_secretaria_rotas_criticas(self):
        r = self._get_statuses(self.igreja_indep)
        self.assertEqual(r['dashboard'], 200)
        self.assertEqual(r['pessoas'], 200)
        self.assertEqual(r['cargos'], 200)
        self.assertEqual(r['relatorio'], 200)
        self.assertNotEqual(r['tag_criar'], 403)

    def test_admin_ministerio_sede_acessa_secretaria_rotas_criticas(self):
        r = self._get_statuses(self.igreja_sede)
        self.assertEqual(r['dashboard'], 200)
        self.assertEqual(r['pessoas'], 200)
        self.assertEqual(r['cargos'], 200)
        self.assertEqual(r['relatorio'], 200)
        self.assertNotEqual(r['tag_criar'], 403)

    def test_policy_permite_admin_ministerio_em_sede_e_independente(self):
        req = type('R', (), {'user': self.user, 'igreja_ativa': self.igreja_sede})()
        self.assertTrue(user_can_access_page(self.user, 'secretaria_cargos', request=req, igreja=self.igreja_sede))
        self.assertTrue(user_can_access_page(self.user, 'secretaria_tags', request=req, igreja=self.igreja_sede))
        self.assertTrue(user_can_access_page(self.user, 'secretaria_relatorios', request=req, igreja=self.igreja_sede))
        req2 = type('R', (), {'user': self.user, 'igreja_ativa': self.igreja_indep})()
        self.assertTrue(user_can_access_page(self.user, 'secretaria_cargos', request=req2, igreja=self.igreja_indep))

    def test_policy_nega_igreja_de_outro_ministerio(self):
        admin2 = User.objects.create_user('admin2', password='x')
        outro_min = Ministerio.objects.create(nome_fantasia='Outro Min', administrador_principal=admin2, ativo=True)
        outra = Igreja.objects.create(ministerio=outro_min, nome_igreja='Outra', tipo_igreja='independente')
        req = type('R', (), {'user': self.user, 'igreja_ativa': outra})()
        self.assertFalse(user_can_access_page(self.user, 'secretaria_cargos', request=req, igreja=outra))
        self.assertFalse(user_can_access_page(self.user, 'secretaria_tags', request=req, igreja=outra))
        self.assertFalse(user_can_access_page(self.user, 'secretaria_relatorios', request=req, igreja=outra))

    def test_policy_nega_regional_e_congregacao_para_admin_ministerio(self):
        for igreja, key in [(self.igreja_regional, 'secretaria_cargos'), (self.igreja_congregacao, 'secretaria_cargos')]:
            req = type('R', (), {'user': self.user, 'igreja_ativa': igreja})()
            self.assertFalse(user_can_access_page(self.user, key, request=req, igreja=igreja))
        req = type('R', (), {'user': self.user, 'igreja_ativa': self.igreja_regional})()
        self.assertFalse(user_can_access_page(self.user, 'secretaria_tags', request=req, igreja=self.igreja_regional))
        self.assertFalse(user_can_access_page(self.user, 'secretaria_relatorios', request=req, igreja=self.igreja_regional))

    def test_sem_contexto_de_atuacao_redireciona_ou_nega(self):
        self.client.force_login(self.user)
        session = self.client.session
        session['igreja_ativa_id'] = self.igreja_indep.id
        session.pop('contexto_atuacao', None)
        session.save()
        r = self.client.get('/secretaria/cargos/', follow=False)
        self.assertIn(r.status_code, (302, 403))

    def test_contexto_incompativel_membro_nega_cargos(self):
        self.user.groups.add(self.group_membro)
        self.client.force_login(self.user)
        ctxs = resolver_contextos_atuacao(self.user)
        membro_ctx = next((x for x in ctxs if getattr(x, 'tipo', '') == 'membro'), None)
        session = self.client.session
        if membro_ctx:
            session['contexto_atuacao'] = membro_ctx.chave
        else:
            session['contexto_atuacao'] = 'membro:fake'
        session['igreja_ativa_id'] = self.igreja_indep.id
        session.save()
        r = self.client.get('/secretaria/cargos/', follow=False)
        self.assertIn(r.status_code, (302, 403))

    def test_modulo_secretaria_desabilitado_nega_policy(self):
        self.plano.permite_modulo_secretaria = False
        self.plano.save(update_fields=['permite_modulo_secretaria'])
        req = type('R', (), {'user': self.user, 'igreja_ativa': self.igreja_indep})()
        self.assertFalse(user_can_access_page(self.user, 'secretaria_cargos', request=req, igreja=self.igreja_indep))
        self.assertFalse(user_can_access_page(self.user, 'secretaria_tags', request=req, igreja=self.igreja_indep))
        self.assertFalse(user_can_access_page(self.user, 'secretaria_relatorios', request=req, igreja=self.igreja_indep))

    def test_assinatura_irregular_redireciona_cargos(self):
        self.assinatura.status = 'vencida'
        self.assinatura.save(update_fields=['status'])
        self._login_contexto(self.igreja_indep)
        r = self.client.get('/secretaria/cargos/', follow=False)
        self.assertEqual(r.status_code, 302)
        self.assertIn('/configuracao/assinatura', r.get('Location', ''))

    def test_assinatura_irregular_nao_bloqueia_dashboard_por_decorator_de_assinatura(self):
        # Dashboard não usa verificar_assinatura_valida (regra específica da view).
        self.assinatura.status = 'vencida'
        self.assinatura.save(update_fields=['status'])
        self._login_contexto(self.igreja_indep)
        r = self.client.get('/secretaria/', follow=False)
        location = r.get('Location', '')
        self.assertNotIn('/configuracao/assinatura', location)

    def test_relatorio_reuniao_membros_mostra_apenas_igreja_autorizada_e_estado_vazio(self):
        tipo_membro, _ = TipoPessoa.objects.get_or_create(nome='Membro')
        tipo_obreiro, _ = TipoPessoa.objects.get_or_create(nome='Obreiro')
        status_ativo, _ = StatusPessoa.objects.get_or_create(nome='Ativo')
        # membro elegível na igreja indep
        Membro.objects.create(nome='Joao Elegivel', igreja=self.igreja_indep, tipo_pessoa=tipo_membro, status_pessoa=status_ativo)
        # membro em outra igreja (não deve vazar)
        Membro.objects.create(nome='Maria Outra Igreja', igreja=self.igreja_sede, tipo_pessoa=tipo_membro, status_pessoa=status_ativo)

        self._login_contexto(self.igreja_indep)
        r = self.client.get('/secretaria/relatorio/reuniao-membros/', follow=False)
        self.assertEqual(r.status_code, 200)
        body = r.content.decode('utf-8', errors='ignore')
        self.assertIn('Igreja Indep', body)
        self.assertIn('Joao Elegivel', body)
        self.assertNotIn('Maria Outra Igreja', body)

        # estado vazio (igreja sem elegíveis)
        igreja_vazia = Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Igreja Vazia', tipo_igreja='independente')
        self.perfil.igrejas_permitidas.add(igreja_vazia)
        self._login_contexto(igreja_vazia)
        r2 = self.client.get('/secretaria/relatorio/reuniao-membros/', follow=False)
        self.assertEqual(r2.status_code, 200)
        body2 = r2.content.decode('utf-8', errors='ignore')
        self.assertIn('Igreja Vazia', body2)
        self.assertNotIn('Joao Elegivel', body2)
