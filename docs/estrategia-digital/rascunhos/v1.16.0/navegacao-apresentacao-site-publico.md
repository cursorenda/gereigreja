# Navegação e apresentação mais consistentes no site público

- **Slug proposto:** `navegacao-apresentacao-site-publico`
- **Resumo:** A candidata revisa links, metadados e a apresentação das páginas públicas e do blog, buscando maior coerência ao conhecer o GereIgreja e compartilhar seus conteúdos.
- **Categoria:** Novidades do Produto (`novidades-do-produto`). Prevista na migration inicial do blog; cadastro atual não consultado.
- **Palavras-chave:** site GereIgreja, novidades do produto, funcionalidades para igrejas, navegação no site
- **Meta description proposta:** Conheça os ajustes de navegação, metadados e apresentação do site e do blog preparados para a v1.16.0 candidata do GereIgreja.
- **Versão candidata:** v1.16.0 — não lançada, sem data de publicação.
- **Status:** Rascunho — não publicado (`publicado=False`; sem data de publicação).
- **Módulos:** Site público, páginas de funcionalidades e planos, cadastro, acesso e blog.
- **Benefício:** Percorrer conteúdos e consultar informações do produto com apresentação mais coerente.
- **Imagem sugerida:** Página pública de funcionalidades e prévia de artigo fictício; capa de 1200 × 630 px. Não produzir imagem nesta etapa.

## Texto completo

Antes de utilizar um sistema, a igreja precisa compreender o que ele oferece e encontrar as informações que ajudam nessa decisão.

A v1.16.0 candidata reúne ajustes na navegação e na apresentação do site público. As mudanças alcançam páginas de funcionalidades e planos, pontos de acesso e cadastro, além dos artigos do blog.

O desenvolvimento revisa links internos e informações que descrevem as páginas para navegadores, mecanismos de busca e serviços de compartilhamento. Nos artigos, título, resumo e imagem de capa alimentam essa apresentação conforme os dados cadastrados.

O benefício para quem visita o site será uma experiência mais coerente ao percorrer os conteúdos e consultar informações sobre o GereIgreja.

Esses ajustes aperfeiçoam páginas e recursos existentes. Não representam uma nova área privada, uma mudança de plano contratado ou a publicação automática de artigos.

Também não permitem prometer posição nos resultados de busca, aumento de visitas ou uma aparência idêntica em todos os serviços de compartilhamento. Esses resultados dependem de fatores externos e das informações de cada página.

As melhorias permanecem na candidata. Os novos conteúdos editoriais continuarão sujeitos à revisão e à autorização de publicação.

## Referências de revisão — não integrar ao artigo público

- Fonte: [changelog não publicado](../../../../CHANGELOG.md); orientação editorial de [conteúdo](../../05-Estrategia-Oficial-de-Conteudo.md) e [links internos](../../07-Links-Internos.md).
- Implementação: [blog](../../../../blog/views.py), [template de artigo](../../../../templates/blog/detalhe.html), [sitemap](../../../../core/sitemaps.py) e [rotas públicas](../../../../core/urls.py).
- Commit de suporte: `3bd8c51`. Conferências técnicas: [SEO](../../../../tests/test_seo.py) e [dados de artigos](../../../../tests/test_blog_jsonld.py), sem nova execução nesta tarefa editorial.
- Recorte editorial: apresentação e descoberta de conteúdo; não prometer desempenho de busca, tráfego ou publicação automática.

## Links internos sugeridos

- [Funcionalidades do GereIgreja](/funcionalidades/) — conhecer o produto.
- [Blog do GereIgreja](/blog/) — consultar apenas artigos efetivamente publicados.
- [Página inicial do GereIgreja](/) — início da navegação.
- Rotas confirmadas em `core/urls.py` e `blog/urls.py`; conteúdo e resposta em produção não consultados. Não usar slugs propostos dos rascunhos como URLs publicadas.

## Conferir antes da publicação

- Links públicos, prévias de compartilhamento, imagem sintética, categoria cadastrada e versão efetivamente liberada. Manter não publicado até autorização expressa.
