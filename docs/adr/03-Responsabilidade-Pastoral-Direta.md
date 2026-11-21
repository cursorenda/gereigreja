# ADR-03 — Responsabilidade pastoral direta como fonte canônica de autoridade local

Status: Aceito — implementação gradual, sem cutover na Fase 1.

Data: 2026-11-18.

## Contexto

Group, igreja permitida, grau eclesiástico, cargo, árvore ministerial e textos de pastor não comprovam isoladamente quem responde diretamente por uma Igreja. Uma Pessoa pode exercer essa responsabilidade sem possuir User. É necessário preservar a identidade do responsável e seu histórico sem confundir hierarquia superior com escrita em igrejas subordinadas.

## Decisão

`ResponsabilidadePastoral`, em Secretaria, liga Pessoa a Igreja. Registra início, fim, autoria de criação e encerramento, motivo e timestamps. A Pessoa deve pertencer ao mesmo Ministério da Igreja; sua igreja de origem pode ser outra dentro desse Ministério.

Vigente significa exclusivamente `data_fim IS NULL`. Não há agendamento por data de início nesta fase. Uma constraint parcial única permite no máximo um registro vigente por Igreja. Datas são `DateField`, com padrão `timezone.localdate`; timestamps seguem o timezone do projeto. O fim não pode anteceder o início e deve possuir autoria.

Substituir exige encerrar e criar outra linha. Não reabrir, apagar ou reescrever retrospectivamente identidades. O manager público bloqueia exclusão e operações em lote; `save` valida e bloqueia a Igreja e a Pessoa. SQL direto e operações externas ao modelo não constituem uma API suportada para manutenção desse histórico.

## Serviços e integridade

`secretaria/services_responsabilidade_pastoral.py` centraliza designação, encerramento e consultas vigentes. As escritas usam `transaction.atomic` e `select_for_update`, na ordem Igreja → Pessoa → registro, quando existente. A constraint de banco protege a unicidade mesmo sem locking real no SQLite. Testes SQLite comprovam a constraint, não os locks de PostgreSQL.

O serviço exige operador ativo: proprietário estrutural do Ministério, administrador do mesmo Ministério conforme contrato atual, ou superusuário. Isso governa somente a manutenção deste registro; não cria novas capacidades pastorais. Não há view, API ou registro no Django Admin nesta fase.

A igualdade de Ministério envolve relações indiretas e é validada em `clean`/`save` e no serviço, não por uma falsa constraint entre tabelas. Alterações posteriores nas entidades relacionadas exigirão governança própria. As consultas vigentes falham fechadas se a relação entre Ministérios tiver se tornado incoerente. Não se afirma proteção universal contra SQL direto ou alterações externas nas entidades relacionadas.

## Relação com autorização e Contexto de Atuação

No desenho alvo, **Group Pastor Local deixa de ser prova independente de responsabilidade pastoral**. A futura derivação de contexto utilizará a Pessoa e seu User associado, sem conceder permissão apenas por nome, e-mail, texto ou igreja permitida.

**O cutover ainda NÃO ocorreu nesta fase.** Resolver, builder, policies, guards, sincronização de Groups e autorização existente permanecem inalterados. A nova entidade é fonte de domínio criada, mas ainda não é fonte ativa de autorização.

Pastor Local responde pela própria Igreja. Regional pode responder diretamente por sua Sub-sede e Presidente por sua Sede, mediante vínculo explícito; suas outras competências ministeriais são contratos separados. Nenhum vínculo concede escrita automática nas subordinadas.

## Alternativas consideradas

- Group ou igreja permitida como prova: rejeitado por confundir elegibilidade e responsabilidade direta.
- User como identidade principal: rejeitado porque excluiria Pessoas sem login.
- Texto legado ou matching por nome: rejeitado por ambiguidade e ausência de histórico confiável.
- Apenas `exists()` antes de inserir: rejeitado por corrida; a constraint é obrigatória.
- Redesenhar Cargo simultaneamente: adiado para fase própria, com seu ADR quando aplicável.

## Consequências e migração gradual

A migration cria somente estrutura, sem backfill. `Igreja.pastor_local` e `pastor_regional` permanecem informativos e sem sincronização automática. Groups, `MembroCargo` e Cargo não mudam.

