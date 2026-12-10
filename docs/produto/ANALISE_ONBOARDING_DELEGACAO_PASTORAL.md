# Análise — Primeiro acesso, delegação e responsabilidade pastoral

Pasta: `docs/produto/`
Arquivo: `ANALISE_ONBOARDING_DELEGACAO_PASTORAL.md`
Status: Análise (não canônica; não declara implementação futura como concluída)
Data: 2026-12-10
Base: código local `C:\Gereigreja` (v1.16.0, commit publicado `358422c`) + testes sintéticos locais (`core.settings_test`)

## Objetivo
Avaliar o cenário real: uma pessoa cadastra ministério/primeira igreja para implantar o sistema, mas não é pastor/presidente; precisa convidar o pastor legítimo e conceder permissões apropriadas.

## Fontes consultadas
- `AGENTS.md`
- `docs/apps/09-Usuarios.md`
- `docs/adr/03-Responsabilidade-Pastoral-Direta.md`
- `docs/seguranca/04-Autorizacao-e-Controle-de-Acesso.md`
- `docs/sistema/ASSISTENTE_ONBOARDING.md`
- `contas/views.py`, `contas/forms.py`, `contas/models.py`, `contas/urls.py`
- `configuracao/models.py`, `configuracao/context_onboarding.py`, `configuracao/utils_onboarding.py`, `configuracao/signals.py`
- `static/js/assistente.js`
- `contas/templates/contas/registrar.html`, `enviar_convite.html`, `aceitar_convite_criar_conta.html`, `editar_papeis_usuario.html`
- `secretaria/services_responsabilidade_pastoral.py`, `contas/page_permissions.py`, `contas/services_pastoral_authority.py`

## 1) Fluxo atual confirmado (evidência)

