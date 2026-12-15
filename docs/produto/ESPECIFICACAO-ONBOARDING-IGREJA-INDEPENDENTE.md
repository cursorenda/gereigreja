# Especificação — Onboarding de Igreja Independente

Pasta: `docs/produto/`
Arquivo: `ESPECIFICACAO-ONBOARDING-IGREJA-INDEPENDENTE.md`
Status: Especificação (documentação; **sem implementação** nesta etapa)
Data: 2026-12-11
Base de produto: v1.16.1 publicada (`da866cf`), com alterações locais editoriais preservadas

## 1. Objetivo

Documentar a experiência de cadastro e primeiro acesso de uma **Igreja Independente** no GereIgreja, consolidando a varredura realizada em produção, propondo a jornada desejada e definindo critérios de aceite para a implementação futura.

Esta especificação **não autoriza** alteração de código, migrations, permissões, dados de produção, push ou deploy.

## 2. Autoridade e referências

Ordem seguida (conforme `AGENTS.md` / GDF-00): guia de documentação → índice → README da família → documento canônico do domínio → histórico/evidências.

| Documento | Uso nesta especificação |
|---|---|
| `AGENTS.md` | Regras operacionais (local por padrão, sem `.env`/credenciais, sem produção remota, parar em ambiguidade). |
| `docs/00-Guia-de-Documentacao.md` | Regra de documentação (evoluir antes de criar; lacuna demonstrável). |
| `docs/produto/README.md` | Família de iniciativas de produto/especificações em evolução. |
| `docs/produto/ANALISE_ONBOARDING_DELEGACAO_PASTORAL.md` | Análise relacionada (cadastro, convite, delegação pastoral, admin principal). Escopo diferente: delegação/pastoral; esta spec foca a jornada da Igreja Independente. |
| `docs/sistema/ASSISTENTE_ONBOARDING.md` | Estado documentado do assistente de onboarding (etapas, dados, localStorage). |
| `docs/sistema/ONBOARDING_PERMISSOES.md` | Regras de permissão/onboarding técnico (grupos, `PAGE_ACCESS_RULES`, `@page_access_required`). |
| `docs/apps/09-Usuarios.md` | Comportamento canônico de usuários (referência de domínio). |
| `docs/seguranca/04-Autorizacao-e-Controle-de-Acesso.md` | Fronteira de autorização/controle de acesso. |
| `docs/adr/03-Responsabilidade-Pastoral-Direta.md` | Responsabilidade pastoral ≠ permissão operacional (relevante para linguagem “responsável/pastor”). |
| `CHANGELOG.md` | Histórico: v1.16.1 registrou “Seleção de função no autocadastro” e “Seleção de papel/igreja no convite” como **não incluídos**. |

## 3. Referência do relatório (varredura)

**Relatório-fonte (copiado/referenciado):** varredura conversacional entregue em **2026-12-11** nesta sessão de auditoria guiada, executada no navegador real contra produção, com cadastro real de teste:

- Conta: `igreja.independente.20261211.01@gmail.com` (Marcos Teste Independente)
- Ministério/organização informada: “Igreja Batista Independente Vida Nova”
- Igreja: “Igreja Batista Independente Vida Nova”, tipo **Independente**, Teófilo Otoni/MG
- Resultado: plano Pioneiro ativado, login automático, seleção de atuação única, chegada ao Centro Ministerial
- Evidências observadas: wizard 3 etapas, erro de senha (validador Django), preservação de campos no re-render, mensagens conflitantes pós-cadastro, redirecionamento para seletor de atuação (não para edição da igreja), telas de configuração da igreja, cadastro premium de pessoa, lista/busca de pessoas, menu.

Os 46 achados abaixo consolidam esse relatório. Os “pontos positivos” são preservados na seção 5.

## 4. Escopo e fronteiras

### Em escopo (esta especificação)
- Jornada de **nova conta + nova organização** para perfil **Igreja Independente**.
- Linguagem, fluxo, estados vazios, onboarding e navegação quando há **uma única unidade** independente.
- Comportamento de erro/recuperação no cadastro e pós-cadastro.
- Critérios de aceite para celular e desktop.

