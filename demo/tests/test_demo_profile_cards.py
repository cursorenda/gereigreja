import re
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import SESSION_KEY, get_user_model
from django.contrib.auth.models import Group
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse

from contas.constants import ADMIN_MINISTERIO, MEMBRO_COMUM, PASTOR_LOCAL
from contas.contexto_atuacao import obter_contexto_atuacao
from contas.contexto_atuacao_sessao import CONTEXTO_ATUACAO_SESSION_KEY
from configuracao.models import Igreja, Ministerio, PerfilUsuario
from demo.views import DEMO_PROFILE_OPTIONS, _demo_profile_groups, _resolve_demo_username


EXPECTED_GROUPS = {
    'Gestão Ministerial': {
        'Administrador': 'demo_admin',
        'Secretaria Ministerial': 'demo_lideranca_secretaria',
        'Financeiro Ministerial': 'demo_lideranca_financeira',
        'Pastor Regional': 'demo_pastor_regional',
    },
    'Gestão Local': {
        'Pastor Local': 'demo_pastor_local',
        'Secretário Local': 'demo_secretario_local',
        'Tesoureiro': 'demo_tesoureiro',
    },
    'Escola Bíblica': {
        'Superintendente EBD': 'demo_superintendente_ebd',
        'Professor EBD': 'demo_professor_ebd',
    },
    'Equipes e Ministérios': {
        'Equipe de Recepção': 'demo_recepcao',
        'Equipe de Eventos': 'demo_eventos',
        'Equipe de Mídia': 'demo_midia',
    },
    'Experiência do Membro': {'Membro': 'demo_membro'},
}


class DemoProfileOptionsTests(SimpleTestCase):
    def test_groups_preserve_every_profile_once(self):
        self.assertEqual(len(DEMO_PROFILE_OPTIONS), 13)
        self.assertEqual(len({item['username'] for item in DEMO_PROFILE_OPTIONS}), 13)
        groups = list(_demo_profile_groups())
        self.assertEqual([name for name, _ in groups], list(EXPECTED_GROUPS))
        for name, profiles in groups:
            with self.subTest(group=name):
                self.assertEqual(
                    [(profile['nome'], profile['username']) for profile in profiles],
                    list(EXPECTED_GROUPS[name].items()),
                )

    def test_resolver_accepts_existing_names_usernames_and_aliases(self):
        for group in EXPECTED_GROUPS.values():
            for name, username in group.items():
                with self.subTest(profile=name):
                    self.assertEqual(_resolve_demo_username(f' {name.upper()} '), username)
                    self.assertEqual(_resolve_demo_username(username), username)
        self.assertEqual(_resolve_demo_username('recepção'), 'demo_recepcao')
        self.assertEqual(_resolve_demo_username('tesouraria ministerial'), 'demo_lideranca_financeira')
        self.assertIsNone(_resolve_demo_username('perfil inexistente'))


class DemoProfileCardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user_model = get_user_model()
        cls.admin = user_model.objects.create_user(username='demo_admin', password='demo123')
        cls.member = user_model.objects.create_user(username='demo_membro', password='demo123')
        cls.pastor = user_model.objects.create_user(username='demo_pastor_local', password='demo123')
        cls.admin.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
        cls.member.groups.add(Group.objects.get_or_create(name=MEMBRO_COMUM)[0])
        cls.pastor.groups.add(Group.objects.get_or_create(name=PASTOR_LOCAL)[0])
        cls.ministerio = Ministerio.objects.create(
            nome_fantasia='Ministério Demo',
            administrador_principal=cls.admin,
            ativo=True,
        )
        cls.igreja = Igreja.objects.create(
            ministerio=cls.ministerio,
            nome_igreja='Igreja Demo',
        )
        PerfilUsuario.objects.create(user=cls.member, ministerio=cls.ministerio)
        perfil_pastor = PerfilUsuario.objects.create(user=cls.pastor, ministerio=cls.ministerio)
        perfil_pastor.igrejas_permitidas.add(cls.igreja)

    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        provision = self.enterContext(patch('demo.views.call_command'))
        self.addCleanup(provision.assert_not_called)

    def get_card_token(self, url):
        response = self.client.get(url)
        self.assertTemplateUsed(response, 'demo/_perfil_selector_cards.html')
        self.assertContains(response, '<form method="post" class="demo-contexto-form">', count=13)
        self.assertContains(response, '<button type="submit" class="demo-contexto-card">', count=13)
        self.assertNotContains(response, '<select name="perfil"')
        self.assertNotContains(response, 'modalTrocarPerfil')
        content = response.content.decode()
        self.assertEqual(
            re.findall(r'<input type="hidden" name="perfil" value="([^"]+)">', content),
            [name.lower() for group in EXPECTED_GROUPS.values() for name in group],
        )
        tokens = re.findall(r'name="csrfmiddlewaretoken" value="([^"]+)"', content)
        self.assertGreaterEqual(len(tokens), 13)
        self.assertIn(settings.CSRF_COOKIE_NAME, response.cookies)
        return tokens[-1]

    def test_demo_login_requires_csrf_and_authenticates_with_token(self):
        url = reverse('demo:demo_login')
        token = self.get_card_token(url)
        profile = {'perfil': 'administrador'}
        self.assertEqual(self.client.post(url, profile).status_code, 403)
        self.assertNotIn(SESSION_KEY, self.client.session)
        response = self.client.post(url, {**profile, 'csrfmiddlewaretoken': token})
        self.assertRedirects(response, reverse('configuracao:centro_ministerial'), fetch_redirect_response=False)
        self.assertEqual(self.client.session[SESSION_KEY], str(self.admin.pk))

    def test_demo_switch_requires_csrf_and_changes_user_with_token(self):
        self.client.force_login(self.admin)
        url = reverse('demo:demo_trocar_perfil')
        token = self.get_card_token(url)
        profile = {'perfil': 'membro'}
        self.assertEqual(self.client.post(url, profile).status_code, 403)
        self.assertEqual(self.client.session[SESSION_KEY], str(self.admin.pk))
        response = self.client.post(url, {**profile, 'csrfmiddlewaretoken': token})
        self.assertRedirects(response, reverse('secretaria:portal_membro'), fetch_redirect_response=False)
        self.assertEqual(self.client.session[SESSION_KEY], str(self.member.pk))

    def test_switch_pastor_to_member_replaces_user_and_activates_its_context(self):
        self.client.force_login(self.pastor)
        session = self.client.session
        session[CONTEXTO_ATUACAO_SESSION_KEY] = f'pastor-local:igreja:{self.igreja.pk}'
        session['igreja_ativa_id'] = self.igreja.pk
        session.save()

        url = reverse('demo:demo_trocar_perfil')
        token = self.get_card_token(url)
        response = self.client.post(
            url,
            {'perfil': 'membro', 'csrfmiddlewaretoken': token},
        )

        self.assertRedirects(response, reverse('secretaria:portal_membro'), fetch_redirect_response=False)
        session = self.client.session
        self.assertEqual(session[SESSION_KEY], str(self.member.pk))
        contexto_membro = f'membro:ministerio:{self.ministerio.pk}'
        self.assertEqual(session[CONTEXTO_ATUACAO_SESSION_KEY], contexto_membro)
        self.assertIsNotNone(obter_contexto_atuacao(self.member, contexto_membro))

    def test_switch_member_to_other_demo_profile_clears_member_context(self):
        self.client.force_login(self.member)
        session = self.client.session
        session[CONTEXTO_ATUACAO_SESSION_KEY] = f'membro:ministerio:{self.ministerio.pk}'
        session.save()

        url = reverse('demo:demo_trocar_perfil')
        token = self.get_card_token(url)
        response = self.client.post(
            url,
            {'perfil': 'pastor local', 'csrfmiddlewaretoken': token},
        )

        session = self.client.session
        self.assertEqual(session[SESSION_KEY], str(self.pastor.pk))
        self.assertNotIn(CONTEXTO_ATUACAO_SESSION_KEY, session)
