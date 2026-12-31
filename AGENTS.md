# Regras obrigatórias para agentes no GereIgreja

Este arquivo define regras operacionais obrigatórias para agentes de IA, automações e assistentes que atuem no repositório GereIgreja.

As regras abaixo existem para evitar ações ambíguas, acesso indevido a ambientes, uso incorreto de settings, alterações sem contexto documental e mudanças que contradigam a arquitetura vigente.

## 1. Princípio geral

Toda ação deve ser:

- local por padrão;
- explícita quanto ao ambiente;
- limitada ao escopo pedido;
- coerente com a documentação canônica;
- reversível quando possível;
- auditável;
- segura para dados e infraestrutura.

Nunca ampliar o escopo apenas porque uma alteração relacionada parece conveniente.

## 2. Autoridade documental

Antes de alterar código, configuração, documentação ou operação, consulte a documentação oficial aplicável.

Ordem de referência:

```text
docs/00-Guia-de-Documentacao.md
→ define onde e como documentar

docs/INDEX.md
→ define o mapa global de famílias e autoridades

README.md da família
→ define escopo e fronteiras locais

documento canônico do domínio
→ define a regra vigente

release notes / changelog / relatórios / auditorias
→ registram histórico e evidências
```

Registros históricos não substituem documentação normativa vigente.

Se código e documentação canônica divergirem:

```text
PARAR
→ reportar a divergência
→ não assumir silenciosamente qual lado está correto
```

## 3. Regra documental

Princípio obrigatório:

> **Evoluir antes de criar. Consolidar antes de duplicar. Criar somente diante de uma lacuna demonstrável.**

Antes de criar novo `.md`:

1. procurar documento existente;
2. avaliar se uma seção pode ser atualizada;
3. verificar se há documento canônico do domínio;
4. verificar se o conteúdo pertence a outra família;
5. criar novo arquivo somente se houver lifecycle e autoridade próprios.

Não criar documentos para preencher sequência numérica.

## 4. Ambiente seguro por padrão

- Toda operação é local por padrão.
- Nunca leia, carregue, copie, exiba ou utilize o arquivo `.env`.
- Nunca revele credenciais, tokens, secrets ou chaves.
- Nunca conecte a PostgreSQL remoto, Supabase ou outro banco remoto sem autorização explícita do usuário para aquela operação.
- Nunca trate pedidos genéricos como autorização para produção.
- Ambiente, settings ou banco ambíguo significa **parar e pedir confirmação**.
- Não inferir ambiente correto pela ausência de `--settings`.

## 5. Settings obrigatórios

Use:

```text
core.settings_local
→ desenvolvimento e comandos locais

core.settings_test
→ testes Django

core.settings_test_migrations
→ testes reais de migrations
```

Não use:

```text
core.settings
```

em comandos locais.

Esse módulo permanece reservado ao fluxo produtivo legado enquanto a separação de ambientes não estiver formalmente concluída.

## 6. Banco de dados

Antes de qualquer comando que possa acessar ou alterar banco:

1. identificar o settings;
2. identificar o ENGINE;
3. identificar o NAME/host alvo;
4. confirmar se é local, teste ou produção;
5. interromper se houver ambiguidade.

Nunca usar `.env` para descobrir credenciais de produção.

Prefira inspecionar somente:

- código versionado;
- nomes de variáveis;
- settings locais/teste;
- documentação de infraestrutura.

## 7. Migrations

Não execute migrations durante tarefas locais comuns.

Comandos como:

```text
migrate
makemigrations
showmigrations
sqlmigrate
```

devem ser tratados conforme seu efeito e ambiente.

Antes de qualquer operação de migration com potencial de escrita:

- confirmar o banco alvo;
- confirmar o settings;
- confirmar escopo;
- avaliar impacto;
- verificar documentação relevante;
- preservar backup quando aplicável.

