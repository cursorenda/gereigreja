from pathlib import Path
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase, SimpleTestCase
from django.template import Context, Engine
from django.utils import timezone

from configuracao.models import AssinaturaMinisterio, Igreja, Ministerio, PerfilUsuario, Plano
from contas.constants import ADMIN_MINISTERIO
from contas.contexto_atuacao import resolver_contextos_atuacao
from secretaria.models import AcompanhamentoVisita, GrupoCasa, Membro, StatusPessoa, TipoPessoa, VisitaGrupoCasa
from secretaria.views.visitantes import _normalize_single_posted_id


class NormalizacaoIdsVisitacaoTests(SimpleTestCase):
    def test_id_decimal_ou_localizado(self):
        self.assertEqual(_normalize_single_posted_id("1125"), "1125")
        self.assertEqual(_normalize_single_posted_id("1.125"), "1125")
        self.assertEqual(_normalize_single_posted_id("12.345"), "12345")
        self.assertEqual(_normalize_single_posted_id(" 1.125 "), "1125")

    def test_id_malformado_rejeitado_sem_excecao(self):
        for value in ("1.12", "1,125", "1.125x", "-1", "1.2.5", "1 125", "", None):
            with self.subTest(value=value):
                self.assertEqual(_normalize_single_posted_id(value), "")

    def test_template_nao_localiza_ids_dos_selects(self):
        path = Path(settings.BASE_DIR) / "secretaria/templates/secretaria/central_visitacao.html"
        source = path.read_text(encoding="utf-8")
        engine = Engine(builtins=["django.templatetags.l10n"])
        for variable in ("p", "g"):
            expression = '{{ ' + variable + '.pk|unlocalize }}'
            with self.subTest(variable=variable):
                self.assertIn('<option value="' + expression + '"', source)
                rendered = engine.from_string(expression).render(Context({variable: {"pk": 1125}}, autoescape=True))
                self.assertEqual(rendered, "1125")


class CentralVisitacaoViewTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.group_admin, _ = Group.objects.get_or_create(name=ADMIN_MINISTERIO)
        self.admin = User.objects.create_user('adminp_vt', password='Test12345!')
        self.ministerio = Ministerio.objects.create(nome_fantasia='Min VT', administrador_principal=self.admin, ativo=True)
        self.igreja = Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Igreja Sede VT', tipo_igreja='sede')
        self.outra_igreja = Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Outra VT', tipo_igreja='independente')
        self.user = User.objects.create_user('gestor_vt', password='Test12345!')
        self.user.groups.add(self.group_admin)
        self.perfil = PerfilUsuario.objects.create(user=self.user, ministerio=self.ministerio)
        if hasattr(self.perfil, 'igreja_ativa_id'):
            self.perfil.igreja_ativa = self.igreja
            self.perfil.save(update_fields=['igreja_ativa'])
        if hasattr(self.perfil, 'igrejas_permitidas'):
            self.perfil.igrejas_permitidas.add(self.igreja, self.outra_igreja)
        self.plano = Plano.objects.create(
            codigo_plano='pioneiro_vt', nome='Pioneiro VT', preco_mensal=0, ativo=True, is_visible=True,
            permite_modulo_secretaria=True, permite_modulo_agenda=True, permite_modulo_eventos=True,
            permite_modulo_escola_biblica=True, permite_modulo_financeiro=True,
            permite_modulo_comunicacao=False, permite_suporte_tickets=True, suporte_prioritario=False,
            limite_membros=100, limite_igrejas=5,
        )
        AssinaturaMinisterio.objects.create(ministerio=self.ministerio, plano=self.plano, status='ativa', data_inicio=timezone.now() - timedelta(days=10))
        self.tipo_membro, _ = TipoPessoa.objects.get_or_create(nome='Membro')
        self.status_ativo, _ = StatusPessoa.objects.get_or_create(nome='Ativo')
        self.pessoa = Membro.objects.create(nome='Pessoa 1125', igreja=self.igreja, tipo_pessoa=self.tipo_membro, status_pessoa=self.status_ativo)
        self.grupo = GrupoCasa.objects.create(nome='Casa 1', igreja=self.igreja)
        self.morador = Membro.objects.create(nome='Morador', igreja=self.igreja, tipo_pessoa=self.tipo_membro, status_pessoa=self.status_ativo, grupo_casa=self.grupo)

    def _login_contexto(self, igreja=None):
        igreja = igreja or self.igreja
        self.client.force_login(self.user)
        try:
            ctxs = resolver_contextos_atuacao(self.user)
            chosen = next((x for x in ctxs if getattr(x, 'igreja_id', None) == igreja.id), None) or (ctxs[0] if ctxs else None)
        except Exception:
            chosen = None
        session = self.client.session
        if chosen is not None and getattr(chosen, 'chave', None):
            session['contexto_atuacao'] = chosen.chave
        session['igreja_ativa_id'] = igreja.id
        session['ministerio_ativo_id'] = self.ministerio.id
        session.save()

    def _post_particular(self, membro_id, **extra):
        data = {
            'tipo_visita': 'particular',
            'membro_id': str(membro_id),
            'particular-data': '2026-12-10T10:00',
            'particular-tipo_contato': 'visita',
            'particular-resultado': 'Contato realizado',
            'particular-observacao': 'ok',
        }
        data.update(extra)
        return self.client.post('/secretaria/visitacao/', data)

    def _post_familiar(self, grupo_id, membros_ids, marcar_todos=False):
        data = {
            'tipo_visita': 'familiar',
            'grupo_casa_id': str(grupo_id),
            'acao_visita': 'salvar',
            'familiar-data': '2026-12-10T10:00',
            'familiar-tipo': 'visita',
            'familiar-resultado': 'Contato realizado',
            'familiar-observacao': 'ok',
            'membros_visitados': [str(mid) for mid in membros_ids],
        }
        if marcar_todos:
            data['familiar-marcar_todos'] = 'on'
        return self.client.post('/secretaria/visitacao/', data)

    def test_get_carrega_pagina(self):
        self._login_contexto()
        r = self.client.get('/secretaria/visitacao/')
        self.assertEqual(r.status_code, 200)

    def test_particular_aceita_id_decimal_real(self):
        self._login_contexto()
        r = self._post_particular(self.pessoa.pk)
        self.assertIn(r.status_code, (200, 302))
        self.assertNotEqual(r.status_code, 500)
        self.assertTrue(AcompanhamentoVisita.objects.filter(membro=self.pessoa, resultado='Contato realizado').exists())

    def test_particular_id_localizado_1125_nao_gera_500(self):
        self._login_contexto()
        before = AcompanhamentoVisita.objects.count()
        r = self._post_particular('1.125')
        self.assertNotEqual(r.status_code, 500)
        self.assertEqual(AcompanhamentoVisita.objects.count(), before)

    def test_particular_id_localizado_do_pk_real_funciona(self):
        self._login_contexto()
        formatted = f"{self.pessoa.pk:,}".replace(',', '.')
        r = self._post_particular(formatted)
        self.assertNotEqual(r.status_code, 500)
        self.assertTrue(AcompanhamentoVisita.objects.filter(membro=self.pessoa).exists())

    def test_particular_id_inexistente_sem_500(self):
        self._login_contexto()
        before = AcompanhamentoVisita.objects.count()
        r = self._post_particular('999999')
        self.assertNotEqual(r.status_code, 500)
        self.assertEqual(AcompanhamentoVisita.objects.count(), before)

    def test_particular_id_invalido_adulterado_sem_500(self):
        self._login_contexto()
        before = AcompanhamentoVisita.objects.count()
        for bad in ['1.12abc', '1,125', '1.2.5', '-1', 'abc', '1 125']:
            r = self._post_particular(bad)
            self.assertNotEqual(r.status_code, 500, bad)
        self.assertEqual(AcompanhamentoVisita.objects.count(), before)

    def test_particular_pessoa_de_outra_igreja_nao_registra(self):
        self._login_contexto(self.igreja)
        pessoa_outra = Membro.objects.create(nome='Outra VT', igreja=self.outra_igreja, tipo_pessoa=self.tipo_membro, status_pessoa=self.status_ativo)
        before = AcompanhamentoVisita.objects.count()
        r = self._post_particular(pessoa_outra.pk)
        self.assertNotEqual(r.status_code, 500)
        self.assertFalse(AcompanhamentoVisita.objects.filter(membro=pessoa_outra).exists())
        self.assertEqual(AcompanhamentoVisita.objects.count(), before)

    def test_familiar_com_grupo_localizado_e_moradores_selecionados(self):
        self._login_contexto()
        formatted_group = f"{self.grupo.pk:,}".replace(',', '.')
        formatted_morador = f"{self.morador.pk:,}".replace(',', '.')
        r = self._post_familiar(formatted_group, [formatted_morador], marcar_todos=False)
        self.assertNotEqual(r.status_code, 500)
        self.assertTrue(VisitaGrupoCasa.objects.filter(grupo_casa=self.grupo).exists())

    def test_familiar_grupo_inexistente_sem_500(self):
        self._login_contexto()
        before = VisitaGrupoCasa.objects.count()
        r = self._post_familiar('999999', [], marcar_todos=True)
        self.assertNotEqual(r.status_code, 500)
        self.assertEqual(VisitaGrupoCasa.objects.count(), before)

    def test_familiar_grupo_invalido_sem_500(self):
        self._login_contexto()
        before = VisitaGrupoCasa.objects.count()
        r = self._post_familiar('1.12abc', [], marcar_todos=True)
        self.assertNotEqual(r.status_code, 500)
        self.assertEqual(VisitaGrupoCasa.objects.count(), before)

    def test_isolamento_entre_ministerios(self):
        User = get_user_model()
        admin2 = User.objects.create_user('admin2_vt', password='Test12345!')
        min2 = Ministerio.objects.create(nome_fantasia='Min2 VT', administrador_principal=admin2, ativo=True)
        igreja2 = Igreja.objects.create(ministerio=min2, nome_igreja='Igreja2 VT', tipo_igreja='independente')
        pessoa2 = Membro.objects.create(nome='Pessoa outro min VT', igreja=igreja2, tipo_pessoa=self.tipo_membro, status_pessoa=self.status_ativo)
        self._login_contexto(self.igreja)
        before = AcompanhamentoVisita.objects.count()
        r = self._post_particular(pessoa2.pk)
        self.assertNotEqual(r.status_code, 500)
        self.assertFalse(AcompanhamentoVisita.objects.filter(membro=pessoa2).exists())
        self.assertEqual(AcompanhamentoVisita.objects.count(), before)
