# Ambientes do GereIgreja — Local, Demo e Produção

Data: Setembro de 2026  
Status: CANÔNICO PARA DESENVOLVIMENTO E OPERAÇÃO

## 1. Objetivo

O GereIgreja deve ser entendido e operado a partir de três contextos:

```text
LOCAL
DEMO
PRODUÇÃO
```

Regra central:

```text
LOCAL      → desenvolver e testar
DEMO       → demonstrar o produto
PRODUÇÃO   → operar igrejas reais
```

A Demo não substitui o ambiente local de desenvolvimento, e Produção nunca deve ser usada como laboratório.

## 2. Visão geral

| Contexto | Finalidade principal | Dados | Pode experimentar? |
|---|---|---|---|
| LOCAL | Desenvolvimento, testes, permissões, migrations e validação funcional | Fictícios | Sim |
| DEMO | Demonstração do produto | Controlados de demonstração | Não como ambiente de desenvolvimento |
| PRODUÇÃO | Operação real das igrejas clientes | Reais | Não |

## 3. LOCAL

O ambiente Local é o ambiente de desenvolvimento.

Endereço típico:

```text
http://127.0.0.1:8000
```

Configuração esperada:

```text
core.settings_local
```

Banco local esperado:

```text
C:\Gereigreja\db.sqlite3
```

O desenvolvimento normal deve ocorrer neste ambiente.

Finalidades:

```text
desenvolver funcionalidades
testar permissões
testar regras de negócio
validar migrations
executar testes automatizados
fazer testes visuais
criar e apagar dados fictícios
testar diferentes perfis de usuário
validar fluxos multi-tenant
```

Deve existir apenas um banco SQLite local para o desenvolvimento normal. Evitar múltiplos bancos por perfil de usuário.

Estrutura fictícia recomendada:

```text
MINISTÉRIO TESTE LOCAL

├── Igreja Sede Local
├── Regional Teste
└── Congregação Teste
```

Usuários funcionais previsíveis:

```text
admin_ministerio_local
pastor_local
secretario_local
tesoureiro_local
membro_local
multi_funcao_local
```

Um usuário técnico como `admin_local` pode existir para administração técnica local, mas não deve ser usado como referência para testes funcionais, porque:

```text
superuser Django
≠
papel funcional real do GereIgreja
```

A direção recomendada é possuir um único comando de preparação:

```powershell
python manage.py popular_ambiente_local --settings=core.settings_local
```

Esse comando deve preparar ou atualizar o Ministério fictício, igrejas, usuários, grupos, vínculos, permissões e dados mínimos. Deve ser idempotente sempre que possível.

O ambiente Local deve possuir sinalização visual explícita, por exemplo:

```text
🧪 LOCAL — dados fictícios
```

### QA local: 11 contextos agregados e Pastor Local dedicado

Após preparar o cenário local, execute no checkout principal:

```powershell
python manage.py popular_contextos_qa_local --settings=core.settings_local
```

O comando valida o settings e o caminho do SQLite antes de escrever. Reutiliza
o Ministério local fictício, a Congregação e o Departamento de Assistência Social
existentes, além do operador `pastor_local_teste`. Não executa `popular_demo`,
`reset_demo`, migrations ou preparação implícita do cenário ausente.

Cria `qa_contextos_local`, ativo, não-staff e não-superuser. Na primeira execução
solicita uma senha exclusivamente local por `getpass`, sem eco ou argumento CLI.
Reexecuções preservam a senha e não duplicam vínculos. Para definir outra senha:

```powershell
python manage.py changepassword qa_contextos_local --settings=core.settings_local
```

