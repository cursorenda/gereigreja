# ADR-03 — Responsabilidade pastoral direta como fonte canônica de autoridade local

Status: Aceito — implementação gradual, sem cutover na Fase 1.

Data: 2026-11-18.

## Contexto

Group, igreja permitida, grau eclesiástico, cargo, árvore ministerial e textos de pastor não comprovam isoladamente quem responde diretamente por uma Igreja. Uma Pessoa pode exercer essa responsabilidade sem possuir User. É necessário preservar a identidade do responsável e seu histórico sem confundir hierarquia superior com escrita em igrejas subordinadas.

## Decisão

`ResponsabilidadePastoral`, em Secretaria, liga Pessoa a Igreja. Registra início, fim, autoria de criação e encerramento, motivo e timestamps. A Pessoa deve pertencer ao mesmo Ministério da Igreja; sua igreja de origem pode ser outra dentro desse Ministério.

Vigente significa exclusivamente `data_fim IS NULL`. Não há agendamento por data de início nesta fase. Uma constraint parcial única permite no máximo um registro vigente por Igreja. Datas são `DateField`, com padrão `timezone.localdate`; timestamps seguem o timezone do projeto. O fim não pode anteceder o início e deve possuir autoria.

Substituir exige encerrar e criar outra linha. Não reabrir, apagar ou reescrever retrospectivamente identidades. O manager público bloqueia exclusão e operações em lote; `save` valida e bloqueia a Igreja e a Pessoa. SQL direto e operações externas ao modelo não constituem uma API suportada para manutenção desse histórico.

## Serviços e integridade

`secretaria/services_responsabilidade_pastoral.py` centraliza designação, encerramento e consultas vigentes. As escritas usam `transaction.atomic` e `select_for_update`, na ordem Igreja → Pessoa → registro, quando existente. A constraint de banco protege a unicidade mesmo sem locking real no SQLite. Testes SQLite comprovam a constraint, não os locks de PostgreSQL.

O serviço exige operador ativo: proprietário estrutural do Ministério, administrador do mesmo Ministério conforme contrato atual, ou superusuário. Isso governa somente a manutenção deste registro; não cria novas capacidades pastorais. Não há view, API ou registro no Django Admin nesta fase.

A igualdade de Ministério envolve relações indiretas e é validada em `clean`/`save` e no serviço, não por uma falsa constraint entre tabelas. Alterações posteriores nas entidades relacionadas exigirão governança própria. As consultas vigentes falham fechadas se a relação entre Ministérios tiver se tornado incoerente. Não se afirma proteção universal contra SQL direto ou alterações externas nas entidades relacionadas.

## Relação com autorização e Contexto de Atuação

No desenho alvo, **Group Pastor Local deixa de ser prova independente de responsabilidade pastoral**. A futura derivação de contexto utilizará a Pessoa e seu User associado, sem conceder permissão apenas por nome, e-mail, texto ou igreja permitida.

**O cutover ainda NÃO ocorreu nesta fase.** Resolver, builder, policies, guards, sincronização de Groups e autorização existente permanecem inalterados. A nova entidade é fonte de domínio criada, mas ainda não é fonte ativa de autorização.

Pastor Local responde pela própria Igreja. Regional pode responder diretamente por sua Sub-sede e Presidente por sua Sede, mediante vínculo explícito; suas outras competências ministeriais são contratos separados. Nenhum vínculo concede escrita automática nas subordinadas.

## Alternativas consideradas

- Group ou igreja permitida como prova: rejeitado por confundir elegibilidade e responsabilidade direta.
- User como identidade principal: rejeitado porque excluiria Pessoas sem login.
- Texto legado ou matching por nome: rejeitado por ambiguidade e ausência de histórico confiável.
- Apenas `exists()` antes de inserir: rejeitado por corrida; a constraint é obrigatória.
- Redesenhar Cargo simultaneamente: adiado para fase própria, com seu ADR quando aplicável.

## Consequências e migração gradual

A migration cria somente estrutura, sem backfill. `Igreja.pastor_local` e `pastor_regional` permanecem informativos e sem sincronização automática. Groups, `MembroCargo` e Cargo não mudam.

Alterar `Pessoa.usuario` preserva a responsabilidade vinculada à Pessoa e não produz autorização nova nesta fase. Antes do cutover será necessário definir revalidação e auditoria da troca de identidade, incluindo revogação de sessões/contextos eventualmente derivados; não se introduz associação por e-mail.

O próximo estágio deverá validar fontes existentes e realizar cutover explícito, com testes de autorização e migração de dados deliberada. Esta entrega não resolve os casos C2 nem autoriza o redesign de Cargo.

## Referências

- [Usuários e Contexto de Atuação](../apps/09-Usuarios.md)
- [ADR-02 — Contexto de Atuação](02-Contexto-de-Atuacao.md)