| Etapa | Como é hoje | Dados/permissões | Implementação | Risco/dificuldade |
|---|---|---|---|---|
| A. Autocadastro do ministério | `GET/POST /contas/registrar/` (`contas.views.cadastro`, `RegistroForm`). Form pede nome/sobrenome/e-mail/senha + nome do ministério + primeira igreja (nome/tipo Sede ou Independente/cidade/estado) + aceite LGPD. Não pergunta papel do cadastrante. | Cria `User` ativo, `Ministerio` (`administrador_principal=novo_usuario`, `ativo=False`), ajusta igreja inicial criada por signal (`configuracao.signals.create_igreja_padrao`), cria `PerfilUsuario` (ministerio; sem `igrejas_permitidas`), adiciona grupo `Admin Ministerio` (duplicado em dois pontos no código), registra `ConsentimentoLGPD`. | Implementado. | P1/P2: qualquer pessoa pode se declarar admin de ministério sem prova institucional; cadastrante não-pastor não é diferenciado. |
| B. Criação da igreja inicial | No mesmo cadastro. Signal cria igreja padrão por ministério; cadastro atualiza nome/tipo/cidade/estado. | `Igreja` Sede/Independente vinculada ao ministério. | Implementado. | P2: não coleta responsável pastoral; "responsável" no onboarding usa `igreja.pastor_local` (texto) ou admin principal. |
| C. Atribuição admin principal / grupo | Automática no cadastro. | `Ministerio.administrador_principal` = cadastrante; grupo `Admin Ministerio`. | Implementado. | P1: mistura implantação técnica com autoridade administrativa/ministerial. |
| D. Ativação da conta | Se plano pioneiro ativo e elegível: assinatura gratuita, ministério `ativo=True`, login automático, redirect para editar igreja. Senão: mensagem "aguarda aprovação do administrador" e redirect `aguardando_aprovacao` (usuário já criado ativo). | Pode ativar ministério automaticamente no fluxo pioneiro. | Implementado (condicional). | P2: mensagem "aguarda aprovação do administrador" é confusa quando o próprio cadastrante acabou de criar; fluxo não distingue aprovação comercial/institucional. |
| E. Seleção de contexto de atuação | Login real resolve contextos (`contas.contexto_atuacao`); 0 integradas => aguardando acesso; 1 ativa; várias => seletor. | Sessão guarda chave; sincroniza `igreja_ativa_id` para contexto local. | Implementado. | P2: usuário convidado sem grupo cai em "sem atuação"/aguardando acesso. |
| F. Assistente de implantação | `configuracao.context_onboarding` + `static/js/assistente.js`. Etapas por conclusão: 1 igreja, 2 membros, 3 configurações, 4 usuários. JS mostra dados ministério/igreja/config/membros. | Sem persistência além de localStorage da etapa/minimizado; conclusão calculada por dados existentes. | Parcial/inconsistente. | P1: etapa 4 backend = "usuários concluída" mas JS rotula "Etapa 4: Cadastro de Membros" e links `/secretaria/criar_membro/` e `/secretaria/lista_membros/` (rotas não canônicas; reais são `/secretaria/pessoas/cadastrar/` e `/secretaria/pessoas/`). Não orienta convite do pastor, atribuição de papéis/igrejas permitidas, nem responsabilidade pastoral. |
| G. Convite por e-mail | `POST /contas/convidar/` (`enviar_convite`, `ConviteForm`). Pede apenas e-mail; valida duplicidade no ministério/pendente. | Cria `Convite` (email, ministerio, remetente, token UUID, pendente, expira). Envia e-mail. | Implementado. | P1: não permite escolher papel/grupo/igreja no convite; não distingue pastor/secretário/diácono. |
| H. Aceite do convite | `/contas/aceitar/<uuid>/` (`aceitar_convite`). Novo usuário define nome/senha; usuário existente faz login; usuário logado com mesmo e-mail aceita. | Cria User (novo) ou vincula existente; `garantir_perfilusuario`/PerfilUsuario para o ministério; marca convite aceito; login. **Não atribui grupo. Não atribui igrejas_permitidas.** Redireciona para `/secretaria/`. | Implementado (mínimo). | P0/P1: pastor convidado fica sem grupo/sem acesso funcional (confirmado por teste sintético: convite aceito, `groups=[]`, `igrejas_permitidas=[]`, ativo). |
| I. Atribuição de grupo Pastor Local e igrejas | Admin/gestor usa `editar_papeis_usuario` (grupos + `igrejas_permitidas`). Há aviso ao remover todos grupos. Restrições: não editar a si mesmo; não editar admin principal; não editar superior hierárquico; escopo por operador. | `user.groups` e `PerfilUsuario.igrejas_permitidas`. | Implementado (manual). | P1: depende de conhecimento do admin; não é guiado no onboarding; sem fluxo "convidar pastor" com papel pré-selecionado. |
| J. Registro formal de responsabilidade pastoral | `secretaria.services_responsabilidade_pastoral` (`designar/encerrar/consultar`) existe. ADR-03: "Não há view, API ou registro no Django Admin nesta fase" (fase original); 2A.2 integrou consumo hibrido para autorização, mas registro administrativo continua por serviço/sem UI pública dedicada. | `ResponsabilidadePastoral` (Pessoa+Igreja, vigência). | Parcial (domínio/serviço; sem UI de operação comum). | P1: admin não consegue concluir delegação pastoral pelo produto comum; vínculo grupo/igreja permitida não comprova responsabilidade pastoral direta (correto por segurança, mas falta UX). |
| K. Transferência de administração principal | `Ministerio.administrador_principal` existe. `editar_papeis_usuario` bloqueia editar acessos do admin principal. | Sem fluxo dedicado encontrado na UI. | Ausente/parcial. | P1: troca de responsável técnico/administrativo fica obscura/arriscada. |

