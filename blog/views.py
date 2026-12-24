import json
import re
from html import unescape
from django.shortcuts import get_object_or_404, render
from django.utils.html import strip_tags
from .models import Post, Categoria


def _descricao_seo_limpa(texto):
    """Normaliza somente os metadados; nunca modifica resumo/conteúdo do post."""
    texto = unescape(texto or '')
    texto = re.sub(r'<(?:script|style)\b[^>]*>.*?</(?:script|style)\s*>', ' ', texto, flags=re.IGNORECASE | re.DOTALL)
    texto = re.sub(r'</?(?:p|br|div|li|ul|ol|h[1-6])\b[^>]*>', '\n', texto, flags=re.IGNORECASE)
    texto = strip_tags(texto)
    texto = re.sub(r'!?(?:\[([^\]\n]+)\])\([^)\n]+\)', r'\1', texto)
    texto = re.sub(r'(?m)^\s*(?:[-*+•–—]|\d+[.)]|#{1,6})[ \t]+', '', texto)
    texto = re.sub(r'(\*\*|__|`)(.+?)\1', r'\2', texto)
    texto = re.sub(r'(?<!\w)([*_])(?=\S)(.+?)(?<=\S)\1(?!\w)', r'\2', texto)
    linhas = [' '.join(linha.split()) for linha in texto.splitlines() if linha.strip()]
    texto = ' '.join(linhas).strip()
    if len(texto) > 160:
        prefixo = texto[:159]
        antes, espaco, _ = prefixo.rpartition(' ')
        texto = (antes if espaco and len(antes) >= 120 else prefixo).rstrip(' ,;:') + '…'
    return texto


def lista_posts(request):
    categoria_slug = request.GET.get('categoria')
    posts = Post.objects.filter(publicado=True).select_related('categoria')
    categoria_ativa = None

    if categoria_slug:
        categoria_ativa = get_object_or_404(Categoria, slug=categoria_slug)
        posts = posts.filter(categoria=categoria_ativa)

    categorias = Categoria.objects.filter(posts__publicado=True).distinct()

    return render(request, 'blog/lista.html', {
        'posts': posts,
        'categorias': categorias,
        'categoria_ativa': categoria_ativa,
    })


def detalhe_post(request, slug):
    post = get_object_or_404(Post, slug=slug, publicado=True)
    posts_relacionados = Post.objects.filter(
        publicado=True,
        categoria=post.categoria
    ).exclude(pk=post.pk)[:3]

    post_absolute_url = request.build_absolute_uri(post.get_absolute_url())
    post_og_image_url = ''
    post_og_image_width = None
    post_og_image_height = None
    post_og_image_alt = post.titulo_limpo
    descricao_resumo = _descricao_seo_limpa(post.resumo)
    post_meta_description = descricao_resumo or _descricao_seo_limpa(
        f'{post.titulo_limpo}. Confira este conteúdo no blog do Gereigreja.'
    )
    if post.imagem_capa:
        post_og_image_url = request.build_absolute_uri(post.imagem_capa.url)
        try:
            post_og_image_width = post.imagem_capa.width
            post_og_image_height = post.imagem_capa.height
        except Exception:
            post_og_image_width = None
            post_og_image_height = None

    # Dados estruturados do artigo: montar com valores reais e serializar com segurança.
    structured_data = {
        "@context": "https://schema.org",
        "@type": "BlogPosting",
        "mainEntityOfPage": post_absolute_url,
        "publisher": {
            "@type": "Organization",
            "name": "Gereigreja",
            "url": "https://gereigreja.site",
        },
    }

    if post.titulo_limpo:
        structured_data["headline"] = post.titulo_limpo
    if descricao_resumo:
        structured_data["description"] = descricao_resumo
    if post.publicado_em:
        structured_data["datePublished"] = post.publicado_em.isoformat()
    if post.atualizado_em:
        structured_data["dateModified"] = post.atualizado_em.isoformat()
    if post_og_image_url:
        structured_data["image"] = post_og_image_url

    # json.dumps trata aspas e quebras de linha. Os escapes abaixo impedem que
    # conteúdo de um post encerre prematuramente a tag <script> no HTML.
    structured_data_json = (
        json.dumps(structured_data, ensure_ascii=False)
        .replace("<", "\\u003C")
        .replace(">", "\\u003E")
        .replace("&", "\\u0026")
    )

    return render(request, 'blog/detalhe.html', {
        'post': post,
        'posts_relacionados': posts_relacionados,
        'post_absolute_url': post_absolute_url,
        'post_og_image_url': post_og_image_url,
        'post_og_image_width': post_og_image_width,
        'post_og_image_height': post_og_image_height,
        'post_og_image_alt': post_og_image_alt,
        'post_meta_description': post_meta_description,
        'structured_data_json': structured_data_json,
    })
