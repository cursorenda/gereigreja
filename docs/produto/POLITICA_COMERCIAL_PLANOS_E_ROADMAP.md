Pasta: docs/produto/

Arquivo: POLITICA_COMERCIAL_PLANOS_E_ROADMAP.md

Documento: Política Comercial e Roadmap de Planos

Framework: GDF — GereIgreja Documentation Framework

Versão: 1.0

Status: Ativo (decisões + propostas + roadmap)

Responsável: Produto / Engenharia

Última atualização: 10/12/2026

# Política Comercial e Roadmap de Planos — GereIgreja

> **Natureza deste documento:** registro de produto/estratégia para orientar decisões e priorização.
> Não substitui a regra canônica já implementada em código, nem `docs/sistema/ARQUITETURA_ASSINATURA_PLANOS.md` / `docs/usuario/MANUAL_ASSINATURA_PLANOS.md`.
> Quando houver divergência entre este documento e o comportamento em produção/código, prevalece o comportamento comprovado no código + decisão explícita registrada; itens aqui marcados como proposta/futuro **não estão implementados**.

## Como ler este documento

| Rótulo | Significado |
|---|---|
| **Decisão comercial aprovada/registrada** | Direção aprovada para registro; só vira comportamento de sistema após implementação/autorização operacional quando aplicável. |
| **Proposta em análise** | Hipótese/estratégia candidata; exige validação, decisão e implementação. |
| **Funcionalidade futura não implementada** | Roadmap; não existe no código/produção atual. |
| **Comportamento já confirmado no código** | Diagnóstico verificado no código v1.16.0 (referência). |

---
## 1. Decisões de produto registradas (decisão comercial registrada)

1. **Tickets em todos os planos, por enquanto**, sem suporte prioritário no Pioneiro. O objetivo é reduzir tickets com usabilidade, tutoriais, onboarding e base de conhecimento, sem bloquear suporte básico. A flag produtiva do Pioneiro estava desmarcada na evidência visual; qualquer correção no banco requer revisão/execução autorizada e trilha de auditoria. Suporte prioritário continua candidato a benefício do Rede.
2. **Financeiro completo por 365 dias para novos ministérios elegíveis**, seguido de **Financeiro básico gratuito**, como direção estratégica. **Implementação adiada**: hoje `permite_modulo_financeiro` é uma flag para o módulo inteiro e não separa funcionalidades básicas/avançadas. Definir data inicial e política de elegibilidade por ministério (não por usuário), não reiniciar período por criação de usuário, troca de admin ou downgrade. Período promocional deve ser transparente e não substituir indevidamente trial/cortesia/assinatura. Não desligar operações de usuários existentes automaticamente.
3. **Limites sem perda de dados**: ultrapassar ou reduzir plano nunca exclui pessoas, crianças, registros históricos ou lançamentos. Os inativos não consomem franquia; alunos exclusivos da EBD não entram na contagem de membros da Secretaria. Crianças que também sejam membros ativos na Secretaria seguem a política explícita da franquia, independentemente de idade, sem dupla contagem de Pessoa/Aluno. Definir fonte canônica e testes antes de mudar a consulta de produção.
4. **Preservação de planos/preços legados**: reajustes para novas adesões não devem reajustar automaticamente assinaturas antigas. Registrar geração/versão comercial, data de início de vigência e termos contratuais; clientes antigos preservam o direito do plano legado enquanto sua assinatura elegível estiver vigente, sujeitos a regras transparentes de renovação, cancelamento e migração. Investigar Stripe Product/Price IDs e caminhos de renovação/upgrade/downgrade antes de modificar catálogo. Não depender apenas das flags de visibilidade.
5. **Conversão contextual e não coercitiva**: telas de upgrade explicam benefício e condição de desbloqueio; nunca confundem ausência de contratação com ausência de autorização RBAC. Indicadores de uso 70/85/100%, comparação de benefícios, testes controlados dos recursos pagos e mensagens de limite sem ameaça de apagamento.
6. **Escopo de curto prazo**: concluir hotfix documental/visual já preparado; analisar bugs de telas e fluxos. Não transformar essas ideias em refatoração grande nesta etapa.

## 2. Diagnóstico verificado no código (v1.16.0) — comportamento confirmado no código

