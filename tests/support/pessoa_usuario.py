"""Fixtures coerentes, legado e corrupção deliberada; somente para testes."""
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import connections, router, transaction

from secretaria.models import OrigemPessoaUsuarioVinculo, Pessoa, PessoaUsuarioVinculo
from secretaria.services_pessoa_usuario import associar_usuario_a_pessoa, desvincular_usuario_da_pessoa


def operador_tecnico_pessoa_usuario_para_teste(*, using):
    """Ator técnico deliberado, sem grupos ou autoridade produtiva."""
    user, created = get_user_model().objects.db_manager(using).get_or_create(
        username='fixture-pessoa-usuario-operator',
        defaults={'is_active': True, 'is_staff': False, 'is_superuser': False},
    )
    if created:
        user.set_unusable_password()
        user.save(using=using, update_fields=['password'])
    if not user.is_active or user.is_staff or user.is_superuser or user.groups.exists() or user.user_permissions.exists():
        raise ValidationError('Operador de fixture incompatível.')
    return user


def _alias(modelo, using, campos):
    if 'usuario_id' in campos:
        raise ValidationError('Informe usuario como objeto explícito, não em campos de criação.')
    if modelo._meta.concrete_model is not Pessoa:
        raise ValidationError('O helper coerente aceita somente Pessoa e seu proxy Membro.')
    church = campos.get('igreja')
    alias = using or (church._state.db if church is not None else None) or router.db_for_write(modelo)
    if church is not None and (church._state.adding or church._state.db != alias):
        raise ValidationError('Igreja de fixture incompatível com o alias.')
    return alias


def _validar_objetos_no_alias(alias, **objetos):
    for nome, obj in objetos.items():
        if obj is None:
            continue
        state = getattr(obj, '_state', None)
        if state is None or state.adding or state.db != alias:
            raise ValidationError(f'{nome} exige objeto persistido no mesmo alias, nunca ID isolado.')


def associar_pessoa_usuario_coerente(pessoa, usuario, *, operador):
    """Transição auditável pelo serviço central; nunca auto-baseline."""
    alias = pessoa._state.db
    if operador is None:
        raise ValidationError('Informe o operador explícito da fixture.')
    _validar_objetos_no_alias(alias, pessoa=pessoa, usuario=usuario, operador=operador)
    with transaction.atomic(using=alias):
        atual = PessoaUsuarioVinculo.objects.using(alias).filter(pessoa=pessoa, fim__isnull=True).first()
        kwargs = dict(pessoa=pessoa, operador=operador, motivo='Preparação coerente de fixture Pessoa/User',
                      vinculo_esperado=atual, origem=OrigemPessoaUsuarioVinculo.MAINTENANCE)
        if usuario is None:
            link = desvincular_usuario_da_pessoa(**kwargs)
        else:
            link = associar_usuario_a_pessoa(usuario=usuario, **kwargs)
        pessoa.refresh_from_db(using=alias, fields=['usuario', 'atualizado_em'])
        return link


def criar_pessoa_com_usuario_coerente(*, usuario=None, operador, modelo=Pessoa, using=None, **campos):
    alias = _alias(modelo, using, campos)
    if operador is None:
        raise ValidationError('Informe o operador explícito da fixture.')
    _validar_objetos_no_alias(alias, usuario=usuario, operador=operador)
    with transaction.atomic(using=alias):
        pessoa = modelo.objects.using(alias).create(**campos)
        if usuario is not None:
            associar_pessoa_usuario_coerente(pessoa, usuario, operador=operador)
        return pessoa


def _forcar_projecao_para_teste(pessoa, usuario=None):
    alias = pessoa._state.db
    if pessoa._state.adding or not alias:
        raise ValidationError('Fixture especial exige Pessoa persistida.')
    _validar_objetos_no_alias(alias, usuario=usuario)
    usuario_id = usuario.pk if usuario is not None else None
    # SQL parametrizado deliberado, isolado neste suporte test-only. Não há
    # qualquer flag ou método produtivo para desativar os guards.
    quote = connections[alias].ops.quote_name
    table = quote(Pessoa._meta.db_table)
    column = quote(Pessoa._meta.get_field('usuario').column)
    pk_column = quote(Pessoa._meta.pk.column)
    with connections[alias].cursor() as cursor:
        cursor.execute(f'UPDATE {table} SET {column} = %s WHERE {pk_column} = %s', [usuario_id, pessoa.pk])
    pessoa.refresh_from_db(using=alias, fields=['usuario', 'atualizado_em'])


def forcar_estado_legado_pessoa_usuario_para_teste(pessoa, usuario=None):
    if PessoaUsuarioVinculo.objects.using(pessoa._state.db).filter(pessoa=pessoa).exists():
        raise ValidationError('Estado legado não pode sobrescrever histórico existente.')
    _forcar_projecao_para_teste(pessoa, usuario)


def forcar_divergencia_pessoa_usuario_para_teste(pessoa, usuario=None):
    if not PessoaUsuarioVinculo.objects.using(pessoa._state.db).filter(pessoa=pessoa).exists():
        raise ValidationError('Divergência exige histórico deliberadamente preparado.')
    _forcar_projecao_para_teste(pessoa, usuario)


def criar_pessoa_legada_sem_historico_para_teste(*, usuario=None, modelo=Pessoa, using=None, **campos):
    alias = _alias(modelo, using, campos)
    with transaction.atomic(using=alias):
        pessoa = modelo.objects.using(alias).create(**campos)
        if usuario is not None:
            forcar_estado_legado_pessoa_usuario_para_teste(pessoa, usuario)
        return pessoa
