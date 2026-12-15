# Varredura ? Experi?ncia de Rede (Sede + Congrega??es)

Pasta: `docs/produto/`
Arquivo: `VARREDURA-ONBOARDING-REDE.md`
Status: Diagn?stico / documenta??o (sem implementa??o)
Data: 2026-12-11
Base: c?digo local `C:\Gereigreja` (v1.16.1, `da866cf`) + testes controlados locais

## Refer?ncias

- `docs/produto/ESPECIFICACAO-ONBOARDING-IGREJA-INDEPENDENTE.md` (Independente, refs 1?46 / P+1?P+10)
- `docs/produto/VARREDURA-ONBOARDING-SEDE.md` (Sede)
- `contas/forms.py` (`RegistroForm`) / `contas/views.py` (`registrar_usuario_e_org`)
- `configuracao/signals.py` (`criar_igreja_para_novo_ministerio`)
- `configuracao/views.py` (`adicionar_igreja` linhas 1226 e 1870; `pode_editar_configuracao_org`)
- `configuracao/forms.py` (`IgrejaForm` / `IgrejaEditForm`, `igreja_superior`)
- `configuracao/models.py` (`Plano.limite_igrejas` default 1)
- `configuracao/services_assinatura.py` (`ministerio_pode_criar_igreja`)
- `contas/templates/contas/contexto_atuacao.html` (campo `chave`)
- Testes existentes: `tests/test_limites_comerciais.py`, `tests/test_limites_concorrencia.py`, `tests/test_postgresql_comercial.py`

## Ambiente e limites da varredura

- **Observado (UI local, browser):** cadastro Sede em `http://127.0.0.1:8765` (runserver local, SQLite `core.settings_local`, sem `.env`/banco remoto). Confirmou wizard/cadastro e estado ?Cadastro recebido / aguardando aprova??o? (sem plano Pioneiro eleg?vel no ambiente local).
- **Observado (harness de teste local, Django test client, `core.settings_test`):** cen?rios A1/A2/B executados com banco de teste isolado (setup/teardown). Isso ? evid?ncia program?tica reproduz?vel, n?o captura visual/JS/mobile.
- **Confirmado por leitura de c?digo:** rotas, decorators, regra de limite, rela??o `igreja_superior`, duplicidade de `adicionar_igreja`.
- Sem altera??o de c?digo, migrations, permiss?es, dados de produ??o, push ou deploy.

## 1) Cen?rios montados

| Cen?rio | Configura??o (sint?tica) | Plano/limite usado | Classifica??o |
|---|---|---|---|
| A1. Sede ativa com 1 igreja, limite atingido | Minist?rio + 1 igreja sede (`tipo_igreja='sede'`), admin minist?rio, contexto selecionado | Plano `pioneiro` (registro de teste), `limite_igrejas=1`, `limite_membros=200`, assinatura `ativa` (fixture de teste) | **Configura??o sint?tica** de teste; `limite_igrejas` default do modelo = 1 (**default de modelo confirmado em c?digo**). Regra comercial ?Pioneiro = 1 igreja? ? coerente com o default, mas a elegibilidade/ativa??o comercial real n?o foi comprovada neste ambiente. |
| A2. Sede ativa com 1 igreja, capacidade dispon?vel | Minist?rio + 1 igreja sede, admin minist?rio | Plano `crescimento` (registro de teste), `limite_igrejas=2`, assinatura `ativa` | **Configura??o sint?tica**. Limite 2 n?o ? default do modelo; usado para validar caminho com capacidade. |
| B. Rede (Sede + congrega??o) | 1 sede + 1 congrega??o (`tipo_igreja='congregacao'`, `igreja_superior`=sede), 1 membro na sede, 1 membro na congrega??o | Plano `ministerio` (registro de teste), `limite_igrejas=3`, assinatura `ativa` | **Configura??o sint?tica**. Estrutura sede+congrega??o ? suportada pelo modelo/form (confirmado em c?digo). |

