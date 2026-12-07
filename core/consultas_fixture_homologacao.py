"""SQL opt-in da fixture a63388b04844. Não importa Django nem abre conexão.

O esquema mínimo é confrontado com models E MigrationLoader(None) nos testes.
O auditor aceita somente o subconjunto SELECT usado neste catálogo; não é um
parser SQL genérico nem uma autorização para executar consultas arbitrárias.
"""
from dataclasses import dataclass
import re

from homologar_assinatura_existente import RUN, CUSTOMER


@dataclass(frozen=True)
class Tabela:
    modelo: str
    pk: str
    colunas: tuple
    fks: tuple = ()


def tabela(modelo, pk, colunas, **fks):
    return Tabela(modelo, pk, tuple(colunas.split()), tuple(fks.items()))


ESQUEMA = {
    'configuracao_ministerio': tabela('configuracao.Ministerio', 'id',
        'id ativo administrador_principal_id stripe_customer_id', administrador_principal_id=('auth_user', 'id')),
    'configuracao_igreja': tabela('configuracao.Igreja', 'id', 'id ministerio_id',
        ministerio_id=('configuracao_ministerio', 'id')),
    'secretaria_pessoa': tabela('secretaria.Pessoa', 'chave', 'chave igreja_id status_pessoa_id',
        igreja_id=('configuracao_igreja', 'id'), status_pessoa_id=('secretaria_statuspessoa', 'id')),
    'secretaria_statuspessoa': tabela('secretaria.StatusPessoa', 'id', 'id nome'),
    'auth_user': tabela('auth.User', 'id', 'id username is_active is_superuser'),
    'configuracao_perfilusuario': tabela('configuracao.PerfilUsuario', 'id', 'id user_id ministerio_id',
        user_id=('auth_user', 'id'), ministerio_id=('configuracao_ministerio', 'id')),
    'auth_group': tabela('auth.Group', 'id', 'id name'),
    'auth_user_groups': tabela('auth.User_groups', 'id', 'id user_id group_id',
        user_id=('auth_user', 'id'), group_id=('auth_group', 'id')),
    'auth_permission': tabela('auth.Permission', 'id', 'id'),
    'auth_group_permissions': tabela('auth.Group_permissions', 'id', 'id group_id permission_id',
        group_id=('auth_group', 'id'), permission_id=('auth_permission', 'id')),
    'auth_user_user_permissions': tabela('auth.User_user_permissions', 'id', 'id user_id permission_id',
        user_id=('auth_user', 'id'), permission_id=('auth_permission', 'id')),
    'configuracao_plano': tabela('configuracao.Plano', 'id',
        'id codigo_plano ativo preco_mensal limite_membros limite_igrejas stripe_price_id_mensal '
        'stripe_product_id permite_modulo_secretaria permite_modulo_agenda permite_modulo_eventos '
        'permite_modulo_financeiro permite_modulo_escola_biblica permite_modulo_comunicacao'),
    'configuracao_assinaturaministerio': tabela('configuracao.AssinaturaMinisterio', 'id',
        'id ministerio_id plano_id status ciclo_pagamento id_transacao_gateway data_inicio data_fim',
        ministerio_id=('configuracao_ministerio', 'id'), plano_id=('configuracao_plano', 'id')),
    'configuracao_alteracaoassinaturapaga': tabela('configuracao.AlteracaoAssinaturaPaga', 'id',
        'id ministerio_id plano_solicitado_id stripe_customer_id stripe_subscription_id stripe_invoice_id '
        'valor_minor moeda estado_pagamento estado_ativacao periodo_inicio periodo_fim',
        ministerio_id=('configuracao_ministerio', 'id'), plano_solicitado_id=('configuracao_plano', 'id')),
    'configuracao_historicoassinatura': tabela('configuracao.HistoricoAssinatura', 'id',
        'id ministerio_id plano_id alteracao_paga_id stripe_invoice_id status valor data_inicio data_fim',
        ministerio_id=('configuracao_ministerio', 'id'), plano_id=('configuracao_plano', 'id'),
        alteracao_paga_id=('configuracao_alteracaoassinaturapaga', 'id')),
    'configuracao_eventostripeprocessado': tabela('configuracao.EventoStripeProcessado', 'id',
        'id ministerio_id evento_id tipo objeto_id', ministerio_id=('configuracao_ministerio', 'id')),
    'configuracao_onboardingstatus': tabela('configuracao.OnboardingStatus', 'id',
        'id usuario_id etapa_atual etapas_concluidas data_inicio data_ultima_acao', usuario_id=('auth_user', 'id')),
}


