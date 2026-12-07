# Como rodar os testes localmente (banco em memória)

## Orientação vigente para a candidata v1.16.0 — não publicada

- `manage.py` usa `core.settings` por padrão; esse módulo pertence ao fluxo
  produtivo legado e pode tentar carregar dotenv. Para comandos locais, selecionar
  explicitamente `core.settings_local`; para testes Django, `core.settings_test`;
  para testes reais de migrations descartáveis, `core.settings_test_migrations`.
  Não executar comandos Django sem settings explícitos nem ler `.env` para
  descobrir o ambiente. Banco ou ambiente indeterminado exige interrupção.
- `core.settings_test` usa SQLite `:memory:`. Não iniciar serviços PostgreSQL,
  listener Stripe ou operações de rede apenas para validar um commit documental.
  Testes de concorrência PostgreSQL e ensaios externos exigem autorização própria
  para alvo exato; não reutilizar clusters que preservam evidências.
- Testes Django e testes de guardas que exigem ambiente limpo não são equivalentes.
  Nos snapshots do Grupo 2, os 25 módulos foram validados em processos separados:
  setup Django apenas nos módulos que o exigem, com settings protegidos; testes
  de ambiente/worker em processos novos com ambiente básico previamente conferido.
  Não contornar recusa removendo silenciosamente variáveis do processo do operador.
- No Grupo 3, `python -m unittest tests.test_settings_secret_key` executa 19 casos
  com filhos isolados, dados fictícios e bloqueios de dotenv, rede e drivers. As
  regressões de inicialização usam a mesma separação de processos; não presumir
  que uma única descoberta global após `django.setup()` reproduz esses contratos.
- Grupos 1–3 já possuem commits locais. Resultados por snapshot: Grupo 1, 424
  aprovados e quatro ignorados; Grupo 2, 448 aprovados e 13 ignorados; Grupo 3,
  19 específicos e 38 regressões aprovados, sem ignorados. Não somar resultados
  de etapas distintas nem interpretar esses checks como homologação produtiva.
- C3 ainda tem aceite HTTP integrado parcialmente pendente. C4 ainda tem
  vinculação da fixture e processamento inicial pendentes, antes dos ensaios
  recorrentes. Portal Test Mode validado não significa Portal Live aprovado.
  Nenhum registro abaixo autoriza nova tentativa, consumo de claim, start ou
  reentrega de webhook. A candidata não foi publicada.

As seções P3.x abaixo preservam evidências e propostas das etapas correspondentes.
Condições descritas como futuras ou pendentes são históricas daquela etapa e não
substituem o estado acima, os adendos posteriores ou uma autorização operacional.
O roteiro genérico antigo de `initdb`/`pg_ctl` está preservado como histórico, não
como entrada de execução vigente; não o executar fora do coordenador protegido.

## P3.15D.8AC — isolamento definitivo no limite do filho, sem habilitação operacional

O preflight manual relatado pelo proprietário recusou corretamente
`DJANGO_SETTINGS_MODULE=core.test_settings`. A consulta posterior, isolada em
um filho, aprovou somente análise (17.6, cluster esperado, shut down, PID ausente,
porta sem listeners e 2.638 arquivos do backup). Esse relato é evidência histórica,
não nova atestação do agente nem autorização para um start futuro.

### Duas fronteiras diferentes, sem alterar o pai

`scripts/homologacao/Iniciar-PreflightIsolado.ps1` é o novo ponto de entrada
manual exclusivo para leitura. `New-GIReadOnlyChildInfo` constrói um ambiente
novo, omite somente o settings herdado como exceção corretiva, recusa variáveis
libpq/URL/proxy/TLS/Python e flags de integração perigosas e copia apenas uma
lista explícita de variáveis básicas Windows. Não altera o ambiente permanente,
o VS Code, o processo pai ou o dicionário recebido. Não seleciona settings Django:
seu único filho possível é o PowerShell do preflight 8AB, sem Django.

Destino e argumentos são fixos: PowerShell do sistema, NoProfile/NonInteractive,
arquivo Preflight-LeituraPostgresql.ps1. Não há opção para iniciar coordenador,
worker, comando arbitrário ou processo elevado. A decisão exibida registra
somente omissão do settings e destino de leitura, sem valores herdados. Essa
primeira mensagem de isolamento não comprova a execução integral do preflight.
Na implementação anterior, o código do filho era repassado sem validar seu
relatório; portanto, somente essa mensagem acompanhada de código 0 não era
evidência suficiente de aprovação integral.

O lançador agora captura stdout e stderr, aguarda o filho e exige um único
relatório JSON completo, coerente com seu código de saída e com a identidade
fixa do ensaio. Imprime esse relatório como segunda mensagem. Código 0 exige
`APROVADO PARA ANALISE` e todas as verificações do contrato, incluindo duas
amostras IPv4/IPv6 concordantes; bloqueio válido mantém código 10. Saída ausente,
parcial, contraditória, erro em stderr ou falha de execução resulta em
`INDETERMINADO`/20. Nenhuma dessas saídas autoriza start: `AutorizaStart` deve
continuar falso. Os testes simulam o processo filho e o preflight, sem executar
o comando manual nem consultar o cluster preservado.

Comando proposto para execução posterior, manual, pelo proprietário:

```powershell
powershell.exe -NoProfile -File "C:\Gereigreja\scripts\homologacao\Iniciar-PreflightIsolado.ps1"
$LASTEXITCODE
```

Não executar pelo agente fora do AppContainer nesta etapa. Não mudar política
de execução ou solicitar elevação como fallback. A execução direta do preflight
antigo continua estrita: se herdar settings incompatível, deve continuar recusando.
O novo lançador substitui a remoção manual da variável no filho, não a validação.

Para o worker, `core.worker_8t_preparado.ambiente_filho_worker` reutiliza
`homologar_assinatura_existente.ambiente_filho`. O retorno não contém settings
herdado e não importa Django. Somente dentro do Python filho, o inicializador
8U instala guardas de arquivo dotenv, rede, Stripe e drivers antes do setup,
seleciona explicitamente core.settings_test_postgresql e só depois valida a senha.
Não colocar esse settings no ambiente antes da guarda 8U, que recusa settings
herdado. Não autorizar core.test_settings como alternativa. A rota sem isolamento
continua falhando antes de importar Django. As duas fronteiras não compartilham
conexão, recibo ou credencial por ambiente/arquivo.

### Fluxo futuro e travas que continuam ativas

Fluxo de análise disponível para execução manual posterior:
operador → lançador isolado → PowerShell filho de leitura → diagnóstico → fim.
Seu resultado, inclusive código 0, nunca é recibo do coordenador ou autorização
de início. Não há start/stop, banco, senha, login ou journal operacional nesse fluxo.

Fluxo operacional apenas projetado: operador → entrada coordenada explicitamente
isolada → preflight no contexto do controlador → porta nova em memória →
journal/intenções duráveis → start único → identidade de processo/online →
worker protegido → stop da instância própria → estado final comprovado.
O lançador de leitura NÃO é essa entrada coordenada. Portas devem ser novamente
consultadas dentro do processo/runspace que tomará a decisão de start; capturas,
recibos de outro processo ou JSON do preflight filho não são reaproveitáveis.

Revisão preservou o dono único PowerShell, as barreiras incondicionais executar/
executor_previsto, estados, recibos consumíveis e journal 8AA. Nenhuma mudança
nos supervisores históricos, settings produtivos, permissões ou serviços comerciais.
O worker exige conexão/IDs atestados e continua sem start/stop, entrada operacional
ou login habilitado. Dupla confirmação oculta, escrita somente password do usuário
1, perfil/Ministério 1, login CSRF único e snapshots/permissões/onboarding intactos
continuam condições da implementação operacional futura, não operações realizadas.

### Condições concretas ainda necessárias

- Executar e revisar manualmente o novo lançador somente de leitura, com ambiente
  do operador e erros/decisões sanitizados; aprovação vale apenas naquele instante.
- Revisar/habilitar separadamente os adaptadores reais e uma única entrada de
  ciclo de vida, com diretório/journal/claim exclusivos da execução e do cluster;
  não invocar o loop autônomo de um supervisor histórico dentro do coordenador.
- Ligar o worker real sem controlar o ciclo: a conexão deve ser criada/atestada
  sob o backend protegido dentro do Python que executará a operação. Não transferir
  objetos conexão por JSON, nem preencher identidade observada com constantes.
- Revisar a entrada oculta e o corpo da operação 8T ainda bloqueados; nenhuma
  credencial em argv, ambiente, arquivos ou evidências. Validar recuperação de
  falhas/timeout e encerramento no contexto manual real antes de homologação.
- Obter autorização futura específica para alvo e ações reais; nenhuma variável,
  CLI ou aprovação histórica remove as travas entregues. Não retomar a 8T por
  consequência de um preflight bem-sucedido.

Testes novos: `tests.test_isolamento_fluxo_manual`, em PowerShell real com somente
construtores/funções por AST e Python novo com strings descartáveis. Comprovam
core.test_settings herdado, ausência da variável, preservação do pai real de teste,
rejeição de libpq, guarda dotenv, seleção protegida e setup único sem conexão.
O main manual nunca foi executado pelo agente. Regressões 8U/8Y/8Z/8AA/8AB,
journal, barreiras e entrada/sanitização de autenticação permanecem obrigatórias.

## P3.15D.8AB — barreira reforçada, worker bloqueado e preflight de leitura

O coordenador PowerShell permanece o único dono previsto do ciclo de vida;
nenhum adaptador de start/stop foi habilitado. Uma contraprova offline mostrou
que o antigo atributo `executor_previsto` ainda devolvia uma função executável
legada e alcançava Popen (inteiramente simulado). A 8AB fecha essa rota: tanto
`executar` quanto `executor_previsto` sempre recusam, antes de processos ou
arquivos de log. O mecanismo previsto agora é identificado por metadado textual
`mecanismo_reutilizado`. O teste antigo de identidade de ponteiro foi atualizado
para exigir a barreira, não para ocultar a contraprova. Não há chave de ambiente,
JSON, opção CLI, parser permissivo ou mock de autorização usado pela barreira.
Ela protege as entradas suportadas do adaptador; não é restrição de sistema
operacional contra alguém que modifique o código Python ou execute comandos próprios.

`core/worker_8t_preparado.py` separa o worker do supervisor. Não possui start,
stop, conexão, migration ou controle de processos. A entrada operacional e a
solicitação de senha permanecem incondicionalmente bloqueadas. O contrato exige
conexão protegida já atestada e IDs inteiros exatamente (1,1,1), sem aceitar bool.
O helper `validar_descartavel` é somente teste de duas strings já fornecidas:
reutiliza o inicializador 8U, com guardas antes de setup único e validate_password
depois. Não busca usuários, não muda senha e não autentica. O worker não muda
parâmetros de uma conexão recebida; a seleção inicial de settings no processo
descartável continua a cargo do inicializador protegido existente.

A futura entrada operacional deve conservar getpass duplo sem fallback, igualdade
exata, autenticação real CSRF, snapshots comerciais e OnboardingStatus. Essa
operação ainda não está habilitada: o helper de validação não substitui um login
nem comprova identidade de usuário no banco. Não há consulta a banco nesta etapa.

### Preflight manual separado, somente para análise

Arquivo: `scripts/homologacao/Preflight-LeituraPostgresql.ps1`.
Execução futura exclusivamente manual pelo proprietário, em PowerShell comum
do VS Code, sem administrador. O agente não executa o procedimento fora do
AppContainer nem contra o cluster preservado nesta preparação.

```powershell
powershell.exe -NoProfile -File "C:\Gereigreja\scripts\homologacao\Preflight-LeituraPostgresql.ps1"
$LASTEXITCODE
```

Não alterar ExecutionPolicy ou solicitar elevação automaticamente se houver
recusa. Dependências: Windows PowerShell 5.1 e cmdlets nativos. O script carrega
somente as funções 8Y/coordenação; não chama a simulação, supervisor ou journal.
Não usa Python, Django, SQL, rede de banco ou worker. Seu resultado não é
consumível pelo coordenador como autorização de start.

Verificações previstas (testadas com substitutos/fixtures, não no ambiente real):
Windows, versão PowerShell, contexto efetivamente não administrador, nomes de
variáveis herdadas incompatíveis, RUN_ID/alvo fixos, diretórios canônicos
existentes sem reparse, binários 17.6 e hashes congelados na preparação histórica,
identidade offline 7714408141576184216, shut down, ausência de postmaster.pid,
backup conforme seu manifesto preservado e porta contemporânea por 8Y.
Não se compara o backup antigo aos arquivos atuais de WAL/dados; verifica-se a
integridade do próprio backup contra o manifesto aprovado, sem modificá-lo.

A lista positiva nativa aceita somente postgres --version, pg_ctl --version,
pg_controldata --version e pg_controldata com o data directory exato. Não há
shell ou argumento arbitrário; start, stop e equivalentes são recusados antes
de processos. O filho recebe ambiente mínimo e LC_ALL=C, sem variáveis libpq.
Os hashes de binários e do manifesto vieram dos auxiliares históricos; qualquer
mudança requer revisão, nunca atualização silenciosa para conseguir aprovação.
Comando de leitura com erro/timeout torna o resultado indeterminado; não existe
kill ou stop automático, inclusive para resolver timeout.

O manifesto é autenticado pelo SHA256 aprovado antes do parsing. Caminhos
absolutos, escapes, ADS, duplicados, nomes sensíveis e reparse são recusados.
Somente arquivos dentro de backup/data são hashados, sem interpretar conteúdos
de catálogos e sem ler pgpass ou arquivos dotenv. Arquivos ausentes/extras e
hash divergente bloqueiam a análise. Falha de permissão não vira ausência.

Após as inspeções, o próprio processo chama novamente o verificador 8Y e consome
um recibo novo em memória: duas amostras, IPv4/IPv6, código 0, LIVRE e nenhum
listener. JSON/captura antiga não são entradas aceitas. Não há reserva de porta,
listener de teste, certificado online, escrita no cluster/backup ou journal de
start. A saída é somente JSON técnico sanitizado no terminal.

| Código | Estado | Consequência |
| --- | --- | --- |
| 0 | APROVADO PARA ANALISE | Inspeções de leitura passaram; AutorizaStart continua false. |
| 10 | BLOQUEADO | Divergência explícita, inclusive porta ocupada ou contexto elevado. |
| 20 | INDETERMINADO | Evidência incompleta, erro, formato inesperado ou permissão insuficiente. |

O preflight não comprova banco/role online: apresenta esses valores somente como
esperados. Não elimina corridas de porta/filesystem posteriores. Sucesso manual
não homologa start/stop nem senha/login e não autoriza reutilizar a evidência.
Continuam pendentes a revisão/habilitação futura dos executores e do worker,
journal operacional exclusivo e atestação online antes de qualquer operação.

### Regressões offline

Suítes novas: `tests.test_worker_8t_preparado` e
`tests.test_preflight_leitura_powershell`, junto das regressões 8U, porta Windows,
8Y, coordenação/journal 8AA e entrada/sanitização de credenciais. O worker é
exercitado em processos Python novos; somente strings sintéticas são utilizadas.
O PowerShell real carrega funções por AST e usa filesystem/binários/TCP simulados
para o fluxo; a integridade do backup também é exercitada sobre arquivos de texto
sintéticos no TEMP, sem cluster PostgreSQL. Nenhum main operacional foi executado.
Preservar fixtures/journals e alterações não rastreadas; não executar migrations,
login operacional, start/stop real ou o preflight manual automaticamente.

## P3.15D.8AA — dono único, estados e journal de teste durável

Preparação offline, não homologação operacional. A entrada do coordenador
continua fechada com exit 20; não há opção que habilite start real. O dono das
decisões é exclusivamente o PowerShell em `Preparar-CoordenacaoPostgresql.ps1`.
O adaptador Python em `core/adaptadores_coordenacao_offline.py` fornece planos e
validações; `executar()` sempre recusa. Não possui loop de supervisão nem chama
iniciar/encerrar de um segundo controlador. Reutiliza as verificações ativo/
encerrado de `ControlePostgreSQLPreparado` e identifica como executor futuro
`executar_ferramenta_sem_pipes`, sem acioná-lo.

Inspeção histórica: 8K (`recuperar_controlado.py`), 8O retomada 8P
(`validar_fixture_8o.py`), 8R (`diagnosticar_8r.py`) e 8T retomada 8U
(`redefinir_8t.py`) nos respectivos diretórios temporários preservados. Foram
comparados registros de lançamento/resultado e os caminhos de command,
identify, event e finally. 8K/O/R registraram um start e encerramento limpo;
8T retomada registrou zero starts. O/R possuem hash do supervisor no lançamento;
o registro examinado de K não traz esse hash. Nenhum supervisor histórico foi
reexecutado, editado ou adotado automaticamente como versão operacional.

### Estados e divisão de responsabilidade

Sequência normal: NAO_INICIADO → PREFLIGHT_APROVADO → PORTA_ATESTADA →
START_INTENCIONADO → START_EXECUTADO → IDENTIDADE_CONFIRMADA →
OPERACAO_AUTORIZADA → STOP_INTENCIONADO → STOP_EXECUTADO → ENCERRADO.
Falha leva a FALHA_BLOQUEADA; somente limpeza da instância própria comprovada
pode prosseguir. Transição direta para operação, segundo start, estado
desconhecido e reutilização do contexto são recusados. O registro durável da
intenção não significa start confirmado. Resultado incerto sem PID próprio
comprovado permanece bloqueado e exige intervenção; não sinalizar terceiros.

Start/stop futuros serão comandos únicos do adaptador, por decisão do
coordenador: `C:\Program Files\PostgreSQL\17\bin\pg_ctl.exe start -D <data
autorizado> -p <postgres.exe autorizado> -l <log exclusivo> -o "-h 127.0.0.1
-p 55439" -w -t 30` e `pg_ctl.exe stop -D <mesmo data> -m fast -w -t 30`.
O plano usa placeholder de log: não é comando operacional pronto. Nenhum plano
invoca os supervisores autônomos históricos. O executor futuro permanece
desabilitado, mesmo em testes; os testes chamam apenas fakes.

A verificação 8Y continua no mesmo processo/runspace, com nonce e referência
em memória e consumo único. Não há JSON externo ou journal usado como
autorização. Código/estado, duas amostras e IPv4/IPv6 permanecem obrigatórios.
As únicas escritas entre porta e start são as transições duráveis necessárias;
não há input, coleta de senha ou consulta externa adicional nesse intervalo.
O journal não reserva a porta: falha de bind/identidade impede a operação.

### Journal: somente diretórios descartáveis de teste nesta etapa

`New-GICoordTestJournal` aceita exclusivamente diretório vazio, filho direto
do TEMP real do processo, com nome `gereigreja-8aa-test-<guid hex de 32 posições>`.
Reparse points são recusados. Não existe fábrica de journal operacional.
Não foi criado journal no diretório do cluster real ou de seu backup.

Um claim exclusivo é criado com CreateNew/WriteThrough e Flush(true). Cada
transição é serializada com campos fixos: RUN_ID, identidade esperada, contexto,
sequência, estado anterior/novo, PID/geração e códigos de start/stop. Não recebe
mensagens arbitrárias nem dados da operação Django. Nenhuma credencial é incluída.

O registro usa arquivo .pending exclusivo, WriteThrough e Flush(true), publicação
por File.Move no mesmo diretório, sem sobrescrita, e novo Flush(true) do arquivo
publicado. A ação crítica só ocorre após o escritor retornar com sucesso.
Falha de publicação/sincronização bloqueia novas ações e preserva os arquivos.
Registros incompletos, diretórios anteriores e outro nonce de contexto não podem
ser reabertos para autorizar novo start. Não há limpeza automática ou retomada.