Alterar `Pessoa.usuario` preserva a responsabilidade vinculada à Pessoa e não produz autorização nova nesta fase. Antes do cutover será necessário definir revalidação e auditoria da troca de identidade, incluindo revogação de sessões/contextos eventualmente derivados; não se introduz associação por e-mail.

O próximo estágio deverá validar fontes existentes e realizar cutover explícito, com testes de autorização e migração de dados deliberada. Esta entrega não resolve os casos C2 nem autoriza o redesign de Cargo.

## Referências

- [Usuários e Contexto de Atuação](../apps/09-Usuarios.md)
- [ADR-02 — Contexto de Atuação](02-Contexto-de-Atuacao.md)

## Adendo — 2026-11-18 — Fase 2A.1A: infraestrutura de reconciliação

São introduzidas duas dimensões administrativas independentes: `ReconciliacaoPastoralIdentidade`, ancorada em Pessoa + Ministério explícito, e `ReconciliacaoPastoralIgreja`, ancorada em Igreja e com FK `ministerio_revisado` preservando o tenant da decisão histórica. Uma Igreja pode continuar reconciliada sem responsável vigente; uma identidade pode ter revisão concluída com conjunto canônico vazio.

Os únicos estados persistidos são `RECONCILED` (revisão concluída), `CONFLICT` (contradição reconhecida administrativamente) e `SUSPENDED` (confirmação temporariamente inválida). `PENDING` é ausência de revisão atual, retornada como `None` pelas consultas, sem criação automática. A classificação factual do comparador 2A.0 não grava nenhum desses estados.

Cada decisão é uma linha histórica. Atual significa `substituida_em IS NULL`: constraints parciais garantem uma revisão atual por Pessoa/Ministério e por Igreja. A numeração é positiva e única em cada âncora. Uma decisão posterior deverá fechar a revisão anterior e criar outra linha, preservando estado, autoria, timestamps, motivo e evidências anteriores. O modelo só admite o fechamento técnico de uma linha atual; revisões históricas, exclusão e escritas em lote são bloqueadas pela API pública. SQL direto e mudanças externas não têm garantia universal dessas proteções.

**O workflow atômico de substituição/ativação não foi implementado na 2A.1A.** Fechar uma revisão isoladamente não é o futuro procedimento administrativo: a 2A.1B deverá fechar e criar na mesma transação, validar a sequência e decidir a policy dos operadores. Não há UI, registro no Admin ou policy de autorrevisão nesta fase.

As FKs de identidade, tenant e autoria usam `PROTECT`; `usuario_confirmado` admite `NULL`, inclusive para Pessoa sem login. Ele é somente snapshot administrativo: **USER_ASSOCIATION_CONTINUITY_PROVEN=False**. Igualdade com o User atual não comprova continuidade nem exclui troca e retorno de associação. **USER_ASSOCIATION_VERSION_IMPLEMENTED=False** e **USER_ASSOCIATION_CONTINUITY_REQUIRED_BEFORE_2A2=True**. Nenhum writer de Pessoa/User foi alterado.

`evidencias` aceita um objeto JSON com listas de IDs técnicos positivos nos campos `legacy_church_ids`, `explicit_church_ids`, `explicit_active_church_ids`, `canonical_reviewed_church_ids`, `responsibility_ids` e `closed_responsibility_ids`. Não armazena nomes, e-mails ou documentos. É snapshot de auditoria, nunca fonte primária de autoridade.

Model validation e `save` verificam Pessoa/Ministério e Igreja/Ministério revisado no caminho normal. Essas relações indiretas não são garantidas universalmente pelo banco contra mudanças posteriores. As consultas canônicas de leitura rederivam o tenant atual e lançam `ReconciliacaoPastoralInconsistente` quando uma revisão atual está incoerente; não a apresentam silenciosamente como `RECONCILED` válido nem como ausência. A consulta não comprova associação de login ou permissão.

**Nenhum cutover foi realizado.** O resolver ainda não consome reconciliação, o fallback legado permanece e `CONFLICT`/`SUSPENDED` ainda não bloqueiam runtime. Nenhuma evidence, estado ou snapshot altera contexto, policy, sessão, Groups, Demo ou QA. A migration é exclusivamente estrutural, sem backfill. O versionamento e a revalidação de Pessoa/User precederão qualquer integração futura de autorização.

## Adendo — 2026-11-18 — Continuidade Pessoa/User: infraestrutura inicial

