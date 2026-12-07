# Mais cuidado quando duas pessoas editam o mesmo cadastro

- **Slug proposto:** `protecao-edicao-simultanea-cadastro-membros`
- **Resumo:** A edição de membros na candidata identifica quando o cadastro mudou desde a abertura do formulário, orientando a recarga antes de aplicar novas alterações.
- **Categoria:** Gestão de Membros e Secretaria (`gestao-de-membros`). Prevista na migration inicial do blog; cadastro atual não consultado.
- **Palavras-chave:** edição de cadastro, secretaria de igreja, alterações simultâneas, cadastro de membros
- **Meta description proposta:** Entenda o aviso de cadastro desatualizado preparado para a edição de membros na v1.16.0 candidata do GereIgreja.
- **Versão candidata:** v1.16.0 — não lançada, sem data de publicação.
- **Status:** Rascunho — não publicado (`publicado=False`; sem data de publicação).
- **Módulos:** Secretaria — edição de membros.
- **Benefício:** Reduzir o risco de sobrescrever uma atualização recente com informações de um formulário antigo.
- **Imagem sugerida:** Aviso de cadastro atualizado por outro usuário, com nomes e dados fictícios; capa de 1200 × 630 px. Não produzir imagem nesta etapa.

## Texto completo

Duas pessoas podem abrir o mesmo cadastro em momentos próximos. Enquanto uma atualiza uma informação, a outra ainda pode estar trabalhando sobre os dados anteriores.

Na v1.16.0 candidata, o formulário de edição de membros verifica se o cadastro foi atualizado desde sua abertura. Quando identifica essa diferença, o sistema apresenta um aviso e orienta a recarregar a página antes de aplicar novamente as alterações.

Imagine que uma pessoa da Secretaria atualizou o telefone de um membro enquanto outra corrigia seu endereço. Ao tentar salvar o formulário antigo, a segunda pessoa será orientada a conferir a versão mais recente do cadastro.

O benefício é reduzir o risco de substituir uma atualização recente por informações de uma tela desatualizada.

A proteção não combina automaticamente os dois formulários. Quem estiver editando deverá revisar os dados atuais e reaplicar o que ainda for necessário. Por isso, vale preservar as informações que estava preenchendo antes de recarregar a página.

O comportamento descrito se refere ao fluxo de edição de membros inspecionado. Não constitui uma garantia geral para todos os formulários do sistema.

A melhoria ainda faz parte da versão candidata, não publicada.

## Referências de revisão — não integrar ao artigo público

- Autoridade funcional: [Secretaria](../../../apps/02-Secretaria.md); [changelog não publicado](../../../../CHANGELOG.md).
- Implementação: [edição de membros](../../../../secretaria/views/membros.py), [utilitários](../../../../secretaria/utils.py), [formulário](../../../../secretaria/templates/partials/_form_pessoa_oficial.html) e [regressões](../../../../tests/test_secretaria_edicao_concorrencia.py).
- Commit de suporte: `90234b4`. Ajustes posteriores nos arquivos de edição e testes estão registrados no commit local `8b6c526212ceda37a3c9df448647820c4d26dd48` (Grupo 1), sem representar publicação da candidata.
- Recorte editorial: aviso de edição desatualizada no fluxo de membros; não prometer sincronização em tempo real, fusão automática ou proteção universal contra concorrência.

## Links internos sugeridos

- [Funcionalidades do GereIgreja](/funcionalidades/) — conhecer a Secretaria.
- [Perguntas frequentes](/faq/) — orientação geral.
- Rotas confirmadas em `core/urls.py`; conteúdo e resposta em produção não consultados. Um futuro link ao artigo de Secretaria dependerá de sua publicação real.

## Conferir antes da publicação

- Mensagem e comportamento finais, captura sintética e categoria cadastrada. Manter não publicado até autorização expressa.
