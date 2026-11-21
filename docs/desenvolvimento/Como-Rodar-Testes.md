# Como rodar os testes localmente (banco em memória)

Para rodar os testes do Django localmente, sem depender do PostgreSQL, utilize o banco SQLite em memória já configurado no projeto.

## Comando recomendado (padrão Django)

Execute no terminal, na raiz do projeto:

```
python manage.py test --settings=core.settings_test
```

- Isso garante que os testes rodem com banco de dados isolado, rápido e sem afetar dados reais.
- Não é necessário criar ou configurar banco de dados manualmente.

## Comando equivalente (pytest)

Quando houver necessidade de descoberta mais robusta por pacote/pasta de testes,
utilize o pytest com o mesmo settings de teste:

```
python -m pytest -q
```

Exemplo por escopo:

```
python -m pytest core -q
```

- O projeto já possui `pytest.ini` com `DJANGO_SETTINGS_MODULE = core.settings_test`.
- Este modo evita inconsistências pontuais de descoberta em alguns rótulos do `manage.py test`.

## Comando oficial padronizado (equipe/CI)

Para manter consistência entre máquinas e pipeline, use o runner padrão do projeto:

```
python scripts/automation/test_runner.py
```

Exemplo por escopo:

```
python scripts/automation/test_runner.py core
```

## Observações
- O arquivo `core/settings_test.py` já está pronto para isso.
- Testes que precisam executar migrations reais devem usar `core.settings_test_migrations`, também com SQLite em memória.
- Sempre utilize o parâmetro `--settings` para evitar que os testes rodem no banco de produção.
- Comandos locais que não sejam testes usam `core.settings_local` por padrão e nunca carregam o `.env`.

---

**Executor:**
- Qualquer desenvolvedor local.
- Não requer acesso ao PostgreSQL nem variáveis de ambiente do Render.

---

Dúvidas? Consulte este arquivo ou peça orientação ao responsável técnico.

## Ensaio de locks em PostgreSQL descartável

SQLite não comprova locks de PostgreSQL. O módulo
`tests.test_postgresql_pastoral_locking` usa conexões e transações distintas,
eventos explícitos e espera observada no servidor; seus cenários PostgreSQL são
ignorados no SQLite. Ele verifica constraints SQL, PROTECT do ORM separadamente
das FKs, CAS/ABA, composição dos builders e proteção de User contra update/delete.

O ensaio requer autorização específica, cluster/bancos novos e descartáveis,
host loopback e credenciais exclusivas fora do repositório. Nunca usar `.env`,
o SQLite persistente ou banco existente/compartilhado. Settings temporário deve
derivar de `core.settings_test_migrations`, manter migrations reais habilitadas e
definir somente os aliases PostgreSQL descartáveis. Não alterar `settings_local`.

Para testar os helpers de seed/QA nesse ambiente, a configuração temporária
precisa ter nome `core.settings_test*` e declarar os nomes exatos dos bancos de
teste em `DISPOSABLE_POSTGRES_TEST_DATABASES`. O helper ainda exige
`permitir_settings_test=True`; os comandos operacionais não habilitam essa flag.
Host fora de loopback, banco fora da allowlist ou settings operacional continuam
bloqueados. Essa exceção serve somente ao ensaio, não ao provisionamento real.

Preparar cada alias com as migrations reais no próprio banco antes de testar
serviços multi-db. Migrations históricas que ignoram o alias devem ser registradas
como limitação separada, nunca mascaradas com `--fake`. Ao terminar, destruir
somente o cluster criado para o ensaio e conferir o hash do SQLite persistente.

Na PG1, `agenda/0003_set_igreja_agendaeventos.py` consultou `default` ao migrar
`secondary`, usando estado histórico contra schema já atualizado. O ensaio dos
serviços preparou cada banco isoladamente como `default` antes de reutilizar os
aliases; isso não comprova que toda migration histórica respeita multi-db.
Sequências PostgreSQL não voltam com rollback: fixtures que exigem PKs coincidentes
devem prepará-los explicitamente. Também não encadear `cursor.execute().fetchall()`:
executar e buscar o resultado são chamadas separadas na API portátil.