## 2) Respostas às questões críticas
1. **Cadastrante recebe Admin Ministerio automaticamente?** Sim (`cadastro`, linhas de criação/atribuição de grupo).
2. **Consegue cadastrar igreja sem ser representante?** Sim. Não há verificação institucional.
3. **Existe verificação de autorização institucional?** Não.
4. **Diferencia proprietário da conta, administrador técnico e pastor?** Parcialmente no modelo conceitual/docs; na prática cadastro mistura implantador = administrador_principal = Admin Ministerio. Pastor é outro papel/prova.
5. **Convite permite escolher papel e igreja na emissão?** Não (form só e-mail).
6. **Após aceitar, pastor recebe automaticamente algum grupo?** Não (confirmado por teste sintético).
7. **Convidado pode ficar sem acesso funcional por não ter grupo?** Sim (confirmado).
8. **É possível conceder Pastor Local com vínculo à igreja correta?** Sim, manualmente em Editar Acessos (grupos + igrejas permitidas), respeitando escopo do operador.
9. **Esse vínculo comprova responsabilidade pastoral direta?** Não. Correto: responsabilidade pastoral direta é prova de domínio separada (ADR-03); grupo/igreja permitida é capability/vínculo operacional.
10. **Existe forma segura de transferir administrador principal?** Não identificada no fluxo de UI.
11. **Sistema orienta o cadastrante a concluir essas tarefas?** Não adequadamente. Assistente não cobre delegação/papéis/responsabilidade pastoral.
12. **Onboarding pode ser concluído sem pastor designado?** Sim (critérios atuais: igreja, membros, configurações, usuários).
13. **Existem URLs antigas/botões/textos inconsistentes no assistente?** Sim: `/secretaria/criar_membro/` e `/secretaria/lista_membros/` no JS; etapa 4 rotulada como “Cadastro de Membros” mas backend considera etapa de usuários.

## 3) Achados (classificação)

### P0 — Segurança crítica
- **P0-01 Convite sem vínculo de papel/escopo + aceite sem grupo (risco operacional de acesso quebrado; risco indireto de provisionamento ad-hoc).** Não há concessão automática indevida (bom), mas o fluxo deixa contas novas ativas sem papel e sem orientação. O risco de segurança torna-se crítico se combinado com correções futuras apressadas que “auto-atribuam” grupo/pastor. *Evidência:* `aceitar_convite` não chama `groups.add`; teste sintético.

### P1 — Bloqueio relevante de implantação
- **P1-01 Cadastro assume implantador como administrador principal/Admin Ministerio sem declarar papel.** *Evidência:* `cadastro`, `RegistroForm`.
- **P1-02 Convite não carrega papel/igreja pretendida.** *Evidência:* `ConviteForm`/`Convite`/`enviar_convite`.
- **P1-03 Pós-aceite sem onboarding de acesso (usuário cai em /secretaria/ sem grupos).** *Evidência:* `aceitar_convite` redirect + teste.
- **P1-04 Sem fluxo de transferência de administrador principal.** *Evidência:* ausência de view/ação dedicada; bloqueio em editar papeis.
- **P1-05 Assistente não orienta delegação ao pastor e tem rotas/textos inconsistentes.** *Evidência:* `assistente.js`, `utils_onboarding.py`.

### P2 — Usabilidade/inconsistência
- **P2-01 Registro não diferencia “quem está cadastrando” de “quem lidera a igreja”.**
- **P2-02 Mensagem de aprovação confusa para fluxo pioneiro/não elegível.**
- **P2-03 Onboarding conclui sem responsável pastoral designado.**
- **P2-04 Responsabilidade pastoral formal sem UI guiada (somente serviço).**
- **P2-05 Duplicidade de adição ao grupo Admin Ministerio no cadastro (código redundante).**

### P3 — Melhoria futura
- **P3-01 Fluxo guiado de implantação com checklist de delegação.**
- **P3-02 Convite com papel pretendido + escopo de igreja (com aprovação/admin review, sem auto-prova pastoral).**
- **P3-03 Tela de transferência segura de admin principal.**
- **P3-04 Registro administrativo assistido de responsabilidade pastoral (com auditoria).**

