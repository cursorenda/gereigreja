# ADR-02 — Contexto de Atuação como camada de sessão sobre autorização existente

**Status:** Aceito  
**Data da decisão:** 10/11/2026  
**Implementação para usuários reais:** Planejada

## Contexto

Um usuário pode acumular atuações como Pastor Presidente, Pastor Local e Tesoureiro, além de vínculos departamentais. As permissões atuais são aditivas e respeitam o escopo de cada concessão. O usuário precisa indicar em qual atuação quer trabalhar, mantendo a mesma identidade autenticada e distinguindo a igreja ou o ministério relevante.

## Decisão

O Contexto de Atuação será uma camada de seleção e restrição da experiência sobre as permissões reais. A autorização continuará vindo das políticas canônicas existentes, que deverão ser avaliadas no backend. A seleção expressa a intenção do usuário e jamais concede acesso por si só.

```text
PERMISSÕES REAIS ∩ CONTEXTO SELECIONADO = EXPERIÊNCIA EFETIVA
```

Em produção, cada pessoa usará um `User`, um login e poderá ter múltiplas atuações válidas, com apenas uma ativa por vez. A troca entre contas `demo_*` na Fase 1 serve ao laboratório visual. O fluxo real manterá a conta autenticada ao trocar de atuação.

### Derivação e sessão

A primeira versão derivará atuações das fontes existentes, sem criar um model `ContextoAtuacao`. Conforme a atuação, as fontes poderão incluir `User.groups`, `PerfilUsuario`, `PerfilUsuario.igrejas_permitidas`, `Ministerio`, `Igreja`, `Pessoa`, `MembroCargo`, `DepartamentoVinculo` e as políticas canônicas. Essa derivação reaproveita os vínculos vigentes e evita uma segunda fonte de concessões.

A sessão armazenará somente uma chave mínima, por exemplo `contexto_atuacao = "tesoureiro:igreja:12"`. Permissões calculadas jamais serão persistidas na sessão. A cada requisição que use o contexto, o backend revalidará a chave contra as atuações atuais do usuário e seu escopo. Se a atuação deixar de ser válida, o sistema limpará a chave, negará o uso daquele contexto e solicitará nova escolha. Esse comportamento aplica fail closed.

### Igreja ativa e departamentos

A igreja poderá integrar a atuação, como em “Pastor Local — Igreja Sede” ou “Tesoureiro — Congregação X”. A Fase 2 inicial manterá o seletor de igreja. A integração será progressiva porque o significado de `igreja_ativa=None` varia entre os módulos. Cada integração deverá manter o isolamento entre ministérios e igrejas.

`DepartamentoVinculo`, `Cargo` e `DepartamentoCapacidade` não concedem autorização operacional automaticamente. Um card departamental pode representar a atuação organizacional e levar ao Hub do Departamento. As ações no Hub continuarão sujeitas às políticas de autorização aplicáveis.

### Fluxo planejado

1. Após o login, o backend resolve as atuações válidas para o usuário.
2. Com zero atuações, segue o fluxo apropriado sem conceder autorização operacional. Com uma atuação, ativa-a automaticamente. Com duas ou mais, apresenta os cards Premium 2.
3. A escolha explícita é enviada por POST com CSRF. O backend revalida a atuação, salva apenas a chave mínima na sessão e redireciona para um destino contextual seguro.
4. A ação **Trocar atuação** abre a mesma interface dentro do sistema, sem exigir novo login.

### Segurança

- O contexto só pode restringir permissões vigentes. Toda ação continua sujeita à política do backend.
- IDs recebidos do cliente identificam a seleção solicitada. O backend deriva o escopo a partir da identidade autenticada e dos vínculos vigentes, preservando o isolamento entre ministérios e igrejas.
- Toda troca explícita exige POST com proteção CSRF. Os destinos são definidos pelo servidor e validados para o contexto.
- A sessão guarda somente a chave, que é revalidada antes de qualquer uso. Um contexto inválido é removido e tem o uso negado.

## Alternativas consideradas e rejeitadas

| Alternativa | Motivo |
|---|---|
| Contas separadas por função | Fragmentariam identidade, vínculos e histórico de auditoria. |
| Criar `ContextoAtuacao` na primeira versão | Duplicaria informações deriváveis e exigiria sincronização com as fontes vigentes. |
| Usar um dropdown como experiência principal | Daria menos espaço para distinguir atuações por escopo e descrição antes de escolher. |
| Transformar `DepartamentoVinculo` em permissão | Confundiria vínculo organizacional com concessão de acesso operacional. |
| Guardar as permissões efetivas completas na sessão | Manteria permissões obsoletas após mudanças de vínculos ou políticas. |
| Copiar a troca de usuários do Demo para produção | Alteraria a identidade autenticada a cada seleção e comprometeria a atribuição das ações ao usuário real. |

## Consequências

- A interface explicita a atuação escolhida e reduz a confusão de escopo. Um mesmo login atende papéis distintos, com reuso das políticas existentes e integração gradual com o seletor de igreja.
- A revalidação a cada requisição que usa o contexto tem custo e exige testes de segurança adicionais. A integração com a igreja ativa precisa avançar por módulo. Módulos que ignorem o contexto ou a política aplicável podem produzir acesso ou experiências inconsistentes.

## Documentos relacionados

- [Usuários](../apps/09-Usuarios.md)
- [Departamentos](../apps/05-Departamentos.md)
- [Cards](../design-system/10-Cards.md)
- [Autorização e Controle de Acesso](../seguranca/04-Autorizacao-e-Controle-de-Acesso.md)
- [Segurança Multi-Tenant](../seguranca/05-Seguranca-Multi-Tenant.md)
- [Segurança da Aplicação](../seguranca/06-Seguranca-da-Aplicacao.md)
