# Gestão financeira alinhada à responsabilidade de cada pessoa

- **Slug proposto:** `gestao-financeira-por-responsabilidade`
- **Resumo:** A candidata reforça a relação entre atuação, igreja autorizada e operações financeiras, além de aprimorar a consistência das transferências entre caixas.
- **Categoria:** Finanças da Igreja (`financas-da-igreja`). Prevista na migration inicial do blog; cadastro atual não consultado.
- **Palavras-chave:** tesouraria da igreja, gestão financeira eclesiástica, acesso financeiro, transferências entre caixas
- **Meta description proposta:** Entenda as melhorias da v1.16.0 candidata para atuação na Tesouraria, acesso por responsabilidade e consistência das transferências entre caixas.
- **Versão candidata:** v1.16.0 — não lançada, sem data de publicação.
- **Status:** Rascunho — não publicado (`publicado=False`; sem data de publicação).
- **Módulos:** Financeiro e Contas.
- **Benefício:** Relacionar cada tarefa financeira à responsabilidade e às igrejas autorizadas para o operador.
- **Imagem sugerida:** Painel financeiro com valores fictícios e atuação de Tesouraria identificada; capa de 1200 × 630 px. Não produzir imagem nesta etapa.

## Texto completo

A gestão financeira da igreja envolve responsabilidades específicas. Participar da administração ou exercer uma função pastoral não deve, por si só, tornar indistintas as tarefas da Tesouraria.

Na v1.16.0 candidata, o acesso financeiro está mais diretamente relacionado à atuação selecionada e às igrejas autorizadas para o usuário. A possibilidade de consultar ou realizar uma operação continuará dependendo das permissões correspondentes.

Para quem acumula funções, isso tornará mais explícito o momento de atuar na Tesouraria. As responsabilidades poderão ser exercidas pela mesma conta, mantendo o recorte adequado a cada atividade.

O desenvolvimento também inclui ajustes de integridade nas transferências entre caixas. Essas alterações buscam manter a consistência dos registros envolvidos na movimentação.

O benefício para a igreja será organizar melhor a participação de cada responsável, com uma relação mais clara entre tarefa, acesso e âmbito de trabalho.

O módulo Financeiro já integra o GereIgreja. Este artigo trata das melhorias preparadas para a candidata, sem anunciar novas integrações bancárias, automações de pagamento ou mudanças de permissões que não tenham sido concedidas.

A liberação dessas alterações permanece condicionada à aprovação da versão.

## Referências de revisão — não integrar ao artigo público

- Autoridade funcional: [Financeiro](../../../apps/03-Financeiro.md); [changelog não publicado](../../../../CHANGELOG.md).
- Implementação: [escopo financeiro](../../../../financeiro/authorization.py), [views](../../../../financeiro/views.py) e [models](../../../../financeiro/models.py).
- Commits de suporte: `8c10be5` (escopo financeiro), `18d094a` (transferências) e `a8165e4` (regressão de integração com atuação ativa).
- Recorte editorial: finanças operacionais da igreja; cobrança da assinatura do GereIgreja pertence ao artigo comercial. Não anunciar permissão universal para qualquer papel.

## Links internos sugeridos

- [Funcionalidades do GereIgreja](/funcionalidades/) — apresentar o módulo no conjunto do produto.
- [Perguntas frequentes](/faq/) — dúvidas gerais.
- Rotas confirmadas em `core/urls.py`; conteúdo e resposta em produção não consultados.

## Conferir antes da publicação

- Comportamento final por atuação, valores sintéticos na captura, categoria cadastrada e versão liberada. Manter não publicado até autorização expressa.
