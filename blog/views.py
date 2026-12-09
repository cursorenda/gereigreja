import json
from django.shortcuts import get_object_or_404, render
from .models import Post, Categoria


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
    if post.resumo:
        structured_data["description"] = post.resumo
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
        'structured_data_json': structured_data_json,
    })
