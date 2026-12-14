# Deploy & Release Guide ??" GereIgreja v1.17.0

## Status

**Preparada localmente / N?O publicada.** N?o executar deploy nem migrations em produ??o sem cumprir todos os pr?-requisitos abaixo.

## Objetivo

Publicar v1.17.0 com: melhorias no cadastro de pessoas/Recep??o e tipos padr?o (Secretaria), melhorias no cadastro da igreja e login (Contas) e ?Da estrutura da igreja ? primeira ficha? (valida??o da estrutura em Configura??es do Minist?rio + Jornada da Secretaria).

## Tipo de vers?o

MINOR (1.X.0) ? novas funcionalidades e migrations de schema; sem remo??o de contrato existente.

## Commits no escopo (n?o publicados no origin/master no momento da prepara??o)

- `5434c10` feat(secretaria): melhora cadastro de pessoas e inicializa tipos padr?o
- `a560e66` feat(contas): melhora o cadastro da igreja e a tela de login
- `8a3825f` feat(jornadas): valida estrutura das igrejas e guia a Secretaria

> Antes de publicar junto, confirmar escopo e aprova??o.

## Pr?-requisitos obrigat?rios (BLOQUEADORES)

- [ ] Autoriza??o expl?cita para a a??o concreta de deploy/migration em produ??o.
- [ ] Ambiente e banco exatos confirmados (engine/host/name) ? sem ambiguidade.
- [ ] Backup atual do banco de produ??o.
- [ ] Restore comprovado.
- [ ] Plano de revers?o definido.
- [ ] Plano de migrations revisado no banco alvo (`--plan` no ambiente/banco corretos).
- [ ] PR aprovado e CI verde.

## Migrations desta release

```text
configuracao.0047_ministerio_permite_congregacao_direto_sede
configuracao.0048_ministerio_jornada_estrutura_organizada_em
secretaria.10016_jornada_secretaria_progresso
```

Depend?ncias j? versionadas: `configuracao.0046_alteracao_checkout_duravel`, `secretaria.10015_reconciliacao_igreja_geracao`. Conferir pend?ncias reais no banco alvo antes de aplicar.

## Valida??o local (realizada)

- `python manage.py check --settings=core.settings_test` ? 0 issues.
- `makemigrations --check --dry-run` ? sem mudan?as pendentes.
- Grafo validado e `migrate` aplicado em banco descart?vel (incluindo 0047/0048/10016).
- Su?tes: `tests.test_estrutura_igrejas tests.test_estrutura_igrejas_integracao tests.test_jornada_estrutura_igreja tests.test_jornada_estrutura_igreja_real tests.test_jornada_secretaria_real` ? 69 OK.

## Valida??o p?s-deploy (quando autorizado)

- [ ] Vers?o exibida corresponde a v1.17.0.
- [ ] Entrada ?nica da meta ?Organize a estrutura da sua igreja? em Configura??es do Minist?rio / Gerenciar Igrejas.
- [ ] Abertura da Secretaria no contexto autorizado (Sede/Independente) e exibi??o da ?Jornada da Secretaria?; sem acesso indevido onde n?o h? permiss?o.
- [ ] Aus?ncia de erro de coluna (`permite_congregacao_vinculo_direto_sede` / `jornada_estrutura_organizada_em` / `jornadasecretariaprogresso`).
- [ ] Confer?ncia sem criar cadastros fict?cios.

## Rollback

Somente conforme plano aprovado. N?o improvisar `--fake`/corre??o manual sem diagn?stico.