- `Plano` possui limites de pessoas/igrejas, seis flags inteiras de módulos (`secretaria`, `agenda`, `eventos`, `escola_biblica`, `financeiro`, `comunicacao`), `permite_suporte_tickets` e `suporte_prioritario`.
- `configuracao/services_assinatura.py`:
  - `plano_esta_visivel_publicamente(plano)` exige `ativo`, `is_visible` e `liberado_publicamente`.
  - `plano_pode_ser_contratado_publicamente(plano)` exige também `contratacao_publica_liberada`.
  - `ministerio_pode_visualizar_plano` e `ministerio_pode_contratar_plano` aceitam exceções por `LiberacaoPlanoMinisterio` para pilotos.
  - **Divergência:** `listar_planos_landing_page()` usa só `ativo=True, is_visible=True`, ignorando `liberado_publicamente`; já `listar_planos_publicos()` considera essa flag. Portanto, marcar/desmarcar **Liberado publicamente** não garante ocultação na landing. Requer auditoria de todos os consumidores/CTAs e testes.
  - `contar_pessoas_ativas()` filtra `Membro` pelo ministério e `status_pessoa__nome__iexact='Ativo'`; é preciso verificar na modelagem se alunos EBD aparecem como `Membro` e o risco de dupla contagem antes de mudar a regra.
- `obter_plano_efetivo_ministerio()` prioriza `LiberacaoPlanoMinisterio` ativa e visível, depois assinatura, depois fallback Pioneiro. Portanto, plano exibido/contratado/efetivo podem diferir.
- Política de Financeiro em `docs/produto/ESPECIFICACAO-ACESSO-FINANCEIRO-ADMIN-MINISTERIO.md`: entrada de Admin Ministério condicionada a igreja ativa Sede/Independente dentro de escopo e módulo habilitado; acesso ao módulo não equivale a privilégios financeiros internos.
- Tabela de preços de referência na data do diagnóstico: Pioneiro R$0 / 100 ativos / 1 igreja; Crescimento R$29 / 250 / 1; Ministério R$59 / 500 / 3; Rede R$99 / ilimitado. Preços e limites não alterados por este documento.

## 3. Estratégia comercial candidata (proposta em análise; não decisão de mudança de flags imediata)

- **Pioneiro:** Secretaria, Agenda, EBD, tickets; financeiro completo apenas no benefício inicial de 365 dias após futura implementação e financeiro básico depois. Necessário validar Eventos, funcionalidades indispensáveis e dependências antes de estabelecer bloqueios.
- **Crescimento:** melhor capacidade e recursos de gestão avançada; a partir da implementação da divisão financeira, Financeiro completo pode ser diferencial de upgrade.
- **Ministério:** múltiplas igrejas, Comunicação e gestão ministerial.
- **Rede:** escala sem limite de pessoas/igrejas, governança ampliada e suporte prioritário.
- Diferenciação detalhada por funcionalidade (relatórios, conciliação, exportação, automações) requer capacidade técnica adicional; as flags atuais não a implementam automaticamente.
- **Não reduzir benefícios já usados por clientes existentes sem inventário, comunicação, janela de transição e análise de direitos adquiridos.**

## 4. Roadmap priorizado (propostas / funcionalidades futuras não implementadas)

### P0 — operacional / investigação pontual (curto prazo) — proposta/próximos passos
- Preservar pacote local de CHANGELOG v1.16.0 + rodapés/textos/testes para release separada.
- Documentar o atendimento por tickets para todos; conferir configuração Pioneiro e custos/taxas de tickets. Sem alteração de banco neste documento.
- Criar testes locais demonstrando o comportamento de `liberado_publicamente`, `contratacao_publica_liberada`, `is_visible`, exceções piloto e **landing page**. Propor correção mínima para divergência entre listagem pública e landing, após revisar intenção de marketing.
- Confirmar fluxo de contratação, checkout e erros esperados para planos privados/piloto (sem compras reais).

### P1 — experiência de conversão (após estabilização) — proposta em análise
- Mensagens distintas para: (a) falta de permissão do papel; (b) módulo indisponível no plano; (c) falta de igreja em contexto; (d) assinatura irregular. Só oferecer upgrade quando ele de fato resolver o problema.
- Prévia de funcionalidades com CTA para conhecer plano, sem burlar gates de backend.
- Alertas de uso em 70% / 85% / 100%, com descrição explícita da métrica, sem perda de dados.
- Comparação de planos com benefícios legíveis (incluído/não incluído), manutenção da trilha de upgrade/downgrade e testes sem Stripe real.
- Onboarding, FAQ contextual, tutoriais e medidas de quantidade/tema de tickets.

