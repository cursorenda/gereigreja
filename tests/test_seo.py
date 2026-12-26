from django.test import TestCase, Client
from django.urls import reverse
import json
from html.parser import HTMLParser
import re
from core.sitemaps import StaticViewSitemap


class SitemapSEOTest(TestCase):
    """Valida que o cadastro não está incluído no sitemap público."""

    def test_cadastro_nao_esta_no_sitemap(self):
        sitemap = StaticViewSitemap()
        items = sitemap.items()
        self.assertNotIn('contas:registrar', items)

    def test_paginas_publicas_estao_no_sitemap(self):
        sitemap = StaticViewSitemap()
        items = sitemap.items()
        self.assertIn('landing_page', items)
        self.assertIn('funcionalidades_page', items)
        self.assertIn('planos_page', items)
        self.assertIn('faq_page', items)
        self.assertIn('contato_page', items)
        self.assertIn('politica_privacidade', items)
        self.assertIn('termos_condicoes', items)


class SobrePublicoSEOTest(TestCase):
    def test_sobre_apresenta_historia_fundador_e_canonical(self):
        resposta = self.client.get(reverse('sobre_page'))
        self.assertContains(resposta, '<h1 class="display-5 text-white">Sobre o Gereigreja</h1>', html=True)
        self.assertContains(resposta, '17 de janeiro de 2018')
        self.assertContains(resposta, 'início de 2023')
        self.assertContains(resposta, 'quatro igrejas')
        self.assertContains(resposta, 'fundador-julio-barbosa')
        self.assertContains(resposta, 'rel="canonical" href="https://gereigreja.site/sobre/"')
        meta = _MetadadosHTML(resposta.content.decode()).meta
        self.assertEqual(meta['og:url'], ['https://gereigreja.site/sobre/'])
        self.assertEqual(meta['twitter:title'], meta['og:title'])
        self.assertEqual(meta['twitter:description'], meta['og:description'])
        self.assertIn(reverse('demo:demo_login'), _MetadadosHTML(resposta.content.decode()).links)

    def test_sobre_descobrivel_nas_paginas_publicas(self):
        self.assertIn('sobre_page', StaticViewSitemap().items())
        for rota in ('landing_page', 'planos_page', 'funcionalidades_page',
                     'faq_page', 'blog:lista', 'politica_privacidade', 'termos_condicoes'):
            with self.subTest(rota=rota):
                resposta = self.client.get(reverse(rota))
                self.assertEqual(resposta.status_code, 200)
                self.assertIn(reverse('sobre_page'), _MetadadosHTML(resposta.content.decode()).links)


class RobotsTxtSEOTest(TestCase):
    """Valida que o robots.txt permite rastreamento de login e cadastro para leitura do noindex."""

    def test_robots_txt_permite_rastreamento_login(self):
        client = Client()
        response = client.get(reverse('robots_txt'))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode('utf-8')
        self.assertIn('Allow: /accounts/login/', content)
        self.assertIn('Allow: /contas/login/', content)

    def test_robots_txt_permite_rastreamento_cadastro(self):
        client = Client()
        response = client.get(reverse('robots_txt'))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode('utf-8')
        self.assertIn('Allow: /contas/registrar/', content)

    def test_robots_txt_bloqueia_rotas_privadas(self):
        client = Client()
        response = client.get(reverse('robots_txt'))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode('utf-8')
        self.assertIn('Disallow: /admin/', content)
        self.assertIn('Disallow: /secretaria/', content)
        self.assertIn('Disallow: /contas/', content)


