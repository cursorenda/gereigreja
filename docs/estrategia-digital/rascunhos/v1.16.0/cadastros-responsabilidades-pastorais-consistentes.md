# Cadastros e responsabilidades pastorais com vínculos mais consistentes

- **Slug proposto:** `cadastros-responsabilidades-pastorais-consistentes`
- **Resumo:** O desenvolvimento registra de forma mais explícita os vínculos entre pessoa, conta de acesso e responsabilidade pastoral, preservando histórico e exigindo coerência nas alterações.
- **Categoria:** Liderança e Governança (`lideranca-e-governanca`). Prevista na migration inicial do blog; cadastro atual não consultado.
- **Palavras-chave:** responsabilidade pastoral, cadastro de membros, vínculo de usuário, gestão ministerial
- **Meta description proposta:** Conheça os cuidados da v1.16.0 candidata com o histórico de vínculos entre pessoas, contas e responsabilidades pastorais no GereIgreja.
- **Versão candidata:** v1.16.0 — não lançada, sem data de publicação.
- **Status:** Rascunho — não publicado (`publicado=False`; sem data de publicação).
- **Módulos:** Secretaria, Contas e autorização pastoral.
- **Benefício:** Administrar identidades e responsabilidades com vínculos explícitos e histórico preservado.
- **Imagem sugerida:** Ilustração futura com pessoas, contas e igrejas fictícias, sem telas de ferramentas internas; capa de 1200 × 630 px. Não produzir imagem nesta etapa.

## Texto completo

O cadastro de uma pessoa, sua conta de acesso e a responsabilidade que ela exerce são informações relacionadas, mas têm finalidades diferentes.

A v1.16.0 candidata fortalece essa organização. O desenvolvimento inclui histórico da associação entre pessoa e usuário, serviços centralizados para alterar esse vínculo e registro explícito de responsabilidades pastorais.

Essas informações ajudam o sistema a avaliar se uma responsabilidade continua compatível com os vínculos atuais. Uma alteração de conta ou de responsabilidade não deve transferir automaticamente uma autorização anterior para uma situação diferente.

O benefício para o ministério será uma base mais consistente para administrar identidades e responsabilidades, preservando o histórico relevante dessas relações.

Os registros antigos exigem cuidado próprio. A existência dos novos mecanismos não significa que todos os cadastros legados tenham sido revisados ou que suas responsabilidades tenham sido confirmadas automaticamente.

Esta melhoria também não representa uma nova tela de revisão em massa nem uma mudança automática dos responsáveis pelas igrejas. Os procedimentos administrativos pertinentes precisam respeitar as regras e autorizações aplicáveis.

A integração está implementada no desenvolvimento e permanece sujeita à preparação e aprovação da versão candidata.

## Referências de revisão — não integrar ao artigo público

- Autoridade funcional: [Usuários](../../../apps/09-Usuarios.md), [ADR de responsabilidade pastoral](../../../adr/03-Responsabilidade-Pastoral-Direta.md) e [changelog](../../../../CHANGELOG.md).
- Implementação: [associação Pessoa/Usuário](../../../../secretaria/services_pessoa_usuario.py), [responsabilidade pastoral](../../../../secretaria/services_responsabilidade_pastoral.py), [reconciliação](../../../../secretaria/services_reconciliacao_pastoral.py) e [autorização](../../../../contas/services_pastoral_authority.py).
- Commits de suporte: `0dbc0f9`, `f804781`, `0f1c831`, `d7a873f`, `0af7882`, `559f066`, `c5ba32f`, `6b19543`, `5f9a696` e `e168476`.
- Recorte editorial: consistência dos vínculos; migrations 10009–10015 não comprovam reconciliação real dos dados legados. Não divulgar mecanismos internos de autorização no texto público.

## Links internos sugeridos

- [Funcionalidades do GereIgreja](/funcionalidades/) — visão geral da gestão.
- [Perguntas frequentes](/faq/) — apoio ao entendimento do produto.
- Rotas confirmadas em `core/urls.py`; conteúdo e resposta em produção não consultados. Não linkar ferramentas administrativas ou auditorias internas.

## Conferir antes da publicação

- Preparação dos registros legados no alvo de publicação, escopo final da versão e categoria cadastrada. Manter não publicado até autorização expressa.
