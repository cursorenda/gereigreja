# Varredura ? Cadastro e Primeiro Acesso como Sede

Pasta: `docs/produto/`
Arquivo: `VARREDURA-ONBOARDING-SEDE.md`
Status: Diagn?stico / documenta??o (sem implementa??o)
Data: 2026-12-11
Base: c?digo local `C:\Gereigreja` (v1.16.1, `da866cf`) + varredura local de teste
Ambiente de varredura: servidor local `http://127.0.0.1:8765` com `core.settings_local` (SQLite local, sem `.env`, sem banco remoto). Conta sint?tica criada no SQLite local: `sede.teste.local@gereigreja.local` / minist?rio ?Minist?rio Vida Plena? / igreja ?Igreja Vida Plena Sede? (tipo `sede`, S?o Paulo/SP). Complemento de comportamento p?s-login confirmado por inspe??o de c?digo e por teste controlado com `core.settings_test`.

## Refer?ncias

- `docs/produto/ESPECIFICACAO-ONBOARDING-IGREJA-INDEPENDENTE.md` (varredura Independente, achados 1?46 / P+1?P+10)
- `docs/produto/ANALISE_ONBOARDING_DELEGACAO_PASTORAL.md`
- `docs/sistema/ASSISTENTE_ONBOARDING.md`
- `docs/sistema/ONBOARDING_PERMISSOES.md`
- `contas/forms.py` (`RegistroForm`)
- `contas/views.py` (`registrar_usuario_e_org`)
- `configuracao/signals.py` (`criar_igreja_para_novo_ministerio`)
- `configuracao/views.py` (`adicionar_igreja`, `editar_igreja_config`, `lista_igrejas`)
- `configuracao/forms.py` (`IgrejaForm` / `IgrejaEditForm`)
- `configuracao/models.py` (`Plano.limite_igrejas`, `Igreja.tipo_igreja`)
- `contas/contexto_atuacao*.py` (resolu??o de contexto)

## 1) Cadastro escolhendo Sede

### Observado (UI local)

| Etapa | O que o fluxo pediu | O que apareceu |
|---|---|---|
| 1. Conta | Nome, sobrenome, e-mail/login, senha, confirmar senha | Wizard ?Etapa 1 de 3 ? Sua conta?. Sem diferen?a entre Sede e Independente. |
| 2. Minist?rio | ?Nome do Minist?rio? (1 campo) | ?Etapa 2 de 3 ? Minist?rio?. Texto: ?Como a sua organiza??o ? conhecida?? + hint ?O Minist?rio re?ne sua organiza??o. A primeira igreja pode ter outro nome.? |
| 3. Primeira igreja | Nome da primeira igreja, Tipo da Igreja, Estado, Cidade, aceite LGPD | ?Etapa 3 de 3 ? Primeira igreja?. Texto: ?Informe os dados reais da sua sede ou igreja independente no Brasil. Todos os campos s?o obrigat?rios.? Tipo: `Selecione / Sede / Independente`. |
| Envio (Sede) | ? | Cadastro conclu?do; no ambiente local sem plano pioneiro eleg?vel, caiu em **?Cadastro recebido / aguardando aprova??o?** (n?o entrou no painel). |

### Respostas diretas

- **Quando pede nome do minist?rio e da igreja?** Sempre em duas etapas separadas: Etapa 2 = ?Nome do Minist?rio?; Etapa 3 = ?Nome da primeira Igreja?. Isso ocorre antes da escolha ter efeito pr?tico al?m do campo Tipo.
- **Como explica a diferen?a?** Explica??o m?nima e gen?rica. Etapa 2 s? diz que o minist?rio re?ne a organiza??o e que a primeira igreja pode ter outro nome. Etapa 3 cita ?sede ou igreja independente?, mas n?o explica que Sede implica igreja principal de rede (com possibilidade futura de congrega??es) nem diferencia ?Sede (tipo da igreja)? de ?Rede (estrutura)?.
- **Permite concluir sem criar outra unidade?** **Sim.** O cadastro cria apenas 1 igreja. Observado no SQLite local: ap?s cadastro Sede existia 1 registro de igreja (`Igreja Vida Plena Sede`, `tipo_igreja='sede'`, mesma organiza??o). N?o h? etapa de ?cadastrar congrega??o? no cadastro.

