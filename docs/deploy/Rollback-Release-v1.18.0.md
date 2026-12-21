# Rollback / Contingência — v1.18.0 (NÃO EXECUTAR)

> Baseado no SHA produtivo confirmado `2a77903aab1f690e3baf55b718d21e4874ee6c18` e no SHA funcional homologado `1b78e9c0aa901afd6e03db43c462f9219fd22c6f` (somente referência funcional; não é SHA final da v1.18.0). O SHA final da release/rollback deve ser confirmado no momento da execução.

## Estados e ações
| Estado | Ação | Dados Jornada |
|---|---|---|
| A. 0049 falhou | Parar, manter bloqueio, diagnosticar. Sem SQL/--fake auto. Sem deploy. | n/a |
| B. 0049 aplicada, 0050 falhou | **Bloquear cadastros/gravações imediatamente**. NÃO reabrir. NÃO SQL/--fake automático. Diagnóstico + autorização específica. Código 2a77903 NÃO é seguro para cadastro sem default da 0050. | preservar |
| C. 0049+0050 aplicadas, build/deploy falha | Manter schema (seguro com defaults), corrigir deploy; rollback de código para `2a77903` aceitável. | preservar |
| D. 0049+0050 aplicadas, regressão pós-deploy | Rollback de código para SHA `2a77903aab1f690e3baf55b718d21e4874ee6c18` (autorizado). Não remover colunas/dados. | preservar |

## Regras
- Nunca executar SQL manual ou `--fake` sem diagnóstico e autorização específica.
- Não reabrir gravações enquanto 0050 estiver pendente/falha após 0049 aplicada.
- Priorizar integridade de dados e auditoria; não remover dados novos da Jornada.
- Registrar SHA efetivamente publicado e SHA de rollback usado.