@dataclass(frozen=True)
class Consulta:
    nome: str
    sql: str
    params: tuple
    escopo: tuple
    minimo: int = 1
    maximo: int | None = 1
    pk_alias: str | None = None


def consulta(nome, projection, source, where, params, escopo, *, order='', minimo=1, maximo=1, pk=None):
    sql = f'SELECT {projection} FROM {source} WHERE {where}'
    if order:
        sql += ' ORDER BY ' + order
    return Consulta(nome, sql, params, escopo, minimo, maximo, pk)


_PESSOA_FROM = ('secretaria_pessoa p JOIN configuracao_igreja i ON i.id=p.igreja_id '
                'JOIN secretaria_statuspessoa s ON s.id=p.status_pessoa_id')
_GRUPOS_FROM = ('auth_group g JOIN auth_user_groups ug ON ug.group_id=g.id '
                'JOIN auth_user u ON u.id=ug.user_id '
                'JOIN configuracao_perfilusuario pf ON pf.user_id=u.id')
_PLANO_FROM = ('configuracao_plano pl JOIN configuracao_assinaturaministerio a ON a.plano_id=pl.id')
_ONBOARD_FROM = ('configuracao_onboardingstatus o JOIN auth_user u ON u.id=o.usuario_id '
                'JOIN configuracao_perfilusuario pf ON pf.user_id=u.id')
_DIRETAS_FROM = ('auth_user_user_permissions up JOIN auth_user u ON u.id=up.user_id '
                'JOIN configuracao_perfilusuario pf ON pf.user_id=u.id')

CONSULTAS = {spec.nome: spec for spec in (
    consulta('ministerio', 'm.id,m.ativo,m.administrador_principal_id,m.stripe_customer_id',
        'configuracao_ministerio m', 'm.id=%s', (1,), ('m', 'id'), pk='m'),
    consulta('igrejas', 'i.id,i.ministerio_id', 'configuracao_igreja i',
        'i.ministerio_id=%s', (1,), ('i', 'ministerio_id'), order='i.id', pk='i'),
    consulta('pessoa', 'p.chave,p.igreja_id,s.nome', _PESSOA_FROM,
        'p.chave=%s AND i.ministerio_id=%s', (1, 1), ('i', 'ministerio_id'), pk='p'),
    consulta('consumo', 'COUNT(*)', _PESSOA_FROM,
        'i.ministerio_id=%s AND LOWER(s.nome)=%s', (1, 'ativo'), ('i', 'ministerio_id')),
    consulta('usuario_perfil', 'u.id,u.username,u.is_active,u.is_superuser,pf.id,pf.ministerio_id',
        'auth_user u JOIN configuracao_perfilusuario pf ON pf.user_id=u.id',
        'u.id=%s AND pf.id=%s AND pf.ministerio_id=%s', (1, 1, 1), ('pf', 'ministerio_id'), pk='u'),
    consulta('grupos', 'g.name', _GRUPOS_FROM, 'ug.user_id=%s AND pf.ministerio_id=%s',
        (1, 1), ('pf', 'ministerio_id'), order='g.id', maximo=None),
    consulta('plano', 'pl.id,pl.codigo_plano,pl.ativo,pl.preco_mensal,pl.limite_membros,pl.limite_igrejas,'
        'pl.stripe_price_id_mensal,pl.permite_modulo_secretaria,pl.permite_modulo_agenda,pl.permite_modulo_eventos,'
        'pl.permite_modulo_financeiro,pl.permite_modulo_escola_biblica,pl.permite_modulo_comunicacao',
        _PLANO_FROM, 'a.ministerio_id=%s AND pl.id=%s AND pl.codigo_plano=%s',
        (1, 2, 'p315d_' + RUN), ('a', 'ministerio_id'), pk='pl'),
    consulta('assinatura', 'a.id,a.plano_id,a.status,a.ciclo_pagamento,a.id_transacao_gateway,a.data_inicio,a.data_fim',
        'configuracao_assinaturaministerio a', 'a.ministerio_id=%s', (1,), ('a', 'ministerio_id'), order='a.id', pk='a'),
    consulta('alteracao', 'ap.id,ap.plano_solicitado_id,ap.stripe_customer_id,ap.stripe_subscription_id,'
        'ap.stripe_invoice_id,ap.valor_minor,ap.moeda,ap.estado_pagamento,ap.estado_ativacao,ap.periodo_inicio,ap.periodo_fim',
        'configuracao_alteracaoassinaturapaga ap', 'ap.ministerio_id=%s', (1,), ('ap', 'ministerio_id'), order='ap.id', pk='ap'),
    consulta('historico', 'h.id,h.plano_id,h.alteracao_paga_id,h.stripe_invoice_id,h.status,h.valor,h.data_inicio,h.data_fim',
        'configuracao_historicoassinatura h', 'h.ministerio_id=%s', (1,), ('h', 'ministerio_id'), order='h.id', pk='h'),
    consulta('catalogo_stripe_local', 'pl.stripe_product_id,pl.stripe_price_id_mensal',
        _PLANO_FROM, 'a.ministerio_id=%s AND pl.id=%s AND pl.codigo_plano=%s',
        (1, 2, 'p315d_' + RUN), ('a', 'ministerio_id')),
    consulta('eventos', 'e.evento_id,e.tipo,e.objeto_id', 'configuracao_eventostripeprocessado e',
        'e.ministerio_id=%s', (1,), ('e', 'ministerio_id'), order='e.evento_id', minimo=2, maximo=2),
    consulta('onboarding', 'o.id,o.usuario_id,o.etapa_atual,o.etapas_concluidas,o.data_inicio,o.data_ultima_acao',
        _ONBOARD_FROM, 'o.usuario_id=%s AND pf.ministerio_id=%s', (1, 1), ('pf', 'ministerio_id'), pk='o'),
    consulta('permissoes_grupos', 'g.id,g.name,gp.permission_id',
        _GRUPOS_FROM + ' LEFT JOIN auth_group_permissions gp ON gp.group_id=g.id',
        'ug.user_id=%s AND pf.ministerio_id=%s', (1, 1), ('pf', 'ministerio_id'),
        order='g.id,gp.permission_id', maximo=None, pk='g'),
    consulta('permissoes_diretas', 'up.permission_id', _DIRETAS_FROM,
        'up.user_id=%s AND pf.ministerio_id=%s', (1, 1), ('pf', 'ministerio_id'),
        order='up.permission_id', minimo=0, maximo=None),
)}


