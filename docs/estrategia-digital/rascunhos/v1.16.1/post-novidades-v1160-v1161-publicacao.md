# Post pronto para publicação — “Novidades v1.16.0 e correções v1.16.1”

> Rascunho histórico recuperado em 24/12/2026. As referências à publicação e aos testes representam o estado registrado à época, não uma validação atual. Antes de usar, verificar duplicidades no blog, disponibilidade e comportamento dos fluxos na versão vigente, links, categoria e slug; não publicar sem autorização editorial específica.

**Status:** rascunho histórico para revisão; publicação atual não verificada.
**Categoria sugerida:** Atualizações do Sistema (`atualizacoes-do-sistema`)
**Imagem de capa:** `capa-blog-novidades-v116-1200x630.jpg` (1200×630; referência histórica, arquivo não incluído nem verificado).

## Campos do admin

| Campo | Valor |
|---|---|
| Título | GereIgreja v1.16.0 e v1.16.1: atuação, convites e visitação |
| Slug | gereigreja-v1160-e-v1161-atuacao-convites-visitacao |
| Categoria | Atualizações do Sistema |
| Publicado | não (manter como rascunho até aprovação) |
| Data de publicação | definir após aprovação, sem retroagir automaticamente; 11/12/2026 é a data histórica da release v1.16.1 |
| Palavras-chave | atualizações gereigreja, versão 1.16, atuação por igreja, convites de acesso, visitação, secretaria, EBD |

**Resumo:**
A versão 1.16.0 traz escolha de atuação com a mesma conta e mais clareza na Secretaria e na EBD. A 1.16.1 corrige a Visitação e torna os convites de acesso mais seguros.

## Conteúdo (colar como HTML)

```html
<p>Temos novidades no GereIgreja para quem atua em mais de uma frente na igreja. A versão 1.16.0 trouxe a escolha de atuação com a mesma conta e mais clareza na Secretaria e na EBD; a 1.16.1 corrigiu a Visitação e tornou os convites de acesso mais seguros.</p>

<h2>O que ficou melhor na v1.16.0</h2>
<ul>
  <li><strong>Escolha e troca de atuação com a mesma conta:</strong> você pode usar a mesma conta e escolher com qual atuação quer trabalhar no momento. <em>Atuação</em> é o papel que você exerce em uma igreja específica — por exemplo, “Secretário(a) na Igreja Sede” ou “Professor(a) da EBD na Congregação”.</li>
  <li><strong>Atuação ativa visível na Secretaria:</strong> a Secretaria passa a mostrar qual atuação está em uso, para você saber em qual contexto está trabalhando.</li>
  <li><strong>Rotina da EBD conforme o papel selecionado:</strong> a EBD acompanha a atuação escolhida e mostra a rotina de acordo com o papel selecionado.</li>
</ul>

<h2>Correções aplicadas na v1.16.1</h2>
<ul>
  <li><strong>Visitação:</strong> corrigimos um erro que podia ocorrer ao salvar visitas em alguns cenários.</li>
  <li><strong>Convites de acesso:</strong> ao aceitar um convite sem permissão ou atuação definida, o acesso não é liberado automaticamente: o usuário é direcionado para a etapa de aguardando acesso/aprovação, mantendo a segurança.</li>
  <li><strong>Clareza das telas:</strong> ajustamos textos e uso em telas da Secretaria, Configuração e Usuários para deixar as informações mais claras.</li>
</ul>

<h2>Como aproveitar</h2>
<p>Se você atua em mais de uma igreja ou função, confira a atuação ativa antes de começar a rotina do dia. Em caso de dúvida sobre permissões, veja também o artigo <a href="/blog/como-organizar-acesso-equipes-que-atuam-em-mais-de-uma-igreja/">Como organizar o acesso de equipes que atuam em mais de uma igreja</a>.</p>

<h2>Encontrou algo diferente?</h2>
<p>Se você notar algum comportamento diferente ao registrar visita, aceitar convite ou acessar a Secretaria, registre o caso com horário, perfil usado, atuação/igreja e o que estava tentando fazer, para que a equipe possa validar.</p>
<p>Quer conhecer o GereIgreja na prática? <a href="/demo/login/">Acesse a demonstração</a>.</p>
```

## Texto alternativo da capa (alt)

Capa do post “Novidades v1.16.0 e correções v1.16.1” com painel de novidades sobre atuação, convites e visitação.

## Checklist de publicação

- [ ] Subir a capa em “Imagem de capa” e conferir `Atualmente: …`
- [ ] Colar o HTML no campo “Conteúdo” (sem blocos de código)
- [ ] Resumo com até 300 caracteres
- [ ] Validar slug e links, verificar eventual publicação anterior, concluir os cenários autenticados relevantes e obter autorização editorial antes de marcar “Publicado” e definir a data real
- [ ] Salvar e conferir no ar: `/blog/` e `?categoria=atualizacoes-do-sistema`
- [ ] Conferir `og:image` no HTML do post

## Observações internas (não publicar)

- Não mencionar C3/C4/Stripe Live Mode (ainda em homologação).
- Não prometer correção do relatório de reunião de membros vazio (segue em investigação).
- Smoke autenticado de Visitação/convites estava pendente no registro histórico. Validar antes de autorizar nova divulgação de correções funcionais.
