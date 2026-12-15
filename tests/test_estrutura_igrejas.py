from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase

from configuracao.forms import IgrejaEditForm, MinisterioEditForm
from configuracao.models import Igreja, Ministerio
from configuracao.services_estrutura_igrejas import (
    congregacoes_vinculadas_diretamente_a_sede,
    pendencias_estrutura_ministerio,
    validate_ministerio_pode_desativar_vinculo_direto_sede,
)


User = get_user_model()


class EstruturaIgrejasValidationTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username='admin.estrutura@test.local', password='x')
        self.ministerio = Ministerio.objects.create(
            nome_fantasia='Ministerio Estrutura',
            administrador_principal=self.admin,
            ativo=True,
        )
        # O sinal cria automaticamente uma Sede inicial ao criar o ministério.
        self.sede_inicial = Igreja.objects.get(ministerio=self.ministerio)

    def _criar(self, **kwargs):
        defaults = {
            'ministerio': self.ministerio,
            'nome_igreja': 'Igreja',
            'tipo_igreja': 'sede',
        }
        defaults.update(kwargs)
        igreja = Igreja(**defaults)
        igreja.full_clean()
        igreja.save()
        return igreja

    def test_sinal_cria_sede_unica_inicial(self):
        self.assertEqual(self.sede_inicial.tipo_igreja, 'sede')
        self.assertEqual(Igreja.objects.filter(ministerio=self.ministerio).count(), 1)

    def test_sede_unica_permitida(self):
        # a sede inicial já é a única; validar que ela mesma é consistente
        self.sede_inicial.full_clean()

    def test_segunda_sede_bloqueada(self):
        with self.assertRaises(ValidationError) as ctx:
            self._criar(nome_igreja='Sede 2', tipo_igreja='sede')
        self.assertTrue(any('única Sede principal' in m for m in ctx.exception.messages))

    def test_regional_subordinada_a_outra_regional_bloqueada(self):
        sede = self.sede_inicial
        regional = self._criar(nome_igreja='Regional 1', tipo_igreja='regional', igreja_superior=sede)
        with self.assertRaises(ValidationError) as ctx:
            self._criar(nome_igreja='Regional 2', tipo_igreja='regional', igreja_superior=regional)
        self.assertTrue(any('ligada diretamente à Sede' in m for m in ctx.exception.messages))

    def test_congregacao_direto_na_sede_bloqueada_quando_opcao_desligada(self):
        sede = self.sede_inicial
        self.assertFalse(self.ministerio.permite_congregacao_vinculo_direto_sede)
        with self.assertRaises(ValidationError) as ctx:
            self._criar(nome_igreja='Cong A', tipo_igreja='congregacao', igreja_superior=sede)
        self.assertTrue(any('diretamente à Sede' in m for m in ctx.exception.messages))

    def test_congregacao_direto_na_sede_permitida_quando_opcao_ligada(self):
        self.ministerio.permite_congregacao_vinculo_direto_sede = True
        self.ministerio.save(update_fields=['permite_congregacao_vinculo_direto_sede'])
        sede = self.sede_inicial
        cong = self._criar(nome_igreja='Cong A', tipo_igreja='congregacao', igreja_superior=sede)
        self.assertEqual(cong.igreja_superior_id, sede.id)

    def test_congregacao_ligada_a_regional_por_padrao(self):
        sede = self.sede_inicial
        regional = self._criar(nome_igreja='Regional', tipo_igreja='regional', igreja_superior=sede)
        cong = self._criar(nome_igreja='Cong', tipo_igreja='congregacao', igreja_superior=regional)
        self.assertEqual(cong.igreja_superior_id, regional.id)

    def test_vinculo_entre_ministerios_bloqueado(self):
        sede_b_ministerio = Ministerio.objects.create(
            nome_fantasia='Outro', administrador_principal=User.objects.create_user(username='admin2@test.local', password='x'), ativo=True
        )
        sede_b = Igreja.objects.get(ministerio=sede_b_ministerio)
        with self.assertRaises(ValidationError) as ctx:
            reg = Igreja(ministerio=self.ministerio, nome_igreja='Regional X', tipo_igreja='regional', igreja_superior=sede_b)
            reg.full_clean()
            reg.save()
        self.assertTrue(any('mesmo ministério' in m for m in ctx.exception.messages))

    def test_edicao_legado_sem_mudanca_estrutural_preservada(self):
        # cria estrutura inconsistente legada diretamente no banco (sem full_clean)
        Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Sede 2 Legada', tipo_igreja='sede')
        legada = Igreja.objects.get(nome_igreja='Sede 2 Legada')
        legada.nome_igreja = 'Sede 2 Legada Renomeada'
        legada.full_clean()  # não muda tipo/superior => não deve bloquear
        legada.save()
        legada.refresh_from_db()
        self.assertEqual(legada.nome_igreja, 'Sede 2 Legada Renomeada')

    def test_legado_inconsistente_exposto_como_pendencia(self):
        # segunda sede legada (inconsistente)
        Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Sede 2', tipo_igreja='sede')
        pendencias = pendencias_estrutura_ministerio(self.ministerio)
        self.assertTrue(len(pendencias) >= 1)
        self.assertTrue(any('única Sede principal' in p['issue'] for p in pendencias))

    def test_independente_deve_ser_unica(self):
        Igreja.objects.filter(ministerio=self.ministerio).delete()
        self._criar(nome_igreja='Indep', tipo_igreja='independente')
        with self.assertRaises(ValidationError):
            self._criar(nome_igreja='Outra', tipo_igreja='sede')

    def test_cadastro_inicial_independente_valido_via_full_clean(self):
        # Simula registro: sinal criou sede inicial; cadastro converte para independente.
        igreja = self.sede_inicial
        igreja.nome_igreja = 'Igreja Independente Inicial'
        igreja.tipo_igreja = 'independente'
        igreja.igreja_superior = None
        igreja.full_clean()
        igreja.save()
        igreja.refresh_from_db()
        self.assertEqual(igreja.tipo_igreja, 'independente')

    def test_cadastro_inicial_sede_valida_via_full_clean(self):
        igreja = self.sede_inicial
        igreja.nome_igreja = 'Igreja Sede Inicial'
        igreja.tipo_igreja = 'sede'
        igreja.igreja_superior = None
        igreja.full_clean()
        igreja.save()
        igreja.refresh_from_db()
        self.assertEqual(igreja.tipo_igreja, 'sede')

    def test_rede_pode_comecar_apenas_com_sede(self):
        self.assertEqual(Igreja.objects.filter(ministerio=self.ministerio).count(), 1)
        self.assertEqual(self.sede_inicial.tipo_igreja, 'sede')

    def test_desligar_vinculo_direto_sede_bloqueia_quando_ha_congregacoes_diretas(self):
        self.ministerio.permite_congregacao_vinculo_direto_sede = True
        self.ministerio.save(update_fields=['permite_congregacao_vinculo_direto_sede'])
        sede = self.sede_inicial
        self._criar(nome_igreja='Cong Direta', tipo_igreja='congregacao', igreja_superior=sede)
        erros = validate_ministerio_pode_desativar_vinculo_direto_sede(self.ministerio)
        self.assertTrue(erros)
        self.assertIn('Cong Direta', erros[0])
        conflitantes = congregacoes_vinculadas_diretamente_a_sede(self.ministerio)
        self.assertEqual([c.nome_igreja for c in conflitantes], ['Cong Direta'])

    def test_desligar_opcao_identifica_congregacoes_com_nomes_parecidos(self):
        self.ministerio.permite_congregacao_vinculo_direto_sede = True
        self.ministerio.save(update_fields=['permite_congregacao_vinculo_direto_sede'])
        sede = self.sede_inicial
        self._criar(nome_igreja='Congregação Esperança', tipo_igreja='congregacao', igreja_superior=sede)
        self._criar(nome_igreja='Congregação Esperança II', tipo_igreja='congregacao', igreja_superior=sede)
        form = MinisterioEditForm(instance=self.ministerio, data={
            'nome_fantasia': self.ministerio.nome_fantasia,
            'razao_social': self.ministerio.razao_social or '',
            'cnpj': self.ministerio.cnpj or '',
            'telefone': self.ministerio.telefone or '',
            'email': self.ministerio.email or '',
            'modelo_carta_recomendacao': 'padrao',
            'permite_congregacao_vinculo_direto_sede': False,
            'cep': '', 'rua': '', 'numero': '', 'complemento': '', 'bairro': '', 'cidade': '', 'estado': '',
        })
        self.assertFalse(form.is_valid())
        erro = ' '.join(form.errors.get('permite_congregacao_vinculo_direto_sede', []))
        self.assertIn('Congregação Esperança', erro)
        self.assertIn('Congregação Esperança II', erro)