**Banco descartável/local isolado (CI ou desenvolvimento com dados sintéticos):** permitido aplicar migrations para validação quando o alvo for inequivocamente descartável/local, sem dados produtivos, com settings de teste/migrations adequado e sem contornar guardas de segurança (ex.: P3.13). Isso é distinto de **restauração operacional isolada com dados reais protegidos** (que exige autorização, ambiente controlado e tratamento de dados sensíveis). Não autoriza produção.

**Verificações de compatibilidade estrutural:** em CI, `makemigrations --check --dry-run` e testes de migration só contam como prova estrutural quando executados com migrations efetivamente habilitadas (ex.: `core.settings_test_migrations`/ambiente equivalente). Não apresentar teste com migrations desabilitadas como prova de compatibilidade.

Para produção, exigir:

```text
autorização explícita
+
ambiente inequívoco
+
backup atual
+
restore comprovado
+
plano da migration
+
alvo exato
```

Nunca executar `--fake` automaticamente.

Nunca corrigir uma migration falha de forma improvisada sem primeiro identificar a causa.

## 8. Testes

Use:

```text
python manage.py test --settings=core.settings_test
```

ou a estratégia documentada em:

```text
docs/desenvolvimento/Como-Rodar-Testes.md
```

Quando pytest for aplicável, usar a configuração oficial do projeto.

Não utilizar testes como justificativa para acessar produção.

Não executar migrations reais apenas porque uma suíte falhou.

## 9. Produção

Nenhuma operação produtiva pode ser inferida implicitamente.

Produção exige autorização explícita para a ação concreta.

São exemplos de ações que exigem confirmação inequívoca:

- migrations;
- alterações de dados;
- deploy;
- rollback;
- restauração de backup;
- rotação de secrets;
- acesso a banco remoto;
- alteração de infraestrutura;
- execução de comandos destrutivos.

Se o pedido disser apenas:

```text
rode
corrija
teste
verifique
aplique
```

isso **não** equivale a autorização para produção.

### 9.1 Autorização de Janela Delimitada (exceção controlada)

Para reduzir microconfirmações redundantes sem enfraquecer a segurança, o administrador pode conceder **uma autorização delimitada por janela/release**, válida apenas quando todos os campos abaixo estiverem explícitos:

- objetivo e tipo de ato (commit / PR / merge / release / deploy / backup / restore / migration);
- SHA(s) ou branch/artefato permitido(s);
- alvo exato (repo/serviço/projeto/banco/host/ambiente);
- escopo permitido e escopo proibido;
- prazo/janela;
- responsável;
- critérios de interrupção (stop conditions);
- plano de rollback/contingência quando aplicável.

**Para autorização de criação de commits:** registrar SHA de base, branch e arquivos permitidos antes do commit; registrar o SHA resultante após o commit.

Dentro dessa janela, o agente pode executar **sem nova microconfirmação** apenas os passos **pré-aprovados, não destrutivos e dentro do escopo** (ex.: inspeções, testes locais, checks, coleta de evidências, preparação de PR/diff, verificação de SHA/estado). Não repetir confirmação da **mesma ação concreta** já expressamente aprovada quando alvo, SHA, escopo, prazo e condições continuam válidos e a política permite.

**Sempre exigir autorização explícita** para produção, migrations, deploy, restore produtivo e operações destrutivas. Quando essas ações já estiverem incluídas na janela, não exigir repetição da confirmação da mesma ação se alvo/SHA/escopo/prazo/condições permanecerem válidos; exigir **nova autorização** antes de qualquer desvio.

**Interromper imediatamente** quando houver: SHA/alvo/escopo diferente do autorizado; ambiente/banco ambíguo; CI/check falho; dump/restore/hash divergente; migration fora da lista; conflito inesperado; erro não previsto; evidência inconsistente.

Esta autorização é **temporária, delimitada e auditável**. Não cria permissão genérica, permanente ou implícita para produção/destruição.

## 10. Multi-tenancy e isolamento

O GereIgreja é multi-tenant.

Qualquer alteração que toque dados, permissões ou consultas deve considerar explicitamente:

```text
usuário
igreja ativa
igreja_id
ministério
escopo permitido
```

