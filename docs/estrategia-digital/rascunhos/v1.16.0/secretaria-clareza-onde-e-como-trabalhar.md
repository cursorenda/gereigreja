# Secretaria: mais clareza sobre onde e como trabalhar

- **Slug proposto:** `secretaria-clareza-onde-e-como-trabalhar`
- **Resumo:** As melhorias da Secretaria alinham consultas, importações e transferências à atuação selecionada e às igrejas em que o responsável está autorizado a trabalhar.
- **Categoria:** Gestão de Membros e Secretaria (`gestao-de-membros`). Prevista na migration inicial do blog; cadastro atual não consultado.
- **Palavras-chave:** secretaria de igreja, cadastro de membros, importação de pessoas, transferência de membros
- **Meta description proposta:** Veja como a v1.16.0 candidata alinha operações da Secretaria à atuação selecionada e às igrejas autorizadas no GereIgreja.
- **Versão candidata:** v1.16.0 — não lançada, sem data de publicação.
- **Status:** Rascunho — não publicado (`publicado=False`; sem data de publicação).
- **Módulos:** Secretaria e Contas.
- **Benefício:** Identificar o âmbito de trabalho e organizar as tarefas da Secretaria conforme as permissões concedidas.
- **Imagem sugerida:** Tela da Secretaria com atuação ativa e lista de pessoas fictícias; capa de 1200 × 630 px. Não produzir imagem nesta etapa.

## Texto completo

A Secretaria reúne informações importantes sobre a vida da igreja. Em ministérios com diferentes unidades e equipes, é essencial que o responsável saiba em qual âmbito está trabalhando.

A v1.16.0 candidata amplia a integração da Secretaria com os contextos de atuação. A interface apresenta a atuação ativa, enquanto as operações respeitam as igrejas e os registros permitidos para aquela responsabilidade.

Esse cuidado alcança o trabalho com cadastros, visitantes, importação de pessoas e transferências. O objetivo é manter as operações dentro do escopo autorizado, inclusive quando o usuário exerce mais de uma função no ministério.

Na prática, a equipe terá uma referência mais clara para iniciar uma tarefa e conferir se está atuando no lugar correto. A seleção de contexto continuará sujeita às permissões existentes.

As melhorias também preservam a distinção entre trabalho administrativo e acesso pessoal ao portal do membro. Consultar informações próprias não equivale a administrar os cadastros da igreja.

O benefício esperado é uma rotina mais organizada, com menos ambiguidade na distribuição das tarefas. São evoluções sobre o módulo existente, preparadas para a versão candidata e ainda não liberadas aos clientes.

## Referências de revisão — não integrar ao artigo público

- Autoridade funcional: [Secretaria](../../../apps/02-Secretaria.md); [changelog não publicado](../../../../CHANGELOG.md).
- Implementação: [views de membros](../../../../secretaria/views/membros.py), [transferências](../../../../secretaria/transferencia_views.py) e [importação](../../../../secretaria/views_importacao.py).
- Commits de suporte: `b3db83b` (operações locais), `c97be08` (portal do membro), `e427363` (transferências) e `66f9d4b` (importação).
- Ajustes posteriores de capacidade e gravação nesses fluxos estão no commit local `8b6c526212ceda37a3c9df448647820c4d26dd48` (Grupo 1). Não atribuir todo o estado atual apenas aos commits históricos citados nem tratar o registro local como publicação.
- Recorte editorial: escopo das operações; proteção de edição simultânea é tratada em artigo próprio.

## Links internos sugeridos

- [Funcionalidades do GereIgreja](/funcionalidades/) — conhecer a Secretaria no conjunto do produto.
- [Perguntas frequentes](/faq/) — esclarecimentos gerais.
- Rotas confirmadas em `core/urls.py`; conteúdo e resposta em produção não consultados. Evitar links administrativos que exijam autenticação.

## Conferir antes da publicação

- Fluxos finais de importação/transferência, captura sem dados pessoais, categoria cadastrada e liberação da candidata. Manter não publicado até autorização expressa.
