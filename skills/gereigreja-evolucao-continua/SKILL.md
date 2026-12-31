---
name: gereigreja-evolucao-continua
description: Registro obrigatório de descobertas (bug/regressão/melhoria/risco/dívida) durante trabalho no Gereigreja, com dedupe, identidade canônica controlada e modo degradado sem gravação automática.
---

# Gereigreja - Evolução Contínua (skill operacional)

## Quando usar
- Durante qualquer tarefa no Gereigreja, ao identificar bug, regressão, melhoria, sugestão, risco ou dúvida técnica.
- Antes de propor issue nova (dedupe).
- Quando o gestor local estiver disponível **ou** indisponível (modo degradado).

## Regras inegociáveis
- Não inventar `CAN-*`. SQLite operacional do gestor = fonte de estado atual; mapa r3 = referência histórica.
- A chave permanente de identidade é `canonical_id` (quando confirmado). `status` é estado mutável e não define identidade.
- Registrar não equivale a implementar. Não implementar fora do escopo autorizado.
- Não publicar PII/credenciais/segredos/dados de clientes em issue pública.
- Não afirmar gravação automática quando o gestor estiver inacessível.

## Fluxo rápido
1. **Classificar**: bug/regressão/melhoria/sugestão/risco/dívida técnica; módulo; evidência factual; referência da tarefa.
2. **Dedupe**: consultar gestor/Project/issues existentes. Se corresponder a item existente, registrar evidência complementar (não duplicar).
3. **Identidade**: usar `canonical_id` existente confirmado. Se incerto, `canonical_id=null` e encaminhar para triagem.
4. **Registrar** (gestor disponível): `agent-submit` (arquivo JSON) ou `register-manual` (argumentos CLI).
5. **Modo degradado** (gestor indisponível): gerar JSON/MD estruturado e informar "não gravado automaticamente no gestor".
6. **Continuar tarefa principal** se não bloqueador; se risco crítico, parar e informar.

## Comandos reais do gestor (validados por `--help` e teste isolado)
Base (ajustar paths locais via variável/ambiente; não hardcode credenciais):
```powershell
$GESTOR = "<caminho>\gestor-melhorias\gestor.py"   # ex.: repo local
$RT = "$env:USERPROFILE\.gereigreja-gestor"           # runtime operacional
$PY = "C:\Windows\py.exe"                             # ou python do ambiente
```

- Status: `& $PY $GESTOR --runtime $RT status`
- Submeter descoberta (arquivo JSON): `& $PY $GESTOR --runtime $RT agent-submit --agent "<nome>" --file <registro.json>`
- Registrar manual (argumentos CLI): `& $PY $GESTOR --runtime $RT register-manual --origem "Admin" --agente "manual" --titulo "..." --modulo "..." --tipo "..." --evidencia "..." --data "YYYY-MM-DD" [--categoria ...] [--urgencia U1|U2|U3] [--prioridade P0|P1|P2|P3] [--confianca ...] [--status-observado ...] [--alias <id>] [--canonical-id <CAN-SITE-...>]`
- Processar fila: `& $PY $GESTOR --runtime $RT process-queue [--apply] [--out <arquivo>]`
- Planejar/reconciliar: `& $PY $GESTOR --runtime $RT plan ...` / `reconcile ...`
- Triagem de identidade: `identity-triage-list` | `identity-approve-new` | `identity-link-existing` | `identity-reject`
- Ciclo: `run-cycle` (dry-run por padrão; `--apply` somente quando autorizado)

## Formato de entrada do `agent-submit` (testado em runtime isolado)
O arquivo JSON pode ser: (a) lista de itens, (b) objeto com `items`, ou (c) item único. Contrato de zero descobertas: `{"items":[],"no_new_findings":true,"note":"NO_NEW_FINDINGS"}`.

Campos mínimos exigidos por item (`normalize_discovery`): `origem`, `titulo`, `modulo`, `tipo`, `evidencia`, `data_observacao`.
Campos recomendados: `agente`, `categoria`, `urgencia`, `prioridade`, `confianca`, `status_observado`, `alias_ids`, `canonical_id` (ou `null`), `sensitive`.

Exemplo (item para `agent-submit --file`):
```json
[
  {
    "origem": "opencode",
    "agente": "opencode",
    "titulo": "Exemplo factual e curto",
    "modulo": "docs/governanca",
    "tipo": "melhoria",
    "categoria": "documentation",
    "urgencia": "U3",
    "prioridade": "P3",
    "confianca": "confirmada",
    "status_observado": "novo",
    "evidencia": "Evidência factual observada, sem dado sensível exposto.",
    "data_observacao": "2026-12-31",
    "alias_ids": [],
    "canonical_id": null,
    "sensitive": false
  }
]
```

## Modo degradado (saída obrigatória)
Se o comando falhar por gestor inacessível: retornar o JSON/MD pronto e declarar: **"Registro NÃO gravado automaticamente no gestor (gestor indisponível). Encaminhar para importação manual."**