Ocultar informação no frontend não constitui segurança.

Validação de escopo deve existir no backend.

Nunca remover filtros de tenant apenas para “fazer funcionar”.

## 11. Segurança

Ao alterar autenticação, autorização, permissões, sessão, middleware, decorators, APIs ou escopo de tenant, consultar:

```text
docs/frameworks/02-GAF-GereIgreja-Authentication-Framework.md
docs/frameworks/03-GSF-GereIgreja-Security-Framework.md
docs/seguranca/
```

Princípios distintos:

```text
Autenticação
→ quem é o usuário

Autorização
→ o que pode fazer

Tenant
→ sobre quais dados pode operar
```

Não misturar esses conceitos.

## 12. Arquitetura

Mudanças estruturais devem consultar:

```text
docs/arquitetura/
```

Quando a alteração envolver decisão com alternativas relevantes e consequências duradouras, avaliar criação ou atualização de ADR em:

```text
docs/adr/
```

Não usar ADR para descrever simplesmente o estado atual.

## 13. Backend

Para implementação Django, consultar:

```text
docs/backend/
```

Não recriar padrões locais de:

- Models;
- Services;
- Selectors;
- Managers;
- Views;
- Forms;
- Validators;
- Permissions;
- Middlewares;
- Signals;
- Tasks;
- Logging;
- Exceptions;
- Testing;
- Code Standards;

quando já houver documento canônico.

## 14. Frontend e Design System

Consultar:

```text
docs/frontend/
docs/design-system/
```

Separação:

```text
design-system/
→ o que a interface deve parecer

frontend/
→ como implementar
```

Não recriar antigas famílias:

```text
docs/design/
docs/ui/
docs/templates/
```

## 15. APIs

Mudanças de contrato, endpoint, payload, autenticação, versionamento, webhook ou erro de API devem consultar:

```text
docs/api/
```

Não inventar endpoints ou capacidades que não existam.

## 16. Infraestrutura, Operações e Deploy

Separação obrigatória:

```text
docs/infraestrutura/
→ plataforma e ambiente

docs/operacoes/
→ operação recorrente e runbooks

docs/deploy/
→ publicação e implantação

docs/qualidade/
→ critérios de validação
```

Não mover procedimento de um domínio para outro apenas por proximidade temática.

## 17. Inteligência Artificial

Para mudanças relacionadas a IA, consultar:

```text
docs/ai/
```

A família GAI possui baseline:

```text
GAI-01 ... GAI-35
```

Estado:

```text
GAI Framework 1.0
FREEZE ESTRUTURAL
```

Não criar `GAI-36+` sem Gap Analysis formal.

## 18. Famílias em consolidação

### `docs/governanca/`

Válida, mas em consolidação.

Documentos técnicos antigos podem ter sido superados por Backend, Arquitetura, Segurança, Qualidade ou GDF.

Não assumir que um padrão antigo em `governanca/` é a autoridade atual sem comparar com as famílias canônicas.

### `docs/sistema/`

Família transitória.

```text
NOVOS DOCUMENTOS: NÃO
```

Conteúdo existente pode servir como fonte histórica para consolidação, mas não deve ser tratado como destino padrão.

## 19. Arquivos legados e referências antigas

Não renomear, mover ou excluir documento legado automaticamente.

Fluxo obrigatório:

```text
identificar
→ comparar
→ extrair conteúdo válido
→ atualizar fonte canônica
→ corrigir referências
→ classificar residual
→ arquivar/remover
```

Releases e changelogs podem preservar caminhos históricos.

Não “corrigir” história apagando referências que eram verdadeiras na época.

## 20. Alterações de código

Antes de alterar:

- entender a finalidade do arquivo;
- verificar padrão do domínio;
- localizar testes relacionados;
- verificar impactos de permissão e tenant;
- evitar refatoração não solicitada;
- não ampliar a mudança por conveniência.

Depois de alterar:

- executar validações compatíveis com o escopo;
- não acessar produção;
- verificar `git diff`;
- verificar inconsistências;
- atualizar documentação quando necessário.

