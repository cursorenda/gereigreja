Pasta:
docs/apps/

Arquivo:
10-Configuracoes.md

Documento:
APP-10

Família:
Apps — Documentação Funcional

Versão:
1.0

Status:
Oficial

Responsável:
Equipe de Engenharia

Última atualização:
Setembro de 2026

# 10 — Configurações

> O domínio Configurações concentra parâmetros institucionais e operacionais que alteram o comportamento dos demais módulos, preservando escopo por ministério, igreja e contexto funcional.

---

# Sumário

1. Objetivo
2. Escopo
3. Papel deste Documento
4. Princípios do Domínio
5. Ministério e Igreja
6. Configuração Local da Igreja
7. Fallback e Herança
8. Configurações da EBD
9. Programações Padrão
10. Configurações que Afetam Eventos
11. Dados Institucionais da Igreja
12. CNPJ e Dados Documentais
13. Configuração Financeira
14. Departamentos e Estrutura Organizacional
15. Multi-Tenancy
16. Permissões
17. Validação e Integridade
18. Cache e Propagação
19. Auditoria
20. Segurança e Privacidade
21. Testes e Qualidade
22. Compatibilidade e Rollout
23. Limites do Domínio
24. Pontos a Validar
25. Documentos Relacionados
26. Princípios Finais
27. Status

---

# 1. Objetivo

Este documento consolida a visão funcional canônica do domínio Configurações do GereIgreja.

Seu objetivo é registrar:

- quais tipos de configuração pertencem ao domínio;
- como configurações ministeriais e locais se relacionam;
- como outros módulos consomem essas definições;
- como fallback, override e herança devem funcionar;
- quais alterações possuem impacto operacional amplo;
- quais regras são de negócio e quais pertencem à implementação técnica.

Este documento não substitui Models, Forms, Services, Signals, Backend, Segurança ou documentação específica de cada módulo consumidor.

---

# 2. Escopo

O domínio Configurações cobre, conforme as fontes auditadas:

- dados institucionais da igreja;
- configuração ministerial;
- configuração local da igreja;
- parâmetros da EBD;
- programação padrão da igreja;
- recorrência;
- horários;
- parâmetros utilizados por Agenda e Eventos;
- referências financeiras da igreja;
- estruturas organizacionais e departamentais;
- catálogos e dados auxiliares;
- preferências ou parâmetros operacionais compartilhados.

Nem toda configuração técnica do projeto pertence a este domínio funcional.

---

# 3. Papel deste Documento

Este é o documento funcional canônico de Configurações em `docs/apps/`.

A relação esperada é:

```text
docs/apps/10-Configuracoes.md
        ↓
Política funcional de configuração
        ↓
configuracao/
docs/apps/03-Financeiro.md
docs/apps/06-EBD.md
docs/apps/07-Eventos.md
docs/apps/09-Usuarios.md
        ↓
Consumo das configurações por domínio
```

Cada módulo consumidor continua responsável por documentar o comportamento específico decorrente dessas configurações.

---

# 4. Princípios do Domínio

Configuração deve representar política explícita, não regra escondida em código.

Princípios:

- configuração deve possuir escopo definido;
- valores locais devem prevalecer apenas quando houver override legítimo;
- fallback deve ser previsível;
- mudança de configuração não deve atravessar tenants;
- configuração não deve substituir autorização;
- alterações relevantes devem ser rastreáveis;
- defaults devem ser seguros e documentados.

---

# 5. Ministério e Igreja

A documentação atual mostra dois níveis recorrentes de configuração:

```text
Ministério
↓
governança e padrão global

Igreja local
↓
override operacional quando permitido
```

Essa separação aparece claramente na evolução da EBD e também em outras áreas da plataforma.

### Cadastro público inicial — P3.1

O cadastro público mantém o nome do Ministério separado do nome da primeira
Igreja. Exige nome da Igreja (até 255 caracteres), tipo `sede` ou `independente`,
cidade e estado. Neste fluxo, o estado utiliza as UFs brasileiras já previstas
no modelo Igreja, cujo país padrão é Brasil; o catálogo global de localidades
não amplia os países aceitos por esse formulário. A cidade possui validação de
formato e tamanho, sem exigir correspondência com o catálogo de municípios.

Dentro da transação do cadastro, a view exige exatamente uma Igreja criada pelo
signal do Ministério e atualiza essa mesma unidade, preservando seu ID e os
registros derivados. Sede e Independente não recebem Igreja superior. Falhas
nessa identificação propagam para o rollback do cadastro. O signal global,
os cadastros anteriores, as regras de aprovação, os grupos, as atuações e a
concessão de planos e assinaturas permanecem com seus comportamentos existentes.

CNPJ, CEP, endereço completo, pastor e logo não são exigidos nessa entrada.
A obrigatoriedade global dos campos do modelo Igreja não é alterada. A senha
do responsável passa pelos validadores configurados do Django, preservando a
confirmação de senha e a política global existente.