def validar_metadados(registry, *, esquema=None):
    """registry vem de apps ou MigrationLoader(None).project_state().apps."""
    for table, spec in (ESQUEMA if esquema is None else esquema).items():
        model = registry.get_model(spec.modelo)
        if model._meta.db_table != table or model._meta.pk.column != spec.pk:
            raise ValueError('pk_metadados_ou_tabela_divergente: ' + table)
        fields = {field.column: field for field in model._meta.concrete_fields}
        if not set(spec.colunas) <= fields.keys():
            raise ValueError('coluna_metadados_divergente: ' + table)
        for column, reference in spec.fks:
            field = fields[column]
            if (not field.is_relation or
                    (field.remote_field.model._meta.db_table, field.target_field.column) != reference):
                raise ValueError('fk_metadados_divergente: ' + table)


# Somente as PKs implícitas destes throughs de auth. Não é uma tolerância
# genérica entre inteiros; a criação histórica deve comprovar BigAutoField.
M2M_AUTH_HISTORICAS = {
    'auth_user_groups': ('auth.User', 'groups'),
    'auth_group_permissions': ('auth.Group', 'permissions'),
    'auth_user_user_permissions': ('auth.User', 'user_permissions'),
}
_TIPOS_PG = {
    'AutoField': 'int4', 'BigAutoField': 'int8', 'BooleanField': 'bool',
    'CharField': 'varchar', 'TextField': 'text', 'DecimalField': 'numeric',
    'IntegerField': 'int4', 'PositiveIntegerField': 'int4',
    'PositiveBigIntegerField': 'int8', 'PositiveSmallIntegerField': 'int2',
    'DateTimeField': 'timestamptz', 'JSONField': 'jsonb',
}


def _tipo_campo(field):
    return (field.target_field if field.is_relation else field).get_internal_type()