### Confirmado em c?digo

- `RegistroForm` coleta `nome_fantasia_org` + `nome_igreja` + `tipo_igreja` (`sede`/`independente`) + cidade/estado. N?o coleta congrega??o.
- `registrar_usuario_e_org` cria Minist?rio e atualiza a igreja inicial auto-criada pelo signal (`configuracao.signals.criar_igreja_para_novo_ministerio`) com os dados do formul?rio; n?o cria segunda unidade.
- Para Sede, o nome do minist?rio e o nome da igreja podem ser diferentes (o form permite); a UI n?o orienta quando devem coincidir ou diferir.

## 2) Primeira entrada (Sede)

### Observado (local)

- Com ambiente local sem plano pioneiro eleg?vel/configurado para ativa??o autom?tica, o p?s-cadastro mostrou **?Cadastro recebido / aguardando aprova??o?** e bloqueou o acesso aos m?dulos operacionais (?O acesso aos m?dulos operacionais permanece bloqueado at? a aprova??o?). Ou seja, n?o houve primeira entrada operacional nesse cen?rio.
- Ap?s ativa??o manual local da conta (somente para continuar diagn?stico no SQLite local), login foi poss?vel.

### Confirmado em c?digo / teste controlado (`core.settings_test`)

- A resolu??o de contexto para Admin Minist?rio usa contexto `admin-ministerio` (`contas.contexto_atuacao*.py` / testes de contexto). O r?tulo de contexto segue o padr?o ?Administrador do Minist?rio?.
- No teste controlado com Sede ativa (1 igreja sede, admin minist?rio), o login levou a `/contas/contexto-de-atuacao/` e, ap?s sele??o, ao fluxo do painel (destino observado no teste: `/configuracao/assinatura/` no ambiente de teste m?nimo; no ambiente real de produ??o Independente observou-se chegada ao Centro Ministerial ap?s contexto). *O destino final p?s-contexto depende de estado de assinatura/ambiente; confirmar em ambiente com assinatura/plano configurados.*
- **Pode come?ar a usar a Secretaria da Sede com uma ?nica igreja?** **Sim, por desenho.** A Sede ? uma igreja v?lida (`tipo_igreja='sede'`), o cadastro cria uma ?nica igreja e o admin recebe contexto de minist?rio; o acesso ?s rotas da Secretaria depende de permiss?o/contexto/assinatura, n?o da exist?ncia de congrega??es. (Confirmar ponta a ponta em ambiente com assinatura ativa.)

### Lacunas observadas

- A primeira entrada n?o diferencia ?Sede sem congrega??es ainda? de ?Sede pronta para opera??o da igreja principal?. N?o h? orienta??o ?comece pela Secretaria da Sede; adicione congrega??es depois?.
- O estado ?aguardando aprova??o? (local) n?o ? o mesmo da ativa??o autom?tica Pioneiro (observada na Independente em produ??o). A diferen?a precisa ser comunicada com clareza.

## 3) Caminho para adicionar a primeira congrega??o

### Onde a a??o aparece (observado na varredura Independente; mesma estrutura para Sede)

- Menu: ?Gerenciar Igrejas?.
- Lista de igrejas (`/configuracao/igrejas/`): bot?o ?Adicionar Igreja?.
- Edi??o da igreja: ?Configurar Igreja?.

### Como adicionar congrega??o (confirmado em c?digo)