## 2) Sede ativa com uma igreja

### 2.1 Secretaria / identifica??o da igreja (observado no harness)

- Admin minist?rio logado e com contexto selecionado (`admin-ministerio:ministerio:<id>`, r?tulo ?Administrador do Minist?rio?) acessou `/secretaria/pessoas/` com status 200.
- O conte?do retornado incluiu o nome da igreja sede (?RedeA2 - Sede?), indicando identifica??o da igreja em uso no contexto da p?gina (observado no harness).
- **Confirmado em c?digo:** sele??o de contexto usa chave `chave` (`contas/templates/contas/contexto_atuacao.html`) e rota `/contas/contexto-de-atuacao/`.

### 2.2 Adicionar primeira congrega??o ? limite atingido (A1, observado no harness)

- GET `/configuracao/igrejas/adicionar/` (com contexto selecionado): **200**, p?gina de formul?rio carregada.
- POST `/configuracao/igrejas/adicionar/` (`nome_igreja='Cong A1'`, `tipo_igreja='congregacao'`, `igreja_superior=<sede>`, cidade/estado/pa?s): **302 ? `/configuracao/assinatura/`** (status final 200).
- Mensagens exibidas (alertas):
  - ?Limite de igrejas do seu plano foi atingido (1). Fa?a upgrade para adicionar mais igrejas.?
  - ?Nenhuma op??o de troca de plano dispon?vel no momento. Seu plano atual est? ativo; novas op??es aparecer?o quando houver elegibilidade de altera??o.?
- Efeito: contagem de igrejas permaneceu **1** (nenhuma congrega??o criada).

### 2.3 Adicionar primeira congrega??o ? capacidade dispon?vel (A2)

- **Confirmado por c?digo (defini??o ativa `adicionar_igreja`, linha ~1870):** quando `ministerio_pode_criar_igreja` permite e o formul?rio ? v?lido, salva a igreja, associa ao minist?rio e faz `redirect('configuracao:lista_igrejas')` (mensagem de sucesso est? comentada no c?digo; o sucesso ? observado pelo redirect + registro criado).
- **Confirmado por testes existentes:** `tests/test_limites_comerciais.py` cobre rejei??o no teto (`POST adicionar_igreja` ? 302, contagem n?o aumenta); `tests/test_limites_concorrencia.py` e `tests/test_postgresql_comercial.py` tamb?m exercitam `adicionar_igreja`.
- **Observado no harness (tentativa A2):** POST com payload m?nimo sem `moeda` retornou a pr?pria p?gina (`/configuracao/igrejas/adicionar/`) com ?Erro ao adicionar igreja. Verifique os campos.?; valida??o de formul?rio apontou `moeda` como obrigat?rio (`IgrejaForm`). Isso indica que o caminho ?capacidade dispon?vel? exige formul?rio v?lido (incluindo `moeda`).

### 2.4 Resumo do caminho (confirmado em c?digo)

- Caminho: ?Gerenciar Igrejas? (`/configuracao/igrejas/`) ? ?Adicionar Igreja? (`/configuracao/igrejas/adicionar/`).
- Para primeira congrega??o: Tipo = **Congrega??o**, Igreja superior = **Sede**.
- Guardas: `@login_required` + `@user_passes_test_or_403(pode_editar_configuracao_org)` + `@contexto_ministerial_required()` + `@transaction.atomic`; bloqueio por `ministerio_pode_criar_igreja` (plano/assinatura/limite).

## 3) Rede (m?ltiplas unidades)

### 3.1 Administrador autorizado para v?rias unidades (B, observado no harness)