### Fora de escopo (não implementar aqui)
- Alterar código, migrations, banco, produção, push ou deploy.
- Mudanças em planos, preços, elegibilidade comercial, Stripe, ou regras de assinatura (apenas documentar fronteira).
- Redesenho de RBAC/permissões, concessão automática de acesso, ou bypass de aprovação.
- Transferência de administrador principal (já tratada como análise separada).
- Fluxo de convite com papel pré-definido (pendência já registrada no CHANGELOG).
- Varredura de **Sede** e **Rede** (registradas como próximas, nesta ordem).

## 5. Pontos positivos (preservar)

| Ref. | Ponto positivo observado |
|---|---|
| P+1 | Wizard em 3 etapas com indicador de progresso e status “Etapa X de 3”. |
| P+2 | Tipo **Independente** disponível no cadastro (etapa 3). |
| P+3 | Texto da etapa 3 menciona “sede ou igreja independente no Brasil”. |
| P+4 | Aceite LGPD com links para Termos e Política de Privacidade. |
| P+5 | Criação atômica (usuário + ministério + igreja + perfil + consentimento) e ativação Pioneiro automática quando elegível. |
| P+6 | E-mail declarado como login (“será seu login”). |
| P+7 | Valores do formulário preservados no re-render após erro de validação (servidor). |
| P+8 | CTA “Cadastrar Primeiro Membro” após cadastro. |
| P+9 | Busca global do dashboard leva à lista de pessoas com `search`. |
| P+10 | Redirecionamento de `/contas/registrar/` para usuário autenticado (evita recadastro). |

## 6. Achados consolidados (46) — agrupados

Legenda: **Prioridade** P1 alta / P2 média / P3 baixa. **Confirmação** = “Código” (confirmar no código antes de implementar), “Teste” (confirmar por teste/manual), “Código+Teste” (ambos).

### A. Entrada e proposta de valor (cadastro)

| Grupo | Refs | Comportamento observado | Decisão proposta | Prioridade | Validação | Confirmação |
|---|---|---|---|---|---|---|
| A1. Proposta de valor | 1, 2 | Topo genérico (“Um novo começo…”); sem “grátis/Pioneiro”, tempo estimado ou resultado; sem prova/confiança (LGPD/sem cartão/suporte). | Exibir proposta clara: “Cadastre sua igreja em poucos minutos”, o que será criado, plano Pioneiro/grátis quando aplicável, e sinais de confiança (LGPD, sem cartão, pode cancelar). | P3 | Revisão mobile/desktop; clique até concluir cadastro. | Teste (copy) + Código (template) |
| A2. SEO/meta | 3 | Meta description genérica “Sistema de secretaria da Igreja”. | Ajustar meta/título para intenção de cadastro (“Criar conta / Cadastrar igreja”). | P3 | Inspecionar HTML da página. | Código+Teste |
| A3. Dependência de JS | 4 | Wizard depende de JS; comportamento sem JS não foi validado. | Garantir degradação aceitável (formulário submetível) ou documentar requisito de JS. | P2 | Teste com JS desabilitado. | Código+Teste |

### B. Etapa 1 — Conta