- Rota: `GET/POST /configuracao/igrejas/adicionar/` (`configuracao:adicionar_igreja`), view `adicionar_igreja` em `configuracao/views.py`.
- Formul?rios: `IgrejaForm`/`IgrejaEditForm` (`configuracao/forms.py`).
- Tipo de igreja permite `sede`, `regional`, `congregacao`, `independente`.
- Para tipos que n?o s?o `sede`/`independente`, o campo `igreja_superior` fica habilitado e lista igrejas do mesmo minist?rio (exclui a pr?pria no edit). Para `sede`/`independente`, `igreja_superior` ? limpo/desabilitado.
- Portanto, o caminho para ?primeira congrega??o? ?: **Adicionar Igreja ? Tipo = Congrega??o ? Igreja Superior = Sede**.

### Quem pode executar (confirmado em c?digo)

- `adicionar_igreja` (defini??o ativa, final no arquivo) exige: `@login_required`, `@user_passes_test_or_403(pode_editar_configuracao_org)`, `@contexto_ministerial_required()`, `@transaction.atomic`.
- `pode_editar_configuracao_org` ? definida em `configuracao/views.py` (permiss?o de configura??o da organiza??o; confirmar regra exata antes de implementa??o de UI).
- Observa??o de c?digo: existe uma defini??o anterior de `adicionar_igreja` decorada com `@admin_ministerio_required` (linha ~1226) sobrescrita por defini??o posterior (linha ~1870). A defini??o efetiva ? a posterior. *Confirmar inten??o arquitetural.*

### Depend?ncias de plano / estrutura

- **Plano/limite:** view bloqueia cria??o quando `ministerio_pode_criar_igreja(ministerio)` ? falso; mensagem: ?Limite de igrejas do seu plano foi atingido?? e redireciona para assinatura. `Plano.limite_igrejas` default = 1 (`configuracao/models.py`).
- **Implica??o para Sede no Pioneiro:** se o plano efetivo mant?m limite de 1 igreja, a Sede **n?o consegue cadastrar congrega??o** sem upgrade/mudan?a de plano. Isso bloqueia o cen?rio ?Sede + primeira congrega??o?.
- **Estrutura:** precisa existir a igreja Sede no mesmo minist?rio para ser selecionada como superior.
- **Lacunas:** UI n?o explica o pr?-requisito de plano; n?o h? fluxo guiado ?adicione sua primeira congrega??o?; erro de limite aparece como bloqueio de assinatura.

## 4) Compara??o com a varredura da Independente

| Achado Sede | Classifica??o | Rela??o com Independente (refs) |
|---|---|---|
| Wizard igual (3 etapas, mesma copy) | **Compartilhado** | Refs 1?11, 15, 21. |
| Tipo Sede dispon?vel, mas sem explica??o de ?igreja principal de rede / congrega??es depois? | **Espec?fico Sede** (agrava 16/17) | Refs 16, 17. |
| Pede ?Nome do Minist?rio? e ?Nome da primeira Igreja? sem orientar diferen?a para Sede | **Espec?fico Sede** (relacionado a 12?14) | Refs 12?14 tratam confus?o do Independente; Sede tem confus?o inversa (quando diferenciar). |
| Permite concluir cadastro com apenas 1 igreja (Sede) | **Compartilhado/positivo** | Compat?vel com P+5 e cria??o at?mica. |
| P?s-cadastro pode cair em ?aguardando aprova??o? (sem Pioneiro eleg?vel) | **Compartilhado** | Refs 22?26 e crit?rios 11.4; observado no local para Sede. |
| Primeira entrada operacional depende de ativa??o/aprova??o e contexto | **Compartilhado** | Refs 23?25. |
| Sede pode operar Secretaria com 1 igreja (sem congrega??o) | **Espec?fico Sede (positivo)** | Novo; importante para decis?o de onboarding. |
| ?Adicionar Igreja? existe, mas serve para congrega??o/regional sem guia | **Espec?fico Sede** | Relacionado a 27, 30, 42. |
| Limite de plano (`limite_igrejas`, default 1) pode bloquear primeira congrega??o | **Espec?fico Sede (bloqueio)** | Novo; fronteira comercial/t?cnica. |
| `igreja_superior` modelada no form (congrega??o aponta para Sede) | **Espec?fico Sede (positivo t?cnico)** | Novo; base existente. |
| Duplicidade de defini??o `adicionar_igreja` no c?digo (sobrescrita) | **Compartilhado (d?vida t?cnica)** | Novo; confirmar inten??o. |
| Erro+sucesso / reset wizard / redirect p?s-contexto | **Compartilhado** | Refs 8, 22, 23. |
| Menu/rede confuso para 1 unidade | **Compartilhado**, mais sens?vel para Independente | Refs 27, 42, 43, 44, 46. |