- Contexto: tela `/contas/contexto-de-atuacao/` exibiu 1 chave de atua??o (`admin-ministerio:ministerio:<id>`) com r?tulo ?Administrador do Minist?rio?. (O admin ministerial atua no escopo do minist?rio; a troca de igreja ativa ? feita pelo seletor global de igreja/fluxo de `definir-igreja-ativa`, n?o por m?ltiplos contextos locais.)
- Ap?s selecionar contexto: redirecionou para `/configuracao/meu-ministerio/centro/`.
- Acesso ? Secretaria (`/secretaria/pessoas/`): 200. Viu membros da Sede e da Congrega??o (ambos presentes) ? consistente com vis?o de minist?rio para admin.
- Troca para congrega??o: `GET /configuracao/definir-igreja-ativa/?igreja_id=<cong>` respondeu 200 (redirect seguido pelo client). Ap?s troca, a lista ainda mostrou membros de ambas as igrejas no harness.

### 3.2 Usu?rio restrito a uma unidade (B) ? complemento (achado 6)

**Pol?tica/v?nculos efetivos confirmados (local, dados sint?ticos, `core.settings_test`):**
- Usu?rio com grupo `Secretario Local`, `PerfilUsuario` no mesmo minist?rio, `igrejas_permitidas` contendo **apenas** a congrega??o (`RedeR - Cong 1`, tipo congrega??o).
- `get_igrejas_selecionaveis(user, ministerio)` retornou apenas a congrega??o. `get_igrejas_permitidas(user, ministerio)` retornou apenas a congrega??o (count 1). Confirma atua??o v?lida somente na congrega??o.

**Fluxo normal da interface (Django test client, seguindo redirects; equivalente program?tico do fluxo HTTP):**
- **Igrejas que aparecem para a conta:** tela de contexto (`/contas/contexto-de-atuacao/`) exibiu **1** chave (`secretario-local:igreja:<id-da-congrega??o>`), r?tulo ?Igreja local / Secret?rio Local / RedeR - Cong 1?. Nenhuma outra igreja/contexto apareceu.
- **Lista de Pessoas (ap?s selecionar contexto):** `/secretaria/pessoas/` status 200. Exibiu apenas o membro da congrega??o; **n?o** exibiu o membro da Sede. O nome da Sede n?o apareceu na p?gina; o nome da congrega??o apareceu. **Sem seletor de igreja** no HTML (`igreja_id_selector` ausente).
- **Op??o normal de troca:** n?o houve seletor normal de troca (apenas 1 igreja selecion?vel). Ainda assim foi testada a a??o normal de troca via POST para `/configuracao/definir-igreja-ativa/` (`igreja_id_selector=<id-da-sede>`, `next=/secretaria/pessoas/`): o sistema **negou** com mensagem ?Igreja selecionada inv?lida ou n?o permitida.? e a Lista de Pessoas continuou mostrando apenas o membro da congrega??o. POST para a pr?pria congrega??o foi aceito (?Contexto alterado para a igreja: RedeR - Cong 1.?) e a lista permaneceu restrita ? congrega??o.

**Compara??o com a pol?tica esperada:** resultado **compat?vel** com a pol?tica esperada. O Secret?rio Local restrito ? congrega??o viu apenas a congrega??o, acessou apenas registros da congrega??o e n?o conseguiu trocar para a Sede pelo fluxo normal.

**Separa??o Secret?rio Local x Admin Minist?rio:** Admin Minist?rio (compara??o no mesmo cen?rio) teve contexto `admin-ministerio`, `get_igrejas_selecionaveis` retornou Sede e Congrega??o (2 igrejas) ? vis?o autorizada mais ampla, distinta do recorte local do Secret?rio Local. (Observa??o: na execu??o deste complemento, a lista do admin n?o exibiu os nomes dos membros de teste; isso n?o altera a conclus?o sobre escopo do Secret?rio Local e deve ser tratado como evid?ncia insuficiente para o detalhe de renderiza??o da lista do admin.)