`PessoaUsuarioVinculo` registra gerações explícitas da associação de identidade/login. Não representa Cargo, Group, responsabilidade pastoral ou permissão. `fim IS NULL` identifica a geração corrente; `usuario=NULL` registra uma ausência de conta decidida explicitamente, distinta da ausência de histórico. Constraints garantem uma corrente por Pessoa, um User não nulo corrente em no máximo uma Pessoa, revisão positiva e única por Pessoa, datas válidas, origem controlada e autoria de encerramento.

`secretaria/services_pessoa_usuario.py` centraliza associação e desvinculação. Cada mudança fecha a corrente, cria nova revisão e atualiza a projeção `Pessoa.usuario` na mesma transação. U1 → U2 → U1 produz três IDs/revisões distintos. A repetição do estado corrente é idempotente; uma expectativa explícita obsoleta é rejeitada mesmo quando o User volta a ser o mesmo. Alterar uma geração corrente exige seu ID esperado. Motivo, origem e operador ativo são obrigatórios; nome, e-mail e username não resolvem identidades. Um User alvo inativo pode ser registrado, sem ativação ou autorização.

A ordem de locks é Users relevantes por PK → Pessoa → vínculo corrente. A projeção observada antes dos locks é revalidada após bloquear a Pessoa; mudança concorrente implica conflito, sem adquirir locks adicionais fora da ordem. `transaction.atomic`, `select_for_update` e constraints protegem o caminho controlado; testes SQLite não comprovam row locking do PostgreSQL. A API do histórico bloqueia exclusão, reabertura, reescrita e operações em lote. SQL direto e caminhos externos não têm garantia universal de imutabilidade.

**Sem backfill e sem migração de writers.** Se uma Pessoa já possui User sem histórico, o serviço rejeita a operação até tratamento futuro controlado. Divergência entre histórico e projeção também é rejeitada, sem reparo automático. A primeira geração de uma Pessoa ainda sem conta começa no instante da operação, sem inventar continuidade anterior. Legacy view, Admin, builder, seeds e scripts continuam existentes; nenhum guard global foi ativado em `Pessoa.save` ou em seu manager. A continuidade global ainda não está comprovada.

`Pessoa.usuario` permanece a projeção temporária de compatibilidade com seu `on_delete=SET_NULL` intacto. As novas FKs históricas usam `PROTECT` e podem impedir a exclusão de Users referenciados pelo histórico; isso não substitui a futura revisão do contrato global de exclusão. Nenhum signal é a garantia principal. O serviço não fabrica tenant, PerfilUsuario, igreja permitida ou Group. Não expõe view/API nem decide a policy administrativa dos futuros callers, que deverão autorizar a operação antes da chamada.

**Sem cutover de autorização.** Resolver, policies, sessão, fallback, Demo e QA permanecem inalterados. `ReconciliacaoPastoralIdentidade.usuario_confirmado` continua snapshot, sem FK ao novo vínculo. A migration 10011 é apenas estrutural; integração com reconciliação, migração de writers, tratamento da baseline e revalidação de autorização exigem etapas posteriores revisadas.

## Adendo — 2026-11-18 — Baseline controlado da associação legada

`registrar_baseline_pessoa_usuario`, em `secretaria/services_baseline_pessoa_usuario.py`, incorpora uma Pessoa individual ao histórico registrando revisão 1, origem `BASELINE`, operador e motivo explícitos. `inicio` é o instante de observação, nunca a criação da Pessoa/User ou último login. O registro não comprova início histórico, autoria original, identidade historicamente validada, responsabilidade pastoral ou reconciliação de autorização. `Pessoa.usuario` e seu timestamp não são atualizados.

O comando `baseline_pessoa_usuario` exige `--pessoa-id` e faz somente análise por padrão. `--format json` contém apenas IDs técnicos, estado, ação proposta e código de conflito. Persistência exige `--apply --operador-id ID --motivo TEXTO`; o serviço revalida na própria transação. O operador persistido deve estar ativo e ser proprietário estrutural, administrador do mesmo Ministério conforme o contrato administrativo existente, ou superusuário. Isso autoriza somente a observação administrativa, sem conceder qualquer acesso ao User observado.

