# Jornadas do GereIgreja

**Especificação de produto · Experiência Premium 3 · 13 de dezembro de 2026**
**Status:** revisão 3 · regras de produto consolidadas · implementação em fases
**Destino sugerido no projeto:** `docs/produto/JORNADAS-DO-GEREIGREJA.md`
**Responsabilidade proposta:** Produto define as jornadas e seus critérios. Engenharia mantém a integração com as regras dos módulos. Suporte acompanha dificuldades recorrentes.

## 1. A decisão de produto

O GereIgreja deve levar cada pessoa do primeiro acesso à primeira tarefa útil, mostrar o que ela já concluiu e orientar a rotina seguinte. Uma jornada é uma sequência curta de ações verificáveis, associada a um papel de trabalho e ao escopo autorizado. O progresso operacional pertence ao papel na igreja ou no ministério e continua quando a equipe muda.

A experiência Premium 3 tem quatro características: próxima ação evidente, progresso confiável, continuidade entre sessões e reconhecimento discreto de avanços. Nesta especificação, **Premium 3 é o padrão de qualidade pretendido**. A disponibilidade por plano é uma decisão comercial separada.

**Primeira entrega:** Primeiros passos da Secretaria para Igreja Independente ativa. Começar por esse perfil concentra o trabalho no percurso mais simples, já observado no projeto. A procura relativa por esse perfil ainda precisa ser medida. Tesouraria, liderança, operação em Rede e metas do ano ficam planejadas abaixo, com critérios próprios.

**Promessa para a página do produto:** “Saiba por onde começar. Organize a secretaria da sua igreja com os próximos passos visíveis e acompanhe o que já foi concluído.”

## 2. O que a pesquisa e o GereIgreja indicam

| Referência | O que observamos | Aplicação proposta |
|---|---|---|
| Planning Center People | Fluxos de acompanhamento de visitantes, membresia e serviço, com passos da equipe e automações em alguns deles. | Associar cada etapa a uma ação verificável e preservar o histórico. |
| inChurch | A área de Visitantes integra cadastro e acompanhamento de pessoas. | Dar continuidade ao registro. A próxima ação pode ser conferir a ficha ou programar acompanhamento, conforme o acesso. |
| Shopify | Oferece checklist de configuração e usa um pedido de teste para verificar a operação antes da abertura. | Guiar até a primeira operação útil. Usar uma demo separada quando a pessoa quiser praticar. |
| Salesforce Trailhead | Usa projetos práticos, conquistas e níveis de aprendizagem. | Reconhecer a conclusão de trabalho real e sugerir rotinas mais avançadas. |

Na Secretaria, o percurso começa na recepção ou na organização da membresia. Tesouraria trabalha em ciclos de lançamentos, conferência e fechamento. Liderança define prioridades, delega e acompanha. Em uma igreja pequena, a mesma pessoa pode exercer essas funções. Em uma rede, equipes locais e ministeriais podem ter escopos diferentes. O catálogo abaixo contempla essas situações como hipóteses de produto. Cada igreja pode organizar sua rotina de forma diferente.

**Evidência do GereIgreja.** GitHub em `da866cf` foi a base consultada para rotas e regras documentadas. As varreduras de Independente, Sede e Rede no Drive complementam essa base. Os relatos posteriores do OpenCode e os prints da porta 8000 mostram mudanças locais com status próprio: seletor com uma única opção, CTA de primeira pessoa, sobreposição do assistente e cadastro por etapas. Em banco descartável, o CTA reduziu de quatro para três cliques da tela de boas-vindas até salvar um visitante, segundo a contagem do teste. Isso é uma evidência local, ainda sem teste de adoção com usuários novos. Os commits locais `5434c10` e `a560e66` e as alterações posteriores precisam ser reconciliados com o checkout efetivo antes de implementar.

## 3. Caminho completo do usuário

| Situação | Experiência proposta |
|---|---|
| Pessoa cria uma Independente | Cadastra conta e igreja. Após ativação e resolução da atuação, chega ao painel com a igreja em uso e a ação autorizada para começar. |
| Pessoa cria uma Sede | Pode começar com a igreja principal. Adicionar congregação surge como próxima ação para quem pode executá-la, conforme capacidade do plano. |
| Igreja em Rede | Rede é a estrutura de unidades, iniciada pela Sede. Mostrar a unidade efetiva antes de qualquer ação local. Somar progresso entre unidades exige regra própria. |
| Conta recebida e inativa | Exibir status e acesso ao acompanhamento. Os módulos continuam bloqueados. Ausência de plano, inelegibilidade e falha técnica precisam de diagnóstico operacional próprio. |
| Convite aceito, acesso pendente | Orientar a aguardar a atribuição de atuação. A etapa “Convite enviado” é diferente de “Pessoa com atuação autorizada”. |
| Pessoa com uma atuação válida | Proposta futura: reduzir a confirmação redundante usando o resolvedor existente, após validar sessão, igreja e destino. O piloto funciona com o seletor atual. |
| Pessoa com várias atuações válidas | Escolhe a atuação e, quando aplicável, a igreja. Depois escolhe qual jornada autorizada deseja seguir. Pode voltar ao seletor pelos controles existentes. |
| Pessoa volta em outra sessão | Vê o mesmo progresso para a mesma unidade, com a próxima tarefa ainda aplicável. Se trocar de igreja, vê o progresso daquela unidade. |