## 5) O que a evid?ncia ajuda a definir sobre Independente ? Sede

### Ajuda a definir (observado/confirmado)

- **A Sede consegue come?ar com uma ?nica igreja.** Confirmado pelo cadastro e pelo modelo (1 igreja `sede`, sem congrega??o obrigat?ria).
- **A convers?o Independente ? Sede n?o precisa exigir congrega??o imediata.** O estado ?Sede sem congrega??es? ? tecnicamente coerente com o cadastro Sede atual.
- **A estrutura para rede j? existe no dom?nio/UI de igrejas:** tipos `regional/congregacao`, campo `igreja_superior`, formul?rio de adicionar igreja. (Confirmado em c?digo.)
- **O principal bloqueio para crescer de Sede para rede ? o limite de plano/igrejas**, n?o o cadastro inicial. (Confirmado em c?digo.)

### Ainda precisa ser investigado (Rede / pr?ximo passo)

- Como a troca de contexto funciona com v?rias igrejas (Sede + congrega??es) para usu?rios com escopos diferentes.
- Quem deve ver/operar Secretaria da Sede vs congrega??o (perfis: admin minist?rio, pastor local, secret?rio local).
- Como limites de plano se aplicam na pr?tica (Pioneiro, pago, upgrade) e qual UX de bloqueio.
- Se a convers?o Independente?Sede deve ser apenas mudan?a de tipo/configura??o ou fluxo guiado com cria??o de congrega??o opcional.
- Quem pode autorizar convers?o e se ? revers?vel (decis?o de produto em aberto, j? registrada na spec).
- Impacto em relat?rios, dashboard, financeiro, EBD e permiss?es ao adicionar congrega??es.
- Confirmar destino p?s-login/p?s-contexto em ambiente com assinatura ativa (Sede).

## Achados priorit?rios (Sede)

**P1 ? Espec?fico Sede**
1. **Sem explica??o de Sede/rede/congrega??o.** Cadastro n?o explica que Sede ? a igreja principal e que congrega??es podem ser adicionadas depois.
2. **Limite de plano bloqueia primeira congrega??o.** `limite_igrejas` default 1 + bloqueio em `adicionar_igreja` impede ?Sede ? primeira congrega??o? no Pioneiro.

**P1 ? Compartilhado (herdado)**
3. **Erro+sucesso / reset wizard / redirecionamento p?s-contexto.** Refs 8, 22, 23.
4. **Estado aguardando aprova??o pouco claro.** Ref 11.4.

**P2**
5. **Nome do minist?rio x nome da igreja sem orienta??o para Sede.** (diferenciar da Independente.)
6. **A??o ?Adicionar Igreja? n?o ? apresentada como ?Adicionar congrega??o/unidade?.**
7. **Duplicidade de defini??o `adicionar_igreja`** (risco de manuten??o/autoriza??o confusa).

## Limites desta varredura

- N?o foi poss?vel completar primeira entrada operacional no local por falta de plano/assinatura eleg?vel no ambiente e por schema local incompleto ao rodar servidor com `db.sqlite3` antigo; cadastro e cria??o da igreja Sede foram observados no local.
- N?o houve altera??o de permiss?es, c?digo, migrations, dados de produ??o, push ou deploy.
- Servidor local de diagn?stico foi interrompido.
