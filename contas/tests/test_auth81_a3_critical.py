# -*- coding: utf-8 -*-
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta

from configuracao.models import Igreja, Ministerio, PerfilUsuario, Plano, AssinaturaMinisterio
from contas.constants import ADMIN_MINISTERIO, SECRETARIO_LOCAL
from contas.contexto_atuacao import resolver_contextos_atuacao
from secretaria.models import Pessoa, StatusPessoa, TipoPessoa, Tag

User = get_user_model()


def _mk_plano(ministerio, codigo='p'):
    plano = Plano.objects.create(codigo_plano=codigo, nome=codigo, preco_mensal=0, ativo=True, is_visible=True,
        permite_modulo_secretaria=True, permite_modulo_agenda=True, permite_modulo_eventos=True,
        permite_modulo_escola_biblica=True, permite_modulo_financeiro=True,
        permite_modulo_comunicacao=False, permite_suporte_tickets=True, suporte_prioritario=False,
        limite_membros=200, limite_igrejas=20)
    AssinaturaMinisterio.objects.create(ministerio=ministerio, plano=plano, status='ativa', data_inicio=timezone.now()-timedelta(days=1))
    return plano


@override_settings(SETTINGS_MODULE='core.settings_test')
class Auth81CriticalA3Tests(TestCase):
    def setUp(self):
        self.client = Client()
        self.g_admin, _ = Group.objects.get_or_create(name=ADMIN_MINISTERIO)
        self.g_sec, _ = Group.objects.get_or_create(name=SECRETARIO_LOCAL)
        self.tipo, _ = TipoPessoa.objects.get_or_create(nome='Membro')
        self.status, _ = StatusPessoa.objects.get_or_create(nome='Ativo')

        # Ministerio A (alvo)
        self.owner_a = User.objects.create_user('owner_a', password='x')
        self.min_a = Ministerio.objects.create(nome_fantasia='Min A', administrador_principal=self.owner_a, ativo=True)
        self.sede_a = Igreja.objects.filter(ministerio=self.min_a, tipo_igreja='sede').order_by('id').first()
        if not self.sede_a:
            self.sede_a = Igreja.objects.create(ministerio=self.min_a, nome_igreja='Sede A', tipo_igreja='sede')
        self.cong_a = Igreja.objects.create(ministerio=self.min_a, nome_igreja='Cong A', tipo_igreja='congregacao', igreja_superior=self.sede_a)
        _mk_plano(self.min_a, 'pa81')
        self.alvo_a = Pessoa.objects.create(nome='Alvo A', igreja=self.sede_a, tipo_pessoa=self.tipo, status_pessoa=self.status)

        # Ministerio B (isolamento)
        self.owner_b = User.objects.create_user('owner_b', password='x')
        self.min_b = Ministerio.objects.create(nome_fantasia='Min B', administrador_principal=self.owner_b, ativo=True)
        self.sede_b = Igreja.objects.filter(ministerio=self.min_b, tipo_igreja='sede').order_by('id').first()
        if not self.sede_b:
            self.sede_b = Igreja.objects.create(ministerio=self.min_b, nome_igreja='Sede B', tipo_igreja='sede')
        _mk_plano(self.min_b, 'pb81')
        self.alvo_b = Pessoa.objects.create(nome='Alvo B', igreja=self.sede_b, tipo_pessoa=self.tipo, status_pessoa=self.status)

        # Usuario legitimo: admin+sec vinculado à sede A (unidade principal) -> permitido
        self.u_ok = User.objects.create_user('ok_a81', password='TestPass!123')
        self.u_ok.groups.add(self.g_admin, self.g_sec)
        p = PerfilUsuario.objects.create(user=self.u_ok, ministerio=self.min_a)
        p.igrejas_permitidas.add(self.sede_a)

        # Usuario incompativel: admin+sec vinculado apenas à cong A (não principal) -> negado
        self.u_bad = User.objects.create_user('bad_a81', password='TestPass!123')
        self.u_bad.groups.add(self.g_admin, self.g_sec)
        p2 = PerfilUsuario.objects.create(user=self.u_bad, ministerio=self.min_a)
        p2.igrejas_permitidas.add(self.cong_a)

    def _login_com_contexto(self, user, igreja, tipo='secretario-local'):
        self.client.force_login(user)
        ctxs = resolver_contextos_atuacao(user)
        alvo = None
        for c in ctxs:
            if c.tipo == tipo and c.igreja_id == igreja.id:
                alvo = c
                break
        if alvo is None:
            # tentar ativar qualquer contexto disponível (para cenários de negação)
            if ctxs:
                alvo = ctxs[0]
        if alvo is not None:
            resp = self.client.post(reverse('contas:contexto_atuacao'), {'chave': alvo.chave}, follow=False)
            return resp
        return None

    def _set_igreja_ativa(self, igreja):
        session = self.client.session
        session['igreja_ativa_id'] = igreja.id
        session['igreja_ativa_nome'] = igreja.nome_igreja
        session.save()

    # A. Isolamento entre ministerios
    def test_visualizar_ficha_outro_ministerio_negado(self):
        self._login_com_contexto(self.u_ok, self.sede_a)
        self._set_igreja_ativa(self.sede_a)
        resp = self.client.get(reverse('secretaria:detalhe_membro', args=[self.alvo_b.pk]))
        self.assertIn(resp.status_code, (302, 403, 404))

    def test_editar_ficha_outro_ministerio_post_sem_efeito(self):
        self._login_com_contexto(self.u_ok, self.sede_a)
        self._set_igreja_ativa(self.sede_a)
        before = Pessoa.objects.get(pk=self.alvo_b.pk).nome
        resp = self.client.post(reverse('secretaria:editar_membro', args=[self.alvo_b.pk]), {
            'nome': 'HACKED', 'status_pessoa': self.status.pk, 'tipo_pessoa': self.tipo.pk,
        })
        self.assertIn(resp.status_code, (302, 403, 404))
        self.alvo_b.refresh_from_db()
        self.assertEqual(self.alvo_b.nome, before)

    # B. Operações Secretaria - legítimo
    def test_listagem_pessoas_legitimo(self):
        self._login_com_contexto(self.u_ok, self.sede_a)
        self._set_igreja_ativa(self.sede_a)
        resp = self.client.get(reverse('secretaria:lista_pessoas'))
        self.assertNotIn(resp.status_code, (403,))

    def test_visualizar_ficha_legitimo(self):
        self._login_com_contexto(self.u_ok, self.sede_a)
        self._set_igreja_ativa(self.sede_a)
        resp = self.client.get(reverse('secretaria:detalhe_membro', args=[self.alvo_a.pk]))
        self.assertNotIn(resp.status_code, (403, 404))

    # B. incompatível (admin+sec só em congregação, não principal) - negado sem efeito
    def test_dashboard_negado_incompativel(self):
        # sem contexto secretario-local válido disponível; força login
        self.client.force_login(self.u_bad)
        self._set_igreja_ativa(self.cong_a)
        resp = self.client.get(reverse('secretaria:dashboard'))
        self.assertIn(resp.status_code, (302, 403))

    def test_cadastro_premium_get_negado_incompativel(self):
        self.client.force_login(self.u_bad)
        self._set_igreja_ativa(self.cong_a)
        resp = self.client.get(reverse('secretaria:cadastrar_membro_premium'))
        self.assertIn(resp.status_code, (302, 403))

    def test_cadastro_premium_post_negado_sem_criar(self):
        self.client.force_login(self.u_bad)
        self._set_igreja_ativa(self.cong_a)
        before = Pessoa.objects.filter(igreja=self.cong_a).count()
        resp = self.client.post(reverse('secretaria:cadastrar_membro_premium'), {'nome': 'Novo Indevido'})
        self.assertIn(resp.status_code, (302, 403, 400))
        self.assertEqual(Pessoa.objects.filter(igreja=self.cong_a).count(), before)

    def test_editar_ficha_post_incompativel_sem_efeito(self):
        self.client.force_login(self.u_bad)
        self._set_igreja_ativa(self.cong_a)
        before = Pessoa.objects.get(pk=self.alvo_a.pk).nome
        # alvo_a é da sede A; usuário bad nem é da sede A -> deve negar
        resp = self.client.post(reverse('secretaria:editar_membro', args=[self.alvo_a.pk]), {
            'nome': 'HACKED2', 'status_pessoa': self.status.pk, 'tipo_pessoa': self.tipo.pk,
        })
        self.assertIn(resp.status_code, (302, 403, 404))
        self.alvo_a.refresh_from_db()
        self.assertEqual(self.alvo_a.nome, before)

    def test_confirmar_conferencia_ficha_post_incompativel_sem_efeito(self):
        self.client.force_login(self.u_bad)
        self._set_igreja_ativa(self.cong_a)
        alvo = Pessoa.objects.create(nome='Alvo Conferencia', igreja=self.cong_a, tipo_pessoa=self.tipo, status_pessoa=self.status)
        before = (alvo.nome, alvo.status_pessoa_id)
        resp = self.client.post(reverse('secretaria:confirmar_ficha_jornada', args=[alvo.pk]), {'confirmar': '1'})
        self.assertIn(resp.status_code, (302, 403, 404))
        alvo.refresh_from_db()
        self.assertEqual((alvo.nome, alvo.status_pessoa_id), before)

    def test_criar_tag_incompativel_sem_efeito(self):
        self.client.force_login(self.u_bad)
        self._set_igreja_ativa(self.cong_a)
        before = Tag.objects.count()
        resp = self.client.post(reverse('secretaria:criar_tag'), {'nome': 'TAG_INDEVIDA', 'cor': '#ff0000'})
        self.assertIn(resp.status_code, (302, 403, 400))
        self.assertEqual(Tag.objects.count(), before)

    # C. Contexto ativo e revogação
    def test_selecao_contexto_incompativel_por_view_negada(self):
        # usuário bad não tem contexto secretario-local válido (cong não é principal)
        self.client.force_login(self.u_bad)
        # tenta ativar chave forjada/incompatível
        resp = self.client.post(reverse('contas:contexto_atuacao'), {'chave': f'secretario-local:igreja:{self.cong_a.pk}'}, follow=False)
        # deve redirecionar de volta para seleção (não ativar)
        self.assertIn(resp.status_code, (302, 200))
        # sessão não deve ter contexto ativo secretario-local dessa cong
        session = self.client.session
        self.assertNotEqual(session.get('contexto_atuacao_tipo'), 'secretario-local')
        # e acesso real continua negado
        self._set_igreja_ativa(self.cong_a)
        resp2 = self.client.get(reverse('secretaria:dashboard'))
        self.assertIn(resp2.status_code, (302, 403))

    def test_revogacao_vinculo_apos_selecao_bloqueia_acesso_real(self):
        # legitimo seleciona contexto válido
        self._login_com_contexto(self.u_ok, self.sede_a)
        self._set_igreja_ativa(self.sede_a)
        ok = self.client.get(reverse('secretaria:dashboard'))
        self.assertNotEqual(ok.status_code, 403)
        # revoga vínculo
        self.u_ok.perfil.igrejas_permitidas.clear()
        # mesma sessão tenta acessar
        resp = self.client.get(reverse('secretaria:dashboard'))
        self.assertIn(resp.status_code, (302, 403))
        resp2 = self.client.get(reverse('secretaria:lista_pessoas'))
        self.assertIn(resp2.status_code, (302, 403))

    # D. Consistência unidade principal
    def test_reclassificacao_apos_ativacao_invalida(self):
        self._login_com_contexto(self.u_ok, self.sede_a)
        self._set_igreja_ativa(self.sede_a)
        ok = self.client.get(reverse('secretaria:dashboard'))
        self.assertNotEqual(ok.status_code, 403)
        # reclassifica sede -> regional (invalida unidade principal)
        Igreja.objects.filter(pk=self.sede_a.pk).update(tipo_igreja='regional')
        resp = self.client.get(reverse('secretaria:dashboard'))
        self.assertIn(resp.status_code, (302, 403))

    def test_sede_removida_ou_reclassificada_e_outra_sede_unica_nao_convalida_referencia_antiga(self):
        # cenário: sede_a era válida; torna-se obsoleta (reclassificada como regional) e
        # cong_a passa a ser sede única. Referência antiga (id da antiga sede) NÃO pode
        # ser convalidada só porque existe outra sede válida.
        self._login_com_contexto(self.u_ok, self.sede_a)
        self._set_igreja_ativa(self.sede_a)
        old_id = self.sede_a.pk
        # reclassifica sede_a para regional (deixa de ser principal) e promove cong_a como sede única
        Igreja.objects.filter(pk=self.sede_a.pk).update(tipo_igreja='regional')
        Igreja.objects.filter(pk=self.cong_a.pk).update(tipo_igreja='sede', igreja_superior_id=None)
        # sessão ainda referencia igreja antiga (agora não-principal)
        session = self.client.session
        session['igreja_ativa_id'] = old_id
        session['igreja_ativa_nome'] = 'Sede A antiga'
        session.save()
        resp = self.client.get(reverse('secretaria:dashboard'))
        self.assertIn(resp.status_code, (302, 403))
        # contexto antigo não pode ser reativado por chave antiga
        resp2 = self.client.post(reverse('contas:contexto_atuacao'), {'chave': f'secretario-local:igreja:{old_id}'})
        self.assertIn(resp2.status_code, (302, 200))
        session = self.client.session
        self.assertNotEqual(session.get('contexto_atuacao_igreja_id'), old_id)
        # referência antiga (objeto fresco) também não é unidade principal
        antiga = Igreja.objects.get(pk=old_id)
        from contas.page_permissions import igreja_e_unidade_principal_do_ministerio
        self.assertFalse(igreja_e_unidade_principal_do_ministerio(antiga))

    def test_referencia_igreja_inexistente_nao_concede_acesso(self):
        self.client.force_login(self.u_ok)
        session = self.client.session
        session['igreja_ativa_id'] = 999999999
        session['igreja_ativa_nome'] = 'Fantasma'
        session.save()
        resp = self.client.get(reverse('secretaria:dashboard'))
        self.assertIn(resp.status_code, (302, 403, 404))

    def test_segunda_sede_apos_ativacao_torna_ambigua(self):
        self._login_com_contexto(self.u_ok, self.sede_a)
        self._set_igreja_ativa(self.sede_a)
        Igreja.objects.create(ministerio=self.min_a, nome_igreja='Sede A2', tipo_igreja='sede')
        resp = self.client.get(reverse('secretaria:dashboard'))
        self.assertIn(resp.status_code, (302, 403))
