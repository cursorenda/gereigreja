"""Proteções ORM da projeção Pessoa/User; não constituem API de associação."""
from contextlib import contextmanager

from django.core.exceptions import ValidationError
from django.db import connections, models
from django.db.transaction import atomic as usuario_atomic
from django.db.models import DEFERRED


class EscritaDiretaPessoaUsuario(ValidationError):
    pass


class ConflitoProjecaoPessoaUsuario(ValidationError):
    pass


def _negar_escrita():
    raise EscritaDiretaPessoaUsuario('Altere Pessoa.usuario exclusivamente pelo serviço central Pessoa/User.')


class PessoaQuerySet(models.QuerySet):
    def update(self, **kwargs):
        if {'usuario', 'usuario_id'} & kwargs.keys():
            _negar_escrita()
        return super().update(**kwargs)

    def bulk_update(self, objs, fields, batch_size=None):
        fields = tuple(fields)
        if {'usuario', 'usuario_id'} & set(fields):
            _negar_escrita()
        return super().bulk_update(objs, fields, batch_size=batch_size)

    def bulk_create(self, objs, batch_size=None, ignore_conflicts=False,
                    update_conflicts=False, update_fields=None, unique_fields=None):
        if update_fields is not None:
            update_fields = tuple(update_fields)
            if {'usuario', 'usuario_id'} & set(update_fields):
                _negar_escrita()
        objs = list(objs)
        if any(obj.usuario_id is not None for obj in objs):
            _negar_escrita()
        return super().bulk_create(
            objs, batch_size=batch_size, ignore_conflicts=ignore_conflicts,
            update_conflicts=update_conflicts, update_fields=update_fields,
            unique_fields=unique_fields,
        )

    def _update_usuario_projection(self, *, pessoa_pk, expected_usuario_id,
                                   novo_usuario_id, instante):
        """CAS de uma linha; somente o serviço central pode chamar esta primitiva."""
        if not self._db or not connections[self._db].in_atomic_block:
            raise ConflitoProjecaoPessoaUsuario('A projeção exige alias e transação explícitos.')
        if type(pessoa_pk) is not int or pessoa_pk <= 0:
            raise ConflitoProjecaoPessoaUsuario('Informe uma única Pessoa persistida.')
        for value in (expected_usuario_id, novo_usuario_id):
            if value is not None and (type(value) is not int or value <= 0):
                raise ConflitoProjecaoPessoaUsuario('A projeção exige IDs concretos ou NULL.')
        alvo = self.filter(pk=pessoa_pk, usuario_id=expected_usuario_id)
        rows = super(PessoaQuerySet, alvo).update(usuario_id=novo_usuario_id, atualizado_em=instante)
        if rows != 1:
            raise ConflitoProjecaoPessoaUsuario('A projeção mudou; releia a associação.')
        return rows


@contextmanager
def proteger_usuario_no_save(pessoa, *, using, update_fields, force_insert, force_update):
    """Valida antes de I/O e conserva locks até a gravação do model.

    Bloqueia somente Pessoa, sem adquirir locks de User. Isso também funciona
    quando update_or_create já possui o lock da Pessoa. O serviço mantém sua
    ordem Users -> Pessoa -> histórico, sem nova inversão introduzida pelo guard.
    Campos deferred seguem a redução de update_fields do Django no mesmo alias.
    """
    if update_fields is not None:
        participa = bool({'usuario', 'usuario_id'} & update_fields)
    else:
        participa = not (
            not force_insert and using == pessoa._state.db
            and pessoa.__dict__.get('usuario_id', DEFERRED) is DEFERRED
        )
    if not participa:
        yield False
        return
    proposto = pessoa.usuario_id
    if force_insert and proposto is not None:
        _negar_escrita()
    base = type(pessoa)._base_manager.using(using)
    with usuario_atomic(using=using):
        observado = base.select_for_update().filter(pk=pessoa.pk).values('usuario_id').first() if pessoa.pk is not None else None
        if observado is None:
            if proposto is not None:
                _negar_escrita()
            if pessoa.pk is not None and (force_update or update_fields is not None):
                raise EscritaDiretaPessoaUsuario('Pessoa inexistente; não grave uma projeção sem revalidar.')
            # PK explícita ausente deve inserir, não fazer UPDATE após uma
            # inserção concorrente que não pôde ser bloqueada pela leitura.
            yield pessoa.pk is not None
            return
        if proposto != observado['usuario_id']:
            _negar_escrita()
        yield False