class NoIndexSEOTest(TestCase):
    """Valida meta robots noindex nas páginas de login e cadastro."""

    def setUp(self):
        self.client = Client()

    def test_login_tem_noindex(self):
        response = self.client.get(reverse('login'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'noindex, follow')

    def test_cadastro_tem_noindex(self):
        response = self.client.get(reverse('contas:registrar'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'noindex, follow')


class VideoApresentacaoSEOTest(TestCase):
    def test_video_tem_acao_explicita_e_link_alternativo_sem_iframe_inicial(self):
        resposta = self.client.get(reverse('landing_page'))
        self.assertContains(resposta, 'Conheça o Gereigreja na prática')
        self.assertContains(resposta, 'id="video-apresentacao-carregar"')
        self.assertContains(resposta, 'https://youtu.be/e-9pcBFOaOM')
        self.assertContains(resposta, 'video_apresentacao')
        self.assertNotContains(resposta, '<iframe')
        self.assertNotContains(resposta, 'youtube-nocookie.com/embed/')
        self.assertNotContains(resposta, 'autoplay=1')


class H1SEOTest(TestCase):
    """Valida presença de H1 nas páginas de login e cadastro."""

    def setUp(self):
        self.client = Client()

    def test_login_tem_h1(self):
        response = self.client.get(reverse('login'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<h1')
        self.assertRegex(response.content.decode('utf-8'), r'<h1(?:\s[^>]*)?>\s*Entre no GereIgreja\s*</h1>')

    def test_cadastro_tem_h1(self):
        response = self.client.get(reverse('contas:registrar'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<h1')
        self.assertRegex(response.content.decode('utf-8'), r'<h1(?:\s[^>]*)?>\s*Um novo começo para sua gestão\s*</h1>')


class CanonicalSEOTest(TestCase):
    """Valida canonical nas páginas comerciais indexáveis."""

    def setUp(self):
        self.client = Client()

    def test_landing_tem_canonical(self):
        response = self.client.get(reverse('landing_page'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'rel="canonical"')
        self.assertContains(response, 'https://gereigreja.site/')

    def test_funcionalidades_tem_canonical(self):
        response = self.client.get(reverse('funcionalidades_page'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'rel="canonical"')
        self.assertContains(response, 'https://gereigreja.site/funcionalidades/')

    def test_planos_tem_canonical(self):
        response = self.client.get(reverse('planos_page'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'rel="canonical"')
        self.assertContains(response, 'https://gereigreja.site/planos/')

    def test_faq_tem_canonical(self):
        response = self.client.get(reverse('faq_page'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'rel="canonical"')
        self.assertContains(response, 'https://gereigreja.site/faq/')


class ParametroOrigemSEOTest(TestCase):
    """Valida preservação dos parâmetros de origem nos links de cadastro."""

    def setUp(self):
        self.client = Client()

    def test_link_cadastro_preserva_origem_landing_menu(self):
        response = self.client.get(reverse('landing_page'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'origem=landing_menu')

    def test_link_cadastro_preserva_origem_funcionalidades(self):
        response = self.client.get(reverse('funcionalidades_page'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'origem=funcionalidades_topo')
        self.assertContains(response, 'origem=funcionalidades_hero')

    def test_link_cadastro_preserva_origem_planos(self):
        response = self.client.get(reverse('planos_page'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'origem=planos_topo')

    def test_link_cadastro_preserva_origem_faq(self):
        response = self.client.get(reverse('faq_page'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'origem=faq_topo')
        self.assertContains(response, 'origem=faq_final')

    def test_link_cadastro_preserva_origem_landing_final(self):
        response = self.client.get(reverse('landing_page'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'origem=landing_final_cta')


class MetaDescricaoTest(TestCase):
    """Valida meta descriptions distintas e não vazias."""

    def setUp(self):
        self.client = Client()

    def test_planos_tem_descricao_nao_vazia(self):
        """Página de planos deve ter meta description não vazia."""
        response = self.client.get(reverse('planos_page'))
        self.assertEqual(response.status_code, 200)
        desc_match = re.search(r'<meta name="description" content="([^"]*)"', response.content.decode())
        self.assertIsNotNone(desc_match, 'Deverá haver meta description')
        self.assertGreater(len(desc_match.group(1).strip()), 0, 'Description não pode estar vazia')

    def test_funcionalidades_tem_descricao_nao_vazia(self):
        """Página de funcionalidades deve ter meta description não vazia."""
        response = self.client.get(reverse('funcionalidades_page'))
        self.assertEqual(response.status_code, 200)
        desc_match = re.search(r'<meta name="description" content="([^"]*)"', response.content.decode())
        self.assertIsNotNone(desc_match, 'Deverá haver meta description')
        self.assertGreater(len(desc_match.group(1).strip()), 0, 'Description não pode estar vazia')

    def test_planos_tem_descricao_distinta(self):
        """Description dos planos deve ser diferente da funcionalidades."""
        response_planos = self.client.get(reverse('planos_page'))
        response_func = self.client.get(reverse('funcionalidades_page'))
        desc_planos = re.search(r'<meta name="description" content="([^"]*)"', response_planos.content.decode()).group(1)
        desc_func = re.search(r'<meta name="description" content="([^"]*)"', response_func.content.decode()).group(1)
        self.assertNotEqual(desc_planos, desc_func, 'Descriptions devem ser distintas')


class TextosComerciaisTest(TestCase):
    """Valida presença de textos comerciais nas páginas."""

    def setUp(self):
        self.client = Client()

    def test_planos_tem_texto_organizacao(self):
        """Página de planos deve conter texto 'Mais organização'."""
        response = self.client.get(reverse('planos_page'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Mais organização para sua igreja')

    def test_funcionalidades_tem_texto_gestao_membros(self):
        """Página de funcionalidades deve conter 'gestão de membros'."""
        response = self.client.get(reverse('funcionalidades_page'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'gestão de membros')

    def test_funcionalidades_tem_texto_escola_biblica(self):
        """Página de funcionalidades deve conter 'Escola Bíblica Dominical'."""
        response = self.client.get(reverse('funcionalidades_page'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Escola Bíblica Dominical')

    def test_funcionalidades_tem_texto_controle_financeiro(self):
        """Página de funcionalidades deve conter 'controle financeiro'."""
        response = self.client.get(reverse('funcionalidades_page'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'controle financeiro')


class PaginaUnicaH1Test(TestCase):
    """Valida H1 único em cada página pública."""

    def setUp(self):
        self.client = Client()

    def test_planos_tem_h1_unico(self):
        """Página de planos deve ter exatamente um H1."""
        response = self.client.get(reverse('planos_page'))
        self.assertEqual(response.status_code, 200)
        h1_count = len(re.findall(r'<h1[^>]*>', response.content.decode()))
        self.assertEqual(h1_count, 1, 'Deverá haver exatamente 1 H1 na página de planos')

    def test_funcionalidades_tem_h1_unico(self):
        """Página de funcionalidades deve ter exatamente um H1."""
        response = self.client.get(reverse('funcionalidades_page'))
        self.assertEqual(response.status_code, 200)
        h1_count = len(re.findall(r'<h1[^>]*>', response.content.decode()))
        self.assertEqual(h1_count, 1, 'Deverá haver exatamente 1 H1 na página de funcionalidades')

    def test_login_tem_h1_unico(self):
        """Página de login deve ter exatamente um H1."""
        response = self.client.get(reverse('login'))
        self.assertEqual(response.status_code, 200)
        h1_count = len(re.findall(r'<h1[^>]*>', response.content.decode()))
        self.assertEqual(h1_count, 1, 'Deverá haver exatamente 1 H1 na página de login')

    def test_cadastro_tem_h1_unico(self):
        """Página de cadastro deve ter exatamente um H1."""
        response = self.client.get(reverse('contas:registrar'))
        self.assertEqual(response.status_code, 200)
        h1_count = len(re.findall(r'<h1[^>]*>', response.content.decode()))
        self.assertEqual(h1_count, 1, 'Deverá haver exatamente 1 H1 na página de cadastro')


class PlanoRenderizacaoSEOTest(TestCase):
    """Valida renderização de cartões de planos quando existem planos cadastrados."""

    def setUp(self):
        self.client = Client()
        from configuracao.models import Plano
        self.plano_gratuito = Plano.objects.create(
            nome='gratuito',
            preco_mensal=0,
            limite_membros=0,
            limite_igrejas=0,
            ativo=True,
        )
        self.plano_pago = Plano.objects.create(
            nome='ministerio',
            preco_mensal=99,
            limite_membros=100,
            limite_igrejas=1,
            ativo=True,
        )

    def test_planos_renderiza_cartoes_com_planos_cadastrados(self):
        """Página de planos deve renderizar cartões quando existem planos ativos."""
        response = self.client.get(reverse('planos_page'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Planos para cada fase')
        self.assertContains(response, 'Grátis')
        self.assertContains(response, 'R$ 99')


class RobotsTxtPrecedenciaSEOTest(TestCase):
    """Valida precedência real das regras Allow e Disallow no robots.txt."""

    def test_allow_registrar_aparece_antes_disallow_contas(self):
        """A regra Allow específica para /contas/registrar/ deve preceder a Disallow genérica."""
        client = Client()
        response = client.get(reverse('robots_txt'))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode('utf-8')
        linhas = [l.strip() for l in content.splitlines() if l.strip()]
        idx_allow_registrar = next(i for i, l in enumerate(linhas) if l == 'Allow: /contas/registrar/')
        idx_disallow_contas = next(i for i, l in enumerate(linhas) if l == 'Disallow: /contas/')
        self.assertLess(idx_allow_registrar, idx_disallow_contas)

    def test_allow_login_aparece_antes_disallow_contas(self):
        """A regra Allow específica para /contas/login/ deve preceder a Disallow genérica."""
        client = Client()
        response = client.get(reverse('robots_txt'))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode('utf-8')
        linhas = [l.strip() for l in content.splitlines() if l.strip()]
        idx_allow_login = next(i for i, l in enumerate(linhas) if l == 'Allow: /contas/login/')
        idx_disallow_contas = next(i for i, l in enumerate(linhas) if l == 'Disallow: /contas/')
        self.assertLess(idx_allow_login, idx_disallow_contas)


class _MetadadosHTML(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.meta = {}
        self.links = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'meta' and ('name' in attrs or 'property' in attrs):
            chave = attrs.get('name') or attrs.get('property')
            self.meta.setdefault(chave, []).append(attrs.get('content'))
        if tag == 'a':
            self.links.append(attrs.get('href'))


class MetadadosPublicosSEOTest(TestCase):
    def test_compartilhamento_tem_url_e_texto_da_pagina(self):
        titulos = []
        for rota in ('landing_page', 'planos_page', 'funcionalidades_page', 'faq_page', 'blog:lista', 'contato_page'):
            with self.subTest(rota=rota):
                caminho = reverse(rota)
                resposta = self.client.get(caminho)
                self.assertEqual(resposta.status_code, 200)
                meta = _MetadadosHTML(resposta.content.decode()).meta
                url = f'https://gereigreja.site{caminho}'
                self.assertEqual(meta['og:url'], [url])
                self.assertEqual(meta['twitter:url'], [url])
                self.assertEqual(meta['twitter:title'], meta['og:title'])
                self.assertEqual(meta['twitter:description'], meta['og:description'])
                self.assertTrue(meta['twitter:title'][0])
                self.assertTrue(meta['twitter:description'][0])
                self.assertTrue(meta['twitter:image'][0])
                titulos.append(meta['twitter:title'][0])
        self.assertEqual(len(set(titulos)), len(titulos))

    def test_home_preserva_software_application_e_adiciona_website(self):
        resposta = self.client.get(reverse('landing_page'))
        self.assertEqual(resposta.status_code, 200)
        scripts = re.findall(r'<script type="application/ld\+json">(.*?)</script>', resposta.content.decode(), re.DOTALL)
        schemas = [json.loads(script) for script in scripts]
        websites = [schema for schema in schemas if schema.get('@type') == 'WebSite']
        self.assertEqual(len(websites), 1)
        self.assertEqual(websites[0]['name'], 'Gereigreja')
        self.assertEqual(websites[0]['url'], 'https://gereigreja.site/')
        self.assertTrue(any(schema.get('@type') == 'SoftwareApplication' for schema in schemas))

    def test_login_acessivel_pelos_menus_publicos(self):
        for rota in ('planos_page', 'funcionalidades_page', 'faq_page', 'blog:lista'):
            with self.subTest(rota=rota):
                resposta = self.client.get(reverse(rota))
                self.assertEqual(resposta.status_code, 200)
                parser = _MetadadosHTML(resposta.content.decode())
                self.assertIn(reverse('login'), parser.links)

    def test_demo_entrada_noindex_sem_incluir_no_sitemap(self):
        resposta = self.client.get(reverse('demo:demo_login'))
        self.assertEqual(resposta.status_code, 200)
        meta = _MetadadosHTML(resposta.content.decode()).meta
        self.assertEqual(meta['robots'], ['noindex, follow'])
        self.assertNotIn('demo:demo_login', StaticViewSitemap().items())

    def test_robots_permite_apenas_entrada_demo_e_preserva_bloqueios(self):
        resposta = self.client.get(reverse('robots_txt'))
        self.assertEqual(resposta.status_code, 200)
        linhas = resposta.content.decode().splitlines()
        regras_demo = {linha for linha in linhas if linha.startswith('Allow: /demo/')}
        self.assertEqual(regras_demo, {'Allow: /demo/login/$', 'Allow: /demo/login/?'})
        for rota in ('/demo/', '/admin/', '/configuracao/', '/secretaria/', '/backup/'):
            self.assertIn(f'Disallow: {rota}', linhas)


class ContatoPublicoTest(TestCase):
    def test_canais_oficiais_e_canonical(self):
        resposta = self.client.get(reverse('contato_page'))
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, 'href="mailto:gereigreja@gmail.com"')
        self.assertContains(resposta, 'rel="canonical" href="https://gereigreja.site/contato/"')
        self.assertContains(resposta, 'quando disponíveis no seu plano')
        self.assertNotContains(resposta, 'suporte@gereigreja.site')
        parser = _MetadadosHTML(resposta.content.decode())
        self.assertIn(reverse('suporte:lista_tickets'), parser.links)
        self.assertIn(reverse('login'), parser.links)
        self.assertNotContains(resposta, 'wa.me/')

    def test_titulo_contrastante_e_link_sobre_no_menu(self):
        resposta = self.client.get(reverse('contato_page'))
        self.assertContains(resposta, '<h1 class="display-5 text-white">Fale com o Gereigreja</h1>', html=True)
        self.assertContains(
            resposta,
            f'<a class="nav-link" href="{reverse("sobre_page")}">Sobre nós</a>',
            html=True,
        )

    def test_contato_acessivel_pelas_paginas_publicas(self):
        for rota in ('landing_page', 'planos_page', 'funcionalidades_page',
                     'faq_page', 'blog:lista', 'politica_privacidade', 'termos_condicoes'):
            with self.subTest(rota=rota):
                resposta = self.client.get(reverse(rota))
                self.assertEqual(resposta.status_code, 200)
                parser = _MetadadosHTML(resposta.content.decode())
                self.assertIn(reverse('contato_page'), parser.links)

    def test_tickets_continuam_protegidos_para_visitante(self):
        resposta = self.client.get(reverse('suporte:lista_tickets'))
        self.assertEqual(resposta.status_code, 302)
        self.assertIn('next=', resposta.url)

    def test_comunicacao_nao_promete_canais_indisponiveis(self):
        for rota in ('landing_page', 'faq_page'):
            with self.subTest(rota=rota):
                resposta = self.client.get(reverse(rota))
                self.assertContains(resposta, 'gereigreja@gmail.com')
                self.assertNotContains(resposta, 'chat e telefone')
                self.assertNotContains(resposta, 'Planos pagos contam com canais prioritários')
        resposta = self.client.get(reverse('politica_privacidade'))
        self.assertContains(resposta, 'href="mailto:gereigreja@gmail.com"')
        self.assertNotContains(resposta, 'suporte@gereigreja.site')
