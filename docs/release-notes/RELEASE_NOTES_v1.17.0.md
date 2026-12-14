# Release Notes ??" v1.17.0 (14/12/2026)

> Status: **preparada localmente / N?O publicada**. Deploy e migrations de produ??o dependem de autoriza??o expl?cita e pr?-requisitos.

## Resumo

Release minor que re?ne 5 commits da branch de release ap?s `v1.16.1` (`da866cf`) (3 commits de funcionalidade + prepara??o de release + ajuste de nomenclatura), ainda n?o publicados no origin/master no momento da prepara??o.

**Escopo funcional:** cadastro de pessoas e Recep??o, cadastro da igreja e login, e Jornadas (Da estrutura da igreja ? primeira ficha).

- `5434c10` ??" feat(secretaria): melhora cadastro de pessoas e inicializa tipos padr?o (cadastro de pessoas e Recep??o)
- `a560e66` ??" feat(contas): melhora o cadastro da igreja e a tela de login
- `8a3825f` ??" feat(jornadas): valida estrutura das igrejas e guia a Secretaria

## Destaques ? Da estrutura da igreja ? primeira ficha

- **Configura??es do Minist?rio > Gerenciar Igrejas**: entrada ?nica da meta **?Organize a estrutura da sua igreja?** (sem atalho dessa meta no painel da Secretaria). O administrador confirma a estrutura em Configura??es.
- **Valida??o estrutural**: regras centrais para cria??o/mudan?a estrutural de igrejas (consist?ncia de hierarquia, bloqueios, concorr?ncia) com migrations de schema.
- **Jornada da Secretaria** (nome da experi?ncia operacional no m?dulo Secretaria): para a equipe autorizada, nos contextos com acesso e quando a igreja ativa for Sede ou Independente, a Secretaria mostra o pr?ximo passo ? cadastrar a primeira pessoa ou localizar/conferir uma ficha. Abrir ficha inicia revis?o; a etapa s? ? conclu?da ao confirmar ?Conferi a ficha? (POST expl?cito, validado no servidor, idempotente). O progresso ? preservado entre usu?rios autorizados da mesma igreja. Concluir a meta de estrutura n?o libera permiss?es.

## Migrations

```text
configuracao.0047_ministerio_permite_congregacao_direto_sede
configuracao.0048_ministerio_jornada_estrutura_organizada_em
secretaria.10016_jornada_secretaria_progresso
```

Depend?ncias j? versionadas na base: `configuracao.0046_alteracao_checkout_duravel`, `secretaria.10015_reconciliacao_igreja_geracao`.

## Valida??o local

- `manage.py check --settings=core.settings_test`: 0 issues.
- Grafo de migrations validado e aplicado em banco descart?vel (incluindo 0047/0048/10016).
- `makemigrations --check --dry-run`: sem mudan?as pendentes.
- Su?tes: estrutura + Jornadas = **69 testes OK** (banco de testes).

## Pend?ncias / bloqueios para publicar

- PR + CI verde e merge pelo fluxo oficial.
- Autoriza??o expl?cita para deploy/migrations em produ??o.
- Ambiente/banco exatos confirmados; backup atual; restore comprovado; plano de revers?o.
- Plano de migrations conferido no banco alvo antes de aplicar.
- Smoke p?s-deploy sem cadastros fict?cios.