| Grupo | Refs | Comportamento observado | Decisão proposta | Prioridade | Validação | Confirmação |
|---|---|---|---|---|---|---|
| B1. Obrigatoriedade e campos | 5, 9, 10 | “Todos os campos são obrigatórios” sem `*` por campo; nome/sobrenome separados; sem telefone/WhatsApp. | Manter indicação clara de obrigatório; avaliar nome único; considerar WhatsApp opcional (comercial/recuperação) sem bloquear cadastro. | P2 (marcador) / P3 (telefone) | Revisão visual + envio válido. | Código+Teste |
| B2. Senha | 6, 7 | Sem mostrar/ocultar; sem medidor; regra real aparece só após submit (“muito parecida com último nome”). | Adicionar mostrar/ocultar e checklist/medidor; validar força no cliente antes de avançar/enviar, mantendo validação Django no servidor. | P2 | Erro de senha previsível antes do submit; submit com senha forte passa. | Código+Teste |
| B3. Recuperação de erro de senha | 8 | Erro de senha no submit re-renderiza com valores preservados, mas wizard volta à Etapa 1; usuário precisa refazer Continue/Continue. | Ao re-renderizar com erro, abrir a etapa do campo com erro e focar o campo; preservar dados válidos. | P1 | Forçar erro de senha no submit final: ver etapa 1 focada, corrigir, avançar sem perder etapas 2/3. | Código+Teste |

### C. Etapa 2 — Organização / Ministério

| Grupo | Refs | Comportamento observado | Decisão proposta | Prioridade | Validação | Confirmação |
|---|---|---|---|---|---|---|
| C1. Linguagem “Ministério” para independente | 12, 13, 14 | Etapa chama “Seu Ministério” com placeholder “Ministério Exemplo Central”; hint confuso para igreja única (“a primeira igreja pode ter outro nome”). | Antes do nome, perguntar o tipo de organização: **Igreja Independente** ou **Sede (rede)**. Para Independente, usar linguagem “Sua igreja”/“Nome da igreja”; explicar que o nome identifica a organização no sistema e que será reaproveitado internamente sem duplicar cadastro. | P1 | Percorrer fluxo Independente: não ver “Ministério Exemplo Central” como orientação principal; entender que é uma única igreja. | Código+Teste |

### D. Etapa 3 — Primeira igreja

| Grupo | Refs | Comportamento observado | Decisão proposta | Prioridade | Validação | Confirmação |
|---|---|---|---|---|---|---|
| D1. Escolha Independente/Sede e explicação | 15, 16, 17 | Tipo oferece Independente (bom), mas sem microcopy; cadastro oferece 2 tipos e edição 4 (Sede/Regional/Congregação/Independente). | Trazer a escolha **Independente x Sede** para antes do nome (ver C1). Microcopy: “Independente = igreja única, sem filiais”; “Sede = igreja principal com congregações”. Na edição, mudanças estruturais exigem regra explícita; conversão Independente→Sede é direção aprovada, mas etapa posterior (ver 9.1). | P1 | Usuário independente escolhe “Independente” com entendimento; não vê opções de rede sem contexto. | Código+Teste |
| D2. Dados mínimos coletados | 18, 19, 20 | Só nome/tipo/cidade/estado; responsável/telefone/endereço/CEP vazios depois; cidade texto livre; país implícito. | Para Independente: nome da igreja (uma vez), cidade, estado; avaliar WhatsApp/nome do responsável opcional. CEP/endereço ficam para completar depois. País Brasil explícito ou implícito documentado. | P2 | Cadastro com campos mínimos; igreja criada sem dados inconsistentes. | Código+Teste |
| D3. Termos | 21 | Links LGPD presentes (positivo). | Manter; garantir acessibilidade do checkbox/links no mobile. | P3 | Tab/teclado/mobile. | Teste |

### E. Pós-cadastro, mensagens e redirecionamento

