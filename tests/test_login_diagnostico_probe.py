"""8Q: login real descartável; nunca utilizar a fixture PostgreSQL preservada."""
import json
from unittest.mock import Mock

from django.contrib.auth.hashers import PBKDF2PasswordHasher
from django.db import connection
from django.test import TestCase, TransactionTestCase, SimpleTestCase, RequestFactory
from django.test import override_settings
from django.urls import resolve, reverse

from core import probe_assinatura_existente as probe
from core.stripe_homologacao import HomologacaoRecusada
from tests import test_probe_assinatura_existente as legado


class DiagnosticoLoginProbeTests(TestCase):
    def setUp(self):
        legado.ProbeAssinaturaExistenteTests.setUp(self)
        self.login = reverse('login')
        self.senha = 'Ficticia!83SenhaTeste'

    def fluxo(self, dados=None, csrf=True):
        with probe.DiagnosticoLoginProbe(self.login, self.user.pk) as diag:
            response = self.client.get(self.login)
            diag.observar(response, self.login, 'GET')
            payload = {'username': self.user.username, 'password': self.senha} if dados is None else dict(dados)
            if csrf:
                payload['csrfmiddlewaretoken'] = self.client.cookies['csrftoken'].value
            response = self.client.post(self.login, payload)
            diag.observar(response, self.login, 'POST')
        return response, diag.registros

    def test_contrato_real(self):
        from contas.views import RoleAwareLoginView
        from django.contrib.auth.forms import AuthenticationForm
        self.assertIs(resolve(self.login).func.view_class, RoleAwareLoginView)
        self.assertIs(RoleAwareLoginView().get_form_class(), AuthenticationForm)
        self.assertEqual(set(AuthenticationForm.base_fields), {'username', 'password'})

    def test_credenciais_validas_csrf_sessao_e_redirect(self):
        response, records = self.fluxo()
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response['Location'].startswith('/'))
        row = records[-1]
        self.assertTrue(row['formulario_valido'])
        self.assertTrue(row['autenticacao_formulario'])
        self.assertTrue(row['sessao_autenticada'])
        self.assertEqual(row['csrf'], 'aceito')
        self.assertEqual(row['erros'], {})
        self.assertEqual(row['campos'], ['password', 'username'])

    def test_senha_invalida_retorna_200_com_codigo(self):
        response, records = self.fluxo({'username': self.user.username, 'password': 'SenhaDescartavelErrada!'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(records[-1]['erros'], {'__all__': ['invalid_login']})
        self.assertFalse(records[-1]['sessao_autenticada'])
        self.assertEqual(records[-1]['csrf'], 'aceito')

    def test_campos_incorretos_nao_equivalem_a_senha_incorreta(self):
        response, records = self.fluxo({'email': self.user.username, 'senha': self.senha})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(records[-1]['erros'], {'username': ['required'], 'password': ['required']})

    def test_campos_ausentes(self):
        response, records = self.fluxo({})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(records[-1]['formulario_valido'])
        self.assertEqual(set(records[-1]['erros']), {'username', 'password'})

    def test_csrf_ausente_recusado_antes_do_formulario(self):
        response, records = self.fluxo(csrf=False)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(records[-1]['csrf'], 'recusado')
        self.assertEqual(records[-1]['bloqueio'], 'csrf')
        self.assertFalse(records[-1]['sessao_autenticada'])

    def test_csrf_invalido(self):
        self.client.get(self.login)
        with probe.DiagnosticoLoginProbe(self.login, self.user.pk) as diag:
            response = self.client.post(self.login, {'username': self.user.username,
                'password': self.senha, 'csrfmiddlewaretoken': 'invalido'})
            diag.observar(response, self.login, 'POST')
        self.assertEqual(response.status_code, 403)
        self.assertEqual(diag.registros[-1]['csrf'], 'recusado')

    def test_usuario_inativo(self):
        self.user.is_active = False
        self.user.save(update_fields=['is_active'])
        response, records = self.fluxo()
        self.assertEqual(response.status_code, 200)
        # ModelBackend recusa inativo antes de AuthenticationForm.confirm_login_allowed.
        self.assertEqual(records[-1]['erros'], {'__all__': ['invalid_login']})
        self.assertFalse(records[-1]['sessao_autenticada'])

    def test_perfil_ausente_nao_muda_verificacao_de_credenciais(self):
        self.user.perfil.delete()
        response, records = self.fluxo()
        self.assertEqual(response.status_code, 302)
        self.assertTrue(records[-1]['autenticacao_formulario'])
        self.assertTrue(records[-1]['sessao_autenticada'])
        self.assertFalse(self.user._meta.model.objects.get(pk=self.user.pk).is_superuser)

    def test_hasher_ausente_reproduz_200_mesmo_com_senha_correta(self):
        hasher = PBKDF2PasswordHasher()
        encoded = hasher.encode(self.senha, 'sal-descartavel-8q', iterations=1000)
        self.assertTrue(hasher.verify(self.senha, encoded))
        self.user.password = encoded
        self.user.save(update_fields=['password'])
        response, records = self.fluxo()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(records[-1]['erros'], {'__all__': ['invalid_login']})
        self.assertNotIn(encoded, json.dumps(records))

    @override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.PBKDF2PasswordHasher'])
    def test_hasher_pbkdf2_compativel_autentica(self):
        self.user.set_password(self.senha)
        self.user.save(update_fields=['password'])
        response, records = self.fluxo()
        self.assertEqual(response.status_code, 302)
        self.assertTrue(records[-1]['sessao_autenticada'])

    def test_response_context_ausente_usa_context_data_sem_revalidar(self):
        response, _ = self.fluxo({'username': self.user.username, 'password': 'ErradaDescartavel!'})
        response.context = None
        form = response.context_data['form']
        form.full_clean = Mock(side_effect=AssertionError('nao_revalidar'))
        diag = probe.DiagnosticoLoginProbe(self.login, self.user.pk)
        diag.observar(response, self.login, 'POST')
        self.assertEqual(diag.registros[-1]['erros'], {'__all__': ['invalid_login']})
        form.full_clean.assert_not_called()

    def test_diagnostico_nao_contem_segredos_ou_valores(self):
        _, records = self.fluxo()
        text = json.dumps(records)
        for value in (self.senha, self.user.username, self.client.cookies['csrftoken'].value,
                      self.client.cookies['sessionid'].value, self.user.password):
            self.assertNotIn(value, text)
        self.assertNotIn('session_data', text)

    def test_falha_do_probe_preserva_diagnostico_antes_da_assercao(self):
        response, records = self.fluxo({'username': self.user.username, 'password': 'ErradaDescartavel!'})
        self.assertEqual(response.status_code, 200)
        diag = probe.DiagnosticoLoginProbe(self.login, self.user.pk)
        diag.registros.extend(records)
        error = diag.erro('Login real não confirmado.')
        self.assertIsInstance(error, HomologacaoRecusada)
        self.assertEqual(error.diagnostico_login[-1]['status'], 200)


class FalhaLoginProbeAutocommitTests(TransactionTestCase):
    def setUp(self):
        legado.ProbeAssinaturaExistenteTests.setUp(self)

    def test_auxiliar_recusa_credencial_antes_do_http_e_preserva_snapshot(self):
        from unittest.mock import patch
        self.assertFalse(connection.in_atomic_block)
        before = probe.capturar_assinatura(self.user, self.ministerio)
        with patch('django.test.Client') as client:
            with self.assertRaises(HomologacaoRecusada):
                probe.executar_http(self.user, self.ministerio, self.plano, 'SenhaDescartavelErrada!')
        client.assert_not_called()
        self.assertEqual(before, probe.capturar_assinatura(self.user, self.ministerio))
        self.assertEqual(self.invoice_calls, [])


class SanitizacaoLoginProbeTests(SimpleTestCase):
    def test_mensagens_parametros_e_codigos_desconhecidos_nao_sao_copiados(self):
        from django import forms
        from django.core.exceptions import ValidationError
        class Form(forms.Form):
            username = forms.CharField()
            password = forms.CharField()
        form = Form({'username': 'identificador-descartavel', 'password': 'SegredoDescartavel!8q'})
        form.is_valid()
        form.add_error(None, ValidationError('Segredo %(valor)s',
            code='SegredoDescartavel!8q', params={'valor': 'parametro-confidencial-ficticio'}))
        row = probe.DiagnosticoLoginProbe.resumo_formulario(form)
        self.assertEqual(row['erros'], {'__all__': ['codigo_nao_catalogado']})
        text = json.dumps(row)
        for secret in ('SegredoDescartavel!8q', 'parametro-confidencial-ficticio', 'identificador-descartavel'):
            self.assertNotIn(secret, text)

    def test_querystring_de_redirect_e_request_sem_user_nao_vazam(self):
        from django.http import HttpResponseRedirect
        response = HttpResponseRedirect('/destino/?token=token-descartavel-secreto')
        response.wsgi_request = RequestFactory().post('/accounts/login/')
        diag = probe.DiagnosticoLoginProbe('/accounts/login/', 1)
        diag.observar(response, '/accounts/login/', 'POST')
        self.assertEqual(diag.registros[0]['redirecionamento'], '/destino/')
        self.assertFalse(diag.registros[0]['sessao_autenticada'])
        self.assertNotIn('token-descartavel-secreto', json.dumps(diag.registros))


class EntradaCredencialSinteticaTests(SimpleTestCase):
    """8S: somente valores descartáveis, msvcrt simulado e User sem persistência.

    Exercita win_getpass real, não o teclado/IME/clipboard físico do operador.
    Asserções não incluem valores de entrada nem hashes nas mensagens de falha.
    """
    @staticmethod
    def amostras():
        return (
            'Descartavel!8S-$+"\\', '  Descartavel!8S  ',
            '\tDescartavel!8S\t', '\u00a0Descartavel!8S\u00a0',
            'Descartável!8S-ç漢字', 'Descarta\u0301vel!8S-c\u0327漢字',
            'Descartavel!8S-£€@{}[]', 'Descartavel!8S-' + 'x' * 512,
        )

    @staticmethod
    def entrada_windows(teclas):
        import getpass
        import sys
        from unittest.mock import patch
        terminal = Mock()
        terminal.getwch.side_effect = iter(teclas)
        stdin = object()
        with patch.object(getpass, 'msvcrt', terminal, create=True), \
                patch.object(sys, 'stdin', stdin), patch.object(sys, '__stdin__', stdin):
            value = getpass.win_getpass('Entrada descartavel: ')
        return value

    def test_getpass_preserva_sequencia_sem_trim_normalizacao_ou_limite_proprio(self):
        for index, sample in enumerate(self.amostras()):
            with self.subTest(caso=index):
                received = self.entrada_windows([*sample, '\r'])
                self.assertTrue(received == sample, 'Sequência divergente; valores omitidos.')

    def test_set_password_check_password_e_transporte_do_form_preservam_sequencia(self):
        from unittest.mock import patch
        from django.contrib.auth.forms import AuthenticationForm
        from django.contrib.auth.password_validation import validate_password
        for index, sample in enumerate(self.amostras()):
            with self.subTest(caso=index):
                user = legado.User(username='operador8sxyz')
                creation = self.entrada_windows([*sample, '\r'])
                validate_password(creation, user=user)
                user.set_password(creation)  # User não salvo; nenhum registro é redefinido.
                received = self.entrada_windows([*sample, '\r'])
                request = RequestFactory().post('/accounts/login/', {'username': user.username, 'password': received})
                password = AuthenticationForm.base_fields['password'].clean(request.POST['password'])
                self.assertTrue(password == sample, 'Transporte divergente; valores omitidos.')
                with patch.object(user, 'save', side_effect=AssertionError('Persistência proibida.')):
                    self.assertTrue(user.check_password(password), 'Verificação descartável falhou; valores omitidos.')
                self.assertIsNone(user.pk)

    def test_unicode_visualmente_equivalente_nao_e_normalizado_na_senha(self):
        import unicodedata
        first = unicodedata.normalize('NFC', 'Descarta\u0301vel!8S-c\u0327')
        second = unicodedata.normalize('NFD', first)
        self.assertTrue(first != second, 'Amostras precisam ter sequências distintas.')
        user = legado.User(username='operador8sxyz')
        user.set_password(first)
        self.assertFalse(user.check_password(second), 'Não normalizar senha silenciosamente.')

    def test_enter_termina_entrada_sem_consumir_linha_seguinte(self):
        first = 'Descartavel!8S'
        received = self.entrada_windows([*first, '\r', *'outra-linha'])
        self.assertTrue(received == first, 'Terminador de linha não deve integrar a senha.')

    def test_backspace_remove_ultimo_caractere_e_ctrl_c_cancela(self):
        first = 'Descartavel!8S'
        self.assertTrue(self.entrada_windows([*first, 'x', '\b', '\r']) == first,
                        'Backspace deve editar somente o último caractere.')
        with self.assertRaises(KeyboardInterrupt):
            self.entrada_windows(['\003'])

    def test_entrada_vazia_e_preservada_para_recusa_pelo_lancador(self):
        self.assertTrue(self.entrada_windows(['\r']) == '', 'Não substituir entrada vazia.')

    def test_unidades_surrogate_nao_sao_corrigidas_silenciosamente(self):
        received = self.entrada_windows(['\ud83d', '\ude00', '\r'])
        self.assertTrue(received == '\ud83d\ude00', 'Não normalizar unidades recebidas.')
        failed = False
        try:
            legado.User(username='operador8sxyz').set_password(received)
        except UnicodeEncodeError:
            failed = True
        self.assertTrue(failed, 'Sequência surrogate inválida deve falhar sem hash persistido.')

    def test_user_can_authenticate_depende_de_is_active_sem_consulta(self):
        from django.contrib.auth.backends import ModelBackend
        backend = ModelBackend()
        self.assertTrue(backend.user_can_authenticate(legado.User(is_active=True)))
        self.assertFalse(backend.user_can_authenticate(legado.User(is_active=False)))