O princípio funcional é:

- o Ministério pode fornecer padrão;
- a igreja pode possuir configuração própria quando o domínio permitir;
- o sistema deve saber qual fonte está vigente.

---

# 6. Configuração Local da Igreja

A configuração local permite adaptar comportamento operacional sem alterar a política global para todas as igrejas.

A EBD é o exemplo mais bem documentado desse padrão.

A documentação registra campos locais na igreja para:

- `ebd_periodo`;
- `ebd_dia_semana`;
- `ebd_horario`.

Esse modelo deve ser utilizado apenas quando o domínio realmente exigir autonomia local.

---

# 7. Fallback e Herança

A estratégia documentada para EBD é:

```text
Existe configuração local válida?
   ├── Sim → usar valor da igreja
   └── Não → usar configuração ministerial
```

Esse padrão é descrito como **dual-source com prioridade local** durante rollout.

Fallback deve ser:

- explícito;
- determinístico;
- testável;
- visível para suporte quando necessário.

Não deve existir escolha ambígua entre múltiplas fontes.

---

# 8. Configurações da EBD

A configuração da EBD controla:

- tipo de período;
- dia da semana;
- horário.

Esses valores influenciam diretamente:

- geração de períodos;
- lições;
- cronograma;
- chamada;
- frequência;
- agenda;
- preparação anual.

Mudanças nesses parâmetros podem alterar comportamento operacional relevante.

Por isso, não devem ser tratadas como simples preferências visuais.

---

# 9. Programações Padrão

A documentação de Eventos registra a evolução de Programações padrão da igreja.

Capacidades documentadas incluem:

- recorrência;
- frequência avançada;
- hora de término;
- cálculo de duração;
- validações condicionais;
- resumo da configuração.

Programações padrão são configurações que geram comportamento repetitivo em Eventos e Agenda.

---

# 10. Configurações que Afetam Eventos

Programações configuradas podem gerar ou orientar eventos.

A documentação atual registra:

- integração entre Configurações e Eventos;
- proteção contra conflitos com EBD;
- consolidação do Evento como modelo funcional principal.

Portanto, Configurações define política de recorrência; Eventos executa o ciclo de vida do evento.

---

# 11. Dados Institucionais da Igreja

A configuração da igreja contém dados institucionais utilizados por vários módulos.

Exemplos encontrados nas fontes:

- dados cadastrais;
- CNPJ;
- parâmetros EBD;
- referências financeiras;
- dados operacionais usados por documentos e fluxos.

Esses dados devem possuir fonte de verdade clara.

---

# 12. CNPJ e Dados Documentais

A documentação para usuário final registra comportamento de CNPJ com opção de utilizar o CNPJ do Ministério.

O comportamento documentado é:

```text
Usar CNPJ do Ministério
→ valor herdado e não editável localmente

Usar CNPJ próprio
→ igreja informa seu próprio valor
```

Também é documentada atualização automática quando o CNPJ ministerial muda para igrejas que utilizam essa opção.

Esse é outro exemplo de herança controlada entre Ministério e igreja.

---

# 13. Configuração Financeira

As fontes recentes indicam que a configuração da igreja também participa de definições financeiras, como referência a conta padrão de eventos.

O domínio Configurações deve apenas armazenar e governar essas escolhas.

As regras de movimentação, autorização e contabilização continuam pertencendo ao Financeiro.

---

# 14. Departamentos e Estrutura Organizacional

A documentação recente indica evolução da relação entre:

- Ministério;
- igreja;
- departamentos;
- Financeiro.

Configurações pode fornecer estrutura e parâmetros, mas não deve assumir as regras funcionais dos departamentos.

A autoridade funcional sobre departamentos permanece em `docs/apps/05-Departamentos.md`.

---

# 15. Multi-Tenancy

Toda configuração local deve estar vinculada ao tenant correto.

É obrigatório impedir:

- edição de configuração de outra igreja;
- aplicação de override de outro tenant;
- cache compartilhado incorretamente;
- leitura de parâmetros fora do escopo;
- propagação indevida de dados institucionais.

Configuração ministerial pode possuir escopo mais amplo, mas isso deve estar explicitamente previsto.

---

# 16. Permissões

`Ministerio.administrador_principal` identifica a administração/propriedade atual
da organização. Não é apenas o criador histórico, nem implica `is_staff`,
`is_superuser` ou autoria dos registros. Seu reconhecimento funcional permanece
sujeito aos guards, à atuação compatível e ao escopo de cada operação; a identidade
técnica específica da Demo não é uma regra para Ministérios comuns.

Na administração ministerial integrada pela Fase 2C2B2-5A, o guard canônico precede a restrição por atuação e o escopo tenant/objeto. Configurações, edição de Ministério, gestão de igrejas e suas programações, gestão administrativa departamental e billing exigem atuação Admin Ministério. A leitura institucional geral e as carteirinhas admitem também Secretaria Ministerial quando o guard vigente autoriza. Tesouraria Ministerial e atuações locais/Membro não habilitam essas administrações por papéis acumulados.