| Grupo | Refs | Comportamento observado | Decisão proposta | Prioridade | Validação | Confirmação |
|---|---|---|---|---|---|---|
| E1. Mensagens conflitantes | 22 | Após sucesso apareceu “Erro no formulário. Verifique os campos…” junto com mensagem de boas-vindas. | Garantir que mensagem de erro de tentativa anterior não sobreviva a um POST bem-sucedido; exibir apenas o estado final correto. | P1 | Reproduzir: errar senha → corrigir → concluir: ver só sucesso (ou só erro quando houver erro). | Código+Teste |
| E2. Redirecionamento quebrado | 23 | Mensagem prometia “complete os dados da igreja…” (código prevê editar igreja), mas caiu no seletor de atuação e depois no Centro Ministerial. | Preservar o destino pós-cadastro através do seletor de atuação (ou executar seleção automática quando aplicável e então redirecionar ao destino). | P1 | Novo cadastro independente → terminar no destino previsto (edição da igreja/aba Geral ou passo guiado equivalente). | Código+Teste |
| E3. Seletor com 1 atuação | 24, 25, 44 | Tela “Como você quer atuar?” com 1 opção; nome do contexto redundante; “Trocar atuação” aparece mesmo com 1. | Auto-selecionar quando houver **exatamente 1 atuação válida** após validação existente; não exibir seletor desnecessário. Com várias, manter escolha. Ocultar/adequar “Trocar atuação” quando não houver alternativa. | P1 | Contas com 0/1/várias atuações válidas (ver critérios). | Código+Teste |
| E4. Excesso cognitivo pós-cadastro | 26 | Centro Ministerial com muitos módulos para igreja independente no dia 1. | Usar assistente/onboarding para próximo passo concreto: (1) completar dados da igreja (aba Geral) e (2) cadastrar primeira pessoa. Não remover módulos por permissão; reduzir ruído visual/comunicacional. | P2 | Usuário novo independente vê próximo passo claro. | Código+Teste |

### F. Configuração da igreja (independente)

| Grupo | Refs | Comportamento observado | Decisão proposta | Prioridade | Validação | Confirmação |
|---|---|---|---|---|---|---|
| F1. Linguagem de rede | 27, 28, 31 | “Gerenciar Igrejas” (plural), “Adicionar Igreja”, “Pastor Local/Responsável”, aviso “sem responsável local”. | Para independente com 1 unidade: “Minha igreja”/“Configurar igreja”; esconder/adequar “Adicionar Igreja”; usar “Responsável/Pastor” neutro. | P2 | Conta independente vê linguagem singular/adequada. | Código+Teste |
| F2. Aba padrão e peso do formulário | 29, 32, 33 | Edição abriu em “Programações Padrão”; responsável/contato vazios; 8 abas pesadas. | Abrir em **Geral** no fluxo de onboarding/primeiro acesso; destacar campos essenciais (responsável, contato). Progressive disclosure para abas avançadas. | P2 | Pós-cadastro/assistente leva à aba Geral. | Código+Teste |
| F3. Tipo de igreja editável | 30 | Edição permite Sede/Regional/Congregação/Independente. | Tratar mudança de tipo como ação sensível: confirmar regra de negócio; bloquear combinações inválidas; para independente isolada, evitar exposição que induza erro. Conversão Independente→Sede pode existir em etapa posterior, sob critérios da 9.1 (não no onboarding inicial). | P2 | Tentar mudar tipo; verificar guardas. | Código+Teste |

### G. Cadastro de pessoas

| Grupo | Refs | Comportamento observado | Decisão proposta | Prioridade | Validação | Confirmação |
|---|---|---|---|---|---|---|
| G1. Redirect com aviso de legado | 34 | CTA oficial `/pessoas/cadastrar/` redireciona para premium com alerta “Fluxo antigo de cadastro descontinuado…”. | CTA deve apontar para rota canônica atual sem alerta de “descontinuado” no fluxo normal. | P1 | Clicar “Cadastrar Primeiro Membro”: abrir formulário sem alerta de legado. | Código+Teste |
| G2. Usabilidade do formulário | 35, 36, 37 | Labels técnicos (`nome`, `genero`, `dd/mm/aaaa`); formulário longo; acentuação faltando (“Localizacao”, “Avancar” etc.). | Corrigir labels/acentuação; avaliar “modo rápido” para primeiro cadastro (nome, tipo, contato) com complemento depois. | P2 | Revisão visual/mobile; cadastro rápido concluído. | Código+Teste |

### H. Pesquisas e listas