### P2 — projetos futuros separados (NÃO desenvolver nesta etapa) — funcionalidade futura não implementada
- Separar Financeiro básico/completo com gates por funcionalidade, migrações somente se comprovadamente necessárias, política de reversibilidade e leitura de histórico. Definir quais operações fundamentais permanecem gratuitas; para novo ministério elegível, Financeiro completo 365 dias e transição previsível após término; avisos antecipados 30/7 dias; não suspender visualização de dados históricos. Evitar criação sucessiva de contas para renovar benefício; não usar data editável como fonte de verdade.
- Cálculo canônico de franquia Secretaria/EBD com critérios de cadastro, status e deduplicação; testes de crianças e inativos; sem alteração destrutiva.
- Evolução do catálogo para **gerações de preços** com preservação de preços legados no Stripe: novo produto/preço ou plano versionado/associado conforme arquitetura analisada. Oferta antiga não deve ser anunciada ao novo público, mas deve ser visível/gerenciável pelo cliente antigo autorizado. Assegurar renewals, invoices, upgrades, downgrades e webhooks consistentes antes de lançar novos preços.
- Revisar monetização com métricas reais de conversão, retenção D30, custo de suporte, distribuição de uso por módulo e motivos de churn.

## 5. Definições para validar com QA antes de executar mudanças (validação/proposta)

- `liberado_publicamente=False`: não deve divulgar nem oferecer contratação pública, exceto decisão explícita de pré-lançamento com CTA informativo; landing e fluxos internos devem cumprir contrato documentado, de preferência testado por URL.
- `contratacao_publica_liberada=False`: impede contratação pública, mas não necessariamente visualização; pilotos explicitamente autorizados podem contratar quando `LiberacaoPlanoMinisterio.pode_contratar=True`, sempre com backend validando.
- `is_visible=False`: distinguir intenção de esconder marketing da gestão do plano legado para o assinante vigente; não apagar nem inativar indiscriminadamente.
- Política de legado: preço histórico, direito a continuar e visibilidade restrita aos titulares precisam ser verificados end-to-end; não prometer que as flags atuais já implementam segmentação por geração ou cadastro.
- Tickets gratuitos: validar acesso real ao fluxo de abertura/gestão e não apenas a flag; observar que suporte prioritário é direito distinto.
- Período de 365 dias: início e expiração imutáveis/auditáveis, por ministério; onboarding/benefício explícito; comportamento após término planejado e sem perda de histórico.
- Contagem: nunca excluir dados como mecanismo de limitação; apenas limitar novas ações segundo regras claras, preservando leitura, exportação e acesso aos históricos quando apropriado.

## 6. Restrições e processo (obrigatório)

Seguir `AGENTS.md`; em local usar `core.settings_local` para desenvolvimento e `core.settings_test` para testes. Não acessar `.env`, credenciais, PostgreSQL/Supabase ou bases de produção sem autorização específica. Não executar migrations, commits, push, deploy, alterações em Stripe, RBAC ou valores de planos nesta documentação. Priorizar pequenas entregas independentes, com testes e relatórios para decisão.


## 7. Rastreabilidade

- Evidência de produção citada pelo usuário (10/12/2026): flags de suporte nos planos no Django Admin (Pioneiro sem tickets/prioritário; Crescimento com tickets; Ministério com tickets; Rede com tickets+prioritário). Isso **não** foi alterado por esta documentação.
- Código de referência: `configuracao/models.py`, `configuracao/services_assinatura.py`, `configuracao/migrations/0016_seed_plano_rede.py`, `0017_seed_limites_planos_corretos.py`, `0023_plano_permite_suporte_tickets.py`.
- Docs relacionadas: `docs/sistema/ARQUITETURA_ASSINATURA_PLANOS.md`, `docs/usuario/MANUAL_ASSINATURA_PLANOS.md`, `docs/produto/ESPECIFICACAO-ACESSO-FINANCEIRO-ADMIN-MINISTERIO.md`.
