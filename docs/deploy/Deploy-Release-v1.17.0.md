# Deploy & Release Guide — GereIgreja v1.17.0

## Status

**Preparada localmente / NÃO publicada.** Não executar deploy nem migrations em produção sem cumprir todos os pré-requisitos abaixo.

## Objetivo

Publicar v1.17.0 com entregas por escopo: cadastro de pessoas e Recepção (Secretaria), cadastro da igreja e login (Contas) e “Da estrutura da igreja à primeira ficha” (validação da estrutura em Configurações do Ministério + Jornada da Secretaria).

## Tipo de versão

MINOR (1.X.0) — novas funcionalidades e migrations de schema; sem remoção de contrato existente.

## Escopo (entregas)

- `5434c10` feat(secretaria): cadastro de pessoas e Recepção / tipos padrão
- `a560e66` feat(contas): cadastro da igreja e login
- `8a3825f` feat(jornadas): valida estrutura das igrejas e guia a Secretaria
- `d668810` fix(jornadas): ajuste de nomenclatura da meta de estrutura
- `97937b4`, `f8e4f0e` docs(release): preparação/ajuste das notas da v1.17.0

> Antes de publicar, confirmar escopo e aprovação.

## Pré-requisitos obrigatórios (BLOQUEADORES)

- [ ] Autorização explícita para a ação concreta de deploy/migration em produção.
- [ ] Ambiente e banco exatos confirmados (engine/host/name) — sem ambiguidade.
- [ ] Backup atual do banco de produção.
- [ ] Restore comprovado.
- [ ] Plano de reversão definido.
- [ ] Plano de migrations revisado no banco alvo (`--plan` no ambiente/banco corretos).
- [ ] PR aprovado e CI verde.

## Migrations desta release

```text
configuracao.0047_ministerio_permite_congregacao_direto_sede
configuracao.0048_ministerio_jornada_estrutura_organizada_em
secretaria.10016_jornada_secretaria_progresso
```

Dependências já versionadas: `configuracao.0046_alteracao_checkout_duravel`, `secretaria.10015_reconciliacao_igreja_geracao`. Conferir dependências reais no banco alvo antes de aplicar.

## Validação local (realizada)

- `python manage.py check --settings=core.settings_test` — 0 issues.
- `makemigrations --check --dry-run` — sem mudanças pendentes.
- Grafo validado e `migrate` aplicado em banco descartável (incluindo 0047/0048/10016).
- Suítes: `tests.test_estrutura_igrejas tests.test_estrutura_igrejas_integracao tests.test_jornada_estrutura_igreja tests.test_jornada_estrutura_igreja_real tests.test_jornada_secretaria_real` — 69 OK.

## Validação pós-deploy (quando autorizado)

- [ ] Versão exibida corresponde a v1.17.0.
- [ ] Entrada única da meta “Organize a estrutura da sua igreja” em Configurações do Ministério / Gerenciar Igrejas.
- [ ] Abertura da Secretaria no contexto autorizado (Sede/Independente) e exibição da “Jornada da Secretaria”; sem acesso indevido onde não há permissão.
- [ ] Ausência de erro de coluna (`permite_congregacao_vinculo_direto_sede` / `jornada_estrutura_organizada_em` / `jornadasecretariaprogresso`).
- [ ] Conferência sem criar cadastros fictícios.

## Rollback

Somente conforme plano aprovado. Não improvisar `--fake`/correção manual sem diagnóstico.