| Grupo | Refs | Comportamento observado | Decisão proposta | Prioridade | Validação | Confirmação |
|---|---|---|---|---|---|---|
| H1. Busca global | 38, 41 | Busca funciona e leva à lista, mas sem “resultados para X”; sem sugestão de cadastrar quando vazio. | Mostrar termo buscado e estado vazio com ação “Cadastrar pessoa”. | P3 | Buscar termo inexistente/existente. | Código+Teste |
| H2. Empty state da lista | 39 | “Verifique a Igreja selecionada no menu superior” mesmo com única igreja. | Mensagem adequada a 1 igreja: “Nenhuma pessoa cadastrada ainda.” + CTA cadastrar. | P2 | Base vazia em independente com 1 igreja. | Código+Teste |
| H3. Densidade de filtros | 40 | Muitos filtros/ações para base vazia. | Progressive disclosure (filtros avançados recolhidos) quando não há dados/filtros ativos. | P3 | Lista vazia e lista com dados. | Teste |

### I. Navegação e linguagem para igreja única

| Grupo | Refs | Comportamento observado | Decisão proposta | Prioridade | Validação | Confirmação |
|---|---|---|---|---|---|---|
| I1. Menu para independente | 42, 43, 45, 46 | Menu longo, linguagem de rede (“Gerenciar Igrejas”, “Transferências”, “Centro Ministerial”), itens duplicados, acentos ausentes (“Visitacao”), 3 entradas de visitantes. | Para independente (1 unidade), reduzir/adequar rótulos e duplicidades; revisar nomenclatura de visitantes; manter acesso por permissão, mas simplificar apresentação. | P2 | Menu mobile/desktop para conta independente nova e existente. | Código+Teste |

## 7. Jornada desejada (alvo)

### 7.1 Cadastro (novo usuário + nova organização)

1. **Escolha inicial (antes do nome):** “Como você quer usar o GereIgreja?” → **Igreja Independente** (igreja única) ou **Sede** (rede com congregações). (Rede: varredura seguinte; aqui apenas não bloquear o caminho Sede existente.)
2. **Independente — dados mínimos:** nome da igreja **uma única vez**, cidade e estado. Campos opcionais avaliados: WhatsApp e nome do responsável.
3. **Reuso interno do nome (sem duplicidade):** confirmar no código como o sinal/serviço cria a igreja inicial e como o cadastro a atualiza. A implementação deve garantir **uma única igreja** para o ministério recém-criado, com o nome informado pelo usuário (sem criar registro duplicado “provisório + definitivo” visível/inconsistente). *Depende de confirmação no código+teste.*
4. **Conta e responsabilidade:** explicar claramente que quem abre a conta assume a **administração inicial** da organização no sistema (admin principal). Não confundir com responsabilidade pastoral formal (ADR-03). Pergunta de “função ministerial” pode ser informativa, mas não deve reduzir acesso do admin inicial.
5. **Erros:** mensagens na etapa correspondente; preservar dados válidos; focar campo com erro; não mostrar erro antigo junto com sucesso.
6. **Conta ativa x aguardando aprovação:** diferenciar explicitamente na UI.
   - **Ativa (ex.: Pioneiro elegível):** login e onboarding.
   - **Aguardando aprovação (não elegível/erro de plano):** tela clara de “aguardando aprovação”, sem prometer ativação automática; sem expor painel interno como ativo.

### 7.2 Pós-cadastro (atuação)

7. **Zero atuações válidas:** ir para estado de aguardando acesso/configuração (já existe conceito), com mensagem clara.
8. **Uma atuação válida:** auto-selecionar **somente após** a validação existente (contexto/ministério/permissão) e seguir para o próximo passo do onboarding.
9. **Várias atuações válidas:** manter escolha explícita.

### 7.3 Primeiros passos (assistente)

10. **Reusar assistente** (não criar fluxo paralelo): orientar
    - cadastrar a **primeira pessoa**;
    - completar **dados da igreja** pela aba **Geral** (responsável/contato/endereço essencial).
11. **Destino pós-cadastro:** levar ao primeiro passo do assistente/edição Geral (não ao Centro Ministerial genérico), preservando destino após seleção de atuação.

