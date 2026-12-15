from django import template
from django.conf import settings
from django.templatetags.static import static

from painel_desenvolvedor.models import SistemaImagem

register = template.Library()


def _url_absoluta(url):
    """Converte uma URL relativa em absoluta usando SITE_URL."""
    if not url:
        return url
    if url.startswith(('http://', 'https://', '//')):
        return url
    base = getattr(settings, 'SITE_URL', 'https://gereigreja.site').rstrip('/')
    return f'{base}{url}'


@register.simple_tag
def sistema_imagem_url(tipo, variacao='original', fallback_path='', descricao=''):
    """Retorna a URL da imagem ativa da galeria para tipo/variacao.

    Se não houver imagem ativa, usa o fallback_path (caminho static relativo)
    quando informado.
    """
    try:
        filtros = {
            'tipo': tipo,
            'variacao': variacao,
            'ativo': True,
        }
        if descricao:
            filtros['descricao'] = descricao
        imagem = SistemaImagem.objects.filter(**filtros).order_by('-data_upload').first()

        if imagem and imagem.imagem:
            return imagem.imagem.url
    except Exception:
        pass

    if fallback_path:
        if fallback_path.startswith('http://') or fallback_path.startswith('https://'):
            return fallback_path
        if fallback_path.startswith('/'):
            return fallback_path
        return static(fallback_path)

    return ''


@register.simple_tag
def sistema_imagem_url_absoluta(tipo, variacao='original', fallback_path=''):
    """Como sistema_imagem_url, mas sempre devolve uma URL absoluta.

    Necessário para og:image e twitter:image, que crawlers não resolvem
    quando a URL é relativa.
    """
    return _url_absoluta(sistema_imagem_url(tipo, variacao, fallback_path))


@register.filter
def cloudinary_transform(url, transformacao):
    """Insere uma transformação do Cloudinary numa URL de upload.

    Ex.: .../image/upload/v1/media/logo -> .../image/upload/f_auto,q_auto,w_72,h_72,c_fit/v1/media/logo
    URLs que não são do Cloudinary voltam inalteradas.
    """
    if not url or 'res.cloudinary.com/' not in url or '/upload/' not in url:
        return url
    prefixo, caminho = url.split('/upload/', 1)
    return f'{prefixo}/upload/{transformacao}/{caminho}'
