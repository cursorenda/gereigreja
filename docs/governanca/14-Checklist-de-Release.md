# 14 - Checklist de Release

> "Uma release bem-sucedida é resultado de um processo consistente, não de sorte."

---

# Sumário

1. Objetivo
2. Filosofia de Release
3. Tipos de Release e Matriz de Risco (N1–N4)
4. Preparação e Separação de Atos
5. Checklist de Código
6. Checklist de Banco de Dados
7. Checklist de Segurança
8. Checklist de Performance
9. Checklist de Interface
10. Checklist de SEO
11. Checklist de Testes
12. Checklist de Documentação
13. Deploy
14. Pós-Deploy
15. Rollback
16. Backup e Comprovação de Recuperabilidade
17. Modelo de Relatório Consolidado GO/NO-GO (por release)
18. Princípios Finais

---

# 1. Objetivo

Este documento estabelece o procedimento oficial para publicação de novas versões do GereIgreja.

Seu objetivo é reduzir riscos, aumentar a previsibilidade das implantações e garantir que cada release seja executada de forma segura e organizada.

---

# 2. Filosofia de Release

Nenhuma publicação deverá ocorrer sem validação prévia.

Uma release representa a entrega de valor aos usuários e deve preservar a estabilidade da plataforma.

Todo deploy deverá seguir um processo padronizado.

---

# 3. Tipos de Release e Matriz de Risco (N1–N4)

Classificar pelo **risco efetivo** (não só pelo tipo de mudança). Autenticação, segurança, isolamento ministerial e permissões sensíveis recebem classificação compatível com o impacto, **mesmo sem migration**.

| Nível | Escopo típico | Validação mínima | Bloqueadores |
|---|---|---|---|
| **N1 baixo** | visual, texto, docs, SEO sem lógica | check/lint/build aplicável + revisão visual | CI/gate verde; sem migration |
| **N2 médio** | funcional sem alteração estrutural | N1 + testes do app/fluxo afetado + regressões relacionadas + `makemigrations --check --dry-run` | revisão + evidência de teste |
| **N3 alto** | migration/alteração estrutural | N2 + migration em PostgreSQL descartável (migrations habilitadas) + `migrate --plan` + smoke + compatibilidade de rollback avaliada | backup especial + restore comprovado + RPO/RTO + janela + bloqueio de escritores quando aplicável + autorização explícita |
| **N4 crítico** | dados críticos, segurança, infra, tenant/auth/permissão sensível | N3 quando houver schema + testes segurança/tenant + revisão focada | dupla confirmação alvo+ação; plano rollback/comunicação; sem dados produtivos em CI; sem credencial exposta; transformação/exclusão de dados exige proteção adequada de backup e recuperação mesmo sem migration de schema |

**N1/N2:** não exigem novo backup especial nem nova restauração por commit, PR, merge ou deploy, desde que a política operacional vigente esteja atendida e não haja risco adicional identificado. N3/N4 seguem os bloqueadores acima.

**Aplicação proporcional:** todas as seções deste checklist são aplicadas proporcionalmente ao risco e ao escopo efetivamente alterado. Pode-se marcar **N/A — Não aplicável** com justificativa objetiva, sem exigir testes de módulos não afetados quando não houver risco de regressão. **Nunca** dispensar controles obrigatórios do nível de risco aplicável.

Tipos (podem coexistir com o nível): Hotfix, Corretiva, Evolutiva, Nova Funcionalidade, Major. O nível N1–N4 define a profundidade de validação/aprovação.

---

# 4. Preparação e Separação de Atos

Separar obrigatoriamente (não tratar como sinônimos):

- **Commit** — registro local da mudança (diff/teste revisados).
- **Pull Request** — proposta de merge com escopo, risco N1–N4, testes, impacto de migration/rollback.
- **Merge** — integração após gates verdes e aprovação.
- **Release** — versão candidata/aprovada (notas/changelog/tag/SHA); não implica deploy.
- **Deploy** — publicação no ambiente alvo autorizado. Documentação exclusivamente interna pode ser integrada (merge) sem exigir deploy, quando não houver mudança de runtime/ambiente.
- **Backup operacional** — rotina recorrente de proteção/recuperabilidade.
- **Backup especial pré-migration** — snapshot consistente antes de janela N3/N4.
- **Comprovação de restauração** — restore isolado periódico/antes da janela para provar recuperabilidade.