**Conclus?o do achado 6:** **montagem incorreta do cen?rio no harness anterior** (a tentativa anterior usou GET com par?metro incorreto, n?o reproduziu o POST normal `igreja_id_selector`, e o resultado foi lido a partir de execu??o confundida). N?o h? diverg?ncia confirmada de escopo no fluxo normal observado. Evid?ncia suficiente para o Secret?rio Local; evid?ncia insuficiente apenas para o detalhe de renderiza??o da lista de pessoas do Admin Minist?rio neste complemento (escopo do admin segue confirmado por pol?tica/c?digo: `get_igrejas_selecionaveis` ministerial).

### 3.3 Confirmado apenas por leitura de c?digo (n?o observado em UI)

- `definir-igreja-ativa`/escopo de igreja depende de helpers de configura??o; `IgrejaForm` restringe `igreja_superior` por minist?rio.
- `ministerio_pode_criar_igreja` bloqueia por assinatura irregular, aus?ncia de plano, ou `total_igrejas >= limite_igrejas` (quando limite > 0).
- `Plano.limite_igrejas` default = 1 (modelo).
- O filtro real da lista de pessoas (`secretaria/views/*`) n?o foi inspecionado a fundo nesta varredura; portanto o recorte por igreja ativa/permiss?o local fica **pendente de confirma??o**.

## 4) D?vida t?cnica ? duplicidade de `adicionar_igreja` (separada)

| Item | Evid?ncia |
|---|---|
| Defini??o A (sobrescrita) | `configuracao/views.py:1226` ? `@login_required @admin_ministerio_required def adicionar_igreja`; usa `IgrejaForm(request.POST)` sem `ministerio`; faz checagem de limite mas l?gica/UX diferente. |
| Defini??o B (efetiva) | `configuracao/views.py:1870` ? `@login_required @user_passes_test_or_403(pode_editar_configuracao_org) @contexto_ministerial_required() @transaction.atomic def adicionar_igreja`; usa `IgrejaForm(request.POST, request.FILES, ministerio=ministerio)` e `bloquear_ministerio_capacidade`; redireciona para `lista_igrejas` no sucesso. |
| Rota usada | `configuracao/urls.py:47` ? `views.adicionar_igreja` (nome da view; em Python, a ?ltima defini??o do m?dulo vence). |
| Cobertura de testes | `tests/test_limites_comerciais.py` (POST para `configuracao:adicionar_igreja`), `tests/test_limites_concorrencia.py`, `tests/test_postgresql_comercial.py`. Testes exercitam a URL (logo a defini??o efetiva). |
| Risco | Confus?o de manuten??o/autoriza??o (decorators diferentes), risco de algu?m editar a defini??o morta, e diverg?ncia de valida??o (`ministerio` n?o passado na A). **N?o refatorar nesta etapa.** |

## 5) Compara??o Independente ? Sede ? Rede

| Tema | Independente | Sede | Rede (Sede + congrega??es) |
|---|---|---|---|
| Cadastro | 3 etapas; tipo Independente; cria 1 igreja; onboarding/erro+sucesso problem?ticos (refs 1?26). | 3 etapas; tipo Sede; cria 1 igreja; mesma estrutura de wizard. | N?o h? ?cadastro de rede? separado; rede cresce a partir da Sede. |
| Primeira unidade | Funciona como igreja ?nica. | Funciona como igreja ?nica (Sede sem congrega??o). | Exige cria??o de congrega??o pela gest?o (adicionar igreja). |
| Pode operar Secretaria sem congrega??o? | Sim (? a pr?pria igreja). | **Sim** (Sede ? igreja v?lida). | Sede pode operar; congrega??es operam conforme permiss?o/escopo. |
| Adicionar unidade | N?o faz sentido para perfil independente; UI ainda exp?e linguagem de rede (refs 27,42). | Necess?rio para crescer; bloqueado por limite de plano. | Fluxo central (congrega??o com `igreja_superior`). |
| Contexto/atua??o | 1 atua??o; seletor desnecess?rio (ref 24/25/44). | 1 atua??o t?pica de admin minist?rio. | Admin v? contexto ministerial; usu?rios locais podem ter escopo restrito (pendente confirmar UI/filtro). |
| Troca de igreja | N?o aplic?vel (1 igreja). | N?o necess?ria (1 igreja). | Necess?ria; `definir-igreja-ativa`/seletor global. |
| Limite de plano | Ating?vel por igrejas (default 1). | **Bloqueia primeira congrega??o** quando limite=1. | Bloqueia novas unidades acima do limite. |
| Principal risco | Confus?o de linguagem/fluxo para igreja ?nica. | Promessa de ?Sede? sem caminho vi?vel para congrega??o no plano padr?o. | Permiss?es/recorte por unidade e UX de troca de contexto. |