def contrato_tipos_postgresql(runtime, historico, criacao_auth):
    """Recebe registries reais; não carrega Django, settings, loader ou banco.

    historico: MigrationLoader(None).project_state().apps; criacao_auth:
    project_state([('auth', '0001_initial')]).apps. Reconstrução ausente/falha
    não possui fallback. O tipo físico é previsão da criação sob a configuração
    auditada, nunca uma afirmação sobre um PostgreSQL ainda não inspecionado.
    """
    validar_metadados(runtime)
    validar_metadados(historico)
    known = {}
    tables = {}
    for table, spec in ESQUEMA.items():
        current = runtime.get_model(spec.modelo)
        past = historico.get_model(spec.modelo)
        cf = {f.column: f for f in current._meta.concrete_fields}
        hf = {f.column: f for f in past._meta.concrete_fields}
        types = {}
        for column in spec.colunas:
            rt, ht = _tipo_campo(cf[column]), _tipo_campo(hf[column])
            if rt != ht:
                if (table not in M2M_AUTH_HISTORICAS or column != 'id'
                        or (rt, ht) != ('AutoField', 'BigAutoField')):
                    raise ValueError('tipo_historico_divergente: ' + table + '.' + column)
                owner, field = M2M_AUTH_HISTORICAS[table]
                created = criacao_auth.get_model(spec.modelo)
                for registry, model in ((runtime, current), (historico, past),
                                        (criacao_auth, created)):
                    parent = registry.get_model(owner)
                    through = parent._meta.get_field(field).remote_field.through
                    if (through is not model or model._meta.auto_created is not parent
                            or model._meta.db_table != table or model._meta.pk.column != 'id'):
                        raise ValueError('origem_m2m_nao_comprovada: ' + table)
                if created._meta.pk.get_internal_type() != 'BigAutoField':
                    raise ValueError('tipo_criacao_nao_comprovado: ' + table)
                created_fields = {f.column: f for f in created._meta.concrete_fields}
                if set(created_fields) != set(spec.colunas):
                    raise ValueError('colunas_criacao_divergentes: ' + table)
                for col, ref in spec.fks:
                    f = created_fields[col]
                    if (not f.is_relation or
                            (f.remote_field.model._meta.db_table, f.target_field.column) != ref
                            or _tipo_campo(f) != _tipo_campo(hf[col])):
                        raise ValueError('fk_criacao_divergente: ' + table)
                known[table] = {'runtime': rt, 'historico': ht,
                                'criacao': 'BigAutoField', 'sql_esperado': 'int8'}
            if ht not in _TIPOS_PG:
                raise ValueError('tipo_sql_nao_auditado: ' + table + '.' + column)
            types[column] = _TIPOS_PG[ht]
        unique = {(spec.pk,)}
        for model, fields in ((current, cf), (past, hf)):
            observed = {(f.column,) for f in fields.values() if f.unique}
            observed.update(tuple(model._meta.get_field(c).column for c in cols)
                            for cols in model._meta.unique_together
                            if all(model._meta.get_field(c).column in spec.colunas for c in cols))
            if model is current:
                previous = observed
            elif previous != observed:
                raise ValueError('unicidade_historica_divergente: ' + table)
            unique.update(observed)
        tables[table] = {'tipos': types, 'unicos': tuple(sorted(unique))}
    return {'tabelas': tables, 'divergencias_conhecidas': known}


def validar_tipos_fisicos(contrato, fisico):
    """Compara somente o contrato fechado de colunas/PK/FK/uniques do ensaio."""
    if set(fisico) != set(ESQUEMA) or set(contrato['tabelas']) != set(ESQUEMA):
        raise ValueError('tabelas_fisicas_divergentes')
    for table, spec in ESQUEMA.items():
        actual, expected = fisico[table], contrato['tabelas'][table]
        if actual['tipos'] != expected['tipos']:
            raise ValueError('tipo_ou_coluna_fisica_divergente: ' + table)
        if actual['pk'] != (spec.pk,):
            raise ValueError('pk_fisica_divergente: ' + table)
        if actual['fks'] != dict(spec.fks):
            raise ValueError('fk_fisica_divergente: ' + table)
        if not {tuple(u) for u in expected['unicos']} <= {tuple(u) for u in actual['unicos']}:
            raise ValueError('unicidade_fisica_divergente: ' + table)