O serviço mantém a ordem Users relevantes por PK → Pessoa usada pela associação normal e relê a projeção após os locks. A linha da Pessoa serializa a ausência de histórico. Qualquer histórico anterior impede baseline; divergência de projeção, histórico sem corrente ou User corrente em outra Pessoa são erros explícitos, sem reparo. A análise sem locks é consultiva: `READY` e `NO_USER` propõem observação; `ALREADY_HAS_HISTORY`, `PROJECTION_CONFLICT`, `USER_CONFLICT` e `INCONSISTENT` impedem aplicação. Nenhuma classificação significa aprovação de autorização. SQLite não comprova os row locks do PostgreSQL.

Baseline `usuario=NULL` é permitido somente pela seleção individual deliberada, sem varredura global ou lote implícito. A migration 10012 amplia choices e a constraint de origem, sem data migration ou execução de baseline. Reverter a constraint para a versão anterior após existirem registros `BASELINE` exige plano próprio; esta fase não apaga nem converte esse histórico para permitir rollback.

O serviço normal continua rejeitando legado sem histórico, sem auto-baseline. Writers, guards, `Pessoa.usuario.on_delete`, resolver, policies, sessão, Groups, PerfilUsuario, igrejas permitidas, responsabilidades, reconciliações, Demo e QA permanecem intactos. Nenhum baseline real foi aplicado nesta entrega; o mecanismo ainda requer revisão antes de uso em dados persistentes.

## Adendo — 2026-11-19 — 2A.1B: reconciliação da geração de identidade

Os adendos anteriores descrevem suas fases históricas. Na 2A.1B, a prova da geração
é `ReconciliacaoPastoralIdentidade.vinculo_usuario_confirmado`, FK PROTECT para
`PessoaUsuarioVinculo`. `usuario_confirmado` permanece snapshot, derivado dessa
geração pelo serviço; sozinho não comprova continuidade. Uma geração explícita com
User NULL pode ser confirmada, distinta da ausência de geração.

`registrar_reconciliacao_identidade`, em `secretaria/services_reconciliacao_pastoral.py`,
é a única API suportada para novas decisões de identidade. Exige Pessoa persistida,
estado, revisor explícito ativo e motivo; aceita apenas evidências técnicas previstas.
O caller deverá autorizar a manutenção antes da chamada. Esta fase não define a
policy operacional para revisões reais, não escolhe revisor e não expõe UI/Admin/API.

RECONCILED exige uma geração explícita pertencente à mesma Pessoa, corrente e
coerente com a projeção e o Ministério derivado de Pessoa → Igreja. CONFLICT e
SUSPENDED não confirmam geração e mantêm essa FK NULL; PENDING continua ausência.
A constraint garante a combinação estado/presença da FK. Validações entre tabelas
pertencem ao model/serviço, não a uma falsa constraint SQL cross-table.

O serviço usa o alias da Pessoa, rejeita objetos cross-db e preserva revisões:
fecha a anterior por `substituida_em` e cria a seguinte na mesma transação. Locks
explícitos: Pessoa → vínculo corrente → revisão vigente. Não bloqueia Users
explicitamente; o serviço Pessoa/User mantém Users → Pessoa → vínculo. A Pessoa
serializa decisões e mudanças de associação pelo caminho suportado; a geração
esperada é revalidada, nunca substituída silenciosamente. SQLite não comprova
row locking, interações de FK ou ausência de deadlocks no PostgreSQL.

`obter_reconciliacao_atual_identidade` continua retornando a revisão administrativa
vigente, mesmo quando sua geração ficou obsoleta. `reconciliacao_identidade_atualmente_valida`
e `obter_reconciliacao_valida_identidade` verificam o estado persistido, a vigência
da decisão e da geração, Pessoa, tenant, snapshot e projeção. STALE é condição
calculada: nenhuma nova enumeração ou alteração automática de histórico.

U1 → U2 → U1 cria gerações diferentes. Uma revisão apontando à primeira geração
não volta a valer pelo retorno ao mesmo User. Associação/desvinculação não altera
estado, FK ou snapshot da reconciliação antiga; confirmar a nova geração exige
nova revisão explícita. Histórico permanece consultável e protegido.

Baseline não equivale a reconciliação. A migration 10014 adiciona somente FK e
constraint, sem RunPython, backfill ou conversão dos vínculos BASELINE em decisões.
Sua aplicação exige que não existam RECONCILED legadas sem geração confirmada;
se houver, requer plano próprio, sem inferência automática. Nesta implementação
a migration é testada apenas em bancos temporários. Nenhuma reconciliação real é
criada, nenhum baseline real é alterado e nenhum backup é removido.