## 21. Git

Não executar automaticamente:

```text
git add
git commit
git push
git reset --hard
git clean -fd
```

sem pedido/autorização explícita.

Dentro de **Autorização de Janela Delimitada (§9.1)**, `git add/commit/push` podem ser executados sem nova microconfirmação **somente** se estiverem explicitamente incluídos no escopo autorizado (SHA/branch/alvo definidos) e a cada passo houver evidência de conformidade. `git reset --hard` e `git clean -fd` permanecem de alto risco: só com confirmação pontual explícita no momento do ato.

Inspeções seguras como:

```text
git status
git diff
git diff --check
```

podem ser usadas quando pertinentes.

Não sobrescrever alterações do usuário.

### 21.1. Fonte oficial e início do trabalho

- O GitHub é a fonte oficial do histórico integrado do projeto; alterações locais ainda não integradas são trabalho a preservar, não material descartável.
- Antes de editar, identificar repositório, diretório de trabalho, branch, HEAD e base remota; inspecionar alterações staged, unstaged, arquivos não rastreados e commits exclusivos de cada lado. Atualizar as referências remotas quando autorizado e comparar com a branch oficial; uma referência desatualizada ou um fetch com erro não prova sincronização.
- Antes de orientar qualquer atualização de código, conferir a URL do remoto (sem exibir credenciais eventualmente embutidas), a existência da referência no repositório oficial e o SHA esperado. Se o remoto divergir, interromper a atualização e diagnosticar a diferença; não alterar automaticamente o remoto nem tratar uma referência local desatualizada como fonte oficial.
- Identificar expressamente o checkout local oficial e os clones/worktrees temporários de homologação, incluindo branch, SHA e finalidade; manter as pendências locais preservadas. Após integração autorizada, sincronizar o checkout oficial conforme §21.3 e não confundir a atualização de um ambiente de QA com a sincronização do repositório de trabalho.
- Trabalhar a partir de base atual e verificável, preferencialmente em branch/worktree/clone isolado por tarefa. Não alterar o checkout compartilhado de outro agente nem sobrescrever trabalho em andamento. Coordenar antes de trocar branch, pasta ou atualizar um checkout em uso.
- Registrar a Issue e o escopo do PR; manter tarefas independentes separadas.

### 21.2. Preservação e reconciliação de divergências

- Se houver alterações não reconhecidas, divergência de histórico, corrupção de referências Git ou conflito, parar as escritas no checkout afetado, registrar o estado e coordenar com o responsável. Preservar commits, arquivos modificados, novos e ignorados relevantes antes de qualquer recuperação.
- Em recuperação, manter a origem intacta e uma cópia local protegida e verificada, incluindo histórico e trabalho não versionado; inventariar exclusões (por exemplo, junções) e limitações da verificação. Não transferir para GitHub ou serviços externos credenciais, backups, bancos, logs sensíveis ou arquivos privados. Não inspecionar valores de secrets.
- Reconciliar em checkout saudável e isolado: confirmar ancestralidade/equivalência dos commits, comparar os diffs com a base atual e classificar cada pendência como já integrada, a recuperar, a revisar ou arquivada com justificativa. Integrar seletivamente por PR e validar os fluxos afetados. Não substituir arquivos inteiros para resolver divergências sem revisar a combinação das mudanças.
- Não usar pull/merge/rebase automáticos em checkout divergente, reset destrutivo, clean, force push, reparo de refs ou exclusão/substituição da pasta como atalho. Qualquer ação destrutiva segue §§21 e 23. Não apagar a origem ou sua cópia antes da reconciliação comprovada e da autorização do responsável.

### 21.3. Encerramento e sincronização

