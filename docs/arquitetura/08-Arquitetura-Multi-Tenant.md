Pasta:
docs/arquitetura/

Arquivo:
08-Arquitetura-Multi-Tenant.md

Documento:
GEA-08

Framework:
GEA — GereIgreja Engineering Architecture

Versão:
1.1

Status:
Oficial

Responsável:
Equipe de Engenharia

Última atualização:
17/11/2026

# 08 - Arquitetura Multi-Tenant

> "Uma única plataforma. Organizações isoladas e unidades locais com acesso explicitamente autorizado."

---

# Sumário

1. Objetivo
2. O Conceito de Multi-Tenant
3. Filosofia da Arquitetura
4. Modelo Adotado
5. Identificação da Organização
6. Isolamento dos Dados
7. Fluxo das Requisições
8. Escopos da Aplicação
9. Compartilhamento de Recursos
10. Permissões entre Tenants
11. Segurança
12. Performance
13. Escalabilidade
14. Backup e Recuperação
15. Monitoramento
16. Evolução da Arquitetura
17. Documentos Relacionados
18. Princípios Finais

---

# 1. Objetivo

Este documento define a arquitetura Multi-Tenant oficial do GereIgreja.

Seu objetivo é garantir que múltiplas igrejas utilizem a mesma plataforma com total isolamento de dados, segurança e escalabilidade.

A arquitetura deverá permitir crescimento contínuo sem comprometer desempenho, organização ou privacidade.

---

# 2. O Conceito de Multi-Tenant

O GereIgreja é uma plataforma SaaS.

Todas as igrejas utilizam a mesma aplicação.

O modelo é hierárquico. Ministério é a organização principal e o boundary
organizacional e comercial: reúne propriedade atual, assinatura/plano e
configuração ministerial. Cada Igreja pertence a um Ministério e possui
identidade e boundary operacional local.

```text
Ministério
├── Igreja
├── Igreja
└── Igreja
```

Neste documento, `tenant organizacional` identifica o Ministério. O isolamento
entre Igrejas é descrito como escopo ou boundary operacional local. Sede,
Regional, Congregação e Igreja Independente continuam vinculadas a Ministério;
o tipo de Igreja não cria, por si só, uma organização ou assinatura separada.

Os dados e operações podem ter escopo ministerial, local ou pessoal, conforme o domínio:

- membros;
- financeiro;
- eventos;
- permissões;
- documentos;
- configurações;
- relatórios.

Estar no mesmo Ministério não concede acesso automático entre Igrejas. O acesso
efetivo combina organização ministerial, igrejas autorizadas, policy, atuação
revalidada e objeto ou identidade pessoal, quando aplicável. Uma visão ministerial
pode abranger várias Igrejas autorizadas; uma atuação local permanece restrita
à unidade correspondente.

---

# 3. Filosofia da Arquitetura

O modelo adotado privilegia:

- simplicidade;
- segurança;
- baixo custo operacional;
- facilidade de manutenção;
- alta escalabilidade.

O isolamento lógico deverá ser suficiente para garantir privacidade entre organizações.

---

# 4. Modelo Adotado

O GereIgreja utiliza:

**Shared Database + Shared Schema + identificadores organizacionais e locais**

Dados ministeriais referenciam Ministério. Dados locais referenciam Igreja e
alcançam o Ministério por essa relação; algumas entidades armazenam ambos os
identificadores e exigem coerência entre eles. Nenhum desses campos, isoladamente,
determina toda a autorização.

Exemplo:

```text
Ministério — organização, propriedade e assinatura
    └── Igreja — unidade e escopo operacional local
        └── Pessoas, Financeiro, Eventos, EBD e outros dados locais
```

Dados pessoais e vínculos departamentais podem restringir ainda mais esse escopo.
Catálogos compartilhados não se tornam dados privados de um Ministério apenas
por serem utilizados por suas Igrejas. Este modelo reduz custos operacionais e
facilita manutenção.

---

# 5. Identificação da Organização

Requisições protegidas deverão resolver a organização autorizada e, quando o
fluxo exigir recorte local, a Igreja correspondente.

A identificação poderá ocorrer por:

- usuário autenticado;
- subdomínio (futuro);
- domínio personalizado (futuro);
- token da API.

No fluxo canônico de atuação, os vínculos são rederivados no servidor e fontes
ministeriais conflitantes não produzem contexto. `Ministerio.ativo` é um estado
da organização, não uma escolha de atuação ou de Igreja na sessão.

A Igreja ativa é uma seleção operacional validada no escopo permitido; não
concede acesso. Ativar uma atuação local sincroniza essa Igreja, e uma troca de
Igreja incompatível invalida a atuação local. Atuações ministeriais preservam a
seleção de Igreja existente e não possuem uma Igreja estrutural própria. As
regras pessoais de Membro e Departamento permanecem específicas de seus vínculos.

---

# 6. Isolamento dos Dados

Toda consulta deverá respeitar a organização autorizada e o escopo do domínio.

Nunca será permitido:

- listar dados de Igreja fora do escopo autorizado;
- editar informações externas;
- executar consultas globais sem autorização.

O isolamento dos dados é um princípio fundamental da plataforma.

A ausência de Igreja ativa não significa acesso universal: alguns fluxos usam
o conjunto autorizado; outros exigem unidade concreta ou atuação local válida.