Após escolher a atuação, a tela mostra a jornada daquele papel no escopo efetivo. “Por onde quer começar?” pode oferecer tarefas disponíveis nessa atuação. Para trabalhar em outro papel, a pessoa usa a troca de atuação existente. A pergunta serve para personalizar a orientação. Cargo eclesiástico, responsabilidade pastoral formal, grupo de acesso, atuação de sessão e capacidade do plano são conceitos distintos. A pessoa que cadastrou o ministério pode administrar a configuração sem assumir automaticamente responsabilidade pastoral.

```mermaid
flowchart TD
    L["Cadastro ou login"] --> A{"Ministério ativo?"}
    A -->|Não| P["Consultar status"]
    A -->|Sim| C{"Atuação e igreja válidas?"}
    C -->|Escolha necessária| S["Selecionar atuação ou igreja"]
    S --> C
    C -->|Sem autorização| E["Orientação de acesso"]
    C -->|Sim| J["Ver próximos passos"]
    J --> F["Executar tarefa no módulo"]
    F --> V{"Resultado confirmado?"}
    V -->|Sim| M["Atualizar progresso"]
    V -->|Não| F
    M --> J
```

## 4. Telas e comportamento

| Tela | Conteúdo e ações | Critério visual |
|---|---|---|
| **Painel · Primeiros passos** | Igreja em uso, nome da jornada, progresso em número e porcentagem, uma ação principal e “Ver todas as etapas”. | Cartão no fluxo da página. Sem abertura automática de modal sobre formulários. |
| **Detalhe da jornada** | Etapas em ordem, estado, benefício de cada ação, contexto e motivo de bloqueio. Permite voltar ao painel e adiar a orientação. | Estado legível por texto e ícone. Cor é apoio. |
| **Tela da tarefa** | Formulário ou relatório existente, com título claro e igreja identificada. Link de retorno discreto. Ajuda disponível sob demanda. | O formulário tem uma única navegação por etapa, sem um segundo “Avançar” competindo com ele. |
| **Marco concluído** | Confirmação curta depois de salvar. Ex.: “Primeira pessoa cadastrada na Igreja Vida Nova”. Próximos passos: “Conferir ficha” ou “Voltar aos primeiros passos”. | Mensagem inline, sem confete obrigatório ou interrupção do trabalho. |
| **Minha rotina** | Após os primeiros passos, mostra tarefas operacionais por período e unidade. Permite consultar as etapas anteriores. | Os dados da rotina têm contexto, prazo e responsável quando aplicável. |
| **Metas do ano** | Catálogo de metas, criação e edição dentro do escopo permitido. Mostrar tipo, alvo, período, papel responsável e estado. | Identificar “Minha igreja” ou “Ministério” e manter dados sensíveis nas telas autorizadas. |

**Exemplo do cartão:**
**Primeiros passos da Secretaria**
**Igreja Vida Nova · 1 de 3 etapas concluídas (33%)**
Próximo passo: cadastre a primeira pessoa na igreja ativa.
**Cadastrar pessoa** · Ver todas as etapas

No celular, priorizar igreja, etapa e ação acima da dobra. Validar em 390 px e 700 px, com teclado, foco visível, contraste, rótulos de botões claros e sem rolagem lateral. Usar texto junto à barra de progresso. Em erro, manter entrada válida e mostrar como retomar. O botão de ajuda permanece acessível sem cobrir campos ou ações.

## 5. Catálogo de jornadas

### 5.0 Primeira meta — Organize a estrutura da sua igreja

O Administrador do Ministério responde **“Como sua igreja está organizada?”**. A meta pertence ao ministério. Quem conduz a tarefa pode ser identificado como **Responsável pela implantação**, sem criar papel técnico nem nova opção no seletor de atuação. A aprovação de sucessão pastoral segue reservada ao Pastor Presidente confirmado.