### Problemas comuns (Independente/Sede/Rede)

- Wizard com linguagem ?Minist?rio/primeira igreja? sem explicar modelo Independente x Sede x Rede (refs 12?17).
- Mensagens conflitantes / erro de senha com reset de etapa / redirecionamento p?s-contexto (refs 8,22,23).
- Seletor de atua??o com 1 op??o (refs 24,25,44).
- Estados vazios/linguagem de rede para cen?rio de 1 igreja (refs 27,39,42,43,46).
- Limite de plano/modelo default pode colidir com expectativa do usu?rio (necessita comunica??o).

### Achados espec?ficos

- **Independente:** refs 12?14, 26, 27?33, 34?41 (onboarding/pessoas/listas) ? ver spec.
- **Sede:** pode operar sem congrega??o (positivo); falta explicar ?Sede vs Rede?; ?Adicionar Igreja? n?o guia como congrega??o.
- **Rede:** cria??o de congrega??o depende de `igreja_superior` + limite; troca/recorte por unidade precisa confirma??o de UI; d?vida t?cnica de `adicionar_igreja`.

### O que ainda precisa de decis?o para Independente ? Sede

- Quem pode autorizar convers?o; condi??es; reversibilidade (em aberto na spec 9.1).
- Como limites de plano se aplicam (Pioneiro com limite 1 vs necessidade de congrega??o).
- Se convers?o ? s? mudan?a de tipo/estado ou fluxo guiado (com op??o de criar primeira congrega??o depois).
- Sem?ntica de ?Sede? (igreja principal) x ?Rede? (estrutura) na UI e no modelo (confirmar na varredura de Rede/c?digo).
- Garantir preserva??o de identidade/hist?rico/v?nculos e n?o amplia??o autom?tica de permiss?es (j? registrado).

## 6) Corre??es candidatas ? primeira entrega da Independente (sem depender da convers?o)

Podem entrar antes da convers?o Independente?Sede:

- Refs 8/22/23: erro de senha sem reset destrutivo + sem mensagem de erro antiga no sucesso + destino p?s-cadastro preservado ap?s sele??o de atua??o.
- Refs 24/25/44: auto-selecionar 1 atua??o v?lida (ap?s valida??o existente); ocultar/adequar ?Trocar atua??o?.
- Ref 34: CTA de cadastro de pessoa apontar para rota can?nica (sem aviso ?fluxo antigo descontinuado?).
- Refs 12?17 (parte de copy/UX): escolha clara Independente x Sede antes do nome; microcopy; linguagem ?igreja? para independente.
- Refs 27,29,31,39,42,43,45,46: ajustes de linguagem/empty state/menu para igreja ?nica.
- Crit?rio 11.4: diferenciar claramente ?ativo/Pioneiro eleg?vel? de ?aguardando aprova??o?.

Dependem de decis?o/modelo comercial ou da convers?o (n?o incluir na primeira entrega independente):

- Convers?o Independente?Sede (9.1), guardrails e autoriza??o.
- Pol?tica de limite de igrejas para Sede com congrega??o (upgrade/plano).
- Fluxo guiado ?criar primeira congrega??o? p?s-convers?o.
- Refatora??o estrutural de menu por perfil/rede (pode ser faseada, mas cuidado com regress?o Sede/Rede).
