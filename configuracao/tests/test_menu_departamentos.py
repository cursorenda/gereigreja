from tests.support.pessoa_usuario import (
    criar_pessoa_com_usuario_coerente,
    operador_tecnico_pessoa_usuario_para_teste,
)
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.sessions.middleware import SessionMiddleware
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from contas.constants import ADMIN_MINISTERIO, PASTOR_LOCAL, SECRETARIO_LOCAL
from contas.contexto_atuacao import resolver_contextos_atuacao
from contas.contexto_atuacao_sessao import ativar_contexto_atuacao
from configuracao.models import (
    AssinaturaMinisterio,
    Departamento,
    DepartamentoVinculo,
    Igreja,
    Ministerio,
    PerfilUsuario,
    Plano,
)
from secretaria.models import Pessoa, StatusPessoa, TipoPessoa


class MenuDepartamentosTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.administrador = get_user_model().objects.create_user(username='admin-menu-departamentos')
        self.ministerio = Ministerio.objects.create(
            nome_fantasia='Ministerio Menu Departamentos',
            administrador_principal=self.administrador,
            ativo=True,
        )
        self.igreja = Igreja.objects.create(
            ministerio=self.ministerio,
            nome_igreja='Igreja Menu Departamentos',
        )

        # Contrato comercial mensal sintetico: o resolver de atuacao exige
        # assinatura regular para emitir o contexto ministerial do administrador,
        # e modulo contratado para emitir os contextos locais de secretaria.
        plano = Plano.objects.create(
            nome='Ministerio Menu Departamentos',
            codigo_plano='fixture_menu_departamentos',
            preco_mensal=Decimal('10.00'),
            preco_anual=Decimal('0.00'),
            ativo=True,
            limite_membros=10,
            limite_igrejas=1,
            permite_modulo_secretaria=True,
            permite_modulo_agenda=False,
            permite_modulo_eventos=False,
            permite_modulo_financeiro=False,
            permite_modulo_escola_biblica=False,
            permite_modulo_comunicacao=False,
        )
        AssinaturaMinisterio.objects.create(
            ministerio=self.ministerio,
            plano=plano,
            data_inicio=timezone.now(),
            data_fim=timezone.now() + timedelta(days=30),
            status='ativa',
            ciclo_pagamento='mensal',
        )

    def _renderizar_menu(self, grupo=None, *, tipo_contexto=None):
        user = get_user_model().objects.create_user(username=f'usuario-menu-{grupo or "sem-grupo"}')
        perfil = PerfilUsuario.objects.create(user=user, ministerio=self.ministerio)
        perfil.igrejas_permitidas.add(self.igreja)
        if grupo:
            grupo_obj, _ = Group.objects.get_or_create(name=grupo)
            user.groups.add(grupo_obj)
        if grupo == PASTOR_LOCAL:
            from tests.support.pastoral import pastor_explicito_para_teste
            pastor_explicito_para_teste(user)

        request = self.factory.get('/')
        SessionMiddleware(lambda request: None).process_request(request)
        request.user = user
        if tipo_contexto is not None:
            request.igreja_ativa = self.igreja
            request.session['igreja_ativa_id'] = self.igreja.pk
            contextos = [
                contexto for contexto in resolver_contextos_atuacao(user)
                if contexto.tipo == tipo_contexto
                and contexto.ministerio_id == self.ministerio.pk
                and (contexto.escopo_tipo == 'ministerio' or contexto.igreja_id == self.igreja.pk)
            ]
            self.assertEqual(len(contextos), 1, f'Atuação {tipo_contexto} não elegível para {grupo}')
            self.assertEqual(ativar_contexto_atuacao(request, contextos[0].chave), contextos[0])
            self.assertEqual(request.session['contexto_atuacao'], contextos[0].chave)
            self.assertEqual(request.user.pk, user.pk)
        return render_to_string('menu.html', request=request)

    def _criar_pessoa(self, user, nome):
        tipo, _ = TipoPessoa.objects.get_or_create(nome='Membro Menu Departamentos')
        status, _ = StatusPessoa.objects.get_or_create(nome='Ativo Menu Departamentos')
        return criar_pessoa_com_usuario_coerente(usuario=user, igreja=self.igreja, nome=nome, tipo_pessoa=tipo, status_pessoa=status, modelo=Pessoa, operador=operador_tecnico_pessoa_usuario_para_teste(using=(self.igreja)._state.db))

    def _renderizar_menu_para_usuario(self, user):
        perfil, _ = PerfilUsuario.objects.get_or_create(
            user=user,
            defaults={'ministerio': self.ministerio},
        )
        perfil.igrejas_permitidas.add(self.igreja)
        request = self.factory.get('/')
        SessionMiddleware(lambda request: None).process_request(request)
        request.user = user
        return render_to_string('menu.html', request=request)

    def test_exibe_gestao_local_somente_para_grupos_autorizados(self):
        url_local = f'href="{reverse("configuracao:gestao_departamentos")}"'

        for grupo, tipo_contexto in (
            (ADMIN_MINISTERIO, 'admin-ministerio'),
            (PASTOR_LOCAL, 'pastor-local'),
            (SECRETARIO_LOCAL, 'secretario-local'),
        ):
            with self.subTest(grupo=grupo):
                self.assertIn(url_local, self._renderizar_menu(grupo, tipo_contexto=tipo_contexto))

        self.assertNotIn(url_local, self._renderizar_menu())

    def test_perfis_locais_nao_ganham_acesso_a_gestao_ministerial(self):
        url_centro_ministerial = f'href="{reverse("configuracao:centro_ministerial")}"'

        for grupo in (PASTOR_LOCAL, SECRETARIO_LOCAL):
            with self.subTest(grupo=grupo):
                self.assertNotIn(url_centro_ministerial, self._renderizar_menu(grupo))

    def test_meus_departamentos_so_aparece_com_vinculo_ativo_proprio(self):
        User = get_user_model()
        user_sem_vinculo = User.objects.create_user(username='menu-sem-vinculo')
        user_vinculo_encerrado = User.objects.create_user(username='menu-vinculo-encerrado')
        user_vinculo_ativo = User.objects.create_user(username='menu-vinculo-ativo')
        outro_user = User.objects.create_user(username='menu-vinculo-outro')
        departamento = Departamento.objects.get(igreja=self.igreja, codigo_interno='MISSOES')
        departamento_encerrado = Departamento.objects.get(igreja=self.igreja, codigo_interno='ASSISTENCIA')
        pessoa_encerrada = self._criar_pessoa(user_vinculo_encerrado, 'Pessoa Encerrada')
        pessoa_ativa = self._criar_pessoa(user_vinculo_ativo, 'Pessoa Ativa')
        pessoa_outro = self._criar_pessoa(outro_user, 'Pessoa Outro Usuario')
        DepartamentoVinculo.objects.create(
            membro=pessoa_encerrada,
            departamento=departamento_encerrado,
            data_fim=date.today(),
        )
        DepartamentoVinculo.objects.create(membro=pessoa_ativa, departamento=departamento)
        DepartamentoVinculo.objects.create(membro=pessoa_outro, departamento=departamento_encerrado)
        DepartamentoVinculo.objects.create(membro=pessoa_ativa, departamento=departamento_encerrado)
        url = f'href="{reverse("configuracao:meus_departamentos")}"'

        self.assertNotIn(url, self._renderizar_menu_para_usuario(user_sem_vinculo))
        self.assertNotIn(url, self._renderizar_menu_para_usuario(user_vinculo_encerrado))
        self.assertNotIn(url, self._renderizar_menu_para_usuario(user_sem_vinculo))
        self.assertEqual(self._renderizar_menu_para_usuario(user_vinculo_ativo).count(url), 1)