| Resposta | Caminho |
|---|---|
| Somos uma igreja independente | Confirmar a igreja única do ministério. Eventual expansão passa pelo fluxo explícito de mudança para rede. |
| Somos a igreja principal de um ministério | Confirmar a Sede. Perguntar se as congregações são acompanhadas pelas Regionais, diretamente pela Sede, das duas formas ou se ainda não existem. |
| Nossa igreja faz parte de um ministério | Orientar convite ou solicitação de vínculo à rede existente. A solicitação fica pendente até autorização. |

**Regras aplicadas pelo servidor.**

- A estrutura independente contém uma única igreja. A rede pode começar com apenas uma Sede e deve ter exatamente uma Sede principal ao concluir a configuração.
- Cada Regional responde diretamente à Sede do mesmo ministério.
- Cada Congregação responde a uma Regional do mesmo ministério por padrão. A opção ministerial **“Permitir congregações ligadas diretamente à Sede”** também permite usar a Sede como unidade superior. A mesma rede pode usar as duas formas.
- Para desligar a opção, primeiro redirecionar as congregações diretamente ligadas à Sede para Regionais válidas. Impedir vínculos entre ministérios e validar também edições e mudanças de tipo.

**Resumo e conclusão.** Mostrar tipo da estrutura, Sede quando aplicável e como são acompanhadas as congregações. Concluir a meta quando o administrador confirmar uma estrutura válida. Em seguida, oferecer a Jornada da Secretaria na unidade autorizada. Uma Sede única pode concluir a meta e começar a Secretaria sem cadastrar unidades futuras.

**Base existente.** Mostrar **“Revise a estrutura do seu ministério”** diante de inconsistências, como duas Sedes, rede sem Sede ou Congregação isolada. Solicitar confirmação da Sede principal e revisão das unidades pendentes. Preservar identificadores, histórico e vínculos até a correção autorizada. A revisão da estrutura orienta a entrada nas Jornadas e preserva o acesso operacional já autorizado aos módulos.

**Aceite.** Validar Independente, Sede única, rede com Regionais e estrutura mista. Rejeitar segunda Sede, Regional subordinada a Regional, Congregação diretamente na Sede com opção desligada e vínculos entre ministérios. Confirmar que casos legados recebem orientação sem correções automáticas e que a Secretaria abre na igreja exibida.

### 5.1 Piloto da Secretaria

| Etapa | Quem vê e onde | O que comprova a conclusão | Exceção e próximo passo |
|---|---|---|---|
| **1. Conferir a igreja em uso** | Usuário com atuação autorizada para a Secretaria de uma Independente ativa. | Confirmação explícita no cartão vinculada à igreja atual. Se a igreja mudou, a página recalcula o contexto. | Sem igreja ativa, orientar a selecionar uma unidade permitida. Sem permissão, não mostrar ação de cadastro. |
| **2. Cadastrar a primeira pessoa** | Mesmo escopo, com autorização efetiva de criação. | Cadastro persistido pelo fluxo da Secretaria e associado à igreja correta. Reentrada ou atualização de página não soma outra conclusão. | Se já houver pessoas, trocar a tarefa por “Localizar uma pessoa da igreja” com confirmação de abertura de uma ficha acessível. Não induzir a duplicar cadastros. |
| **3. Conferir a ficha** | Pessoa com acesso à ficha no mesmo contexto. | Abertura autorizada da ficha e confirmação explícita “Conferi a ficha”. | Se a pessoa criada já não estiver acessível, permitir selecionar outra ficha autorizada. A confirmação descreve uma revisão feita pelo usuário. |

Escolher um tipo válido no cadastro por etapas. Visitante, Congregado e Membro seguem as validações atuais. A lista dos tipos canônicos depende da preparação do ambiente e o piloto deve conferir sua disponibilidade. A Recepção possui fluxo próprio de visitantes. Ela será um ponto adicional de entrada quando as regras de conclusão por área estiverem definidas.

### 5.2 Evolução por função

| Jornada | Primeiros passos propostos | Minha rotina | Metas do ano sugeridas |
|---|---|---|---|
| **Administração** | Conferir dados da igreja. Revisar a equipe autorizada. Opcionalmente, enviar convite. | Acompanhar convites pendentes e revisar alterações de atuação. | Revisar os acessos da igreja no início do ano e em mudanças de responsáveis. |
| **Secretaria** | Conferir igreja, cadastrar ou localizar pessoa, conferir ficha. | Corrigir fichas incompletas, acompanhar visitantes encaminhados e preparar relatórios autorizados. | Revisar cadastros ativos em ciclos definidos pela igreja. Ex.: quatro revisões trimestrais. |
| **Tesouraria** | Confirmar igreja e caixa permitido. Selecionar ou preparar a conta. Registrar um lançamento real e conferir o relatório do período. | Conferir lançamentos, tratar pendências e fechar o período quando autorizado. | Concluir os fechamentos aplicáveis ao ano. Ex.: 8 de 12, quando a igreja adota fechamento mensal. |
| **Pastor ou liderança** | Identificar a unidade e a equipe no escopo. Escolher uma prioridade. Registrar uma ação de acompanhamento permitida. | Acompanhar prioridades, visitas ou reuniões, delegar e revisar pendências da equipe. | Definir prioridades trimestrais e registrar revisões, com responsáveis e prazos. |

