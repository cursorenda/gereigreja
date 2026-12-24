# Aviso aos usuários — Novidades v1.16.0 e correções v1.16.1

> Rascunho histórico recuperado em 24/12/2026. As referências à publicação e aos testes representam o estado registrado à época, não uma validação atual. Antes de usar, verificar duplicidades no blog, disponibilidade e comportamento dos fluxos na versão vigente, links, categoria e slug; não publicar sem autorização editorial específica.

**Status:** Rascunho para revisão — não publicado.

## Texto sugerido

Temos novidades no GereIgreja para quem atua em mais de uma frente na igreja.

### O que ficou melhor na v1.16.0

- **Escolha e troca de atuação com a mesma conta:** você pode usar a mesma conta e escolher com qual atuação quer trabalhar no momento. *Atuação* é o papel que você está exercendo em uma igreja específica — por exemplo, “Secretário(a) na Igreja Sede” ou “Professor(a) da EBD na Congregação”.
- **Atuação ativa visível na Secretaria:** a Secretaria passa a mostrar qual atuação está em uso, para você saber em qual contexto está trabalhando.
- **Rotina da EBD conforme o papel selecionado:** a EBD acompanha a atuação escolhida, mostrando a rotina de acordo com o papel selecionado (por exemplo, quem atua como professor vê o que faz sentido para a sua turma/rotina).

### Correções aplicadas na v1.16.1

- **Visitação:** Corrigimos um erro que podia ocorrer ao salvar visitas em alguns cenários.
- **Convites de acesso:** ao aceitar um convite sem permissão/atuação definida, o acesso não é liberado automaticamente. O usuário é direcionado para a etapa de aguardando acesso/aprovação, mantendo a segurança.
- **Clareza das telas:** fizemos ajustes de textos e uso em telas da Secretaria, Configuração e Usuários para deixar as informações mais claras.

Se você notar algum comportamento diferente ao registrar visita, aceitar convite ou acessar a Secretaria, registre o caso com horário, perfil usado, atuação/igreja e o que estava tentando fazer para que a equipe possa validar.

## Observações internas (não publicar)

- v1.16.0: publicada em produção (Render) no commit `358422c`. Deploy concluído no Render em 10/12/2026 às 00h08 (horário de Brasília).
- v1.16.1: publicada no Render (commit `da866cf`, deploy `dep-dcduuia9lscs73883lu0`, 11/12/2026 09:42 BRT). Smoke técnico inicial: página inicial HTTP 200; build sem migrations.
- Visitação (detalhe técnico): erro específico ocorria ao salvar visita quando o sistema recebia ID com formatação localizada (ex.: `1.125`).
- Ainda pendente: smoke test autenticado em produção (Visitação, aceite de convite sem grupo, acesso da Secretaria pelo Admin Ministério).
- Não incluir no material público funcionalidades comerciais ainda em homologação (C3/C4/Stripe Live Mode).
- Não prometer correção de incidentes não relacionados (ex.: relatório de reunião de membros vazio segue em investigação).
