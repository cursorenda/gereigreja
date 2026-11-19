"""Inventário conservador de writers reconhecíveis; complemento aos guards ORM.

Não resolve fluxo interprocedural arbitrário, eval, aliases opacos ou todo SQL
dinâmico. Não é uma sandbox Python nem substitui runtime guards/constraints.
"""
import ast


SERVICE = 'secretaria/services_pessoa_usuario.py'
GUARDS = 'secretaria/pessoa_usuario_guards.py'
SPECIAL = 'tests/support/pessoa_usuario.py'
PRIVATE = '_update_usuario_projection'
USER_FIELDS = {'usuario', 'usuario_id'}
HISTORICAL_TEST_SCOPES = {
    ('tests/test_pessoa_usuario_guards.py', 'test_historical_rendered_model_is_not_intercepted'),
}


def encontrar_writers_pessoa_usuario(source, path):
    tree = ast.parse(source)
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    models = {'Pessoa', 'Membro'}
    names = {'pessoa', 'membro', 'person', 'member', 'persona', 'obj', 'p', 'm'}
    dictionaries = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            models.update(alias.asname or alias.name for alias in node.names if alias.name in models)

    def scope(node):
        function = cls = None
        while node in parents:
            node = parents[node]
            if function is None and isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                function = node.name
            if cls is None and isinstance(node, ast.ClassDef):
                cls = node.name
        return function, cls

    def receiver(node):
        if isinstance(node, ast.Call):
            return receiver(node.func)
        if isinstance(node, ast.Attribute):
            label = ast.unparse(node)
            return label in names or node.attr.startswith(('pessoa', 'membro', 'person')) or receiver(node.value)
        return isinstance(node, ast.Name) and node.id in models | names

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(node.value, ast.Dict):
                    dictionaries[ast.unparse(target)] = node.value
                if isinstance(node.value, ast.Call) and receiver(node.value.func):
                    names.add(ast.unparse(target))

    def mentions_field(value):
        if isinstance(value, ast.Name) and value.id in dictionaries:
            value = dictionaries[value.id]
        return any(isinstance(n, ast.Constant) and n.value in USER_FIELDS
                   for n in ast.walk(value) if isinstance(n, ast.Constant) and isinstance(n.value, str))

    def negative_test(node):
        if not (path.startswith('tests/') or '/tests/' in path):
            return False
        while node in parents:
            node = parents[node]
            if isinstance(node, ast.With):
                for item in node.items:
                    call = item.context_expr
                    if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr in ('assertRaises', 'assertRaisesMessage'):
                        if call.args and ast.unparse(call.args[0]).split('.')[-1] == 'EscritaDiretaPessoaUsuario':
                            return True
        return False

    def allowed_write(node):
        function, cls = scope(node)
        return (
            path == SERVICE and function == '_atualizar_projecao'
            or path == GUARDS and cls == 'PessoaQuerySet' and function == PRIVATE
            or path == SPECIAL and function == '_forcar_projecao_para_teste'
            or (path, function) in HISTORICAL_TEST_SCOPES
            or negative_test(node)
        )

    violations = []
    for node in ast.walk(tree):
        test_path = path.startswith('tests/') or '/tests/' in path or path.split('/')[-1] == 'conftest.py'
        imported = ([node.module or ''] if isinstance(node, ast.ImportFrom)
                    else [alias.name for alias in node.names] if isinstance(node, ast.Import) else [])
        if not test_path and any(name.startswith('tests.support.pessoa_usuario') for name in imported):
            violations.append((node.lineno, 'suporte test-only importado pelo produto'))
        if isinstance(node, ast.Attribute) and node.attr == PRIVATE and path != SERVICE:
            violations.append((node.lineno, 'referência à primitiva privada fora do serviço central'))
        if isinstance(node, ast.Call):
            callee = node.func
            if isinstance(callee, ast.Name) and callee.id in ('getattr', 'hasattr') and len(node.args) > 1:
                if isinstance(node.args[1], ast.Constant) and node.args[1].value == PRIVATE and path != SERVICE:
                    violations.append((node.lineno, 'lookup da primitiva privada fora do serviço'))
            if isinstance(callee, ast.Attribute) and callee.attr == PRIVATE:
                if path != SERVICE:
                    violations.append((node.lineno, 'primitiva privada fora do serviço central'))
                continue
            if isinstance(callee, ast.Name) and callee.id == PRIVATE:
                if path != SERVICE:
                    violations.append((node.lineno, 'alias da primitiva privada fora do serviço'))
                continue
            kws = {kw.arg: kw.value for kw in node.keywords if kw.arg}
            is_person = receiver(callee)
            method = callee.attr if isinstance(callee, ast.Attribute) else None
            if method in ('update', 'bulk_update', 'bulk_create') and node.args and receiver(node.args[0]):
                # Também reconhece chamada não ligada de QuerySet sobre um QS
                # de Pessoa, que contornaria o dispatch do override público.
                is_person = True
            function, cls = scope(node)
            if cls == 'PessoaQuerySet' and method == 'update':
                is_person = True
            writes = False
            if is_person and (method in ('create', 'update', 'get_or_create', 'update_or_create') or isinstance(callee, ast.Name) and callee.id in models):
                writes = any(key in kws and (method == 'update' or not isinstance(kws[key], ast.Constant) or kws[key].value is not None) for key in USER_FIELDS)
                writes |= any(kw.arg in ('defaults', 'create_defaults', None) and mentions_field(kw.value) for kw in node.keywords)
            if is_person and method in ('bulk_update', 'bulk_create'):
                values = [kw.value for kw in node.keywords if kw.arg in ('fields', 'update_fields')]
                if method == 'bulk_update' and len(node.args) > 1:
                    values.append(node.args[1])
                writes |= any(mentions_field(value) for value in values)
            if isinstance(callee, ast.Name) and callee.id == 'setattr' and len(node.args) > 2:
                writes |= receiver(node.args[0]) and isinstance(node.args[1], ast.Constant) and node.args[1].value in USER_FIELDS
            if writes and not allowed_write(node):
                violations.append((node.lineno, 'escrita direta reconhecível de Pessoa.usuario'))
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Attribute) and target.attr in USER_FIELDS and receiver(target.value):
                    if not allowed_write(node):
                        violations.append((node.lineno, 'atribuição direta de Pessoa.usuario'))
    return sorted(set(violations))
