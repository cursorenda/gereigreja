Pasta:
docs/apps/

Arquivo:
09-Usuarios.md

Documento:
APP-09

Família:
Apps — Documentação Funcional

Versão:
1.4

Status:
Oficial

Responsável:
Equipe de Engenharia

Última atualização:
10/11/2026

# 09 — Usuários

> O domínio Usuários representa identidades autenticáveis, vínculos com pessoas e igrejas, grupos, cargos e regras de autorização que determinam o que cada usuário pode acessar e operar no GereIgreja.

---

# Sumário

1. Objetivo
2. Escopo
3. Papel deste Documento
4. Conceitos Centrais
5. Usuário, Pessoa e Igreja
6. Igreja Ativa e Contexto
   - Modo Demonstração e Contexto de Atuação
7. Grupos de Permissão
8. Hierarquia de Grupos
9. Cargos e Permissões
10. Grupos Efetivos
11. Vínculo entre Cargo e Usuário
12. Escopo Hierárquico
13. Page Access
14. Superusuário
15. Usuário Comum
16. Autenticação e Autorização
17. Multi-Tenancy
18. Gestão de Usuários
19. Ativação, Desativação e Histórico
20. Segurança e Privacidade
21. Auditoria
22. Testes e Qualidade
23. Integrações com Outros Domínios
24. Documentação de Usuário Final
25. Pontos a Validar
26. Documentos Relacionados
27. Princípios Finais
28. Status

---

# 1. Objetivo

Este documento consolida a visão funcional canônica do domínio Usuários no GereIgreja.

Seu objetivo é registrar:

- o que representa um usuário no sistema;
- como usuário, pessoa e igreja se relacionam;
- como grupos e cargos influenciam acesso;
- como a hierarquia de permissões funciona funcionalmente;
- como o contexto da igreja limita ações;
- como permissões manuais e derivadas de cargos coexistem;
- quais regras pertencem a Segurança/Autenticação e quais pertencem ao domínio funcional.

Este documento não substitui o GAF, o GSF, a documentação técnica de permissões ou os manuais de usuário final.

---

# 2. Escopo

O domínio Usuários cobre, conforme a documentação auditada:

- identidade autenticável;
- vínculo com pessoa;
- vínculo com igreja;
- igreja ativa;
- grupos;
- cargos;
- permissões efetivas;
- hierarquia de acesso;
- regras de page access;
- escopo hierárquico;
- ativação e situação do usuário;
- relacionamento com Secretaria e demais módulos.

---

# 3. Papel deste Documento

Este é o documento funcional canônico de Usuários em `docs/apps/`.

A relação esperada é:

```text
docs/apps/09-Usuarios.md
        ↓
Visão funcional do domínio
        ↓
docs/frameworks/02-GAF...
docs/seguranca/
docs/sistema/HIERARQUIA_PERMISSOES.md
docs/sistema/CARGOS_USUARIOS.md
docs/usuario/
        ↓
Autenticação, autorização, operação e manual
```

A pasta `docs/usuario/` continua sendo destinada à documentação para usuário final.

`docs/apps/09-Usuarios.md` documenta o domínio funcional do sistema.

---

# 4. Conceitos Centrais

Os conceitos principais são distintos:

```text
Pessoa
↓
identidade humana/cadastral

Usuário
↓
identidade autenticável

Igreja
↓
contexto organizacional

Cargo
↓
função exercida

Grupo
↓
papel de autorização

Permissão
↓
capacidade efetiva
```

Esses conceitos podem se relacionar, mas não devem ser tratados como equivalentes.

---

# 5. Usuário, Pessoa e Igreja

Uma pessoa cadastrada não deve ser automaticamente tratada como usuário autenticável.

Da mesma forma, um usuário autenticado pode depender de vínculo correto com pessoa e igreja para operar determinadas funcionalidades.

A documentação operacional de cargos registra explicitamente a necessidade de validar se o usuário associado ao membro existe e está ativo.

Portanto:

```text
Pessoa existente
≠
Usuário ativo
```

---

# 6. Igreja Ativa e Contexto

O GereIgreja é multi-tenant.

A autorização funcional deve considerar não apenas quem é o usuário, mas também em qual igreja ele está operando.

Fluxo funcional:

```text
Usuário
   ↓
Igreja ativa
   ↓
Grupos / cargos
   ↓
Regra da página
   ↓
Escopo do objeto
   ↓
Ação permitida ou negada
```

O mesmo usuário pode possuir contexto e capacidade diferentes conforme a igreja ativa e seus vínculos.

---

## 6.2 Admin Ministério × Pastor Local (referência)

Para a relação formal entre Admin Ministério, Pastor Local, responsabilidade pastoral direta e contexto de atuação (incluindo Sede/Independente), ver o adendo canônico em `docs/seguranca/04-Autorizacao-e-Controle-de-Acesso.md` ("Relação Admin Ministério, Pastor Local e Responsabilidade Pastoral Direta"). Resumo: Admin Ministério não vira Pastor Local; pode operar Secretaria local em Sede/Independente autorizada conforme policy/contexto/módulo/assinatura; responsabilidade pastoral direta é prova de domínio separada (ADR-03).

## 6.1 Modo Demonstração e Contexto de Atuação

### Arquitetura vigente da Demo

