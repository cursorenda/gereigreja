# Uma conta, diferentes formas de servir

- **Slug proposto:** `uma-conta-diferentes-formas-de-servir`
- **Resumo:** A versão candidata organiza o acesso conforme a responsabilidade que a pessoa vai exercer, preservando a mesma conta e os limites de cada função.
- **Categoria:** Liderança e Governança (`lideranca-e-governanca`). Prevista na migration inicial do blog; cadastro atual não consultado.
- **Palavras-chave:** atuação no GereIgreja, funções na igreja, permissões de acesso, gestão ministerial
- **Meta description proposta:** Conheça a escolha de atuação preparada para a v1.16.0 candidata do GereIgreja: uma conta, diferentes responsabilidades e permissões preservadas.
- **Versão candidata:** v1.16.0 — não lançada, sem data de publicação.
- **Status:** Rascunho — não publicado (`publicado=False`; sem data de publicação).
- **Módulos:** Contas e módulos integrados.
- **Benefício:** Clareza sobre a responsabilidade exercida sem multiplicar contas apenas pelo acúmulo de funções.
- **Imagem sugerida:** Tela de escolha de atuação com usuário e igrejas fictícios; capa de 1200 × 630 px. Não produzir imagem nesta etapa.

## Texto completo

Uma pessoa pode colaborar em diferentes áreas da igreja. Quem participa da Secretaria também pode ensinar na Escola Bíblica ou ajudar na organização de eventos. Cada responsabilidade, porém, envolve tarefas e informações próprias.

A v1.16.0 candidata organiza essa experiência por meio da escolha de atuação. Quando houver mais de uma atuação disponível, a pessoa poderá selecionar aquela que pretende exercer naquele momento, usando a mesma conta.

Se existir apenas uma atuação elegível, ela será verificada e ativada no acesso. Quando não houver uma atuação disponível, o sistema encaminhará o usuário para a orientação correspondente à sua situação.

A escolha respeitará os vínculos e as permissões já concedidos. Selecionar uma atuação não criará acesso a outras igrejas ou responsabilidades.

Para a equipe, o benefício será trabalhar com maior clareza sobre a função exercida e o conjunto de informações permitido. A troca de atuação permitirá mudar de tarefa sem precisar manter contas diferentes apenas por acumular responsabilidades.

Essa experiência integra a versão em desenvolvimento e ainda depende da liberação da candidata.

## Referências de revisão — não integrar ao artigo público

- Autoridade funcional: [Usuários](../../../apps/09-Usuarios.md); [changelog não publicado](../../../../CHANGELOG.md).
- Implementação: [resolver](../../../../contas/contexto_atuacao.py), [sessão](../../../../contas/contexto_atuacao_sessao.py) e [seletor](../../../../contas/views_contexto_atuacao.py).
- Commits de suporte: `14861ae` (resolver), `7e930b6` (seleção real), `ea37e6a` (autorização central) e `fcf24fc` (fluxo canônico integrado à Demo).
- Recorte editorial: explicar a escolha geral; exemplos específicos ficam nos demais artigos. Não anunciar disponibilidade na versão publicada v1.15.0.

## Links internos sugeridos

- [Funcionalidades do GereIgreja](/funcionalidades/) — visão geral, sem afirmar disponibilidade da candidata.
- [Perguntas frequentes](/faq/) — apoio à compreensão do produto.
- Rotas confirmadas em `core/urls.py`; conteúdo e resposta em produção não consultados. Não inserir links para os demais rascunhos como se já estivessem publicados.

## Conferir antes da publicação

- Aprovação e disponibilidade real da versão; revisão final da tela, categoria cadastrada e links públicos. Manter não publicado até autorização expressa.
