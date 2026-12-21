# Deploy & Release Guide — GereIgreja v1.18.0 (CANDIDATA)

> **NÃO EXECUTAR** sem autorização explícita. Este documento é planejamento. Nenhuma etapa produtiva foi executada.

## 1. Identificação (diferenciar claramente)
- **Versão:** v1.18.0 (**minor**)
- **Data de preparação:** 21/12/2026
- **Data efetiva de publicação:** A CONFIRMAR (somente após deploy autorizado + homologação pós-publicação)
- **SHA funcional homologado (base desta preparação):** `1b78e9c0aa901afd6e03db43c462f9219fd22c6f` (master, PRs #11/#16 merged)
- **SHA final da release:** A DEFINIR (deverá conter também o CHANGELOG da v1.18.0 e a preparação documental integrada; `1b78e9c` é exclusivamente o SHA funcional homologado, não pode ser o SHA final da v1.18.0)
- **SHA efetivamente publicado:** A CONFIRMAR no momento do deploy (registrar SHA/tag/release reais)

## 2. Contexto confirmado
- **Produção (Render, confirmado pelo admin/Render):** serviço `gereigreja`, branch `master`, SHA ativo `2a77903aab1f690e3baf55b718d21e4874ee6c18` (v1.17.0, atualização live 17/12/2026 16:06 BRT). AutoDeploy: desativado. Previews: desativados.
- **Build (Render):** `pip install -r requirements.txt && python manage.py migrate --check && python manage.py collectstatic --no-input`
- **Start:** `gunicorn core.wsgi:application`
- **Cron (Render, separado):** branch `hotfix/render-cron-igreja-filter`, SHA `08e4cf25d81be0ab815650f766d4ee32d6d3d4bb` (não toca Ministerio/campos 0049; pausar/confirmar na janela por prudência).
- **Delta candidato:** 5 commits / 10 arquivos. Migrations: `configuracao.0049_ministerio_jornada_identificacao_implantacao`, `configuracao.0050_jornada_implantacao_db_defaults` (depende 0049).

## 3. Pré-requisitos obrigatórios (GO/NO-GO)
- [ ] Autorização explícita do administrador para migrations + deploy.
- [ ] Confirmar alvo exato do banco (instância/host/db/ambiente esperado) e que NÃO é ambiente errado. Não usar credenciais em logs.
- [ ] Confirmar estado real das migrations no banco produtivo (0049/0050) antes de agir. Não presumir.
- [ ] **Backup atualizado imediatamente antes** + **restore comprovado em ambiente isolado** (ver seção 5). RPO/RTO definidos. Dados reais protegidos.
- [ ] Janela de manutenção comunicada; cadastros/gravações incompatíveis bloqueados efetivamente (web; cron/outros escritores pausados/confirmados), coordenados com o backup final conforme RPO aprovado (sem presumir cobertura de gravações pós-backup).
- [ ] Plano de rollback revisado (Rollback-Release-v1.18.0.md).
- [ ] CI verde no SHA candidato/final aprovado.
- [ ] Mecanismo de execução de migrations confirmado (seção 4).

## 4. Migrations — caminho real/seguro (Render) — PENDÊNCIAS OPERACIONAIS

### 4.1 Restrição confirmada
O build do Render executa `migrate --check`. Portanto o deploy web do código candidato **falhará** se 0049/0050 estiverem pendentes no banco alvo. As migrations 0049/0050 precisam estar aplicadas no banco alvo **antes** de promover o deploy web do SHA final.

### 4.2 Mecanismos disponíveis/considerados (sem criar serviços/jobs; sem alteração Render)
| Mecanismo | Pode usar código candidato? | Pode atingir DB alvo? | Status |
|---|---|---|---|
| Render Manual Deploy (web) | Sim (seleciona commit) | Sim (env do serviço) | **NÃO serve para aplicar migration antes**: build roda `migrate --check` e falha com migration pendente. Só serve após migrations já aplicadas. |
| Render Shell (web service) | **Não** (roda imagem/código já deployado = SHA 2a77903 atual) | Sim (env do serviço) | **NÃO serve** para rodar migration 0049/0050 do código candidato; serviria só para inspeção read-only no código atual (com cautela). |
| Render Cron Job existente | Não (branch/SHA próprio) | Mesmo DB/env | **NÃO usar** (branch diferente; não é mecanismo de migration). |
| One-off job / job novo no Render | Possível em tese | Possível | **NÃO confirmado / NÃO criar** (restrição desta etapa). |
| Sessão de operador autorizada fora do Render (máquina controlada) com código candidato + acesso de rede ao DB + credencial segura | Sim (checkout do SHA final) | Somente se rede/credencial permitirem | **Candidato viável, mas NÃO confirmado** (depende de acesso de rede ao DB produtivo, política de acesso e mecanismo seguro de credencial). |

**Conclusão operacional:** não há mecanismo confirmado no Render atual que aplique migrations do *código candidato* antes do deploy web sem alterar build/serviços. É necessário confirmar um dos caminhos abaixo antes da janela.

### 4.3 Caminho proposto (a confirmar; execução só com autorização)
**Opção preferencial (mínima mudança de infra, exige confirmação):** sessão de operador autorizada, em máquina controlada, sem expor credenciais:
1. **Código candidato:** `git fetch` e `git checkout --detach <SHA-FINAL-DA-RELEASE>` (confirmar `git rev-parse HEAD` == SHA final aprovado). Working tree limpo; sem alterar código.
2. **Credencial segura:** fornecer `DATABASE_URL`/variáveis DB apenas via mecanismo seguro aprovado (ex.: secret manager/variável de ambiente injetada na sessão autorizada). **Nunca** ler `.env` do repo, nunca colar credencial em comando/log/chat.
3. **Seleção inequívoca do DB alvo:** antes de qualquer migrate, validar identidade do banco (read-only) contra valores confirmados pelo admin/Render: host/dbname/user/engine esperados, e fingerprint de schema (ex.: `SELECT current_database(), current_user, inet_server_addr(), inet_server_port();` e conferência de tabelas/migrations conhecidas). Se qualquer valor divergir: **PARAR**.
4. **Confirmar estado de migrations (read-only):** `python manage.py showmigrations configuracao` (settings de produção/ambiente seguro) e registrar resultado. Confirmar presença/ausência de 0049/0050.
5. **Verificar plano exato:** `python manage.py migrate --plan` (ou `sqlmigrate configuracao 0049/0050` para revisão) — capturar saída. Confirmar que só 0049/0050 pendentes (ou o esperado).
6. **Bloquear escritores incompatíveis antes:** colocar web em manutenção/bloquear cadastros (mecanismo a confirmar no Render/plano) e pausar cron. Confirmar ausência de writers.
7. **Aplicar:** `python manage.py migrate configuracao 0050` (aplica 0049+0050 conforme grafo). Capturar saída/exit code.
8. **Verificar pós-aplicação:** `showmigrations configuracao` (0049/0050 marcadas); consulta read-only PG: `jornada_implantacao_funcao/conduz` NOT NULL com default `''` em `information_schema.columns`; confirmar `django_migrations` contém 0049/0050.
9. **Só então** deploy manual do SHA final no Render (build fará `migrate --check` e passará).

**Alternativa (exige alteração autorizada no Render — NÃO autorizada agora):** janela com build command temporário ajustado para `migrate` (não `--check`) apenas no deploy controlado, depois restaurar. Só com autorização explícita e plano de reversão do build command.

### 4.4 Controles obrigatórios
- **Banco errado:** proibir execução se identidade do alvo não bater 100% com o confirmado; nunca reutilizar `DATABASE_URL` não verificado.
- **Locks/interrupção segura:** executar em janela; monitorar locks/atividade no PG (read-only, por operador DBA autorizado). Se lock longo/bloqueio inesperado: interromper de forma segura (cancelar statement, não kill -9 no postgres) e manter cadastros bloqueados; não reabrir.
- **Falha 0050 após 0049:** NÃO reabrir gravações; NÃO deploy; NÃO SQL manual automático; NÃO `--fake` automático. Diagnosticar/autorizar.

## 5. Backup e restore (concreto) — PENDÊNCIAS

### 5.1 "Backup operacional de 11 dias" (indicador no painel admin)
- **Origem observada (pendência):** indicador observado no painel administrativo `gereigreja.site/admin/` (não no painel Render). É necessário identificar no código a origem exata da métrica, o que ela mede e sua relação com backups recuperáveis reais (último backup íntegro/restaurável) antes de usá-la como evidência operacional.
- **Ação pré-janela:** operador autorizado captura evidência (screenshot/metadata) do indicador, identifica a origem no código e confirma relação com o último backup recuperável (timestamp, tipo, retenção, restaurabilidade).

### 5.2 Procedimento
1. **Identificar último backup recuperável:** no painel/infra autorizada, listar backups com timestamp, status, tamanho, retenção; selecionar o mais recente íntegro.
2. **Gerar backup atualizado e consistente e coordenar com o bloqueio de gravações conforme RPO aprovado:** usar mecanismo nativo/operacional aprovado para o PostgreSQL do ambiente (pg_dump/pg_basebackup/snapshot gerenciado — conforme infra real). O backup final e o bloqueio de gravações devem ser coordenados para que nenhuma gravação relevante fique fora da cobertura do RPO. **Não presumir** que backup realizado antes do bloqueio contém gravações ocorridas após o backup; definir ponto de corte (bloquear gravações -> confirmar quiescência -> backup -> validar) conforme RPO. Registrar timestamp, origem, checksum/hash do artefato, tamanho.
3. **Confirmar integridade do artefato:** checksum/hash bate; arquivo legível; teste de restore em ambiente isolado.
4. **Restaurar em ambiente devidamente isolado:** ambiente novo/descartável, sem conexão com produção, sem DNS/rotas para prod, acesso restrito. Restaurar backup.
5. **Validar:** schema/tabelas principais existem; `django_migrations` coerente; migrations até 0048 (pré-release) / estado esperado; contagens/sanity checks básicos; integridade de constraints. Não expor dados reais.
6. **Proteger dados reais:** acesso mínimo, armazenamento criptografado, sem cópia para serviços externos, retenção limitada, descarte seguro após validação.
7. **RPO/RTO (definir conforme governança; registrar):** RPO = perda máxima aceitável (ex.: desde último backup consistente); RTO = tempo para restaurar serviço. Valores finais devem ser confirmados com governança/admin — **pendência**.

## 6. Deploy (manual)
- Somente após migrations 0049/0050 aplicadas e verificadas.
- Confirmar SHA final da release (SHA que contém CHANGELOG/preparação documental integrada; **não** usar `1b78e9c`) — registrar o SHA efetivamente publicado.
- Render Manual Deploy do SHA final (AutoDeploy desativado).
- Confirmar build/start ok, versão/SHA exibidos.

## 7. Verificação pós-deploy
- Ver seção Checklist-Pos-Deploy-v1.18.0.md.
- Monitorar logs/500; confirmar cron.
- Marcar release publicada somente após confirmação.

## 8. Pendências operacionais (bloqueiam execução)
- [ ] Confirmar mecanismo real para aplicar migrations do código candidato antes do web deploy (seção 4.2).
- [ ] Confirmar acesso de rede/credencial segura para sessão de operador (se Opção 4.3).
- [ ] Confirmar identidade do banco alvo (host/db/user) e responsável por validar.
- [ ] Identificar origem do indicador "backup operacional de 11 dias" (painel admin gereigreja.site/admin/) no código e confirmar relação com backups recuperáveis reais; confirmar último backup recuperável.
- [ ] Confirmar procedimento/ferramenta de backup/restore aprovado para o Postgres gerenciado do ambiente.
- [ ] Definir RPO/RTO aprovados.
- [ ] Confirmar mecanismo de bloqueio de cadastros/web/cron na janela.
- [ ] Confirmar responsável por monitorar locks e critério de interrupção.