As etapas posteriores exigem validação com os responsáveis dos módulos. Em Tesouraria, preparar uma conta e fazer um lançamento dependem de permissões diferentes. Nunca pedir a criação de um lançamento fictício no caixa real para atingir 100%. Liderança vê apenas o acompanhamento compatível com sua atuação. A jornada não exibe detalhes de doações, aconselhamento ou membros para quem não tem acesso nos módulos de origem.

## 6. Contrato de progresso

- **Dono do progresso:** papel operacional + ministério + igreja, quando local, + jornada e versão. Para metas periódicas, incluir o período ou a instância. O identificador do usuário serve para registrar autoria e preferências de interface. Trocar a pessoa responsável, o navegador ou a sessão não reinicia a jornada.
- **Exemplo:** Ana e João atuam na Secretaria da Igreja Vida Nova. Quando Ana conclui uma etapa autorizada, João vê o avanço da Secretaria ao entrar nessa mesma igreja. Se Ana mudar para Tesouraria, verá o progresso da Tesouraria. Outra congregação mantém seu próprio progresso. Uma meta ministerial é uma instância distinta. Somar unidades depende da regra explícita da métrica e do escopo autorizado.
- **Confirmações de contexto:** entrar em uma atuação ou verificar a igreja é condição da sessão. A etapa de implantação pode registrar a primeira conferência autorizada do papel, mas todo sucessor continua vendo em qual unidade está trabalhando.
- **Estados:** a fazer, em andamento, concluída, bloqueada, opcional e não aplicável. Um item bloqueado que continua aplicável aparece com o motivo. Itens opcionais e não aplicáveis ficam fora do cálculo.
- **Cálculo:** etapas essenciais concluídas ÷ etapas essenciais aplicáveis. Mostrar contagem e percentual. Ex.: 2 de 3, 67%. Sem etapa aplicável, mostrar “Sem etapas disponíveis neste contexto”. Mudanças de plano ou vínculo podem alterar disponibilidade e devem ser explicadas.
- **Validação:** abrir página comprova navegação. Uma tarefa de criação exige gravação confirmada. Revisões podem usar confirmação explícita e devem identificá-la. Campos preenchidos automaticamente são identificados como tais.
- **Histórico:** uma ação repetida não gera pontos nem duplicatas. Se um registro utilizado for excluído ou ficar inacessível, o marco histórico fica preservado quando permitido e a tela volta a orientar o próximo passo. Não exibir informação de objeto que perdeu autorização.
- **Evolução:** concluir os Primeiros passos do papel revela Minha rotina naquele escopo. Quem assumir o papel recebe uma apresentação breve e encontra o progresso já concluído. Nenhuma ação operacional autorizada depende de concluir a jornada. Metas recorrentes têm período próprio. Uma versão nova da jornada preserva o histórico e explicita novas tarefas.
- **Reconhecimento:** celebrar primeira tarefa, jornada concluída e marcos relevantes. Evitar competição entre igrejas, ranking de pessoas, punição por ausência ou recompensa por volume de cadastros.

## 6.1 Catálogo e criação de metas

O catálogo oferece modelos predefinidos para **Igreja**, **Região** e **Ministério**. O modelo define finalidade, métrica, unidade, fonte, frequência e escopos permitidos. O responsável escolhe um modelo, o alvo, o período e o papel que acompanha. A tela mostra uma prévia do cálculo antes de salvar. Metas especiais podem usar um modelo de marcos manuais com comprovação e responsável definidos, sem aceitar fórmulas ou consultas arbitrárias.

| Exemplo de modelo | Escopo e alvo configurável | Como medir |
|---|---|---|
| Revisar fichas ativas | Igreja · 80 de 100 fichas elegíveis no trimestre | Contar fichas distintas com revisão registrada no período. Definir a população de referência na criação. |
| Fechar a tesouraria no mês | Igreja ou caixa autorizado · 12 fechamentos em um ano | Contar períodos distintos com fechamento concluído. Reabertura atualiza o estado do período. |
| Revisar acessos da equipe | Ministério · 4 revisões anuais | Contar revisões trimestrais distintas com responsável e confirmação. |
| Acompanhar prioridades por unidade | Ministério · 3 de 4 unidades com revisão trimestral | Contar unidades elegíveis distintas com revisão registrada. Mostrar a unidade e o período usados no cálculo. |
| Acompanhar retornos de visitantes | Igreja · 10 retornos no mês | Contar acompanhamentos distintos conforme definição do modelo e rotas disponíveis. Exibir apenas o indicador a quem tem direito. |