### 7.4 Linguagem e navegação (independente, 1 unidade)

12. Usar “igreja”/“minha igreja” onde hoje aparece “ministério/igrejas/rede” de forma confusa.
13. Ocultar ou adequar ações de rede (adicionar igreja, transferências como destaque) quando não fizerem sentido.
14. Estados vazios com ação concreta, sem mencionar “Igreja selecionada no menu superior” quando só existe uma.

## 8. Classificação das melhorias

| Classe | Itens (refs) |
|---|---|
| **Correções do fluxo** | B3(8), E1(22), E2(23), E3(24/25/44), G1(34), H2(39) |
| **Adaptação à Independente** | C1(12-14), D1(15-17), F1(27/28/31), F2(29), I1(42/43/45/46), E4(26) |
| **Sugestões para validar** | A1(1-2), A2(3), A3(4), B1(5/9/10), B2(6-7), D2(18-20), D3(21), F3(30), G2(35-37), H1(38/41), H3(40) |
| **Decisões futuras** | Campo “função ministerial” informativo no autocadastro; modo rápido de primeiro membro; WhatsApp opcional no cadastro; consolidação de rotas legadas de cadastro de pessoa; simplificação estrutural do menu por perfil. |

## 9. Fronteiras (não cruzar na implementação)

| Fronteira | Regra |
|---|---|
| **Modelo de dados** | Não criar/alterar models ou migrations nesta etapa. Qualquer mudança (ex.: campo função, WhatsApp) exige spec técnica + migration revisada. |
| **Permissões** | Não conceder acesso automaticamente além do que já é validado. Manter `Admin Ministerio` do criador conforme fluxo atual; não usar “função” para rebaixar admin principal. Respeitar `PAGE_ACCESS_RULES`/grupos. |
| **Mudança de tipo de igreja** | **Decisão aprovada (produto):** uma igreja pode iniciar como Independente e, posteriormente, tornar-se Sede de uma rede. A conversão é etapa posterior (não no onboarding inicial). Exigir regra e validação; ver 9.1. |
| **Planos e regras comerciais** | Não alterar elegibilidade Pioneiro, preços, Stripe, assinatura. Apenas diferenciar comunicação de estado (ativo x aguardando aprovação). |
| **Responsabilidade pastoral** | Não confundir responsável administrativo com responsabilidade pastoral formal (ADR-03). |
| **Produção** | Sem push, deploy, alteração de dados remotos ou uso de `.env`. |


## 9.1 Decisão registrada — crescimento Independente → Sede (proposta de fluxo para validação)

**Decisão aprovada pelo responsável do produto:** uma igreja pode iniciar como **Independente** e, posteriormente, tornar-se **Sede** de uma rede.

**Proposta de fluxo (para validação futura):**
- A igreja existente passa a ser a **Sede**, preservando sua identidade e histórico. As novas unidades são vinculadas à mesma organização.
- Esclarecer a diferença entre **Sede** (igreja principal) e **Rede** (estrutura com unidades vinculadas). A confirmação de como esses conceitos são representados no código fica para a varredura de Sede e Rede.
- Critérios para a futura transição: preservar membros, visitas, finanças, EBD e vínculos existentes. A conversão **não deve** ampliar permissões automaticamente para as novas unidades.
- Em aberto (decisão futura): quem pode autorizar a mudança; em que condições ela ocorre; se pode ser revertida; como os limites de plano se aplicam.
- A conversão permanece como **etapa posterior**. O onboarding inicial da Independente continua focado em cadastrar a igreja e começar a usá-la.

**Impacto nesta spec:** a jornada de onboarding independente (seções 7 e 11) não muda; esta decisão apenas registra evolução permitida do perfil.

## 10. Próximas varreduras (ordem)

1. **Sede** (próxima) — mesma disciplina: cadastro, primeira igreja, contexto rede, onboarding.
2. **Rede/Congregações** (depois da Sede) — hierarquia, responsável, escopo, convites.

## 11. Critérios de aceite (para implementação futura)