Antes da publicação verificar:

- branch/SHA correto;
- código revisado;
- CI/gates verdes;
- conflitos resolvidos;
- base remota e alterações locais reconciliadas no checkout usado para o trabalho, conforme `AGENTS.md` §21; não bloquear uma release por trabalho independente preservado em outro checkout;
- artefatos de release prontos;
- autorização de janela delimitada quando houver ações produtivas (§ AGENTS 9.1).

---

# 5. Checklist de Código

Confirmar que:

- código revisado;
- padrões da engenharia respeitados;
- lint executado;
- documentação atualizada;
- comentários temporários removidos;
- código morto eliminado.
- artefatos de build não versionados (ex.: `staticfiles_production/`, gerado por `collectstatic`).

---

# 6. Checklist de Banco de Dados

Verificar (conforme N3/N4):

- migrations criadas e revisadas (`migrate --plan` no alvo correto);
- `makemigrations --check --dry-run` limpo;
- migrations testadas em PostgreSQL descartável com **migrations efetivamente habilitadas** (não usar teste com migrations desabilitadas como prova estrutural);
- guardas de segurança (ex.: P3.13) preservadas;
- backup especial pré-migration realizado (quando aplicável);
- restore comprovado em ambiente isolado;
- RPO/RTO definidos/aprovados para a janela;
- rollback/forward-fix possível e documentado;
- índices/locks/tempo de execução revisados.

Nunca executar alterações estruturais sem backup. Nunca usar `--fake` automaticamente.

---

# 7. Checklist de Segurança

Confirmar:

- permissões revisadas;
- autenticação validada;
- CSRF funcionando;
- variáveis sensíveis protegidas;
- logs ativos.

---

# 8. Checklist de Performance

Verificar:

- consultas otimizadas;
- cache funcionando;
- páginas críticas testadas;
- consumo de memória;
- tempo de resposta.

---

# 9. Checklist de Interface

Confirmar:

- responsividade;
- acessibilidade;
- GDS respeitado;
- componentes consistentes;
- navegação validada.

---

# 10. Checklist de SEO

Para áreas públicas verificar:

- sitemap;
- robots.txt;
- meta tags;
- Open Graph;
- URLs amigáveis;
- Schema.org;
- Canonical URLs.

---

# 11. Checklist de Testes

