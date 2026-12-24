"""Testes dos schemas JSON-LD do detalhe do blog, sem dados de producao.

Executar na raiz do GereIgreja:
    python -m pytest tests/test_blog_jsonld.py -q

pytest.ini deve selecionar core.settings_test e um banco isolado de testes.
"""

import json
from datetime import datetime
from html.parser import HTMLParser
from io import BytesIO
from urllib.parse import urlsplit

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from blog.models import Post


class _JSONLDScripts(HTMLParser):
    """Extrai o conteudo real de elementos script de JSON-LD do HTML."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.scripts = []
        self._current = None

    def handle_starttag(self, tag, attrs):
        if tag.lower() != "script":
            return
        attributes = dict(attrs)
        if (attributes.get("type") or "").strip().lower() == "application/ld+json":
            self._current = []

    def handle_data(self, data):
        if self._current is not None:
            self._current.append(data)

    def handle_endtag(self, tag):
        if tag.lower() == "script" and self._current is not None:
            self.scripts.append("".join(self._current))
            self._current = None


def _render_schemas(client, post):
    response = client.get(reverse("blog:detalhe", kwargs={"slug": post.slug}))
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    parser = _JSONLDScripts()
    parser.feed(html)
    assert parser._current is None, "Encontrado script JSON-LD sem fechamento"
    assert parser.scripts, "Nenhum script JSON-LD foi renderizado"
    schemas = [json.loads(raw) for raw in parser.scripts]
    assert all(isinstance(item, dict) for item in schemas)
    blog = [item for item in schemas if item.get("@type") == "BlogPosting"]
    breadcrumbs = [item for item in schemas if item.get("@type") == "BreadcrumbList"]
    assert len(blog) == 1, f"Esperado um BlogPosting, encontrados {len(blog)}"
    assert len(breadcrumbs) == 1, f"Esperado um BreadcrumbList, encontrados {len(breadcrumbs)}"
    return blog[0], breadcrumbs[0], html, parser.scripts


@pytest.fixture
def make_post(db):
    counter = 0

    def create(**kwargs):
        nonlocal counter
        counter += 1
        defaults = {
            "titulo": f"Artigo de teste {counter}",
            "slug": f"artigo-jsonld-{counter}",
            "resumo": "Resumo de teste",
            "conteudo": "Conteudo de teste.",
            "publicado": True,
            "publicado_em": timezone.now(),
        }
        defaults.update(kwargs)
        return Post.objects.create(**defaults)

    return create


@pytest.mark.django_db
def test_titulo_com_aspas_preservado(client, make_post):
    title = 'Como organizar a igreja: "5 passos"'
    post = make_post(titulo=title)
    blog, _, _, _ = _render_schemas(client, post)
    assert blog["headline"] == title


@pytest.mark.django_db
def test_titulo_com_acentos_preservado(client, make_post):
    title = "Gestão de igrejas: ação, coração e reuniões"
    post = make_post(titulo=title)
    blog, _, _, _ = _render_schemas(client, post)
    assert blog["headline"] == title


@pytest.mark.django_db
def test_titulo_com_fechamento_de_script_nao_injeta_html(client, make_post):
    title = 'Artigo </script><script>alert(1)</script> de teste'
    post = make_post(titulo=title)
    blog, _, html, scripts = _render_schemas(client, post)
    assert blog["headline"] == title
    assert title not in html, "Sequencia HTML perigosa apareceu sem escape"
    assert "\\u003C/script\\u003E" in html, "Escapes seguros de < e > ausentes"
    assert len(scripts) >= 2


@pytest.mark.django_db
def test_resumo_vazio_omite_description(client, make_post):
    post = make_post(resumo="")
    blog, _, html, _ = _render_schemas(client, post)
    assert "description" not in blog
    assert "Confira este conteúdo no blog do Gereigreja." in html


class _DescricoesMeta(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.descricoes = {}
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        chave = attrs.get('name') or attrs.get('property')
        if tag == 'meta' and chave in {'description', 'og:description', 'twitter:description'}:
            self.descricoes.setdefault(chave, []).append(attrs.get('content'))


@pytest.mark.django_db
def test_resumo_com_marcacao_normaliza_metadados_sem_alterar_post(client, make_post):
    resumo = "- **Gestão de membros**\n- <strong>Finanças</strong> &amp; comunicação\n- Eventos"
    post = make_post(resumo=resumo)
    blog, _, html, _ = _render_schemas(client, post)
    esperado = "Gestão de membros Finanças & comunicação Eventos"
    assert blog['description'] == esperado
    assert _DescricoesMeta(html).descricoes == {
        'description': [esperado], 'og:description': [esperado], 'twitter:description': [esperado],
    }
    post.refresh_from_db()
    assert post.resumo == resumo


@pytest.mark.django_db
def test_resumo_longo_limita_descricao_sem_cortar_palavra(client, make_post):
    post = make_post(resumo='Gestão de igrejas e organização ministerial. ' * 6)
    blog, _, html, _ = _render_schemas(client, post)
    descricao = blog['description']
    assert len(descricao) <= 160
    assert descricao.endswith('…')
    assert _DescricoesMeta(html).descricoes['description'] == [descricao]


@pytest.mark.django_db
def test_resumo_com_html_perigoso_nao_injeta_elementos(client, make_post):
    resumo = 'Gestão </script><script>alert(1)</script> e comunicação'
    post = make_post(resumo=resumo)
    blog, _, html, _ = _render_schemas(client, post)
    assert '<script>' not in blog['description']
    assert 'alert(1)' not in blog['description']
    assert resumo not in html
    assert _DescricoesMeta(html).descricoes['description'] == [blog['description']]


@pytest.mark.django_db
def test_sem_imagem_omite_image(client, make_post):
    post = make_post()
    blog, _, _, _ = _render_schemas(client, post)
    assert "image" not in blog


@pytest.mark.django_db
def test_com_imagem_inclui_url_absoluta(client, make_post, settings, tmp_path):
    from PIL import Image

    settings.MEDIA_ROOT = str(tmp_path)
    buffer = BytesIO()
    Image.new("RGB", (40, 21), color="white").save(buffer, format="JPEG")
    buffer.seek(0)
    image = SimpleUploadedFile("capa-teste.jpg", buffer.read(), content_type="image/jpeg")
    post = make_post(imagem_capa=image)
    blog, _, _, _ = _render_schemas(client, post)
    image_url = blog["image"]
    assert urlsplit(image_url).scheme in {"http", "https"}
    assert urlsplit(image_url).netloc == "testserver"
    assert urlsplit(image_url).path.endswith(".jpg")


@pytest.mark.django_db
def test_datas_sao_iso_e_correspondem_ao_post(client, make_post):
    post = make_post()
    post.refresh_from_db()
    blog, _, _, _ = _render_schemas(client, post)
    assert datetime.fromisoformat(blog["datePublished"]) == post.publicado_em
    assert datetime.fromisoformat(blog["dateModified"]) == post.atualizado_em


@pytest.mark.django_db
def test_url_principal_corresponde_a_requisicao(client, make_post):
    post = make_post()
    blog, _, _, _ = _render_schemas(client, post)
    assert blog["mainEntityOfPage"] == f"http://testserver{post.get_absolute_url()}"


@pytest.mark.django_db
def test_publisher_usa_dominio_correto(client, make_post):
    post = make_post()
    blog, _, _, _ = _render_schemas(client, post)
    assert blog["publisher"]["@type"] == "Organization"
    assert blog["publisher"]["name"] == "Gereigreja"
    assert blog["publisher"]["url"] == "https://gereigreja.site"


@pytest.mark.django_db
def test_schemas_do_artigo_e_breadcrumb_sao_unicos_por_tipo(client, make_post):
    post = make_post()
    blog, breadcrumb, _, scripts = _render_schemas(client, post)
    assert blog["@context"] == "https://schema.org"
    assert breadcrumb["@context"] == "https://schema.org"
    assert len(scripts) >= 2  # BlogPosting + BreadcrumbList; outros schemas sao permitidos


@pytest.mark.django_db
def test_breadcrumblist_possui_itens_estruturados(client, make_post):
    post = make_post()
    _, breadcrumb, _, _ = _render_schemas(client, post)
    items = breadcrumb["itemListElement"]
    assert len(items) >= 3
    for position, item in enumerate(items, start=1):
        assert item["@type"] == "ListItem"
        assert item["position"] == position
        assert item["name"]
        assert urlsplit(item["item"]).scheme in {"http", "https"}
    assert items[-1]["item"].endswith(post.get_absolute_url())


@pytest.mark.django_db
def test_post_nao_publicado_retorna_404(client, make_post):
    post = make_post(publicado=False)
    response = client.get(reverse("blog:detalhe", kwargs={"slug": post.slug}))
    assert response.status_code == 404
