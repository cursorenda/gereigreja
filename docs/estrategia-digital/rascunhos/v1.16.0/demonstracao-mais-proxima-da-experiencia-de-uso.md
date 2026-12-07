# Uma demonstração mais próxima da experiência de uso

- **Slug proposto:** `demonstracao-mais-proxima-da-experiencia-de-uso`
- **Resumo:** A demonstração em desenvolvimento utiliza o mesmo fluxo de escolha de atuação do sistema, ajudando a conhecer o GereIgreja pela perspectiva de diferentes responsabilidades.
- **Categoria:** Novidades do Produto (`novidades-do-produto`). Prevista na migration inicial do blog; cadastro atual não consultado.
- **Palavras-chave:** demonstração GereIgreja, sistema para igreja, conhecer GereIgreja, funções da equipe
- **Meta description proposta:** Conheça a demonstração preparada para a v1.16.0 candidata do GereIgreja, organizada pelas responsabilidades das equipes da igreja.
- **Versão candidata:** v1.16.0 — não lançada, sem data de publicação.
- **Status:** Rascunho — não publicado (`publicado=False`; sem data de publicação).
- **Módulos:** Demo, Contas, Secretaria, Financeiro, EBD e Eventos.
- **Benefício:** Avaliar o sistema pela perspectiva de quem administra, ensina, organiza atividades ou consulta suas informações.
- **Imagem sugerida:** Seletor de atuações da Demo com identificação visível de demonstração e dados fictícios; capa de 1200 × 630 px. Não produzir imagem nesta etapa.

## Texto completo

Conhecer um sistema fica mais fácil quando a demonstração se aproxima das tarefas que a equipe realiza no dia a dia.

Na v1.16.0 candidata, a experiência demonstrativa foi integrada ao fluxo de escolha de atuação utilizado pelo GereIgreja. A proposta é permitir que o visitante conheça as telas conforme a responsabilidade selecionada, em um ambiente demonstrativo.

O conjunto preparado contempla administração ministerial, pastor local, Secretaria, Tesouraria, equipe de Eventos, superintendência da EBD, professor da EBD e membro.

Cada atuação apresenta uma perspectiva de uso. Assim, a avaliação pode considerar tanto o trabalho administrativo quanto a experiência de quem ensina, organiza atividades ou acompanha suas próprias informações.

Essa integração também torna mais coerente a passagem entre conhecer o produto e compreender sua organização de acessos. As possibilidades apresentadas pela Demo seguem os vínculos preparados para a demonstração; não constituem uma promessa de acesso irrestrito em uma conta contratada.

Para igrejas que avaliam o sistema, o benefício será entender melhor quem realiza cada tarefa e como as responsabilidades se distribuem.

A nova experiência permanece na versão candidata e ainda não está sendo anunciada como disponível.

## Referências de revisão — não integrar ao artigo público

- Autoridade funcional: [Usuários](../../../apps/09-Usuarios.md); [changelog não publicado](../../../../CHANGELOG.md).
- Implementação: [serviços Demo](../../../../demo/services.py), [views Demo](../../../../demo/views.py) e [contextos](../../../../contas/contexto_atuacao.py).
- Commits de suporte: `f764c95` (cards iniciais), `fcf24fc` (fluxo final canônico), `cde694b` e `6e1e75d` (preservação da identidade demonstrativa).
- Recorte editorial: experiência de avaliação; não repetir o guia geral de permissões nem divulgar detalhes internos de segurança.

## Links internos sugeridos

- [Funcionalidades do GereIgreja](/funcionalidades/) — contextualizar as áreas apresentadas.
- [Página inicial do GereIgreja](/) — apresentar o produto.
- Rotas confirmadas em `core/urls.py`; conteúdo e resposta em produção não consultados. Não inventar endereço de uma nova Demo publicada.

## Conferir antes da publicação

- Disponibilidade da Demo candidata, atuações efetivamente preparadas, captura sintética e categoria cadastrada. Manter não publicado até autorização expressa.