Não há cutover: comparator 2A.0, resolver, middleware, policies, sessão, Groups,
fallback legado e autoridade de ResponsabilidadePastoral permanecem inalterados.
2A.2 e decisões reais exigem revisão, aplicação controlada do schema e fase própria.

## Adendo — 2026-11-20 — 2A.1C: geração pastoral confirmada pela Igreja

Uma decisão de Igreja RECONCILED deve confirmar exatamente um estado explícito:
`responsabilidade_pastoral_confirmada`, FK PROTECT para a geração histórica de
`ResponsabilidadePastoral`, ou `sem_responsavel_confirmado=True` com FK NULL.
CONFLICT e SUSPENDED mantêm FK NULL e marcador False. A constraint
`rec_igreja_estado_confirmado` protege essas combinações; coerência entre tabelas
é validada pelo model e serviço. A mesma Pessoa em uma nova designação não é a
mesma geração; A → B → A não restaura validade da decisão original.

`registrar_reconciliacao_igreja`, no serviço de reconciliação existente, é a única
API suportada para novas decisões de Igreja. Recebe Igreja persistida, estado,
revisor ativo, motivo e evidências técnicas. RECONCILED exige que o caller forneça
a responsabilidade exata ou `confirmar_sem_responsavel=True`, nunca uma seleção
automática. O Ministério revisado é derivado da Igreja persistida. O caller deve
autorizar a manutenção; o serviço não cria policy, UI, Admin ou endpoint.

O alias da Igreja governa queries, transação e locks; objetos cross-db são
rejeitados mesmo com PKs coincidentes. Locks explícitos: Igreja → responsabilidade
vigente → revisão vigente. Designação/encerramento pastoral já seguem Igreja →
Pessoa → responsabilidade; a Igreja comum serializa a observação e mudança da
geração. O novo serviço não adquire locks de Pessoa ou User. Reconciliação de
identidade mantém Pessoa → vínculo → revisão de identidade, e associação mantém
Users → Pessoa → vínculo. Esta análise estática não prova locking, interações de
FK ou ausência de deadlocks no PostgreSQL; SQLite não comprova row locks reais.

A revisão anterior é fechada e a seguinte criada na mesma transação; uma falha
reverte também o fechamento. Encerrar uma revisão histórica não exige que a
geração confirmada continue vigente. A FK e o conteúdo da decisão são preservados.
PROTECT é proteção do ORM/Collector, sem alegar uma cláusula SQL ON DELETE PROTECT.

`obter_reconciliacao_atual_igreja` retorna a revisão administrativa não substituída,
mesmo quando sua prova ficou obsoleta. `reconciliacao_igreja_atualmente_valida` e
`obter_reconciliacao_valida_igreja` consultam o estado persistido: exigem RECONCILED,
revisão não substituída, mesmo Ministério e a geração exata ainda vigente na mesma
Igreja. Uma decisão vazia exige ausência de responsabilidade vigente; uma geração
criada após `revisado_em` também impede que a observação vazia anterior volte a
valer após seu encerramento. Isso não altera automaticamente o histórico.

A migration 10015 é somente estrutural, sem RunPython, backfill ou inferência de
estado para decisões antigas. Sua aplicação exige preflight com zero RECONCILED
legadas incompatíveis. A rejeição desse estado e o rollback atômico são testados
em SQLite temporário; não se afirma segurança universal em outros backends.
CONFLICT e SUSPENDED existentes conservam seu conteúdo, sem geração inferida.

Esta implementação não aplica 10015 ao SQLite persistente e não executa R2 real.
As responsabilidades sintéticas das Igrejas 2 e 18 e as nove reconciliações de
identidade ficam intactas. Resolver, policies, middleware, contextos e fallback
legado não mudam. Aplicação controlada do schema e decisões reais de Igreja
continuam necessárias antes de qualquer 2A.2.

## Adendo — 2026-11-21 — 2A.2: autorização pastoral híbrida

`contas.services_pastoral_authority.decidir_autoridade_pastoral` centraliza a prova
read-only de autoridade sobre uma Igreja. Seus estados calculados distinguem
RECONCILED_VALID, PENDING, CONFLICT, SUSPENDED, STALE e INVALID, sem novas enums
persistentes. Reutiliza as provas de validade de identidade e Igreja, expostas
também como querysets em lote no serviço de reconciliação.
A separação do comparador evita ciclo entre a derivação híbrida de contextos e
a fonte legada observacional utilizada pelo fallback.