Selecionar testes proporcionais ao risco e às funcionalidades afetadas, conforme §3 e [AGENTS.md §26](../../AGENTS.md#26-homologação-funcional-e-qa-ui-first):

- testes unitários e de integração aplicáveis;
- testes funcionais dos fluxos alterados, pela interface normal do usuário quando houver impacto de UI;
- smoke tests;
- testes manuais ou automatizados das funcionalidades críticas afetadas.

Registrar as evidências por cenário, contexto/papel e classificação definida em AGENTS.md §26, reaproveitando evidências ainda válidas. Django Admin não substitui homologação da interface; cenário crítico não testado impede aprovação completa. Marcar N/A com justificativa quando não houver impacto.

---

# 12. Checklist de Documentação

Verificar:

- documentação técnica;
- documentação funcional;
- changelog;
- roadmap;
- manuais atualizados.

Para releases efetivamente publicadas, manter changelog e versão/SHA rastreáveis conforme a política de versionamento. Preparar comunicação proporcional ao impacto:

- documentação interna: registro no PR/changelog quando relevante, sem divulgação obrigatória;
- correção pequena ou interna: changelog da release; aviso ao usuário quando útil;
- melhoria funcional: aviso interno quando útil, material para blog e redes conforme relevância;
- novidade importante: preparar aviso, post e artigo/guia de uso; seguir [estratégia oficial de conteúdo](../estrategia-digital/05-Estrategia-Oficial-de-Conteudo.md);
- incidente ou correção urgente de segurança: registro sanitizado e comunicação proporcional; preservar informações sensíveis.

Materiais editoriais não bloqueiam correções urgentes; registrar pendências editoriais separadamente. Publicar comunicações externas somente após validação da versão e autorização editorial específica.

---

# 13. Deploy

Durante o deploy:

- monitorar logs;
- validar migrations;
- acompanhar serviços;
- verificar disponibilidade.

Toda publicação deverá ser acompanhada.

---

# 14. Pós-Deploy

Após a publicação validar:

- login;
- dashboard;
- módulos críticos;
- banco;
- filas;
- backups;
- monitoramento.

Somente após essas verificações, na extensão exigida pelo risco (§3), a release poderá ser considerada concluída. Conferir versão exibida, SHA efetivamente ativo, status do deploy, logs e fluxos impactados conforme §11. Registrar a tag de publicação no SHA validado quando aplicável, sem alterar tags existentes por inferência e respeitando a autorização de release. Não confundir merge, versão candidata e versão efetivamente publicada. Se falhar, suspender divulgação, registrar o incidente e seguir a contingência autorizada.

---

# 15. Rollback

Toda release deverá possuir estratégia de retorno.

O plano deverá prever:

- restauração do banco (quando aplicável);
- reversão do código;
- recuperação de arquivos;
- comunicação aos responsáveis;
- compatibilidade schema x código (especialmente após N3).

Rollback faz parte da estratégia de release. Não improvisar `--fake`/correção manual sem diagnóstico.

# 16. Backup e Comprovação de Recuperabilidade

Distinguir claramente:

- **Backup operacional recorrente:** rotina diária (proposta inicial) para proteção contínua; integridade (SHA-256) por execução; credenciais protegidas pelo SO (não IA/chat/repo); automação preferencial com `pg_dump -w` em ambiente controlado. **Política proposta — depende da conclusão e homologação da P1; não declarar automação inexistente como ativa.**
- **Backup especial pré-migration:** snapshot consistente imediatamente antes de janela N3/N4, com alvo confirmado, hash, metadados e retenção definida.
- **Comprovação periódica de restauração:** restore isolado (proposta inicial semanal) para provar recuperabilidade; registrar exit codes, checks agregados e **tempo observado de restauração do banco** (distinto do **RTO completo** da recuperação do serviço, que inclui diagnóstico, decisão, restore, validação e retorno operacional). **Política proposta — depende da P1.**

**Distinção de ambientes:** CI e desenvolvimento usam bancos descartáveis/dados sintéticos (sem dados produtivos). Restaurações operacionais isoladas usam dados reais protegidos, em ambiente controlado, com acesso restrito, sem integração externa e sem exposição a agentes/CI.

Definir por medição/aprovação: retenção, segunda cópia segura, RPO/RTO, alertas de falha/rotina vencida. Nunca usar dados produtivos em CI.

# 17. Modelo de Relatório Consolidado GO/NO-GO (por release)

Antes de janela produtiva, registrar um relatório único:

- Release/SHA(s) alvo / ambiente-alvo / risco (N1–N4).
- Checklist: CI/gates, testes, migrations planejadas, backup, restore comprovado, RPO/RTO, bloqueio de escritores, rollback, comunicação.
- Itens não aplicáveis podem ser marcados **N/A** (com justificativa objetiva), inclusive migrations, backup especial, restauração extraordinária, bloqueio de escritores e outros requisitos não aplicáveis ao risco/escopo.
- Evidências: links/IDs de PR/CI, hashes, timestamps, checks agregados.
- Pendências bloqueadoras (se houver).
- **Parecer:** GO / GO condicionado / NO-GO.
- **Autorização de janela** (se GO): escopo, prazo, responsável, stop conditions.
- **Resultado pós-janela:** executado, evidências, smoke, cenários UI/funcionais conforme §11, SHA/versão/tag (quando aplicável), link do deploy, incidentes, decisão de encerrar/rollback e situação da comunicação conforme §12.
- **Encerramento do trabalho (inclusive quando não houver deploy):** aplicar `AGENTS.md` §21; registrar SHA integrado/PR, evidência de sincronização do checkout local oficial ou pendência explícita e destino das alterações locais. Não tratar sincronização local como novo deploy nem como motivo para repetir gates produtivos.

---

# 18. Princípios Finais

Toda publicação do GereIgreja deverá seguir este checklist de forma proporcional ao risco (N1–N4).

Processos consistentes reduzem falhas, aumentam a confiabilidade da plataforma e preservam a experiência das igrejas que utilizam o sistema.