Billing conserva as regras comerciais. `DepartamentoVinculo` não concede administração. Na fase 5A, Meus Departamentos e Hub pessoal permaneceram inalterados; a integração pessoal posterior está descrita em [Departamentos](05-Departamentos.md#contexto-pessoal-departamento--2c2b2-5c2). Catálogo de cidades, novidades, perfil próprio, troca de senha e seleção de igreja mantêm controles próprios. Métricas exclusivas de superuser, validação técnica de imagens e webhook Stripe preservam seus controles técnicos, sem novo bypass de staff para gestão ministerial.

A URL compartilhada de departamentos conserva a leitura e os POSTs de adicionar/encerrar vínculo de equipe de operadores locais sem papel Admin. Na fase 5A, essas operações ainda não integravam o recorte contextual B5B; a gestão local posterior 5D1 exige policy, atuação Pastor/Secretário Local e escopo de igreja, conforme [Departamentos](05-Departamentos.md#5-escopo-e-autorização). Escritas estruturais exigem atuação Admin; a leitura administrativa por um usuário que acumula Admin também exige essa atuação. Um vínculo departamental não habilita nenhuma dessas administrações.

Nem todo usuário pode alterar configuração.

A autorização deve considerar:

- usuário;
- igreja ativa;
- nível hierárquico;
- regra da página;
- tipo de configuração;
- escopo da alteração.

Na P3.6, as rotas de billing possuem uma exceção restrita para regularização:
administrador reconhecido, organização ativa e inequívoca e perfil coerente podem
consultar/regularizar sem atuação operacional quando a assinatura estiver
irregular ou faltar plano efetivo. Atuações incompatíveis continuam negadas.
Sem plano efetivo, módulos e novas inclusões dependentes de capacidade não são
liberados; limite desconhecido não é apresentado como ilimitado. O Pioneiro é
identificado por `codigo_plano='pioneiro'`, e a contratação gratuita utiliza a
contagem central de pessoas ativas, preservando os limites configurados no plano.

Visualizar um valor não implica permissão para modificá-lo.

#### Regularização e conciliação — P3.11

A gestão de assinatura permite consultar pessoas ativas e inativá-las usando a
mesma permissão da página de pessoas, com escopo ministerial validado no backend.
A ação aceita somente inativação; não cria atuação, não libera módulos nem
permite aumento de consumo. O status Inativo deve existir administrativamente.
Igrejas não possuem inativação: esta ação não exclui igrejas ou seus dados.
A revalidação permanece sem nova cobrança e sujeita ao período pago comprovado.

Faturas de renovação geram alterações pagas distintas. Uma fatura só completa
checkout confirmado sem invoice quando o período comprovado coincide.
Invoices legadas são reconhecidas pelo identificador exato no histórico, sem
reescrever esse histórico; divergências financeiras exigem conciliação e não
produzem nova mensalidade ou ativação automática.

Cadastro e fallbacks gratuitos usam a mesma validação: Pioneiro identificado
por código, ativo, preços mensal e anual zerados e consumo dentro dos limites
configurados. Esta verificação não modifica clientes ou planos existentes.

### Capacidade comercial — P3.7

Os limites configurados no plano efetivo são ministeriais: pessoas com status
`Ativo` em todas as igrejas e quantidade total de igrejas cadastradas. Igreja
não possui estado de inativação neste modelo. Zero representa ilimitado;
ausência de plano não representa capacidade disponível. A elegibilidade do
Pioneiro exige plano ativo e capacidade para pessoas e igrejas, sem teto numérico
substituto no código. O Pioneiro gratuito não vence por tempo nem por consulta
de um consumo excedente; trial conserva seu mecanismo separado.

Os serviços `erros_capacidade_plano`, `validar_capacidade_ativacoes` e
`salvar_pessoa_com_capacidade` concentram a comparação e a validação do aumento
de consumo. Cadastro, edição, aprovação, alternância de status e visitantes
usam a revalidação na gravação. Importação valida cada linha, preservando a
política existente de resultado parcial; reativação em massa verifica a
capacidade do lote inteiro antes de gravar. Edição sem aumento, correção e
inativação permanecem permitidas. As transações operacionais serializam a
validação por Ministério com `select_for_update`; SQLite não comprova locks
concorrentes de PostgreSQL.

Na P3.7B, o protocolo comercial adquire primeiro o lock exclusivo do Ministério
com `bloquear_ministerio_capacidade`, dentro de `transaction.atomic()`, e depois
os registros individuais. Edição e lote não antecipam o lock de Pessoa; a
importação inicia esse protocolo por linha. Gravação parcial identifica o
Ministério da igreja efetivamente persistida, mesmo se a instância contiver
alteração de igreja fora de `update_fields`.

POSTs de assinatura e GETs que reconciliam checkout ou expiram trial/carência
adquirem o mesmo lock e releem a assinatura após a espera. Webhooks comerciais
também bloqueiam Ministério antes de alterar a assinatura, preservando as
políticas existentes dos eventos. A contratação gratuita utiliza savepoint
para reverter falhas essenciais antes de apresentar o erro. Consultas regulares
não adquirem row locks. Transferências internas restringem seus locks a `self`,
sem bloquear implicitamente Ministério ou User por `select_related`.

Os testes de ordem observam a avaliação dos querysets e a fronteira transacional
no SQLite. Dois ensaios com conexões independentes (disputa pela última vaga e
contratação após inclusão concorrente) ficam ignorados nesse banco e exigem
validação PostgreSQL descartável autorizada. O lock durante a requisição não
reserva capacidade até uma futura confirmação externa do checkout.

As transferências operacionais (`secretaria/transferencia_views.py`) só admitem
igrejas do mesmo Ministério; não consomem uma segunda vaga. Cadastro público
de Pessoa nasce pendente, e a primeira Igreja do Ministério continua sendo
criada pelo signal de provisionamento antes da concessão comercial. Criação
posterior de Igreja revalida a capacidade dentro da transação da view efetiva
`adicionar_igreja`.

A escolha manual de plano, gratuita ou paga, verifica simultaneamente pessoas
e igrejas no backend antes da troca ou abertura do checkout. Não remove nem
inativa registros para caber em plano menor. Isso não homologa alterações
externas no Stripe, reconciliação/webhooks ou a política legada de downgrade
automático por fim de trial/carência. Esses caminhos e ferramentas técnicas de
provisionamento/Admin requerem avaliação própria antes de afirmar enforcement
universal; não foram convertidos silenciosamente em novas regras comerciais.

Configurações de alto impacto devem possuir controle de acesso mais restritivo.

### Assinaturas e recuperação — P3.8D (integração parcial)

Cancelamento confirmado só concede Pioneiro ativo e compatível com pessoas e
igrejas. Sem esse fallback, o estado cancelado é preservado sem erro 500 e a
gestão de assinatura continua sujeita à autorização existente. Expiração de
trial/carência não concede plano gratuito indisponível ou abaixo do consumo;
o administrador recebe orientação para regularização. Conversão válida para
Pioneiro remove a data de expiração. A ação de cancelamento da página encaminha
ao portal Stripe, preservando a decisão comercial e o período contratado.

Retorno de checkout exige assinatura de modalidade subscription, sessão
concluída e pagamento confirmado ou não exigido pelo provedor. Objeto expandido
de assinatura cancelada não pode reativar acesso por URL antiga. Notificações
de inadimplência usam o destinatário e os campos canônicos de Notificacao.

`EventoStripeProcessado` mantém recibo técnico por ID único do evento e tenant.
O processamento usa o lock ministerial da P3.7B; efeitos e recibo compartilham
a transação. Falha não deixa recibo de sucesso, permitindo retry. Repetição já
processada não incrementa tentativas, estende períodos ou reativa assinatura
depois de cancelamento. Histórico financeiro e métricas de funil continuam
separados desse recibo. As migrations 0044 e 0045 não foram aplicadas ao banco
local ou produtivo; a validação isolada não substitui o procedimento de publicação.

**Política de inadimplência aprovada — primeira release comercial:**

- A primeira falha inicia sete dias de carência. Falhas adicionais e reentregas
  não reiniciam nem encurtam o prazo; três falhas não cancelam a recorrência.
- Durante a carência, preserva-se o acesso contratual conforme permissões e
  limites. Após o prazo, a assinatura continua `pendente_pagamento`, com acesso
  operacional pago suspenso pelo backend, independentemente de abrir a gestão.
- Login, consulta de faturas, gestão e regularização autorizada permanecem
  disponíveis. Recorrência paga conhecida sem encerramento conciliado impede
  conversão automática para Pioneiro. Suspensão local não cancela cobranças.
- Pagamento conciliado restaura somente direitos comprovados e compatíveis,
  sem nova cobrança pela regularização. Históricos e registros antigos ambíguos
  não são reclassificados automaticamente. Trials, cortesias e liberações
  especiais legítimas mantêm suas regras próprias.
- Cancelamento voluntário deve ser configurado no Portal para o fim do período
  pago, sem prorrateio ou reembolso automático. Agendamento não encerra direitos
  vigentes; `cancelada` representa encerramento efetivo confirmado. A configuração
  do Portal em Test Mode foi validada pela evidência autenticada fornecida pelo
  proprietário; a configuração correspondente em Live Mode, os links jurídicos
  públicos e os ensaios recorrentes integrados permanecem pendentes. O backend
  exige `STRIPE_BILLING_PORTAL_CONFIGURATION_ID` explícito, sem fallback. Essa
  evidência não comprova configuração do ambiente produtivo nem autoriza alterá-lo.

**Decisão comercial aprovada:** pagamento incompatível fica preservado em
`AlteracaoAssinaturaPaga`, com estados separados de pagamento, vínculo de cobrança,
regularização e ativação. Checkout e fatura possuem identificadores únicos; o ID
da assinatura permite várias faturas legítimas. O histórico possui vínculo
opcional, mantendo registros antigos intactos. Confirmação e revalidação usam
transação e lock ministerial, recontando pessoas ativas e todas as igrejas.

O administrador autorizado pode revalidar sem checkout ou cobrança adicional.
A ativação exige plano ativo compatível, vínculo conciliado e período pago
comprovado ainda vigente. Período futuro aguarda seu início; período vencido
exige resolução comercial, sem ativação retroativa. A assinatura anterior mantém
somente seus direitos e período comprovados, sem extensão artificial. Pioneiro
continua gratuito e sem vencimento por tempo, distinto de trial e cortesia.

A continuidade de renovação paga é reconciliada localmente ao resolver direitos
operacionais, antes da decisão de acesso. O serviço seleciona, por Ministério,
pagamento confirmado ainda pendente de ativação, com período vigente e vínculos
compatíveis, e reutiliza `revalidar_alteracao_paga` sob o lock ministerial. Não
exige visita à gestão; sem acesso ao sistema, não há tarefa periódica nova, e a
próxima resolução de direitos faz a avaliação. Não há ativação antecipada,
consulta Stripe ou nova cobrança nesse caminho. Consultas genéricas de assinatura
continuam sem esse efeito de reconciliação; cancelamentos efetivos e limites
continuam protegidos.

**Estado da candidata:** implementação comercial e migrations 0044–0046 estão
no commit local do Grupo 1; auxiliares e regressões, no Grupo 2. C3 conserva o
aceite HTTP integrado parcialmente pendente. C4 conserva pendentes a vinculação
local da fixture, processamento legítimo do evento inicial e ensaios integrados
de renovação, falha/recuperação, cancelamento e idempotência. Há evidências offline
e de concorrência PostgreSQL descartável aprovadas, sem aprovação de produção.

**Contratação restaurada na P3.8D:** primeira assinatura sem recorrência
conflitante usa Checkout de assinatura, com cartão e o Price configurado.
Nova contratação após cancelamento só é admitida quando não restam direitos
pagos locais e o provedor confirma o cancelamento anterior. Não se reativa a
assinatura cancelada. Não é necessário existir Pioneiro para contratar.

`services_contratacao_stripe` grava uma intenção em `AlteracaoAssinaturaPaga`
antes de chamar Stripe. A migration 0046 acrescenta parâmetros imutáveis do
checkout e o instante da tentativa, sem mudar planos ou assinaturas existentes.
Cada operação possui chaves estáveis distintas para Customer e Checkout.
O serviço não deve ser envolvido em transação externa; o registro precisa estar
commitado antes do HTTP. As fases seguintes retomam o lock ministerial, verificam
Customer, assinaturas, faturas abertas e checkouts recorrentes abertos. As listas
são paginadas; resultado incompleto impede criação. Sessão conhecida é retomada,
e uma sessão própria encontrada após timeout é conciliada, sem nova criação.
Somente expiração confirmada permite que um POST posterior crie outra intenção.

#### HTTP sob locks — avaliação histórica P3.12

Na avaliação P3.12, o protocolo mantinha locks durante comunicação externa:

- `services_contratacao_stripe.iniciar_contratacao_paga`: criação/consulta de
  Customer e consulta de Checkout na retomada; listagem paginada de subscriptions,
  invoices abertas e checkouts; consulta da assinatura anterior e criação de
  Checkout. Essas chamadas estão dentro dos blocos atômicos posteriores à
  preparação durável e ao lock do Ministério/intenção.
- `views._gerenciar_assinatura`: consulta de Checkout no retorno de sucesso e
  listagem de invoices quando a execução ocorre na chamada recursiva sob lock
  (POST ou GET com reconciliação/expiração). A listagem em GET comum não usa esse
  lock. A recursão mantém o lock até renderizar a resposta.
- `views.stripe_webhook`: `Webhook.construct_event` verifica a assinatura
  localmente, antes da transação; não é HTTP. O processamento comercial utiliza
  o payload recebido, sem consulta remota. A abertura do portal de cobrança e a
  listagem da view legada não possuem bloco atômico próprio.

**Proposta técnica registrada na P3.12:**

1. Preparação curta: Ministério antes da intenção; revalidar estado comercial e
   capacidade; persistir parâmetros imutáveis, IDs, versão e posse da tentativa.
2. Comunicação sem transação: usar os mesmos parâmetros e chaves idempotentes;
   recuperar uma sessão conhecida antes de criar outra. Timeout mantém resultado
   incerto, sem permitir uma intenção concorrente ou nova chave de cobrança.
3. Finalização curta: readquirir Ministério/intenção, conferir versão, Customer,
   plano, ciclo e resultado Stripe, sem sobrescrever webhooks ou cancelamentos
   intervenientes. Revalidar capacidade na confirmação; preservar pagamentos
   incompatíveis e histórico. Resultado obsoleto exige conciliação.
4. Separar consultas de exibição da reconciliação mutante e renderizar depois de
   liberar os locks. Falha de listagem não desfaz confirmação financeira válida.

A implementação exige definir e testar exclusão persistente entre tentativas,
expiração/retomada da posse, janela de validade da idempotência e recuperação após
queda entre resposta Stripe e commit local. Deve-se avaliar a suficiência do
esquema atual antes de propor migration. Apenas remover `atomic()` ou mover
chamadas para fora do lock não garante esses invariantes. Trata-se de alteração
coordenada entre contratação, views e reconciliação; foi mantida pendente para
evitar regressão financeira. Nenhum contrato Stripe ou bloqueio comercial foi
alterado na P3.12.

A validação futura requer mocks que comprovem HTTP fora de transação, falhas em
cada fronteira, retry com chave estável, webhook concorrente/fora de ordem,
alteração de consumo e duas contratações simultâneas em PostgreSQL descartável.
Só depois cabe homologação Stripe de teste autorizada, sem presumir garantias
do SQLite ou de uma chave idempotente após sua janela de retenção.

#### P3.14A — comunicação Stripe fora dos locks

O fluxo atual separa preparação, comunicação e finalização. A preparação grava
a intenção e os parâmetros antes do HTTP. Cada gravação posterior adquire
Ministério antes da intenção, relê os estados e encerra a transação antes de
consultar ou criar Customer, Checkout, subscriptions ou invoices, inclusive
paginação. O serviço rejeita uma transação externa de aplicação.

As chaves de Customer e Checkout são persistidas em `requisicao_checkout`, com
o mesmo formato anterior; não há novo modelo, migration ou lease. Retentativas
da mesma intenção utilizam os mesmos parâmetros e chaves, inclusive quando duas
requisições chegam simultaneamente ao provedor. Não se presume entrega única.
Conflito temporário `idempotency_key_in_use` permite retry; divergência de
parâmetros exige conciliação. A janela conservadora de 23h permanece: resultado
antigo incerto não autoriza outra cobrança.

A finalização relê a intenção sob lock. Confirmação recebida por webhook prevalece
sobre resposta ou timeout tardio; uma exceção definitiva também não é apagada por
outra tentativa. IDs retornados são preservados para recuperação. Alteração de
consumo durante o HTTP não concede capacidade: o pagamento confirmado continua
registrado e sujeito à regularização existente, sem novo checkout.

Na gestão da assinatura, Checkout e invoices são consultados antes da transação
de reconciliação. A listagem de invoices é materializada fora do lock e descartada
se o Customer local mudar. Falha dessa consulta de exibição não desfaz pagamento
reconciliado. Webhooks continuam usando o payload recebido, sem HTTP remoto.

Permanecem os bloqueios de alterações de assinatura paga, ciclo, créditos e
recorrências ambíguas. Operações manuais no provedor não respeitam locks locais:
as inspeções remotas não constituem exclusão global contra esses agentes.
Concorrência real após esta mudança requer nova execução autorizada dos testes
PostgreSQL; idempotência e recuperação remotas exigem homologação Stripe de teste
separada. A P3.14A não autoriza operações externas nem publicação.

Falha de comunicação, rate limit ou indisponibilidade local de persistência
permite retry com os mesmos parâmetros e chave. Configuração inválida, vínculos
divergentes e resultados incertos antigos exigem conciliação. O prazo técnico
de retry automático é conservador (23h), pois chaves Stripe podem ser removidas
após 24h. Não trocar silenciosamente preço, ciclo, cupom ou Customer no retry.
Checkout usa validade de uma hora; esse prazo não é o período pago da assinatura.

O adaptador fixa `2025-06-30.basil`, versão do SDK instalado. Confirmação aceita
campos legados e Basil (`subscription.items` para períodos, `invoice.parent`
para vínculo e `line.pricing` para Price). Metadados vinculam o webhook à intenção
mesmo antes da gravação local do ID do Checkout. Renovação com nova fatura gera
outro pagamento; não reutiliza a intenção inicial já faturada. Capacidade é
recontada na confirmação. Nenhum direito é concedido na criação do Checkout.

**Cenários ainda bloqueados:** upgrade/downgrade de assinatura paga, troca de
ciclo ou substituição de direitos ainda válidos precisam de decisão sobre
proration, créditos, faturamento e momento de efetivação. A API permite reutilizar
assinatura e item existentes com `payment_behavior=pending_if_incomplete`, mas
isso não define a política comercial de `proration_behavior`. Nenhum novo
Checkout substitui uma recorrência vigente, inclusive `incomplete`, `past_due`,
`unpaid`, `paused` ou `trialing`. Cupons neste adaptador, Customer com saldo/crédito,
Price desconhecido e faturas compostas ou com proration exigem conciliação,
preservando pagamentos sem ativação automática.
Troca manual para gratuito também fica bloqueada quando há ID de recorrência
conhecido sem recibo de cancelamento confirmado. Gratuidade local não deve
ocultar cobrança ainda não conciliada no provedor. Cadastro e contratação
gratuitos sem esse conflito continuam disponíveis pelas regras existentes.

O backend não cancela nem pausa a recorrência remota pelo simples acúmulo de
falhas; não há estorno ou `pause_collection` automático nesse fluxo. A suspensão
dos módulos pagos após a carência é local e não interrompe cobranças do provedor,
que podem continuar sendo emitidas até o encerramento remoto efetivo.
Mudanças de recorrência precisam de política aprovada e homologação Stripe
isolada autorizada. Locks reais e disputa entre conexões exigem PostgreSQL
descartável autorizado. Operações manuais/externas no Stripe não participam do
lock local: a prevenção de duplicidade cobre o fluxo gerenciado e não é uma
restrição universal de unicidade na conta Stripe. As migrations não foram aplicadas ao banco local ou
produtivo. A P3.8 permanece parcialmente homologada.

Referências oficiais da integração:
[idempotência](https://docs.stripe.com/api/idempotent_requests),
[Checkout](https://docs.stripe.com/api/checkout/sessions/create),
[alterações pendentes](https://docs.stripe.com/billing/subscriptions/pending-updates),
[proration](https://docs.stripe.com/billing/subscriptions/prorations),
[períodos Basil](https://docs.stripe.com/changelog/basil/2025-03-31/deprecate-subscription-current-period-start-and-end),
[invoice.parent](https://docs.stripe.com/changelog/basil/2025-03-31/adds-new-parent-field-to-invoicing-objects).

---

### Inicialização explícita do Pioneiro — P3.9

O catálogo inicial aprovado está declarado em
`configuracao/services_pioneiro.py`. Ele serve para instalações novas; não é um
limite fixo substituto para os valores de planos configurados administrativamente.

| Atributo | Valor inicial aprovado |
|---|---|
| Identificador canônico | `codigo_plano='pioneiro'` |
| Nome exibido | Pioneiro (choice persistida `nome='pioneiro'`) |
| Preço mensal / anual | R$ 0,00 / R$ 0,00 |
| Pessoas ativas / igrejas | 100 / 1 |
| Secretaria, Agenda, Eventos, Escola Bíblica, Financeiro | Habilitados |
| Comunicação em massa | Desabilitada |
| Tickets / suporte prioritário | Habilitado / desabilitado |
| Ativo / visível / liberação pública / contratação pública | Sim / sim / sim / sim |
| Ordem de exibição/liberação | 1 |
| Expiração temporal própria | Nenhuma |

Os preços promocionais “de”, campos adicionais do modelo, são explicitamente
zerados conforme a fonte histórica 0017: não se anuncia desconto para um plano
gratuito. Descrição nasce vazia e IDs Stripe nascem nulos; esses campos neutros
não criam cobrança ou permissões. Nenhum default permissivo de módulo é herdado.
Campo comercial futuro sem valor explícito interrompe a inicialização.

**Procedimento para uma instalação local nova**, com schema já preparado pelo
procedimento autorizado e banco/ambiente previamente conferidos:

```powershell
.venv/Scripts/python.exe manage.py inicializar_pioneiro --settings=core.settings_local
```

O comando não aplica migrations e não chama Stripe. Não executá-lo como parte de
startup, signals, migrations ou cadastro público. Sua execução é uma operação
explícita de configuração; ambientes produtivos continuam exigindo autorização
operacional própria. Nenhum comando de escrita foi executado no SQLite local
durante esta implementação.

O serviço é transacional e usa somente o código como identidade. Se ausente,
cria exatamente o catálogo acima. Se já estiver conforme, preserva o mesmo ID
sem salvar. Se estiver inativo ou diferente, retorna erro com campos divergentes
e preserva todos os valores: cabe à administração revisar/corrigir explicitamente.
Não existe opção de forçar sobrescrita. Conflito de nome com outro código ou
código duplicado em estrutura legada interrompe a operação. A unicidade do banco
protege contra duplicidade; não são modificados outros planos, Ministérios ou
assinaturas. Migrações antigas de ajuste não são reaplicadas como inicializador.

No cadastro público, a concessão exige código Pioneiro, plano ativo, preços
mensal e anual zerados e capacidade compatível. A decisão bloqueia a linha do
plano dentro da transação existente. Limites e módulos de planos existentes
continuam configuráveis; a concessão não exige que coincidam com o catálogo de
instalação nova. Sem plano válido, o Ministério permanece pendente sem assinatura
gratuita, mantendo a Igreja identificada e os bloqueios de aprovação.

Cadastro elegível concede assinatura gratuita sem data de expiração, ativa o
Ministério pela regra existente e mantém os guards e a resolução de atuação.
Não exige cartão. Nenhum bloqueio de contratação/recorrência da P3.8D é alterado.
Não há migration nova para a P3.9. Os testes comparam o schema Plano nos estados
0044, 0045 e 0046 sem executar essas migrations; isso não substitui homologação
SQL nem concorrência real em PostgreSQL.

# 17. Validação e Integridade

Configurações devem ser validadas antes de persistir.

Exemplos:

- dia da semana válido;
- período EBD válido;
- horário coerente;
- recorrência consistente;
- relações pertencentes à mesma igreja;
- CNPJ e documentos no formato esperado;
- referências financeiras do tenant correto.

Validação deve existir no backend, não apenas no frontend.

---

# 18. Cache e Propagação

A documentação da EBD registra que a chave de cache do auto-sync passou a considerar a igreja ativa.

Isso demonstra um princípio geral:

```text
configuração por tenant
→ cache também deve ser por tenant
```

Alterações relevantes também podem exigir propagação para automações, sinais ou dados derivados.

A forma técnica de propagação pertence ao Backend.

---

# 19. Auditoria

Mudanças críticas de configuração devem ser rastreáveis quando aplicável.

Exemplos:

- alteração de parâmetros EBD;
- troca de CNPJ próprio/herdado;
- mudança de conta padrão;
- alteração de recorrência;
- alteração de parâmetros que afetam módulos inteiros.

A auditoria deve registrar contexto suficiente para explicar mudanças de comportamento.

---

# 20. Segurança e Privacidade

O domínio pode manipular dados institucionais e parâmetros sensíveis.

Deve seguir:

- GSF;
- menor privilégio;
- isolamento multi-tenant;
- proteção de dados;
- auditoria.

Segredos técnicos, credenciais e chaves privadas não devem ser tratados como configuração funcional comum.

Esses itens pertencem à gestão segura de segredos e infraestrutura.

---

# 21. Testes e Qualidade

Devem ser testados:

- override local;
- fallback ministerial;
- ausência de configuração;
- troca de fonte;
- isolamento por igreja;
- alteração de parâmetros;
- recorrência;
- conflitos com EBD;
- permissões;
- cache por tenant;
- propagação de mudanças.

Testes específicos permanecem no GQF e na documentação técnica correspondente.

---

# 22. Compatibilidade e Rollout

A evolução da EBD documenta uma estratégia segura de rollout:

- adicionar campos locais;
- realizar backfill;
- manter configuração ministerial;
- priorizar local quando preenchido;
- permitir migração gradual.

Esse padrão é preferível a uma quebra abrupta quando a plataforma muda de configuração global para local.

---

# 23. Limites do Domínio

Não pertencem automaticamente a Configurações:

- regras de negócio de Financeiro;
- autorização de Usuários;
- calendário interno da EBD;
- ciclo de vida de Eventos;
- segredos de infraestrutura;
- variáveis de ambiente;
- configurações de deploy;
- feature flags sem relação funcional clara.

O domínio deve evitar se tornar um repositório genérico de qualquer parâmetro do sistema.

---

# 24. Pontos a Validar

A auditoria não encontrou uma especificação funcional única e completa de Configurações.

Antes de ampliar este documento, devem ser validados no código atual:

1. todas as seções da tela de edição da igreja;
2. quais parâmetros ainda permanecem apenas ministeriais;
3. quais possuem override local;
4. política de Programações padrão atual;
5. conta padrão de eventos;
6. configurações de departamentos;
7. catálogos mantidos pelo app;
8. permissões por seção;
9. auditoria de alterações;
10. regras de exclusão ou desativação de configurações;
11. feature flags mantidas neste app, se houver;
12. quais caches dependem das configurações.

---

# 25. Documentos Relacionados

- `docs/apps/README.md`
- `docs/apps/03-Financeiro.md`
- `docs/apps/05-Departamentos.md`
- `docs/apps/06-EBD.md`
- `docs/apps/07-Eventos.md`
- `docs/apps/09-Usuarios.md`
- `docs/sistema/ESCOLA_DOMINICAL_CONFIG_LOCAL_IGREJA.md`
- `docs/sistema/ESCOLA_DOMINICAL_GOVERNANCA_PERIODO.md`
- `docs/usuario/README_IGREJA_USER.md`
- `docs/seguranca/05-Seguranca-Multi-Tenant.md`
- `docs/backend/README.md`

---

# 26. Princípios Finais

Configuração deve responder sempre:

```text
Quem define?
Para qual escopo?
Qual valor está vigente?
Existe fallback?
Quem pode alterar?
Quais módulos serão afetados?
```

Se essas respostas não estiverem claras, a configuração não está suficientemente governada.

---

# 27. Status

**Pasta:** `docs/apps/`

**Arquivo:** `10-Configuracoes.md`

**Documento:** `APP-10`

**Versão:** `1.0`

**Status:** **OFICIAL**

A lacuna documental foi confirmada em `docs/apps/`.

Este documento consolida as regras funcionais comprovadas de Configurações, preservando como pendentes os pontos que ainda exigem validação contra o código atual.