## 4) Riscos de segurança
- **Autoatribuição indevida (risco futuro):** ao corrigir convite, não transformar aceite em concessão automática de Pastor Local/responsabilidade pastoral.
- **Confusão de autoridade:** cadastrante técnico pode ser percebido como pastor/representante institucional.
- **Contas órfãs:** usuários ativos sem grupo podem gerar suporte/confusão e tentativas de “conceder acesso rápido”.
- **Ausência de trilha de intenção:** convite não registra papel pretendido/igreja alvo.
- **Transferência opaca de admin principal:** pode levar a compartilhamento de credenciais.

## 5) Fluxo recomendado (proposta)

1. **Identificar implantador** (nome/contato/papel na implantação: secretário, diácono, técnico, pastor etc.).
2. **Cadastrar instituição** (ministério + igreja inicial) como *solicitação/cadastro de implantação*, sem declarar autoridade pastoral automática.
3. **Criar conta administrativa de implantação** (Admin técnico inicial) com escopo mínimo e prazo/expectativa de delegação.
4. **Convidar liderança responsável** (pastor/presidente) informando papel pretendido e igreja.
5. **Configurar acessos** (admin atribui grupo + igrejas permitidas; exigindo contexto/escopo).
6. **Registrar responsabilidade pastoral** por mecanismo autorizado/auditado (serviço/UI administrativa futura), separado de grupo.
7. **Transferir administração principal** quando apropriado.
8. **Concluir implantação** com checklist: igreja completa, pastor/gestores convidados, papéis atribuídos, responsável pastoral registrado/revisado.

Separar sempre: cadastro da instituição, identidade do cadastrante, administração técnica, autorização institucional, responsabilidade pastoral, contexto de atuação.

## 6) Correções rápidas recomendadas (baixo risco)
- Corrigir links/textos do assistente (URLs canônicas de pessoas; etapa 4 alinhada a usuários/convite).
- No pós-aceite de convite sem grupos, redirecionar para `aguardando_acesso`/tela explicativa com “aguarde liberação do administrador”.
- No convite/UX admin, adicionar texto claro: “convite não concede acesso; atribua papéis após aceite”.
- No onboarding, incluir passo “Convidar pastor/gestores e atribuir papéis”.
- Remover duplicidade de `grupo_admin.add` no cadastro (refatoração pequena, com teste).

## 7) Melhorias estruturais (roadmap)
- Convite com papel pretendido e igrejas alvo (metadados), aprovação explícita pelo admin.
- UI administrativa auditada para responsabilidade pastoral (baseada no serviço existente).
- Fluxo de transferência de admin principal com confirmação forte.
- Verificação institucional/antiabuso (domínio, documentação, aprovação manual conforme política).
- Checklist de implantação bloqueando “conclusão” sem delegação mínima.

## 8) Critérios de aceite (futuros)
- Cadastrante não-pastor consegue implantar sem receber autoridade pastoral.
- Convite de pastor não concede acesso automático indevido.
- Pastor convidado só ganha acesso após atribuição explícita de grupo/escopo.
- Responsabilidade pastoral só é registrada por fluxo autorizado/auditado.
- Admin principal pode ser transferido com segurança.
- Onboarding guia delegação e não termina com falso “pronto”.

## 9) Teste sintético executado (local)
- Script Django (settings_test, DB de teste temporário): cadastro/convite/aceite simulados.
- Resultado: cadastrante recebeu `Admin Ministerio`; convite aceito criou usuário ativo, `groups=[]`, `igrejas_permitidas=[]`, redirect `/secretaria/`. (Confirma P1-03/P0-01 contexto).

## Limites
- Não foi alterado código funcional.
- Não foram enviados e-mails reais.
- Não foram acessados .env/DB remoto/produção.
