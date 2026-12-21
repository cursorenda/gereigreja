# Release Notes — v1.17.0 (14/12/2026)

> Status: **PUBLICADA em produção (Render, serviço `gereigreja`, branch `master`)** — evidência operacional confirmada pelo administrador/Render.
> - **v1.17.0 inicial:** SHA `a4e0245` — deploy em 14/12/2026 (horário de Brasília).
> - **Atualização v1.17.0:** SHA `2a77903aab1f690e3baf55b718d21e4874ee6c18` — deploy em 17/12/2026 16:06 BRT (SHA ativo no momento da preparação da v1.18.0).
> Nota: texto original indicava "preparada localmente / NÃO publicada"; corrigido para refletir a publicação real.

## Resumo

Release minor após `v1.16.1` (`da866cf`), preparada na branch `release/v1.17.0` (PR #7), ainda não publicada no origin/master no momento da preparação.

**Escopo funcional (entregas):**
- **Cadastro de pessoas e Recepção** (Secretaria): melhora o cadastro de pessoas, o fluxo de Recepção/visitantes e inicializa tipos padrão de pessoa (`5434c10`).
- **Cadastro da igreja e login** (Contas): melhora o cadastro da igreja e a tela de login (`a560e66`).
- **Da estrutura da igreja à primeira ficha** (Jornadas): valida a estrutura das igrejas e orienta os primeiros passos na Secretaria (`8a3825f`, com ajuste de nomenclatura `d668810`).

## Destaques — Da estrutura da igreja à primeira ficha

- **Configurações do Ministério > Gerenciar Igrejas**: entrada única da meta **“Organize a estrutura da sua igreja”** (sem atalho dessa meta no painel da Secretaria). O administrador confirma a estrutura em Configurações.
- **Validação estrutural**: regras centrais para criação/mudança estrutural de igrejas (consistência de hierarquia, bloqueios, concorrência) com migrations de schema.
- **Jornada da Secretaria** (nome da experiência operacional no módulo Secretaria): para a equipe autorizada, nos contextos com acesso e quando a igreja ativa for Sede ou Independente, a Secretaria mostra o próximo passo — cadastrar a primeira pessoa ou localizar/conferir uma ficha. Abrir ficha inicia revisão; a etapa só é concluída ao confirmar “Conferi a ficha” (POST explícito, validado no servidor, idempotente). O progresso é preservado entre usuários autorizados da mesma igreja. Concluir a meta de estrutura não libera permissões.

## Migrations

```text
configuracao.0047_ministerio_permite_congregacao_direto_sede
configuracao.0048_ministerio_jornada_estrutura_organizada_em
secretaria.10016_jornada_secretaria_progresso
```

Dependências já versionadas na base: `configuracao.0046_alteracao_checkout_duravel`, `secretaria.10015_reconciliacao_igreja_geracao`.

## Validação local

- `manage.py check --settings=core.settings_test`: 0 issues.
- Grafo de migrations validado e aplicado em banco descartável (incluindo 0047/0048/10016).
- `makemigrations --check --dry-run`: sem mudanças pendentes.
- Suítes: estrutura + Jornadas = **69 testes OK** (banco de testes).

## Pendências / bloqueios para publicar

- PR + CI verde e merge pelo fluxo oficial.
- Autorização explícita para deploy/migrations em produção.
- Ambiente/banco exatos confirmados; backup atual; restore comprovado; plano de reversão.
- Plano de migrations conferido no banco alvo antes de aplicar.
- Smoke pós-deploy sem cadastros fictícios.
