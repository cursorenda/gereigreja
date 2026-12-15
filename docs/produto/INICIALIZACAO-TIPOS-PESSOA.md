# Inicialização dos tipos padrão de pessoa

## Objetivo
Garantir os tipos canônicos de `TipoPessoa` usados pelo cadastro/fluxos:
- `Membro`
- `Visitante`
- `Congregado`

Sem criar duplicatas e sem alterar tipos/registros existentes.

## Ponto único de inicialização
Serviço compartilhado: `secretaria.services_tipos_pessoa.garantir_tipos_pessoa_padrao()`.

Regras:
- Confere correspondências **exatas** e **sem distinção de maiúsculas** antes de gravar.
- Se houver **grafia divergente** ou **mais de uma correspondência** para um nome canônico: **reporta conflito e não grava nada** naquela execução.
- Não remove/renomeia tipos existentes.
- Preserva `Novo Convertido`, `Obreiro` e tipos personalizados quando já existem.
- Preserva IDs e vínculos de pessoas (`tipo_pessoa_id`).

## Comando de gestão
```bash
python manage.py garantir_tipos_pessoa
```

Saída:
- cria apenas os canônicos ausentes;
- informa os que já existiam (exatos);
- em conflito, retorna erro e não grava.

## Onde entra

| Ambiente | Como entra | Quando executar |
|---|---|---|
| Preparação local | `popular_ambiente_local` chama o serviço compartilhado antes de criar dados sintéticos locais. Também pode ser executado manualmente. | Ao preparar/recriar ambiente local (antes/depois conforme rotina do comando; o comando já garante). Execução manual: `python manage.py garantir_tipos_pessoa --settings=core.settings_local`. |
| Demo | `popular_demo` chama o serviço compartilhado antes de criar membros demo. Também pode ser executado manualmente. | Ao preparar/repopular ambiente demo. |
| Instalação nova (setup) | Executar o comando explicitamente no procedimento de setup/bootstrap da instalação. | **Após migrations** (`migrate`) e **antes** de abrir cadastro/fluxos que dependem dos tipos (ex.: cadastro premium, cadastro de visitante). Ex.: `python manage.py migrate && python manage.py garantir_tipos_pessoa`. |

## Escopo coberto por esta mudança
- **Passa a executar automaticamente** (quando esses comandos forem usados): preparação local (`popular_ambiente_local`) e demo (`popular_demo`).
- **Instalação nova**: passa a ficar coberta **somente quando o setup executar** `garantir_tipos_pessoa` (ou um dos comandos de preparação que o chamam). Não há migration automática de dados.

## Validação recomendada (DB descartável)
1. Base vazia: comando cria `Membro, Visitante, Congregado`.
2. Segunda execução: sem duplicatas.
3. Base com tipos personalizados/pessoas vinculadas: preserva IDs/nomes/vínculos e tipos existentes.
4. Conflito de grafia/duplicidade case-insensitive: comando falha e não grava.
5. Formulário de cadastro premium mostra os 3 tipos; fluxo de visitante encontra `Visitante`.