class EstruturaIgrejasImpactoSubordinadasTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username='admin.impacto@test.local', password='x')
        self.ministerio = Ministerio.objects.create(
            nome_fantasia='Ministerio Impacto', administrador_principal=self.admin, ativo=True,
        )
        self.sede = Igreja.objects.get(ministerio=self.ministerio)

    def _criar(self, **kwargs):
        defaults = {'ministerio': self.ministerio, 'nome_igreja': 'Igreja', 'tipo_igreja': 'sede'}
        defaults.update(kwargs)
        obj = Igreja(**defaults)
        obj.full_clean()
        obj.save()
        return obj

    def test_alterar_regional_com_congregacoes_para_tipo_invalido_bloqueia(self):
        regional = self._criar(nome_igreja='Regional Norte', tipo_igreja='regional', igreja_superior=self.sede)
        self._criar(nome_igreja='Cong A', tipo_igreja='congregacao', igreja_superior=regional)
        regional.tipo_igreja = 'congregacao'
        regional.igreja_superior = self.sede  # seria inválido também, mas o impacto em subordinadas é o ponto
        with self.assertRaises(ValidationError) as ctx:
            regional.full_clean()
        msgs = ' '.join(ctx.exception.messages)
        self.assertIn('subordinadas', msgs)
        self.assertIn('Cong A', msgs)

    def test_alterar_sede_com_regionais_para_regional_bloqueia(self):
        regional = self._criar(nome_igreja='Regional Sul', tipo_igreja='regional', igreja_superior=self.sede)
        # tentar rebaixar sede para regional (estruturalmente inválido e também quebraria filha)
        self.sede.tipo_igreja = 'regional'
        self.sede.igreja_superior = None
        with self.assertRaises(ValidationError) as ctx:
            self.sede.full_clean()
        msgs = ' '.join(ctx.exception.messages)
        # deve bloquear (por ser sede principal/sem superior de sede ou por subordinadas)
        self.assertTrue(msgs)

    def test_alterar_sede_com_congregacoes_diretas_para_regional_bloqueia(self):
        self.ministerio.permite_congregacao_vinculo_direto_sede = True
        self.ministerio.save(update_fields=['permite_congregacao_vinculo_direto_sede'])
        cong = self._criar(nome_igreja='Cong Direta', tipo_igreja='congregacao', igreja_superior=self.sede)
        # mudar sede para regional (mudança estrutural): congregação filha passaria a estar sob regional - isso até seria ok para o filho,
        # mas a sede tem que continuar sede? aqui testamos que virar regional é inválido pela regra da própria sede (regional precisa de superior sede)
        self.sede.tipo_igreja = 'regional'
        self.sede.igreja_superior = None
        with self.assertRaises(ValidationError):
            self.sede.full_clean()

    def test_alterar_sede_para_independente_com_subordinadas_bloqueia(self):
        self._criar(nome_igreja='Regional 1', tipo_igreja='regional', igreja_superior=self.sede)
        self.sede.tipo_igreja = 'independente'
        self.sede.igreja_superior = None
        with self.assertRaises(ValidationError) as ctx:
            self.sede.full_clean()
        msgs = ' '.join(ctx.exception.messages)
        self.assertTrue('única unidade' in msgs or 'subordinadas' in msgs or 'independente' in msgs.lower())

    def test_mudar_ministerio_de_unidade_com_subordinadas_bloqueia(self):
        regional = self._criar(nome_igreja='Regional', tipo_igreja='regional', igreja_superior=self.sede)
        self._criar(nome_igreja='Cong', tipo_igreja='congregacao', igreja_superior=regional)
        outro = Ministerio.objects.create(nome_fantasia='Outro Min', administrador_principal=User.objects.create_user(username='u2@test.local', password='x'), ativo=True)
        # tentar mover regional para outro ministerio
        regional.ministerio = outro
        regional.igreja_superior = Igreja.objects.get(ministerio=outro)  # sede do outro
        with self.assertRaises(ValidationError) as ctx:
            regional.full_clean()
        msgs = ' '.join(ctx.exception.messages)
        self.assertIn('subordinadas', msgs)

    def test_correcao_explicita_valida_permitida(self):
        # Regional criada corretamente, depois corrigida para outro nome e mantida estrutura válida.
        regional = self._criar(nome_igreja='Regional', tipo_igreja='regional', igreja_superior=self.sede)
        regional.nome_igreja = 'Regional Corrigida'
        regional.full_clean()
        regional.save()
        regional.refresh_from_db()
        self.assertEqual(regional.nome_igreja, 'Regional Corrigida')

    def test_alterar_vinculo_de_unidade_superior_valido(self):
        # Mover congregação de uma regional para outra regional (correção válida).
        reg_a = self._criar(nome_igreja='Regional A', tipo_igreja='regional', igreja_superior=self.sede)
        reg_b = self._criar(nome_igreja='Regional B', tipo_igreja='regional', igreja_superior=self.sede)
        cong = self._criar(nome_igreja='Cong', tipo_igreja='congregacao', igreja_superior=reg_a)
        cong.igreja_superior = reg_b
        cong.full_clean()
        cong.save()
        cong.refresh_from_db()
        self.assertEqual(cong.igreja_superior_id, reg_b.id)


class EstruturaIgrejasFormTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username='admin.form@test.local', password='x')
        self.ministerio = Ministerio.objects.create(
            nome_fantasia='Ministerio Form', administrador_principal=self.admin, ativo=True,
        )
        self.sede = Igreja.objects.get(ministerio=self.ministerio)

    def _criar(self, **kwargs):
        defaults = {'ministerio': self.ministerio, 'nome_igreja': 'Igreja', 'tipo_igreja': 'sede'}
        defaults.update(kwargs)
        obj = Igreja(**defaults)
        obj.full_clean()
        obj.save()
        return obj

    def _post_data(self, obj, **overrides):
        data = {
            'nome_igreja': obj.nome_igreja,
            'tipo_igreja': obj.tipo_igreja,
            'igreja_superior': obj.igreja_superior_id or '',
            'data_fundacao': '',
            'cep': obj.cep or '',
            'rua': obj.rua or '',
            'numero_casa': obj.numero_casa or '',
            'complemento': obj.complemento or '',
            'bairro_distrito': obj.bairro_distrito or '',
            'cidade': obj.cidade or '',
            'estado': obj.estado or '',
            'pais': obj.pais or '',
            'email': obj.email or '',
            'cnpj': obj.cnpj or '',
            'telefone': obj.telefone or '',
            'celular': obj.celular or '',
            'site': obj.site or '',
            'pastor_local': obj.pastor_local or '',
            'pastor_regional': obj.pastor_regional or '',
            'moeda': obj.moeda or 'BRL',
            'ebd_periodo': obj.ebd_periodo or '',
            'ebd_dia_semana': obj.ebd_dia_semana if obj.ebd_dia_semana is not None else '',
            'ebd_horario': obj.ebd_horario or '',
            'ebd_pontos_presente': obj.ebd_pontos_presente if obj.ebd_pontos_presente is not None else 10,
            'ebd_pontos_biblia': obj.ebd_pontos_biblia if obj.ebd_pontos_biblia is not None else 5,
            'ebd_pontos_revista': obj.ebd_pontos_revista if obj.ebd_pontos_revista is not None else 5,
            'ebd_pontos_oferta': obj.ebd_pontos_oferta if obj.ebd_pontos_oferta is not None else 2,
            'ebd_pontos_visitante': obj.ebd_pontos_visitante if obj.ebd_pontos_visitante is not None else 10,
            'observacoes': obj.observacoes or '',
            'logo1': '',
            'logo2': '',
            'conta_padrao_financeiro': '',
            'conta_padrao_eventos': '',
        }
        data.update(overrides)
        return data

    def test_edicao_legada_apenas_nome_preserva_vinculo_no_banco(self):
        # Cria legado inconsistente: congregação diretamente sob sede com opção desligada.
        cong = Igreja.objects.create(
            ministerio=self.ministerio, nome_igreja='Cong Legada', tipo_igreja='congregacao', igreja_superior=self.sede
        )
        form = IgrejaEditForm(instance=cong, ministerio=self.ministerio, data=self._post_data(cong, nome_igreja='Cong Legada Renomeada'))
        self.assertTrue(form.is_valid(), form.errors.as_json())
        form.save()
        cong.refresh_from_db()
        self.assertEqual(cong.nome_igreja, 'Cong Legada Renomeada')
        self.assertEqual(cong.igreja_superior_id, self.sede.id)  # vínculo preservado
        self.assertEqual(cong.tipo_igreja, 'congregacao')

    def test_form_bloqueia_mudanca_estrutural_invalida(self):
        regional = self._criar(nome_igreja='Regional', tipo_igreja='regional', igreja_superior=self.sede)
        form = IgrejaEditForm(instance=regional, ministerio=self.ministerio, data=self._post_data(regional, tipo_igreja='sede'))
        self.assertFalse(form.is_valid())
        self.assertTrue(form.errors)

    def test_form_permite_correcao_estrutural_valida(self):
        # congregação sem superior (legado) corrigida para ficar sob regional.
        reg = self._criar(nome_igreja='Regional', tipo_igreja='regional', igreja_superior=self.sede)
        cong = Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Cong Solta', tipo_igreja='congregacao', igreja_superior=None)
        form = IgrejaEditForm(instance=cong, ministerio=self.ministerio, data=self._post_data(cong, igreja_superior=reg.id))
        self.assertTrue(form.is_valid(), form.errors.as_json())
        form.save()
        cong.refresh_from_db()
        self.assertEqual(cong.igreja_superior_id, reg.id)

    def test_auto_referencia_bloqueada_ao_converter_regional_em_congregacao(self):
        # regressão: não pode apontar para si mesma, mesmo em troca de tipo.
        # Form já exclui a própria instância do queryset; o service/model também bloqueia.
        regional = self._criar(nome_igreja='Regional Self', tipo_igreja='regional', igreja_superior=self.sede)
        data = self._post_data(regional, tipo_igreja='congregacao', igreja_superior=regional.id)
        form = IgrejaEditForm(instance=regional, ministerio=self.ministerio, data=data)
        self.assertFalse(form.is_valid())  # bloqueado (queryset/form) — não pode se selecionar

        # regressão no serviço central (defesa em profundidade)
        from configuracao.services_estrutura_igrejas import validate_igreja_estrutura
        with self.assertRaises(ValidationError) as ctx:
            validate_igreja_estrutura(
                tipo_igreja='congregacao', igreja_superior=regional, ministerio=self.ministerio,
                instance=regional, enforce=True,
            )
        self.assertTrue(any('si mesma' in m for m in ctx.exception.messages))

    def test_ciclo_em_estrutura_legada_bloqueado_ao_criar_novo_vinculo(self):
        # legado: B aponta para A (sem clean). Tentar fazer A apontar para B cria ciclo A->B->A.
        a = self._criar(nome_igreja='Regional A', tipo_igreja='regional', igreja_superior=self.sede)
        b = Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Regional B Legada', tipo_igreja='regional', igreja_superior=a)
        # novo vínculo (mudança estrutural) que fecharia ciclo
        a.igreja_superior = b
        with self.assertRaises(ValidationError) as ctx:
            a.full_clean()
        msgs = ' '.join(ctx.exception.messages)
        self.assertIn('ciclo', msgs.lower())

    def test_edicao_nao_estrutural_de_legado_ciclico_preservada(self):
        # legado cíclico criado sem clean
        a = Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Reg Ciclo A', tipo_igreja='regional', igreja_superior=self.sede)
        b = Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Reg Ciclo B', tipo_igreja='regional', igreja_superior=self.sede)
        Igreja.objects.filter(pk=a.pk).update(igreja_superior_id=b.pk)
        Igreja.objects.filter(pk=b.pk).update(igreja_superior_id=a.pk)
        a.refresh_from_db()
        # edição NÃO estrutural (só nome) deve preservar
        a.nome_igreja = 'Reg Ciclo A Renomeada'
        a.full_clean()
        a.save()
        a.refresh_from_db()
        self.assertEqual(a.nome_igreja, 'Reg Ciclo A Renomeada')
        self.assertEqual(a.igreja_superior_id, b.pk)


class ExclusaoIgrejaTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username='admin.excluir@test.local', password='x')
        self.ministerio = Ministerio.objects.create(
            nome_fantasia='Ministerio Excluir', administrador_principal=self.admin, ativo=True,
        )
        self.sede = Igreja.objects.get(ministerio=self.ministerio)
        from unittest.mock import patch
        self._ctx_patchers = [
            patch('contas.contexto_atuacao_enforcement.resposta_contexto_ministerial', return_value=None),
            patch('contas.contexto_atuacao_enforcement.obter_contexto_atuacao_ativo', return_value=None),
        ]
        for p in self._ctx_patchers:
            p.start()

    def tearDown(self):
        for p in self._ctx_patchers:
            p.stop()

    def _criar(self, **kwargs):
        defaults = {'ministerio': self.ministerio, 'nome_igreja': 'Igreja', 'tipo_igreja': 'sede'}
        defaults.update(kwargs)
        obj = Igreja(**defaults)
        obj.full_clean()
        obj.save()
        return obj

    def test_exclusao_sede_com_subordinadas_bloqueada_no_service(self):
        self._criar(nome_igreja='Regional Filha', tipo_igreja='regional', igreja_superior=self.sede)
        from configuracao.services_estrutura_igrejas import bloquear_exclusao_igreja_com_subordinadas
        with self.assertRaises(ValidationError) as ctx:
            bloquear_exclusao_igreja_com_subordinadas(self.sede)
        msgs = ' '.join(ctx.exception.messages)
        self.assertIn('Regional Filha', msgs)
        self.assertIn('Reorganize', msgs)

    def test_exclusao_regional_com_congregacoes_bloqueada_no_service(self):
        regional = self._criar(nome_igreja='Regional', tipo_igreja='regional', igreja_superior=self.sede)
        self._criar(nome_igreja='Cong Filha', tipo_igreja='congregacao', igreja_superior=regional)
        from configuracao.services_estrutura_igrejas import issues_exclusao_igreja
        issues = issues_exclusao_igreja(regional)
        self.assertTrue(issues)
        self.assertIn('Cong Filha', issues[0])

    def test_exclusao_igreja_sem_subordinadas_permitida(self):
        regional = self._criar(nome_igreja='Regional Vazia', tipo_igreja='regional', igreja_superior=self.sede)
        from configuracao.services_estrutura_igrejas import issues_exclusao_igreja
        self.assertEqual(issues_exclusao_igreja(regional), [])

    def test_exclusao_via_view_bloqueia_quando_ha_subordinadas(self):
        from django.test import Client
        from django.urls import reverse
        from django.contrib.auth.models import Group
        from django.contrib.messages import get_messages
        from contas.constants import ADMIN_MINISTERIO
        # preparar usuário admin
        user = User.objects.create_user(username='adminview@test.local', email='adminview@test.local', password='SenhaForte123!')
        grupo, _ = Group.objects.get_or_create(name=ADMIN_MINISTERIO)
        user.groups.add(grupo)
        from configuracao.models import PerfilUsuario
        PerfilUsuario.objects.get_or_create(user=user, defaults={'ministerio': self.ministerio})
        # garantir perfil aponta pro ministerio
        PerfilUsuario.objects.filter(user=user).update(ministerio=self.ministerio)
        filha = self._criar(nome_igreja='Regional Filha', tipo_igreja='regional', igreja_superior=self.sede)

        c = Client()
        c.force_login(user)
        session = c.session
        session['igreja_ativa_id'] = self.sede.id
        session['ministerio_ativo_id'] = self.ministerio.id
        session.save()
        url = reverse('configuracao:excluir_igreja', args=[self.sede.id])
        resp = c.post(url)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.url, reverse('configuracao:lista_igrejas'))
        msgs = [str(m) for m in get_messages(resp.wsgi_request)]
        self.assertTrue(any('Regional Filha' in m and 'Reorganize' in m for m in msgs))
        self.assertTrue(Igreja.objects.filter(pk=self.sede.pk).exists())
        self.assertTrue(Igreja.objects.filter(pk=filha.pk).exists())

    def test_exclusao_via_view_permite_quando_sem_subordinadas(self):
        from django.test import Client
        from django.urls import reverse
        from django.contrib.auth.models import Group
        from contas.constants import ADMIN_MINISTERIO
        user = User.objects.create_user(username='adminview2@test.local', email='adminview2@test.local', password='SenhaForte123!')
        grupo, _ = Group.objects.get_or_create(name=ADMIN_MINISTERIO)
        user.groups.add(grupo)
        from configuracao.models import PerfilUsuario
        PerfilUsuario.objects.get_or_create(user=user, defaults={'ministerio': self.ministerio})
        PerfilUsuario.objects.filter(user=user).update(ministerio=self.ministerio)
        regional = self._criar(nome_igreja='Regional Vazia', tipo_igreja='regional', igreja_superior=self.sede)

        c = Client()
        c.force_login(user)
        session = c.session
        session['igreja_ativa_id'] = self.sede.id
        session['ministerio_ativo_id'] = self.ministerio.id
        session.save()
        url = reverse('configuracao:excluir_igreja', args=[regional.id])
        resp = c.post(url)
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(Igreja.objects.filter(pk=regional.pk).exists())
        self.assertTrue(Igreja.objects.filter(pk=self.sede.pk).exists())

    def test_admin_delete_model_bloqueia_subordinadas(self):
        from django.contrib.admin.sites import AdminSite
        from django.test import RequestFactory
        from django.contrib.messages.storage.fallback import FallbackStorage
        from configuracao.admin_ministerio import IgrejaAdmin
        self._criar(nome_igreja='Regional Filha Adm', tipo_igreja='regional', igreja_superior=self.sede)
        rf = RequestFactory()
        request = rf.post('/admin/')
        request.user = self.admin
        setattr(request, 'session', 'session')
        messages_storage = FallbackStorage(request)
        setattr(request, '_messages', messages_storage)
        admin = IgrejaAdmin(Igreja, AdminSite())
        with self.assertRaises(Exception):
            admin.delete_model(request, self.sede)
        self.assertTrue(Igreja.objects.filter(pk=self.sede.pk).exists())

    def test_admin_delete_queryset_bloqueia_lote_com_subordinadas(self):
        from django.contrib.admin.sites import AdminSite
        from django.test import RequestFactory
        from django.contrib.messages.storage.fallback import FallbackStorage
        from configuracao.admin_ministerio import IgrejaAdmin
        self._criar(nome_igreja='Regional Filha Lote', tipo_igreja='regional', igreja_superior=self.sede)
        rf = RequestFactory()
        request = rf.post('/admin/')
        request.user = self.admin
        setattr(request, 'session', 'session')
        setattr(request, '_messages', FallbackStorage(request))
        admin = IgrejaAdmin(Igreja, AdminSite())
        qs = Igreja.objects.filter(pk=self.sede.pk)
        with self.assertRaises(Exception):
            admin.delete_queryset(request, qs)
        self.assertTrue(Igreja.objects.filter(pk=self.sede.pk).exists())

    def test_admin_post_exclusao_individual_sem_subordinadas_exclui(self):
        from django.contrib.auth.models import User as DjangoUser
        # cria superuser para acesso real ao admin
        su = DjangoUser.objects.create_superuser(username='su_admin_del@test.local', email='su_admin_del@test.local', password='SenhaForte123!')
        regional = self._criar(nome_igreja='Regional Admin Vazia', tipo_igreja='regional', igreja_superior=self.sede)
        c = self.client
        c.force_login(su)
        url = f'/admin/configuracao/igreja/{regional.pk}/delete/'
        resp = c.post(url, {'post': 'yes'}, follow=True)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Igreja.objects.filter(pk=regional.pk).exists())
        # sem erro 500 / página de erro
        content = resp.content.decode('utf-8', errors='ignore')
        self.assertNotIn('Server Error (500)', content)

    def test_admin_post_exclusao_individual_com_subordinadas_bloqueia_com_mensagem(self):
        from django.contrib.auth.models import User as DjangoUser
        su = DjangoUser.objects.create_superuser(username='su_admin_block@test.local', email='su_admin_block@test.local', password='SenhaForte123!')
        filha = self._criar(nome_igreja='Regional Filha Admin', tipo_igreja='regional', igreja_superior=self.sede)
        c = self.client
        c.force_login(su)
        url = f'/admin/configuracao/igreja/{self.sede.pk}/delete/'
        resp = c.post(url, {'post': 'yes'}, follow=True)
        # deve responder sem 500 e preservar registros
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(Igreja.objects.filter(pk=self.sede.pk).exists())
        self.assertTrue(Igreja.objects.filter(pk=filha.pk).exists())
        content = resp.content.decode('utf-8', errors='ignore')
        self.assertNotIn('Server Error (500)', content)
        self.assertIn('Regional Filha Admin', content)
        self.assertTrue(('Reorganize' in content) or ('subordinadas' in content.lower()))

    def test_admin_post_exclusao_lote_sem_subordinadas_exclui(self):
        from django.contrib.auth.models import User as DjangoUser
        su = DjangoUser.objects.create_superuser(username='su_admin_bulk_ok@test.local', email='su_admin_bulk_ok@test.local', password='SenhaForte123!')
        r1 = self._criar(nome_igreja='Regional Lote A', tipo_igreja='regional', igreja_superior=self.sede)
        r2 = self._criar(nome_igreja='Regional Lote B', tipo_igreja='regional', igreja_superior=self.sede)
        c = self.client
        c.force_login(su)
        url = '/admin/configuracao/igreja/'
        resp = c.post(url, {
            'action': 'delete_selected',
            '_selected_action': [str(r1.pk), str(r2.pk)],
            'post': 'yes',
        }, follow=True)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Igreja.objects.filter(pk=r1.pk).exists())
        self.assertFalse(Igreja.objects.filter(pk=r2.pk).exists())
        self.assertTrue(Igreja.objects.filter(pk=self.sede.pk).exists())
        content = resp.content.decode('utf-8', errors='ignore')
        self.assertNotIn('Server Error (500)', content)

    def test_admin_post_exclusao_lote_com_subordinadas_bloqueia_com_mensagem(self):
        from django.contrib.auth.models import User as DjangoUser
        su = DjangoUser.objects.create_superuser(username='su_admin_bulk_block@test.local', email='su_admin_bulk_block@test.local', password='SenhaForte123!')
        filha = self._criar(nome_igreja='Regional Filha Bulk', tipo_igreja='regional', igreja_superior=self.sede)
        c = self.client
        c.force_login(su)
        url = '/admin/configuracao/igreja/'
        resp = c.post(url, {
            'action': 'delete_selected',
            '_selected_action': [str(self.sede.pk)],
            'post': 'yes',
        }, follow=True)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(Igreja.objects.filter(pk=self.sede.pk).exists())
        self.assertTrue(Igreja.objects.filter(pk=filha.pk).exists())
        content = resp.content.decode('utf-8', errors='ignore')
        self.assertNotIn('Server Error (500)', content)
        self.assertIn('Regional Filha Bulk', content)
        self.assertTrue(('Reorganize' in content) or ('subordinadas' in content.lower()))
