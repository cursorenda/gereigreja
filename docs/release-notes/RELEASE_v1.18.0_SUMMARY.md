# Resumo da Release v1.18.0

- **Versão:** v1.18.0 (minor, candidata / NÃO publicada)
- **Data de preparação:** 21/12/2026
- **Data efetiva de publicação:** a confirmar
- **SHA funcional homologado (base):** `1b78e9c0aa901afd6e03db43c462f9219fd22c6f` (master)
- **SHA final da release:** a definir (deve conter CHANGELOG v1.18.0 + preparação documental integrada; `1b78e9c` = apenas SHA funcional homologado)
- **SHA efetivamente publicado:** a confirmar
- **Base produtiva confirmada:** `2a77903aab1f690e3baf55b718d21e4874ee6c18` (v1.17.0, Render gereigreja/master, live 17/12/2026 16:06 BRT)
- **Delta:** 5 commits / 10 arquivos / migrations `configuracao.0049`, `configuracao.0050`
- **PRs:** #11, #16 (merged). **Issue:** #10 (aberta até homologação pós-publicação).

## Escopo
- Jornada Independente: identificação da implantação (função/conduz, voluntária/informativa), autoria/data, confirmação segura em conflito.
- Correção: 0050 restaura default persistente no PostgreSQL para colunas NOT NULL da 0049 (compatibilidade cadastro/rollback).

## Riscos principais
- Janela 0049->0050 (cadastro de Ministério quebra se 0050 não aplicada). Exige janela controlada e bloqueio de gravações.
- Sem backup/restore comprovado = NO-GO.

## Status
- Técnica/homologação local: GO condicionado.
- Publicação produtiva: **NO-GO até** pré-requisitos operacionais, autorização explícita, deploy manual e smoke pós-deploy.