**Permissões propostas.** Pastor Local formalmente autorizado pode criar metas da sua igreja. Pastor Regional pode escolher um modelo, definir alvo e prazo e publicar metas dentro da região atribuída, conforme sua permissão de publicação. Pastor Presidente, Secretaria Ministerial e Financeiro Ministerial podem criar metas ministeriais nas áreas autorizadas. Departamentos podem criar metas dentro do próprio escopo. A aprovação de metas que alcançam várias unidades segue a governança da organização. Atribuir uma meta a alguém mantém as permissões do módulo de origem.

**Exemplo regional.** “Concluir revisão cadastral em 4 das 5 igrejas participantes da Região Leste no trimestre.” Com duas igrejas concluídas, o painel exibe **2 de 4 (50%)**, com a lista de unidades elegíveis fixada para o ciclo. O pastor regional vê o indicador e os dados que suas permissões permitem. A meta pertence à região e segue disponível para o sucessor autorizado.

**Ciclo da meta:** rascunho → ativa → concluída ou encerrada. Registrar criador, escopo, papel responsável, prazo e alterações de alvo. Mostrar contagem e percentual com unidade, por exemplo **6 de 12 fechamentos (50%)**. Alterar alvo ou período de uma meta em andamento deve ficar no histórico. Quando a fonte estiver indisponível, exibir “Sem dados para calcular” e o motivo possível. Em metas qualitativas, a conclusão depende de um marco confirmado e identificado como manual.

## 6.2 Várias permissões, uma atuação em uso

- No cabeçalho das Jornadas, mostrar **Atuação: Secretaria · Igreja Vida Nova**. O cartão e as ações leem o contexto efetivo do servidor.
- Quem também é Tesoureiro consulta essa trilha após trocar de atuação. Um indicador geral pode listar as trilhas autorizadas, com a igreja e o papel de cada uma. Para executar uma ação fora do contexto atual, oferecer **Trocar atuação** pelo fluxo existente. Evitar combinar privilégios de grupos acumulados.
- Metas da igreja podem aparecer para papéis diferentes quando a política de visibilidade permitir. Ações de edição, aprovação ou execução são checadas separadamente. Metas ministeriais aparecem apenas em atuação que comporte esse escopo.
- Em uma igreja pequena, a mesma pessoa pode avançar nas duas trilhas, uma atuação por vez. Progresso compartilhado segue disponível ao sucessor do papel. A perda de vínculo encerra a visualização daquele escopo para o usuário.

## 6.3 Quem cria a conta e como a equipe entra

A pessoa que inicia o cadastro informa sua função no escopo que está configurando. A declaração é obrigatória para concluir a identificação inicial e pode ser “Estou ajudando na implantação”. Registrar separadamente função declarada, responsabilidade pela implantação e vínculos autorizados. A declaração pode iniciar uma confirmação institucional. A concessão de acesso segue a política vigente e a validação do vínculo correspondente.

| Escopo | Pergunta na tela | Exemplo |
|---|---|---|
| Ministério ou rede | “Qual é sua função no ministério?” | Pastor Presidente, Secretário Ministerial ou Responsável pela implantação. |
| Igreja sede | “Qual é sua função nesta igreja sede?” | Pastor responsável pela sede, secretário local ou responsável pela implantação. Quando o criador declarou ser Pastor Presidente, pedir apenas a confirmação do vínculo com a sede. |
| Igreja independente | “Qual é sua função nesta igreja?” | Pastor responsável pela igreja, secretário, tesoureiro ou responsável pela implantação. |
| Congregação vinculada à rede | “Qual é sua função nesta congregação?” | Pastor local, secretário local ou responsável pela implantação daquela unidade. Confirmar o vínculo pelo fluxo da rede. |

