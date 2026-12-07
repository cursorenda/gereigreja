# EBD, Eventos e Departamentos: cada equipe no seu âmbito de atuação

- **Slug proposto:** `equipes-ebd-eventos-departamentos`
- **Resumo:** A candidata diferencia as atuações das equipes de EBD, Eventos e Departamentos, mantendo cada atividade ligada aos vínculos e às permissões correspondentes.
- **Categoria:** Liderança e Governança (`lideranca-e-governanca`). Prevista na migration inicial do blog; cadastro atual não consultado.
- **Palavras-chave:** equipes da igreja, escola bíblica dominical, organização de eventos, departamentos ministeriais
- **Meta description proposta:** Veja como a v1.16.0 candidata organiza a atuação de equipes da EBD, Eventos e Departamentos, respeitando seus vínculos e permissões.
- **Versão candidata:** v1.16.0 — não lançada, sem data de publicação.
- **Status:** Rascunho — não publicado (`publicado=False`; sem data de publicação).
- **Módulos:** EBD, Eventos, Departamentos e Contas.
- **Benefício:** Distinguir o espaço de trabalho de cada equipe sem transformar participação em administração geral.
- **Imagem sugerida:** Composição de telas reais da EBD, Eventos e Hub de Departamento com dados fictícios; capa de 1200 × 630 px. Não produzir imagem nesta etapa.

## Texto completo

As equipes da igreja compartilham objetivos, mas suas tarefas são diferentes. Um professor precisa acompanhar suas turmas; a equipe de Eventos trabalha em outro conjunto de atividades; integrantes de departamentos têm seus próprios vínculos organizacionais.

A v1.16.0 candidata amplia essa distinção na experiência de acesso.

Na EBD, as atuações de professor, Secretaria e superintendência respeitam seus respectivos recortes. Ao atuar como professor, acumular outra responsabilidade não amplia automaticamente o conjunto de turmas e alunos apresentado naquela atuação.

Em Eventos, a atuação da equipe está ligada à igreja e às permissões correspondentes. Ela não concede administração geral do ministério.

Nos Departamentos, o Hub pessoal oferece uma visão de consulta vinculada à participação da pessoa. Os atalhos apresentados continuam sujeitos às regras de acesso de cada módulo. Fazer parte de um departamento não libera, por si só, operações financeiras, cadastros ou outras áreas.

Essas diferenças ajudam a equipe a compreender seu espaço de trabalho sem transformar toda participação em uma função administrativa.

São melhorias sobre módulos existentes. A candidata não anuncia uma administração completa e independente de todos os módulos por departamento.

## Referências de revisão — não integrar ao artigo público

- Autoridade funcional: [EBD](../../../apps/06-EBD.md), [Eventos](../../../apps/07-Eventos.md), [Departamentos](../../../apps/05-Departamentos.md) e [changelog](../../../../CHANGELOG.md).
- Implementação: [contextos](../../../../contas/contexto_atuacao.py), [enforcement](../../../../contas/contexto_atuacao_enforcement.py), [escopo EBD](../../../../escola_biblica/services_escopo.py) e [Hub](../../../../configuracao/views.py).
- Commits de suporte: `1e21023` e `6110507` (EBD), `fdfe46e` (Eventos), `836f617` (Departamento) e `9b2ca6b` (fechamento transversal).
- Recorte editorial: efeitos por equipe. O Hub permanece de consulta, sem concessão automática de operações ou permissões.

## Links internos sugeridos

- [Funcionalidades do GereIgreja](/funcionalidades/) — conhecer os módulos existentes.
- [Perguntas frequentes](/faq/) — informações gerais.
- Rotas confirmadas em `core/urls.py`; não inventar páginas públicas específicas de EBD ou Departamentos. Conteúdo e resposta em produção não consultados.

## Conferir antes da publicação

- Escopo de cada atuação, apresentação do Hub, telas sintéticas e categoria cadastrada. Manter não publicado até autorização expressa.
