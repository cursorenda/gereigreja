# Assinatura mensal: gestão e regularização com regras claras

- **Slug proposto:** `assinatura-mensal-gestao-regularizacao`
- **Resumo:** O pacote comercial candidato reúne contratação mensal, gestão da assinatura e regularização, com sete dias de carência após a primeira falha e cancelamento ao fim do período pago.
- **Categoria:** Novidades do Produto (`novidades-do-produto`). Prevista na migration inicial do blog; cadastro atual não consultado.
- **Palavras-chave:** assinatura GereIgreja, plano mensal, regularização de pagamento, gestão da assinatura
- **Meta description proposta:** Entenda as regras de assinatura mensal, carência e regularização preparadas para a v1.16.0 candidata do GereIgreja, ainda não publicada.
- **Versão candidata:** v1.16.0 — não lançada, sem data de publicação.
- **Status:** Rascunho — não publicado (`publicado=False`; sem data de publicação), condicionado aos aceites C3/C4.
- **Módulos:** Assinaturas, Contas e controle de acesso aos módulos contratados.
- **Benefício:** Compreender o que acontece na contratação, na pendência de pagamento, na regularização e no cancelamento.
- **Imagem sugerida:** Gestão de assinatura em ambiente sintético, sem dados de pagamento, links privados ou identificadores operacionais; capa de 1200 × 630 px. Não produzir imagem nesta etapa.

## Texto completo

Uma assinatura precisa ter regras compreensíveis tanto para o uso normal quanto para os momentos em que um pagamento exige atenção.

O pacote comercial da v1.16.0 candidata foi preparado para oferecer o plano Pioneiro gratuito e novas contratações pagas exclusivamente mensais. A gestão inclui consulta de faturas, atualização do meio de pagamento e regularização autorizada.

Na primeira falha de pagamento, começa uma carência de sete dias. Falhas adicionais não reiniciam nem encurtam esse prazo. Durante a carência, os direitos contratuais vigentes são preservados.

Se o pagamento continuar pendente após o prazo, os módulos pagos ficam suspensos. Login, gestão da assinatura, faturas e os caminhos autorizados de regularização permanecem acessíveis.

Quando um pagamento é confirmado e conferido pelo sistema, os direitos compatíveis podem ser restabelecidos. Essa conferência, por si só, não cria uma nova cobrança.

O cancelamento voluntário está previsto para o fim do período pago, sem prorrateio ou reembolso automático decorrente desse cancelamento. Falhas de pagamento não são tratadas como confirmação de encerramento da assinatura.

Novas contratações anuais e trocas voluntárias de plano ou ciclo permanecem fora do escopo inicial. Contratos históricos exigem preservação de suas condições.

Essas regras estão implementadas no desenvolvimento, mas a homologação integrada ainda tem pendências. O artigo não anuncia a abertura comercial nem a disponibilidade do pacote.

## Referências de revisão — não integrar ao artigo público

- Autoridade funcional: [Configurações e assinatura](../../../apps/10-Configuracoes.md); [changelog não publicado](../../../../CHANGELOG.md).
- Implementação local: [contratação](../../../../configuracao/services_contratacao_stripe.py), [alterações pagas](../../../../configuracao/services_alteracoes_pagas.py), [Pioneiro](../../../../configuracao/services_pioneiro.py), [assinatura](../../../../configuracao/services_assinatura.py) e [gestão](../../../../configuracao/templates/configuracao/assinatura/gerenciar_assinatura.html).
- **Commit de suporte posterior aos 53 históricos:** `8b6c526212ceda37a3c9df448647820c4d26dd48` (Grupo 1: serviços comerciais, migrations e regressões). O código foi registrado apenas localmente; isso não comprova envio ao servidor, deploy ou conclusão dos aceites C3/C4.
- Evidências offline e de Test Mode não equivalem à homologação produtiva. Permanecem pendentes os aceites C3/C4, a configuração produtiva aplicável e a aprovação de publicação.
- Recorte editorial: assinatura do GereIgreja; não confundir com o módulo de finanças da igreja. Não incluir preço de fixture como preço comercial, data de abertura ou acesso Live não comprovado.

## Links internos sugeridos

- [Planos do GereIgreja](/planos/) — somente após conferir a correspondência entre a página e a oferta comercial aprovada.
- [Perguntas frequentes](/faq/) — conferir alinhamento com as regras definitivas.
- [Termos e condições](/termos-condicoes/) — conferir texto jurídico público antes da publicação.
- Rotas confirmadas em `core/urls.py`; conteúdo, disponibilidade em produção e configuração do Portal não consultados nesta etapa.

## Conferir antes da publicação

- Aceites C3/C4, oferta comercial, links jurídicos, configuração produtiva do Portal, categoria cadastrada e versão liberada. A autorização editorial não autoriza operações financeiras. Manter não publicado até autorização expressa.
