from django.contrib.auth.models import User
from django.test import TestCase
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.db.models.signals import post_save
from django.test import override_settings

from configuracao.models import Igreja, Ministerio, Plano, PerfilUsuario, AssinaturaMinisterio, Departamento
from contas.forms import RegistroForm
from contas.models import ConsentimentoLGPD
from financeiro.models import (
    ContaBancaria, PoliticaFinanceiraIgreja, FundoDepartamental,
    DepartamentoFinanceiro, PoliticaDepartamentoFinanceiro,
)


def dados_registro(**alteracoes):
    dados = {
        'primeiro_nome': 'Joao', 'ultimo_nome': 'Silva',
        'email': 'novo@example.com', 'senha': 'Forte!Cadastro973$',
        'confirmar_senha': 'Forte!Cadastro973$',
        'nome_fantasia_org': 'Ministério Novo',
        'nome_igreja': 'Comunidade Nova', 'tipo_igreja': 'sede',
        'cidade_igreja': 'São José dos Campos', 'estado_igreja': 'SP',
        'aceito_termos': 'on',
    }
    dados.update(alteracoes)
    return dados


class RegistroUsuarioOrganizacaoTest(TestCase):
	def setUp(self):
		self.plano_pioneiro = Plano.objects.create(
			nome='pioneiro',
			codigo_plano='pioneiro',
			ativo=True,
			limite_membros=50,
			limite_igrejas=1,
		)

	def test_registro_redireciona_para_edicao_da_igreja_auto_criada(self):
		response = self.client.post(
			reverse('contas:registrar'),
			{
				'primeiro_nome': 'Joao',
				'ultimo_nome': 'Silva',
				'email': 'joao@example.com',
				'senha': 'Senha123!@#',
				'confirmar_senha': 'Senha123!@#',
				'nome_fantasia_org': 'Ministério Teste',
				'nome_igreja': 'Comunidade Esperança',
				'tipo_igreja': 'independente',
				'cidade_igreja': 'São Paulo',
				'estado_igreja': 'SP',
				'aceito_termos': 'on',
			},
		)

		self.assertEqual(response.status_code, 302)

		usuario = User.objects.get(username='joao@example.com')
		ministerio = Ministerio.objects.get(administrador_principal=usuario)
		igreja = Igreja.objects.filter(ministerio=ministerio).order_by('id').first()

		self.assertIsNotNone(igreja)
		self.assertEqual(ministerio.igrejas.count(), 1)
		self.assertEqual(igreja.nome_igreja, 'Comunidade Esperança')
		self.assertEqual(igreja.tipo_igreja, 'independente')
		self.assertEqual(igreja.cidade, 'São Paulo')
		self.assertEqual(igreja.estado, 'SP')
		self.assertIsNone(igreja.igreja_superior_id)
		from financeiro.models import ContaBancaria, PoliticaFinanceiraIgreja
		self.assertEqual(ContaBancaria.objects.filter(igreja=igreja, nome_identificacao='Caixa Principal').count(), 1)
		self.assertTrue(PoliticaFinanceiraIgreja.objects.filter(igreja=igreja).exists())
		self.assertEqual(response.url, reverse('configuracao:editar_igreja_config', args=[igreja.id]) + '?aba=geral')


