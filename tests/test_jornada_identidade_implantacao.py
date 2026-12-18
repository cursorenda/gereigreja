
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from configuracao.models import AssinaturaMinisterio, Igreja, Ministerio, PerfilUsuario, Plano
from contas.constants import ADMIN_MINISTERIO, MEMBRO_COMUM
from contas.contexto_atuacao import resolver_contextos_atuacao
from contas.models import Convite


User = get_user_model()


class JornadaIdentidadeImplantacaoTests(TestCase):
    def _garantir_assinatura(self, ministerio):
        plano, _ = Plano.objects.get_or_create(codigo_plano='pioneiro', defaults={'nome': 'Pioneiro', 'preco_mensal': 0, 'preco_anual': 0, 'ativo': True, 'is_visible': True, 'liberado_publicamente': True, 'contratacao_publica_liberada': True})
        AssinaturaMinisterio.objects.get_or_create(ministerio=ministerio, defaults={'plano': plano, 'status': 'ativa', 'data_inicio': timezone.now(), 'data_fim': timezone.now() + timedelta(days=365)})

    def _criar_independente(self, email='admin@exemplo.com', confirmada=True):
        user = User.objects.create_user(username=email, email=email, password='SenhaForte123!@#', first_name='Ana', last_name='Admin')
        m = Ministerio.objects.create(nome_fantasia='Igreja Vida Nova', administrador_principal=user, ativo=True)
        if confirmada:
            m.jornada_estrutura_organizada_em = timezone.now()
            m.save(update_fields=['jornada_estrutura_organizada_em'])
        igreja = Igreja.objects.get(ministerio=m)
        igreja.nome_igreja = 'Igreja Vida Nova'
        igreja.tipo_igreja = 'independente'
        igreja.cidade = 'Teofilo Otoni'
        igreja.estado = 'MG'
        igreja.igreja_superior = None
        igreja.save()
        PerfilUsuario.objects.get_or_create(user=user, defaults={'ministerio': m})
        g, _ = Group.objects.get_or_create(name=ADMIN_MINISTERIO)
        user.groups.add(g)
        self._garantir_assinatura(m)
        return user, m, igreja

    def _criar_sede(self, email='sede@exemplo.com'):
        user = User.objects.create_user(username=email, email=email, password='SenhaForte123!@#')
        m = Ministerio.objects.create(nome_fantasia='Ministerio Sede', administrador_principal=user, ativo=True, jornada_estrutura_organizada_em=timezone.now())
        igreja = Igreja.objects.get(ministerio=m)
        igreja.nome_igreja = 'Sede Central'
        igreja.tipo_igreja = 'sede'
        igreja.cidade = 'BH'
        igreja.estado = 'MG'
        igreja.igreja_superior = None
        igreja.save()
        PerfilUsuario.objects.get_or_create(user=user, defaults={'ministerio': m})
        g, _ = Group.objects.get_or_create(name=ADMIN_MINISTERIO)
        user.groups.add(g)
        self._garantir_assinatura(m)
        return user, m

    def _ativar_contexto(self, user, m, igreja=None):
        self.client.force_login(user)
        contextos = resolver_contextos_atuacao(user)
        admin = [c for c in contextos if c.tipo == 'admin-ministerio']
        self.assertTrue(admin, f'contextos={contextos}')
        session = self.client.session
        session['contexto_atuacao'] = admin[0].chave
        if igreja:
            session['igreja_ativa_id'] = igreja.id
        session.save()
        return admin[0]

    def _versao(self, ministerio):
        ministerio.refresh_from_db()
        dt = ministerio.jornada_implantacao_atualizada_em
        return dt.isoformat() if dt else ''

    def test_admin_independente_ve_etapa_identificacao_mesmo_com_meta_concluida(self):
        user, m, igreja = self._criar_independente()
        self._ativar_contexto(user, m, igreja)
        resp = self.client.get(reverse('configuracao:jornada_estrutura_igreja'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Identificação na implantação')
        self.assertContains(resp, 'Salvar e convidar alguém agora')
        self.assertContains(resp, 'Salvar e continuar depois')

    def test_salva_revisa_e_mantem_nao_vou_conduzir_selecionado(self):
        user, m, igreja = self._criar_independente()
        self._ativar_contexto(user, m, igreja)
        url = reverse('configuracao:jornada_estrutura_igreja')
        resp = self.client.post(url, {
            'acao': 'salvar_identificacao_implantacao',
            'funcao_declarada': 'ajudando_implantacao',
            'conduz_implantacao': 'nao',
            'destino': 'continuar',
            'versao_vista': '',
        })
        self.assertEqual(resp.status_code, 302)
        m.refresh_from_db()
        self.assertEqual(m.jornada_implantacao_funcao, 'ajudando_implantacao')
        self.assertEqual(m.jornada_implantacao_conduz, 'nao')
        self.assertEqual(m.jornada_implantacao_registrada_por_id, user.id)
        resp2 = self.client.get(url)
        self.assertContains(resp2, 'name="funcao_declarada" id="funcao_ajudando_implantacao" value="ajudando_implantacao" checked', html=False)
        self.assertContains(resp2, 'name="conduz_implantacao" id="conduz_nao" value="nao" checked', html=False)
        # autor pode revisar
        resp3 = self.client.post(url, {
            'acao': 'salvar_identificacao_implantacao',
            'funcao_declarada': 'secretario',
            'conduz_implantacao': 'sim',
            'destino': 'continuar',
            'versao_vista': self._versao(m),
        })
        self.assertEqual(resp3.status_code, 302)
        m.refresh_from_db()
        self.assertEqual(m.jornada_implantacao_funcao, 'secretario')
        self.assertEqual(m.jornada_implantacao_registrada_por_id, user.id)

    def test_outro_admin_precisa_acao_explicita_para_substituir(self):
        user1, m, igreja = self._criar_independente('a1@exemplo.com')
        self._ativar_contexto(user1, m, igreja)
        url = reverse('configuracao:jornada_estrutura_igreja')
        self.client.post(url, {
            'acao': 'salvar_identificacao_implantacao',
            'funcao_declarada': 'ajudando_implantacao',
            'conduz_implantacao': 'nao',
            'destino': 'continuar',
            'versao_vista': '',
        })
        m.refresh_from_db()
        self.assertEqual(m.jornada_implantacao_registrada_por_id, user1.id)

        user2 = User.objects.create_user(username='a2@exemplo.com', email='a2@exemplo.com', password='SenhaForte123!@#', first_name='Beto', last_name='Outro')
        PerfilUsuario.objects.get_or_create(user=user2, defaults={'ministerio': m})
        g = Group.objects.get(name=ADMIN_MINISTERIO)
        user2.groups.add(g)
        self._ativar_contexto(user2, m, igreja)

        versao_vista = self._versao(m)
        resp = self.client.post(url, {
            'acao': 'salvar_identificacao_implantacao',
            'funcao_declarada': 'secretario',
            'conduz_implantacao': 'sim',
            'destino': 'continuar',
            'versao_vista': versao_vista,
        })
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'registrada anteriormente por')
        self.assertContains(resp, 'Confirmo que desejo substituir o registro anterior')
        # registro atual e resposta digitada exibidos separadamente
        self.assertContains(resp, 'Registro atual (persistido)')
        self.assertContains(resp, 'Sua resposta em revisão (não salva)')
        self.assertContains(resp, 'Estou ajudando na implantação')
        self.assertContains(resp, 'Secretário(a)')
        m.refresh_from_db()
        self.assertEqual(m.jornada_implantacao_funcao, 'ajudando_implantacao')
        self.assertEqual(m.jornada_implantacao_registrada_por_id, user1.id)

        resp2 = self.client.post(url, {
            'acao': 'salvar_identificacao_implantacao',
            'funcao_declarada': 'secretario',
            'conduz_implantacao': 'sim',
            'destino': 'continuar',
            'versao_vista': versao_vista,
            'confirmar_substituicao': '1',
        })
        self.assertEqual(resp2.status_code, 302)
        m.refresh_from_db()
        self.assertEqual(m.jornada_implantacao_funcao, 'secretario')
        self.assertEqual(m.jornada_implantacao_registrada_por_id, user2.id)

    def test_substituicao_de_registro_sem_autor_exige_confirmacao_explicita(self):
        user1, m, igreja = self._criar_independente('sem1@exemplo.com')
        self._ativar_contexto(user1, m, igreja)
        # registro legado/sem autor
        m.jornada_implantacao_funcao = 'ajudando_implantacao'
        m.jornada_implantacao_conduz = 'nao'
        m.jornada_implantacao_atualizada_em = timezone.now()
        m.jornada_implantacao_registrada_por = None
        m.save(update_fields=['jornada_implantacao_funcao','jornada_implantacao_conduz','jornada_implantacao_atualizada_em','jornada_implantacao_registrada_por'])
        url = reverse('configuracao:jornada_estrutura_igreja')
        versao_vista = self._versao(m)
        resp = self.client.post(url, {
            'acao': 'salvar_identificacao_implantacao',
            'funcao_declarada': 'secretario',
            'conduz_implantacao': 'sim',
            'destino': 'continuar',
            'versao_vista': versao_vista,
        })
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'um administrador anterior (não identificado)')
        self.assertContains(resp, 'Confirmo que desejo substituir o registro anterior')
        m.refresh_from_db()
        self.assertEqual(m.jornada_implantacao_funcao, 'ajudando_implantacao')
        self.assertIsNone(m.jornada_implantacao_registrada_por_id)
        resp2 = self.client.post(url, {
            'acao': 'salvar_identificacao_implantacao',
            'funcao_declarada': 'secretario',
            'conduz_implantacao': 'sim',
            'destino': 'continuar',
            'versao_vista': versao_vista,
            'confirmar_substituicao': '1',
        })
        self.assertEqual(resp2.status_code, 302)
        m.refresh_from_db()
        self.assertEqual(m.jornada_implantacao_funcao, 'secretario')
        self.assertEqual(m.jornada_implantacao_registrada_por_id, user1.id)

    def test_conflito_versao_proprio_autor_preserva_registro_mais_recente(self):
        user, m, igreja = self._criar_independente('self@exemplo.com')
        self._ativar_contexto(user, m, igreja)
        url = reverse('configuracao:jornada_estrutura_igreja')
        self.client.post(url, {'acao': 'salvar_identificacao_implantacao', 'funcao_declarada': 'ajudando_implantacao', 'conduz_implantacao': 'nao', 'destino': 'continuar', 'versao_vista': ''})
        m.refresh_from_db()
        versao_antiga = m.jornada_implantacao_atualizada_em.isoformat()
        # salva novamente (simula outra aba/dispositivo)
        self.client.post(url, {'acao': 'salvar_identificacao_implantacao', 'funcao_declarada': 'secretario', 'conduz_implantacao': 'sim', 'destino': 'continuar', 'versao_vista': versao_antiga})
        m.refresh_from_db()
        versao_recente = m.jornada_implantacao_atualizada_em
        autor_recente = m.jornada_implantacao_registrada_por_id
        self.assertEqual(m.jornada_implantacao_funcao, 'secretario')
        # tentativa com versão antiga (próprio autor)
        resp = self.client.post(url, {'acao': 'salvar_identificacao_implantacao', 'funcao_declarada': 'tesoureiro', 'conduz_implantacao': 'nao', 'destino': 'continuar', 'versao_vista': versao_antiga})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Conflito de atualização')
        self.assertContains(resp, 'Ana Admin')
        m.refresh_from_db()
        self.assertEqual(m.jornada_implantacao_funcao, 'secretario')
        self.assertEqual(m.jornada_implantacao_conduz, 'sim')
        self.assertEqual(m.jornada_implantacao_registrada_por_id, autor_recente)
        self.assertEqual(m.jornada_implantacao_atualizada_em, versao_recente)
        # resposta digitada mantida
        self.assertContains(resp, 'name="funcao_declarada" id="funcao_tesoureiro" value="tesoureiro" checked', html=False)
        self.assertContains(resp, 'name="conduz_implantacao" id="conduz_nao" value="nao" checked', html=False)
        # valores persistidos exibidos separadamente
        self.assertContains(resp, 'Registro atual (persistido)')
        self.assertContains(resp, 'Sua resposta em revisão (não salva)')
        self.assertContains(resp, 'Secretário(a)')
        self.assertContains(resp, 'Tesoureiro(a)')

    def test_conflito_versao_outro_admin_apos_tela_confirmacao_preserva_registro(self):
        user1, m, igreja = self._criar_independente('c1@exemplo.com')
        self._ativar_contexto(user1, m, igreja)
        url = reverse('configuracao:jornada_estrutura_igreja')
        self.client.post(url, {'acao': 'salvar_identificacao_implantacao', 'funcao_declarada': 'ajudando_implantacao', 'conduz_implantacao': 'nao', 'destino': 'continuar', 'versao_vista': ''})
        m.refresh_from_db()
        versao_vista_user2 = self._versao(m)

        user2 = User.objects.create_user(username='c2@exemplo.com', email='c2@exemplo.com', password='SenhaForte123!@#', first_name='Beto', last_name='Outro')
        PerfilUsuario.objects.get_or_create(user=user2, defaults={'ministerio': m})
        g = Group.objects.get(name=ADMIN_MINISTERIO)
        user2.groups.add(g)
        self._ativar_contexto(user2, m, igreja)
        # user2 abre/confirma e recebe tela de confirmação (não confirma ainda)
        resp_confirm = self.client.post(url, {'acao': 'salvar_identificacao_implantacao', 'funcao_declarada': 'dirigente', 'conduz_implantacao': 'sim', 'destino': 'continuar', 'versao_vista': versao_vista_user2})
        self.assertEqual(resp_confirm.status_code, 200)
        self.assertContains(resp_confirm, 'Confirmo que desejo substituir o registro anterior')

        # user1 salva antes (muda a versão)
        self._ativar_contexto(user1, m, igreja)
        self.client.post(url, {'acao': 'salvar_identificacao_implantacao', 'funcao_declarada': 'secretario', 'conduz_implantacao': 'sim', 'destino': 'continuar', 'versao_vista': versao_vista_user2})
        m.refresh_from_db()
        versao_recente = m.jornada_implantacao_atualizada_em
        self.assertEqual(m.jornada_implantacao_registrada_por_id, user1.id)
        self.assertEqual(m.jornada_implantacao_funcao, 'secretario')

        # user2 tenta confirmar substituição com versão antiga (já tinha tela de confirmação)
        self._ativar_contexto(user2, m, igreja)
        resp = self.client.post(url, {'acao': 'salvar_identificacao_implantacao', 'funcao_declarada': 'dirigente', 'conduz_implantacao': 'sim', 'destino': 'continuar', 'versao_vista': versao_vista_user2, 'confirmar_substituicao': '1'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Conflito de atualização')
        m.refresh_from_db()
        self.assertEqual(m.jornada_implantacao_funcao, 'secretario')
        self.assertEqual(m.jornada_implantacao_conduz, 'sim')
        self.assertEqual(m.jornada_implantacao_registrada_por_id, user1.id)
        self.assertEqual(m.jornada_implantacao_atualizada_em, versao_recente)
        self.assertContains(resp, 'name="funcao_declarada" id="funcao_dirigente" value="dirigente" checked', html=False)

    def test_dois_formularios_criacao_abertos_antes_primeiro_registro(self):
        user1, m, igreja = self._criar_independente('d1@exemplo.com')
        self._ativar_contexto(user1, m, igreja)
        url = reverse('configuracao:jornada_estrutura_igreja')
        # ambos abriram com versão vazia
        resp1 = self.client.post(url, {'acao': 'salvar_identificacao_implantacao', 'funcao_declarada': 'ajudando_implantacao', 'conduz_implantacao': 'nao', 'destino': 'continuar', 'versao_vista': ''})
        self.assertEqual(resp1.status_code, 302)
        m.refresh_from_db()
        primeira_versao = m.jornada_implantacao_atualizada_em
        primeiro_autor = m.jornada_implantacao_registrada_por_id

        user2 = User.objects.create_user(username='d2@exemplo.com', email='d2@exemplo.com', password='SenhaForte123!@#', first_name='Beto', last_name='Outro')
        PerfilUsuario.objects.get_or_create(user=user2, defaults={'ministerio': m})
        g = Group.objects.get(name=ADMIN_MINISTERIO)
        user2.groups.add(g)
        self._ativar_contexto(user2, m, igreja)
        resp2 = self.client.post(url, {'acao': 'salvar_identificacao_implantacao', 'funcao_declarada': 'secretario', 'conduz_implantacao': 'sim', 'destino': 'continuar', 'versao_vista': ''})
        self.assertEqual(resp2.status_code, 200)
        self.assertContains(resp2, 'Conflito de atualização')
        m.refresh_from_db()
        self.assertEqual(m.jornada_implantacao_funcao, 'ajudando_implantacao')
        self.assertEqual(m.jornada_implantacao_conduz, 'nao')
        self.assertEqual(m.jornada_implantacao_registrada_por_id, primeiro_autor)
        self.assertEqual(m.jornada_implantacao_atualizada_em, primeira_versao)

    def test_isolamento_entre_ministerios(self):
        user1, m1, igreja1 = self._criar_independente('m1@exemplo.com')
        user2, m2, igreja2 = self._criar_independente('m2@exemplo.com')
        m2.jornada_implantacao_funcao = 'secretario'
        m2.jornada_implantacao_conduz = 'sim'
        m2.jornada_implantacao_registrada_por = user2
        m2.jornada_implantacao_atualizada_em = timezone.now()
        m2.save(update_fields=['jornada_implantacao_funcao','jornada_implantacao_conduz','jornada_implantacao_registrada_por','jornada_implantacao_atualizada_em'])
        m2_versao = m2.jornada_implantacao_atualizada_em
        # user1 atua no próprio ministério: não vê/afeta m2
        self._ativar_contexto(user1, m1, igreja1)
        resp = self.client.get(reverse('configuracao:jornada_estrutura_igreja'))
        self.assertContains(resp, 'Identificação na implantação')
        self.assertNotContains(resp, 'name="funcao_declarada" id="funcao_secretario" value="secretario" checked', html=False)

        # tentativa efetiva: user1 força contexto/igreja do ministério alheio na sessão
        contexto_m2 = [c for c in resolver_contextos_atuacao(user2) if c.tipo == 'admin-ministerio'][0]
        session = self.client.session
        session['contexto_atuacao'] = contexto_m2.chave
        session['igreja_ativa_id'] = igreja2.id
        session.save()
        resp2 = self.client.post(reverse('configuracao:jornada_estrutura_igreja'), {
            'acao': 'salvar_identificacao_implantacao',
            'funcao_declarada': 'dirigente',
            'conduz_implantacao': 'nao',
            'destino': 'continuar',
            'versao_vista': '',
        })
        # deve ser bloqueado (contexto inválido para user1) e não alterar nenhum registro
        self.assertIn(resp2.status_code, (302, 403))
        m1.refresh_from_db()
        m2.refresh_from_db()
        self.assertEqual(m1.jornada_implantacao_funcao, '')
        self.assertIsNone(m1.jornada_implantacao_registrada_por_id)
        self.assertEqual(m2.jornada_implantacao_funcao, 'secretario')
        self.assertEqual(m2.jornada_implantacao_conduz, 'sim')
        self.assertEqual(m2.jornada_implantacao_registrada_por_id, user2.id)
        self.assertEqual(m2.jornada_implantacao_atualizada_em, m2_versao)

    def test_post_bloqueado_fora_independente_e_preserva_grupos(self):
        user, m = self._criar_sede()
        sede = m.igrejas.get(tipo_igreja='sede')
        self._ativar_contexto(user, m, sede)
        grupos_antes = list(user.groups.values_list('name', flat=True))
        resp = self.client.post(reverse('configuracao:jornada_estrutura_igreja'), {
            'acao': 'salvar_identificacao_implantacao',
            'funcao_declarada': 'ajudando_implantacao',
            'conduz_implantacao': 'nao',
            'destino': 'continuar',
            'versao_vista': '',
        })
        self.assertEqual(resp.status_code, 302)
        m.refresh_from_db()
        self.assertEqual(m.jornada_implantacao_funcao, '')
        user.refresh_from_db()
        self.assertEqual(list(user.groups.values_list('name', flat=True)), grupos_antes)

    def test_convidar_agora_reaproveita_fluxo_existente(self):
        user, m, igreja = self._criar_independente()
        self._ativar_contexto(user, m, igreja)
        resp = self.client.post(reverse('configuracao:jornada_estrutura_igreja'), {
            'acao': 'salvar_identificacao_implantacao',
            'funcao_declarada': 'pastor_responsavel',
            'conduz_implantacao': 'sim',
            'destino': 'convidar',
            'versao_vista': '',
        })
        self.assertRedirects(resp, reverse('contas:enviar_convite'), fetch_redirect_response=False)

    def test_destino_explicito_convidar_prevalece_sobre_destino_original_continuar(self):
        user, m, igreja = self._criar_independente('destbug@exemplo.com')
        self._ativar_contexto(user, m, igreja)
        url = reverse('configuracao:jornada_estrutura_igreja')
        resp = self.client.post(url, {
            'acao': 'salvar_identificacao_implantacao',
            'funcao_declarada': 'pastor_responsavel',
            'conduz_implantacao': 'sim',
            'destino_original': 'continuar',
            'destino': 'convidar',
            'versao_vista': '',
        })
        self.assertRedirects(resp, reverse('contas:enviar_convite'), fetch_redirect_response=False)

    def test_convite_aceito_sem_atribuicao_continua_aguardando_acesso(self):
        admin, m, igreja = self._criar_independente()
        convite = Convite.objects.create(email_convidado='novo@exemplo.com', remetente=admin, ministerio=m, status='pendente')
        resp = self.client.post(reverse('contas:aceitar_convite', kwargs={'token': convite.token}), {
            'primeiro_nome': 'Novo', 'ultimo_nome': 'Usuario', 'senha': 'SenhaForte123!@#', 'confirmar_senha': 'SenhaForte123!@#'
        })
        self.assertRedirects(resp, reverse('contas:aguardando_acesso'), fetch_redirect_response=False)
        novo = User.objects.get(email='novo@exemplo.com')
        self.assertEqual(novo.groups.count(), 0)

    def test_cadastro_independente_admin_ministerio_sem_membro_comum_resolve_contexto(self):
        user, m, igreja = self._criar_independente('novo@cadastro.com')
        self.assertFalse(user.groups.filter(name=MEMBRO_COMUM).exists())
        self.assertTrue(user.groups.filter(name=ADMIN_MINISTERIO).exists())
        contextos = resolver_contextos_atuacao(user)
        self.assertIn('admin-ministerio', [c.tipo for c in contextos])

    def test_conflito_exibe_valores_persistidos_e_digitados_e_nao_redireciona_convite(self):
        user, m, igreja = self._criar_independente('conf@exemplo.com')
        self._ativar_contexto(user, m, igreja)
        url = reverse('configuracao:jornada_estrutura_igreja')
        self.client.post(url, {'acao': 'salvar_identificacao_implantacao', 'funcao_declarada': 'ajudando_implantacao', 'conduz_implantacao': 'nao', 'destino': 'continuar', 'versao_vista': ''})
        m.refresh_from_db()
        versao_antiga = self._versao(m)
        self.client.post(url, {'acao': 'salvar_identificacao_implantacao', 'funcao_declarada': 'secretario', 'conduz_implantacao': 'sim', 'destino': 'continuar', 'versao_vista': versao_antiga})
        resp = self.client.post(url, {'acao': 'salvar_identificacao_implantacao', 'funcao_declarada': 'tesoureiro', 'conduz_implantacao': 'nao', 'destino': 'convidar', 'versao_vista': versao_antiga})
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.context['conflito_versao_identificacao'])
        self.assertEqual(resp.context['destino_original'], 'convidar')
        self.assertEqual(resp.context['funcao_persistida_label'], 'Secretário(a)')
        self.assertEqual(resp.context['funcao_digitada_label'], 'Tesoureiro(a)')
        self.assertEqual(resp.context['conduz_persistida_label'], 'Sim, vou conduzir a implantação')
        self.assertEqual(resp.context['conduz_digitada_label'], 'Não vou conduzir a implantação')
        html = resp.content.decode('utf-8')
        self.assertIn('Registro atual (persistido)', html)
        self.assertIn('Sua resposta em revisão (não salva)', html)
        bloco_persistido = html.split('Registro atual (persistido)')[1].split('Sua resposta em revisão (não salva)')[0]
        bloco_digitado = html.split('Sua resposta em revisão (não salva)')[1].split('</form>')[0]
        self.assertIn('Função declarada: <strong>Secretário(a)</strong>', bloco_persistido)
        self.assertIn('Conduz implantação: <strong>Sim, vou conduzir a implantação</strong>', bloco_persistido)
        self.assertIn('Função declarada: <strong>Tesoureiro(a)</strong>', bloco_digitado)
        self.assertIn('Conduz implantação: <strong>Não vou conduzir a implantação</strong>', bloco_digitado)
        self.assertNotIn('Função declarada: <strong>Tesoureiro(a)</strong>', bloco_persistido)
        self.assertNotIn('Função declarada: <strong>Secretário(a)</strong>', bloco_digitado)
        self.assertNotEqual(resp.request.get('PATH_INFO'), reverse('contas:enviar_convite'))

    def test_manter_registro_atual_descarta_edicao_sem_salvar_e_sem_convite(self):
        user, m, igreja = self._criar_independente('keep@exemplo.com')
        self._ativar_contexto(user, m, igreja)
        url = reverse('configuracao:jornada_estrutura_igreja')
        self.client.post(url, {'acao': 'salvar_identificacao_implantacao', 'funcao_declarada': 'ajudando_implantacao', 'conduz_implantacao': 'nao', 'destino': 'continuar', 'versao_vista': ''})
        m.refresh_from_db()
        versao = self._versao(m)
        atualizada = m.jornada_implantacao_atualizada_em
        autor = m.jornada_implantacao_registrada_por_id
        resp = self.client.post(url, {
            'acao': 'manter_registro_implantacao_atual',
            'funcao_declarada': 'secretario',
            'conduz_implantacao': 'sim',
            'destino_original': 'convidar',
            'versao_vista': versao,
        })
        self.assertRedirects(resp, url, fetch_redirect_response=False)
        m.refresh_from_db()
        self.assertEqual(m.jornada_implantacao_funcao, 'ajudando_implantacao')
        self.assertEqual(m.jornada_implantacao_conduz, 'nao')
        self.assertEqual(m.jornada_implantacao_registrada_por_id, autor)
        self.assertEqual(m.jornada_implantacao_atualizada_em, atualizada)

    def test_manter_registro_atual_independente_do_destino_convidar(self):
        user, m, igreja = self._criar_independente('keep2@exemplo.com')
        self._ativar_contexto(user, m, igreja)
        url = reverse('configuracao:jornada_estrutura_igreja')
        self.client.post(url, {'acao': 'salvar_identificacao_implantacao', 'funcao_declarada': 'ajudando_implantacao', 'conduz_implantacao': 'nao', 'destino': 'continuar', 'versao_vista': ''})
        m.refresh_from_db()
        versao = self._versao(m)
        atualizada = m.jornada_implantacao_atualizada_em
        resp = self.client.post(url, {
            'acao': 'manter_registro_implantacao_atual',
            'funcao_declarada': 'secretario',
            'conduz_implantacao': 'sim',
            'destino_original': 'continuar',
            'destino': 'convidar',
            'versao_vista': versao,
        })
        self.assertRedirects(resp, url, fetch_redirect_response=False)
        m.refresh_from_db()
        self.assertEqual(m.jornada_implantacao_funcao, 'ajudando_implantacao')
        self.assertEqual(m.jornada_implantacao_conduz, 'nao')
        self.assertEqual(m.jornada_implantacao_atualizada_em, atualizada)

    def test_destino_explicito_continuar_prevalece_sobre_destino_original_convidar_revisao(self):
        user, m, igreja = self._criar_independente('destcont@exemplo.com')
        self._ativar_contexto(user, m, igreja)
        url = reverse('configuracao:jornada_estrutura_igreja')
        self.client.post(url, {'acao': 'salvar_identificacao_implantacao', 'funcao_declarada': 'ajudando_implantacao', 'conduz_implantacao': 'nao', 'destino': 'continuar', 'versao_vista': ''})
        versao = self._versao(m)
        resp = self.client.post(url, {
            'acao': 'salvar_identificacao_implantacao',
            'funcao_declarada': 'secretario',
            'conduz_implantacao': 'sim',
            'destino_original': 'convidar',
            'destino': 'continuar',
            'versao_vista': versao,
        })
        self.assertRedirects(resp, url, fetch_redirect_response=False)
        m.refresh_from_db()
        self.assertEqual(m.jornada_implantacao_funcao, 'secretario')

    def test_destino_explicito_convidar_prevalece_sobre_destino_original_continuar_revisao(self):
        user, m, igreja = self._criar_independente('destconv2@exemplo.com')
        self._ativar_contexto(user, m, igreja)
        url = reverse('configuracao:jornada_estrutura_igreja')
        self.client.post(url, {'acao': 'salvar_identificacao_implantacao', 'funcao_declarada': 'ajudando_implantacao', 'conduz_implantacao': 'nao', 'destino': 'continuar', 'versao_vista': ''})
        versao = self._versao(m)
        resp = self.client.post(url, {
            'acao': 'salvar_identificacao_implantacao',
            'funcao_declarada': 'secretario',
            'conduz_implantacao': 'sim',
            'destino_original': 'continuar',
            'destino': 'convidar',
            'versao_vista': versao,
        })
        self.assertRedirects(resp, reverse('contas:enviar_convite'), fetch_redirect_response=False)
        m.refresh_from_db()
        self.assertEqual(m.jornada_implantacao_funcao, 'secretario')

    def test_destino_convidar_preservado_apos_revisao_bem_sucedida(self):
        user1, m, igreja = self._criar_independente('dest@exemplo.com')
        self._ativar_contexto(user1, m, igreja)
        url = reverse('configuracao:jornada_estrutura_igreja')
        self.client.post(url, {'acao': 'salvar_identificacao_implantacao', 'funcao_declarada': 'ajudando_implantacao', 'conduz_implantacao': 'nao', 'destino': 'continuar', 'versao_vista': ''})
        versao = self._versao(m)
        user2 = User.objects.create_user(username='dest2@exemplo.com', email='dest2@exemplo.com', password='SenhaForte123!@#', first_name='Beto', last_name='Outro')
        PerfilUsuario.objects.get_or_create(user=user2, defaults={'ministerio': m})
        g = Group.objects.get(name=ADMIN_MINISTERIO)
        user2.groups.add(g)
        self._ativar_contexto(user2, m, igreja)
        # pede confirmação mantendo destino convidar
        resp = self.client.post(url, {'acao': 'salvar_identificacao_implantacao', 'funcao_declarada': 'secretario', 'conduz_implantacao': 'sim', 'destino': 'convidar', 'versao_vista': versao})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Confirmo que desejo substituir o registro anterior')
        # confirma: destino_original preservado como convidar, clique explícito também convidar
        resp2 = self.client.post(url, {'acao': 'salvar_identificacao_implantacao', 'funcao_declarada': 'secretario', 'conduz_implantacao': 'sim', 'destino_original': 'convidar', 'destino': 'convidar', 'versao_vista': versao, 'confirmar_substituicao': '1'})
        self.assertRedirects(resp2, reverse('contas:enviar_convite'), fetch_redirect_response=False)

    def test_dois_salvamentos_com_timestamps_iguais_nao_produzem_mesma_versao(self):
        from unittest.mock import patch
        user, m, igreja = self._criar_independente('clock@exemplo.com')
        self._ativar_contexto(user, m, igreja)
        url = reverse('configuracao:jornada_estrutura_igreja')
        fixo = timezone.now()
        with patch('configuracao.views.timezone.now', return_value=fixo):
            resp1 = self.client.post(url, {'acao': 'salvar_identificacao_implantacao', 'funcao_declarada': 'ajudando_implantacao', 'conduz_implantacao': 'nao', 'destino': 'continuar', 'versao_vista': ''})
        self.assertEqual(resp1.status_code, 302)
        m.refresh_from_db()
        v1 = m.jornada_implantacao_atualizada_em
        with patch('configuracao.views.timezone.now', return_value=fixo):
            resp2 = self.client.post(url, {'acao': 'salvar_identificacao_implantacao', 'funcao_declarada': 'secretario', 'conduz_implantacao': 'sim', 'destino': 'continuar', 'versao_vista': v1.isoformat()})
        self.assertEqual(resp2.status_code, 302)
        m.refresh_from_db()
        v2 = m.jornada_implantacao_atualizada_em
        self.assertNotEqual(v1, v2)
        self.assertGreater(v2, v1)

    def test_post_usuario_nao_autorizado_nao_grava(self):
        user, m, igreja = self._criar_independente('naoaut@exemplo.com')
        # usuário autenticado mas sem grupo admin
        outro = User.objects.create_user(username='semadmin@exemplo.com', email='semadmin@exemplo.com', password='SenhaForte123!@#')
        PerfilUsuario.objects.get_or_create(user=outro, defaults={'ministerio': m})
        self._garantir_assinatura(m)
        self.client.force_login(outro)
        session = self.client.session
        session['igreja_ativa_id'] = igreja.id
        session.save()
        resp = self.client.post(reverse('configuracao:jornada_estrutura_igreja'), {
            'acao': 'salvar_identificacao_implantacao',
            'funcao_declarada': 'ajudando_implantacao',
            'conduz_implantacao': 'nao',
            'destino': 'continuar',
            'versao_vista': '',
        })
        self.assertEqual(resp.status_code, 302)
        m.refresh_from_db()
        self.assertEqual(m.jornada_implantacao_funcao, '')

    def test_post_fora_do_ministerio_autorizado_nao_vaza(self):
        user1, m1, igreja1 = self._criar_independente('x1@exemplo.com')
        user2, m2, igreja2 = self._criar_independente('x2@exemplo.com')
        # user2 atua no ministerio 2 e tenta gravar; não deve afetar ministerio 1
        self._ativar_contexto(user2, m2, igreja2)
        resp = self.client.post(reverse('configuracao:jornada_estrutura_igreja'), {
            'acao': 'salvar_identificacao_implantacao',
            'funcao_declarada': 'secretario',
            'conduz_implantacao': 'sim',
            'destino': 'continuar',
            'versao_vista': '',
        })
        self.assertEqual(resp.status_code, 302)
        m1.refresh_from_db()
        m2.refresh_from_db()
        self.assertEqual(m1.jornada_implantacao_funcao, '')
        self.assertEqual(m2.jornada_implantacao_funcao, 'secretario')