O builder compartilhado é `contas.services_contextos.preparar_vinculos_contextos`.
Ele não modifica planos/assinaturas: os módulos e as policies reais devem permitir
os contextos solicitados. Erros de escopo ou cobertura revertem a transação.
As associações Pessoa/User passam pelo serviço central, com autoria explícita:
`gereigreja_demo_owner` na Demo, `pastor_local_teste` no QA e
`admin_ministerio_local` em todo o seed local. As origens são respectivamente
`DEMO`, `QA` e `LOCAL_SEED`. Legado já associado sem histórico interrompe a
preparação; esses comandos não executam baseline nem fabricam continuidade.
O baseline real permanece uma operação futura controlada, após migração dos
writers, preparação dos guards e definição da janela operacional.
O comando exige exatamente 11 contextos agregados, derivados pelo resolver oficial,
sem `pastor-local`. O papel pastoral é exercitado por `pastor_local_teste`;
a união das duas identidades cobre os 12 tipos do ambiente. O rerun do QA remove
o grupo pastoral obsoleto apenas da identidade gerenciada, preservando grupos
externos ao mapeamento canônico. Responsabilidade pastoral ativa no agregador
interrompe a preparação para revisão; não é encerrada automaticamente.
O login normal leva ao seletor e ao template reais, sem interface exclusiva de QA.

A identidade tem uma única Pessoa/Igreja; docência cross-church não é simulada.
Este usuário complementa os usuários mínimos dos testes de autorização, sem
substituí-los. O integrador Demo reutiliza o builder com outro User,
tenant e subconjunto solicitado, sem compartilhar credenciais ou registro físico.
O fluxo público da Demo não é alterado por esta preparação local.

Os builders Demo e local preparam responsabilidade pastoral sintética pelo serviço
canônico: Pessoa da identidade pública na igreja Demo e Pessoa de
`pastor_local_teste` na congregação local, respectivamente. A autoria é do
proprietário técnico Demo ou de `admin_ministerio_local`. Sem responsabilidade
vigente, criam; mesma Pessoa vigente resulta em no-op; outra Pessoa vigente
interrompe toda a preparação, sem substituir ou encerrar a decisão existente.
Esses registros descrevem dados fictícios, não responsabilidade operacional real.
A P2A altera somente preparação e testes; não aplica esses builders ao banco
persistente, não reconcilia identidades/igrejas e não altera autorização ou fallback.

## 4. DEMO

A Demo é um contexto de demonstração do produto.

Ela pode utilizar a mesma aplicação publicada utilizada pela Produção, mas deve ser tratada como um tenant especial de demonstração.

Conceitualmente:

```text
Aplicação publicada
├── tenants reais
└── tenant Demonstração
```

A Demo existe para:

```text
apresentar funcionalidades
permitir avaliação comercial
simular experiência do produto
mostrar fluxos controlados
```

Ela não deve ser usada para:

```text
testar código novo
experimentar migrations
validar permissões em desenvolvimento
executar testes destrutivos
substituir o SQLite local
```

A Demo acompanha o deploy da aplicação publicada, mas não vira uma etapa de desenvolvimento.

Ela deve possuir proteções específicas para integrações externas como WhatsApp, e-mail, webhooks, notificações e terceiros.

A identificação visual deve ser própria, por exemplo:

```text
🎯 Ambiente de Demonstração
```

### Identidade e população da vitrine

O fluxo principal usa somente `acesso_demonstracao`, sem prefixo `demo_`, sem staff
ou superuser e sem senha compartilhada. A entrada pública é um POST protegido por
CSRF, seguido do seletor `contas:contexto_atuacao`; seleção de card preserva o User.
Template, resolver, sessão e guards são os mesmos dos usuários normais.

O comando oficial `popular_demo` usa o builder compartilhado de vínculos para os
oito tipos comerciais descritos em [Usuários](../apps/09-Usuarios.md). Reexecução
reutiliza User/Pessoa/Turma e vínculos, sem duplicar fixtures por datas aleatórias.
O serviço canônico garante senha inutilizável para `acesso_demonstracao` tanto na
criação quanto na reutilização: normaliza senha utilizável preexistente sem trocar
User ou PK. O contrato completo da identidade está no documento de Usuários.
Dados ambíguos preexistentes são reportados, não escolhidos com `.first()` nem
apagados. Os perfis antigos ainda são preservados pela população para histórico e
rollback, mas não alimentam os cards ou o login principal.