class RegistroPremiumFormTest(TestCase):
    def test_campos_obrigatorios(self):
        for campo in dados_registro():
            # Para Independente, o nome do minist?rio ? reaproveitado do nome da igreja.
            if campo == 'nome_fantasia_org':
                continue
            with self.subTest(campo=campo):
                dados = dados_registro()
                dados.pop(campo)
                form = RegistroForm(dados)
                self.assertFalse(form.is_valid())
                self.assertIn(campo, form.errors)

    def test_nome_ministerio_obrigatorio_para_sede(self):
        dados = dados_registro(tipo_igreja='sede', nome_fantasia_org='')
        form = RegistroForm(dados)
        self.assertFalse(form.is_valid())
        self.assertIn('nome_fantasia_org', form.errors)

    def test_independente_reaproveita_nome_da_igreja_sem_duplicidade(self):
        dados = dados_registro(tipo_igreja='independente', nome_fantasia_org='')
        form = RegistroForm(dados)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['nome_fantasia_org'], dados['nome_igreja'])

    def test_rejeita_tipo_estado_cidade_e_tamanhos_invalidos(self):
        for campo, valor in [
            ('tipo_igreja', 'regional'), ('tipo_igreja', 'congregacao'),
            ('tipo_igreja', 'outro'), ('estado_igreja', 'XX'),
            ('estado_igreja', 'CA'), ('estado_igreja', 'São Paulo'),
            ('cidade_igreja', '12345'), ('cidade_igreja', '<script>'),
            ('cidade_igreja', 'Cidade\nOutra'), ('cidade_igreja', 'a' * 101),
            ('nome_igreja', 'a' * 256),
        ]:
            with self.subTest(campo=campo, valor=valor):
                form = RegistroForm(dados_registro(**{campo: valor}))
                self.assertFalse(form.is_valid())
                self.assertIn(campo, form.errors)

    def test_aceita_limites_e_nomes_de_cidade_com_acentos(self):
        for cidade in ['São José dos Campos', "Santa Bárbara d’Oeste", 'Não-Me-Toque']:
            with self.subTest(cidade=cidade):
                form = RegistroForm(dados_registro(nome_igreja='a' * 255, cidade_igreja=cidade))
                self.assertTrue(form.is_valid(), form.errors)

    def test_rejeita_senhas_fracas_e_similares_ao_responsavel(self):
        for senha in ['123', '123456789012', 'password', 'novo@example.com']:
            with self.subTest(senha=senha):
                form = RegistroForm(dados_registro(senha=senha, confirmar_senha=senha))
                self.assertFalse(form.is_valid())
                self.assertIn('senha', form.errors)

    @override_settings(AUTH_PASSWORD_VALIDATORS=[{
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
        'OPTIONS': {'min_length': 24},
    }])
    def test_respeita_validadores_configurados(self):
        form = RegistroForm(dados_registro())
        self.assertFalse(form.is_valid())
        self.assertIn('senha', form.errors)

    def test_preserva_confirmacao_e_email_unico(self):
        form = RegistroForm(dados_registro(confirmar_senha='Diferente!973'))
        self.assertFalse(form.is_valid())
        self.assertIn('confirmar_senha', form.errors)
        User.objects.create_user(username='NOVO@example.com', email='NOVO@example.com')
        form = RegistroForm(dados_registro())
        self.assertFalse(form.is_valid())
        self.assertIn('email', form.errors)


