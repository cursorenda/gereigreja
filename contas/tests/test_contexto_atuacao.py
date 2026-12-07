from tests.support.pessoa_usuario import (
    criar_pessoa_com_usuario_coerente,
    operador_tecnico_pessoa_usuario_para_teste,
)
from dataclasses import FrozenInstanceError
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser, Group
from django.db import connection
from django.http import HttpResponse
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from configuracao.models import Departamento, DepartamentoVinculo, Igreja, Ministerio, PerfilUsuario, Plano
from configuracao.services_assinatura import usuario_pode_usar_modulo
from core.middleware import VerificarGruposUsuarioMiddleware
from secretaria.models import Cargo, MembroCargo, Pessoa, StatusPessoa, TipoPessoa

from contas import constants as grupos
from contas.contexto_atuacao import _papeis_candidatos, obter_contexto_atuacao, resolver_contextos_atuacao


class ContextoAtuacaoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user_model = get_user_model()
        cls.admin = user_model.objects.create_user(username='principal-contexto')
        cls.user = user_model.objects.create_user(username='usuario-contexto')
        cls.ministerio = Ministerio.objects.create(
            nome_fantasia='Ministério Contexto', administrador_principal=cls.admin, ativo=True,
        )
        cls.igreja_a = Igreja.objects.create(ministerio=cls.ministerio, nome_igreja='Igreja Z')
        cls.igreja_b = Igreja.objects.create(ministerio=cls.ministerio, nome_igreja='Igreja A')
        cls.perfil = PerfilUsuario.objects.create(user=cls.user, ministerio=cls.ministerio)
        cls.perfil.igrejas_permitidas.add(cls.igreja_a)
        cls.tipo = TipoPessoa.objects.create(nome='Tipo Contexto')
        cls.status = StatusPessoa.objects.create(nome='Status Contexto')

    def setUp(self):
        self.plano_local = self.enterContext(patch(
            'contas.page_permissions.usuario_pode_usar_modulo', return_value=True,
        ))
        self.plano_ministerial = self.enterContext(patch(
            'contas.contexto_atuacao.usuario_pode_usar_modulo', return_value=True,
        ))
        self.assinatura_regular = self.enterContext(patch(
            'contas.contexto_atuacao.assinatura_esta_regular', return_value=True,
        ))

    def adicionar_grupos(self, *nomes, user=None):
        (user or self.user).groups.add(*(Group.objects.get_or_create(name=nome)[0] for nome in nomes))
        if grupos.PASTOR_LOCAL in nomes and PerfilUsuario.objects.filter(user=user or self.user).exists():
            from tests.support.pastoral import pastor_explicito_para_teste
            pastor_explicito_para_teste(user or self.user)

    def chaves(self, user=None):
        return tuple(ctx.chave for ctx in resolver_contextos_atuacao(user or self.user))

    def criar_pessoa(self, igreja=None):
        return [criar_pessoa_com_usuario_coerente(usuario=self.user, igreja=igreja or self.igreja_a, nome='Pessoa Contexto', tipo_pessoa=self.tipo, status_pessoa=self.status, modelo=Pessoa, operador=operador_tecnico_pessoa_usuario_para_teste(using=(igreja or self.igreja_a)._state.db))][0]

    def criar_docente(self):
        pessoa = self.criar_pessoa()
        cargo = Cargo.objects.create(nome='Professor Contexto', is_ebd=True)
        return MembroCargo.objects.bulk_create([MembroCargo(
            membro_id=pessoa.pk, cargo=cargo, data_inicio=timezone.localdate(),
        )])[0]

    def test_anonimo_superuser_e_usuario_sem_papel(self):
        self.assertEqual(resolver_contextos_atuacao(AnonymousUser()), ())
        self.assertEqual(self.chaves(), ())
        self.adicionar_grupos(grupos.ADMIN_MINISTERIO)
        get_user_model().objects.filter(pk=self.user.pk).update(is_superuser=True)
        self.assertEqual(self.chaves(), ())

    def test_admin_principal_sem_grupo_e_sem_perfil_deduplica_com_grupo(self):
        chave = f'admin-ministerio:ministerio:{self.ministerio.pk}'
        self.assertEqual(self.chaves(self.admin), (chave,))
        self.adicionar_grupos(grupos.ADMIN_MINISTERIO, user=self.admin)
        self.assertEqual(self.chaves(self.admin), (chave,))

    def test_admin_por_grupo_nao_inventa_outros_papeis(self):
        self.adicionar_grupos(grupos.ADMIN_MINISTERIO)
        contexto, = resolver_contextos_atuacao(self.user)
        self.assertEqual(contexto.chave, f'admin-ministerio:ministerio:{self.ministerio.pk}')
        self.assertEqual(contexto.destino, 'configuracao:centro_ministerial')
        with self.assertRaises(FrozenInstanceError):
            contexto.titulo = 'Outro título'

    def test_admin_e_tesoureiro_nao_herdam_igrejas_selecionaveis_do_admin(self):
        self.adicionar_grupos(grupos.ADMIN_MINISTERIO, grupos.TESOUREIRO)
        self.assertEqual(self.chaves(), (
            f'admin-ministerio:ministerio:{self.ministerio.pk}', f'tesoureiro:igreja:{self.igreja_a.pk}',
        ))

    def test_liderancas_explicitas_e_gate_financeiro(self):
        self.adicionar_grupos(grupos.LIDERANCA_SECRETARIA, grupos.LIDERANCA_FINANCEIRA)
        secretaria = f'secretaria-ministerial:ministerio:{self.ministerio.pk}'
        tesouraria = f'tesouraria-ministerial:ministerio:{self.ministerio.pk}'
        self.assertEqual(self.chaves(), (secretaria, tesouraria))
        self.assinatura_regular.return_value = False
        self.assertEqual(self.chaves(), (secretaria,))
        self.assinatura_regular.return_value = True
        self.plano_ministerial.return_value = False
        self.assertEqual(self.chaves(), (secretaria,))

    def test_papeis_locais_por_igreja_e_ordem_por_pk(self):
        self.adicionar_grupos(grupos.PASTOR_LOCAL)
        pastor_a = f'pastor-local:igreja:{self.igreja_a.pk}'
        pastor_b = f'pastor-local:igreja:{self.igreja_b.pk}'
        self.assertEqual(self.chaves(), (pastor_a,))
        self.perfil.igrejas_permitidas.add(self.igreja_b)
        from tests.support.pastoral import pastor_explicito_para_teste
        pastor_explicito_para_teste(self.user)
        self.assertEqual(self.chaves(), (pastor_a, pastor_b))
        self.adicionar_grupos(grupos.SECRETARIO_LOCAL, grupos.TESOUREIRO)
        self.assertEqual(self.chaves(), (pastor_a, pastor_b, *(
            f'{papel}:igreja:{igreja.pk}'
            for papel in ('secretario-local', 'tesoureiro')
            for igreja in (self.igreja_a, self.igreja_b)
        )))

    def test_tesoureiro_com_uma_igreja_e_plano_indisponivel(self):
        self.adicionar_grupos(grupos.TESOUREIRO)
        self.assertEqual(self.chaves(), (f'tesoureiro:igreja:{self.igreja_a.pk}',))
        self.plano_local.return_value = False
        self.assertEqual(self.chaves(), ())

    def test_membro_coexiste_com_pastor_sem_fonte_por_email(self):
        self.adicionar_grupos(grupos.MEMBRO_COMUM)
        membro = f'membro:ministerio:{self.ministerio.pk}'
        self.assertEqual(self.chaves(), (membro,))
        self.adicionar_grupos(grupos.PASTOR_LOCAL)
        self.assertEqual(self.chaves(), (f'pastor-local:igreja:{self.igreja_a.pk}', membro))

    def test_professor_por_grupo_cargo_ambos_e_encerramento(self):
        vinculo = self.criar_docente()
        self.assertIn(grupos.PROFESSOR_EBD, _papeis_candidatos(self.user))
        self.assertEqual(self.chaves(), ())
        request = RequestFactory().get(reverse('escola_biblica:dashboard'))
        request.user = self.user
        response = VerificarGruposUsuarioMiddleware(lambda request: HttpResponse())(request)
        self.assertEqual(response.url, reverse('contas:aguardando_acesso'))
        grupo = Group.objects.create(name=grupos.PROFESSOR_EBD)
        self.user.groups.add(grupo)
        self.user = get_user_model().objects.get(pk=self.user.pk)
        self.assertEqual(_papeis_candidatos(self.user), {grupos.PROFESSOR_EBD})
        self.assertEqual(self.chaves(), ())
        MembroCargo.objects.filter(pk=vinculo.pk).update(data_fim=timezone.localdate())
        self.assertEqual(_papeis_candidatos(self.user), {grupos.PROFESSOR_EBD})
        self.assertEqual(self.chaves(), ())
        self.user.groups.remove(grupo)
        self.user = get_user_model().objects.get(pk=self.user.pk)
        self.assertEqual(_papeis_candidatos(self.user), set())

    def test_papeis_com_lacuna_nao_sao_selecionaveis(self):
        for grupo in (
            grupos.PASTOR_REGIONAL,
            grupos.EQUIPE_MIDIA, grupos.EQUIPE_RECEPCAO,
        ):
            with self.subTest(grupo=grupo):
                self.user.groups.clear()
                self.adicionar_grupos(grupo)
                usuario_atual = get_user_model().objects.get(pk=self.user.pk)
                self.assertEqual(_papeis_candidatos(usuario_atual), {grupo})
                self.assertEqual(self.chaves(), ())

    def test_departamento_exige_vinculo_ativo_e_acesso_global_sem_modulo(self):
        pessoa = self.criar_pessoa()
        departamento = Departamento.objects.get(igreja=self.igreja_a, codigo_interno='MISSOES')
        vinculo = DepartamentoVinculo.objects.create(
            departamento=departamento, membro=pessoa, criado_por=self.admin,
        )
        self.assertEqual(self.chaves(), ())
        self.adicionar_grupos(grupos.EQUIPE_MIDIA)
        self.plano_local.return_value = False
        contexto, = resolver_contextos_atuacao(self.user)
        self.assertEqual(contexto.chave, f'departamento:departamento:{departamento.pk}')
        self.assertEqual(contexto.destino, 'configuracao:hub_departamento')
        DepartamentoVinculo.objects.filter(pk=vinculo.pk).update(data_fim=timezone.localdate())
        self.assertEqual(self.chaves(), ())

    def test_sem_perfil_pessoa_pode_delimitar_portal_mas_nao_papel_local(self):
        self.perfil.delete()
        self.adicionar_grupos(grupos.MEMBRO_COMUM, grupos.PASTOR_LOCAL)
        self.assertEqual(self.chaves(), ())
        self.criar_pessoa()
        self.assertEqual(self.chaves(), (f'membro:ministerio:{self.ministerio.pk}',))

    def test_tenants_conflitantes_e_ministerio_inativo(self):
        self.adicionar_grupos(grupos.ADMIN_MINISTERIO)
        outro = Ministerio.objects.create(nome_fantasia='Outro', administrador_principal=self.user)
        self.assertEqual(self.chaves(), ())
        outro.administrador_principal = self.admin
        outro.save(update_fields=['administrador_principal'])
        igreja_externa = Igreja.objects.create(ministerio=outro, nome_igreja='Igreja Externa')
        pessoa = self.criar_pessoa(igreja_externa)
        self.assertEqual(self.chaves(), ())
        Pessoa.objects.filter(pk=pessoa.pk).update(igreja=self.igreja_a)
        Ministerio.objects.filter(pk=self.ministerio.pk).update(ativo=False)
        self.assertEqual(self.chaves(), ())

    def test_lookup_revalida_chave_igreja_e_grupo(self):
        self.adicionar_grupos(grupos.TESOUREIRO)
        chave = f'tesoureiro:igreja:{self.igreja_a.pk}'
        self.assertIsNotNone(obter_contexto_atuacao(self.user, chave))
        self.assertIsNone(obter_contexto_atuacao(self.user, f'tesoureiro:igreja:{self.igreja_b.pk}'))
        self.perfil.igrejas_permitidas.clear()
        self.assertIsNone(obter_contexto_atuacao(self.user, chave))
        self.perfil.igrejas_permitidas.add(self.igreja_a)
        self.user.groups.clear()
        self.assertIsNone(obter_contexto_atuacao(self.user, chave))

    def test_cenario_representativo_so_leitura_e_consultas_limitadas(self):
        Plano.objects.create(codigo_plano='pioneiro', nome='Entrada gratuita')
        self.adicionar_grupos(grupos.PASTOR_LOCAL, grupos.TESOUREIRO, grupos.MEMBRO_COMUM)
        self.perfil.igrejas_permitidas.add(self.igreja_b)
        from tests.support.pastoral import pastor_explicito_para_teste
        pastor_explicito_para_teste(self.user)
        self.plano_local.side_effect = usuario_pode_usar_modulo
        with CaptureQueriesContext(connection) as consultas:
            self.assertEqual(len(self.chaves()), 5)
        self.assertTrue(all(q['sql'].lstrip().upper().startswith('SELECT') for q in consultas))
        self.assertLessEqual(len(consultas), 40)
