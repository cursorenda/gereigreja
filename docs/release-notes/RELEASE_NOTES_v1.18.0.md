# Release Notes — v1.18.0 (preparação 21/12/2026)

> Status: **CANDIDATA / NÃO PUBLICADA**. Release **minor**. Deploy e migrations de produção dependem de autorização explícita e pré-requisitos operacionais.

## Identificação
- **Versão:** v1.18.0 (minor)
- **Data de preparação:** 21/12/2026
- **Data efetiva de publicação:** a confirmar (somente após deploy autorizado e homologação pós-publicação)
- **SHA funcional homologado (base desta preparação):** `1b78e9c0aa901afd6e03db43c462f9219fd22c6f` (master)
- **SHA final da release:** a definir (deverá conter também o CHANGELOG da v1.18.0 e a preparação documental integrada; `1b78e9c` é exclusivamente o SHA funcional homologado)
- **SHA efetivamente publicado:** a confirmar no momento do deploy
- **Base produtiva confirmada:** `2a77903aab1f690e3baf55b718d21e4874ee6c18` (v1.17.0, Render `gereigreja`/master, live 17/12/2026 16:06 BRT)
- **Delta:** 5 commits / 10 arquivos / migrations `configuracao.0049` e `configuracao.0050`
- **PRs:** #11, #16 (merged). **Issue:** #10 (aberta até homologação pós-publicação).

## A. Benefícios para usuários
- **Mais clareza na implantação:** passo opcional e informativo para identificar quem está conduzindo a implantação da igreja (função declarada e se conduz a implantação), com registro de autoria e data. Não comprova autoridade pastoral.
- **Segurança ao revisar informações:** evita perda silenciosa quando duas pessoas salvam ao mesmo tempo. Quando a versão ficou desatualizada por alteração mais recente que o usuário não viu, o sistema pede nova revisão antes de salvar (não substitui automaticamente). Em caso de substituição por outro administrador/declaração sem autor identificado, exige confirmação explícita. A resposta do usuário é preservada para reenviar sem retrabalho.
- **Orientação para participação de colaboradores:** após registrar, o sistema orienta convidar colaboradores pelo fluxo normal de acessos.
- **Sem concessão automática de permissões:** a identificação não altera permissões nem acessos.
- **Confiabilidade do cadastro:** correção que evita falha no cadastro de nova igreja/ministério durante a janela de atualização/rollback do schema desta release.

## B. Informações técnicas internas
- PR #11 (`03851c5`, `0e9146d`, merge `5f4d6df`): campos `jornada_implantacao_*` no `Ministerio`; UI/POST em `configuracao/jornadas/estrutura_igreja`; confirmação de substituição com `jornada_implantacao_versao_vista` (`jornada_implantacao_atualizada_em`); preservação de rascunho em conflito; testes.
- PR #16 (`624db66`, merge `1b78e9c`): adiciona `db_default=''` para `jornada_implantacao_funcao/conduz` + migration 0050 (AlterField) para manter default persistente no PostgreSQL; regressão SQL "insert omitindo campos" e inclusão no CI.
- 0049 permanece imutável; 0050 é corretiva incremental.
- Distinção de concorrência (comportamento homologado): (1) versão vista desatualizada por alteração mais recente não vista → bloqueia e exige nova revisão (não substitui); (2) mesma versão mas registro existente de outro administrador/sem autor → exige confirmação explícita para substituir.

## C. Migrations e pré-requisitos
```text
configuracao.0049_ministerio_jornada_identificacao_implantacao
configuracao.0050_jornada_implantacao_db_defaults  (depende de 0049)
```
- Aplicar 0049 e 0050 na mesma janela controlada antes de reabrir cadastros/gravações.
- Confirmar estado real das migrations no banco alvo antes de qualquer ação (não presumir 0049 ausente/presente).
- Não presumir transação única do `migrate` para a janela operacional.
- Pré-requisitos: backup atual + restore comprovado em ambiente isolado, alvo de banco confirmado, janela de manutenção, bloqueio efetivo de gravações incompatíveis (web/cron/outros escritores), plano de rollback.

## D. Evidências de homologação (não produção)
- CI PR #16 run 50839854400 (SUCCESS): 134 testes, 133 aprovados, 1 skip Playwright preexistente.
- PG real descartável P3.13 (RUN_ID 6644928f0fc7, regularizado): 29 testes OK (3 regressão 0050 + 4 concorrência real PR #11 + 22 identidade implantação).
- SQLite: 101 testes OK (71 jornada/estrutura/0050 + 30 contas/permissões/login).
- Homologação visual PR #11 (Playwright, sandbox descartável) preservada.
- Cenários A-E compatibilidade/rollback aprovados em PG descartável, incluindo cadastro real C/E.
- **Não substitui smoke/homologação pós-deploy em produção.**

## E. Restrições operacionais conhecidas
- Janela 0049->0050: se 0049 aplicada e 0050 falhar, inserts de `Ministerio` por código antigo falham (NOT NULL sem default). Manter cadastros bloqueados; não SQL/--fake automático; diagnóstico + autorização específica.
- Cron Render (SHA `08e4cf25d81be0ab815650f766d4ee32d6d3d4bb`, branch separada) não cria Ministério e não toca campos 0049; baixo risco direto, mas pausar/confirmar durante janela por prudência.
- `migrate --check` no build do Render exige que migrations pendentes sejam aplicadas antes do deploy do web service (ver runbook).
- Issue #10 permanece aberta até homologação pós-publicação.
