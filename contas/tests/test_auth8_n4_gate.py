from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase, override_settings
from django.test import Client
from django.urls import reverse

from django.utils import timezone
from datetime import timedelta
from configuracao.models import Igreja, Ministerio, PerfilUsuario, Plano, AssinaturaMinisterio
from contas.constants import ADMIN_MINISTERIO, PASTOR_LOCAL, SECRETARIO_LOCAL
from contas.contexto_atuacao import resolver_contextos_atuacao
from contas.page_permissions import igreja_e_unidade_principal_do_ministerio, pode_acessar_secretaria, user_can_access_page
from secretaria.models import Pessoa, StatusPessoa, TipoPessoa
from tests.support.pastoral import pastor_explicito_para_teste
from tests.support.pessoa_usuario import criar_pessoa_com_usuario_coerente, operador_tecnico_pessoa_usuario_para_teste

User = get_user_model()


@override_settings(SETTINGS_MODULE='core.settings_test')
class Auth8UnitPrincipalConsistencyTests(TestCase):
    def setUp(self):
        self.g_admin, _ = Group.objects.get_or_create(name=ADMIN_MINISTERIO)
        self.g_sec, _ = Group.objects.get_or_create(name=SECRETARIO_LOCAL)
        self.g_pastor, _ = Group.objects.get_or_create(name=PASTOR_LOCAL)
        self.owner = User.objects.create_user('owner_a8', password='x')
        self.min = Ministerio.objects.create(nome_fantasia='Min A8', administrador_principal=self.owner, ativo=True)
        self.sede = Igreja.objects.filter(ministerio=self.min, tipo_igreja='sede').order_by('id').first()
        if not self.sede:
            self.sede = Igreja.objects.create(ministerio=self.min, nome_igreja='Sede', tipo_igreja='sede')
        self.reg = Igreja.objects.create(ministerio=self.min, nome_igreja='Regional', tipo_igreja='regional', igreja_superior=self.sede)
        self.cong = Igreja.objects.create(ministerio=self.min, nome_igreja='Cong', tipo_igreja='congregacao', igreja_superior=self.reg)
        self.tipo, _ = TipoPessoa.objects.get_or_create(nome='Membro')
        self.status, _ = StatusPessoa.objects.get_or_create(nome='Ativo')
        plano = Plano.objects.create(codigo_plano='p_a8', nome='PA8', preco_mensal=0, ativo=True, is_visible=True,
            permite_modulo_secretaria=True, permite_modulo_agenda=True, permite_modulo_eventos=True,
            permite_modulo_escola_biblica=True, permite_modulo_financeiro=True,
            permite_modulo_comunicacao=False, permite_suporte_tickets=True, suporte_prioritario=False,
            limite_membros=100, limite_igrejas=10)
        AssinaturaMinisterio.objects.create(ministerio=self.min, plano=plano, status='ativa', data_inicio=timezone.now()-timedelta(days=1))

    def _user(self, name, grupos, igrejas, ministerio=None):
        m = ministerio or self.min
        u = User.objects.create_user(name, password='TestPass!123')
        u.groups.add(*grupos)
        p = PerfilUsuario.objects.create(user=u, ministerio=m)
        p.igrejas_permitidas.add(*igrejas)
        return u

    def test_sede_valida_vinculada(self):
        self.assertTrue(igreja_e_unidade_principal_do_ministerio(self.sede))

    def test_igreja_de_outro_ministerio_nao_vaza(self):
        other_owner = User.objects.create_user('owner_other', password='x')
        other = Ministerio.objects.create(nome_fantasia='Min B', administrador_principal=other_owner, ativo=True)
        other_sede = Igreja.objects.filter(ministerio=other, tipo_igreja='sede').order_by('id').first()
        self.assertTrue(igreja_e_unidade_principal_do_ministerio(other_sede))
        # usuário do min A vinculado por engano a igreja de outro ministério: filtro por ministerio do perfil exclui
        u = self._user('u_cross', [self.g_admin, self.g_sec], [other_sede])
        ctxs = [c for c in resolver_contextos_atuacao(u) if c.tipo == 'secretario-local']
        self.assertEqual(ctxs, [])
        self.assertFalse(pode_acessar_secretaria(u, request=None, igreja=other_sede))

    def test_reclassificacao_apos_contexto_nega(self):
        u = self._user('u_reclass', [self.g_admin, self.g_sec], [self.sede])
        self.assertEqual(len([c for c in resolver_contextos_atuacao(u) if c.tipo == 'secretario-local']), 1)
        # reclassifica sede -> regional (estado atual inválido)
        Igreja.objects.filter(pk=self.sede.pk).update(tipo_igreja='regional', igreja_superior_id=self.sede.pk)
        sede_fresh = Igreja.objects.get(pk=self.sede.pk)
        self.assertFalse(igreja_e_unidade_principal_do_ministerio(sede_fresh))
        self.assertFalse(pode_acessar_secretaria(u, request=None, igreja=sede_fresh))
        self.assertEqual([c for c in resolver_contextos_atuacao(u) if c.tipo == 'secretario-local'], [])