**Pastor Presidente** é o título exibido após confirmação da função institucional. **Administrador do Ministério** (`ADMIN_MINISTERIO`) é o papel técnico existente. **Administrador Principal** (`Ministerio.administrador_principal`) é o vínculo administrativo específico da conta. Uma pessoa pode acumular funções. A concessão do papel técnico e a criação da conta mantêm a confirmação da presidência como etapa própria. A responsabilidade pastoral direta pela sede também é registrada separadamente. Essa distinção foi conferida no [cadastro](https://github.com/cursorenda/gereigreja/blob/da866cf/contas/views.py#L385) e nas [regras de autorização](https://github.com/cursorenda/gereigreja/blob/da866cf/docs/seguranca/04-Autorizacao-e-Controle-de-Acesso.md#L1773). Após a declaração de presidência, perguntar “Você também é o pastor responsável pela sede [nome]?” Se sim, registrar a indicação da mesma pessoa para a sede. Se outra pessoa exerce a função, permitir indicá-la e convidá-la. Se estiver em definição, mostrar a pendência. A confirmação do vínculo local segue a governança aplicável.

No cadastro atual, Sede é a porta de entrada para formar uma rede. Quando a pessoa configurar a rede e sua sede na mesma jornada, pedir a função no ministério e confirmar a responsabilidade pela sede com os nomes dos respectivos escopos. Congregação é uma unidade vinculada à rede. Na independente, usar “nesta igreja”.

**Equipe inicial.** Na independente, confirmar quem responde pastoralmente e perguntar se há responsáveis distintos por Secretaria e Tesouraria. Permitir acúmulo declarado de funções, indicação posterior e “Esta função não existe na nossa igreja” para funções opcionais. Na sede/rede, exigir definição do responsável pela conta, da liderança pastoral e da distribuição da Secretaria e do Financeiro Ministeriais para concluir a etapa de governança. Permitir iniciar a configuração com itens pendentes. Pedir nome e e-mail de quem será convidado e mostrar separadamente indicação, aceite e acesso liberado.

**Estado implementado (Igreja Independente, 1ª entrega).** Na Jornada de estrutura confirmada, o Admin do Ministério registra declaração informativa (função declarada e se conduz a implantação). O registro é compartilhado por ministério e guarda autoria/data da última atualização; substituição por outro administrador (ou registro sem autor identificado) exige confirmação explícita vinculada à versão exibida. A gravação compara a versão exibida (`jornada_implantacao_atualizada_em`) e grava atomicamente, preservando o registro atual em caso de conflito. A declaração não comprova autoridade pastoral, não cria grupo, não concede permissão e não altera o seletor de atuação. Convites seguem o fluxo existente (aceite vincula; acesso só após atribuição autorizada).

**Autoridade.** O Responsável pela implantação pode indicar pessoas e enviar convites de indicação dentro do escopo permitido. O responsável principal pela conta e as pessoas com delegação expressa gerem acessos técnicos conforme sua autorização. Pastor Local pode delegar acessos operacionais da própria unidade quando autorizado. A escolha de um título no cadastro registra a declaração e deixa a confirmação pendente quando exigida. A pessoa convidada usa sua conta existente ou cria a própria. Sem atuação liberada, acompanha o status.

## 6.4 Sucessão de Pastor Local em rede

1. O Pastor Local em exercício propõe a troca para a própria unidade e envia o convite ao sucessor, indicando a data pretendida.
2. O sucessor aceita o convite. A tela informa que a posse no sistema depende de aprovação do Pastor Presidente confirmado do mesmo ministério.
3. O Pastor Presidente aprova ou recusa a proposta. Se o pastor atual estiver indisponível, o presidente pode iniciar a proposta e convidar o sucessor, com justificativa registrada.
4. Com aceite e aprovação válidos, na data efetiva, o sistema encerra o vínculo pastoral anterior e ativa o novo vínculo em uma única transação. Preserva os demais papéis autorizados de ambos, as metas, a equipe e o histórico da unidade.

Até a efetivação, o sucessor vê o status do convite e o pastor atual conserva seu vínculo vigente. Recusa, expiração ou cancelamento encerram o pedido. Revalidar escopo, vínculo vigente e autoridade na aprovação e na efetivação. Registrar proponente, convidado, aprovador, decisões e datas. Impedir duas trocas efetivas concorrentes para a mesma unidade.

**Igreja independente.** Aplicar o procedimento institucional da própria igreja para confirmar a sucessão, com autoridade definida na etapa de governança. Quando houver mudança do responsável principal pela conta, a transferência técnica segue procedimento próprio, com confirmação do sucessor e registro de auditoria.

**Critérios de aceite da governança.** Validar convite aceito ainda pendente, presidente de outro ministério sem poder de aprovação, recusa, vigência futura, troca que preserva outros papéis, responsável regional impedido de publicar fora de sua região e continuidade de metas após troca de responsável.

## 7. Arquitetura proposta

**Reuso.** Django, templates e Design System atuais. O assistente antigo pode continuar como entrada de ajuda durante o piloto. A proposta centraliza a orientação em um cartão de painel e acompanha a tarefa nas páginas existentes. Usar nomes de rota com reverse e reavaliar as guards do fluxo de destino.

| Âncora verificada no código versionado | Uso proposto |
|---|---|
| `contas:contexto_atuacao`, `contas:aguardando_aprovacao`, `contas:aguardando_acesso` | Resolver atuação e comunicar bloqueios antes de apresentar a jornada. |
| `secretaria:cadastrar_membro_premium`, `secretaria:lista_pessoas`, `secretaria:editar_membro` | Atalhos da primeira tarefa e da ficha. |
| `secretaria:lista_visitantes`, `secretaria:cadastrar_visitante` | Recepção e continuidade do acompanhamento, em fase posterior. |
| `contas:enviar_convite` | Envio por perfil autorizado. Atribuição de atuação e aceite continuam seguindo as regras próprias. |
| Rotas `lista_contas_bancarias`, `cadastrar_receita`, `lista_fechamentos_caixa` em `financeiro/urls.py` | Pontos de entrada candidatos para a Tesouraria, sujeitos a permissões por igreja e caixa. |
| `configuracao/context_onboarding.py` e `static/js/assistente.js` | Fontes para identificar o comportamento existente e impedir a sobreposição durante o cadastro. |

**Persistência.** Começar com catálogo versionado de etapas no código. Persistir no servidor somente o progresso que não pode ser reconstruído de forma confiável, como confirmações explícitas e conclusão histórica. A implementação decidirá se uma tabela pequena é necessária. Se for, documentar unicidade por escopo e etapa, carimbo de data, versão, tipo de evidência e identificador interno mínimo. Não replicar nomes de pessoas, valores financeiros ou notas pastorais.

**Integridade.** A confirmação de uma ação operacional vem depois do sucesso da transação. Repetições e duas abas convergem para um único marco. Erro na atualização de progresso não pode gerar um segundo cadastro de pessoa nem mascarar o sucesso da operação principal. Recalcular, quando possível, com consultas limitadas ao escopo. A persistência do navegador pode lembrar se o cartão foi recolhido. O servidor continua responsável por conclusão e autorização.

**Controle de acesso.** Aplicar policy canônica, plano efetivo, atuação, igreja e objeto conforme a rota. O cartão e o destino devem concordar. Revalidar ao clicar ou confirmar. Testar Secretário Local, Admin Ministério com escopo válido, perfil sem acesso, conta inativa e troca de igreja. Uma conveniência de interface jamais modifica vínculo ou privilégio.

## 8. Estratégia comercial e adoção

**Onboarding básico em todos os planos que tenham o módulo aplicável**, como proposta comercial. A primeira vitória ajuda o Pioneiro a colocar sua Secretaria em uso. Depois de comprovar valor, avaliar como diferenciais pagos as metas compartilhadas, a visão por rede e os indicadores avançados. Qualquer decisão de plano deve passar pela política comercial vigente. A disponibilidade do Financeiro para cada conta depende do plano efetivo e das permissões, e deve ser consultada no produto.

**Demonstração:** mostrar uma igreja sintética em que a pessoa percorre o cartão, salva uma ficha e vê o progresso mudar. Separar ações de demonstração da operação real.
**Mensagem de lançamento:** “Primeiros passos da Secretaria: encontre a próxima tarefa e acompanhe o que já foi concluído.” Publicar quando o fluxo estiver disponível e validado.
**Suporte:** usar os nomes reais das etapas nos materiais. Investigar os passos com mais pedidos de ajuda e revisar a orientação antes de ampliar notificações.

| Métrica | Como medir |
|---|---|
| Primeira tarefa útil | Proporção de novos usuários elegíveis que salvam ou localizam e conferem uma ficha no escopo esperado. Reportar criação e localização separadamente. |
| Tempo e abandono | Tempo mediano entre primeiro acesso operacional e conclusão. Identificar a última etapa atingida e separar pendência de ativação, acesso e desistência. |
| Clareza | Em sessões observadas, registrar conclusão sem instrução, primeiro ponto de hesitação e necessidade de pedir ajuda. |
| Qualidade da operação | Acompanhar duplicatas evitáveis, divergências de contexto e taxa de etapas que foram sinalizadas sem a evidência esperada. |

Na medição, coletar eventos de etapa e contexto mínimo, sem conteúdo das fichas, valores de lançamento ou dados pastorais. Comparar com a linha de base antes de definir metas numéricas de adoção. No piloto, usar contas sintéticas e um roteiro curto com pessoas novas, incluindo quem acumula funções.

## 9. Plano de entrega e aceite

| Fase | Entrega | Condição de saída |
|---|---|---|
| **0 · Preparação** | Revisar checkout local, regras de onboarding, plano e tipos canônicos. Medir o percurso atual. | Escopo autorizado e comportamento de base documentados. |
| **1 · Estrutura e piloto da Secretaria** | Validação da estrutura, primeira meta de governança e cartão da Secretaria com três etapas e evidência de progresso. | Usuário autorizado completa no celular sem orientação externa no teste observado. Assistente não cobre o formulário. |
| **2 · Adoção** | Testar igrejas novas e existentes, recalibrar textos e fluxo. | Progresso consistente depois de sair e entrar. Nenhum incentivo para duplicar ficha. |
| **3 · Outras funções e Rede** | Catálogo validado de Administração, Tesouraria e liderança. Suporte à troca de unidade e passagem de responsabilidade entre pessoas. | Cada trilha passa com permissões reais e sem vazamento de progresso entre igrejas. |
| **4 · Metas do ano** | Catálogo de metas locais, regionais e ministeriais, alvo configurável, responsáveis e revisão anual. | Ciclos anteriores preservados, visibilidade correta e indicadores validados com a equipe. |

**Matriz mínima do piloto.** Independente vazia e com pessoas, conta inativa, convite sem atuação, usuário autorizado e restrito, contexto ausente e unidade trocada, módulo indisponível, salvamento inválido e válido, resposta repetida, duas abas, novo login, teclado e celular. Validar Rede como regressão de isolamento mesmo que o piloto seja exibido só na Independente. Fazer a primeira rodada em ambiente isolado com os tipos padrão preparados. Após aprovação, publicar em piloto controlado com forma de ocultar a experiência orientada preservando o trabalho salvo nos módulos.

**Decisões para implementação.** Definir quem confirma a presidência em cada organização e como verificar essa autoridade antes de liberar aprovações pastorais. Onde renderizar o cartão por perfil. Qual confirmação comprova a revisão da ficha. Limites do acompanhamento compartilhado. Política de disponibilidade por plano. Permissões de publicação multiescopo e delegação de acessos técnicos. Autoridade de sucessão da igreja independente e procedimento de transferência da administração da conta. Fonte e retenção das métricas. Reavaliação administrativa de contas pendentes. Conversão Independente em Sede e regras de expansão. A primeira entrega independe dessas duas últimas capacidades.

## 10. Referências

- [Guia Oficial da Documentação do GereIgreja](https://github.com/cursorenda/gereigreja/blob/da866cf/docs/00-Guia-de-Documentacao.md)
- [Secretaria](https://github.com/cursorenda/gereigreja/blob/da866cf/docs/apps/02-Secretaria.md) · [Usuários e contextos](https://github.com/cursorenda/gereigreja/blob/da866cf/docs/apps/09-Usuarios.md) · [Autorização](https://github.com/cursorenda/gereigreja/blob/da866cf/docs/seguranca/04-Autorizacao-e-Controle-de-Acesso.md)
- [Política comercial e roadmap](https://github.com/cursorenda/gereigreja/blob/da866cf/docs/produto/POLITICA_COMERCIAL_PLANOS_E_ROADMAP.md) · [Primeiro acesso e delegação pastoral](https://github.com/cursorenda/gereigreja/blob/da866cf/docs/produto/ANALISE_ONBOARDING_DELEGACAO_PASTORAL.md)
- [Especificação da Independente](https://docs.google.com/document/d/1yjH4i-xwUwxOztBfZNq9jGwD887uJzOm/edit) · [Varredura da Sede](https://docs.google.com/document/d/1Kj00ntb77Aph5plcEGezS2RPOgooE_i-/edit) · [Varredura da Rede](https://docs.google.com/document/d/1XD0WZnCEcfdidQjiIlqCncd_e5UtrMEw/edit) · [Assistente existente](https://docs.google.com/document/d/1BuVnlZ5Nh7ub6LIYLosH0YtT6DxddXit/edit)
- [Rotas da Secretaria](https://github.com/cursorenda/gereigreja/blob/da866cf/secretaria/urls.py) · [Rotas de Contas](https://github.com/cursorenda/gereigreja/blob/da866cf/contas/urls.py) · [Rotas do Financeiro](https://github.com/cursorenda/gereigreja/blob/da866cf/financeiro/urls.py)
- [Planning Center People — Workflows](https://help.planningcenter.com/en/139203-workflow-overview.html) · [inChurch — Área de Visitantes](https://portal.inchurch.com.br/pt-br/%C3%A1rea-de-visitantes)
- [Shopify — Checklist geral](https://help.shopify.com/pt-BR/manual/intro-to-shopify/initial-setup/new-to-shopify-checklists/general-checklist) · [Salesforce Trailhead — Aprendizagem e níveis](https://trailhead.salesforce.com/content/learn/modules/trailhead-road-to-ranger/learn-about-trailblazer-ranks)
