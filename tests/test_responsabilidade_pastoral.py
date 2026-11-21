from tests.support.pessoa_usuario import (
    associar_pessoa_usuario_coerente,
    operador_tecnico_pessoa_usuario_para_teste,
)
from datetime import date

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from configuracao.models import Igreja, Ministerio, PerfilUsuario
from contas.constants import ADMIN_MINISTERIO, PASTOR_LOCAL
from contas.contexto_atuacao import resolver_contextos_atuacao
from secretaria.models import Pessoa, ResponsabilidadePastoral, StatusPessoa, TipoPessoa
from secretaria.services_responsabilidade_pastoral import (
    designar_responsavel_pastoral, encerrar_responsabilidade_pastoral,
    igrejas_sob_responsabilidade_pastoral, obter_responsabilidade_pastoral_vigente,
    pessoa_e_responsavel_pastoral_da_igreja,
)


class ResponsabilidadePastoralTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.autor = User.objects.create_user(username='pastoral-owner')
        self.outro_autor = User.objects.create_user(username='pastoral-foreign-owner')
        self.ministerio = Ministerio.objects.create(
            nome_fantasia='Pastoral A', administrador_principal=self.autor, ativo=True,
        )
        self.outro_ministerio = Ministerio.objects.create(
            nome_fantasia='Pastoral B', administrador_principal=self.outro_autor, ativo=True,
        )
        self.igreja = Igreja.objects.create(nome_igreja='Igreja A', ministerio=self.ministerio)
        self.outra_igreja = Igreja.objects.create(nome_igreja='Igreja A2', ministerio=self.ministerio)
        self.estrangeira = Igreja.objects.create(nome_igreja='Igreja B', ministerio=self.outro_ministerio)
        tipo = TipoPessoa.objects.create(nome='Membro Pastoral')
        status = StatusPessoa.objects.create(nome='Ativo Pastoral')
        self.pessoa = Pessoa.objects.create(nome='Pastor sem login', igreja=self.igreja, tipo_pessoa=tipo, status_pessoa=status)
        self.sucessor = Pessoa.objects.create(nome='Sucessor', igreja=self.outra_igreja, tipo_pessoa=tipo, status_pessoa=status)
        self.pessoa_estrangeira = Pessoa.objects.create(nome='Pessoa B', igreja=self.estrangeira, tipo_pessoa=tipo, status_pessoa=status)

    def test_operador_inativo_nao_pode_designar(self):
        self.autor.is_active = False
        self.autor.save(update_fields=['is_active'])
        with self.assertRaises(ValidationError):
            self.designar()
        self.assertFalse(ResponsabilidadePastoral.objects.exists())

    def test_vigencia_depende_de_fim_nulo_sem_agendamento(self):
        registro = self.designar(data_inicio=date(2099, 1, 1))
        self.assertEqual(obter_responsabilidade_pastoral_vigente(igreja=self.igreja), registro)

    def test_consultas_falham_fechadas_apos_alteracao_externa_de_tenant(self):
        registro = self.designar()
        # Uma alteração externa não reescreve nem apaga a designação histórica.
        Pessoa.objects.filter(pk=self.pessoa.pk).update(igreja=self.estrangeira)
        self.assertIsNone(obter_responsabilidade_pastoral_vigente(igreja=self.igreja))
        self.assertFalse(pessoa_e_responsavel_pastoral_da_igreja(pessoa=self.pessoa, igreja=self.igreja))
        self.assertFalse(igrejas_sob_responsabilidade_pastoral(pessoa=self.pessoa).exists())
        self.assertTrue(ResponsabilidadePastoral.objects.filter(pk=registro.pk).exists())

    def designar(self, **kwargs):
        return designar_responsavel_pastoral(
            pessoa=kwargs.pop('pessoa', self.pessoa), igreja=kwargs.pop('igreja', self.igreja),
            usuario=kwargs.pop('usuario', self.autor),
            data_inicio=kwargs.pop('data_inicio', date(2026, 1, 1)), **kwargs,
        )

    def test_pessoa_sem_user_e_autoria(self):
        vinculo = self.designar(motivo='Designação explícita')
        self.assertIsNone(vinculo.pessoa.usuario_id)
        self.assertEqual(vinculo.criado_por, self.autor)
        self.assertEqual(vinculo.motivo, 'Designação explícita')
        self.assertIsNone(vinculo.data_fim)
        self.assertIsNotNone(vinculo.created_at.tzinfo)

    def test_pessoa_de_outra_igreja_do_mesmo_ministerio_e_valida(self):
        self.assertEqual(self.designar(pessoa=self.sucessor).pessoa, self.sucessor)

    def test_model_clean_e_save_rejeitam_tenant_incompativel(self):
        vinculo = ResponsabilidadePastoral(
            pessoa=self.pessoa_estrangeira, igreja=self.igreja, criado_por=self.autor,
        )
        with self.assertRaises(ValidationError):
            vinculo.full_clean()
        with self.assertRaises(ValidationError):
            vinculo.save()
        self.assertFalse(ResponsabilidadePastoral.objects.exists())

    def test_servico_rejeita_tenant_incompativel(self):
        with self.assertRaises(ValidationError):
            self.designar(pessoa=self.pessoa_estrangeira)

    def test_consultas_vigentes_e_historico(self):
        self.assertIsNone(obter_responsabilidade_pastoral_vigente(igreja=self.igreja))
        vinculo = self.designar()
        self.assertEqual(obter_responsabilidade_pastoral_vigente(igreja=self.igreja), vinculo)
        self.assertTrue(pessoa_e_responsavel_pastoral_da_igreja(pessoa=self.pessoa, igreja=self.igreja))
        self.assertFalse(pessoa_e_responsavel_pastoral_da_igreja(pessoa=self.sucessor, igreja=self.igreja))
        self.assertEqual(list(igrejas_sob_responsabilidade_pastoral(pessoa=self.pessoa)), [self.igreja])
        encerrar_responsabilidade_pastoral(responsabilidade=vinculo, usuario=self.autor)
        self.assertIsNone(obter_responsabilidade_pastoral_vigente(igreja=self.igreja))

    def test_designacao_duplicada_nao_e_get_or_create_silencioso(self):
        self.designar()
        for pessoa in (self.pessoa, self.sucessor):
            with self.subTest(pessoa=pessoa.pk), self.assertRaises(ValidationError):
                self.designar(pessoa=pessoa)
        self.assertEqual(ResponsabilidadePastoral.objects.count(), 1)

    def test_model_save_tambem_bloqueia_segundo_vigente(self):
        self.designar()
        with self.assertRaises(ValidationError):
            ResponsabilidadePastoral.objects.create(pessoa=self.sucessor, igreja=self.igreja, criado_por=self.autor)

    def test_duas_igrejas_podem_ter_responsaveis_distintos(self):
        self.designar()
        self.designar(pessoa=self.sucessor, igreja=self.outra_igreja)
        self.assertEqual(ResponsabilidadePastoral.objects.count(), 2)

    def test_encerrar_e_substituir_preserva_historico(self):
        anterior = self.designar(motivo='Primeira designação')
        encerrado = encerrar_responsabilidade_pastoral(
            responsabilidade=anterior, usuario=self.autor, data_fim=date(2026, 2, 1),
        )
        novo = self.designar(pessoa=self.sucessor, data_inicio=date(2026, 2, 2))
        anterior.refresh_from_db()
        self.assertEqual(anterior.pessoa, self.pessoa)
        self.assertEqual(anterior.motivo, 'Primeira designação')
        self.assertEqual(anterior.data_fim, date(2026, 2, 1))
        self.assertEqual(encerrado.encerrado_por, self.autor)
        self.assertNotEqual(novo.pk, anterior.pk)
        self.assertEqual(ResponsabilidadePastoral.objects.count(), 2)

    def test_encerramento_repetido_nao_reescreve_autoria_ou_data(self):
        vinculo = self.designar()
        encerrar_responsabilidade_pastoral(responsabilidade=vinculo, usuario=self.autor, data_fim=date(2026, 2, 1))
        with self.assertRaises(ValidationError):
            encerrar_responsabilidade_pastoral(responsabilidade=vinculo, usuario=self.autor)
        vinculo.refresh_from_db()
        self.assertEqual(vinculo.data_fim, date(2026, 2, 1))

    def test_fim_anterior_ao_inicio_nao_grava(self):
        vinculo = self.designar()
        with self.assertRaises(ValidationError):
            encerrar_responsabilidade_pastoral(
                responsabilidade=vinculo, usuario=self.autor, data_fim=date(2025, 12, 31),
            )
        vinculo.refresh_from_db()
        self.assertIsNone(vinculo.data_fim)
        self.assertIsNone(vinculo.encerrado_por_id)

    def test_model_valida_datas_e_autoria_do_encerramento(self):
        vinculo = ResponsabilidadePastoral(
            pessoa=self.pessoa, igreja=self.igreja, criado_por=self.autor,
            data_inicio=date(2026, 2, 1), data_fim=date(2026, 1, 1), encerrado_por=self.autor,
        )
        with self.assertRaises(ValidationError):
            vinculo.full_clean()
        vinculo.data_fim = date(2026, 3, 1)
        vinculo.encerrado_por = None
        with self.assertRaises(ValidationError):
            vinculo.full_clean()

    def test_identidade_da_designacao_nao_pode_ser_reescrita(self):
        vinculo = self.designar()
        vinculo.pessoa = self.sucessor
        with self.assertRaises(ValidationError):
            vinculo.save()
        vinculo.refresh_from_db()
        self.assertEqual(vinculo.pessoa, self.pessoa)

    def test_registro_encerrado_nao_pode_ser_reaberto(self):
        vinculo = encerrar_responsabilidade_pastoral(responsabilidade=self.designar(), usuario=self.autor)
        vinculo.data_fim = None
        vinculo.encerrado_por = None
        with self.assertRaises(ValidationError):
            vinculo.save()

    def test_exclusao_e_escritas_em_lote_sao_bloqueadas(self):
        vinculo = self.designar()
        for operacao in (
            lambda: vinculo.delete(),
            lambda: ResponsabilidadePastoral.objects.all().delete(),
            lambda: ResponsabilidadePastoral.objects.filter(pk=vinculo.pk).update(data_fim=date(2026, 2, 1)),
            lambda: ResponsabilidadePastoral.objects.bulk_update([vinculo], ['motivo']),
            lambda: ResponsabilidadePastoral.objects.bulk_create([]),
        ):
            with self.subTest(operacao=operacao), self.assertRaises(ValidationError):
                operacao()
        self.assertTrue(ResponsabilidadePastoral.objects.filter(pk=vinculo.pk).exists())

    def test_pessoa_igreja_e_autor_referenciados_sao_protegidos(self):
        self.designar()
        for objeto in (self.pessoa, self.igreja, self.autor):
            with self.subTest(objeto=type(objeto).__name__), self.assertRaises(ProtectedError):
                objeto.delete()

    def test_autor_de_outro_tenant_e_usuario_local_nao_podem_designar(self):
        local = get_user_model().objects.create_user(username='local-sem-governanca')
        PerfilUsuario.objects.create(user=local, ministerio=self.ministerio)
        local.groups.add(Group.objects.get_or_create(name=PASTOR_LOCAL)[0])
        for usuario in (self.outro_autor, local):
            with self.subTest(usuario=usuario.pk), self.assertRaises(ValidationError):
                self.designar(usuario=usuario)

    def test_administrador_do_mesmo_ministerio_pode_designar(self):
        admin = get_user_model().objects.create_user(username='admin-pastoral')
        PerfilUsuario.objects.create(user=admin, ministerio=self.ministerio)
        admin.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        self.assertEqual(self.designar(usuario=admin).criado_por, admin)

    def test_encerrar_nao_confia_em_identidade_alterada_na_instancia(self):
        vinculo = self.designar()
        vinculo.igreja = self.estrangeira
        with self.assertRaises(ValidationError):
            encerrar_responsabilidade_pastoral(responsabilidade=vinculo, usuario=self.outro_autor)
        vinculo.refresh_from_db()
        self.assertIsNone(vinculo.data_fim)

    def test_troca_de_user_nao_reescreve_pessoa_nem_concede_contexto(self):
        antes = self.designar()
        usuarios = [get_user_model().objects.create_user(username=f'pastoral-login-{n}') for n in range(2)]
        for user in usuarios:
            PerfilUsuario.objects.create(user=user, ministerio=self.ministerio)
        associar_pessoa_usuario_coerente(self.pessoa, usuarios[0], operador=operador_tecnico_pessoa_usuario_para_teste(using=(self.pessoa)._state.db))
        associar_pessoa_usuario_coerente(self.pessoa, usuarios[1], operador=operador_tecnico_pessoa_usuario_para_teste(using=(self.pessoa)._state.db))
        antes.refresh_from_db()
        self.assertEqual(antes.pessoa_id, self.pessoa.pk)
        self.assertEqual(antes.pessoa.usuario_id, usuarios[1].pk)
        for user in usuarios:
            self.assertFalse(user.groups.exists())
            self.assertEqual(resolver_contextos_atuacao(user), ())

    def test_texto_grupo_e_igreja_permitida_nao_criam_responsabilidade(self):
        self.igreja.pastor_local = 'Pastor sem login'
        self.igreja.pastor_regional = 'Regional'
        self.igreja.save(update_fields=['pastor_local', 'pastor_regional'])
        user = get_user_model().objects.create_user(username='pastor-legado')
        perfil = PerfilUsuario.objects.create(user=user, ministerio=self.ministerio)
        perfil.igrejas_permitidas.add(self.igreja)
        user.groups.add(Group.objects.get_or_create(name=PASTOR_LOCAL)[0])
        from contas.contexto_atuacao import resolver_contextos_pastorais_legados
        self.assertTrue(any(ctx.tipo == 'pastor-local' for ctx in resolver_contextos_pastorais_legados(user)))
        self.assertFalse(ResponsabilidadePastoral.objects.exists())
        self.designar()
        self.igreja.refresh_from_db()
        self.assertEqual(self.igreja.pastor_local, 'Pastor sem login')
        self.assertEqual(self.igreja.pastor_regional, 'Regional')