# Planejadas para execução futura, somente após atestação da conexão. Nenhuma
# consulta é executada no import. Schemas e tabelas são valores parametrizados.
SQL_COLUNAS_FISICAS = """SELECT a.attname,t.typname,tn.nspname,a.attnotnull
FROM pg_catalog.pg_class r
JOIN pg_catalog.pg_namespace n ON n.oid=r.relnamespace
JOIN pg_catalog.pg_attribute a ON a.attrelid=r.oid
JOIN pg_catalog.pg_type t ON t.oid=a.atttypid
JOIN pg_catalog.pg_namespace tn ON tn.oid=t.typnamespace
WHERE n.nspname=%s AND r.relname=%s AND r.relkind=%s
AND a.attnum>0 AND NOT a.attisdropped AND a.attname::text=ANY(%s)
ORDER BY a.attnum"""
SQL_CONSTRAINTS_FISICAS = """SELECT c.contype,
ARRAY(SELECT a.attname FROM unnest(c.conkey) WITH ORDINALITY k(num,pos)
JOIN pg_catalog.pg_attribute a ON a.attrelid=c.conrelid AND a.attnum=k.num ORDER BY k.pos),
rn.nspname,rr.relname,
ARRAY(SELECT a.attname FROM unnest(c.confkey) WITH ORDINALITY k(num,pos)
JOIN pg_catalog.pg_attribute a ON a.attrelid=c.confrelid AND a.attnum=k.num ORDER BY k.pos),
c.convalidated
FROM pg_catalog.pg_constraint c
JOIN pg_catalog.pg_class r ON r.oid=c.conrelid
JOIN pg_catalog.pg_namespace n ON n.oid=r.relnamespace
LEFT JOIN pg_catalog.pg_class rr ON rr.oid=c.confrelid
LEFT JOIN pg_catalog.pg_namespace rn ON rn.oid=rr.relnamespace
WHERE n.nspname=%s AND r.relname=%s AND c.contype::text=ANY(%s)
AND (c.contype::text<>%s OR c.conkey <@ ARRAY(
SELECT a.attnum FROM pg_catalog.pg_attribute a
WHERE a.attrelid=r.oid AND a.attname::text=ANY(%s)))"""


def inspecionar_tipos_postgresql(cursor, contrato):
    """Só SELECT de pg_catalog em READ ONLY. Não abre conexão/transação."""
    result = {}
    for table, spec in ESQUEMA.items():
        cursor.execute('SHOW transaction_read_only')
        if cursor.fetchone() != ('on',):
            raise ValueError('read_only_obrigatorio')
        cursor.execute(SQL_COLUNAS_FISICAS, ('public', table, 'r', list(spec.colunas)))
        columns = cursor.fetchall()
        if (len(columns) != len(spec.colunas) or
                any(namespace != 'pg_catalog' for _, _, namespace, _ in columns)
                or not any(col == spec.pk and notnull for col, _, _, notnull in columns)):
            raise ValueError('colunas_catalogo_divergentes: ' + table)
        cursor.execute(SQL_CONSTRAINTS_FISICAS,
                       ('public', table, ['p', 'u', 'f'], 'f', [c for c, _ in spec.fks]))
        constraints = cursor.fetchall()
        pks, fks, uniques = [], {}, []
        for kind, cols, ns, target, targets, validated in constraints:
            if not validated:
                raise ValueError('constraint_nao_validada: ' + table)
            if kind == 'p': pks.append(tuple(cols))
            if kind in ('p', 'u'): uniques.append(tuple(cols))
            if kind == 'f':
                if ns != 'public' or len(cols) != 1 or len(targets) != 1 or cols[0] in fks:
                    raise ValueError('fk_catalogo_divergente: ' + table)
                fks[cols[0]] = (target, targets[0])
        if len(pks) != 1:
            raise ValueError('pk_catalogo_divergente: ' + table)
        result[table] = {'tipos': {c: t for c, t, _, _ in columns},
                         'pk': pks[0], 'fks': fks, 'unicos': tuple(uniques)}
    validar_tipos_fisicos(contrato, result)
    return result


_REF = r'([a-z_][a-z_0-9]*)\.([a-z_][a-z_0-9]*)'