---

# 7. Fluxo das Requisições

Toda operação seguirá o fluxo abaixo.

```text
Usuário
   │
   ▼
Autenticação
   │
   ▼
Organização ministerial autorizada
   │
   ▼
Policy canônica
   │
   ▼
Atuação revalidada ∩ Igrejas autorizadas ∩ objeto/identidade
   │
   ▼
Services
   │
   ▼
Dados filtrados pela organização e pelo escopo aplicável
   │
   ▼
Banco de Dados
```

Nenhuma consulta deverá ignorar esse fluxo.

O contexto restringe e não concede permissões inexistentes. Esse é o contrato
canônico; ele não certifica uniformidade de todos os helpers legados. A aplicação
concreta dos filtros e guards deve ser verificada nos consumidores e testes de
cada domínio.

---

# 8. Escopos da Aplicação

A plataforma distingue administração técnica global, organização ministerial e
operação local de Igreja.

## Escopo Global

Utilizado exclusivamente pela administração do SaaS.

Exemplos:

- planos;
- clientes;
- faturamento;
- suporte;
- monitoramento.

---

## Escopo Ministerial

Abrange propriedade/administração principal atual, assinatura/plano, configurações
ministeriais e visões consolidadas autorizadas. `admin-ministerio` não concede
operação irrestrita nas Igrejas: cada módulo mantém sua policy, escopo de objetos
e restrição de atuação. Administração principal não equivale a `is_staff` nem à
autoria histórica de registros.

## Escopo Local da Igreja

Abrange os dados e operações da unidade, sempre dentro da organização autorizada.

Exemplos:

- membros;
- financeiro;
- congregações;
- patrimônio;
- eventos;
- departamentos.

Esses escopos deverão permanecer distintos. Papéis, vínculo com Pessoa, turma ou
Departamento e atuação ativa refinam a autorização quando o domínio exigir.

---

# 9. Compartilhamento de Recursos

Alguns recursos poderão ser compartilhados entre todos os Tenants.

Exemplos:

- tabelas auxiliares;
- estados;
- cidades;
- países;
- versões do sistema;
- componentes visuais.

Esses recursos não contêm informações específicas das igrejas.

---

# 10. Permissões entre Tenants

Usuários funcionais não recebem acesso a outro Ministério por conhecer um ID,
alterar a Igreja ativa ou possuir um Group com o mesmo nome.

Nem mesmo administradores locais.

Somente usuários do escopo SaaS poderão executar operações globais.

Todas essas operações deverão ser auditadas.

---

# 11. Segurança

A arquitetura Multi-Tenant deverá garantir:

- isolamento lógico;
- autenticação obrigatória;
- autorização por Tenant;
- auditoria;
- criptografia em trânsito;
- proteção contra vazamento de dados.

Guards, selectors e services deverão aplicar explicitamente a organização e o
escopo autorizados. Não se presume filtragem automática de qualquer consulta ao
banco nem autorização suficiente apenas por `ministerio_id`.

---

# 12. Performance

Mesmo atendendo milhares de igrejas, a plataforma deverá manter desempenho consistente.

Boas práticas:

- índices por Tenant;
- consultas filtradas;
- paginação;
- cache;
- otimização de consultas.

Performance faz parte da arquitetura.

---

# 13. Escalabilidade

A arquitetura deverá permitir crescimento contínuo.

A expansão poderá ocorrer por:

- aumento da infraestrutura;
- balanceamento de carga;
- replicação;
- cache distribuído;
- processamento assíncrono.

Nenhuma decisão atual deverá limitar o crescimento futuro.

---

# 14. Backup e Recuperação

Os backups deverão considerar:

- integridade dos dados;
- restauração segura;
- retenção;
- recuperação em caso de desastre.

Sempre que possível, deverá existir possibilidade de recuperação por Tenant.

---

# 15. Monitoramento

A plataforma deverá acompanhar:

- utilização por Tenant;
- consumo de recursos;
- erros;
- disponibilidade;
- crescimento.

Essas informações apoiarão decisões técnicas e operacionais.

---

# 16. Evolução da Arquitetura

A arquitetura deverá permitir futuras evoluções, como:

- subdomínios automáticos;
- domínios personalizados;
- múltiplos bancos de dados;
- isolamento físico por Tenant;
- replicação geográfica;
- alta disponibilidade.

As evoluções deverão preservar compatibilidade com a arquitetura existente.

---

# 17. Documentos Relacionados

- GEA-02 — Arquitetura da Plataforma
- GEA-03 — Arquitetura dos Módulos
- GEA-04 — Arquitetura do Backend
- GEA-06 — Arquitetura das APIs
- GEA-07 — Arquitetura da Segurança
- GAF — Framework de Autenticação e Permissões
- GSF — Framework de Segurança

---

# 18. Princípios Finais

A arquitetura Multi-Tenant do GereIgreja é um dos pilares da plataforma SaaS.

Seu objetivo é permitir que milhares de igrejas compartilhem a mesma infraestrutura sem comprometer segurança, desempenho ou privacidade.

Toda evolução futura deverá preservar o isolamento entre organizações, garantir escalabilidade e manter a simplicidade operacional que caracteriza a arquitetura do GereIgreja.

