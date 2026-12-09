from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from configuracao.models import AssinaturaMinisterio, Igreja, Ministerio, PerfilUsuario, Plano
from contas.constants import ADMIN_MINISTERIO, PASTOR_LOCAL, PASTOR_REGIONAL
from contas.contexto_atuacao import resolver_contextos_atuacao
from secretaria.models import Cargo, Membro, MembroCargo, StatusPessoa, TipoPessoa


class CargoAutorizacaoViewsTest(TestCase):
    def setUp(self):
        user_model = get_user_model()

        self.user_admin_principal = user_model.objects.create_user(
            username='admin_principal_ministerio',
            password='pass123',
        )
        self.user_local = user_model.objects.create_user(
            username='pastor_local_user',
            password='pass123',
        )
        self.user_regional = user_model.objects.create_user(
            username='pastor_regional_user',
            password='pass123',
        )

        self.ministerio = Ministerio.objects.create(
            nome_fantasia='Ministerio Teste Escopo Cargos',
            administrador_principal=self.user_admin_principal,
            ativo=True,
        )
        self.igreja = Igreja.objects.create(
            nome_igreja='Igreja Teste Escopo Cargos',
            ministerio=self.ministerio,
        )

        self.perfil_local = PerfilUsuario.objects.create(
            user=self.user_local,
            ministerio=self.ministerio,
        )
        self.perfil_local.igrejas_permitidas.add(self.igreja)

        self.perfil_regional = PerfilUsuario.objects.create(
            user=self.user_regional,
            ministerio=self.ministerio,
        )
        self.perfil_regional.igrejas_permitidas.add(self.igreja)

        self.grupo_admin, _ = Group.objects.get_or_create(name=ADMIN_MINISTERIO)
        self.grupo_pastor_regional, _ = Group.objects.get_or_create(name=PASTOR_REGIONAL)
        self.grupo_pastor_local, _ = Group.objects.get_or_create(name=PASTOR_LOCAL)

        self.user_local.groups.add(self.grupo_pastor_local)
        self.user_regional.groups.add(self.grupo_pastor_regional)

        self.cargo_superior = Cargo.objects.create(
            nome='Cargo Superior Admin',
            grupo_permissao=self.grupo_admin,
        )
        self.cargo_local = Cargo.objects.create(
            nome='Cargo Local Pastor',
            grupo_permissao=self.grupo_pastor_local,
        )
        self.cargo_sem_grupo = Cargo.objects.create(
            nome='Cargo Sem Grupo',
            grupo_permissao=None,
        )

        self.tipo_membro = TipoPessoa.objects.create(nome='Membro')
        self.status_ativo = StatusPessoa.objects.create(nome='Ativo')
        self.membro_local = Membro.objects.create(
            nome='Membro Local Cargos',
            igreja=self.igreja,
            tipo_pessoa=self.tipo_membro,
            status_pessoa=self.status_ativo,
        )

        MembroCargo.objects.create(
            membro=self.membro_local,
            cargo=self.cargo_local,
            data_inicio=timezone.now().date(),
        )
        MembroCargo.objects.create(
            membro=self.membro_local,
            cargo=self.cargo_sem_grupo,
            data_inicio=timezone.now().date(),
        )

        from tests.support.pastoral import pastor_explicito_para_teste
        pastor_explicito_para_teste(self.user_local)
        self.igreja_fora = Igreja.objects.create(
            nome_igreja='Igreja Fora Escopo Cargos',
            ministerio=self.ministerio,
        )
        self.membro_fora = Membro.objects.create(
            nome='Membro Fora Escopo Cargos',
            igreja=self.igreja_fora,
            tipo_pessoa=self.tipo_membro,
            status_pessoa=self.status_ativo,
        )

        plano_secretaria = Plano.objects.create(
            nome='ministerio',
            codigo_plano='fixture_cargos_secretaria_17d',
            preco_mensal=Decimal('10.00'),
            preco_anual=Decimal('0.00'),
            ativo=True,
            limite_membros=10,
            limite_igrejas=Igreja.objects.filter(ministerio=self.ministerio).count(),
            permite_modulo_secretaria=True,
            permite_modulo_agenda=False,
            permite_modulo_eventos=False,
            permite_modulo_financeiro=False,
            permite_modulo_escola_biblica=False,
            permite_modulo_comunicacao=False,
        )
        agora = timezone.now()
        AssinaturaMinisterio.objects.create(
            ministerio=self.ministerio,
            plano=plano_secretaria,
            status='ativa',
            ciclo_pagamento='mensal',
            data_inicio=agora - timedelta(days=1),
            data_fim=agora + timedelta(days=29),
        )

    def _ativar_contexto_pastor_local(self):
        contextos = [
            contexto for contexto in resolver_contextos_atuacao(self.user_local)
            if contexto.tipo == 'pastor-local'
            and contexto.igreja_id == self.igreja.pk
            and contexto.ministerio_id == self.ministerio.pk
        ]
        self.assertEqual(len(contextos), 1, 'Pastor Local não elegível na igreja esperada')
        response = self.client.post(
            reverse('contas:contexto_atuacao'), {'chave': contextos[0].chave},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.session['contexto_atuacao'], contextos[0].chave)
        self.assertEqual(self.client.session['igreja_ativa_id'], self.igreja.pk)
        self.assertEqual(self.client.session['_auth_user_id'], str(self.user_local.pk))

    def test_pastor_local_lista_cargos_filtra_grupos_superiores(self):
        self.client.force_login(self.user_local)
        self._ativar_contexto_pastor_local()

        response = self.client.get(reverse('secretaria:lista_cargos'))

        self.assertEqual(response.status_code, 200)
        cargos_exibidos = {cargo.nome for cargo in response.context['cargos']}
        self.assertIn(self.cargo_local.nome, cargos_exibidos)
        self.assertIn(self.cargo_sem_grupo.nome, cargos_exibidos)
        self.assertNotIn(self.cargo_superior.nome, cargos_exibidos)

    def test_pastor_local_nao_pode_editar_cargo_superior_por_url_direta(self):
        self.client.force_login(self.user_local)
        self._ativar_contexto_pastor_local()

        response = self.client.get(
            reverse('secretaria:editar_cargo', kwargs={'cargo_id': self.cargo_superior.id})
        )

        self.assertEqual(response.status_code, 403)

    def test_pastor_local_nao_pode_excluir_cargo_superior_por_url_direta(self):
        self.client.force_login(self.user_local)
        self._ativar_contexto_pastor_local()

        response = self.client.get(
            reverse('secretaria:excluir_cargo', kwargs={'cargo_id': self.cargo_superior.id})
        )

        self.assertEqual(response.status_code, 403)

    def test_pastor_local_nao_pode_gerenciar_ocupantes_de_cargo_superior(self):
        self.client.force_login(self.user_local)
        self._ativar_contexto_pastor_local()

        response = self.client.get(
            reverse('secretaria:gerenciar_ocupantes', kwargs={'cargo_id': self.cargo_superior.id})
        )

        self.assertEqual(response.status_code, 403)

    def test_pastor_local_form_criar_cargo_limita_grupos_disponiveis(self):
        self.client.force_login(self.user_local)
        self._ativar_contexto_pastor_local()

        response = self.client.get(reverse('secretaria:criar_cargo'))

        self.assertEqual(response.status_code, 200)
        grupos_disponiveis = set(
            response.context['form'].fields['grupo_permissao'].queryset.values_list('name', flat=True)
        )
        self.assertIn(PASTOR_LOCAL, grupos_disponiveis)
        self.assertNotIn(ADMIN_MINISTERIO, grupos_disponiveis)

    def test_pastor_regional_lista_cargos_filtra_grupos_superiores(self):
        self.client.force_login(self.user_regional)

        response = self.client.get(reverse('secretaria:lista_cargos'))

        self.assertEqual(response.status_code, 200)
        cargos_exibidos = {cargo.nome for cargo in response.context['cargos']}
        self.assertIn(self.cargo_local.nome, cargos_exibidos)
        self.assertIn(self.cargo_sem_grupo.nome, cargos_exibidos)
        self.assertNotIn(self.cargo_superior.nome, cargos_exibidos)

    def test_gerenciar_ocupantes_mostra_apenas_ocupantes_no_escopo_com_nome(self):
        MembroCargo.objects.create(
            membro=self.membro_local,
            cargo=self.cargo_local,
            data_inicio=timezone.now().date(),
        )
        MembroCargo.objects.create(
            membro=self.membro_fora,
            cargo=self.cargo_local,
            data_inicio=timezone.now().date(),
        )

        self.client.force_login(self.user_local)
        self._ativar_contexto_pastor_local()
        response = self.client.get(
            reverse('secretaria:gerenciar_ocupantes', kwargs={'cargo_id': self.cargo_local.id})
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(self.membro_local.nome, response.content.decode('utf-8'))
        self.assertNotIn(self.membro_fora.nome, response.content.decode('utf-8'))

    def test_post_gerenciar_ocupantes_persiste_e_aparece_em_lista_cargos(self):
        self.client.force_login(self.user_local)
        self._ativar_contexto_pastor_local()

        response_post = self.client.post(
            reverse('secretaria:gerenciar_ocupantes', kwargs={'cargo_id': self.cargo_local.id}),
            {'ocupantes': str(self.membro_local.pk)},
            follow=True,
        )

        self.assertEqual(response_post.status_code, 200)
        self.assertTrue(
            MembroCargo.objects.filter(
                cargo=self.cargo_local,
                membro=self.membro_local,
                data_fim__isnull=True,
            ).exists()
        )

        response_lista = self.client.get(reverse('secretaria:lista_cargos'))
        self.assertEqual(response_lista.status_code, 200)
        cargo_ctx = next(c for c in response_lista.context['cargos'] if c.id == self.cargo_local.id)
        nomes_ocupantes = {m.nome for m in cargo_ctx.ocupantes}
        self.assertIn(self.membro_local.nome, nomes_ocupantes)

class CargoOcupantesAtomicidadeTest(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.user_admin_principal = user_model.objects.create_user(
            username='admin_atomic_cargos',
            password='pass123',
        )
        self.user_local = user_model.objects.create_user(
            username='pastor_local_atomic',
            password='pass123',
        )
        self.ministerio = Ministerio.objects.create(
            nome_fantasia='Ministerio Atomic Cargos',
            administrador_principal=self.user_admin_principal,
            ativo=True,
        )
        self.igreja = Igreja.objects.create(
            nome_igreja='Igreja Atomic Cargos',
            ministerio=self.ministerio,
        )
        self.perfil_local = PerfilUsuario.objects.create(
            user=self.user_local,
            ministerio=self.ministerio,
        )
        self.perfil_local.igrejas_permitidas.add(self.igreja)
        self.grupo_pastor_local, _ = Group.objects.get_or_create(name=PASTOR_LOCAL)
        self.user_local.groups.add(self.grupo_pastor_local)
        self.cargo = Cargo.objects.create(nome='Cargo Atomic', grupo_permissao=self.grupo_pastor_local)
        self.tipo_membro = TipoPessoa.objects.create(nome='Membro')
        self.status_ativo = StatusPessoa.objects.create(nome='Ativo')
        self.m1 = Membro.objects.create(nome='M1 Atomic', igreja=self.igreja, tipo_pessoa=self.tipo_membro, status_pessoa=self.status_ativo)
        self.m2 = Membro.objects.create(nome='M2 Atomic', igreja=self.igreja, tipo_pessoa=self.tipo_membro, status_pessoa=self.status_ativo)
        from tests.support.pastoral import pastor_explicito_para_teste
        pastor_explicito_para_teste(self.user_local)
        plano_secretaria = Plano.objects.create(
            nome='ministerio',
            codigo_plano='fixture_cargos_atomic_17t1ba',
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
        )
        AssinaturaMinisterio.objects.create(
            ministerio=self.ministerio,
            plano=plano_secretaria,
            status='ativa',
            ciclo_pagamento='mensal',
            data_inicio=timezone.now().date() - timedelta(days=1),
            data_fim=timezone.now().date() + timedelta(days=29),
        )
        self.client.force_login(self.user_local)
        session = self.client.session
        session['contexto_atuacao'] = f'pastor-local:igreja:{self.igreja.pk}'
        session['igreja_ativa_id'] = self.igreja.pk
        session.save()

    def test_post_gerenciar_ocupantes_rollback_total_quando_segunda_operacao_falha(self):
        MembroCargo.objects.create(membro=self.m1, cargo=self.cargo, data_inicio=timezone.localdate(), data_fim=None)
        original_save = MembroCargo.save
        calls = {'n': 0}

        def flaky_save(self_obj, *args, **kwargs):
            # allow first save? we want removal (save existing) to happen then fail on create path.
            # create() calls save() too; detect new instances.
            if self_obj.pk is None and self_obj.membro_id == self.m2.pk:
                calls['n'] += 1
                raise RuntimeError('falha simulada na criacao')
            return original_save(self_obj, *args, **kwargs)

        from unittest.mock import patch
        with patch('secretaria.views.cargos.MembroCargo.save', autospec=True, side_effect=flaky_save):
            with self.assertRaises(RuntimeError):
                self.client.post(
                    reverse('secretaria:gerenciar_ocupantes', kwargs={'cargo_id': self.cargo.id}),
                    {'ocupantes': str(self.m2.pk)},  # remove m1, add m2
                )

        self.assertTrue(MembroCargo.objects.filter(membro=self.m1, cargo=self.cargo, data_fim__isnull=True).exists())
        self.assertFalse(MembroCargo.objects.filter(membro=self.m2, cargo=self.cargo, data_fim__isnull=True).exists())

    def test_post_gerenciar_ocupantes_adiciona_e_remove_multiplos_no_mesmo_post(self):
        m3 = Membro.objects.create(nome='M3 Atomic', igreja=self.igreja, tipo_pessoa=self.tipo_membro, status_pessoa=self.status_ativo)
        MembroCargo.objects.create(membro=self.m1, cargo=self.cargo, data_inicio=timezone.localdate(), data_fim=None)
        MembroCargo.objects.create(membro=self.m2, cargo=self.cargo, data_inicio=timezone.localdate(), data_fim=None)

        response = self.client.post(
            reverse('secretaria:gerenciar_ocupantes', kwargs={'cargo_id': self.cargo.id}),
            {'ocupantes': f'{self.m2.pk},{m3.pk}'},  # keep m2, remove m1, add m3
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(MembroCargo.objects.filter(membro=self.m1, cargo=self.cargo, data_fim__isnull=True).exists())
        self.assertTrue(MembroCargo.objects.filter(membro=self.m2, cargo=self.cargo, data_fim__isnull=True).exists())
        self.assertTrue(MembroCargo.objects.filter(membro=m3, cargo=self.cargo, data_fim__isnull=True).exists())

    def test_post_gerenciar_ocupantes_rejeita_membro_fora_do_escopo_sem_mutacao_parcial(self):
        outra_igreja = Igreja.objects.create(nome_igreja='Outra Igreja Atomic', ministerio=self.ministerio)
        m_fora = Membro.objects.create(nome='M Fora Escopo', igreja=outra_igreja, tipo_pessoa=self.tipo_membro, status_pessoa=self.status_ativo)
        MembroCargo.objects.create(membro=self.m1, cargo=self.cargo, data_inicio=timezone.localdate(), data_fim=None)

        response = self.client.post(
            reverse('secretaria:gerenciar_ocupantes', kwargs={'cargo_id': self.cargo.id}),
            {'ocupantes': f'{self.m2.pk},{m_fora.pk}'},  # tenta remover m1 e adicionar m2 + fora escopo
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        # rollback/sem muta??o parcial
        self.assertTrue(MembroCargo.objects.filter(membro=self.m1, cargo=self.cargo, data_fim__isnull=True).exists())
        self.assertFalse(MembroCargo.objects.filter(membro=self.m2, cargo=self.cargo, data_fim__isnull=True).exists())
        self.assertFalse(MembroCargo.objects.filter(membro=m_fora, cargo=self.cargo, data_fim__isnull=True).exists())
        msgs = [m.message.lower() for m in response.context['messages']]
        self.assertTrue(any('nenhuma altera??o foi aplicada' in m for m in msgs))

    def test_post_gerenciar_ocupantes_rejeita_membro_que_deixou_de_ser_elegivel_apos_lock(self):
        MembroCargo.objects.create(membro=self.m1, cargo=self.cargo, data_inicio=timezone.localdate(), data_fim=None)
        status_inativo = StatusPessoa.objects.create(nome='Inativo')

        real_filter = Membro.objects.filter

        def filter_side_effect(*args, **kwargs):
            qs = real_filter(*args, **kwargs)
            # Quando a view revalida elegibilidade p?s-lock (filtro por pk__in + igreja__in),
            # simulamos altera??o concorrente: m2 deixa de estar ativo antes da avalia??o.
            if kwargs.get('pk__in') is not None and kwargs.get('igreja__in') is not None:
                Membro.objects.filter(pk=self.m2.pk).update(status_pessoa=status_inativo)
            return qs

        from unittest.mock import patch
        with patch('secretaria.views.cargos.Membro.objects.filter', side_effect=filter_side_effect):
            response = self.client.post(
                reverse('secretaria:gerenciar_ocupantes', kwargs={'cargo_id': self.cargo.id}),
                {'ocupantes': f'{self.m2.pk}'},  # tenta remover m1 e adicionar m2 (tornou-se ineleg?vel)
                follow=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(MembroCargo.objects.filter(membro=self.m1, cargo=self.cargo, data_fim__isnull=True).exists())
        self.assertFalse(MembroCargo.objects.filter(membro=self.m2, cargo=self.cargo, data_fim__isnull=True).exists())
        msgs = [m.message.lower() for m in response.context['messages']]
        self.assertTrue(any('deixou de ser eleg?vel' in m or 'nenhuma altera??o foi aplicada' in m for m in msgs))

    def test_post_gerenciar_ocupantes_nao_cria_duplicata_quando_ocupacao_ativa_ja_existe(self):
        # Estado concorrente: m2 j? est? ativo no cargo, mas o POST tamb?m tenta adicion?-lo.
        MembroCargo.objects.create(membro=self.m2, cargo=self.cargo, data_inicio=timezone.localdate(), data_fim=None)
        response = self.client.post(
            reverse('secretaria:gerenciar_ocupantes', kwargs={'cargo_id': self.cargo.id}),
            {'ocupantes': f'{self.m2.pk},{self.m2.pk}'},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(MembroCargo.objects.filter(membro=self.m2, cargo=self.cargo, data_fim__isnull=True).count(), 1)

    def test_post_gerenciar_ocupantes_rejeita_membro_transferido_para_outra_igreja_pos_lock(self):
        outra_igreja = Igreja.objects.create(nome_igreja='Igreja Transferida Atomic', ministerio=self.ministerio)
        MembroCargo.objects.create(membro=self.m1, cargo=self.cargo, data_inicio=timezone.localdate(), data_fim=None)

        real_filter = Membro.objects.filter

        def filter_side_effect(*args, **kwargs):
            qs = real_filter(*args, **kwargs)
            if kwargs.get('pk__in') is not None and kwargs.get('igreja__in') is not None:
                # Simula transfer?ncia/altera??o de igreja antes da grava??o.
                Membro.objects.filter(pk=self.m2.pk).update(igreja=outra_igreja)
            return qs

        from unittest.mock import patch
        with patch('secretaria.views.cargos.Membro.objects.filter', side_effect=filter_side_effect):
            response = self.client.post(
                reverse('secretaria:gerenciar_ocupantes', kwargs={'cargo_id': self.cargo.id}),
                {'ocupantes': f'{self.m2.pk}'},
                follow=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(MembroCargo.objects.filter(membro=self.m1, cargo=self.cargo, data_fim__isnull=True).exists())
        self.assertFalse(MembroCargo.objects.filter(membro=self.m2, cargo=self.cargo, data_fim__isnull=True).exists())