def auditar_sql(spec, *, sql=None, params=None):
    sql = spec.sql if sql is None else sql
    params = spec.params if params is None else params
    if (not sql.startswith('SELECT ') or any(token in sql for token in (';', '--', '/*', "'", '"'))
            or re.search(r'\b(OR|UNION|WITH|INSERT|UPDATE|DELETE|TRUNCATE|DROP|ALTER|CREATE|CALL|DO)\b', sql, re.I)
            or len(re.findall(r'\bSELECT\b', sql, re.I)) != 1):
        raise ValueError('operacao_sql_nao_permitida')
    if tuple(params) != spec.params or sql.count('%s') != len(params):
        raise ValueError('parametros_fora_da_fixture')
    match = re.fullmatch(r'SELECT (.+) FROM (.+) WHERE (.+?)(?: ORDER BY (.+))?', sql)
    if not match:
        raise ValueError('formato_sql_nao_suportado')
    projection, source, where, order = match.groups()
    first = re.match(r'([a-z_][a-z_0-9]*) ([a-z_][a-z_0-9]*)', source)
    if not first:
        raise ValueError('tabela_ou_alias_invalido')
    aliases = {first[2]: first[1]}
    remaining = source[first.end():]
    joins = []
    while remaining:
        join = re.match(r' (?:LEFT JOIN|JOIN) ([a-z_][a-z_0-9]*) ([a-z_][a-z_0-9]*) ON '
                        + _REF + '=' + _REF, remaining)
        if not join or join[2] in aliases:
            raise ValueError('join_nao_suportado')
        endpoints = (join[3], join[5])
        if join[2] not in endpoints or not any(alias in aliases for alias in endpoints):
            raise ValueError('join_incorreto')
        aliases[join[2]] = join[1]
        joins.append(((join[3], join[4]), (join[5], join[6])))
        remaining = remaining[join.end():]
    if any(table not in ESQUEMA for table in aliases.values()):
        raise ValueError('tabela_nao_auditada')
    for alias, column in re.findall(_REF, sql):
        if alias not in aliases or column not in ESQUEMA[aliases[alias]].colunas:
            raise ValueError('coluna_inexistente: ' + alias + '.' + column)
    def fk_matches(left, right):
        return dict(ESQUEMA[aliases[left[0]]].fks).get(left[1]) == (aliases[right[0]], right[1])
    for left, right in joins:
        if not fk_matches(left, right) and not fk_matches(right, left):
            raise ValueError('join_incorreto')
    columns = projection.split(',')
    if any(not re.fullmatch(_REF, column) and column != 'COUNT(*)' for column in columns):
        raise ValueError('projecao_ou_funcao_nao_permitida')
    if spec.pk_alias:
        pk = ESQUEMA[aliases[spec.pk_alias]].pk
        if columns[0] != spec.pk_alias + '.' + pk:
            raise ValueError('pk_incorreta')
    filters = []
    for condition in where.split(' AND '):
        filtered = re.fullmatch(r'(?:LOWER\(' + _REF + r'\)|' + _REF + r')=%s', condition)
        if not filtered:
            raise ValueError('filtro_sem_parametrizacao')
        filters.append((filtered[1] or filtered[3], filtered[2] or filtered[4]))
    if spec.escopo not in filters:
        raise ValueError('filtro_ministerial_ausente')
    if params[filters.index(spec.escopo)] != 1:
        raise ValueError('ministerio_fora_da_fixture')
    if order and any(not re.fullmatch(_REF, item) for item in order.split(',')):
        raise ValueError('ordenacao_nao_suportada')
    return aliases


def validar_resultado(spec, rows):
    if len(rows) < spec.minimo or (spec.maximo is not None and len(rows) > spec.maximo):
        raise ValueError('cardinalidade_divergente: ' + spec.nome)
    width = spec.sql.split(' FROM ', 1)[0].count(',') + 1
    if any(len(row) != width for row in rows):
        raise ValueError('colunas_resultado_divergentes: ' + spec.nome)
    if spec.nome == 'consumo' and rows != [(1,)]:
        raise ValueError('consumo_da_fixture_divergente')


def executar_consulta(cursor, nome):
    """O chamador deve atestar antes a conexão local com o helper da 8L.

    Nenhuma conexão ou transação é criada aqui. O PostgreSQL exige READ ONLY;
    só nomes do catálogo são aceitos, sem parâmetros/SQL arbitrários do usuário.
    """
    spec = CONSULTAS[nome]
    auditar_sql(spec)
    cursor.execute('SHOW transaction_read_only')
    if cursor.fetchone() != ('on',):
        raise ValueError('read_only_obrigatorio')
    cursor.execute(spec.sql, spec.params)
    rows = cursor.fetchall()
    validar_resultado(spec, rows)
    return rows