Os testes comprovam chamadas de sincronização, ordem, ausência de sobrescrita,
falha de escrita, intenção publicada sem start e preservação após interrupção.
Não comprovam persistência contra perda real de energia, caches de hardware ou
durabilidade de metadados em todo filesystem. A publicação depende do volume
local Windows; não houve homologação de SMB, nuvem ou disco produtivo.
Referências: [FileStream.Flush(Boolean)](https://learn.microsoft.com/dotnet/api/system.io.filestream.flush?view=netframework-4.8)
e [File.Move](https://learn.microsoft.com/dotnet/api/system.io.file.move).

### Identidade e operação Django

As atestações offline/online descritas na 8Z continuam obrigatórias. O adaptador
de preparação valida observações em memória com os helpers existentes; não
transforma uma tupla fornecida pelo chamador em prova de servidor real. O SQL
real futuro deve ser obtido da conexão protegida e usar a consulta corrigida
com host(inet_server_addr()), system_identifier e diretório independentes.
O módulo não abre conexão nem inicializa Django durante importação.

`ContratoDjango8T` é imutável para settings/usuário/perfil/Ministério. Exige o
backend protegido, alvo exato e atestado vinculado ao mesmo objeto conexão e
ao estado OPERACAO_AUTORIZADA. Não possui connect, start, stop ou entrada de
senha. Seu executar permanece bloqueado: foi preparado somente o contrato.
As guardas 8U, setup único antes de validate_password, dupla confirmação oculta,
UPDATE exclusivo, login único CSRF, snapshots e onboarding deverão ser mantidos
na implementação futura da operação, sem copiar o loop de ciclo de vida da 8T.
Nenhuma autenticação de produção foi modificada.

Interrupção durante operação/online entra no finally. Stop requer PID, geração,
executável, diretório e endpoint da instância própria. Antes dele há intenção
durável; depois, retorno, identidade encerrada e nova porta livre. Se a identidade
ou o journal estiver indeterminado, não forçar stop, kill ou recuperação. Falha
de journal pode exigir intervenção mesmo com instância conhecida; não ignorar
a necessidade de registro para "resolver" silenciosamente o estado.

### Testes e próximos passos

Além das regressões 8U/8Y/8Z/controle, executar
`tests.test_integracao_coordenacao_offline` e
`tests.test_journal_coordenacao_powershell`, exclusivamente com guardas de rede,
dotenv e banco. Os journals destes testes são preservados no TEMP, sem exclusão.
Para retenção verificável entre processos AppContainer, fixar TEMP/TMP somente
no ambiente do filho de teste, antes dos imports, para diretório descartável
explícito fora do repositório/cluster/backup. Não alterar o Windows ou o pai.
Os filhos continuam criando apenas subdiretórios `gereigreja-8aa-test-<guid>`;
não reutilizar diretórios anteriores nem limpar evidências automaticamente.
Não usar o cluster real, nem a porta 55439 para listeners de teste.

Continuam pendentes: revisão e habilitação separada dos adaptadores operacionais,
diretório/journal exclusivo de uma nova execução, vínculo do worker Django sem
start/stop próprio, supervisão real de interrupção/timeout e validação manual no
PowerShell comum. Nenhum componente externo ao AppContainer foi iniciado aqui.
Habilitação exige nova autorização específica; não basta remover uma flag.
O comando `-Plano` da 8Z continua apenas informativo, com exit 20. A próxima
autorização mínima deve delimitar revisão/habilitação e preflight manual somente
leitura; start, senha e login continuam exigindo autorização posterior própria.

## P3.15D.8Z — preparação da coordenação manual, fechada para execução real

`scripts/homologacao/Preparar-CoordenacaoPostgresql.ps1` contém o contrato e a
máquina de estados testável da coordenação, **sem adaptadores operacionais**.
Invocação direta, inclusive com `-Plano`, apenas descreve a preparação e encerra
com código 20. Não consulta a porta, não lê o cluster e não inicia processos.
Não é um substituto autorizado do supervisor 8T, nem um lançador pronto para reset.

Comando de inspeção proposto, somente após nova autorização manual:

```powershell
powershell.exe -NoProfile -File "C:\Gereigreja\scripts\homologacao\Preparar-CoordenacaoPostgresql.ps1" -Plano
$LASTEXITCODE
```

O código 20 deste comando significa execução real deliberadamente bloqueada.
Não usar bypass de política, elevação, serviço, tarefa ou broker para executá-lo.
O agente não executa componentes fora do AppContainer nesta preparação.

### Responsabilidade única e integração ainda pendente

Supervisor efetivamente inspecionado:
`%TEMP%\gereigreja-p315d8t-retomada-8u-a63388b04844\redefinir_8t.py`.
Ele já usa `InicializacaoSenhaProtegida`, mantém dupla entrada oculta, atestação
offline/online, snapshots, guarda de UPDATE exclusivo e login único com CSRF.
Também é dono do start/stop e dos claims consumidos. Foi preservado intacto.
Chamá-lo dentro de outro dono do start pode produzir dupla inicialização.

Antes de habilitar uma execução real será necessário revisar uma nova cópia
auxiliar: extrair somente a operação 8T, mantendo o supervisor existente como
referência de equivalência, e escolher um único dono do ciclo PostgreSQL.
Não basta autorização para remover a recusa: os adaptadores de identidade,
journal durável, processo e operação precisam ser implementados e testados.
Nenhum adaptador real foi registrado nesta etapa. Não há comando de start pronto.

### Porta atual no mesmo contexto

O desenho futuro carrega as funções do verificador 8Y no mesmo processo e
runspace PowerShell da coordenação. `Get-GICoordReceipt` chama diretamente
`Invoke-GIPortCheck`, sem ler arquivo, string JSON, captura ou LASTEXITCODE antigo.
O código 0 é o `CodigoSaida` da própria chamada, cujo mapeamento para o exit do
8Y foi testado. Exigem-se LIVRE, porta/RUN_ID exatos, duas amostras válidas,
nenhum listener e famílias 2/23. O verificador 8Y continua exigindo evidência
de ambas as famílias, sem afirmar completude absoluta do provider.

O recibo existe só em memória: referências de objeto, nonce novo, PID, runspace
e consumo único vinculam consulta e decisão. Cópia serializada, outro contexto,
outro processo/runspace ou recibo consumido são recusados. Não é protocolo de
IPC, autorização por arquivo ou proteção contra código malicioso dentro do
próprio processo; pressupõe código local revisado e operador autorizado.
Timestamps não autorizam start. O desenho não faz reserva de porta e continua
sujeito a corrida entre a última consulta e a inicialização efetiva.

### Sequência futura dos adaptadores (não executada)

1. Preparação da operação: ambiente filho explícito, sem configurações herdadas
   perigosas; guardas dotenv/rede/Stripe/banco antes do setup único do Django;
   dupla confirmação oculta e validação real antes da última consulta de porta.
2. Offline: comprovar caminho canônico, ausência de reparse/tablespaces/includes
   inesperados, binários 17.6 e hashes aprovados, cluster
   `7714408141576184216`, estado shut down, ausência de postmaster e processo,
   SCRAM e parâmetros fixos. Validar integralmente o backup já preservado em
   `%TEMP%\gereigreja-p315d8k-backup-a63388b04844-20261202T164607Z`, sem modificá-lo.
   Ausência de libpq/DATABASE_URL e outros overrides é obrigatória. As flags
   dos testes são somente contratos sintéticos, não substituem essas inspeções.
3. Persistir intenção exclusiva com criação sem sobrescrita, flush/fsync e
   referência ao contexto, antes da consulta final da porta. `Duravel=true` em
   uma simulação não comprova persistência; o adaptador real permanece pendente.
4. Consulta atual da porta no próprio PowerShell, validar e consumir recibo.
   Nenhuma espera por input ou consulta externa entre gate e start; a 8AA
   acrescenta as escritas duráveis essenciais das transições antes do comando.
5. Start único pelo controlador com handles/timeout já revisados; capturar PID,
   geração do processo, executável e datadir reais. Não confundir PID de pg_ctl
   com postmaster. Identificar novamente a instância antes da atestação online.
6. Online: conexão exclusiva `127.0.0.1:55439`, banco
   `p313_a63388b04844_test`, role `p313_test`; reutilizar as guardas e
   `atestar_identidade_postgresql` com `host(inet_server_addr())`, diretório e
   system_identifier independentes, antes de ORM. Confirmar versão 17.6.
   Contratos compostos devem manter a origem de cada prova; não preencher
   identidade online com constantes locais para simular uma consulta.
7. Operação 8T isolada: usuário/perfil/Ministério 1, somente password e efeitos
   técnicos autorizados, set_password/check_password, um login CSRF, snapshots
   comerciais e onboarding intactos. Sem Stripe, gestão da assinatura ou recompra.
8. Finally: identificar novamente PID/geração/endpoint/diretório antes de stop
   fast. Confirmar retorno, PID ausente, porta livre por nova consulta, ausência
   de postmaster.pid e shut down offline; preservar tudo. Processo duvidoso ou
   start com resultado incerto não autoriza sinalizar terceiros, repetir start,
   remover PID, recuperação forçada ou exclusão. Exigir intervenção explícita.

`Invoke-GICoordSimulation` testa essa ordem com scriptblocks sintéticos, sem
implementar executores externos. Valores de propriedade do processo são copiados
para evitar alias mutável. Falhas online e interrupção simulada entram no finally;
falha de stop invalida o resultado. Encerrar à força o terminal ou o processo
controlador não foi homologado por essas simulações.

Regressões: `tests.test_coordenacao_powershell_manual`, junto das suítes 8Y,
porta Windows e controle PostgreSQL. Carga de funções por AST, providers e
adaptadores simulados; nenhum script operacional, serviço ou banco é executado.
Os testes de Git comparam apenas caminhos/tamanho/mtime dos não rastreados;
não leem conteúdos sensíveis nem usam operações destrutivas de versionamento.

## P3.15D.8Y — verificador PowerShell manual, sem integração ao supervisor

O proprietário deve executar `scripts/homologacao/Verificar-PortaPostgresql.ps1`
somente no terminal comum do VS Code, inicialmente sem administrador. O agente
não está autorizado a executá-lo operacionalmente fora do AppContainer.
Não iniciar serviços, senha ou login a partir do resultado. Não há consumo de
arquivo externo, canal de aprovação ou integração automática ao supervisor.

Comando proposto para execução manual a partir de `C:\Gereigreja`:

```powershell
powershell.exe -NoProfile -File "C:\Gereigreja\scripts\homologacao\Verificar-PortaPostgresql.ps1"
$LASTEXITCODE
```

Suporte: Windows PowerShell 5.1, sem Pester ou dependências adicionais. A sintaxe
de funções e o bloco de saída foram testados em PowerShell 5.1 com providers
simulados; PowerShell 7 e execução operacional no VS Code ainda não homologados.
Se a política local recusar o arquivo, preservar a recusa e informar o erro:
não usar ExecutionPolicy Bypass nem alterar política ou elevar automaticamente.
O AppContainer recusou o carregamento normal do arquivo durante os testes.
Por isso os testes usam o parser oficial para carregar apenas funções e para
exercitar o bloco de saída com resultado simulado; não executam o main real.

O script registra RUN_ID, porta fixa 55439, versão PowerShell, elevação atual,
UTC de cada amostra, contagens e listeners do alvo. Não imprime nome do usuário,
caminho de processo, linha de comando, ambiente, credencial ou mensagens brutas
de exceção. Não grava arquivos nem transmite resultados. Consultas locais:
Get-NetTCPConnection e, somente para PIDs de listeners do alvo, Win32_Process
via CIM (ProcessId, Name e CreationDate). Nunca encerra um processo.

São duas consultas completas, separadas por 200 ms. O contrato conservador
exige registros válidos de ambas as famílias IPv4/IPv6 para alegar cobertura.
Provider vazio, família não comprovada, PID ausente/divergente, falha de consulta
ou mudança de listener/identidade tornam o resultado INDETERMINADA. Instalação
sem registros IPv6 pode portanto permanecer indeterminada mesmo com IPv6
desabilitado; não presumir essa condição como autorização para ignorá-lo.
Vínculos 0.0.0.0, ::, loopback e demais endereços do alvo contam como ocupação.
São comparados endpoint, PID, nome do processo e criação, não a contagem TCP
global. Falha de CIM preserva o listener observado com identidade indeterminada.

| Código | Estado | Interpretação |
| --- | --- | --- |
| 0 | LIVRE | Nenhum listener observado nas duas amostras válidas e concordantes. |
| 10 | OCUPADA | Listener e identidade concordantes; não encerrar o processo. |
| 20 | INDETERMINADA | Evidência insuficiente ou divergente; não liberar start. |

LIVRE não significa porta reservada. As consultas não eliminam corridas
posteriores nem comprovam completude absoluta do provider/kernel ou identidade
PostgreSQL. Não são equivalentes à atestação do supervisor. Uma futura retomada
precisa de autorização específica, verificação contemporânea, identidade do
cluster e validação independente de PID/endpoint após eventual start.
Não aceitar uma captura manual antiga como autorização permanente.

Regressão offline: `tests.test_porta_powershell_externo`, com TCP/CIM simulados,
incluindo carga somente de funções por AST, erros, duas amostras, IPv4/IPv6,
PIDs e códigos reais do bloco de apresentação com resultado simulado. Nenhum
listener na porta 55439, conexão de banco, start ou operação comercial é feito.

## P3.15D.8V — atestação local de porta no Windows

`core.porta_homologacao_windows` é auxiliar opt-in, sem Django, banco ou start.
Não substituir os supervisores consumidos nem remover seus claims. Uma futura
retomada deve integrar o auxiliar em uma cópia nova e preservar a atestação
independente de PID, executável, diretório, endpoint e system_identifier após start.

A API original usava AF_INET=2 e TCP_TABLE_OWNER_PID_LISTENER=3, combinação
válida, não OWNER_PID_ALL=5. O retorno DWORD agora é explícito. Não foi
demonstrado que a ausência desse restype causasse erro 5: a chamada corrigida
também retorna ERROR_ACCESS_DENIED com classes 3/5 e famílias 2/23. Python
3.13.2 de 64 bits apresenta DWORD/BOOL de quatro bytes, compatíveis com a ABI.
Foram comprovados TokenIsAppContainer=true e TokenElevation=false no processo
de diagnóstico. AppContainer é uma hipótese sustentada para a restrição, não
prova causal isolada sem comparação fora desse contexto. Não exigir administrador.

O contrato corrigido requer enumeração IP Helper IPv4 **e** IPv6, PID positivo,
buffers/contagens válidos, confirmação CIM por Get-NetTCPConnection em Listen
e concordância entre duas amostras sucessivas. Qualquer erro, timeout, ausência
de PID, formato inesperado ou mudança de amostra mantém estado indeterminado.
Listeners IPv4 wildcard e IPv6 são tratados conservadoramente como ocupação.
A saída registra somente endpoint/PID e códigos, não linhas arbitrárias de erro.
O subprocesso CIM não recebe settings, variáveis PG, proxies ou PSModulePath.

Neste ambiente, CIM também falhou e netstat retornou apenas cabeçalho, apesar
de exit code zero. Esse resultado não comprova ausência de listeners: netstat
não é fallback autorizado. Uma listagem CIM totalmente vazia também é recusada
por não comprovar funcionamento do provider. Erro 5 nunca vira lista vazia.

`exigir_livre()` recusa start diante de ocupação/incerteza. `exigir_pid()` exige
exclusivamente listener 127.0.0.1 com PID esperado e fontes concordantes; não
substitui a identidade PostgreSQL. A dupla amostragem detecta algumas corridas,
mas não elimina a janela entre verificação e bind do PostgreSQL.

O diagnóstico opcional `bind_efemero()` usa somente 127.0.0.1:0, nunca listen,
fecha o socket em finally e não pode autorizar start. Não realiza bind na 55439.
Nenhum listener real foi criado na 55439 nesta etapa. Bind livre não identifica
PID, não comprova ausência de listener IPv6 e não é equivalente à enumeração.

Regressões sem Django, migrations ou bancos:

```powershell
.venv/Scripts/python.exe -B -m unittest tests.test_porta_homologacao_windows
```

Executar com guardas de dotenv/rede/banco desde o início, conforme o lançador
protegido desta família. Os testes de IP Helper/CIM usam respostas sintéticas;
o único socket real é efêmero, sem listen, e sua liberação é conferida.
Antes de nova autorização da 8T, obter atestação suficiente em contexto local
normal, inicialmente sem elevação. Não alterar ACLs/capabilities, não iniciar
PostgreSQL nem retomar senha/login automaticamente para testar essa hipótese.

Referências: [GetExtendedTcpTable](https://learn.microsoft.com/windows/win32/api/iphlpapi/nf-iphlpapi-getextendedtcptable),
[Get-NetTCPConnection](https://learn.microsoft.com/powershell/module/nettcpip/get-nettcpconnection),
[AppContainer](https://learn.microsoft.com/windows/win32/secauthz/appcontainer-isolation).

## P3.15D.8S — origem e preservação da entrada sintética

O script histórico efetivamente utilizado, `p315d8b_preparar_v2.py`, recebe uma
única entrada por `getpass`, recusa vazio/prefixos de credencial Stripe, aplica
`validate_password`, chama `u.set_password(senha)` e salva somente `password`.
Confere `u.check_password(senha)` dentro da transação. Seu recibo preservado
registra sucesso e username sintético esperado. Essa conferência verifica a
mesma variável em memória; não equivale à confirmação por segunda digitação.
O script consumido não foi alterado nem executado na auditoria.

A 8R recebe `getpass` em thread e entrega a mesma string por Queue ao payload
`password`. Não aplica strip, normalização Unicode, conversão manual de encoding
ou limite próprio de tamanho. O campo password de AuthenticationForm usa
`strip=False`. Set_password faz o processamento normal do Django; MD5 utiliza
UTF-8 sem normalização. Os dois procedimentos selecionam os settings protegidos
PostgreSQL que herdam MD5PasswordHasher dos settings de teste. O identificador
do formulário é `user.username`, não um e-mail diferente.

Diferenças de proteção: o script antigo não convertia GetPassWarning em erro;
assim, um fallback de stdin poderia continuar. A 8R vincula stdin/__stdin__ à
console e recusa esse aviso, além de recusar entrada vazia ou fora do prazo.
Não existe evidência de fallback na definição histórica. Não reutilizar o
script antigo para redefinir credenciais; qualquer nova definição exige
autorização própria e deve manter entrada sem fallback e confirmação oculta.

Win_getpass encerra no primeiro Enter, trata Backspace e Ctrl+C e preserva os
demais caracteres recebidos. Colagem multilinha, edição por teclas não textuais
e diferenças de composição Unicode são hipóteses de entrada, não causas
comprovadas do invalid_login histórico. Unicode visualmente equivalente pode
conter sequências distintas e é propositalmente tratado como senha distinta.
Unidades surrogate inválidas não são corrigidas silenciosamente e podem causar
erro de encoding; isso não foi demonstrado nas entradas históricas.

Validação 8S: 13 testes aprovados, zero falhas/erros/ignorados, com oito conjuntos
de dados descartáveis. Oito testes permanentes em
`tests.test_login_diagnostico_probe.EntradaCredencialSinteticaTests` exercitam
win_getpass real com msvcrt simulado, User não persistido, validadores, RequestFactory
e campo password, sem executar uma view de login. Outros cinco testes temporários
executam somente fragmentos AST de entrada/set_password/Queue dos scripts reais,
sem importar seus mains ou executar seus comandos. Nenhuma conexão de banco,
migration, servidor ou tentativa de login foi realizada. Guardas recusam dotenv,
rede/Stripe e drivers de banco antes do setup. Valores e hashes não são impressos.
Não é homologação física do teclado, IME ou clipboard Windows.

Não foi encontrada transformação indevida a corrigir no auxiliar atual.
Sem guardar as entradas originais, não é possível compará-las retroativamente.
Evitar repetição de login às cegas; se a credencial não puder ser confirmada pelo
proprietário fora do chat, preferir procedimento separado e explicitamente
autorizado de redefinição somente do usuário sintético. A 8S não o autoriza.

## P3.15D.8Q — diagnóstico offline do login do probe

`/accounts/login/` resolve para `contas.views.RoleAwareLoginView`, que herda
`django.contrib.auth.forms.AuthenticationForm`: campos `username` e `password`,
POST com `csrfmiddlewaretoken`. O campo oculto `next` é opcional. O rótulo de
e-mail segue a convenção do cadastro; o backend padrão é `ModelBackend` e o
identificador efetivo continua sendo `auth.User.USERNAME_FIELD = username`.
Formulário inválido renderiza novamente HTTP 200; isso não identifica sua causa.
Perfil/Ministério/atuações orientam o destino depois da autenticação, sem
substituir a verificação de credenciais e de usuário ativo.

`core.settings_test` configura somente `MD5PasswordHasher`. Tanto
`core.settings_test_postgresql` quanto `core.settings_stripe_homologacao` herdam
essa lista por `settings_test_migrations`; não há override adicional de hasher.
O script preservado `p315d8b_preparar_v2.py` seleciona os mesmos settings
PostgreSQL e usa `set_password`, seguido de `check_password`, sem override de
hashers. Isso demonstra compatibilidade entre os caminhos de configuração
inspecionados, mas não confirma o algoritmo atualmente armazenado nem a senha
digitada na tentativa 8I. Nenhum hash do cluster foi consultado na 8Q.

`DiagnosticoLoginProbe`, em `core/probe_assinatura_existente.py`, observa os
resultados reais de formulário e CSRF somente durante o probe. Não revalida o
formulário nem altera decisões da view/middleware. Usa `context_data` e hooks
temporários para cobrir inclusive ausência de `response.context` e redirects.
Preserva apenas classe, nomes de campos, códigos catalogados, status/rota,
redirect sem query string, booleans de autenticação/sessão e resultado CSRF.
Não copia mensagens, parâmetros de erro, formulário submetido, cookies, tokens,
senha, hash ou conteúdo de sessão. Código desconhecido é mascarado.

O diagnóstico é anexado à exceção antes da asserção de status do login. O
lançador opt-in preserva falhas em `p315d8q-diagnostico-login.json`, com criação
exclusiva; supervisores temporários futuros também devem salvar o atributo
`diagnostico_login` da exceção em seu próprio diretório de evidências. Não
reutilizar supervisores/claims consumidos, remover claims ou atualizar hashes
congelados apenas para permitir nova tentativa.

Para eventual conferência futura do algoritmo, exigir nova autorização para
reabrir somente o cluster a63388b04844 e atestar sua identidade antes de uma
transação READ ONLY. Consulta mínima proposta, ainda não executada no cluster:

```sql
SELECT is_active,
       CASE
         WHEN split_part(password, '$', 1) IN
              ('md5', 'pbkdf2_sha256', 'pbkdf2_sha1', 'argon2', 'bcrypt_sha256', 'scrypt')
           THEN split_part(password, '$', 1)
         WHEN left(password, 1) = '!' THEN 'inutilizavel'
         ELSE 'desconhecido'
       END AS algoritmo
FROM auth_user WHERE id = %s AND username = %s
```

Parâmetros imutáveis: usuário 1 e username sintético do RUN_ID. O CASE retorna
somente nomes catalogados, nunca o digest/salt; não retornar `password` ou
`split_part` sem o CASE. Uma futura tentativa de login com senha oculta/CSRF
precisa de autorização própria e mantém o ponto de parada antes de qualquer
GET de assinatura ou POST de recompra se a autenticação falhar. A 8Q não
autoriza reconexão, redefinição de senha ou mudança de hashers.

Validação 8Q: 113 testes relacionados aprovados, zero falhas/erros/ignorados,
incluindo 17 novos. Usado `core.settings_test`, esquema criado diretamente dos
models em SQLite `:memory:` com Site sintético, sem executor de migrations.
Guardas de dotenv, rede/SDK Stripe, driver PostgreSQL e conexão SQLite persistente
instaladas antes da inicialização. Django check protegido com
`core.settings_local`, sem acesso ao banco: nenhum problema. HTTP 200 foi
reproduzido para causas diferentes; a causa da tentativa antiga continua
indeterminada, pois não houve captura de erros do formulário naquela execução.

## P3.15D.8N — catálogo SQL auditado da fixture, sem PostgreSQL

O erro da 8M foi reproduzido offline: `secretaria_pessoa` usa **chave** como PK,
não id. O modelo e `secretaria/0001_initial.py` concordam; Membro é proxy de
Pessoa, sem outra tabela. Os demais nomes abaixo foram conferidos individualmente
em `_meta.db_table`, `_meta.pk.column`, campos concretos, `target_field.column` e
relações do Django. Não foi inferido `_id` por concatenação de nome lógico.

Fonte única: `core/consultas_fixture_homologacao.py`. Não importa Django, não abre
conexão e não integra regras comerciais. Contém 15 consultas parametrizadas para
RUN_ID `a63388b04844`, Ministério/usuário/perfil/Pessoa/Igreja 1 e plano 2.
O script temporário consumido na 8M foi preservado em cópia com hash antes de
receber os novos nomes de consulta. Sua execução/importação está fechada por
padrão; NÃO reutilizar journals, claims ou a autorização consumida da 8M.

### Modelo → tabela → PK → colunas auditadas

Nesta matriz, os nomes de coluna são físicos. A matriz completa de referências
também é exportada em `auditoria-consultas.json`/`auditoria-consultas.csv` no
diretório temporário `gereigreja-p315d8n-a63388b04844`; não contém dados de clientes.

| Modelo | Tabela | PK | Colunas utilizadas |
|---|---|---|---|
| Ministerio | configuracao_ministerio | id | id, ativo, administrador_principal_id, stripe_customer_id |
| Igreja | configuracao_igreja | id | id, ministerio_id |
| Pessoa / proxy Membro | secretaria_pessoa | chave | chave, igreja_id, status_pessoa_id |
| StatusPessoa | secretaria_statuspessoa | id | id, nome |
| User | auth_user | id | id, username, is_active, is_superuser |
| PerfilUsuario | configuracao_perfilusuario | id | id, user_id, ministerio_id |
| Group | auth_group | id | id, name |
| User.groups.through | auth_user_groups | id | id, user_id, group_id |
| Group.permissions.through | auth_group_permissions | id | id, group_id, permission_id |
| User.user_permissions.through | auth_user_user_permissions | id | id, user_id, permission_id |
| Permission (somente alvo referencial) | auth_permission | id | id; não há SELECT dessa tabela |
| Plano | configuracao_plano | id | id, codigo_plano, ativo, preco_mensal, limite_membros, limite_igrejas, stripe_product_id, stripe_price_id_mensal e seis flags permite_modulo_* |
| AssinaturaMinisterio | configuracao_assinaturaministerio | id | id, ministerio_id, plano_id, status, ciclo_pagamento, id_transacao_gateway, data_inicio, data_fim |
| AlteracaoAssinaturaPaga | configuracao_alteracaoassinaturapaga | id | id, ministerio_id, plano_solicitado_id, stripe_customer_id, stripe_subscription_id, stripe_invoice_id, valor_minor, moeda, estado_pagamento, estado_ativacao, periodo_inicio, periodo_fim |
| HistoricoAssinatura | configuracao_historicoassinatura | id | id, ministerio_id, plano_id, alteracao_paga_id, stripe_invoice_id, status, valor, data_inicio, data_fim |
| EventoStripeProcessado | configuracao_eventostripeprocessado | id | id, ministerio_id, evento_id, tipo, objeto_id |
| OnboardingStatus | configuracao_onboardingstatus | id | id, usuario_id, etapa_atual, etapas_concluidas, data_inicio, data_ultima_acao |

FKs: Igreja.ministerio → Ministerio.id; Pessoa.igreja → Igreja.id;
Pessoa.status_pessoa → StatusPessoa.id; PerfilUsuario.user (OneToOne) → User.id;
PerfilUsuario.ministerio → Ministerio.id; OnboardingStatus.usuario (OneToOne) →
User.id; throughs de usuários/grupos/permissões → suas PKs id. Assinatura tem FKs
para Ministerio/Plano; alteração para Ministerio/Plano solicitado; histórico para
Ministerio/Plano/Alteracao; recibo de evento para Ministerio. Os campos físicos
de cada FK constam de ESQUEMA e são confrontados com os metadados reais.

### Contrato de cada consulta

Todas usam SELECT, placeholders `%s` e parâmetros imutáveis do ensaio. Antes de
cada execução, o auxiliar exige `SHOW transaction_read_only = on`. A conexão deve
ter sido atestada pela 8L e permanecer em transações READ ONLY; o catálogo não
substitui as guardas de conexão/identidade nem cria transações/conexões próprias.

| Nome | Relações/filtro | Cardinalidade e resultado esperado |
|---|---|---|
| ministerio | Ministerio.id=1 | 1; ativo, administrador 1, Customer conciliado |
| igrejas | Igreja.ministerio_id=1 | 1; Igreja 1 no Ministério 1 |
| pessoa | Pessoa → Igreja e StatusPessoa; chave=1 e Igreja.ministerio_id=1 | 1; chave 1, Igreja 1, Ativo |
| consumo | Mesmo caminho; Ministério 1 e LOWER(Status.nome)=ativo | 1 linha agregada; valor 1, sem inativos/igrejas de outro Ministério |
| usuario_perfil | Perfil.user → User; User 1, Perfil 1, Ministério 1 | 1; username sintético, ativo, sem superuser |
| grupos | Group ← through → User ← Perfil; usuário 1/Ministério 1 | 1..N; inclui Admin Ministerio |
| plano | Plano ← Assinatura; Ministério 1, plano 2 e código p315d_a63388b04844 | 1; ativo, mensalidade 10, limites 2/1, somente Secretaria, Price correto |
| assinatura | Assinatura.ministerio_id=1 | 1; plano 2, ativa/mensal, Subscription e período conciliados |
| alteracao | Alteracao.ministerio_id=1 | 1; plano 2, Customer/Subscription/Invoice corretos, 1000 centavos BRL, confirmada/ativada, período correto |
| historico | Historico.ministerio_id=1 | 1; plano 2, alteração 1, invoice correspondente, paga, valor 10 e período correto |
| catalogo_stripe_local | Plano ← Assinatura; Ministério 1, plano 2 e código do RUN_ID | 1; Product e Price já conciliados, sem consulta remota |
| eventos | EventoStripeProcessado.ministerio_id=1 | 2; recibos invoice.paid e checkout.session.completed anteriores |
| onboarding | Onboarding.usuario → User ← Perfil; usuário 1/Ministério 1 | 1; registro 1 e campos preservados antes/depois |
| permissoes_grupos | Group ← through → User ← Perfil, LEFT JOIN Group.permissions; usuário 1/Ministério 1 | 1..N; IDs/nome/permissões, comparação antes/depois sem concessões |
| permissoes_diretas | User.user_permissions → User ← Perfil; usuário 1/Ministério 1 | 0..N; IDs existentes preservados antes/depois |

Não existe uma tabela Invoice inferida. O vínculo local é conferido por
AlteracaoAssinaturaPaga.stripe_invoice_id, HistoricoAssinatura.stripe_invoice_id
e recibos de evento. Product e Price são campos de Plano. Nenhum objeto Stripe
é criado, recuperado ou modificado. As três consultas técnicas finais repetem os
mesmos contratos: 15 consultas únicas, 18 leituras no roteiro de comparação.

### Correções e limites de segurança

- Corrigidas as referências SELECT/WHERE de Pessoa para chave.
- Plano e catálogo agora têm filtro ministerial explícito pela assinatura,
  além de ID/código do plano do RUN_ID. Plano compartilhado não mistura tenants.
- JOINs entre FKs do mesmo usuário usam caminho explícito por auth_user, sem
  mudar a política de autorização ou os valores esperados.
- Auditor de subconjunto restrito rejeita coluna/tabela/PK/FK/JOIN inválidos,
  escopo ministerial ausente, outro conjunto de parâmetros, literais no WHERE,
  OR/UNION/subqueries/comentários/múltiplos comandos, funções não previstas e
  operações de escrita. Somente COUNT(*) e LOWER são necessários nos SELECTs.
- Executor recebe somente nome do catálogo, confere READ ONLY e cardinalidade/
  largura do resultado. Valores comerciais continuam sendo comparados pelo
  supervisor com as evidências 6F/8B/8E/8K, sem tentar corrigir registros.

### Migrations e comprovação offline

MigrationLoader(None) reconstrói o estado em memória, sem executor, SQL ou
RunPython de dados. Os contratos são comparados com models, estado final das
migrations e estado com configuracao limitado à 0046. A cadeia 0043 → 0044
cria EventoStripeProcessado com PK id/evento_id único; 0045 cria alteração paga,
seus FKs e os vínculos opcionais/únicos de invoice no histórico; 0046 acrescenta
requisicao_checkout e checkout_tentado_em, que não precisam ser selecionados
por esta validação. Arquivos não rastreados foram lidos e preservados; nenhuma
migration foi executada ou alterada.

SQLite estritamente :memory: recebe um esquema mínimo derivado de nomes,
tipos, PKs e FKs dos modelos, com dois Ministérios, plano compartilhado e pessoas
ativas/inativas. As 15 consultas compilam e executam, sem misturar tenants.
O SQL antigo p.id falha nesse esquema; o novo p.chave funciona. DDL/INSERT de
preparo pertencem somente ao teste unitário em memória, nunca ao banco preservado.
PRAGMA query_only reforça a recusa de escrita no teste, sem fingir equivalência
com transação PostgreSQL READ ONLY. O dump de dados não muda após as leituras.

Resultado 8N: 55 testes aprovados, zero falhas/erros/ignorados, sendo 19 novos
testes estruturais/funcionais do catálogo, 10 do comparador, 16 do controle e
10 das guardas P3.13. Nenhum teste HTTP foi executado. Django check protegido
com core.settings_local, conexões e sockets bloqueados: sem problemas.
git diff --check sem erros (avisos CRLF/LF preexistentes). Evidências finais:
`final8n2.json`/`final8n2.log` no diretório temporário de evidências da 8D.

SQLite NÃO prova tipos/adaptação de datetime/Decimal/JSON, catálogo aplicado,
collation, permissões ou comportamento integral do PostgreSQL 17.6. Na próxima
abertura autorizada, conferir primeiro os nomes/PKs/FKs físicos nos catálogos
PostgreSQL, filtrados somente às tabelas deste contrato, antes de ler a fixture.
Qualquer divergência encerra a leitura; não aplicar migrations para ajustar.

### Execução mínima futura — não autorizada pela 8N

Autorizar separadamente uma inicialização normal do mesmo cluster limpo:
RUN_ID a63388b04844, PostgreSQL 17.6, system_identifier 7714408141576184216,
diretório C:\Users\ju_ju\AppData\Local\Temp\gereigreja-p313-a63388b04844\data,
banco p313_a63388b04844_test, role p313_test, 127.0.0.1:55439.
Escopo: preflight/backup preservado, supervisor durável com journal novo,
atestação corrigida, SELECTs de metadados limitados às tabelas auditadas, os
15 contratos da fixture ministerial 1 em READ ONLY e três releituras técnicas,
encerramento fast com shut down/PID ausente/porta livre. Sem Django/HTTP, Stripe,
migrations, novos dados ou alterações de permissões/assinaturas. O supervisor
futuro deve importar o catálogo em vez de copiar SQL ou reutilizar claims da 8M.

## P3.15D.8L — atestação PostgreSQL corrigida, somente offline

A P3.15D.8K realizou uma única inicialização e recuperação normal, seguida de
`pg_ctl stop -m fast` com retorno zero. O cluster terminou em **shut down**,
identidade `7714408141576184216`, checkpoint `0/264E1E0`, sem PID/listener.
O backup a frio da 8K continua preservado e verificado. Isso sucede o estado
histórico não limpo descrito na seção 8J; não repetir recuperação da 8K.
As consultas da fixture NÃO foram executadas, pois a atestação online foi recusada.

### Causa e correção restrita

No script temporário executado na 8K e no lançador do projeto, a consulta usava
`inet_server_addr()::text` e comparava seu retorno com `127.0.0.1` sem máscara.
O cast PostgreSQL de inet para text inclui a máscara (exemplo `/32`). Os valores
daquela resposta não foram gravados; distinguir a falha comprovada do comparador
de uma alegação de identidade online já homologada.

`homologar_assinatura_existente.py` centraliza agora a consulta em
`SQL_IDENTIDADE_POSTGRESQL`, usando **host(inet_server_addr())**, e a validação em
`atestar_identidade_postgresql(cursor, registrar)`. O mesmo helper foi aplicado
ao script temporário da 8K, sem executá-lo. A versão original executada foi
preservada com hash no diretório temporário de evidências da 8L.

O parser IPv4Interface cobre também retornos legados `127.0.0.1/32`. Não corta
strings por `/`; exige IPv4, prefixo de host /32 e IP exato. Rejeita IPv6,
IPv4 mapeado em IPv6, nulo, IP diferente, rede mais ampla, porta diferente,
banco diferente e role diferente. Porta deve ser inteiro 55439. A verificação
independente de system_identifier e diretório continua usando o guard existente
`validar_identidade`, sem alterar seu comportamento.

Somente após todos os checks e o registro da evidência, o helper retorna sucesso.
Erro de execute/fetch/registro não tem fallback de aceitação. Os registros contêm
apenas banco, role, IP recebido/normalizado, porta, identificador, confirmação do
diretório e categoria fixa de resultado. Não contêm credenciais, parâmetros de
conexão, exceção textual, cookies ou conteúdo arbitrário de colunas adicionais.
Endereço/formato inesperado é ocultado. O lançador grava diagnóstico em arquivo
exclusivo; o supervisor temporário usa o journal já existente como callback.

Fontes: [funções inet/host do PostgreSQL 17](https://www.postgresql.org/docs/17/functions-net.html).

### Testes e próxima execução

`tests.test_identidade_postgresql_homologacao`: 10 testes com cursores falsos,
sem conexão e sem Django. Inclui aceitação com/sem máscara, rejeições de escopo,
falhas de consulta/registro e sanitização. Junto das regressões de controle e
guardas P3.13: 36 testes aprovados, zero falhas/erros/ignorados. O bootstrap
bloqueia dotenv e rede desde o início. O Django check foi executado com
core.settings_local, ensure_connection e sockets bloqueados: nenhum problema.
Persistiu apenas o RequestsDependencyWarning já conhecido; dependências não
foram alteradas. git diff --check sem erros; avisos CRLF/LF preexistentes.

A próxima abertura exige autorização específica para o mesmo RUN_ID
`a63388b04844`, diretório
`C:\Users\ju_ju\AppData\Local\Temp\gereigreja-p313-a63388b04844\data`,
PostgreSQL 17.6, identidade `7714408141576184216`, banco
`p313_a63388b04844_test`, role `p313_test`, `127.0.0.1:55439`.
Escopo: preflight/supervisor protegido, uma inicialização normal do cluster
limpo, atestação corrigida com evidência sanitizada, somente SELECTs parametrizados
da fixture do Ministério 1 e encerramento fast comprovando shut down/PID ausente/
porta livre. Preservar backup, dados e journals. Sem Django, HTTP, Stripe,
migrations, recriação da fixture ou alterações comerciais.

Não reutilizar automaticamente o script de recuperação da 8K: sua autorização
de start já foi consumida e sua pré-condição era o estado anterior não limpo.
Nenhum PostgreSQL foi iniciado, banco conectado ou backup modificado na 8L.

## P3.15D.8J — controle Windows: diagnóstico offline e recuperação NÃO executada

### Estado e evidências

O cluster `a63388b04844` preservado, identidade `7714408141576184216`, continua
sem o processo antigo 30268 e sem listener em 55439. `postmaster.pid` permanece
com esse PID, diretório autorizado, porta 55439, bind 127.0.0.1 e marcador ready.
O controle offline continua em **in production**: processo ausente não equivale
a encerramento limpo. Não remover o PID, não iniciar servidor e não tentar WAL.

Log `p315d8i-postgres.log`: PostgreSQL 17.6 iniciou às 13:16:38 de 02/12/2026,
escutou somente 127.0.0.1:55439 e registrou ready to accept connections. Não há
mensagem posterior de shutdown. Portanto o servidor chegou a inicializar;
a falta de retorno do controlador não comprova falha de inicialização do banco.
Nenhum probe/ORM foi liberado naquela execução. Isso não substitui validação de
integridade comercial após recuperação futura.

Checkpoint preservado: LSN `0/264E0B8`, REDO igual, timeline 1, WAL
`000000010000000000000002`; horário de checkpoint 02/12/2026 07:25:31 -03.
NextXID `0:1257`, igual à observação anterior à inicialização. Segmentos 2 e 3
existem com 16 MiB cada; não foram decodificados, modificados ou reproduzidos.
Checksums de páginas estão desabilitados: metadados e pg_controldata NÃO provam
integridade de todas as páginas nem ausência de perda. Nenhum pg_resetwal usado.

pg_ctl.exe, postgres.exe e pg_controldata.exe pertencem à mesma pasta absoluta
`C:\Program Files\PostgreSQL\17\bin`, todos com versão de arquivo/produto 17.6.
Linha de execução anterior do Windows comprovou postgres.exe usando o diretório
data autorizado e `-h 127.0.0.1 -p 55439`. Não há evidência de troca por PATH.

### Achados comprovados e hipóteses

O controlador temporário `controlar_v2.py` da 8I permanece preservado como
evidência, NÃO reutilizar. Usava `subprocess.run(capture_output=True, timeout=30)`
para iniciar pg_ctl; stdout/stderr eram PIPE. Só registrava processo pertencente
à execução depois do retorno de run. KeyboardInterrupt não era capturado por
except Exception; o finally dependia daquela flag tardia. Esses são defeitos de
supervisão comprovados no código, sem alteração financeira ou de permissões.

No PostgreSQL Windows, pg_ctl usa shell/handles herdados, e o PID imediato pode
ser do shell. Status e sinais usam `kill(pid,0)`/pgkill e o named pipe
`\\.\pipe\pgsignal_PID`, não apenas a existência do PID no Windows. O código
17.6 mapeia pipe ausente ou resposta inesperada a ESRCH. Logo “No such process”
junto de PID/listener vivos é compatível com falha do canal de sinais; não
comprova sozinho processo ausente nem permite atribuir a causa exata à ACL.

Na sessão atual, IsProcessInJob retornou verdadeiro e QueryInformationJobObject
informou flags 0x3000, incluindo KILL_ON_JOB_CLOSE. A morte dos descendentes após
interromper a sessão é compatível com supervisão por Job Object. Não foram
capturados namespace/ACL do pipe nem flags do job histórico durante o incidente:
esses detalhes permanecem hipóteses, não causa raiz integralmente comprovada.
0x3000 também inclui SILENT_BREAKAWAY_OK (0x1000): não é possível concluir só
dessas flags que os descendentes pertenciam ao mesmo job, especialmente com
jobs aninhados. A associação histórica do postgres ao job não foi registrada.
CREATE_NEW_CONSOLE/CREATE_NO_WINDOW não garantem saída do job; não adicionar
BREAKAWAY nem mudar restrições do terminal automaticamente.

Fontes primárias consultadas para interpretação (nenhuma consulta ao banco):

- [pg_ctl 17.6](https://github.com/postgres/postgres/blob/REL_17_6/src/bin/pg_ctl/pg_ctl.c);
- [pgkill Windows 17.6](https://github.com/postgres/postgres/blob/REL_17_6/src/port/kill.c);
- [Python subprocess](https://docs.python.org/3.13/library/subprocess.html);
- [Microsoft Job Objects](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects).

### Ajuste auxiliar e testes offline

`homologar_assinatura_existente.py` ganhou auxiliares opt-in, NÃO chamados pelo
main automaticamente: `executar_ferramenta_sem_pipes` e
`ControlePostgreSQLPreparado`. A execução usa arquivo novo exclusivo como log,
stdin DEVNULL, stderr redirecionado ao mesmo arquivo, close_fds e shell=False;
wait espera só o processo controlador, sem communicate/EOF. Timeout preserva
referência e estado incerto, sem kill/terminate de pg_ctl ou descendentes.
Interrupção durante wait preserva a referência na exceção.

A máquina de estados exige autorização própria e observações de identidade,
PID de postmaster/Windows/porta, executável, geração do processo e estado do
controle. Registra intenção antes do comando via callback obrigatório. O callback
real deverá ser um journal durável antes de uso operacional; nos testes é fake.
Não aceita PID do shell como PID do banco, não repete start/stop, não tenta
recuperar cluster já incerto e não considera retorno zero suficiente sem
shut down + ausência do PID/porta. Falha ou divergência preserva estado incerto.

`tests.test_controle_postgresql_homologacao` usa mocks e Python descartável,
sem executar pg_ctl/postgres ou conectar a banco. Cobre inicialização, PID,
monitoramento, timeout, interrupção, falha do comando, PID reutilizado/divergente,
status contraditório, morte inesperada, preservação de log e ausência de retry.
Os temporários próprios dos testes ficam fora do repositório e são preservados.
Isso não homologa novamente o controle real PostgreSQL no Windows.

Resultado: 71 testes isolados aprovados, zero falhas/erros/ignorados, incluindo
16 testes do novo controle. A fase vermelha registrou 13 casos falhando (16 erros
com subcasos) antes de existirem os auxiliares. Evidências `red8j.log`,
`final8j.log` e `final8j.json` no diretório temporário de evidências da 8D.
Nenhum teste chama os binários PostgreSQL ou a Stripe; somente fakes e Python
descartável no grupo novo e SQLite em memória nas regressões HTTP existentes.

### Recuperação futura: escopo que exige nova autorização expressa

1. Revalidar RUN_ID, identidade, versão, caminhos canônicos, porta, ausência de
   processos e estado incerto; preservar logs, PID e todos os arquivos atuais.
2. Planejar destino novo de backup, fora de data, por exemplo
   `%TEMP%\gereigreja-p315d8j-backup-a63388b04844-<UTC>`. Conferir espaço e
   ACLs/reparse points/tablespaces; não seguir destinos externos automaticamente.
   O diretório do ensaio mede aproximadamente 86,2 MB; havia cerca de 249,9 GB
   livres no volume, valores que devem ser medidos novamente antes da cópia.
3. Autorizar separadamente cópia a frio integral de data, configs e tablespaces
   comprovados, com inventário/hashes e ACLs preservadas, antes de qualquer
   inicialização. Não copiar .env ou secrets de outras integrações. Não executar
   essa cópia agora. A cópia preserva o estado pós-interrupção, NÃO é uma imagem
   logicamente limpa nem prova de restore já realizado.
4. Validar supervisor Windows duradouro e contexto de controle uniforme fora
   do job descartável do terminal. Registrar identidade de usuário/contexto/job,
   sem tokens ou credenciais. Resolver a comunicação pg_ctl/named pipe; não
   aceitar contradição entre status e Windows como aprovação. Não contornar
   restrições de segurança com flags de escape automáticas.
5. Após autorização específica de recuperação do MESMO cluster, iniciar uma
   única vez com binários absolutos, log em arquivo e bind exclusivo 127.0.0.1.
   Deixar PostgreSQL executar sua recuperação normal de crash. Não usar resetwal,
   single-user, exclusão manual de postmaster.pid ou modificação de WAL/config.
   Se o PostgreSQL recusar o PID antigo ou qualquer arquivo, interromper para
   nova decisão, sem removê-lo por iniciativa do agente.
6. Exigir recuperação concluída nos logs, estado ready, PID/porta/diretório e
   identidade coerentes. Liberar apenas conexão protegida de atestação; só
   depois autorizar SELECTs filtrados da fixture e snapshots comerciais.
   Sem migrations, novos dados, HTTP ou Stripe nesta recuperação.
7. Validar Ministério/usuário/Igreja/plano e assinatura/alteração/histórico/invoice
   preservados, consumo e permissões. Divergência interrompe sem corrigir dados.
8. Autorizar stop fast somente do PID comprovadamente pertencente à execução,
   por pg_ctl no mesmo contexto. Confirmar log de shutdown, pg_controldata
   shut down, PID ausente e porta livre. Timeout/sinal falho: preservar evidências,
   não usar Ctrl+C, Stop-Process, taskkill ou encerramento abrupto como substituto.
9. Separar a autorização dessa recuperação da futura homologação HTTP 8I.

Nenhuma cópia, recuperação, exclusão, start/stop/restart ou conexão foi executada
na 8J. Nenhuma alteração em data, WAL, configurações PostgreSQL ou dados comerciais.

## P3.15D.8H — probe da assinatura existente, preparado offline

Preparação, NÃO autorização de execução. Novos auxiliares opt-in:
`homologar_assinatura_existente.py` e `core/probe_assinatura_existente.py`.
Não são importados por views, serviços financeiros ou middleware produtivo.
O auxiliar antigo `probe_fixture_homologacao.py` permanece intacto: sua permissão
anterior para criar onboarding/primeiro_login não se aplica a esta sequência.

### Guardas e evidências

O lançador, fechado por padrão, exige confirmação específica antes de carregar
Django, pedir senha ou acessar banco. Não inicia/encerra PostgreSQL e não usa o
runner de testes no banco preservado. O operador deverá autorizar separadamente
a reabertura e o encerramento somente do cluster identificado abaixo.

Antes do ORM, verifica PostgreSQL 17.6 por `pg_controldata`, system_identifier,
diretório, postmaster.pid/bind/porta e identidade online. Preserva o backend
PostgreSQL protegido e fixa o banco `_test` antes de `django.setup()`, sem usar
o administrativo. Também valida os parâmetros antes de `psycopg2.connect`, pois
o driver C não é confinado apenas por mocks de socket Python. Recusa DSN,
host/role/banco divergentes, password explícito e overrides libpq. O passfile
sintético é consumido somente pelo driver; seu conteúdo não é lido nem exibido.

Instala o bloqueio de abertura de `.env` antes de imports Django/settings e
desabilita dotenv inclusive para imports tardios. Rejeita variáveis herdadas
de settings, PG, Stripe, URLs de banco e proxies; não registra seus valores.
Recusa sockets Python, requests e métodos síncronos/assíncronos/stream do
requestor Stripe. Nenhuma chave ou contexto financeiro é necessário/instalado.
Qualquer tentativa externa, inclusive engolida pela view, invalida o resultado.

Única substituição de leitura: `Invoice.list(customer=..., limit=10)`, com campos
mínimos da invoice sanitizada da **P3.15D.8E**. O relatório a identifica como
`REPLAY_P3.15D.8E_SEM_NOVA_CONSULTA`. Valida conta, API, Test Mode, RUN_ID,
Customer, Subscription, Invoice, Product/Price, pagamento e período anteriores.
Hashes congelados dos dois arquivos locais preservados:

- `evidencias.json`: `4115fdc43f9cd8295899bc2129ff6759798654e63818863cb25868eb370dc0db`;
- `conciliacao-final.json`: `645b46d8d930e221ba504a0ada24bc00723ea90de243c2f5eda486ee4bf21b07`.

Isso comprova a origem do replay, não o estado atual da Stripe. Arquivo ausente,
alterado ou inconsistente interrompe; não atualizar hashes para contornar falha.

### Sequência HTTP e integridade

Usa `core.settings_test_postgresql`, com os middlewares normais preservados e sem
ativar o modo financeiro de servidor. Django Test Client não inicia servidor.
Autocommit obrigatório: GET/POST de login real com senha existente em entrada
oculta e CSRF; GET/POST da seleção legítima; GET de gestão; GET Secretaria;
GET Agenda (403 esperado); POST negativo de segunda compra com CSRF válido.
Este último deve atingir `_validar_local` real, recusar antes do Stripe e não
criar intenção. Não usar force_login, reset de senha ou contexto fabricado.

Valida Crescimento/Ativa, preço mensal vindo do plano, Paga, 1/2 pessoas e 1/1
Igreja, sem None, recomendação de redução ou formulário de recompra. Secretaria
retorna 200 e Agenda 403; funções centrais conferem os demais módulos bloqueados.
Isso valida HTTP/HTML, não CSS/JS ou apresentação real em navegador.

O wrapper SQL só admite INSERT/UPDATE técnico nas rotas exatas, uma vez cada,
para usuário/Ministério autorizados. Proíbe DDL, exclusões (inclusive de sessões),
gravações comerciais/permissões, onboarding e EventoFunil. Recusa escrita fora
de etapa HTTP e registra tentativas mesmo se a aplicação capturar a exceção.
No bootstrap, sem etapa ativa, nenhuma escrita é permitida.

Gravações técnicas possíveis e limitadas:

- um last_login do usuário 1 durante POST de login;
- até duas sessões novas, com atualizações somente de suas próprias chaves;
- uma auditoria de login nova e incrementos unitários de seu contador;
- pageviews e recusas das rotas previstas, vinculados a usuário/Ministério 1.

OnboardingStatus e primeiro_login devem existir antes e permanecer idênticos.
As auditorias antigas também permanecem intactas. Snapshots em memória comparam
negócio, catálogo, assinatura/alteração/histórico/eventos Stripe completos,
pessoas, vínculos e permissões. O relatório salva somente hashes, contagens e
status/rotas; não imprime snapshots, senha, cookies, session_data ou parâmetros
SQL. Não há exclusão, logout, limpeza nem promessa de rollback de sequências.

Uma claim exclusiva `p315d8h-probe.claim` é criada no diretório do ensaio antes
do login e preservada mesmo após falha. Não removê-la para repetir cegamente.
Falhas após gravações técnicas exigem análise; essas gravações permanecem.

### Execução futura — exige nova autorização, não executar nesta etapa

Alvo único: RUN_ID `a63388b04844`, PostgreSQL 17.6, system_identifier
`7714408141576184216`, diretório
`C:\Users\ju_ju\AppData\Local\Temp\gereigreja-p313-a63388b04844`,
role `p313_test`, banco `p313_a63388b04844_test`, `127.0.0.1:55439`.

Autorização deverá abranger: preflight offline/porta livre, reabertura somente
desse cluster preservado, validação online antes do ORM, leituras da fixture,
login real/seleção/GETs/POST negativo acima, somente gravações técnicas descritas,
claim/relatório sanitizado e encerramento do mesmo PID com porta liberada e
preservação integral de diretório, bancos e logs. Não usar outro cluster, DB,
test runner, migrations, servidor, listener ou Stripe. Não alterar assinatura,
catálogo, permissões ou fixture. Expiração/divergência interrompe, sem prorrogar
direitos ou ajustar datas para fazer o probe passar.

Após autorização e reabertura controlada, em processo limpo, comando do probe:

```powershell
.venv/Scripts/python.exe homologar_assinatura_existente.py --executar AUTORIZO_PROBE_EXISTENTE_a63388b04844
```

O comando não inicia o cluster nem autoriza sua própria execução. Verificar PID,
diretório e identidade antes de iniciá-lo; ao terminar, encerrar exclusivamente o
PostgreSQL autorizado, sem apagar dados/logs. Nenhum desses comandos foi executado
na preparação 8H.

### Validação offline

Contraprovas de onboarding, primeiro_login, exclusão de sessão e escrita fora
de etapa falharam antes da nova whitelist e passam com a correção auxiliar.
`tests.test_probe_assinatura_existente` usa somente SQLite em memória e testa
autocommit, login/CSRF, HTML, negativas de SQL, preservação de snapshots,
recompra recusada pelo backend, replay e barreiras do lançador/driver.
Toda execução deve usar o bootstrap protegido da homologação (dotenv/rede/
SQLite em memória) desde o início; não usar o comando futuro PostgreSQL para
rodar estes testes. A sintaxe e o fluxo no PostgreSQL preservado continuam
pendentes, assim como revisão visual em navegador. Os bloqueios comerciais
de upgrade/downgrade/troca de ciclo continuam vigentes.

Resultado 8H: 278 testes integrados aprovados, zero falhas/erros/ignorados;
18 testes específicos do probe novamente aprovados após os últimos ajustes de
hashes e conferência dos módulos. Django check com `core.settings_local`, banco
e rede bloqueados, sem problemas. Evidências `final8h.json`/`final8h.log` e
`probe8hfinal.json`/`probe8hfinal.log`, no diretório temporário de evidências da
8D. `git diff --check` sem erros (avisos de CRLF/LF preexistentes). Nenhum cluster,
servidor ou listener iniciado; nenhum banco persistente ou Stripe acessado.

## P3.15D.8G — preço atual independente da contratação e preparo do probe

Correção exclusivamente no template: o bloco `preco-plano-atual` apresenta o
preço configurado do plano da assinatura, separado do formulário de compra.
Mensal e anual usam seus próprios campos e o ciclo explícito; ambos os preços
zerados identificam gratuidade, sem presumir periodicidade. Sem dados válidos,
apresentar “Preço não informado”. Não usar preço sintético como constante nem
dividir anuidade para inventar mensalidade. O rótulo informa a fonte e remete a
Faturas para os valores efetivamente cobrados, evitando tratar o catálogo atual
como prova de valor contratual histórico. Não há alteração de serviços financeiros,
webhook, permissões ou condições dos botões.

A contraprova permanente em `tests.test_assinatura_apresentacao` explicita o ciclo
mensal da fixture, como no registro real da 8B. A contraprova temporária da 8F não
configurava esse campo: não exibir mensalidade para ciclo desconhecido apenas para
fazê-la passar. Antes do patch, os quatro testes novos de preço falharam em cinco
subcasos; depois, todos passaram. Cobre R$ 10,00 e R$ 37,50 (sem constante), anual,
gratuito e ausência de ciclo. Pioneiro elegível/irregular e os bloqueios comerciais
da 8D continuam cobertos pelas regressões existentes. O bloqueio visual registrado
na 8F está corrigido no HTML, sem declarar inspeção visual em navegador.

### Probe preparado e contraprovas offline

`tests.test_probe_assinatura_existente` usa TransactionTestCase, apenas com
`core.settings_test`/SQLite em memória. A classe cria fixture própria e contém
defesa contra outro perfil; NÃO é lançador para o banco PostgreSQL preservado.
Simula assinatura já paga, alteração ativada, histórico e recibo de evento, com
onboarding e primeiro_login anteriores. Exercita:

- GET/POST de login real com senha fictícia e CSRF efetivo, sem force_login;
- seleção HTTP da atuação legítima, sem injeção de contexto ou novas permissões;
- HTML da assinatura com preço, Paga, consumo 1/2 e 1/1, sem redução indevida,
  None ou recompra; Secretaria com 200 e Agenda com 403;
- replay explicitamente fictício de Invoice.list, restrito ao Customer da fixture,
  com demais operações Stripe e transporte de rede bloqueados;
- snapshots comerciais completos (assinatura, alteração, histórico e recibos),
  além do helper de fixture, e onboarding/primeiro_login preservados;
- wrapper SQL já existente para recusar escritas fora da whitelist técnica;
- POST de recompra com CSRF válido chega à `_validar_local` real (spy com wraps),
  retorna 302 e não altera negócio nem chama Customer/Subscription/Checkout ou
  transporte externo. Sem CSRF retorna 403 ANTES da regra comercial e, portanto,
  não é usado como prova do bloqueio de segunda contratação;
- senha incorreta permanece não autenticada, sem atalhos ou consultas Stripe.

O POST negativo não depende de estado remoto: a assinatura paga ativa é recusada
na preparação local, antes de criar nova intenção ou consultar o provedor. Essa
conclusão foi testada somente na fixture em memória; nenhum POST foi executado no
PostgreSQL preservado. O guard e os spies são barreiras de segurança, não decisões
comerciais simuladas: o teste exige zero tentativa indevida e snapshots iguais.

### Execução integrada futura: limites e pré-requisitos

Continua válido o roteiro detalhado da 8F, com a exibição do preço agora resolvida.
Para HTTP/HTML via Test Client, usar `core.settings_test_postgresql` e selecionar
o banco autorizado antes de qualquer ORM; não rodar esta classe, o test runner,
migrations ou fixtures no cluster existente. Não remover middleware. Este perfil
de probe preserva os guards normais e não inicializa o modo financeiro Stripe.
O GET deve ser em autocommit, sem atomic externo e sem exceção `_from_testcase`
fabricada. Receber a senha sintética já existente por entrada oculta, sem reset.

Para a aba Faturas sem rede, preparar replay restrito de Invoice.list a partir
dos campos sanitizados da 8E, com origem/data registradas no relatório. Nunca
apresentá-lo como nova consulta remota. Bloquear todo restante do SDK e sockets
externos; no POST negativo, não substituir o serviço comercial por mock ou por
um bloqueio HTTP anterior ao backend. Se ocorrer tentativa de criação local,
remota ou dependência externa, interromper e preservar a evidência.

Antes de reabrir o cluster, materializar e revisar um lançador de execução única,
com identidade PostgreSQL, wrapper de escritas para a sequência e comparação de
snapshots sem imprimir dados de sessão, credenciais ou valores SQL. O protótipo
offline comprova os caminhos HTTP e a whitelist, mas não homologa novamente a
sintaxe/confinamento no PostgreSQL. Preservar assinatura, períodos, catálogo,
pessoas, Igreja, grupos/permissões e recibos; validar os vínculos reais com o
snapshot 8E. Onboarding e primeiro_login já existentes devem permanecer idênticos;
ausência inesperada interrompe, sem criação automática para corrigir a fixture.

Gravações técnicas esperadas: last_login do usuário 1; sessão nova e suas
atualizações/rotação; nova auditoria de login, pageviews e seu contador; registro
de recusa quando emitido pelos guards. Restringir ao usuário/Ministério e às rotas
autorizadas. Não apagar auditorias/sessões, não presumir rollback de sequences e
não permitir escrita comercial. Registrar IDs/contagens/deltas sanitizados.

Não são necessários servidor, listener ou credenciais/contexto Stripe real para
esse probe HTTP com replay. Revisão visual real de CSS/JS no navegador é distinta:
exige lançador pós-contratação e servidor protegido, contexto atestado no modo
Stripe e autorização posterior correspondente; o middleware não pode ser removido.
Não reutilizar o lançador inicial, apagar stripe.claim ou usar core.wsgi legado
para contornar o preparo. Nenhuma dessas inicializações foi feita na 8G.

Autorização posterior deve limitar-se ao RUN_ID `a63388b04844`, diretório
`C:\Users\ju_ju\AppData\Local\Temp\gereigreja-p313-a63388b04844`, identidade
`7714408141576184216`, PostgreSQL 17.6, role `p313_test`, banco
`p313_a63388b04844_test`, host/porta `127.0.0.1:55439`, leitura da fixture
existente, login, seleção legítima, GETs e POST negativo definidos na 8F,
gravações técnicas delimitadas, replay da 8E e encerramento com preservação.
Sem autorização para Stripe, novos objetos, revalidação financeira, migrations,
servidor ou listener. A 8G não autoriza nem inicia essa execução.

Validação 8G: 264 testes aprovados, zero falhas/erros/ignorados: 30 de apresentação,
4 do novo probe, 18 de enforcement e demais regressões comerciais/HTTP/isolamento.
Todas as execuções usaram guardas de dotenv, rede e banco em memória desde o
bootstrap. Resultados preservados em `final8g.json`/`final8g.log` no diretório
temporário de evidências da 8D. A preparação não equivale à homologação integrada.

## P3.15D.8F — revisão final e preparação, sem reabrir o ambiente

O diff acumulado reúne alterações anteriores de cadastro, capacidade, autorização,
Pioneiro e persistência Stripe. Não confundir `git diff` contra HEAD com o delta
recente: serviços comerciais, models e migrations precedem a 8C; a 8C/8D mudou
apresentação, suas regressões, a fixture dos testes de atuações e este roteiro.
Os hashes dos serviços financeiros e guards continuam iguais aos registrados no
início da 8D. As migrations 0044 → 0045 → 0046 e os novos serviços/testes ainda
constam como não rastreados no Git; o diff estatístico de arquivos rastreados não
os inclui. Backups antigos e scripts de inspeção alheios ao ensaio não devem ser
incluídos indiscriminadamente no futuro commit. Nenhum staging é autorizado aqui.

As migrations acrescentam recibos de eventos, alterações pagas e campos opcionais
no histórico, seguidos dos parâmetros duráveis de Checkout. Não há operação de
reescrita comercial em RunPython nesses três arquivos. Isso não prova estado de
migration em bancos existentes ou segurança universal de rollout. O banco
sintético foi preparado anteriormente; nesta etapa não foi consultado, migrado
ou reaberto. Upgrades/downgrades pagos, mudança de ciclo, cupons e políticas de
créditos continuam sujeitos aos bloqueios comerciais existentes.

### Evidência e pendência de apresentação

A 8E executou oito GETs na conta autorizada, todos HTTP 200 e API Basil. Seu
inventário encontrou uma Subscription ativa e uma invoice paga no Customer
sintético, com PaymentIntent `succeeded`, BRL 1000 centavos e quantidade 1. IDs e
períodos coincidem com `p315d8b-conciliacao-local.json`: início `1796206971` e fim
`1798885371`. A ausência de RUN_ID direto em Customer/Subscription não invalida
os relacionamentos comprovados com plano/intenção e Price/Product. Trata-se de
comparação com snapshot anterior, não de leitura atual do PostgreSQL nem de
inventário global de todos os Customers.

**Bloqueio visual identificado:** o preço do plano pago atual só aparecia na ação
de compra. Ao ocultar a recompra, a 8C retirou também a mensalidade da tela quando
não há invoice remota renderizada. Uma contraprova HTTP em memória, com plano de
R$ 10,00, falha no estado atual e passa no overlay anterior à 8C. Seus resultados
estão em `mensalidade8f.json` e `antes8c_mensalidade8f.json`, no diretório temporário
de evidências da 8D. Os 219 testes existentes não cobriam essa apresentação.
Não recolocar o botão de compra para recuperar o valor. A correção futura deve
exibir o preço com rótulo e fonte claros, sem inventar valor contratual histórico,
alterar cobrança ou conceder novos direitos. O template não foi alterado na 8F.

### Duas modalidades de validação futura

| Modalidade | Requisitos e limite da conclusão |
|---|---|
| HTTP/HTML pelo Django Test Client | Sem servidor ou listener. Settings PostgreSQL protegidos; autenticação real por senha; middleware normal preservado. Para Faturas sem rede, replay explícito da consulta `Invoice.list` usando os campos sanitizados da 8E. Não é consulta Stripe atual nem revisão de CSS/JavaScript. |
| Visual pelo navegador | Servidor exclusivamente em `127.0.0.1:8000`. `core.settings_stripe_homologacao` exige contexto financeiro atestado antes de qualquer rota, inclusive login. Sem ele o middleware retorna 403. Exige autorização separada para preparação/atestação de contexto somente leitura; não remover o middleware nem simular identidade remota como se fosse atual. Nenhum listener é necessário se não houver processamento de eventos. |

**Inicialização visual ainda não pronta para reutilização direta:**
`homologar_stripe.py` chama `EscopoEnsaio.validar_inicio` (primeira contratação,
sem Customer/assinatura) e reserva `stripe.claim`, já existente. Não apagar a
marca nem relaxar essa validação para inspecionar uma contratação já concluída.
É necessário preparar e testar um lançador de leitura pós-contratação, validando
os vínculos existentes. Além disso, `core/wsgi.py` atribui incondicionalmente
`DJANGO_SETTINGS_MODULE='core.settings'`; não iniciar runserver genérico supondo
que esse entrypoint preserve a seleção do ambiente. O efeito sobre settings já
carregados depende da ordem de inicialização; o risco foi constatado por inspeção,
sem iniciar servidor. A futura inicialização protegida deve conferir os settings
efetivos antes/depois da montagem WSGI e evitar esse entrypoint legado, mantendo
o middleware obrigatório. Não há autorização nesta etapa para alterá-lo.

O Test Client com `core.settings_test_postgresql` é o perfil já usado para validar
a fixture sem contexto financeiro; não consiste em retirar middleware dos settings
Stripe. Todos os guards de autenticação, atuação e tenant permanecem. A função
`consultar_dados_stripe_assinatura` chama `exigir_http_sem_transacao` mesmo sem
rede: o probe deve operar em autocommit, fora de atomic explícito e fora de
TestCase. Não usar force_login, blocos `_from_testcase` fabricados ou mock da
decisão comercial para obter 200. O runner PostgreSQL não deve ser usado no banco
preservado: ele se destina a banco novo e recusa o banco existente.

### Roteiro mínimo proposto — NÃO executar sem autorização posterior

1. Resolver a mensalidade ausente e revisar seu diff; preparar/testar em memória
   o wrapper SQL e o comparador para múltiplas rotas. Reservar uma execução única,
   guardas de dotenv desde o bootstrap, TEMP/TMP canônicos, ambiente sem overrides
   herdados, sem HTTP externo e sem liberação de outros bancos.
2. Revalidar offline diretório e identidade, porta 55439 livre e PostgreSQL 17.6.
   Reabrir somente `gereigreja-p313-a63388b04844`, system_identifier
   `7714408141576184216`, em `127.0.0.1:55439`. Não recriar cluster ou fixture.
3. Usar backend `core.postgresql_homologacao_backend` e settings explicitamente
   `core.settings_test_postgresql`, selecionando `p313_a63388b04844_test` antes de
   django.setup ou qualquer ORM. O backend confere identidade real e diretório
   antes de liberar cada conexão. Não usar migrate, runner de testes ou keepdb.
4. Consultar somente fixture/relacionamentos autorizados: Ministério/Igreja/
   pessoa/usuário/perfil 1, plano 2 (`p315d_a63388b04844`), Customer, Subscription,
   invoice e histórico já conciliados. Exigir consumo 1/2 e 1/1, assinatura ativa
   e período ainda válido, sem reativação ou extensão se o tempo tiver passado.
5. Capturar snapshots sem senhas ou dados de sessão. Além do helper existente,
   comparar todos os campos comerciais relevantes: períodos, preços/limites/
   módulos, estados da alteração, vínculos Stripe, histórico e recibos de eventos.
   O helper atual não cobre sozinho todos esses campos e seu comparador espera
   somente um GET; não reutilizá-lo sem preparar comparação para a sequência.
6. Criar Client novo com CSRF efetivo e host 127.0.0.1. GET/POST no login real,
   recebendo a senha sintética por entrada oculta e sem redefini-la. Obter CSRF em
   memória; não registrar cookies, senha, tokens ou session_data. Selecionar a
   atuação ministerial existente pelo fluxo HTTP normal, se necessário.
7. GET `/configuracao/assinatura/` sem `status=success` ou `session_id`. Validar
   Crescimento atual, Ativa, mensalidade 10,00, Paga, consumo 1/2 e 1/1, sem None,
   redução indevida ou botão de recompra. Replay de Invoice.list deve validar o
   Customer e usar somente o snapshot atestado da 8E; marcar a simulação no
   relatório e bloquear qualquer outro envio Stripe.
8. Validar Secretaria com 200 e rejeição dos módulos não contratados; não executar
   inclusão, edição, inativação ou progressão manual de onboarding. Emitir um POST
   forjado de contratação do plano atual com CSRF válido para exercitar o backend
   real. Não mockar `iniciar_contratacao_paga` nem usar o bloqueio externo de fase
   da 8B como prova. Exigir zero criação/intenção/cobrança e zero chamada externa.
9. Comparar snapshots. Gravações de negócio devem ser zero. Escritas técnicas
   precisam de wrapper próprio, limitado ao usuário/Ministério e às rotas desta
   sequência. Em recusa SQL, divergência, login falho, tentativa de acesso externo
   ou resposta inesperada: parar e preservar, sem modificar regras para passar.
10. Encerrar somente o cluster identificado, confirmar porta 55439 liberada e
    preservar dados, logs e marcas. Não apagar sessões/auditorias automaticamente;
    rollback de uma transação não é garantia de restauração de sequences.

### Gravações técnicas e autorização necessária

O login pode atualizar `auth_user.last_login`, criar/rotacionar `django_session`
e criar `auditoria_auditsession`. GETs podem criar `auditoria_auditpageview` e
incrementar o contador da nova sessão de auditoria. Recusas podem criar
`auditoria_accessdeniedlog`; mensagens/atuação/CSRF alteram a sessão técnica.
`OnboardingStatus.get_or_create` pode criar um registro se ausente, mas o ensaio
possui registro anterior; exigir preservação ou autorização específica para uma
criação, sem atualização silenciosa. O primeiro_login já existe e não deve ser
duplicado. Nenhuma gravação em grupos, permissões, assinatura, planos, pessoas,
igrejas, intenção, histórico ou evento Stripe é necessária ao roteiro.

A autorização posterior deve nomear RUN_ID, diretório completo
`C:\Users\ju_ju\AppData\Local\Temp\gereigreja-p313-a63388b04844`, identidade
`7714408141576184216`, PostgreSQL 17.6, role `p313_test`, banco
`p313_a63388b04844_test` e endereço `127.0.0.1:55439`; permitir somente reabertura,
consultas filtradas, login por senha, escolha legítima de atuação, GETs e POST
negativo definidos acima, gravações técnicas delimitadas e encerramento com
preservação. Deve autorizar explicitamente o replay somente leitura da 8E se
escolhida a modalidade sem Stripe. Não autoriza mudanças comerciais, migrations,
novo Checkout, revalidação financeira, webhooks, servidor ou consultas Stripe.
Se escolhida navegação visual real, acrescentar separadamente servidor protegido
local e atestação/consultas GET necessárias; nunca reaproveitar a autorização de
uma etapa encerrada para ampliar o acesso.

**Resultados offline da 8F:** as dez suítes funcionais/comerciais da 8D foram
reexecutadas: 219 aprovados, zero falhas/erros/ignorados. As suítes adicionais de
fixture HTTP, autocommit e isolamento Stripe somaram 37 aprovados, zero falhas/
erros/ignorados. A contraprova nova de mensalidade visível falhou uma vez no
estado atual e passou no overlay anterior à 8C; essa falha permanece aberta e
não foi excluída ou enfraquecida para declarar aprovação. Tudo foi executado com
dotenv, rede e banco persistente bloqueados desde o bootstrap, apenas SQLite em
memória. Nenhuma validação integrada no PostgreSQL preservado ou no navegador
foi executada, e nenhuma operação Stripe foi feita na 8F.

## P3.15D.8C — apresentação da assinatura e inventário remoto futuro

A apresentação de `/configuracao/assinatura/` consulta as validações locais do
serviço de contratação para habilitar ciclos pagos, sem HTTP ou mutações nessa
decisão. O POST continua revalidando a operação. Plano atual regular não oferece
recompra; cupom não é oferecido enquanto estiver bloqueado no adaptador. Gestão
de cobrança, faturas e histórico preservam seus guards administrativos e de tenant.
Redução de pessoas só é recomendada quando há excesso real de pessoas no plano
efetivo ou em alteração paga pendente dentro do período pago. Excesso exclusivo
de igrejas não recomenda inativar pessoas. Descrição nula não exibe `None`, e
invoice Basil com `status=paid` é apresentada como Paga.

Regressão offline, SQLite em memória, sem migrations reais. Nesta auditoria não
usar o comando isolado do manage.py: `core.urls` importa `core.backup_views`,
que chama `load_dotenv()` tardiamente. Instalar as guardas antes dos imports:

```powershell
@'
import os
from core.postgresql_homologacao import impedir_arquivo_env, impedir_dotenv
impedir_arquivo_env(); impedir_dotenv()
os.environ['DJANGO_SETTINGS_MODULE'] = 'core.settings_test'
from unittest.mock import patch
from django.db.backends.base.base import BaseDatabaseWrapper
original = BaseDatabaseWrapper.ensure_connection
def somente_memoria(self):
    nome = self.settings_dict.get('NAME', '')
    assert self.settings_dict['ENGINE'] == 'django.db.backends.sqlite3'
    assert nome == ':memory:' or (nome.startswith('file:memorydb_') and 'mode=memory' in nome)
    return original(self)
with patch.object(BaseDatabaseWrapper, 'ensure_connection', somente_memoria), \
     patch('socket.socket.connect', side_effect=AssertionError('Rede proibida')), \
     patch('socket.create_connection', side_effect=AssertionError('Rede proibida')):
    import django
    django.setup()
    from django.core.management import call_command
    call_command('test', 'tests.test_assinatura_apresentacao',
        'tests.test_probe_assinatura_existente',
        'tests.test_contratacao_stripe', 'tests.test_alteracoes_pagas',
        'tests.test_assinatura_regularizacao', 'tests.test_limites_comerciais',
        'tests.test_stripe_sem_lock', 'tests.test_pioneiro_integridade',
        'tests.test_inicializar_pioneiro', 'contas.tests.test_contexto_atuacao',
        'contas.tests.test_contexto_atuacao_enforcement',
        'tests.test_fixture_homologacao_http', 'tests.test_probe_fixture_autocommit',
        'tests.test_stripe_homologacao',
        settings='core.settings_test', interactive=False, verbosity=1)
'@ | .venv/Scripts/python.exe -
```

### P3.15D.8D — diagnóstico comparativo e revisão do delta da P3.15D.8C

A ausência de chamadas às funções modificadas, observada na P3.15D.8C, não era
prova suficiente de ausência de regressão. A P3.15D.8D reconstituiu em diretório
temporário somente o delta anterior à 8C de `views.py`, do template e deste
roteiro, mantendo o restante da árvore atual. Não foi usado HEAD como baseline
global, pois isso eliminaria etapas anteriores ainda não commitadas. O teste de
atuações estava sem alterações no início da comparação.

Um import loader e a precedência de templates selecionaram a cópia anterior em
processo separado. Nenhum reset, checkout, stash ou alteração do worktree foi
necessário. Os hashes dos arquivos observados permaneceram iguais durante a
comparação; o delta reconstruído foi preservado para revisão. A comparação é
relativa à P3.15D.8C, não determina em qual release anterior surgiu o problema.

**Resultado antes da correção:** 16 testes tanto no estado atual quanto no
anterior reconstruído, com as mesmas 6 falhas e 11 erros (há subtestes).
Identificadores, mensagens e stack traces foram idênticos. A classificação é
**problema preexistente da fixture de testes em relação à 8C**, sem regressão
comprovada da autorização de produção nesses 16 casos.

A fixture tinha Ministério ativo, grupos, perfil e vínculos pastorais legítimos,
mas nenhum plano efetivo. Os guards de módulos, usados pelo resolvedor e pela
policy de página, recusavam Secretaria/Financeiro. O POST de seleção não salvava
`contexto_atuacao`; a leitura seguinte causava KeyError. GETs esperados em 200
iam para espera (302), e o financeiro sem capacidade era negado em 403 antes de
exigir seleção. Configurar só grupos não satisfaz as pré-condições comerciais.

Todos os nomes abaixo pertencem à classe
`contas.tests.test_contexto_atuacao_enforcement.ContextoAtuacaoEnforcementTests`:

| Teste original | Falha observada antes e depois da 8C |
|---|---|
| `test_aplicar_agrupamento_valida_metodo_csrf_policy_e_selecao_inteira` | `AssertionError: 302 != 200` |
| `test_bulk_unlink_and_acompanhamento_writes_require_csrf` | `AssertionError: 302 != 200` |
| `test_limpeza_de_grupos_exige_post_csrf_staff_policy_e_igreja_da_atuacao` | `AssertionError: 302 != 200` |
| `test_reagrupar_exige_post_csrf_policy_e_objetos_da_igreja_ativa` | `AssertionError: 302 != 200` |
| `test_rotas_pessoais_e_seletor_preservam_guards_originais` | `AssertionError: 302 != 200`, subteste `contas:contexto_atuacao` |
| `test_sem_contexto_so_navegacao_redireciona` | `Response code was 403 (expected 302)` |
| `test_autocompletes_exigem_policy_e_contexto_sem_ampliar_igreja_por_grupo` | `KeyError: 'contexto_atuacao'`, subtestes `autocomplete_nome` e `autocomplete_nome_membro` |
| `test_detalhe_pessoa_exige_policy_e_igreja_da_atuacao` | `KeyError: 'contexto_atuacao'` |
| `test_grupo_revogado_limpa_contexto_e_outra_atuacao_nao_assume` | `KeyError: 'contexto_atuacao'` |
| `test_igreja_do_request_precisa_coincidir_com_contexto_local` | `KeyError: 'contexto_atuacao'` |
| `test_pastor_permite_secretaria_oculta_financeiro_e_nega_url_direta` | `KeyError: 'contexto_atuacao'` |
| `test_policy_canonica_negada_prevalece_sobre_contexto_salvo` | `KeyError: 'contexto_atuacao'` |
| `test_secretaria_comum_preserva_limite_de_igreja_com_admin_acumulado` | `KeyError: 'contexto_atuacao'` |
| `test_tesoureiro_permite_financeiro_oculta_secretaria_e_nega_url_direta` | `KeyError: 'contexto_atuacao'` |
| `test_troca_global_preserva_contexto_ministerial` | `KeyError: 'contexto_atuacao'` |
| `test_troca_global_preserva_mesma_igreja_e_invalida_outra_ou_limpeza` | `KeyError: 'contexto_atuacao'` |

**Correção isolada:** plano e assinatura sintéticos regulares, apenas com
Secretaria/Financeiro, na fixture em memória. Zero nos limites é a semântica
explícita de ilimitado para estes testes de autorização, não um fallback do
sistema; os testes comerciais de capacidade continuam separados. Nenhum novo
grupo, permissão, superuser ou contexto de sessão é fabricado. A AST dos corpos
dos 16 testes originais é idêntica. Foram adicionados testes da pré-condição e
do bloqueio quando o plano efetivo é removido. A pré-condição falhou antes da
correção com `AssertionError: unexpectedly None`.

**Revisão da apresentação:** o delta original da 8C não mudou POST financeiro,
webhook, permissões, models ou migrations. Entretanto, contraprovas comparativas
comprovaram duas regressões visuais: o Pioneiro elegível sem assinatura era tratado
como já contratado; e gratuidade irregular, mesmo aceita pelo fallback existente
do POST, perdia sua ação de regularização. Ambos os testes passam no estado
anterior e falham na 8C. As condições de exibição foram corrigidas, sem mudar a
política do POST. A elegibilidade de acesso não equivale a contrato ativo regular.

Também foi comprovado problema anterior à 8C: mensalidade zero com preço anual
positivo podia oferecer contratação anual, embora a view não a encaminhe ao
serviço pago e rejeite Pioneiro inválido. A apresentação agora respeita o mesmo
despacho existente no POST. Nenhuma alteração de preço ou regra de cobrança foi
feita. Os três casos foram incorporados aos testes permanentes de apresentação.

Evidências locais preservadas em
`C:\Users\ju_ju\AppData\Local\Temp\p315d8d-evidencias`: `atual.json` e
`antes8c.json` contêm nomes/mensagens/stack traces sanitizados; `comparacao.json`
registra igualdade e integridade; `manifesto.json` e os arquivos `.8c.diff`
registram a reconstituição. Contraprovas de apresentação estão em
`atual_apresentacao.json`, `antes8c_apresentacao.json`,
`regularizacao_red.json` e `antes8c_regularizacao.json`. O estado reconstruído
foi comparado antes das correções, sem substituir arquivos do repositório.

**Validação final da P3.15D.8D:** 219 testes aprovados, zero falhas, erros ou
ignorados, com `core.settings_test` e as guardas de dotenv, sockets e banco
exclusivamente em memória ativas desde o bootstrap. Inclui 26 testes de
apresentação, 18 de enforcement de atuações e 175 regressões de contratação,
assinaturas, alterações pagas, limites, Pioneiro e contexto. Resultado em
`validacao_final.json` e `validacao_final.log` no diretório de evidências.
Django check com `core.settings_local`, conexões de banco e rede proibidas,
sem problemas. Os serviços financeiros, resolvedor, middleware e decorators
preservam os hashes anteriores à tarefa. Nenhuma migration ou operação externa
foi executada. PostgreSQL preservado, inventário Stripe e homologação financeira
externa não foram executados nem autorizados por esta validação offline.

### Inventário Stripe: plano preparado na 8C, executado sob autorização própria na 8E

O roteiro abaixo preserva o planejamento histórico da 8C, não uma autorização
permanente. A 8E executou somente os oito GETs do seu escopo específico, sem
listar Checkouts, e aprovou a conciliação limitada ao Customer. Novas consultas
continuam exigindo autorização própria; a 8F não executa este roteiro.

Exige autorização posterior específica para conta `acct_1RgbCBAnZfni1bcX`,
Test Mode, API `2025-06-30.basil`, RUN_ID `a63388b04844` e Customer
`cus_VjduSuvUE2bUt2`. Não autoriza contratação, reentrega ou acesso ao PostgreSQL.
Usar somente transporte protegido, após verificar sua allowlist e paginação em
testes offline. Rota recusada não autoriza transporte alternativo. Credencial
`sk_test_` oculta, somente em memória; recusar Live Mode, proxies, redirects,
destinos diferentes de api.stripe.com e leitura direta/indireta de dotenv.
Atestar a conta antes das consultas. Não presumir versão efetiva por ausência de
cabeçalho; registrar somente evidências sanitizadas, sem payloads integrais.

| Endpoint exclusivamente GET | Escopo obrigatório |
|---|---|
| `/v1/account` | Conta autorizada exata |
| `/v1/customers/cus_VjduSuvUE2bUt2` | Customer persistido no ensaio |
| `/v1/subscriptions` | `customer=cus_VjduSuvUE2bUt2`, `status=all`, `limit=100` |
| `/v1/checkout/sessions` | `customer=cus_VjduSuvUE2bUt2`, `limit=100` |
| `/v1/invoices` | `customer=cus_VjduSuvUE2bUt2`, `limit=100` |
| `/v1/subscriptions/sub_1UiAgbAnZfni1bcXtGk6llsx` | Subscription persistida |
| `/v1/invoices/in_1UiAgZAnZfni1bcXy5FzJDzB` | Invoice inicial persistida |
| `/v1/checkout/sessions/{id}` | Somente Checkout exato do snapshot local |

Paginar até `has_more=false`, usando `starting_after` da página anterior e
mantendo os filtros. Conferir Customer → Checkout → Subscription → Invoice e
Price `price_1UhxGQAnZfni1bcXJM9d92jm`. RUN_ID não é filtro universal da API:
correlacionar metadata existente com a intenção do Ministério 1/plano 2, sem
presumir metadata igual em todos os objetos ou adotar objetos estranhos ao ensaio.

Comparar com `p315d8b-conciliacao-local.json`, preservado no diretório temporário
do RUN_ID: IDs, BRL 1000 centavos, quantidade 1, ciclo mensal, estados e invoice
única no histórico. Período comprovado: `2026-12-02T10:22:51Z` até
`2027-01-02T10:22:51Z`. Em Basil, conferir períodos dos itens/linhas e vínculo
`invoice.parent.subscription_details`; não inventar datas ausentes.

Critérios: um Checkout e uma Subscription do ensaio, uma invoice inicial paga
e um histórico correspondente. Subscriptions não terminais simultâneas no
Customer, vários Checkouts do ensaio ou invoices iniciais sobrepostas exigem
análise. Invoices de renovações legítimas não são duplicatas somente por terem
a mesma Subscription. Divergências de identidade, modo, valor, período ou
paginação incompleta impedem aprovação. Preservar IDs, contagens, estados e
request IDs; não excluir nem corrigir objetos automaticamente. Comparação com
banco atualizado exige autorização separada para reabrir o cluster preservado.

## P3.15D.6E — probe HTTP em autocommit, somente preparação offline

A P3.15D.6D confirmou a fixture (Ministério/Igreja/pessoa/usuário/perfil 1,
plano 2), mas recebeu 302 para `/configuracao/assinatura/`. O GET estava dentro
de `transaction.atomic()`. `consultar_dados_stripe_assinatura` chama
`exigir_http_sem_transacao` antes mesmo de verificar se há Customer/Checkout.
A view captura a recusa e redireciona para si mesma. `non_atomic_requests` não
encerra uma transação aberta manualmente pelo script. Os `TestCase` anteriores
usavam blocos `_from_testcase`, explicitamente excepcionados pela guarda.
Não alterar a guarda nem fabricar esse atributo no probe.

`tests.test_probe_fixture_autocommit` usa `TransactionTestCase`, SQLite em memória
e mocks de HTTP/socket. Reproduz 200 em autocommit e 302 dentro de atomic real.
O auxiliar opt-in `core.probe_fixture_homologacao` não é importado pelo sistema
produtivo e não inicia conexões no import. Sua utilização real continua pendente
de autorização e de validação PostgreSQL; não é um firewall SQL genérico.

### Estratégia proposta, sem rollback global e sem limpeza automática

Um GET fiel com o fluxo normal não é comprovadamente isento de gravações.
`force_login` atualiza `auth_user.last_login`, cria/rotaciona a sessão e pode
registrar `EventoFunil(tipo='primeiro_login')`. O middleware grava AuditSession,
contador de páginas e AuditPageView. O template pode criar OnboardingStatus.
Uma resposta 403 pode registrar AccessDeniedLog. Consultas de assinatura com trial
ou carência vencida também podem alterar direitos: **essa fixture não pode ter
assinatura, Customer, checkout ou histórico anterior**, e essas escritas serão
recusadas antes do SQL. Não usar parâmetros GET `status` ou `session_id`.

Para a próxima execução, autorizar explicitamente a persistência técnica normal
de um único login/GET sintético, incluindo eventuais avanços de sequências.
Não prometer rollback PostgreSQL nem reiniciar sequências. Sem essa autorização,
não executar `force_login` ou GET no cluster preservado. Sessões anteriores,
dados da fixture, permissões e direitos comerciais continuam imutáveis.

1. Reabrir só o cluster `a63388b04844`, identidade `7714408141576184216`, com
   guardas P3.13, SCRAM e 127.0.0.1:55439. Selecionar explicitamente
   `p313_a63388b04844_test` antes do ORM, com `core.settings_test_postgresql`.
   Não carregar contexto financeiro, não iniciar servidor/listener e não consultar 8000.
2. Bloquear dotenv e nomes herdados incompatíveis antes dos imports; bloquear
   DNS/socket externo, inclusive Stripe. Permitir somente a conexão PostgreSQL
   autorizada. Manter uma única conexão Django protegida e uma única execução.
   Reservar uma marca exclusiva no diretório do ensaio antes do probe; falha
   preserva a marca para análise, sem retry ou remoção automática.
3. Validar fixture/ausências comerciais e obter `capturar_fixture(user, ministerio)`.
   Snapshots ficam em memória, nunca imprimir ou gravar integralmente. Usar `pk`:
   em Pessoa o campo físico é `chave`. Não consultar senha nem dados/chaves de sessão.
4. Exigir autocommit e `connection.in_atomic_block == False`; instalar
   `connection.execute_wrapper(EscritasTecnicasProbe(...))` antes de `force_login`.
   Criar Client novo com SERVER_NAME=127.0.0.1 e executar somente o GET aprovado.
   Registrar status/redirect/etapa antes de qualquer asserção. Não envolver o GET
   em atomic, não marcar blocos como `_from_testcase`, não mockar atestação real.
5. Capturar o snapshot posterior mesmo em falha, antes de fechar a conexão. Recusa
   SQL ou status diferente de 200 interrompem a aprovação, sem repetir o probe.
   `comparar_fixture` exige igualdade de negócio, grupos e permissões; sessões,
   last_login, auditoria, onboarding e primeiro_login são avaliados separadamente.
   Retornar apenas contagens/IDs sintéticos sanitizados, sem cookies ou parâmetros SQL.
6. Fechar conexão e encerrar só o PID desse cluster. Preservar registros técnicos,
   banco e logs. Não apagar automaticamente auditorias, sessões, onboarding ou eventos.

O wrapper só permite `last_login` do usuário aprovado, sessões recém-criadas pelo
probe (inclusive a rotação/exclusão dessas sessões novas), auditoria do usuário e
Ministério corretos, incremento de página em sessão de auditoria nova, criação de
onboarding do usuário e telemetria `primeiro_login` com origem auth_login, sem
plano/ciclo/valor. Bloqueia DDL, lotes, outros tenants, grupos/permissões e escritas
comerciais. Recusas não podem ser ignoradas só porque um signal as capturou.

Comparação: Ministério, Igrejas, pessoas e vínculos, perfil, usuário (sem senha),
grupos/permissões, catálogo completo, assinatura, alterações pagas, histórico,
logs de permissão e eventos de funil comerciais; separadamente, registros técnicos
novos e preservação dos anteriores. Para um Client novo, esperar saldo de uma
sessão, uma auditoria de login e um pageview; onboarding e primeiro_login somente
se ausentes antes. Sessões são contadas sem ler session_key/session_data.

Riscos: evidência em SQLite não homologa sintaxe/confinamento no PostgreSQL;
comparação posterior detecta, mas não desfaz, uma alteração já commitada. Por isso
o bloqueio SQL prévio, a exclusividade do processo e a autorização de gravações
técnicas são obrigatórios. Não há reconexão, Stripe ou provisionamento autorizado
por esta preparação.

## P3.15D.6C — diagnóstico da validação HTTP, sem reabrir o cluster

A execução P3.15D.6B criou o cluster `a63388b04844`, identidade
`7714408141576184216`, e encerrou o PID 11004 após falhar na asserção de HTTP 200.
As migrations e a transação da fixture já haviam terminado. Nenhum acesso Stripe
foi executado e o journal de catálogo não foi inicializado. Não repetir initdb,
migrations ou criação da fixture para recuperar essa validação.

O script foi executado por stdin (não há arquivo de script salvo no repositório).
O trecho HTTP usou `Client(SERVER_NAME='127.0.0.1')`, `force_login(usuario)` e
`GET reverse('configuracao:gerenciar_assinatura')`, ou seja,
`GET /configuracao/assinatura/`, sem servidor e sem consultar o serviço da porta 8000.
O status original não foi capturado; não o apresentar como uma medição preservada.

Causa reproduzida offline: `core.settings_stripe_homologacao` antepõe
`WebhookHomologacaoMiddleware`. Esse gate valida `_contexto_runtime` em **todas**
as requisições, antes da autenticação, não somente nos webhooks. O provisionamento
não tinha atestado a conta nem chamado `instalar_contexto`: com contexto ausente,
o resultado é 403, sem redirect, categoria `recusado`, antes da view e dos decorators.
Os testes anteriores de acesso à fixture usavam `core.settings_test`, sem esse
middleware. Ausência de atuação operacional não é a causa desse bloqueio.

`tests.test_fixture_homologacao_http` compara os dois cenários em SQLite em memória
e registra antes de cada asserção URL, método, status, redirect, gate, autenticação,
papel administrativo, atuações e situação comercial. Não registra sessão/cookies,
credenciais ou corpos completos. Permissão de módulo do plano e regularidade da
assinatura são decisões distintas; não interpretar o primeiro booleano como
autorização operacional completa. O teste com contexto atestado usa somente mock,
não é uma instrução para fabricar atestação no ensaio real.

**Correção mínima proposta para o roteiro, ainda não executada:** separar a prova
local da fixture da inicialização financeira. No processo de diagnóstico local,
usar `core.settings_test_postgresql`, selecionar explicitamente o banco
`p313_a63388b04844_test` antes de ORM, manter backend/identidade P3.13, bloquear
dotenv e toda saída externa, e executar o probe HTTP local sem contexto Stripe.
Não remover ou afrouxar o gate do servidor de homologação. O servidor futuro
continua usando o lançador protegido, com conta/Price/contexto atestados antes
de aceitar requisições. Nenhuma alteração de produção é necessária para esse
diagnóstico de roteiro.

Uma futura retomada exige autorização específica para reabrir **este** cluster
preservado, não criar outro nem reutilizar um cluster de outro RUN_ID. Conferir
pg_controldata e, em toda conexão, `SELECT system_identifier::text FROM
pg_control_system()`, `SHOW data_directory`, `SHOW port` e `SHOW listen_addresses`.
Exigir identidade `7714408141576184216`, caminho autorizado, PID novo comprovado,
SCRAM e 127.0.0.1:55439 antes de consultas da fixture.

Consultas necessárias: IDs/vínculos de Ministério, Igreja, usuário e perfil;
grupos canônicos e permissões, sem ler senhas; plano pelo código
`p315d_a63388b04844`; consumo ativo; ausência de Customer, assinatura, alterações
pagas e histórico financeiro do Ministério; registros de migrations 0043–0046.
Filtrar sempre pelo RUN_ID/IDs sintéticos e não consultar outros tenants.
O plano inicial de envolver o probe em transação revertida foi rejeitado pela
P3.15D.6D: a guarda sem HTTP em atomic produz 302. Não repetir esse procedimento;
seguir a proposta em autocommit da P3.15D.6E, com nova autorização explícita para
as gravações técnicas delimitadas. Registrar a evidência sanitizada antes da
asserção, preservar a fixture e encerrar somente esse cluster. A retomada não autoriza Stripe:
Product, Price e journal devem continuar ausentes até nova liberação financeira.

## P3.15D.6A — provisionamento do catálogo, exclusivamente offline nesta entrega

O contexto opt-in `core.stripe_provisionamento.CatalogoProvisionamento` estende
o **mesmo** `TransporteTeste`, por `provisionamento=contexto`; não é um transporte
alternativo e não modifica webhook, permissões ou serviços financeiros produtivos.
Sem esse opt-in, as rotas de catálogo continuam bloqueadas. Com ele, Customer,
Checkout, Subscription, Invoice, portal e eventos ficam bloqueados, inclusive GET.
Não combinar esse contexto com o de contratação.

Escopo fixo: RUN_ID `a63388b04844`, conta `acct_1RgbCBAnZfni1bcX`, API
`2025-06-30.basil`, Product `GereIgreja — P315D — a63388b04844` e Price BRL
1.000 centavos mensal, intervalo 1, licensed, per_unit, sem trial ou transformação.
Metadata de ambos contém somente o RUN_ID. Price só pode referenciar o Product
confirmado no journal. Somente POST dos dois objetos e GET de seus IDs confirmados
são permitidos; listas, filtros, edição, exclusão e parâmetros adicionais são negados.
Não há quantidade no Price: a quantidade 1 pertence ao futuro Checkout, não autorizado.

O construtor exige o diretório externo já provisionado
`%TEMP%/gereigreja-p313-a63388b04844`, sem symlink/junction/reparse point.
`catalogo-stripe.json` guarda conta/RUN_ID, chaves idempotentes, primeiro envio,
estado e campos conferidos dos objetos, **nunca credenciais ou respostas integrais**.
As chaves `gi-p315d6-a63388b04844-product-v1` e
`gi-p315d6-a63388b04844-price-v1` são gravadas e sincronizadas antes do HTTP.
Uma retentativa mantém os parâmetros e a chave; objeto confirmado é reutilizado
localmente, sem novo POST. GET explícito reconfirma o objeto remoto.

Um lock exclusivo impede duas operações simultâneas. Crash deixa o lock para
análise manual; claim, journal e temporário interrompido não devem ser removidos
para tentar novamente. Journal ausente após inicialização, inválido ou erro de
persistência bloqueiam o envio. Resultado remoto incompatível fica em exceção.
Após resposta perdida, retry explícito é permitido somente dentro de 23 horas do
primeiro envio; fora da janela ou com relógio regressivo, bloquear POST e conciliar
administrativamente. Não criar outro objeto nem trocar chave para compensar falha.

Preflight de provisionamento: `validar_preflight(environ)` exige 55439 livre e
informa a situação de 8000, sem conectar a serviços ou encerrar processos.
Para iniciar Django posteriormente, 8000 deve estar livre. O novo cluster exige
também a verificação P3.13 de diretório inexistente, SCRAM, PID, porta e identidade.
TEMP/TMP precisam ser fixados no diretório-base aprovado **antes** do processo
Python. A validação rejeita nomes herdados PG*, DATABASE_URL, DJANGO_SETTINGS_MODULE,
STRIPE* e proxies; não lê valores nem substitui silenciosamente configurações.

Na fixture, criar um Ministério ativo e identificável, uma única Igreja concreta
com nome distinto, uma pessoa ativa e usuário não superuser com grupo canônico
`contas.constants.ADMIN_MINISTERIO`, perfil e tenant coerentes. Preservar o catálogo
histórico e conferir a receita `catalogo_sintetico` (2 pessoas, 1 Igreja, só Secretaria).
Antes da assinatura, exigir acesso HTTP autorizado à gestão/contratação e ausência
de atuação operacional e módulos pagos; não criar assinatura ou atuação artificial.
Depois de assinatura regular e compatível, validar o resolvedor canônico e as
permissões reais, sem mudar grupos ou permissões para obter aprovação.

A extensão não recebe credenciais nem inicia serviços automaticamente. O futuro
operador deve utilizar entrada oculta, verificar Test Mode e conta por
`confirmar_conta`, TLS, versão, ausência de proxies/redirects e logs sanitizados
antes de qualquer POST. A proteção de dotenv permanece obrigatória antes dos
demais imports. A autenticação da CLI não substitui essa atestação do transporte.
Provisionamento, migrations no banco descartável e operações Stripe exigem nova
confirmação específica; esta entrega termina nos testes offline.

## P3.15B — barreiras offline para Stripe Test Mode

`homologar_stripe.py` é um lançador separado, não importado por produção.
`core.settings_stripe_homologacao` exige `GEREIGREJA_STRIPE_HOMOLOGACAO=SOMENTE_TEST_MODE`
e todas as confirmações/identidades PostgreSQL P3.13. Usa exclusivamente o banco
`p313_<RUN_ID>_test`, com backend protegido; não usa o banco administrativo nem
SQLite. Não cria cluster, banco, catálogo ou migrations. A criação do schema e
dos dados sintéticos depende de autorização e provisionamento separados.

O lançador instala as guardas permanentes de dotenv e rede. Outros destinos são
recusados; libpq fica restrita a `127.0.0.1:55439` e o servidor a
`127.0.0.1:8000`. Somente o delegado HTTPS Stripe pode sair na porta 443,
com TLS verificado, host fixo, sem proxies herdados ou redirects. Integrações
não necessárias permanecem sem credenciais; e-mail usa backend dummy.

Credenciais são solicitadas por `getpass` após inicializar settings protegidos,
somente em terminal interativo; não usar argumentos, arquivos `.env`, logs ou
chaves de produção. O transporte recusa chaves ausentes/Live/restritas e exige
`sk_test_`. O prefixo não basta: antes de operações financeiras, consulta
`GET /v1/account` com autorização explícita para o `acct_` aprovado, verifica ID
e exige a versão remota `2025-06-30.basil`. Resposta sem versão comprovada também
bloqueia. Nenhuma chave de teste deve ser enviada no chat.

Cada chamada revalida chave, versão, destino e ausência de contexto Connect.
Respostas financeiras exigem `livemode=False`; endpoints de atualização de
subscriptions, cancelamento direto, estorno e troca de plano não são liberados.
Logs omitem credenciais/cabeçalhos e traceback; não salvar corpos de requisição.
Timeout mantém a classificação transitória do SDK, sem trocar chave, intenção
ou cobrança; não concede a primeira atestação. Divergência de modo/identidade
ou resposta inválida bloqueia o fluxo. `stripe.claim` impede dois
lançadores/reutilização automática após falha; não remover essa marca para retry.

O middleware exclusivo do ensaio verifica corpo bruto e `Stripe-Signature`,
`livemode=False`, versão e conta/contexto quando presentes. Como eventos diretos
não contêm a conta, também consulta o ID do evento na conta atestada e compara
tipo, versão e dados antes do handler e fora dos locks. Se não puder confirmar,
recusa sem mutação. O handler existente continua verificando a assinatura,
sem alteração do corpo. O segredo precisa ser exclusivo desse destino/conta.
Eventos arbitrários gerados apenas pelo CLI não comprovam o fluxo financeiro.

Rejeitar universalmente `livemode=True` no webhook de produção bloquearia
pagamentos reais legítimos. Nenhuma mudança no handler produtivo é necessária
para este isolamento; não importar configuração de homologação na regra comercial.

Validação inteiramente offline, sem Django setup ou conexão:

```powershell
.venv/Scripts/python.exe -B -m unittest tests.test_stripe_homologacao tests.test_p313_guardas_sem_banco -v
```

Execução FUTURA, somente após autorização específica da conta, recursos Stripe,
novo cluster descartável e destino de webhook; não executar nesta preparação:

```powershell
# Configurar antes as confirmações P3.13 do NOVO alvo autorizado.
$env:GEREIGREJA_STRIPE_HOMOLOGACAO = 'SOMENTE_TEST_MODE'
.venv/Scripts/python.exe -B homologar_stripe.py --conta '<ACCT_AUTORIZADA>' --ministerio-id '<ID_SINTETICO>' --plano-id '<PLANO_SINTETICO>' --price-id '<PRICE_TESTE>' --autorizar-rede CONECTAR_SOMENTE_STRIPE_TEST_MODE
```

O lançador não inicia encaminhador de webhook, não registra endpoints e não
altera o painel Stripe. Esses recursos e seus custos exigem aprovação separada.
Atestação, API/headers reais, permissões, encaminhamento e recuperação precisam
de homologação externa futura. Aprovação offline não homologa integração financeira.

## P3.15D.1 — filtro por ensaio e primeira contratação

Escopo planejado: conta `acct_1RgbCBAnZfni1bcX`, API `2025-06-30.basil`, novo
RUN_ID `a63388b04844`, diretório externo
`C:/Users/ju_ju/AppData/Local/Temp/gereigreja-p313-a63388b04844` e PostgreSQL
17.6 somente em `127.0.0.1:55439`. Planejamento não autoriza provisionamento,
conexão, migrations ou recursos Stripe. Não reutilizar clusters anteriores.

`core.stripe_ensaio.EscopoEnsaio` recebe RUN_ID, conta, Ministério, plano e Price
explicitamente. No lançamento, valida fixture nova: Ministério com nome iniciado
por `P315D <RUN_ID>`, ativo, sem Customer/assinatura/alterações anteriores, catálogo
sintético exato e capacidade compatível. Não cria registros ou resolve permissões
artificialmente. A fixture deve usar Admin Ministério, perfil/contexto canônicos e
uma primeira Igreja de nome distinto, preservando o ID criado pelo signal.

`catalogo_sintetico(run_id, price_id)` retorna somente uma receita, sem ORM ou API:
nome canônico `crescimento`, código `p315d_<RUN_ID>`, mensal R$ 10,00 BRL,
anual indisponível, 2 pessoas ativas/1 Igreja, Secretaria habilitada, demais módulos
e suporte desabilitados; ativo, visível e contratação pública habilitada apenas
nesse banco descartável. Preencher `stripe_product_id` com o Product de teste e
o Price recebido apenas em `stripe_price_id_mensal`. Não sobrescrever plano
existente; se nome/código já estiverem ocupados, interromper. Preservar Rede
provisionado pelas migrations e outros catálogos. A receita não cria Pioneiro.

Após atestar a conta e antes de iniciar o servidor, o lançador consulta somente
o Price informado. Exige objeto ativo em Test Mode, BRL, 1.000 centavos, mensal,
intervalo 1, sem uso medido/trial/transformação de quantidade e Product igual ao
plano sintético. Falha interrompe; não corrige catálogo ou conta remotamente.

Antes de POST Customer/Checkout, o transporte associa a intenção já persistida
ao ensaio em `requisicao_checkout.ensaio`. Ministério precede intenção sob lock;
o HTTP ocorre após encerrar a transação. Chave idempotente e corpo codificado do
SDK devem corresponder exatamente aos parâmetros congelados. A marca inclui
RUN_ID, conta, Ministério, plano, Price e intenção; outra marca/intenção é
recusada. Não há alteração de schema, metadata enviada à Stripe ou regra financeira.

No webhook, assinatura/corpo bruto, Test Mode, conta, versão e origem remota
continuam verificados. O filtro exige a marca persistida e o Customer conciliado
entre Ministério, intenção e parâmetros. Checkout sem ID local ainda é aceito
quando metadata e Subscription provam a mesma intenção. Subscription pode ser
consultada fora dos locks; seu Customer, Price e metadata são conferidos. Não
se presume que Customer, Checkout, Subscription e Invoice tenham metadata igual.

Invoice aceita vínculos legados ou Basil (`parent.subscription_details` e
`line.pricing.price_details`). Vínculos contraditórios, outra intenção/Customer,
Price, valor/moeda inesperados, proration ou fatura composta são recusados sem
chamar o handler financeiro. Para o primeiro pagamento, exigir BRL 1.000 centavos.
Sem metadata suficiente e sem vínculo local que o handler consiga resolver,
aguardar Checkout e reentregar explicitamente depois: o filtro não enriquece o
corpo assinado nem cria outra alteração para preencher a lacuna. Recusa HTTP 403
ou espera de correlação HTTP 409 não deixam recibo de sucesso. Não presumir que
a CLI fará essa retentativa.

O webhook produtivo não foi alterado. Efeitos e recibos continuam nos serviços
existentes; eventos duplicados são processados por sua idempotência original.
O filtro também não autoriza cancelamento/portal ou alterações de assinatura:
o transporte do primeiro ensaio permite somente suas escritas Customer/Checkout.

### CLI oficial e encaminhamento — somente roteiro futuro

Referências consultadas em 01/12/2026: [Stripe CLI](https://docs.stripe.com/cli),
[listen](https://docs.stripe.com/cli/listen),
[releases oficiais](https://github.com/stripe/stripe-cli/releases).
Release proposta para fixar o ensaio: v1.55.15 Windows x64; conferir artefato e
checksum/assinatura oficiais antes de instalar. Não executar instaladores remotos
por pipe nem habilitar atualizações automáticas durante o ensaio
(`STRIPE_NO_AUTO_UPDATE=1`). Após autorização, conferir `stripe version` e
`stripe listen --help` antes de autenticar. A CLI não foi instalada nesta etapa.

Versões acima de v1.50.0 exigem habilitação administrativa de acesso CLI na
conta/ambiente antes do login. Esse procedimento, autenticação e seleção da
conta de teste precisam de autorização própria; não ler arquivos de credenciais
da CLI nem passar chaves como argumentos. Não selecionar Live Mode.

Comando FUTURO, após verificar conta, modo, assinatura e versão dos eventos:

```powershell
stripe listen --events-from '@self' --events checkout.session.completed,invoice.paid,invoice.payment_failed,customer.subscription.updated,customer.subscription.deleted --forward-to http://127.0.0.1:8000/configuracao/stripe-webhook/
```

Não usar `--live`, `--latest`, `--print-json`, `--skip-verify` ou encaminhamento
Connect. Não é necessário criar destino público no Dashboard para usar listen.
O segredo fornecido pela CLI será informado ao lançador em entrada oculta, sem
captura de tela/log. Servidor em `127.0.0.1:8000`, ALLOWED_HOSTS restrito e guarda
de socket recusando bind externo; não iniciar serviço em `0.0.0.0` nem túnel.

**Incompatibilidade a verificar:** listen documenta eventos na versão padrão da
conta ou mais recente, sem garantia de selecionar arbitrariamente Basil. O GET
de identidade com cabeçalho Basil não altera nem comprova a versão dos webhooks.
Se os eventos não forem Basil, interromper e propor destino/encaminhamento de
teste compatível, sem mudar a versão global da conta, sem reescrever payload
assinado e sem afrouxar o filtro. O mínimo de CLI para esse contrato não foi
comprovado; fixar a release não substitui o teste de compatibilidade.

Permissões futuras separadas: provisionar cluster/schema/fixture; instalar e
autenticar CLI; criar um Product/Price de teste; GET conta/Price/Customer/listas;
POST Customer/Checkout; pagamento de teste gerando Subscription/Invoice; receber
eventos assinados e GET Event/Subscription para correlação; inspecionar estados
sanitizados. Nenhuma dessas operações foi executada nesta preparação.

Interromper por conta/mode/API divergentes, fixture fora do alvo, assinatura
inválida, relacionamento não comprovado, valor/período/Price inesperado ou
duplicação. Preservar evidências sanitizadas e resultados remotos; não criar
nova cobrança para recuperar falha. Não autoriza upgrade, downgrade, troca de
ciclo, trial, cupom, crédito, estorno ou suspensão automática de recorrência.

## P3.15D.2 — compatibilidade comprovada da CLI e reentrega

Inspeção pública da tag **v1.55.15**, sem instalar/autenticar ou consultar a conta:
[listen.go](https://github.com/stripe/stripe-cli/blob/v1.55.15/pkg/cmd/listen.go),
[proxy.go](https://github.com/stripe/stripe-cli/blob/v1.55.15/pkg/proxy/proxy.go),
[webhook_event_processor.go](https://github.com/stripe/stripe-cli/blob/v1.55.15/pkg/proxy/webhook_event_processor.go).
`listen` configura `UseLatestAPIVersion` como booleano: padrão da conta ou latest.
Não há seleção arbitrária `2025-06-30.basil`. O processador filtra mensagens por
essa opção; `--use-configured-webhooks` (alias antigo `--load-from-webhooks-api`)
carrega rotas/tipos, mas `EndpointRoute` não transporta versão de API. Portanto,
criar um endpoint Basil e carregar suas rotas pela CLI não comprova que o corpo
encaminhado será Basil. `--stripe-version` de comandos de recursos/HTTP não
constitui seleção de versão do listener nem conversão de um Event existente.

A sessão mostra DefaultVersion/LatestVersion no estado Ready. Confirmar primeiro
o modo de teste e a conta exata; a indicação da sessão é preflight, não substitui
`event.api_version` em cada evento. `resumir_evento_assinado` permite inspecionar
localmente somente ID, tipo, versão e livemode depois da assinatura criptográfica,
sem dados do objeto, metadata, autenticação ou assinatura. Não autoriza pagamento
ou comprova sozinho a conta: os gates completos continuam obrigatórios. Versão
ausente fica nula; versão diferente é recusada sem presumir Basil.

### Três resultados distintos no adaptador de homologação

- Inválido (assinatura, modo, versão, identidade ou payload incompatível):
  HTTP 403, `X-GereIgreja-Webhook-Status=recusado`, sem handler/mutação financeira.
- Envelope válido mas Customer/intenção fora do ensaio: HTTP 403 com
  `fora_do_ensaio`; não processar nem reclassificar como pagamento do ensaio.
- Evento provado por conta/modo/Customer/Subscription/Price, mas ainda sem vínculo
  que o handler consiga resolver: HTTP 409 com `correlacao_pendente`, sem mutação
  comercial nem recibo de sucesso. Sem prova suficiente não declarar legítimo.

O código da CLI reconhece a mensagem WebSocket antes do encaminhamento HTTP.
Não usar ACK/saída da CLI como prova de processamento local; HTTP 403/409 não
garante reentrega automática. Registrar em diário sanitizado o evt_, RUN_ID,
conta, versão, categoria e estado de conciliação, nunca corpo ou segredo.

### Recuperação explícita

1. Manter o ID original; não usar `stripe trigger`, novo Checkout ou cobrança.
2. Resolver o vínculo por evento legítimo/consulta autorizada existente; não
   inventar metadata, período ou assinatura nem marcar pagamento manualmente.
3. Reconferir conta, Test Mode, assinatura, versão e pertencimento ao RUN_ID.
4. Solicitar reenvio do mesmo ID com entrega assinada nova. Não reutilizar header
   antigo, que pode ter expirado. Conferir resposta local e recibo no banco.
5. Repetir o mesmo evento para provar um recibo e uma mensalidade, sem duplicação.

Segundo a [referência oficial de resend](https://docs.stripe.com/cli/events/resend),
`stripe events resend <evt_>` sem `--webhook-endpoint` entrega ao endpoint local
da CLI e à sessão listen ativa; não presumir que exige endpoint público. A janela
documentada é 30 dias. `--webhook-endpoint=<we_>` só deve ser usado para um destino
de teste explicitamente aprovado; não selecionar Connect/Live. Um parâmetro de
versão na requisição de resend não reescreve o snapshot imutável do Event
([Event](https://docs.stripe.com/api/events/object)). Não encaminhar evento
incompatível afrouxando a verificação. Recuperação tardia/fora da retenção ou
período pago vencido exige análise; não concede ativação retroativa.

### Instalação/autenticação futuras, ainda não autorizadas

Obter ZIP Windows x64 e checksums/assinatura da
[release oficial v1.55.15](https://github.com/stripe/stripe-cli/releases/tag/v1.55.15).
Conferir integridade antes de extrair em diretório novo autorizado. Não executar
instalador remoto por pipe. Não usar `stripe config --list`, debug/trace ou
redirecionar stdout bruto da CLI: podem conter credenciais, segredo ou payload.

O root inicializa configuração antecipadamente, antes de processar todos os
flags. Definir `XDG_CONFIG_HOME` para diretório novo **antes da primeira execução**,
além de `--config`; não depender só de `--config` para evitar perfis anteriores.
Fonte: [config.go](https://github.com/stripe/stripe-cli/blob/v1.55.15/pkg/config/config.go).
Conferir armazenamento seguro do SO; fallback em arquivo de credenciais não deve
ser aceito silenciosamente. Recusar variáveis herdadas de chave/conta/contexto;
inspecionar somente nomes, sem ler valores. Login somente pelo operador, com
acesso restrito à conta de teste aprovada, nunca Live; habilitação administrativa
de CLI e armazenamento de credenciais precisam de autorização específica.

```powershell
# FUTURO: somente depois de verificar o ZIP oficial e aprovar os diretórios.
C:/Gereigreja/.venv/Scripts/python.exe -I -B -m zipfile -e '<ZIP_VERIFICADO>' '<DIR_CLI_NOVO>'
$env:XDG_CONFIG_HOME = '<DIR_CONFIG_NOVO_APROVADO>'
$env:STRIPE_NO_AUTO_UPDATE = '1'
$p315Cli = '<DIR_CLI_NOVO>/stripe.exe'
$p315Config = '<DIR_CONFIG_NOVO_APROVADO>/stripe/config.toml'
& $p315Cli --config $p315Config --version
& $p315Cli --config $p315Config listen --help
& $p315Cli --config $p315Config login
& $p315Cli --config $p315Config switch acct_1RgbCBAnZfni1bcX
& $p315Cli --config $p315Config whoami
# Só iniciar se conta/mode e DefaultVersion=Basil tiverem sido comprovados.
& $p315Cli --config $p315Config listen --skip-update --events-from '@self' --events checkout.session.completed,invoice.paid,invoice.payment_failed,customer.subscription.updated,customer.subscription.deleted --forward-to http://127.0.0.1:8000/configuracao/stripe-webhook/
# Reenvio EXIGE autorização do evt_ específico e saída filtrada, sem dump integral:
& $p315Cli --config $p315Config events resend '<EVT_APROVADO>' | C:/Gereigreja/.venv/Scripts/python.exe -I -B -c 'import json,sys; d=json.load(sys.stdin); print(json.dumps({k:d.get(k) for k in ("id","type","api_version","livemode")}))'
```

Comandos são roteiro, não executados. Não exibir whoami completo ou dados de
login no relatório; registrar só conta/mode. Não usar --live, --latest, conexão
sem TLS, --skip-verify ou chave em argumento. Não executar trigger/fixtures,
agent setup ou plugins como parte da preparação.

### Alternativa quando a conta não produzir Basil pelo listener

**Manter listen/Checkout bloqueados.** Propor destino webhook exclusivo de Test
Mode, com `api_version=2025-06-30.basil` definido na criação, sem alterar a versão
global ([versionamento oficial](https://docs.stripe.com/webhooks/versioning)).
Isso exige receptor HTTPS isolado da produção e transporte autenticado para o
ambiente local, sem expor o servidor Django ou reescrever assinatura/corpo.
Infraestrutura, custo, segredo, entrega e retenção precisam de aprovação própria.
Não presumir que a CLI funcione como esse transporte apenas por carregar rotas.

Antes de qualquer pagamento, testar também a comparação com GET Event:
representações por endpoint podem diferir do snapshot recuperado. A checagem
atual de origem compara versão e dados; se divergirem, parar e projetar prova
de proveniência do destino de teste, sem relaxar o gate ou modificar finanças.
Conciliação GET já existente pode ser homologada separadamente, mas não substitui
homologação dos webhooks e não autoriza Checkout nesta etapa.

Autorizações futuras separadas: download/extração, login/permissões CLI,
armazenamento seguro, leitura da conta/versões/eventos, sessão listen, servidor e
novo banco descartável, reenvio dos evt_ escolhidos e eventual novo destino/infra.
Criação de recursos e Checkout/pagamento não fazem parte desta autorização.

Para rodar os testes do Django localmente, sem depender do PostgreSQL, utilize o banco SQLite em memória já configurado no projeto.

## Comando recomendado (padrão Django)

Execute no terminal, na raiz do projeto:

```
python manage.py test --settings=core.settings_test
```

- Isso garante que os testes rodem com banco de dados isolado, rápido e sem afetar dados reais.
- Não é necessário criar ou configurar banco de dados manualmente.

## Comando equivalente (pytest)

Quando houver necessidade de descoberta mais robusta por pacote/pasta de testes,
utilize o pytest com o mesmo settings de teste:

```
python -m pytest --ds=core.settings_test -q
```

Exemplo por escopo:

```
python -m pytest core --ds=core.settings_test -q
```

- O projeto já possui `pytest.ini` com `DJANGO_SETTINGS_MODULE = core.settings_test`.
- O parâmetro `--ds` torna a seleção explícita, sem depender de defaults ou
  overrides herdados para escolher o banco desta rotina.
- Este modo evita inconsistências pontuais de descoberta em alguns rótulos do `manage.py test`.

## Comando oficial padronizado (equipe/CI)

Para manter consistência entre máquinas e pipeline, use o runner padrão do projeto:

O runner aceita override por `TEST_SETTINGS_MODULE`. Antes de usar os exemplos,
confirmar que essa variável está ausente ou definida como `core.settings_test`.
Se houver valor divergente ou dúvida, interromper; não executar o runner nem
confiar no default. Os comandos pytest acima explicitam o settings pelo argumento.

```
python scripts/automation/test_runner.py
```

Exemplo por escopo:

```
python scripts/automation/test_runner.py core
```

## Observações
- O arquivo `core/settings_test.py` já está pronto para isso.
- Testes que precisam executar migrations reais devem usar `core.settings_test_migrations`, também com SQLite em memória.
- A migration histórica `configuracao/0016_seed_plano_rede` provisiona Rede.
  Uma fixture que exige catálogo vazio deve estabelecer essa condição no próprio
  `TestCase`, sem alterar a migration nem relaxar as asserções. Os testes do
  inicializador Pioneiro limpam somente o catálogo descartável da fixture e têm
  cenário separado que reproduz o seed Rede e verifica sua preservação integral.
  Validar ambos os modos com:

  ```text
  .venv/Scripts/python.exe manage.py test tests.test_inicializar_pioneiro --settings=core.settings_test --noinput
  .venv/Scripts/python.exe manage.py test tests.test_inicializar_pioneiro tests.test_alteracoes_pagas_migrations --settings=core.settings_test_migrations --noinput
  ```

  O segundo comando aplica migrations somente ao banco de testes em memória.
- Sempre utilize o parâmetro `--settings` para evitar que os testes rodem no banco de produção.
- Comandos locais que não sejam testes devem receber `--settings=core.settings_local`
  explicitamente. O default de `manage.py` é `core.settings`, não o ambiente local.
  A cadeia local/de teste bloqueia dotenv; não atribuir essa proteção ao default
  produtivo nem executar comandos sem identificar o settings e o banco.

---

**Executor:**
- Qualquer desenvolvedor local.
- Não requer acesso ao PostgreSQL nem variáveis de ambiente do Render.

---

Dúvidas? Consulte este arquivo ou peça orientação ao responsável técnico.

## Ensaio de locks em PostgreSQL descartável

SQLite não comprova locks de PostgreSQL. O módulo
`tests.test_postgresql_pastoral_locking` usa conexões e transações distintas,
eventos explícitos e espera observada no servidor; seus cenários PostgreSQL são
ignorados no SQLite. Ele verifica constraints SQL, PROTECT do ORM separadamente
das FKs, CAS/ABA, composição dos builders e proteção de User contra update/delete.

O ensaio requer autorização específica, cluster/bancos novos e descartáveis,
host loopback e credenciais exclusivas fora do repositório. Nunca usar `.env`,
o SQLite persistente ou banco existente/compartilhado. Settings temporário deve
derivar de `core.settings_test_migrations`, manter migrations reais habilitadas e
definir somente os aliases PostgreSQL descartáveis. Não alterar `settings_local`.

Para testar os helpers de seed/QA nesse ambiente, a configuração temporária
precisa ter nome `core.settings_test*` e declarar os nomes exatos dos bancos de
teste em `DISPOSABLE_POSTGRES_TEST_DATABASES`. O helper ainda exige
`permitir_settings_test=True`; os comandos operacionais não habilitam essa flag.
Host fora de loopback, banco fora da allowlist ou settings operacional continuam
bloqueados. Essa exceção serve somente ao ensaio, não ao provisionamento real.

Preparar cada alias com as migrations reais no próprio banco antes de testar
serviços multi-db. Migrations históricas que ignoram o alias devem ser registradas
como limitação separada, nunca mascaradas com `--fake`. Ao terminar, destruir
somente o cluster criado para o ensaio e conferir o hash do SQLite persistente.

Na PG1, `agenda/0003_set_igreja_agendaeventos.py` consultou `default` ao migrar
`secondary`, usando estado histórico contra schema já atualizado. O ensaio dos
serviços preparou cada banco isoladamente como `default` antes de reutilizar os
aliases; isso não comprova que toda migration histórica respeita multi-db.
Sequências PostgreSQL não voltam com rollback: fixtures que exigem PKs coincidentes
devem prepará-los explicitamente. Também não encadear `cursor.execute().fetchall()`:
executar e buscar o resultado são chamadas separadas na API portátil.

## P3.13 — preparação PostgreSQL comercial (execução não autorizada)

Esta etapa preparou arquivos e verificações offline. **Não iniciou PostgreSQL,
não abriu conexão, não criou bancos e não executou migrations.** Os comandos
abaixo são um roteiro FUTURO; exigem autorização explícita para cada alvo novo.
Não executar esta seção por inferência a partir de pedidos genéricos de teste.

### Ferramentas e alvo

Inspeção local em 30/11/2026: PostgreSQL 17.6 em
`C:/Program Files/PostgreSQL/17/bin`, incluindo postgres, initdb, pg_ctl, psql,
createdb e pg_controldata. Docker/Podman não foram encontrados no PATH; não foi
consultado daemon nem servidor. A existência dos executáveis não comprova
funcionamento do cluster ou das extensões/permissões necessárias.

`core.settings_test_postgresql` deriva de `core.settings_test_migrations`, com
migrations reais e **somente** o alias default. Não modifica settings local,
multidb ou produtivo. O alvo é:

- host literal `127.0.0.1`, porta exclusiva `55439`, sem DNS/socket Unix;
- usuário sintético exclusivo `p313_test`, criado apenas no cluster novo;
- RUN_ID autorizado com 12 caracteres hexadecimais;
- diretório externo `%TEMP%/gereigreja-p313-<RUN_ID>/data`;
- banco administrativo vazio `p313_<RUN_ID>_admin`;
- banco de testes novo `p313_<RUN_ID>_test`;
- credencial exclusiva no arquivo externo `pgpass.conf` do mesmo diretório pai.

Nunca reutilizar instância instalada como serviço, cluster já existente, volume
persistente compartilhado, role de cliente ou credencial operacional. Um cluster
novo é obrigatório mesmo que exista PostgreSQL em loopback. Conferir o TEMP
efetivo do Python e executar preparação/testes na mesma identidade Windows.

### Guardas e limites da proteção

O import dos settings exige `GEREIGREJA_P313_CONFIRMAR`, RUN_ID e o
system_identifier do cluster novo. Sem isso, interrompe antes dos settings comuns.
Variáveis herdadas `PG*` ou `DATABASE_URL` impedem o ensaio; os valores não são
lidos pelas guardas. Não carregar `.env`. O passfile é explícito, externo e
exclusivo: o backend não usa credenciais reais para descobrir o ambiente.
Na execução P3.13B, a importação tardia de `core.backup_views` revelou uma chamada
legada a `load_dotenv()`, posterior ao bloqueio temporário de settings_local.
O settings exclusivo de homologação agora desabilita `dotenv.load_dotenv` e
`dotenv.main.load_dotenv` durante todo o processo, antes dos imports comuns.
A guarda de conexão continua recusando qualquer variável libpq/URL introduzida.
O código produtivo legado não foi alterado por esta correção da infraestrutura.
Na P3.13C foi acrescentada uma guarda de auditoria Python, instalada antes dos
settings comuns, que recusa a abertura de `.env` e `.env.*` com PermissionError.
A contraprova isolada demonstra a recusa antes do acesso ao arquivo; os loaders
e imports tardios também são verificados com SQL proibido antes de iniciar cada
cluster. Essa guarda pertence somente ao processo de homologação PostgreSQL.

`core.postgresql_homologacao_backend` valida host, porta, role, nomes exatos e
passfile antes de abrir socket. Em toda conexão, inclusive a administrativa a
`postgres`, lê somente system_identifier/data_directory antes de autorizar ORM
ou DDL. Identidade divergente fecha a conexão. Essa prova exige o primeiro
handshake: **não substitui** a conferência offline de porta/PID/diretório antes
da autorização. A role bootstrap deste cluster isolado precisa poder consultar
`pg_control_system` e criar o banco de testes; não conceder esses direitos a
roles operacionais para contornar a guarda.

O runner exige `--parallel=1`, backend protegido, nomes exatos e migrations reais.
Adquire `runner.claim` por criação exclusiva antes de conectar, impedindo dois
runners ou reutilização do alvo após crash. Recusa banco de teste existente.
Força keepdb: **não apaga bancos ao terminar**, não faz drop/recreate automático
nem remove o claim. A inspeção e a retirada posterior do cluster são manuais e
dependem de autorização. Não usar `--keepdb` como mecanismo de reutilização.

Timeouts: conexão 3s, lock 5s, statement 10s e sessão idle em transação 15s.
Os testes usam threads/conexões distintas, aguardam eventos e observam
`pg_stat_activity.wait_event_type='Lock'` e `pg_blocking_pids` antes de liberar
o primeiro ator. Medem espera SQL com relógio monotônico e reportam os PIDs.
Deadlock/timeout não é transformado em aprovação.

### Roteiro histórico P3.13 — não executar diretamente

O trecho abaixo preserva o roteiro anterior ao coordenador protegido. Seus
placeholders são deliberadamente inválidos e ele não é uma entrada operacional
vigente. Não copiar/executar a sequência isolada de `initdb`, `pg_ctl` e criação
de banco. Uma execução futura exige autorização específica e entrada fechada do
coordenador existente, com suas guardas contemporâneas, alvo e encerramento
identificados. Preservar clusters, claims e evidências anteriores; não improvisar
substituição de RUN_ID nem inserir senhas em comandos ou histórico do shell.

```powershell
$ErrorActionPreference = 'Stop'
$p313Run = '<RUN_ID_APROVADO_12_HEX>'
$p313Root = Join-Path ([IO.Path]::GetTempPath()) ('gereigreja-p313-' + $p313Run)
$p313Data = Join-Path $p313Root 'data'
$p313Bin = 'C:/Program Files/PostgreSQL/17/bin'
.venv/Scripts/python.exe -c "import os; assert not any(k.startswith('PG') or k == 'DATABASE_URL' for k in os.environ), 'Ambiente libpq herdado: interromper sem ler valores'"
if ($LASTEXITCODE -ne 0) { throw 'Preflight de ambiente falhou' }
if (Test-Path -LiteralPath $p313Data) { throw 'Diretório existente: não reutilizar' }
if (Get-NetTCPConnection -State Listen -ErrorAction Stop | Where-Object LocalPort -eq 55439) { throw 'Porta ocupada: interromper' }
# Responsável prepara root/bootstrap-password.txt e root/pgpass.conf, exclusivos.
& "$p313Bin/initdb.exe" -D $p313Data -U p313_test --auth=scram-sha-256 --pwfile (Join-Path $p313Root 'bootstrap-password.txt')
if ($LASTEXITCODE -ne 0) { throw 'initdb falhou: interromper' }
& "$p313Bin/pg_controldata.exe" $p313Data
if ($LASTEXITCODE -ne 0) { throw 'Identificação do cluster falhou' }
# Registrar e aprovar o system_identifier apresentado, sem usar banco existente.
& "$p313Bin/pg_ctl.exe" -D $p313Data -l (Join-Path $p313Root 'postgresql.log') -o '-h 127.0.0.1 -p 55439' start
if ($LASTEXITCODE -ne 0) { throw 'Inicialização falhou: não conectar' }
$p313Pid = [int](Get-Content -LiteralPath (Join-Path $p313Data 'postmaster.pid') -TotalCount 1)
$p313Listeners = @(Get-NetTCPConnection -LocalPort 55439 -State Listen -ErrorAction Stop)
if ($p313Listeners.Count -ne 1 -or $p313Listeners[0].OwningProcess -ne $p313Pid -or $p313Listeners[0].LocalAddress -ne '127.0.0.1') { throw 'Listener divergente: não conectar' }
if ((Get-Process -Id $p313Pid -ErrorAction Stop).Path -ne (Join-Path $p313Bin 'postgres.exe')) { throw 'Binário divergente: não conectar' }
$env:PGPASSFILE = Join-Path $p313Root 'pgpass.conf'
& "$p313Bin/createdb.exe" -w -h 127.0.0.1 -p 55439 -U p313_test ('p313_' + $p313Run + '_admin')
if ($LASTEXITCODE -ne 0) { throw 'Criação do alvo vazio falhou: não executar testes' }
Remove-Item Env:PGPASSFILE
$env:GEREIGREJA_P313_RUN_ID = $p313Run
$env:GEREIGREJA_P313_CLUSTER_ID = '<SYSTEM_IDENTIFIER_APROVADO>'
$env:GEREIGREJA_P313_CONFIRMAR = 'AUTORIZO_CLUSTER_DESCARTAVEL_P313'
```

Historicamente, o primeiro grupo descrevia criação/inicialização de alvo novo;
não integra os checks offline nem autoriza sua execução atual. O coordenador
protegido e a autorização do alvo prevalecem. Não remover automaticamente
diretórios, bancos ou claims para repetir uma tentativa.

Os exemplos históricos distinguiam **um** ensaio por alvo novo. Não executar
nenhum deles com base apenas neste registro nem reutilizar RUN_ID preservado:

```powershell
# Concorrência: migrations reais da instalação, dois testes anteriores + nove novos.
.venv/Scripts/python.exe manage.py test tests.test_limites_concorrencia.ConcorrenciaPostgreSQLTests tests.test_postgresql_comercial --settings=core.settings_test_postgresql --parallel=1 --noinput --verbosity=2

# Outro cluster/RUN_ID autorizado: cadeia progressiva 0043–0046, banco admin vazio.
.venv/Scripts/python.exe manage.py test tests.test_postgresql_comercial_migrations --settings=core.settings_test_postgresql --parallel=1 --noinput --verbosity=2
```

No ensaio de migrations, unittest.TestCase evita criar schema latest antes do
teste. A execução recusa tabelas preexistentes, aplica o grafo real até 0043,
insere User, Ministério inativo, Igreja de nome distinto, Plano, Assinatura e
mensalidade paga sintéticos. Aplica 0044, 0045 e 0046 progressivamente, sem
reversão/fake, compara todos os valores históricos após cada passo e verifica
unicidade de invoices/checkouts, períodos distintos e vínculos novos nulos no
histórico legado. Tudo permanece no banco descartável para inspeção posterior.

### Cenários e critérios de homologação

- Dois testes anteriores: duas reativações pela última vaga e contratação após
  inclusão concorrente. São baseados em eventos/espera temporal; não substituem
  as observações de espera no servidor dos testes novos.
- Nove testes novos: duas inclusões; contratação versus inclusões; reativação
  versus importação HTTP; alternância HTTP relendo Pessoa após Ministério;
  rollback liberando capacidade sem histórico fantasma; webhook duplicado
  concorrente com único pagamento; latência Stripe integralmente mockada;
  Ministérios distintos sem bloqueio cruzado e sem acesso indevido; limite de
  igrejas sob disputa concorrente.
- Na P3.13, o teste de latência caracterizou o lock durante HTTP. Na P3.14A,
  `test_latencia_stripe_mock_nao_bloqueia_inclusao` exige que uma inclusão termine
  enquanto a resposta Stripe simulada continua suspensa, sem transação no mock.
  O resultado histórico da P3.13C não homologa esta nova implementação.
- Não usar HTTP Stripe real. Há guarda de requests e mocks de respostas, com
  eventos para controlar lentidão, sem depender de rede ou cobrança.
- Os testes preparados podem revelar incompatibilidades ao primeiro ensaio real.
  Não foram executados em PostgreSQL nesta etapa. Não alterar produção para
  acomodar expectativas sem reproduzir e analisar a falha.
- A P3.14A implementou fases curtas com intenção durável, parâmetros e chaves
  persistidos, revalidação e recuperação. Acrescentou dois testes PostgreSQL:
  requisições simultâneas da mesma intenção compartilham a chave e o payload;
  webhook confirma enquanto a resposta do checkout ainda está suspensa.
  Esses testes foram apenas preparados, sem conexão PostgreSQL nesta etapa.
  A autorização anterior não autoriza reexecutá-los após a mudança.

Os 14 testes de `tests.test_stripe_sem_lock`, com Stripe mockado e
`core.settings_test` em memória, verificam as fronteiras HTTP/transação,
intercalação de tentativas, interrupção, timeouts, recuperação, alteração de
consumo e preservação de webhook/histórico. Intercalação local não substitui
concorrência real em PostgreSQL. Para futura execução autorizada, os comandos
PostgreSQL desta seção continuam usando `tests.test_postgresql_comercial` e as
mesmas guardas; não executar o comando nesta preparação.

Verificação offline permitida nesta preparação, sem banco:

```powershell
.venv/Scripts/python.exe -m unittest tests.test_p313_guardas_sem_banco -v
git diff --check
```

Não executar manage.py test/check/migrate nesta fase de preparação. O conjunto
de dez guardas offline não homologa concorrência, backend real, runner ou DDL
PostgreSQL. A publicação continua condicionada à autorização e aos resultados
dos ensaios, à avaliação financeira do HTTP sob locks e à homologação Stripe de
teste separada.

### P3.13B — execução parcial em 30/11/2026

PostgreSQL 17.6, SCRAM, apenas `127.0.0.1:55439`. Diretórios exclusivos externos
ao repositório foram preservados em `%TEMP%/gereigreja-p313-<RUN_ID>`:

| RUN_ID | system_identifier | Resultado |
|---|---|---|
| `35fd39a35cb3` | `7714154088177439248` | Tentativa bloqueada pela guarda após import tardio de dotenv; 11 testes, 1 falha e 20 erros de infraestrutura, incluindo teardown. |
| `e59099b63023` | `7714156162348994520` | 11 testes: 9 aprovados, 2 falhos, nenhum ignorado. |

A primeira tentativa acionou indiretamente o carregador legado de dotenv em
`core.backup_views`; não se afirma ausência absoluta de leitura indireta nessa
tentativa. Nenhum valor foi exibido nem usado para conexão remota: a guarda
recusou novas conexões ao detectar os nomes de variáveis libpq. O processo de
testes terminou e o cluster foi encerrado. O bloqueio de dotenv durante todo o
processo foi então implementado apenas na infraestrutura de homologação. No
alvo seguinte, o import da URLconf foi conferido sem SQL e sem carregar dotenv,
antes da criação do banco sintético.

Os dois testes anteriormente ignorados passaram no segundo alvo. Não foram
observados deadlocks. Os cenários aprovados verificaram os estados finais de
capacidade, isolamento, rollback e pagamento único por webhook duplicado.
Esperas SQL medidas nos cenários aprovados: 0,158–0,575s. No teste com Stripe
mockado lento, inclusão aguardou aproximadamente 0,575s pelo lock ministerial;
isso confirma o risco, não sua correção.

As duas falhas identificadas foram do ensaio: o cronômetro de alternância era
sobrescrito por uma segunda aquisição rápida do mesmo lock; a fixture de
importação não possuía a permissão existente `secretaria.add_pessoa` e recebia
403 antes de disputar capacidade. Foram corrigidos somente o medidor (máximo
das esperas, mantendo a asserção) e a fixture autorizada. Essas correções ainda
não foram reexecutadas em PostgreSQL. Nenhuma regra produtiva foi modificada.

O ensaio independente de preservação histórica 0043–0046 não foi executado.
Embora as migrations tenham sido aplicadas na instalação limpa dos ensaios
de concorrência, isso não comprova preservação da fixture histórica nem a
compatibilidade do inicializador Pioneiro naquele cenário.

A revisão automática bloqueou a criação de um terceiro cluster por interpretar
que os dois alvos autorizados já haviam sido consumidos. Não houve tentativa
de contornar o bloqueio. Ambos os clusters foram encerrados (PIDs 20896 e 12092),
com porta 55439 livre e arquivos preservados. São necessárias autorizações
explícitas para dois alvos adicionais: repetir concorrência corrigida e realizar
o ensaio histórico independente. Não reutilizar os alvos anteriores.

Checks finais: nove guardas offline aprovadas, Django check com
`core.settings_local` e conexão de banco explicitamente proibida, dotenv
bloqueado e `git diff --check` sem erros. Nenhuma conexão com SQLite persistente,
produção ou Stripe real; nenhuma migration fora dos clusters descartáveis;
nenhum commit, push, deploy ou comando de exclusão de diretórios.

### P3.13C — reexecução autorizada em 01/12/2026

Foram utilizados exclusivamente os dois RUN_IDs adicionais explicitamente
autorizados, em PostgreSQL 17.6/SCRAM e `127.0.0.1:55439`, sequencialmente:

| Finalidade | RUN_ID | system_identifier | PID encerrado | Resultado |
|---|---|---|---|---|
| Concorrência | `c4325b3e2662` | `7714279204977619680` | 23580 | 11 aprovados, 0 falhos, 0 ignorados; 32,463s |
| Histórico | `397f9233e728` | `7714280630662731344` | 25192 | 1 aprovado, 0 falhos, 0 ignorados; 14,185s |

Os dois testes que falharam na P3.13B (medição da alternância e fixture de
importação) passaram sem redução das asserções. Houve disputa real de locks
com backends distintos e espera observada no servidor; nenhum deadlock foi
observado. Os estados finais de capacidade, isolamento ministerial, permissões,
rollback e pagamento único por webhook duplicado foram verificados.
As esperas SQL medidas ficaram entre 0,152 e 0,534s. O cenário Stripe mockado
reteve o lock e fez a inclusão aguardar aproximadamente 0,534s: caracterização
controlada do risco conhecido, não benchmark de produção nem correção do HTTP.

O segundo ensaio iniciou com banco administrativo vazio, aplicou o grafo até
0043, inseriu dados sintéticos e só então executou 0044 → 0045 → 0046. Comparou
todos os campos anteriores de User, Ministério, Igreja, Plano, Assinatura e
histórico pago após cada migration. Verificou unicidade de invoice/checkout e
evento, índice de subscription, FKs Ministério/alteração e histórico/alteração,
rejeição de órfão, ausência de duplicação, inicialização idempotente do Pioneiro
gratuito e rollback de status/histórico após falha simulada. A mensagem
`Skipping setup of unused database(s)` é do provisionamento do runner, não de
teste ignorado: o caso histórico constrói seu schema progressivamente.

Antes de cada inicialização, houve contraprova offline de dotenv e imports
tardios sem SQL, conferência do diretório novo/canônico sem reparse points,
porta livre, binário, PID e identidade. A auditoria de abertura de `.env` ficou
ativa em todo o processo PostgreSQL. Nenhum acesso remoto, Stripe real ou
conexão ao SQLite persistente. Não houve alteração de código produtivo:
fingerprint SHA-256 agregado de 1.172 arquivos permaneceu idêntico.

Os dois processos foram encerrados, a porta 55439 ficou livre e os diretórios
`%TEMP%/gereigreja-p313-c4325b3e2662` e
`%TEMP%/gereigreja-p313-397f9233e728` foram preservados. Cada um contém
`identidade.json`, `initdb.log`, `pg_controldata.log`, `postgresql.log`,
`testes.log`, `resultado.json` e o cluster para inspeção. Nenhuma exclusão
automática, commit, push ou deploy. No encerramento do primeiro cluster, uma
comparação literal de barras no caminho recusou a ação antes de executá-la;
o binário foi reconferido e a comparação passou a usar caminhos canônicos,
mantendo as guardas de PID e diretório.

Checks finais: dez guardas offline aprovadas, Django check com
`core.settings_local` e conexão de banco proibida, `git diff --check` sem erros.
P3.13C aprovada no escopo executado. O HTTP externo sob locks ministeriais e
a homologação comercial Stripe permanecem pendentes, sem liberação de deploy
ou dos fluxos comerciais intencionalmente bloqueados.
