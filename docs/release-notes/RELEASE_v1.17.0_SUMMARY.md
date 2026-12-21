# Resumo da Release v1.17.0

- **Versão:** v1.17.0 (minor)
- **Data:** 14/12/2026
- **Status:** **PUBLICADA em produção (Render, `gereigreja`/master)** — evidência operacional confirmada.
  - v1.17.0 inicial: SHA `a4e0245`, deploy 14/12/2026 (horário de Brasília).
  - Atualização v1.17.0: SHA `2a77903aab1f690e3baf55b718d21e4874ee6c18`, deploy 17/12/2026 16:06 BRT (SHA ativo na preparação da v1.18.0).
  - Nota: resumo anterior indicava "preparada localmente / não publicada"; corrigido.
- **Base:** `master` após `da866cf` (v1.16.1), preparada na branch `release/v1.17.0` (PR #7).
- **Escopo funcional:** cadastro de pessoas e Recepção, cadastro da igreja e login, e Jornadas (Da estrutura da igreja à primeira ficha).

## Entregas por escopo

1. **Secretaria — cadastro de pessoas e Recepção** (`5434c10`): melhora o cadastro de pessoas, fluxo de Recepção/visitantes e tipos padrão.
2. **Contas — cadastro da igreja e login** (`a560e66`): melhora o cadastro da igreja e a tela de login.
3. **Jornadas — Da estrutura da igreja à primeira ficha** (`8a3825f`, `d668810`): valida estrutura em Configurações do Ministério e orienta a Jornada da Secretaria.

## Nomeação (Jornadas)

- **“Organize a estrutura da sua igreja”**: meta/cartão em Configurações do Ministério > Gerenciar Igrejas (entrada única).
- **“Jornada da Secretaria”**: experiência operacional no módulo Secretaria (contextos autorizados; igreja ativa Sede/Independente). Concluir a meta de estrutura não libera permissões.

## Migrations

- `configuracao.0047_ministerio_permite_congregacao_direto_sede`
- `configuracao.0048_ministerio_jornada_estrutura_organizada_em`
- `secretaria.10016_jornada_secretaria_progresso`

## Validação

- check Django OK; grafo de migrations OK; migrate em DB descartável OK; 69 testes OK (estrutura/Jornadas).

## Bloqueios de publicação

- Deploy/migrations em produção exigem autorização explícita + ambiente/banco exatos + backup atual + restore comprovado + plano de reversão.
