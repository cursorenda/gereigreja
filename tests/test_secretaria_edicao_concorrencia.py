from datetime import datetime, timedelta, timezone as datetime_timezone
from html.parser import HTMLParser
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.messages import get_messages
from django.db import connection
from django.db.models.query import QuerySet
from django.db.models.signals import post_save
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from configuracao.models import Igreja, Ministerio, PerfilUsuario, Plano
from contas.constants import SECRETARIO_LOCAL
from contas.contexto_atuacao import resolver_contextos_atuacao
from secretaria.models import Membro, StatusPessoa, TipoPessoa
from secretaria.utils import serializar_versao_pessoa


class _TokenPessoaParser(HTMLParser):
    token = None

    def handle_starttag(self, tag, attrs):
        atributos = dict(attrs)
        if tag == 'input' and atributos.get('name') == '_last_updated_epoch':
            self.token = atributos.get('value')


class SecretariaEdicaoConcorrenciaTests(TestCase):
    def setUp(self):
        Plano.objects.create(codigo_plano='pioneiro', nome='Entrada gratuita', limite_igrejas=0)
        user_model = get_user_model()

        self.usuario = user_model.objects.create_user(
            username="secretario_concorrencia",
            email="secretario.concorrencia@example.com",
            password="senha123",
        )
        grupo_secretario, _ = Group.objects.get_or_create(name=SECRETARIO_LOCAL)
        self.usuario.groups.add(grupo_secretario)

        self.ministerio = Ministerio.objects.create(
            nome_fantasia="Ministerio Concorrencia",
            administrador_principal=self.usuario,
            ativo=True,
            cnpj="11.111.111/0001-11",
        )

        self.igreja = Igreja.objects.create(
            nome_igreja="Igreja Concorrencia",
            ministerio=self.ministerio,
            tipo_igreja="sede",
        )

        perfil = PerfilUsuario.objects.create(user=self.usuario, ministerio=self.ministerio)
        perfil.igrejas_permitidas.set([self.igreja])

        self.tipo_membro = TipoPessoa.objects.create(nome="Membro")
        self.status_ativo = StatusPessoa.objects.create(nome="Ativo")

        self.membro = Membro.objects.create(
            nome="Membro Original",
            genero="M",
            igreja=self.igreja,
            tipo_pessoa=self.tipo_membro,
            status_pessoa=self.status_ativo,
            tipo_entrada="BATISMO",
            grau_eclesiastico="membro_comum",
        )

    def _autenticar_secretario(self):
        self.client.force_login(self.usuario)
        contextos = [
            contexto for contexto in resolver_contextos_atuacao(self.usuario)
            if contexto.tipo == 'secretario-local' and contexto.igreja_id == self.igreja.pk
        ]
        self.assertEqual(len(contextos), 1, 'Secretário não elegível na igreja da concorrência')
        response = self.client.post(reverse('contas:contexto_atuacao'), {'chave': contextos[0].chave})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.session['contexto_atuacao'], contextos[0].chave)
        self.assertEqual(self.client.session['igreja_ativa_id'], self.igreja.pk)
        self.assertEqual(self.client.session['_auth_user_id'], str(self.usuario.pk))

    def _gravar_versao(self, instante, nome):
        self.membro.nome = nome
        with patch('django.utils.timezone.now', return_value=instante):
            self.membro.save()
        self.membro.refresh_from_db()
        self.assertEqual(self.membro.atualizado_em, instante)

    def _token_do_formulario(self):
        url = reverse("secretaria:editar_membro", args=[self.membro.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        parser = _TokenPessoaParser()
        parser.feed(response.content.decode('utf-8'))
        self.assertEqual(parser.token, serializar_versao_pessoa(self.membro.atualizado_em))
        return parser.token

    def _post_edicao(self, token, *, follow=True):
        payload = {
            "submit_membro_form": "_save",
            "igreja": str(self.igreja.pk),
            "nome": "Tentativa com token stale",
            "genero": "M",
            "tipo_pessoa": str(self.tipo_membro.pk),
            "status_pessoa": str(self.status_ativo.pk),
            "tipo_entrada": "BATISMO",
            "grau_eclesiastico": "membro_comum",
        }
        if token is not None:
            payload['_last_updated_epoch'] = token
        return self.client.post(
            reverse('secretaria:editar_membro', args=[self.membro.pk]), payload, follow=follow,
        )

    def _assert_conflito(self, response, nome_atual):
        self.assertEqual(response.status_code, 200)
        self.membro.refresh_from_db()
        self.assertEqual(self.membro.nome, nome_atual)
        mensagens = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertTrue(
            any("atualizado por outro usuario" in msg.lower() for msg in mensagens),
            mensagens,
        )

    def _assert_stale_entre_instantes(self, intervalo):
        self._autenticar_secretario()
        primeira = datetime(2026, 11, 17, 12, 0, 0, 100000, tzinfo=datetime_timezone.utc)
        segunda = primeira + intervalo
        self._gravar_versao(primeira, 'Versao original')
        token_antigo = self._token_do_formulario()
        self._gravar_versao(segunda, 'Atualizado por outra sessao')
        token_atual = self._token_do_formulario()
        self.assertNotEqual(token_antigo, token_atual)
        self._assert_conflito(self._post_edicao(token_antigo), 'Atualizado por outra sessao')
        self.assertEqual(self.membro.atualizado_em, segunda)

    def test_editar_membro_bloqueia_quando_token_de_atualizacao_esta_desatualizado(self):
        self._assert_stale_entre_instantes(timedelta(seconds=1))

    def test_versoes_no_mesmo_segundo_preservam_microssegundos_e_bloqueiam_stale(self):
        self._assert_stale_entre_instantes(timedelta(microseconds=700000))

    def test_token_atual_do_get_permite_edicao(self):
        self._autenticar_secretario()
        token = self._token_do_formulario()
        self.assertEqual(self._post_edicao(token, follow=False).status_code, 302)
        self.membro.refresh_from_db()
        self.assertEqual(self.membro.nome, 'Tentativa Com Token Stale')

    def test_tokens_legado_vazio_malformado_e_ausente_nao_gravam(self):
        self._autenticar_secretario()
        instante = datetime(2026, 11, 17, 12, 0, 0, 100000, tzinfo=datetime_timezone.utc)
        self._gravar_versao(instante, 'Nome preservado')
        for token in ('1794916800', '', 'token-invalido', None):
            with self.subTest(token=token):
                self._assert_conflito(self._post_edicao(token), 'Nome preservado')
                self.assertEqual(self.membro.atualizado_em, instante)

    def test_serializacao_utc_e_deterministica_sem_arredondamento(self):
        instante = datetime(2026, 11, 17, 12, 0, 0, 123456, tzinfo=datetime_timezone.utc)
        local = instante.astimezone(datetime_timezone(timedelta(hours=-3)))
        self.assertEqual(serializar_versao_pessoa(instante), '2026-11-17T12:00:00.123456Z')
        self.assertEqual(serializar_versao_pessoa(instante), serializar_versao_pessoa(local))

    def test_cadastro_legado_sem_timestamp_recebe_token_e_pode_ser_editado(self):
        self._autenticar_secretario()
        Membro.objects.filter(pk=self.membro.pk).update(atualizado_em=None)
        self.membro.refresh_from_db()
        token = self._token_do_formulario()
        self.assertTrue(token)
        self.assertEqual(self._post_edicao(token, follow=False).status_code, 302)
        self.membro.refresh_from_db()
        self.assertIsNotNone(self.membro.atualizado_em)
        self.assertNotEqual(serializar_versao_pessoa(self.membro.atualizado_em), token)


class SecretariaEdicaoConcorrenciaAtomicTests(TransactionTestCase):
    # Sem a transação automática de TestCase: verifica a fronteira da própria view.
    setUp = SecretariaEdicaoConcorrenciaTests.setUp
    _autenticar_secretario = SecretariaEdicaoConcorrenciaTests._autenticar_secretario
    _token_do_formulario = SecretariaEdicaoConcorrenciaTests._token_do_formulario
    _post_edicao = SecretariaEdicaoConcorrenciaTests._post_edicao

    def test_post_bloqueia_antes_do_form_e_salva_a_mesma_instancia_na_transacao(self):
        from secretaria.views import membros as views_membros

        self._autenticar_secretario()
        original_form = views_membros.MembroForm
        test_case = self
        fronteiras = []

        class FormularioSemTransacao(original_form):
            def __init__(self, *args, **kwargs):
                test_case.assertFalse(connection.in_atomic_block)
                fronteiras.append('form')
                super().__init__(*args, **kwargs)

        with patch.object(views_membros, 'MembroForm', FormularioSemTransacao), \
                patch.object(QuerySet, 'select_for_update', side_effect=AssertionError('lock fora da edicao')):
            token = self._token_do_formulario()
            response_acesso = self.client.post(
                reverse('secretaria:editar_membro', args=[self.membro.pk]),
                {'submit_user_management_form': '_save'},
            )
        self.assertEqual(response_acesso.status_code, 200)
        self.assertTrue(response_acesso.context['user_management_form'].errors)
        self.assertGreaterEqual(len(fronteiras), 2)
        self.assertFalse(connection.in_atomic_block)
        original_get = QuerySet.get
        original_save = Membro.save
        original_form = views_membros.MembroForm
        bloqueados = []
        etapas = []
        test_case = self

        def obter(queryset, *args, **kwargs):
            pessoa = original_get(queryset, *args, **kwargs)
            if queryset.model is Membro and queryset.query.select_for_update:
                self.assertTrue(connection.in_atomic_block)
                bloqueados.append(pessoa)
                etapas.append('lock')
            return pessoa

        class FormularioObservado(original_form):
            def __init__(self, *args, **kwargs):
                test_case.assertTrue(connection.in_atomic_block)
                test_case.assertIs(kwargs['instance'], bloqueados[0])
                etapas.append('form')
                super().__init__(*args, **kwargs)

        def salvar(pessoa, *args, **kwargs):
            self.assertTrue(connection.in_atomic_block)
            self.assertIs(pessoa, bloqueados[0])
            etapas.append('save')
            return original_save(pessoa, *args, **kwargs)

        with patch.object(QuerySet, 'get', obter), \
                patch.object(views_membros, 'MembroForm', FormularioObservado), \
                patch.object(Membro, 'save', salvar):
            response = self._post_edicao(token, follow=False)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(etapas, ['lock', 'form', 'save'])
        self.assertFalse(connection.in_atomic_block)

    def test_falha_de_signal_reverte_a_gravacao_da_pessoa(self):
        self._autenticar_secretario()
        token = self._token_do_formulario()
        nome_original = self.membro.nome
        versao_original = self.membro.atualizado_em

        def falhar(sender, instance, **kwargs):
            if instance.pk == self.membro.pk:
                raise RuntimeError('falha de signal na edicao')

        post_save.connect(falhar, sender=Membro, weak=False)
        try:
            response = self._post_edicao(token, follow=False)
        finally:
            post_save.disconnect(falhar, sender=Membro)
        self.assertEqual(response.status_code, 200)
        self.membro.refresh_from_db()
        self.assertEqual(self.membro.nome, nome_original)
        self.assertEqual(self.membro.atualizado_em, versao_original)