A entrada pública autentica somente `acesso_demonstracao`, definido no servidor.
Os oito cards comerciais vêm do resolver oficial e usam o seletor real de atuação.
Trocar atuação preserva o User; parâmetros de perfil, username e tenant não escolhem
uma identidade. O catálogo paralelo de 13 perfis e seus helpers/templates foram
removidos. [Padrão de cards do Design System](../design-system/10-Cards.md#81-cards-de-contexto-de-atuação)

### Entregue na Fase 2B

O resolver de contextos funciona no servidor em isolamento. Ele deriva as atuações selecionáveis das fontes vigentes, valida o ministério e usa chaves normalizadas no formato `<tipo>:<escopo>:<id>`. A lista é deduplicada por chave. Para papéis locais, cada igreja precisa estar explicitamente vinculada ao perfil, pertencer ao mesmo ministério, constar no seletor canônico e passar pela política concreta do destino.

A consulta por chave rederiva a lista no servidor e só retorna um contexto que continua selecionável. O resolver opera somente por leitura e não usa sessão. Pastor Regional, EBD, Eventos, Mídia e Recepção ficam fora da lista pública enquanto o destino ou a restrição operacional não estiverem comprovados. O vínculo departamental elegível leva ao Hub pessoal, sujeito ao acesso global vigente, e não concede permissão de módulo. [Resolver de Contexto de Atuação](../../contas/contexto_atuacao.py)

### Entregue na Fase 2C1

No login real, o superusuário conserva o destino técnico e pode seguir um `next` validado pelo Django. Para os demais usuários, zero atuações integradas levam a **Aguardando acesso**, uma atuação é revalidada e ativada antes do redirecionamento para seu destino canônico e duas ou mais abrem a tela de seleção por cards. Antes dessa classificação, um vínculo ministerial exclusivo e inativo leva a **Aguardando aprovação**. Links profundos ficam pendentes da verificação de compatibilidade com a atuação ativa. **Trocar atuação** abre a mesma tela e mantém o usuário autenticado.

### Aprovação pendente — P3.4

O cadastro sem ativação automática termina em uma confirmação pública genérica,
sem nomes, e-mails ou identificadores ministeriais. A página não consulta tenants
por parâmetros de URL. Depois de autenticar, a situação privada só é exibida se
as fontes canônicas de perfil, identidade pessoal e administração identificarem
um único Ministério inativo. Fontes ministeriais conflitantes continuam sem
contexto; nenhum vínculo inativo tem prioridade sobre outro vínculo ativo.

Login, seletor de atuação e espera de permissões distinguem aprovação pendente
de ausência real de atuação. O bloqueio organizacional no decorator de assinatura
também aponta para aprovação, sem alterar a validação comercial. A página
informativa é acessível mesmo sem grupos, evitando ciclos no middleware; essa
orientação não concede autorização. As rotas operacionais conservam seus guards,
e o onboarding operacional não é exibido
enquanto o Ministério estiver inativo. Após aprovação, a página de espera retorna
ao seletor canônico; a atuação é revalidada e ativada pelo fluxo existente.

### Regularização comercial restrita — P3.6

Administração já reconhecida, Ministério ativo, perfil coerente e fontes
ministeriais inequívocas são pré-requisitos para a regularização comercial.
Quando faltar plano efetivo ou a assinatura estiver irregular, o login orienta
esse administrador para billing. A consulta e as ações comerciais podem ocorrer
sem atuação operacional; nenhuma atuação ou permissão é criada por isso.

A exceção está explicitamente limitada aos guards das rotas de assinatura e
portal de cobrança. Uma atuação válida incompatível continua negada; o acesso
normal conserva a atuação Admin Ministério. Aprovação pendente, usuários sem
administração e fontes conflitantes não são convertidos em acesso comercial.

A seleção explícita usa POST com CSRF. O servidor revalida a chave e resolve o destino antes de gravar `contexto_atuacao` na sessão. A sessão de atuação guarda apenas essa chave. Para um papel local, a mesma operação sincroniza `igreja_ativa_id` com a igreja revalidada do contexto. Papéis ministeriais e Membro preservam a escolha de igreja existente. O seletor global permanece disponível.

Ao consultar a atuação ativa, o servidor limpa a chave se ela deixou de ser válida ou se a igreja ativa diverge da igreja do contexto local. A próxima escolha deve ser explícita. A lista inclui somente atuações integradas que o resolver atual considerar elegíveis. Na Demo, a mesma identidade ativa Membro pelo seletor antes de abrir o Portal.

### Entregue na Fase 2C2B-1

Nas chaves integradas, o guard de página avalia primeiro a política canônica e depois restringe a entrada à atuação revalidada. Contextos locais exigem que a igreja da atuação corresponda à igreja ativa. Uma troca global para outra igreja ou para nenhuma igreja invalida imediatamente a atuação local e abre o seletor. As opções do menu associadas às chaves integradas consultam a mesma decisão do backend.

Quando a política canônica aprova a entrada e falta uma atuação válida, a navegação segue para o seletor. Escritas e requisições de API são negadas. A atuação incompatível também é negada. O seletor e as rotas pessoais mantêm seus guards próprios.

### Entregue na Fase 2C2B2-1B — Portal do Membro

O Portal exige a autorização canônica do grupo exato `Membro Comum` e uma atuação Membro válida do mesmo Ministério. A atuação restringe a experiência; não concede autorização a Admin Ministério ou a papéis acumulados. O vínculo direto `Pessoa.usuario` é a identidade principal. O fallback por e-mail é somente compatibilidade: aceita uma única Pessoa sem usuário vinculado e pertencente ao Ministério do contexto. Ambiguidade, vínculo direto com outro usuário ou ausência de identidade segura resultam em Portal reduzido sem dados pessoais; um marcador de sessão impede que a desvinculação recente redirecione a identidade por e-mail.

`Pessoa.igreja` é a igreja pessoal canônica. Igreja ativa administrativa não escolhe os dados do Portal: avisos e eventos usam a igreja da Pessoa, enquanto contribuições, participações, notificações e vínculos pessoais são filtrados pela própria Pessoa/usuário. Atalhos administrativos são ocultados e Secretaria, Financeiro e Centro Ministerial são negados por URL quando a atuação ativa é Membro. A Demo exige a mesma ativação pelo seletor.

### Entregue na Fase 2C2B2-2A — fluxo comum de Transferências

As rotas comuns de Transferências usam a policy canônica `secretaria_transferencias` e exigem atuação compatível. A solicitação restringe a origem à igreja local; listagem, aprovação/recusa e cancelamento limitam os objetos às igrejas correspondentes à atuação. A aprovação revalida a origem atual e grava a mudança de igreja e a transição de status atomicamente. O contexto restringe, mas não concede autorização.

O Django Admin de Transferências e a reconciliação de vínculos locais não fazem parte deste enforcement. A Importação, o Financeiro por objeto/API e as demais rotas ainda não integradas permanecem pendentes.

### Entregue na Fase 2C2B2-3 — Importação de Pessoas

A Importação mantém `secretaria.add_pessoa` e aplica a policy canônica `secretaria_pessoas` antes de restringir o destino pelo contexto. Pastor Local e Secretário Local ficam limitados à igreja da atuação; Admin Ministério pode importar para igrejas do Ministério permitido pela policy. O papel Admin acumulado não amplia uma atuação local. O nome da igreja da planilha é resolvido somente no escopo autorizado pelo servidor.

Um CPF existente em outra igreja não pode ser usado para atualizar ou mover a Pessoa; a operação aponta para o fluxo de Transferências. A atualização dentro da mesma igreja preserva o vínculo `Pessoa.usuario`. Cada linha é processada em transação própria, com continuidade para as demais linhas em caso de erro. Django Admin, reconciliação de vínculos locais, importação por outros canais e enforcement integral das demais rotas permanecem fora deste recorte.

### Administração ministerial — Fase 2C2B2-5A

Os papéis acumulados permanecem associados ao User. Nas superfícies administrativas de Configuração, Contas e Auditoria, a autorização canônica é avaliada antes da atuação compatível; o tenant e o objeto continuam limitados pelos guards e consultas do domínio. Contextos Pastor Local, Secretário Local, Tesoureiro e Membro não permitem escapar para gestão ministerial por um papel Admin acumulado.

Rotas exclusivas de Admin exigem `admin-ministerio`. A gestão de usuários compartilhada pela hierarquia vigente, os detalhes institucionais e a personalização de carteirinhas admitem `secretaria-ministerial` somente quando o guard original autoriza. Tesouraria Ministerial não libera essas administrações não financeiras. O Centro Ministerial mantém sua integração existente.

GET/HEAD navegacional autorizado sem atuação válida abre o seletor; POST é negado sem mutação. APIs administrativas de comparação de permissões e estatísticas de auditoria retornam JSON 403 sem atuação compatível. O helper reutiliza a atuação memoizada do request e não altera `user_can_access_page()`.

Rotas pessoais (perfil próprio, LGPD, solicitações próprias e Meus Departamentos/Hub), catálogo geográfico, troca de igreja e autenticação mantêm seus controles próprios. No Hub de permissões, somente a ramificação administrativa exige atuação Admin. Somente o superuser técnico conserva a exceção de contexto; staff comum não recebe esse bypass. Username e prefixo `demo_` não concedem autorização. O modo Demo deriva do estado explícito `Ministerio.is_demo`, e a atuação ativa deve ser revalidada pelo resolver, independentemente do nome do usuário.

Na página pessoal `meus_dados_lgpd`, a Pessoa deve pertencer ao Ministério do perfil do User. O vínculo direto `Pessoa.usuario` prevalece; vínculo direto inconsistente com o tenant não autoriza fallback. Sem vínculo direto, a compatibilidade por e-mail aceita somente uma candidata do mesmo Ministério, sem User vinculado. Ausência de tenant, e-mail vazio ou ambiguidade deixam a página sem Pessoa associada, sem criar vínculo. Na 5C1, a mesma resolução passa a ser compartilhada pelas exportações pessoais JSON e PDF; a correção original B5A abrangia somente a página.

Na gestão departamental compartilhada, a negação canônica de operações de equipe precede qualquer sincronização. Escritas estruturais exigem atuação compatível e o alvo do POST deve estar no escopo autorizado antes do sincronizador financeiro; operações locais de equipe mantêm seus guards anteriores.

### Pendente nas próximas etapas

A integração ainda não cobre o Django Admin de Transferências, a reconciliação de vínculos locais após transferência ou o enforcement integral das demais rotas operacionais. O Financeiro por objeto/API possui sua integração própria; a gestão administrativa departamental entra no recorte ministerial, sem integrar atuações de equipes locais ou alterar Meus Departamentos/Hub. Pastor Regional, EBD e novos contextos de Eventos, Mídia, Recepção e Departamentos permanecem pendentes. O enforcement completo de Contexto de Atuação não está entregue. [ADR-02 — Contexto de Atuação](../adr/02-Contexto-de-Atuacao.md)

---

### Integração EBD — 2C2B2-5B1

O catálogo integra `superintendente-ebd`, `secretaria-ebd` e `professor-ebd`,
locais por igreja e revalidados no servidor. Superintendente e Secretaria exigem
Group exato, perfil e igreja explicitamente permitida; Professor exige também
Pessoa do usuário, cargo docente ativo e turma canonicamente válida. Os cards
distintos usam dashboard EBD (gerenciais) ou lista de turmas (Professor).

A ativação sincroniza a igreja; sua troca/limpeza invalida a atuação local.
Uma atuação total autoativa no login e múltiplas exigem seleção. Professor com
Admin/Superintendente mantém ambos os papéis canônicos, mas opera somente seu
recorte docente nessa atuação. Secretaria não herda ações exclusivas de
Superintendente. As regras específicas constam em [EBD](06-EBD.md#19-permissões-e-escopo).

A igreja obrigatória da Pessoa e seu vínculo único ao User não foram alterados.
Várias turmas coerentes na mesma igreja produzem uma atuação Professor. Turmas
incompatíveis em outra igreja não geram outro card. Docência oficial entre igrejas
exige arquitetura futura de vínculo explícito. EBD deixa de ser pendência geral
do catálogo; Eventos, Regional, Mídia, Recepção e Departamento continuam fora
desta fase e o enforcement completo não está entregue.

### Equipe de Eventos — 2C2B2-5B2

O catálogo passa a integrar `equipe-eventos:igreja:<id>`, derivado de Group exato,
perfil do User, vínculo explícito de igreja no mesmo Ministério e policy de
Eventos. Há um card por igreja autorizada, com destino à lista de Eventos.
Ativação sincroniza a igreja; troca/limpeza invalida a atuação local. Revogações
são rederivadas no servidor. A seleção segue as regras existentes de uma ou
múltiplas atuações totais.

Sob essa atuação, Admin acumulado não amplia Eventos para outras igrejas nem
permite administração ministerial. A atuação apenas restringe autorização
canônica. EBD permanece intacto e Recepção, Mídia, Regional e Departamento
continuam pendentes. Ver [Eventos](07-Eventos.md#18-permissões-e-segurança).

### Fechamento de segurança transversal — 2C2B2-5C1

Recepção usa `recepcao_visitantes` com autorização canônica de Secretaria/Pastoral
e interseção com as atuações existentes. Impressão de pessoas exige
`secretaria_pessoas` e nega ausência/incompatibilidade de atuação sem navegação.
A Central de Visitação preserva a alternativa canônica entre Acompanhamentos e
Grupos/Casas e exige compatibilidade contextual antes de consultar ou escrever.
Admin e Secretaria ministeriais podem usar essas superfícies quando a policy real
autorizar. Equipe Eventos não herda esse acesso de Pastor/Admin acumulado.

A Home de Comunicação exige sua policy e atuação compatível. No contexto local,
logs, KPIs, configurações, avisos destinados à igreja e aniversariantes são
recortados pela igreja ativa revalidada; dados da automação ministerial não são
carregados nem criados. Logs operacionais também recebem esse recorte. Em atuação
ministerial compatível, o escopo ministerial continua disponível conforme policy.

Configuração global WAHA exige autorização Admin Ministério e atuação Admin
ministerial antes de `get_or_create`. Configuração de automação ministerial exige
atuação Admin/Secretaria ministerial além da policy Comunicação. QR intersecta
Ministério, identidade da igreja e igreja ativa antes de consultar o serviço.
Previews técnicos, QR, health check e exportação de permissões negam contexto
ausente/incompatível sem redirecionar para o seletor.

A Home ministerial e a configuração global autorizadas ainda podem criar seus
recursos de forma idempotente no GET (dívida C). Requisições negadas não criam nem
atualizam esses recursos. Exportações LGPD permanecem pessoais: atuação
administrativa acumulada ou manipulada não substitui a identidade segura do User.

Não há novos tipos Recepção, Mídia ou Regional. Departamento continua derivado,
não ativável e pendente de fechamento próprio. O catálogo e as integrações EBD e
Eventos são preservados. `FULL_CONTEXT_ENFORCEMENT_IMPLEMENTED=False`.

### Departamento pessoal/read-only — 2C2B2-5C2

O contexto existente `departamento:departamento:<id>` passa a ser aceito na
sessão. Ele é derivado de vínculo pessoal ativo em Departamento válido, com
Pessoa, igreja e Ministério coerentes. Cargo e capacidades não concedem acesso
administrativo. Cada vínculo elegível produz card próprio, identificado como
**Pessoal · somente leitura**, com destination parametrizada para seu Hub.

O próprio objeto de contexto fornece os argumentos da URL; destinos anteriores
sem parâmetros são preservados. A ativação guarda somente a chave e mantém a
igreja administrativa atual. A regra de uma atuação total autoativada e múltiplas
atuações selecionáveis também se aplica a Departamento.

O Hub exige a atuação Departamento do alvo e vínculo revalidado. URL direta de
outro Departamento não é autorizada pelo conhecimento do ID nem por outro vínculo
ativo. Revogações invalidam a chave. Admin/Pastor/Secretário acumulados não
permitem administração ou gestão de equipe sob essa atuação; selecionar uma
atuação administrativa legítima preserva a autorização canônica correspondente.
O menu e os atalhos refletem a restrição, com verificação independente no backend.

`DEPARTMENT_CONTEXT_CLOSURE_PENDING=False`. Esta entrega preserva a 5C1 e mantém
`FULL_CONTEXT_ENFORCEMENT_IMPLEMENTED=False`, aguardando auditoria final própria.

### Consumidores finais de contexto e identidade — 2C2B2-5D1

Gestão de equipes restringe operadores locais à atuação Pastor/Secretário Local
e à respectiva igreja, além da policy e do escopo canônico. Um papel acumulado não
autoriza essa gestão sob Eventos, EBD, Membro ou Departamento; parâmetros de igreja
e objetos são revalidados no escopo antes da escrita.

`editar_meu_perfil` e `sincronizar_dados_membro` passam a compartilhar
`_resolver_pessoa_lgpd` com a página LGPD e os exports JSON/PDF. O vínculo direto
com User no tenant prevalece. Vínculo direto em outro tenant bloqueia fallback;
e-mail só resolve candidata única, sem User, no mesmo Ministério. Uma identidade
não resolvida deixa a edição sem Pessoa associada e impede sincronização. A
resolução não cria vínculo nem usa a igreja administrativa como identidade pessoal.

Na gestão de Avisos, atuação local limita objeto e destinatários à própria igreja;
avisos globais e compartilhados exigem atuação ministerial compatível, conforme
policy. As opções do formulário refletem o escopo e o POST é validado no backend.
Os contratos completos permanecem em [Departamentos](05-Departamentos.md) e
[Comunicação](04-Comunicacao.md#7-segurança-e-permissões).

Os 12 tipos, sessão e destinations são preservados, sem mudanças estruturais de
Pessoa. `FULL_CONTEXT_ENFORCEMENT_IMPLEMENTED=False` até o gate final da fase.

### Aposentadoria dos scripts de associação automática

Os quatro scripts legados de associação automática Pessoa/User foram aposentados
e removidos do checkout; o histórico permanece no Git. E-mail, nome e primeiro
resultado de consulta não constituem prova de identidade para associar contas.
Alterações normais passam pelo fluxo administrativo do Admin e pelo serviço
central Pessoa/User. Legado já associado sem histórico exige baseline controlado
em operação separada; nenhuma ferramenta deve criá-lo automaticamente. Esta
aposentadoria não aplica baseline real nem ativa guards globais. Não foi criada
CLI substituta.

### Proteções de escrita Pessoa/Usuário (G2/G3)

Mudanças suportadas de `Pessoa.usuario` passam exclusivamente pelo serviço
central. O QuerySet de Pessoa e do proxy Membro bloqueia update/bulk_update da
associação, bulk_create com User e upsert que inclua o campo. Pessoa.save rejeita
inserção com User e mudança real da projeção, inclusive regravação por instância
stale. Edição comum com associação igual, inclusive legado sem histórico, continua
permitida; update_fields que não grava usuario e campos deferred seguem o Django.

O save guard bloqueia apenas a Pessoa, conservando comparação e gravação na mesma
transação/alias, antes de efeitos de foto. Não adquire locks explícitos de User;
não introduz aquisição explícita de User após Pessoa. O serviço mantém a ordem
Users por PK → Pessoa → vínculo. Para PK explícita
ausente, inserção usa INSERT, sem fallback que possa sobrescrever linha concorrente.
Isso não constitui prova de locking/deadlocks PostgreSQL: faltam testes nesse backend.

A primitiva privada do QuerySet faz compare-and-set por PK e usuario_id esperado,
em alias/transação explícitos, e exige uma linha alterada. Somente o serviço a
chama. O teste arquitetural reconhece writers e referências indevidas à primitiva;
complementa os guards, sem resolver todo fluxo dinâmico/SQL ou criar sandbox Python.
SQL direto e internals privados do ORM não são APIs suportadas de associação.

Os managers `objects`, `_default_manager` e `_base_manager` de Pessoa e Membro
usam o mesmo QuerySet protegido, sem filtrar registros nas leituras.
`Pessoa.usuario` usa `on_delete=PROTECT`: User atualmente associado não pode ser
fisicamente excluído, inclusive no legado sem histórico. O Collector rejeita a
exclusão com `ProtectedError`, sem tentar desfazer a associação por SET_NULL.
Desativar a conta continua permitido e não equivale a desvincular a Pessoa.

A desvinculação usa o serviço central e preserva o histórico. Ela não garante
hard delete posterior: vínculos históricos, autoria e outras FKs PROTECT podem
continuar impedindo a exclusão. User sem referências protegidas pode ser excluído.
Nos Admins global e de auditoria, exclusão individual protegida apresenta orientação
para desativação e para o fluxo próprio de desvinculação. A ação `delete_selected`
de User foi removida desses dois Admins para evitar exclusões parciais em lote.

A migration de opções/base manager e PROTECT não faz baseline ou backfill.
PROTECT é contrato do ORM/Collector, não uma constraint SQL chamada ON DELETE
PROTECT. Baseline real, anonimização/retenção LGPD, restore dedicado e cutover
pastoral permanecem pendentes.

### Carga raw e restore Pessoa/Usuário

A política ativa é `BLOCK_PERSON_USER_RAW`: carga raw
operacional comum de registros Pessoa ou Membro é bloqueada, inclusive quando
`usuario` vier nulo, pois sobrescrever uma Pessoa existente poderia desfazer uma
associação. Novas Pessoas e alterações de associação usam os fluxos suportados e
o serviço central. A barreira suplementar está implementada na G2.

O deserializador Django chama `Model.save_base(..., raw=True)` diretamente e
contorna `Pessoa.save`. O signal conserva como sender o modelo de origem:
`Pessoa` ou o proxy `Membro`. A barreira suplementar de `pre_save(raw=True)`
cobre ambos; não é a defesa principal contra update/bulk/Collector.
Models históricos renderizados por migrations não são os modelos atuais e não
devem receber retroativamente essa política.

Restore integral confiável é operação distinta, com autorização e alvo explícitos,
backup com procedência/integridade verificadas, schema e versão compatíveis,
janela isolada sem writers concorrentes e validação conjunta de User, Pessoa,
histórico, autoria e tenants antes da reabertura. Exige ensaio de recuperação em
ambiente isolado. Não é `loaddata` comum nem uma flag global de bypass. O futuro
procedimento dedicado deverá definir também como tratar snapshots anteriores ao
histórico, sem fabricar revisões ou baseline automaticamente. Nenhum procedimento
de restore novo é implementado na G2.

`converter_dump` converte campos de JSON, consulta/cria TipoPessoa e StatusPessoa,
preserva os demais campos (incluindo `usuario`) e recomenda `loaddata`; não executa
a carga. Sua saída não prova coerência Pessoa/User. Backups JSON existentes usam
serialização/dumpdata e também não são, por si só, um procedimento validado de
restore integral. Recomendações antigas de `loaddata` não autorizam contornar o
contrato ativo; a saída contendo Pessoa/Membro não deve ser carregada por loaddata
operacional. Na auditoria G1
não foram encontradas fixtures serializadas versionadas Pessoa/Membro com User.

### Preparação reutilizável de vínculos de showcase/QA

`contas.services_contextos.preparar_vinculos_contextos` prepara fontes canônicas
para tipos explicitamente solicitados. Recebe User, Igreja, operador explícito da
associação e origem (`BUILDER`, `DEMO`, `QA` ou `LOCAL_SEED`); quando necessário,
recebe também Departamento e operador de equipes autorizado. É infraestrutura de população
administrativa para identidades fictícias dedicadas; não é exposta por view/API.

O serviço não cria cards, não altera resolver/policies, não configura assinatura
ou plano e não depende de nome/prefixo de usuário. Rejeita staff/superuser,
identidade Pessoa em outra igreja, perfil em outro tenant e objetos incompatíveis.
Pessoa é resolvida pelo vínculo único ao User ou indicada explicitamente por PK,
nunca por nome, e-mail ou `.first()`. Uma Pessoa nova nasce sem User e a associação
passa pelo serviço central, com revisão 1 e autoria. Pessoa explicitamente indicada
sem conta pode receber uma nova associação; isso não infere histórico anterior.
Legado já associado sem histórico exige baseline controlado separado e interrompe
a preparação. Histórico divergente também é rejeitado, sem reparo. Reexecução com
projeção e vínculo corrente coerentes não cria outra revisão. Nenhum desses
registros se torna nova fonte de autorização ou reconciliação pastoral.
Docência usa cargo EBD reconhecido, MembroCargo ativo e Turma com fontes coerentes
na mesma igreja. Uma Turma explícita pode ser reutilizada quando pertence à mesma
igreja e ano atual; isso permite rótulos comerciais sem duplicar a docência.
Departamento usa `DepartamentoVinculoService` com operador
canônico explícito, sem conceder permissões através do vínculo.

A operação é atômica, bloqueia os Users relevantes por PK e é idempotente por chaves de domínio.
Duplicidade ambígua é erro; histórico encerrado é preservado. Papéis/vínculos
anteriores não são removidos; preparar subconjunto pode manter outras atuações.
O comando dedicado `popular_contextos_qa_local` converge somente sua identidade
gerenciada para 11 tipos: remove grupos obsoletos do mapeamento canônico e preserva
grupos externos. Não inclui `pastor-local` nem cria responsabilidade pastoral para
o agregador; responsabilidade ativa existente exige revisão explícita.
O resolver real valida a cobertura ao final e qualquer contexto pedido ausente
reverte a preparação. Plano/módulo/policy inadequado é reportado, não contornado.

O comando local e o procedimento de credencial estão em
[Ambientes Local, Demo e Produção](../desenvolvimento/02-Ambientes-Local-Demo-Producao.md).
A preparação QA não modifica a Demo pública; sua integração é descrita abaixo.

Na P2A, os builders Demo e local também preparam `ResponsabilidadePastoral`
sintética pelo serviço canônico: Pessoa pública Demo na igreja da vitrine,
com autoria do proprietário técnico, e `pastor_local_teste` na congregação local,
com autoria de `admin_ministerio_local`. A mesma Pessoa vigente resulta em no-op;
outra Pessoa vigente aborta a preparação, sem encerramento ou substituição.
O agregador QA não recebe responsabilidade pastoral. São fatos do dataset
fictício, não evidência pastoral operacional. Resolver, policies e fallback
permanecem inalterados; aplicação persistente e reconciliações são etapas separadas.

### Demo unificada: mesma atuação, mesmo User

A Demo separa três identidades. `acesso_demonstracao` é o visitante público.
`gereigreja_demo_owner` é o proprietário estrutural exclusivo do tenant, ativo,
não-staff, não-superuser, com senha inutilizável e sem Groups/permissões extras.
Sua propriedade em `Ministerio.administrador_principal` produz naturalmente
uma atuação Admin Ministério pelo resolver existente; ela não é oferecida ao
visitante nem usada pela entrada pública. Não possui Pessoa ou PerfilUsuario.
`admin_demo` permanece como identidade histórica inativa e sem staff.

A entrada pública autentica exclusivamente `acesso_demonstracao`, identidade
normal ativa, não-staff e não-superuser, com senha inutilizável. Essa autenticação
é pública e dedicada à vitrine; não depende de credencial compartilhada nem aceita
um username ou perfil fornecido pelo visitante. Ausência/inconsistência da fixture
produz indisponibilidade controlada, sem provisionamento durante o login.

O provisionamento cria ou reutiliza essa identidade com o contrato
`is_active=True`, `is_staff=False`, `is_superuser=False` e
`has_usable_password() == False`. A senha inutilizável é invariante também na
reutilização: qualquer senha utilizável é normalizada pelo serviço canônico,
preservando o mesmo User, PK, vínculos e contextos. Repetir a preparação mantém
a senha já inutilizável, sem criar outra identidade.

A Demo não possui mais catálogo paralelo de perfis no fluxo principal. Os cards
são derivados pelo resolver oficial, renderizados no template real e ativados
pela sessão real. Trocar atuação não troca User. `demo.services` apenas integra
o builder compartilhado à população, sem criar um segundo builder/resolver.

Oito tipos compõem a vitrine: Admin Ministério, Pastor Local, Secretário Local,
Tesoureiro, Equipe Eventos, Superintendente EBD, Professor EBD e Membro.
Secretaria/Tesouraria ministeriais e Secretaria EBD ficam fora desta apresentação
por sobreposição de perspectivas; não foram removidas do catálogo. O Hub pessoal
de Departamento, somente leitura, permanece no QA; a vitrine mostra a estrutura
departamental pela gestão ministerial. Regional, Recepção e Mídia não são inventados
como contextos. O agregador QA cobre 11 tipos; `pastor_local_teste` cobre
`pastor-local`, mantendo 12 tipos na união do ambiente.

Modo Demo é identificado por `ministerio.is_demo`, com restrições adicionais,
sem dispensar contexto ou policy. Neutralizações de e-mail/WhatsApp permanecem;
cobrança, reconciliação Stripe e portal de pagamento são bloqueados antes da rede.
O reset público exige POST/CSRF, tenant Demo e atuação Admin efetivamente autorizada;
usa os comandos no mesmo settings, limita o reset ao tenant e retorna ao seletor.

As URLs históricas de dashboard/troca levam ao seletor, sem autenticar perfis.
Os Users antigos são preservados para histórico. Os 13 candidatos desativados
na Fase 4 não são reativados pela população. A preparação estrutural transfere
somente a propriedade atual de `admin_demo` ou da antiga identidade pública para
`gereigreja_demo_owner` e mantém `admin_demo` inativo e sem staff. Proprietário
desconhecido, vínculo com outro tenant ou colisão da identidade técnica abortam
a transação; não há conversão silenciosa de contas. `demo_membro` não é alterado.
Username não concede autorização: não há exceção por prefixo `demo_` em guards,
consultas, seletor ou apresentação. O admin.site é bloqueado pelo tenant Demo,
inclusive para nomes neutros; usuários de tenants normais não são bloqueados pelo nome.
Headers mostram o contexto ativo; resumos de cargos acumulados conservam sua
semântica própria.

As rotas técnicas separadas do admin.site continuam sujeitas a seus guards staff.
O proprietário técnico não é staff e o administrador histórico está inativo;
nenhum deles pode operar essas rotas. Não houve mudança desses guards.

Dívida restante: política de retenção de logs e vínculos, sem exclusão automática.
Somente a FK de propriedade atual é transferida; autoria e responsabilidade
históricas não são reescritas. `admin_demo` conserva a autoria de um aviso e a
responsabilidade de três eventos no SQLite local auditado. `demo_membro` conserva Pessoa 1, um histórico de
status e três participações em eventos. Os demais conservam perfis, notificações,
validações de imagens e registros de auditoria. Esses dados impedem concluir que
exclusão é segura; uma revisão futura deve inventariar novamente o banco alvo.

### Fonte de domínio pastoral — Fase 1 aditiva

`secretaria.ResponsabilidadePastoral` registra historicamente a Pessoa diretamente responsável por uma Igreja, inclusive sem User, com no máximo um vínculo vigente (`data_fim IS NULL`) por Igreja. A entidade ainda não é consumida pelo resolver nem pela autorização: Groups, policies e Contexto de Atuação mantêm o comportamento vigente. Não há backfill ou sincronização dos textos legados. A transição e os limites estão no [ADR-03 — Responsabilidade pastoral direta](../adr/03-Responsabilidade-Pastoral-Direta.md).

# 7. Grupos de Permissão

Grupos representam papéis de autorização do sistema.

A documentação atual registra como grupos oficiais:

- Admin Ministerio;
- Secretaria Ministerial;
- Tesouraria Ministerial;
- Pastor Regional;
- Pastor Local;
- Secretario Local;
- Tesoureiro;
- Superintendente EBD;
- Equipe de Eventos;
- Equipe de Mídia;
- Equipe de Recepção;
- Professores EBD;
- Secretaria EBD;
- Membro Comum.

Os nomes dos grupos devem permanecer consistentes com as constantes centrais do sistema.

---

# 8. Hierarquia de Grupos

A documentação técnica atual mantém uma hierarquia ordenada de grupos.

Essa hierarquia permite responder perguntas como:

```text
Este usuário possui nível igual ou superior ao papel exigido?
```

A hierarquia não deve ser reimplementada manualmente em cada módulo.

A política central de autorização é a fonte de verdade técnica.

---

# 9. Cargos e Permissões

Cargo representa função ministerial ou operacional.

Exemplos documentados:

- Secretário Local;
- Tesoureiro;
- Líder de Grupo.

Um cargo pode possuir um grupo de permissão associado.

Quando isso ocorre, ocupantes ativos do cargo podem receber o grupo correspondente.

Cargo sem grupo também é válido, funcionando apenas como registro organizacional.

---

# 10. Grupos Efetivos

A documentação operacional registra a seguinte regra:

```text
grupos efetivos
=
grupos vindos de cargos ativos
+
grupos manuais administrativos
```

Essa composição existe para evitar que a sincronização de cargos apague permissões concedidas administrativamente.

Portanto, uma origem de grupo não deve sobrescrever indiscriminadamente a outra.

---

# 11. Vínculo entre Cargo e Usuário

O fluxo documentado é:

```text
Pessoa/Membro
   ↓
Ocupante de cargo
   ↓
Cargo possui grupo?
   ├── Não → apenas vínculo funcional
   └── Sim → grupo aplicado ao usuário associado
```

Ao encerrar um vínculo:

- o vínculo se torna histórico;
- o grupo derivado daquele cargo pode ser removido;
- o grupo deve permanecer se outro cargo ativo ainda justificar o mesmo acesso.

Ao editar o grupo de um cargo, os grupos efetivos dos usuários impactados devem ser recalculados.

---

# 12. Escopo Hierárquico

O módulo de cargos possui escopo hierárquico documentado.

Regras atuais registradas:

## Admin Ministério

Pode visualizar e gerenciar todos os cargos.

## Pastor Regional

Pode gerenciar cargos de Pastor Regional para baixo na hierarquia.

## Pastor Local

Pode gerenciar cargos de Pastor Local para baixo.

## Outros perfis

Não possuem acesso a essa gestão, salvo regra posterior explicitamente documentada.

Esse escopo evita que um perfil local administre papéis hierarquicamente superiores.

---

# 13. Page Access

O projeto utiliza política centralizada de acesso por página.

A documentação registra o padrão:

```text
@page_access_required("<chave>")
```

com regras mantidas em:

```text
contas/page_permissions.py
```

Funcionalmente, isso significa que:

- acesso não deve ser decidido por template;
- visibilidade do menu não é autorização;
- cada página protegida deve usar a regra central vigente;
- módulos não devem duplicar regras arbitrárias de grupos.

---

# 14. Superusuário

Há uma nuance importante na documentação atual:

em páginas protegidas via `page_access_required`, não existe bypass automático universal apenas por `is_superuser`.

Se uma tela exigir comportamento especial de superusuário, isso deve estar explicitamente implementado.

Portanto:

```text
is_superuser
≠
bypass implícito de toda regra de page access
```

Essa regra deve ser validada conforme a política técnica vigente sempre que houver mudança no framework de autorização.

---

# 15. Usuário Comum

O grupo `Membro Comum` representa o nível mais baixo da hierarquia documentada.

Usuário comum não deve receber acesso administrativo apenas por estar autenticado.

O acesso funcional deve depender da matriz de permissões aplicável.

---

# 16. Autenticação e Autorização

Autenticação responde:

```text
Quem é o usuário?
```

Autorização responde:

```text
O que esse usuário pode fazer neste contexto?
```

O domínio Usuários depende das duas, mas suas regras técnicas pertencem ao GAF e ao GSF.

Este documento registra apenas o comportamento funcional esperado.

---

# 17. Multi-Tenancy

Permissão não deve ser avaliada sem considerar tenant.

Toda operação de usuário deve preservar:

- igreja ativa;
- escopo do papel;
- escopo do objeto;
- vínculos válidos.

Um usuário com papel elevado em uma igreja não deve receber automaticamente o mesmo alcance em outra igreja.

---

# 18. Gestão de Usuários

A documentação auditada contém material de evolução de usuários e permissões, mas não oferece uma especificação única e atual de todas as telas de gestão.

Por isso, este documento não inventa CRUD, campos ou estados não confirmados.

Funcionalmente, a gestão deve garantir:

- associação correta a pessoa;
- associação correta à igreja;
- situação ativa;
- grupos corretos;
- ausência de escalonamento indevido;
- consistência com cargos;
- rastreabilidade de mudanças relevantes.

---

# 19. Ativação, Desativação e Histórico

Usuário inativo não deve continuar operando áreas protegidas.

Quando cargo é encerrado, o histórico funcional deve ser preservado.

A documentação de cargos enfatiza encerramento do vínculo em vez de apagar histórico.

A mesma filosofia deve orientar a gestão de identidades quando houver necessidade de preservar rastreabilidade.

---

# 20. Segurança e Privacidade

Usuários são parte crítica da superfície de segurança.

O domínio deve seguir:

- GAF;
- GSF;
- menor privilégio;
- controle de acesso;
- isolamento multi-tenant;
- proteção de dados;
- auditoria.

Cuidados obrigatórios incluem:

- não confiar em menu oculto;
- não confiar apenas em grupo enviado pela interface;
- não conceder acesso por cargo sem política explícita;
- evitar escalonamento de privilégio;
- preservar escopo hierárquico;
- proteger alterações administrativas.

---

# 21. Auditoria

Mudanças críticas de acesso devem ser auditáveis quando aplicável.

Exemplos:

- adição/removação de grupo;
- alteração de cargo com grupo;
- vínculo ou encerramento de ocupante;
- ativação/desativação de usuário;
- mudança relevante de escopo;
- concessão administrativa manual.

A auditoria específica deve seguir os padrões gerais do GSF.

---

# 22. Testes e Qualidade

A documentação atual recomenda testar pelo menos:

- superusuário;
- staff sem grupo;
- staff com grupo correto;
- staff com grupo incorreto;
- usuário comum.

Também existem testes específicos de autorização de cargos.

Testes devem verificar:

- page access;
- escopo hierárquico;
- igreja correta;
- grupos derivados de cargos;
- coexistência com grupos manuais;
- remoção segura após encerramento;
- acesso direto por URL.

---

# 23. Integrações com Outros Domínios

## Secretaria

É onde atualmente está documentada a gestão de cargos e ocupantes.

## Membros

Pessoa/Membro pode estar associado a um usuário e ocupar cargos.

## Financeiro

Tesoureiro e grupos financeiros influenciam acesso, mas autorização financeira deve continuar pertencendo ao domínio Financeiro.

## EBD

Professores, Secretaria EBD e Superintendência possuem papéis específicos.

## Eventos e Comunicação

Equipes podem receber acesso através dos grupos correspondentes.

## Configurações

Contexto de igreja e estruturas organizacionais podem afetar o escopo do usuário.

---

# 24. Documentação de Usuário Final

A pasta `docs/usuario/` contém materiais como:

- manual geral;
- guias de melhorias;
- guia de EBD;
- documentação de IgrejaUser;
- assinatura e planos.

Esses documentos explicam o sistema para quem o utiliza.

Eles não devem ser confundidos com esta especificação funcional do domínio Usuários.

---

# 25. Pontos a Validar

A auditoria identificou pontos que precisam ser confirmados no código atual antes de expansão normativa:

1. fluxo atual de criação de usuário;
2. relação exata entre Pessoa e User;
3. regras atuais de convite/onboarding;
4. recuperação e troca de credenciais;
5. política atual de ativação/desativação;
6. regras de remoção de usuário;
7. escopo de Admin Django versus painel web;
8. sincronização completa entre cargos e grupos;
9. comportamento atual de superusuário em todas as page keys;
10. existência de MFA ou outros fatores de autenticação.

Esses tópicos pertencem parcialmente ao GAF e não justificam duplicação automática neste documento.

---

# 26. Documentos Relacionados

## Funcionais

- `docs/apps/README.md`
- `docs/apps/01-Membros.md`
- `docs/apps/02-Secretaria.md`

## Permissões e cargos

- `docs/sistema/HIERARQUIA_PERMISSOES.md`
- `docs/sistema/CARGOS_USUARIOS.md`
- `docs/sistema/CARGOS_SISTEMA.md`
- `docs/sistema/DOCUMENTACAO_PADRAO_GRUPOS.md`

## Frameworks e segurança

- `docs/frameworks/02-GAF-GereIgreja-Authentication-Framework.md`
- `docs/frameworks/03-GSF-GereIgreja-Security-Framework.md`
- `docs/seguranca/04-Autorizacao-e-Controle-de-Acesso.md`
- `docs/seguranca/05-Seguranca-Multi-Tenant.md`

## Usuário final

- `docs/usuario/README.md`
- `docs/usuario/USUARIO_MANUAL.md`
- `docs/usuario/README_IGREJA_USER.md`
- `docs/usuario/MELHORIAS_USUARIOS_v1.7.2.md`
- `docs/usuario/MELHORIAS_USUARIOS_v1.8.0_a_v1.8.67.md`
- `docs/usuario/MELHORIAS_USUARIOS_v1.8.75.md`

---

# 27. Princípios Finais

O domínio Usuários deve preservar a diferença entre:

```text
Pessoa
+
Usuário
+
Igreja
+
Cargo
+
Grupo
+
Permissão
```

Nenhum desses conceitos deve ser usado como substituto informal de outro.

O acesso efetivo deve resultar de política centralizada, contexto correto e menor privilégio.

---

# 28. Status

**Pasta:** `docs/apps/`

**Arquivo:** `09-Usuarios.md`

**Documento:** `APP-09`

**Versão:** `1.4`

**Status:** **OFICIAL**

A lacuna documental foi confirmada em `docs/apps/`.

Este documento consolida o domínio funcional de Usuários sem duplicar o GAF, o GSF ou os manuais destinados ao usuário final.
