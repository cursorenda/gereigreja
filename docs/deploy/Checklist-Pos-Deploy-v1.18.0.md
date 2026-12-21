# Checklist Pós-Deploy — v1.18.0

## Antes de marcar como publicada
- [ ] Confirmar SHA efetivamente publicado == SHA final aprovado (SHA que contém CHANGELOG/preparação documental integrada; `1b78e9c` não é SHA final).
- [ ] Data efetiva de publicação registrada.

## Produção (sem dados fictícios)
- [ ] Versão/SHA exibidos = release aprovada (v1.18.0 / SHA final).
- [ ] Login OK.
- [ ] Configurações do Ministério abre.
- [ ] Jornada Independente > Identidade da implantação carrega sem 500.
- [ ] Fluxo de convites/acessos abre (não alterar permissões reais sem necessidade).
- [ ] Logs sem erro recorrente 500; cron monitorado.

## Homologação isolada (autorizada, dados sintéticos; NÃO repetir em produção)
- [ ] Cadastro de igreja/ministério (confirmar defaults 0049/0050).
- [ ] Registrar identificação da implantação (função+conduz), ver autoria/data.
- [ ] Conflito de versão desatualizada: aviso + exige nova revisão (NÃO substitui) + resposta preservada.
- [ ] Substituição por outro admin/sem autor (mesma versão): confirmação explícita exigida.
- [ ] Rollback simulado de código com schema 0050 (cadastro continua ok) — apenas em ambiente isolado.
- [ ] Testes destrutivos/concorrência/cadastros sintéticos pertencem à homologação isolada; **não repetir na produção** apenas para validar a publicação.

## Pós-publicação
- [ ] Comunicação publicada somente após homologação.
- [ ] Issue #10 fechada somente após homologação pós-publicação.
