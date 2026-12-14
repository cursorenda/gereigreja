# Resumo da Release v1.17.0

- **Vers?o:** v1.17.0 (minor)
- **Data de prepara??o:** 14/12/2026
- **Status:** preparada localmente; **n?o publicada/n?o deployada**
- **Base:** `master` ap?s `da866cf` (v1.16.1), incluindo 5 commits na branch de release (3 de funcionalidade + prepara??o de release + ajuste de nomenclatura), n?o publicados no origin/master no momento da prepara??o.
- **Escopo funcional:** cadastro de pessoas e Recep??o, cadastro da igreja e login, e Jornadas (Da estrutura da igreja ? primeira ficha).

## Commits no escopo

1. `5434c10` ? feat(secretaria): melhora cadastro de pessoas e inicializa tipos padr?o (cadastro de pessoas e Recep??o)
2. `a560e66` ? feat(contas): melhora o cadastro da igreja e a tela de login
3. `8a3825f` ? feat(jornadas): valida estrutura das igrejas e guia a Secretaria

## Nomea??o (Jornadas)

- **?Organize a estrutura da sua igreja?**: meta/cart?o em Configura??es do Minist?rio > Gerenciar Igrejas (entrada ?nica).
- **?Jornada da Secretaria?**: experi?ncia operacional no m?dulo Secretaria (contextos autorizados; igreja ativa Sede/Independente). Concluir a meta de estrutura n?o libera permiss?es.

## Migrations

- `configuracao.0047_ministerio_permite_congregacao_direto_sede`
- `configuracao.0048_ministerio_jornada_estrutura_organizada_em`
- `secretaria.10016_jornada_secretaria_progresso`

## Valida??o

- check Django OK; grafo de migrations OK; migrate em DB descart?vel OK; 69 testes OK (estrutura/Jornadas).

## Bloqueios de publica??o

- Sem `gh` autenticado para abrir issue/PR automaticamente.
- Deploy/migrations em produ??o exigem autoriza??o expl?cita + ambiente/banco exatos + backup atual + restore comprovado + plano de revers?o.