| Identidade | Igreja | Decisão pastoral |
|---|---|---|
| RECONCILED válida | RECONCILED válida | Somente a responsabilidade vigente exata confirmada, pertencente à Pessoa atual |
| PENDING | PENDING | Fonte legada temporária, sem inferir responsabilidade pela mera existência de designação |
| RECONCILED válida | PENDING, ou inverso | Negar: transição incompleta |
| CONFLICT, SUSPENDED, STALE ou INVALID | Qualquer estado | Negar |
| Qualquer estado | CONFLICT, SUSPENDED, STALE ou INVALID | Negar |

PENDING genuíno não converte histórico obsoleto em ausência. Geração divergente,
projeção incoerente, revisão substituída sem sucessora e ciclos ABA não acionam
fallback. Igreja reconciliada explicitamente vazia não produz autoridade pastoral,
mesmo com Group legado. Reconciliação válida de identidade não significa ser pastor.

Group Pastor Local permanece capability/compatibilidade, sem sincronização
automática com o domínio. A prova explícita pode existir sem esse Group, mas o
catálogo atual ainda exige o papel para expor o contexto e os guards continuam
exigindo capability, módulo, perfil e Igreja permitida. Administração e Secretaria
locais preservam suas capacidades independentes; não herdam autoridade pastoral.
Elegibilidade abstrata do Financeiro sem Igreja continua sendo capability; uma
operação com Igreja concreta exige as provas e os guards correspondentes.
Regional/Presidente não recebem responsabilidade direta por superioridade.

A fonte pré-cutover é preservada por `resolver_contextos_pastorais_legados`, que
reutiliza a derivação local e a policy legada extraídas do caminho anterior. O
comparador observacional continua medindo essa fonte, não o resultado híbrido.
O legado não tinha contrato seguro de alias secundário: nesse alias o fallback
nega sem consultar o banco default. A fonte explícita é testada em secondary,
com zero queries em default; objetos cross-db, inclusive PKs iguais, são negados.

Inventário dos caminhos produtivos revisados:

| Caminho | Classificação / integração |
|---|---|
| `contexto_atuacao._contextos_locais`, `services_contextos.preparar_vinculos_contextos` | Derivação canônica consome decisão pastoral em lote; demais 11 tipos preservados |
| `page_permissions.pode_acessar_secretaria/financeiro` | Prova híbrida no ramo pastoral, sem substituir capabilities independentes |
| `eventos.policies.can_close_event_financial_period` | Operação pastoral exige prova da Igreja; administração tem ramo próprio |
| `DepartamentoVinculoService` | Escrita de equipes valida prova pastoral ou capacidade independente de Secretaria |
| `configuracao.views` gestão de equipes/atalhos | Contexto local revalidado, serviço de escrita canônico e atalhos filtrados |
| `financeiro.views._user_pode_aprovar_saida` | Aprovação pastoral exige Igreja concreta e prova híbrida; não deduz autoridade pela hierarquia |
| `contexto_atuacao_sessao`, decorators de página e enforcement | Sessão e memo pastoral revalidados na leitura e nos pontos sensíveis |
| Helpers de Secretaria, importação, transferências, grupos de casa e cargos | Capability seguida de page policy e/ou contexto local revalidado; sem prova pastoral independente |
| `constants`, forms de hierarquia, painéis de usuários/permissões, menu/dashboard | Catálogo/capability/governança; não provam responsabilidade sobre Igreja; administração mantém guard ministerial |
| EBD e outros papéis locais | Capabilities e guards próprios preservados; Grupo pastoral não cria atuação EBD administrativa |
| `core.views` notificações, notificações automáticas e rótulos | Capacidade de leitura tenant-scoped, destinatários ou apresentação; não designação pastoral |
| `secretaria.views._legacy` | Caminhos operacionais mantêm guards de página/contexto; helpers de papel não são prova pastoral |
| `financeiro.utils.is_lider_igreja` | Helper de capability sem call site operacional; não utilizado como prova de Igreja |

Não há cache persistente da decisão híbrida. Uma atuação pastoral memoizada na
requisição ou salva na sessão é revalidada pelo serviço antes de ser reutilizada;
revogar a geração impede seleção/ativação e acesso sensível com sessão antiga.
Igreja ativa, contexto selecionado e autoridade pastoral continuam conceitos distintos.