class RegistroPremiumPersistenciaTest(TestCase):
    def setUp(self):
        Plano.objects.create(nome='pioneiro', codigo_plano='pioneiro', ativo=True,
                             limite_membros=50, limite_igrejas=1)

    def test_sede_preserva_id_derivados_e_cadastro_anterior(self):
        admin = User.objects.create_user(username='antigo')
        antigo = Ministerio.objects.create(nome_fantasia='Anterior', administrador_principal=admin)
        igreja_antiga = antigo.igrejas.get()
        igreja_antiga.cidade = 'Curitiba'
        igreja_antiga.save()
        criacoes = []
        derivados_criados = {}
        modelos_derivados = [ContaBancaria, PoliticaFinanceiraIgreja,
                             FundoDepartamental, DepartamentoFinanceiro, Departamento]

        def observar(sender, instance, created, **kwargs):
            if created:
                criacoes.append(instance.pk)
                for modelo in modelos_derivados:
                    derivados_criados[modelo] = set(
                        modelo.objects.filter(igreja=instance).values_list('pk', flat=True)
                    )

        post_save.connect(observar, sender=Igreja)
        try:
            response = self.client.post(reverse('contas:registrar'), dados_registro())
        finally:
            post_save.disconnect(observar, sender=Igreja)
        self.assertEqual(response.status_code, 302)
        igreja = Igreja.objects.get(ministerio__nome_fantasia='Ministério Novo')
        self.assertEqual(criacoes, [igreja.pk])
        self.assertEqual(igreja.nome_igreja, 'Comunidade Nova')
        self.assertEqual(igreja.tipo_igreja, 'sede')
        self.assertIsNone(igreja.igreja_superior_id)
        self.assertEqual(igreja.ministerio.igrejas.count(), 1)
        self.assertEqual(ContaBancaria.objects.filter(igreja=igreja).count(), 1)
        self.assertEqual(PoliticaFinanceiraIgreja.objects.filter(igreja=igreja).count(), 1)
        for modelo in modelos_derivados:
            self.assertTrue(derivados_criados[modelo], modelo.__name__)
            self.assertEqual(
                set(modelo.objects.filter(igreja=igreja).values_list('pk', flat=True)),
                derivados_criados[modelo], modelo.__name__,
            )
        self.assertTrue(PoliticaDepartamentoFinanceiro.objects.filter(departamento__igreja=igreja).exists())
        igreja_antiga.refresh_from_db()
        self.assertEqual(igreja_antiga.nome_igreja, 'Anterior')
        self.assertEqual(igreja_antiga.cidade, 'Curitiba')
        self.assertEqual(antigo.igrejas.count(), 1)
        usuario = User.objects.get(email='novo@example.com')
        self.assertTrue(usuario.groups.filter(name='Admin Ministerio').exists())
        self.assertEqual(usuario.perfil.ministerio_id, igreja.ministerio_id)
        self.assertEqual(igreja.ministerio.assinatura.status, 'gratuita')

    def test_falha_essencial_reverte_cadastro_e_derivados(self):
        modelos = [User, Ministerio, Igreja, PerfilUsuario, AssinaturaMinisterio,
                   ConsentimentoLGPD, ContaBancaria, PoliticaFinanceiraIgreja,
                   FundoDepartamental, DepartamentoFinanceiro,
                   PoliticaDepartamentoFinanceiro, Departamento]
        antes = {modelo: modelo.objects.count() for modelo in modelos}

        def falhar_identificacao(sender, instance, created, **kwargs):
            if not created and instance.nome_igreja == 'Comunidade Nova':
                raise RuntimeError('Falha essencial de identificação')

        post_save.connect(falhar_identificacao, sender=Igreja)
        try:
            response = self.client.post(reverse('contas:registrar'), dados_registro())
        finally:
            post_save.disconnect(falhar_identificacao, sender=Igreja)
        self.assertEqual(response.status_code, 200)
        for modelo in modelos:
            self.assertEqual(modelo.objects.count(), antes[modelo], modelo.__name__)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_outro_fluxo_de_ministerio_preserva_signal_global(self):
        admin = User.objects.create_user(username='outro')
        ministerio = Ministerio.objects.create(nome_fantasia='Outro Ministério', administrador_principal=admin)
        igreja = ministerio.igrejas.get()
        self.assertEqual(igreja.nome_igreja, 'Outro Ministério')
        self.assertEqual(igreja.tipo_igreja, 'sede')
        self.assertIsNone(igreja.cidade)
        ministerio.save()
        self.assertEqual(ministerio.igrejas.count(), 1)

    def test_post_invalido_nao_persiste(self):
        response = self.client.post(reverse('contas:registrar'), dados_registro(estado_igreja='XX'))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(email='novo@example.com').exists())
        self.assertFalse(Ministerio.objects.exists())

    def test_senha_fraca_nao_cria_cadastro(self):
        response = self.client.post(reverse('contas:registrar'), dados_registro(senha='123', confirmar_senha='123'))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(email='novo@example.com').exists())
        self.assertFalse(Ministerio.objects.exists())

    def test_sem_pioneiro_preserva_aprovacao_pendente_com_igreja_identificada(self):
        Plano.objects.all().delete()
        response = self.client.post(reverse('contas:registrar'), dados_registro())
        self.assertEqual(response.url, reverse('contas:aguardando_aprovacao'))
        ministerio = Ministerio.objects.get(nome_fantasia='Ministério Novo')
        self.assertFalse(ministerio.ativo)
        self.assertEqual(ministerio.igrejas.get().nome_igreja, 'Comunidade Nova')
        self.assertFalse(AssinaturaMinisterio.objects.exists())

    def test_reenvio_do_cadastro_nao_duplica_igreja(self):
        self.client.post(reverse('contas:registrar'), dados_registro())
        self.client.logout()
        response = self.client.post(reverse('contas:registrar'), dados_registro())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Ministerio.objects.count(), 1)
        self.assertEqual(Igreja.objects.count(), 1)

    def test_template_exibe_campos_e_erros_de_senha(self):
        response = self.client.get(reverse('contas:registrar'))
        for campo in ['nome_igreja', 'tipo_igreja', 'cidade_igreja', 'estado_igreja']:
            self.assertContains(response, 'name="' + campo + '"')
        response = self.client.post(reverse('contas:registrar'), dados_registro(senha='123', confirmar_senha='123'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].errors['senha'])
        self.assertContains(response, str(response.context['form'].errors['senha'][0]))


class ValidadorComprimentoSenhaPortuguesTests(TestCase):
    def test_conserva_regra_codigo_parametros_e_mensagem(self):
        from contas.validators import MinimumLengthValidator

        for minimo, palavra in ((1, 'caractere'), (12, 'caracteres')):
            with self.subTest(minimo=minimo):
                validador = MinimumLengthValidator(min_length=minimo)
                mensagem = f'A senha deve ter pelo menos {minimo} {palavra}.'
                with self.assertRaises(ValidationError) as exc:
                    validador.validate('x' * (minimo - 1))
                self.assertEqual(exc.exception.code, 'password_too_short')
                self.assertEqual(exc.exception.params, {'min_length': minimo})
                self.assertEqual(exc.exception.messages, [mensagem])
                self.assertEqual(validador.get_help_text(), mensagem)
                self.assertIsNone(validador.validate('x' * minimo))

    @override_settings(AUTH_PASSWORD_VALIDATORS=[{
        'NAME': 'contas.validators.MinimumLengthValidator',
        'OPTIONS': {'min_length': 24},
    }])
    def test_registro_utiliza_mensagem_configurada(self):
        form = RegistroForm(dados_registro())
        self.assertFalse(form.is_valid())
        self.assertIn('A senha deve ter pelo menos 24 caracteres.', form.errors['senha'])
