---
name: gereigreja-evolucao-continua
description: Registro obrigat?rio de descobertas (bug/regress?o/melhoria/risco/d?vida) durante trabalho no Gereigreja, com dedupe, identidade can?nica controlada e modo degradado sem grava??o autom?tica.
---

# Gereigreja ? Evolu??o Cont?nua (skill operacional)

## Quando usar
- Durante qualquer tarefa no Gereigreja, ao identificar bug, regress?o, melhoria, sugest?o, risco ou d?vida t?cnica.
- Antes de propor issue nova (dedupe).
- Quando o gestor local estiver dispon?vel **ou** indispon?vel (modo degradado).

## Regras inegoci?veis
- N?o inventar `CAN-*`. SQLite operacional do gestor = fonte de estado atual; mapa r3 = refer?ncia hist?rica.
- Registrar ? implementar. N?o implementar fora do escopo autorizado.
- N?o publicar PII/credenciais/segredos/dados de clientes em issue p?blica.
- N?o afirmar grava??o autom?tica quando o gestor estiver inacess?vel.

## Fluxo r?pido
1. **Classificar**: bug/regress?o/melhoria/sugest?o/risco/d?vida t?cnica; m?dulo; evid?ncia factual; refer?ncia da tarefa.
2. **Dedupe**: consultar gestor/Project/issues existentes. Se corresponder a item existente, registrar evid?ncia complementar (n?o duplicar).
3. **Identidade**: usar `canonical_id` existente confirmado. Se incerto, `canonical_id=null` e encaminhar para triagem.
4. **Registrar** (gestor dispon?vel): `register-manual` ou `agent-submit`.
5. **Modo degradado** (gestor indispon?vel): gerar JSON/MD estruturado e informar "n?o gravado automaticamente no gestor".
6. **Continuar tarefa principal** se n?o bloqueador; se risco cr?tico, parar e informar.

## Comandos reais do gestor (validados por `--help`)
Base (ajustar paths locais via vari?vel/ambiente; n?o hardcode credenciais):
```powershell
$GESTOR = "<caminho>\gestor-melhorias\gestor.py"   # ex.: repo local
$RT = "$env:USERPROFILE\.gereigreja-gestor"           # runtime operacional
$PY = "C:\Windows\py.exe"                             # ou python do ambiente
```

- Status: `& $PY $GESTOR --runtime $RT status`
- Registrar manual (fila): `& $PY $GESTOR --runtime $RT register-manual --file <registro.json>`
- Submeter lote agente: `& $PY $GESTOR --runtime $RT agent-submit --agent "<nome>" --file <lote.json>`
- Evento de execu??o: `& $PY $GESTOR --runtime $RT agent-event --agent "<nome>" --run-id <id> --phase <fase> --status <ok|fail> ...`
- Processar fila: `& $PY $GESTOR --runtime $RT process-queue [--apply] [--out <arquivo>]`
- Planejar/reconciliar: `& $PY $GESTOR --runtime $RT plan ...` / `reconcile ...`
- Triagem de identidade: `identity-triage-list` | `identity-approve-new` | `identity-link-existing` | `identity-reject`
- Ciclo: `run-cycle` (dry-run por padr?o; `--apply` somente quando autorizado)
- Sync (controlado, escrita real desabilitada por padr?o): `sync-authorize` / `sync-list-auth` / `sync-revoke-auth` / `sync-execute` (mock/real conforme flags e autoriza??o) / `sync-list-intents` / `sync-reconcile-intent`

## Registro m?nimo (JSON)
```json
{
  "kind": "manual_discovery",
  "rec": {
    "titulo": "...",
    "modulo": "...",
    "tipo": "bug|regressao|melhoria|risco|divida_tecnica",
    "categoria": "bug|enhancement|feature|tech-debt|security|documentation|ux-ui|infra|testing|seo|regressao",
    "urgencia": "U1|U2|U3",
    "prioridade": "P0|P1|P2|P3",
    "confianca": "confirmada|parcial|em_investigacao|baixa",
    "status_observado": "aberto",
    "evidencia": "factual, sem segredo",
    "data_observacao": "YYYY-MM-DD",
    "alias_ids": [],
    "canonical_id": null,
    "sensitive": false
  }
}
```

## Modo degradado (sa?da obrigat?ria)
Se o comando falhar por gestor inacess?vel: retornar o JSON/MD pronto e declarar: **"Registro N?O gravado automaticamente no gestor (gestor indispon?vel). Encaminhar para importa??o manual."**