### 11.1 Plataforma
- [ ] Mobile (viewport pequeno) e desktop: wizard legível, sem overflow, botões acessíveis.
- [ ] Teclado: foco visível, ordem lógica, submit/continuar funciona.
- [ ] Mensagens com contraste e sem sobreposição.

### 11.2 Cadastro e erro
- [ ] Erro de senha no submit final: mensagem na Etapa 1, campo focado, dados das etapas 2/3 preservados.
- [ ] Corrigir senha e concluir: sem precisar reencontrar dados; sem mensagem de erro antiga junto do sucesso.
- [ ] Cadastro concluído não cria igreja duplicada para o novo ministério (confirmar contagem = 1). *(Código+Teste)*
- [ ] Reenvio/duplo clique não cria contas/ministérios/igrejas duplicados (proteção idempotente ou UI). *(Código+Teste)*

### 11.3 Tipo de organização
- [ ] Usuário escolhe **Igreja Independente** ou **Sede** antes de informar nome.
- [ ] Fluxo Independente: pede nome da igreja uma vez + cidade + estado; linguagem não induz “rede”.
- [ ] Fluxo Sede: sem regressão (varredura seguinte, mas não quebrar).

### 11.4 Aprovação/ativação
- [ ] Pioneiro elegível: conta/ministério ativo, usuário logado, próximo passo claro.
- [ ] Não elegível/aguardando: estado “aguardando aprovação” claro, sem painel interno ativo.
- [ ] Mensagens distintas e verdadeiras para cada estado.

### 11.5 Atuação
- [ ] 0 atuações válidas: tela de aguardando acesso/configuração, sem acesso indevido.
- [ ] 1 atuação válida: auto-selecionada após validação existente; usuário segue ao próximo passo.
- [ ] 2+ atuações válidas: seletor exibido; escolha funciona.
- [ ] “Trocar atuação” só quando houver alternativa real.

### 11.6 Igreja independente existente
- [ ] Conta independente existente: menu/labels sem “rede” desnecessária; “Minha igreja”/configuração clara.
- [ ] Estados vazios não mencionam “Igreja selecionada no menu superior” quando há 1 igreja.
- [ ] Editar igreja abre na aba **Geral** quando vindo do onboarding.

### 11.7 Regressão
- [ ] Fluxo de Sede continua funcional.
- [ ] Login, seleção de contexto, permissões e assistente existentes não regridem.
- [ ] Testes automatizados cobrindo: cadastro independente, erro+sucesso, 0/1/N atuações, sem duplicidade.

## 12. Dúvidas que exigem decisão de produto

1. **Quem pode criar ministério?** (recomendado: responsável/administrador da conta; função ministerial separada/informativa.)
2. **Campo “sua função” no autocadastro** será informativo ou influenciará acesso? (recomendado: informativo; acesso só em gestão/convite.)
3. **Quais dados opcionais no passo 3?** WhatsApp/telefone e nome do responsável entram no cadastro inicial ou ficam para “completar igreja”?
4. **Nome “Ministério” na modelagem**: manter internamente, mas renomear na UI para “Organização/Igreja”? (impacto de copy amplo.)
5. **Mudança de tipo de igreja (parcialmente decidida):** *Decisão aprovada* — a igreja pode iniciar como Independente e depois tornar-se Sede de uma rede (ver 9.1). *Em aberto:* quem pode autorizar; em que condições; se é reversível; como limites de plano se aplicam; guardrails técnicos.
6. **Modo rápido de primeiro membro** (nome + tipo + contato) será aceito como MVP?
7. **Auto-seleção de atuação única** pode ocorrer em silêncio em todos os casos, ou deve mostrar confirmação breve?

## 13. Entrega desta etapa (documentação)

- Documento criado: `docs/produto/ESPECIFICACAO-ONBOARDING-IGREJA-INDEPENDENTE.md`.
- Sem alteração de código, migrations, dados de produção, push ou deploy.
- Alterações locais pré-existentes preservadas.
