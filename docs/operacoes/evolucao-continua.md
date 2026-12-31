# Pol?tica de Evolu??o Cont?nua ? Gereigreja

## Objetivo
Garantir que toda descoberta relevante vire registro rastre?vel, sem interromper a entrega autorizada e sem criar duplicatas/identidades falsas.

## Estados do fluxo (separados)
- **A ? An?lise**: investigar, reproduzir, coletar evid?ncia (sem alterar produ??o).
- **B ? Registro e sincroniza??o**: registrar no gestor local; sincronizar com GitHub/Project somente quando autorizado.
- **C ? Autoriza??o de implementa??o**: decis?o expl?cita de implementar (escopo, risco, aceite).
- **D ? Versionamento e PR**: branch/commit/PR com escopo autorizado.
- **E ? Merge**: integra??o aprovada (n?o implica produ??o).
- **F ? Publica??o em produ??o**: deploy/release autorizado + valida??o p?s-deploy.

> Uma autoriza??o para **registrar** n?o autoriza **implementar**. Merge, publica??o e valida??o em produ??o s?o estados distintos e exigem evid?ncia/autoriza??o.

## Nomenclatura (Project #2 ? estados existentes)
Recebido ? Em triagem ? Aguardando revalida??o ? Backlog ? Aprovado para execu??o ? Em desenvolvimento ? Em revis?o ? Em homologa??o ? Aguardando merge ? Aguardando publica??o ? Validado em produ??o ? Bloqueada ? Encerrado.

## Identidade
- `CAN-*` = identidade can?nica (apenas por aprova??o humana/processo controlado).
- `GH-ISSUE-<n>` = refer?ncia remota (n?o ? can?nico autom?tico).
- SQLite operacional do gestor (`%USERPROFILE%\.gereigreja-gestor\gestor.db`) = fonte de estado atual.
- Mapa r3 (`consolidacao/mapa-identidades-2026-12-21-r3.json`) = refer?ncia hist?rica (n?o sobrescreve registros posteriores).

## Seguran?a e privacidade
- Nunca incluir PII, credenciais, segredos, `.env`, dumps ou dados de clientes/produ??o em issues p?blicas.
- Achado sens?vel: registrar localmente como bloqueado/sens?vel com refer?ncia m?nima, sem segredo.

## Modo degradado (gestor indispon?vel)
Gerar registro estruturado local (JSON/MD) com: t?tulo, m?dulo, tipo, evid?ncia, contexto, refer?ncia da tarefa, data, origem, `canonical_id=null` quando incerto. Marcar explicitamente: **"Registro N?O gravado automaticamente no gestor (gestor indispon?vel). Encaminhar para importa??o manual."**

## Refer?ncias
- Skill operacional: `skills/gereigreja-evolucao-continua/SKILL.md`
- Governan?a de documenta??o: `docs/governanca/13-Gestao-da-Documentacao.md`
- Checklist de release: `docs/governanca/14-Checklist-de-Release.md`