- Registrar Issue/PR, branch, SHA integrado (quando houver), validações proporcionais ao escopo e destino das alterações locais pendentes.
- Após merge autorizado, sincronizar o checkout local oficial somente se estiver saudável, sem alterações não reconciliadas, sem commits exclusivos e sem outros agentes escrevendo; usar atualização fast-forward-only quando cabível. Não exigir que branches de trabalho independentes sejam descartadas ou que o SHA de produção coincida com o de documentação.
- Confirmar com evidência (status, SHA e comparação com a referência remota atualizada). Se o agente não tiver acesso ao ambiente local, registrar a sincronização como pendente, entregar instruções seguras ao responsável e não alegar que foi concluída.
- A verificação é parte do encerramento do trabalho e independe de deploy. Não repetir backup de banco, migrations ou deploy por uma sincronização documental; aplicar os gates de release proporcionais ao risco e ao impacto.

## 22. Arquivos sensíveis

Nunca ler ou expor:

```text
.env
tokens
API keys
senhas
credenciais
secrets
```

Se uma configuração depende desses valores, trabalhar apenas com:

- nomes esperados;
- código que os referencia;
- documentação;
- valores fictícios quando necessário.

## 23. Ações destrutivas

Comandos destrutivos exigem autorização explícita.

Exemplos:

```text
DROP
DELETE em massa
TRUNCATE
flush
git reset --hard
git clean
remoção de migration aplicada
remoção de banco
rollback destrutivo
```

Nunca executar por inferência.

## 24. Regra de parada

Pare e reporte quando houver:

- ambiente ambíguo;
- banco ambíguo;
- settings ambíguo;
- conflito entre código e documentação canônica;
- risco de produção não autorizado;
- operação destrutiva não confirmada;
- dependência de secret;
- escopo maior que o pedido;
- decisão arquitetural não resolvida.

Parar é comportamento correto quando a continuidade exigiria assumir algo crítico.

## 25. Regra final

```text
Segurança
+
Escopo explícito
+
Documentação canônica
+
Validação
+
Rastreabilidade
=
Mudança confiável
```

Quando houver dúvida entre agir e preservar segurança, preservar segurança e reportar a dúvida.

## 26. Homologação funcional e QA (UI-first)

A homologação funcional deve priorizar a interface normal do usuário, por menus, dashboards, formulários, botões e jornadas. URL direta é apoio de navegação, não prova de descoberta ou usabilidade. Django Admin é diagnóstico técnico auxiliar, somente quando necessário e autorizado; não comprova aprovação da UI.

- Selecionar cenários pelo risco N1–N4 e impacto efetivo, conforme `docs/governanca/14-Checklist-de-Release.md`. Validar comportamento, usabilidade, responsividade, permissões, isolamento ministerial e mensagens de erro quando afetados.
- Registrar o contexto/papel e os passos pela UI. Antes de concluir bloqueio por permissão, verificar os demais contextos autorizados no seletor, sem ampliar privilégios nem contornar controles.
- Preferir ambiente isolado e dados sintéticos para fluxos que gravam. Em produção, priorizar leitura/navegação com sessão autorizada e privilégio mínimo; gravação somente em contexto de homologação comprovadamente seguro, com autorização explícita para a ação. Não alterar dados reais, permissões ou vínculos para destravar testes, nem disparar comunicações externas reais. Login/MFA pelo fluxo seguro, nunca por credenciais compartilhadas no chat.
- Reutilizar evidências válidas para o mesmo SHA, escopo e ambiente, sem mudança relevante. Não repetir testes sem necessidade nem converter cenário não testado em aprovação.
- Separar teste de UI, teste funcional, verificação técnica auxiliar e cenário não testado; registrar por cenário: contexto/papel, passos, resultado, evidência e ressalvas. Classificar como Aprovado, Parcialmente aprovado (limitação não crítica explícita), Reprovado, Não aplicável (N/A, justificativa) ou Não testado (motivo). Pendências críticas impedem aprovação completa.
- Proposta operacional: prever contextos e contas de homologação dedicados por papel, dados sintéticos isolados e rotina autorizada de reposição. Não presumir que esse ambiente ou contas já existem.

## Revisão visual obrigatória para alterações de arquivos

Para qualquer CRIAÇÃO ou ALTERAÇÃO de arquivo persistente do projeto
dentro do repositório Gereigreja — seja ele já versionado ou novo
arquivo destinado a versionamento:

1. Use obrigatoriamente a ferramenta nativa de edição/patch do agente
   ou da IDE, quando disponível, para alterações normais em arquivos
   persistentes do projeto, de forma que a alteração seja apresentada
   em diff visual para revisão humana.

   Quando o agente ou ambiente não oferecer edição/patch com revisão
   visual, qualquer outra forma de escrita exige autorização explícita
   do usuário para aquela operação específica, conforme o item 7.

2. NÃO use comandos de terminal para escrever ou sobrescrever arquivos
   persistentes do projeto dentro do repositório, já versionados ou
   destinados a versionamento, salvo autorização explícita do usuário
   para aquela operação específica.

3. São proibidos por padrão, quando direcionados a arquivos persistentes
   do projeto dentro do repositório, já versionados ou destinados a
   versionamento:

   - Set-Content
   - Add-Content
   - Out-File
   - redirecionamento > ou >>
   - Python Path.write_text / write_bytes
   - open(..., "w") / open(..., "a")
   - os.write para arquivos persistentes do projeto
   - sed -i
   - perl -pi
   - cópia/sobrescrita de arquivo persistente do projeto
   - scripts PowerShell/Python usados para reescrever código
   - git checkout/restore/reset para modificar o worktree

4. O terminal pode ser usado normalmente para operações somente leitura
   e validação, incluindo:

   - git status
   - git diff
   - git show
   - git log
   - git grep
   - git blame
   - git rev-parse
   - git hash-object
   - testes
   - lint/checks
   - inspeções AST
   - materialização em diretórios temporários FORA do repositório

   Arquivos temporários, diagnósticos ou materializações que não façam
   parte do projeto devem ser criados fora do repositório sempre que
   possível e não estão sujeitos à revisão visual de código.

5. Antes de editar um arquivo persistente do projeto, informar brevemente:
   - qual arquivo será alterado;
   - qual mudança será feita;
   - por quê.

6. A revisão visual do diff pelo usuário deve ocorrer antes de considerar
   a alteração aprovada.

7. Exceções a esta regra exigem autorização explícita do usuário na
   tarefa atual.
## 27. Governança de evolução contínua (registro, sincronização e autorização)

Esta seção complementa as regras anteriores (especialmente 1, 9, 11, 21, 22 e 24) e não as substitui.

1. **Registrar descobertas durante o trabalho**: bugs, regressões, melhorias, sugestões, riscos e dívidas técnicas devem ser registradas mesmo quando fora do escopo imediato, sem interromper a entrega não bloqueadora. Risco crítico (segurança, perda de dados, vazamento, corrupção, produção) exige parar e informar imediatamente.

2. **Anti-duplicidade e identidade canônica**: antes de propor item novo, consultar registros/issues/estado atual (SQLite operacional do gestor e Project #2). Não inventar/redefinir/reutilizar `CAN-*`. O SQLite operacional do gestor (`%USERPROFILE%\.gereigreja-gestor\gestor.db`) é fonte de estado atual; o mapa r3 é referência histórica (não sobrescreve). Identidade inconclusiva => `canonical_id=null` para triagem humana. A chave permanente é o `canonical_id` (quando confirmado); `status` é estado mutável e não define identidade.

3. **Separação de estados (obrigatória)**: A análise -> B registro/sincronização -> C autorização de implementação -> D versionamento/PR -> E merge -> F publicação em produção. Registrar não equivale a implementar. Merge não equivale a publicação em produção. Validação em produção exige evidência.

4. **Modo degradado**: se o gestor local estiver inacessível, entregar registro estruturado (JSON/MD) e declarar explicitamente que **não houve gravação automática**.

5. **Segurança**: nunca publicar PII/credenciais/segredos/`.env`/dumps/dados de clientes em issues públicas. Achado sensível fica local/bloqueado com referência mínima.

6. **Referências operacionais**: `docs/operacoes/evolucao-continua.md` e `skills/gereigreja-evolucao-continua/SKILL.md`.
