# Política de Evolução Contínua - Gereigreja

## Objetivo
Garantir que toda descoberta relevante vire registro rastreável, sem interromper a entrega autorizada e sem criar duplicatas/identidades falsas.

## Estados do fluxo (separados)
- **A - Análise**: investigar, reproduzir, coletar evidência (sem alterar produção).
- **B - Registro e sincronização**: registrar no gestor local; sincronizar com GitHub/Project somente quando autorizado.
- **C - Autorização de implementação**: decisão explícita de implementar (escopo, risco, aceite).
- **D - Versionamento e PR**: branch/commit/PR com escopo autorizado.
- **E - Merge**: integração aprovada (não implica produção).
- **F - Publicação em produção**: deploy/release autorizado + validação pós-deploy.

> Uma autorização para **registrar** não autoriza **implementar**. Registrar não equivale a implementar. Merge não equivale a publicação em produção. Merge, publicação e validação em produção são estados distintos e exigem evidência/autorização.

## Nomenclatura (Project #2 - estados existentes)
Recebido -> Em triagem -> Aguardando revalidação -> Backlog -> Aprovado para execução -> Em desenvolvimento -> Em revisão -> Em homologação -> Aguardando merge -> Aguardando publicação -> Validado em produção -> Bloqueada -> Encerrado.

## Identidade
- `CAN-*` = identidade canônica (apenas por aprovação humana/processo controlado). A chave permanente é o `canonical_id`; `status` é estado mutável.
- `GH-ISSUE-<n>` = referência remota (não é canônico automático).
- SQLite operacional do gestor (`%USERPROFILE%\.gereigreja-gestor\gestor.db`) = fonte de estado atual.
- Mapa r3 (`consolidacao/mapa-identidades-2026-12-21-r3.json`) = referência histórica (não sobrescreve registros posteriores).

## Segurança e privacidade
- Nunca incluir PII, credenciais, segredos, `.env`, dumps ou dados de clientes/produção em issues públicas.
- Achado sensível: registrar localmente como bloqueado/sensível com referência mínima, sem segredo.

## Modo degradado (gestor indisponível)
Gerar registro estruturado local (JSON/MD) com: título, módulo, tipo, evidência, contexto, referência da tarefa, data, origem, `canonical_id=null` quando incerto. Marcar explicitamente: **"Registro NÃO gravado automaticamente no gestor (gestor indisponível). Encaminhar para importação manual."**

## Referências
- Skill operacional: `skills/gereigreja-evolucao-continua/SKILL.md`
- Governança de documentação: `docs/governanca/13-Gestao-da-Documentacao.md`
- Checklist de release: `docs/governanca/14-Checklist-de-Release.md`