Os rótulos comerciais da fixture são fixos: Igreja Esperança e comunidades
nomeadas, membros fictícios com nomes plausíveis, Caixa de Contribuições, descrições
operacionais e eventos sem sufixos técnicos. A docência usa Classe Bereanos e
Turma Adultos — Estudo Bíblico. O builder pode receber uma Turma canônica explícita;
o integrador Demo reutiliza a turma vinculada do ano atual, sem alterar o resolver.
Se houver mais de uma candidata, a operação falha sem escolher arbitrariamente.

A reexecução reconhece os rótulos antigos da fixture e os renomeia no mesmo PK,
sem alterar FKs, valores, datas financeiras ou saldos. Nomes de Classe/Turma já
personalizados são preservados; colisões de rótulos são reportadas. Não executa
reset nem reescreve registros históricos de auditoria. O QA mantém nomes técnicos
quando apropriados para testes, sem contaminar a apresentação pública da Demo.
A conta padrão `Caixa Principal`, criada pelo signal de Igreja, permanece separada
da conta com lançamentos da fixture. A renomeação não mescla contas nem saldos.

Operação local explícita:

```powershell
python manage.py popular_demo --settings=core.settings_local
python manage.py reset_demo --ministerio-id <id-demo> --settings=core.settings_local
python manage.py popular_demo --ministerio-id <id-demo> --settings=core.settings_local
```

O reset preserva estrutura e identidade. Repopulação restaura vínculos esperados;
o parâmetro de tenant rejeita divergência da vitrine oficial. O reset da interface
usa POST/CSRF e autorização/contexto Admin, sem subprocesso com settings ambíguo.
Nunca executar esses comandos contra banco remoto por inferência.

E-mail e WhatsApp continuam neutralizados pelo tenant Demo. Cobrança Stripe é
bloqueada. O banner acompanha `ministerio.is_demo`; isso não concede permissões.
Na Fase 3 foram removidos os helpers/templates dos 13 perfis e as exceções por
prefixo de username. Modo Demo é propriedade do tenant, não do nome do usuário.
`popular_demo` prepara duas identidades distintas: `gereigreja_demo_owner` assume
`Ministerio.administrador_principal`; `acesso_demonstracao` mantém os oito
contextos públicos e a responsabilidade por novas fixtures de eventos.
O proprietário é ativo, não-staff, não-superuser, com senha inutilizável,
sem Groups/permissões extras, Pessoa ou PerfilUsuario. O resolver pode derivar
seu Admin Ministério pela propriedade; isso não o torna identidade de visita.
Nenhum formulário público escolhe esse User.

Instalações novas já nascem com esse proprietário. Nas existentes, somente os
proprietários reconhecidos `admin_demo` ou `acesso_demonstracao` são substituídos,
sem migrar autoria ou responsabilidade histórica. `admin_demo` é mantido inativo
e sem staff; os outros 13 legados não são reativados e `demo_membro` não é alterado.
Colisões de identidade, Groups/permissões inesperados ou vínculos com outro tenant
abortam a preparação atomicamente. A repetição reutiliza os mesmos Users e PKs.
Reset seguido de repopulação restaura proprietário e visitante no banco isolado.

As URLs históricas de dashboard e troca de perfil redirecionam visitantes para a
entrada pública e usuários autenticados para o seletor real, ignorando parâmetros
de identidade. Não existe um segundo login por perfil.

A aplicação ao SQLite local exige backup físico externo com SHA-256 idêntico
antes de criar o proprietário, transferir a FK atual e retirar as flags ativa/staff
do administrador histórico. Nenhuma migration de schema é necessária.
Exclusão de usuários e migração de FKs históricas não fazem parte dessa operação.
O inventário de vínculos e as regras de retenção estão em [Usuários](../apps/09-Usuarios.md).
Não executar reset destrutivo no SQLite local para validar essa limpeza.

## 5. PRODUÇÃO

Produção é o ambiente onde operam igrejas reais e usuários finais reais.

Regra:

```text
Produção não é ambiente de teste.
```

Não usar Produção para:

```text
experimentar funcionalidade
criar dados aleatórios de teste
apagar dados para verificar comportamento
testar permissões informalmente
rodar comandos de teste
testar migrations manualmente
usar contas reais como laboratório
```

Após deploy, podem ser executados apenas smoke tests pequenos e controlados, por exemplo:

```text
aplicação abre?
login funciona?
dashboard abre?
rotas principais respondem?
usuário autorizado entra no Financeiro?
não existem erros HTTP 500 evidentes?
```

## 6. Fluxo oficial

```text
CÓDIGO
  ↓
LOCAL — 127.0.0.1
  ↓
testes automatizados
  ↓
teste funcional/visual local
  ↓
commit
  ↓
revisão de release
  ↓
deploy
  ↓
PRODUÇÃO
  ↓
smoke test mínimo
```

A Demo acompanha a aplicação publicada:

```text
                     ┌──────────── DEMO
                     │
CÓDIGO → LOCAL → DEPLOY
                     │
                     └──────────── PRODUÇÃO
```

## 7. Regra mental simplificada

Se aparece `127.0.0.1`:

```text
LOCAL
→ pode testar
→ dados fictícios
→ pode quebrar
```

Se está no contexto Demo:

```text
DEMO
→ demonstrar
→ não desenvolver
→ comportamento controlado
```

Se é GereIgreja publicado com conta real:

```text
PRODUÇÃO
→ dados reais
→ não experimentar
```

## 8. Ambiente ≠ tenant

Um ponto importante:

```text
ambiente
≠
tenant
```

LOCAL e Produção são ambientes distintos.

Demo, quando hospedada junto da aplicação publicada, é um tenant especial dentro do ambiente publicado.

Portanto:

```text
LOCAL
→ ambiente de desenvolvimento

PRODUÇÃO
→ ambiente publicado

DEMO
→ tenant especial de demonstração no ambiente publicado
```

## 9. Segurança

LOCAL:

```text
usar core.settings_local
usar SQLite local
usar dados fictícios
não conectar banco remoto
não usar credenciais de produção
```

DEMO:

```text
dados controlados
integrações potencialmente neutralizadas
não usar como laboratório
não presumir que teste em Demo valida Produção
```

PRODUÇÃO:

```text
dados reais
sem experimentação
sem comandos destrutivos improvisados
sem migrations manuais fora do processo de release
somente smoke tests controlados após deploy
```

## 10. Relação com permissões

Testes de autorização devem ocorrer prioritariamente no ambiente Local.

Exemplo:

```text
tesoureiro_local
→ validar Tesouraria

admin_ministerio_local
→ validar administração ministerial

secretario_local
→ validar Secretaria

multi_funcao_local
→ validar múltiplos grupos/funções
```

Isso permite reproduzir papéis reais sem depender de `is_superuser`.

## 11. Relação com migrations

A política operacional deve continuar respeitando:

```text
desenvolvimento local normal
→ core.settings_local

testes automatizados
→ core.settings_test

testes reais de migrations
→ core.settings_test_migrations
```

Produção não deve ser utilizada para experimentar migrations.

## 12. Estado desejado

O projeto deve evoluir para possuir:

```text
1. um único SQLite local;
2. um único Ministério fictício local;
3. um conjunto pequeno de usuários funcionais previsíveis;
4. um comando único de preparação do ambiente local;
5. identificação visual explícita de LOCAL;
6. identificação visual explícita de DEMO;
7. nenhuma conexão acidental do desenvolvimento local com Produção;
8. smoke tests mínimos e controlados após deploy.
```

## 13. Responsabilidade documental

Este documento define os três contextos operacionais do GereIgreja.

Documentos específicos podem detalhar:

```text
desenvolvimento local
→ docs/desenvolvimento/

deploy e release
→ docs/deploy/ e docs/release-notes/

operações
→ docs/operacoes/

segurança
→ docs/seguranca/
```

Esses documentos não devem redefinir de forma incompatível os conceitos de LOCAL, DEMO e PRODUÇÃO estabelecidos aqui.

## 14. Resumo normativo

```text
LOCAL
= desenvolver e testar com dados fictícios.

DEMO
= demonstrar a aplicação publicada com controles próprios.

PRODUÇÃO
= operar dados reais sem experimentação.
```

Regra final:

```text
Desenvolver no LOCAL.
Demonstrar na DEMO.
Operar na PRODUÇÃO.
```