O batch carrega revisões e provas de validade em número constante de queries,
medido com uma e várias Igrejas, inclusive na derivação de contextos. As consultas
legadas preexistentes de capability/escopo não são apresentadas como eliminadas.
O resolver não cria decisões, designações, vínculos ou Groups. O fallback permanece
temporariamente somente para os dois eixos PENDING; sua retirada exige F1 e avaliação
própria, incluindo PostgreSQL/predeploy, sem alegar locking real a partir de SQLite.

## Adendo — 2026-11-21 — F1B: datasets sintéticos explícitos

Os provisionadores gerenciados da Demo e do seed local concluem o estado pastoral
fictício pelos serviços canônicos: vínculo Pessoa/User, revisão da geração de
identidade, responsabilidade e revisão da geração de Igreja. A entrada é explícita
no builder; não há signal por Group, reconciliação operacional automática ou
sincronização de responsabilidade com papéis. O QA agregador permanece sem atuação
pastoral e sem responsabilidade própria; seu operador dedicado vem do seed explícito.

Uma revisão válida da mesma geração é NO-OP. Histórico sem revisão válida,
CONFLICT, SUSPENDED, STALE, identidade divergente ou outra responsabilidade exigem
tratamento separado e abortam o provisionamento atômico. Motivos identificam a
reconciliação sintética reproduzível do dataset, sem representar revisão humana.
Evidências usam IDs técnicos; `person_user_link_ids` registra a geração Pessoa/User.

Fixtures operacionais usam preparação explícita de pastor no suporte de testes.
As duas regressões deliberadas de autorização PENDING/PENDING permanecem legadas;
o comparador da fonte antiga continua observacional, sem conceder autorização.

A leitura híbrida reúne as provas existentes com EXISTS/subqueries e mantém o
mesmo comportamento fail-closed, sem cache global, persistente ou de sessão.
O orçamento de 16 queries da visão pessoal de departamentos permanece obrigatório.

O builder conserva o rollback integral exigido pelo contrato de provisionamento
e bloqueia a Igreja antes da Pessoa, inclusive antes de entrar no serviço de equipes.
Isso reduz uma inversão explícita, mas não comprova ausência de ciclos: locks
implícitos de FK/User continuam exigindo ensaio PostgreSQL descartável em PG1.
Não retirar o fallback antes de PostgreSQL e preflight de dados no ambiente alvo.

## Adendo — 2026-11-21 — PG1: locks de identidade

O ensaio PostgreSQL descartável reproduziu o ciclo da associação/reconciliação:
associação mantém User e espera Pessoa; reconciliação mantém Pessoa e a validação
da FK espera User. Também reproduziu o ciclo do builder com o serviço pastoral,
substituindo Pessoa por Igreja no ponto de espera. Ambos ocorreram com `40P01`
em três interleavings controlados antes da correção.

A associação Pessoa/User e o builder mantêm Users ordenados por PK, mas usam
`FOR NO KEY UPDATE` quando o backend o suporta. Essas operações não alteram
chaves de User: o lock continua incompatível com update/delete e com outro
writer, permitindo o `KEY SHARE` das FKs. Pessoa, Igreja e gerações continuam
com os locks anteriores; expectativas de geração e revalidação não mudam.
Backends sem suporte conservam `select_for_update` sem essa opção.

Um terceiro interleaving reproduziu `40P01` entre o builder de Departamento e o
join com locks do encerramento de outro vínculo no mesmo Departamento: o join
mantinha Departamento e esperava Igreja; o builder mantinha Igreja e esperava
Departamento. Adicionar, encerrar e trocar cargo agora antecipam o lock de Igreja
antes do join e revalidam sua identidade persistida, sem mudar a policy operacional.

O ensaio também expôs CPF sintético maior que a coluna quando o PK de Igreja
supera 999. O provisionador preserva CPFs existentes e usa Igreja/email como chave
da fixture; novas fixtures deixam o CPF opcional vazio quando o formato legado
não cabe. Não há truncamento, mudança de validação de domínio ou reparo de dados reais.

Essa mudança não é uma ordem global para todos os serviços nem prova sobre
writers externos. O baseline e os provisionadores que envolvem o builder em
locks próprios mantêm seus contratos; não se deve extrapolar o ensaio dos
serviços para toda composição arbitrária. A retirada do fallback ainda depende
do preflight read-only no ambiente alvo; PG1 não muda autorização nem dados reais.
