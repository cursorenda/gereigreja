"""Continuidade controlada de associação, sem policy ou cutover de autorização.

Chamadores futuros devem autorizar a operação antes de chamar este serviço.
Writers legados permanecem existentes: divergências são rejeitadas, não reparadas.
"""

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connections, router, transaction
from django.utils import timezone

from .models import OrigemPessoaUsuarioVinculo, Pessoa, PessoaUsuarioVinculo
from .pessoa_usuario_guards import ConflitoProjecaoPessoaUsuario


class ConflitoAssociacaoUsuario(ValidationError):
    pass


def _pk(valor, nome):
    pk = getattr(valor, 'pk', valor)
    if type(pk) is not int or pk <= 0:
        raise ValidationError({nome: 'Informe uma identidade persistida por ID.'})
    return pk


def _validar_alias(valor, nome, alias):
    state = getattr(valor, '_state', None)
    if state is not None and (state.adding or state.db != alias):
        raise ValidationError({nome: 'Informe um objeto persistido no mesmo banco da Pessoa.'})


def _alias_operacao(pessoa):
    state = getattr(pessoa, '_state', None)
    if state is not None:
        if state.adding or not state.db:
            raise ValidationError({'pessoa': 'Informe uma Pessoa persistida com banco definido.'})
        return state.db
    # IDs explícitos conservam a API existente e pertencem ao banco do router.
    return router.db_for_write(Pessoa)


def _atualizar_projecao(pessoa, usuario_id, instante):
    # Atualização estreita, sem replay de outros campos ou signals de Pessoa.save.
    try:
        Pessoa.objects.using(pessoa._state.db)._update_usuario_projection(
            pessoa_pk=pessoa.pk, expected_usuario_id=pessoa.usuario_id,
            novo_usuario_id=usuario_id, instante=instante,
        )
    except ConflitoProjecaoPessoaUsuario as exc:
        raise ConflitoAssociacaoUsuario('Pessoa ou projeção mudou durante a atualização.') from exc
    pessoa.usuario_id = usuario_id
    pessoa.atualizado_em = instante


def _alterar(pessoa, usuario, operador, motivo, vinculo_esperado, origem):
    pessoa_id = _pk(pessoa, 'pessoa')
    usuario_id = None if usuario is None else _pk(usuario, 'usuario')
    operador_id = _pk(operador, 'operador')
    esperado_id = None if vinculo_esperado is None else _pk(vinculo_esperado, 'vinculo_esperado')
    alias = _alias_operacao(pessoa)
    for valor, nome in ((pessoa, 'pessoa'), (usuario, 'usuario'),
                        (operador, 'operador'), (vinculo_esperado, 'vinculo_esperado')):
        _validar_alias(valor, nome, alias)
    if not isinstance(motivo, str) or not motivo.strip():
        raise ValidationError({'motivo': 'Informe o motivo da operação.'})
    if origem not in OrigemPessoaUsuarioVinculo.values:
        raise ValidationError({'origem': 'Origem inválida.'})
    try:
        with transaction.atomic(using=alias):
            observado = Pessoa.objects.using(alias).values_list('usuario_id', flat=True).get(pk=pessoa_id)
            ids = sorted({pk for pk in (observado, usuario_id, operador_id) if pk is not None})
            # Ordem única: Users por PK -> Pessoa -> vínculo. Releitura abaixo
            # impede adquirir um User adicional fora dessa ordem após uma corrida.
            # Não alteramos chaves de User. NO KEY UPDATE ainda serializa
            # writers/deletes, mas permite KEY SHARE das FKs de uma revisão
            # que já bloqueou Pessoa, evitando o ciclo User <-> Pessoa no PG.
            usuarios = {u.pk: u for u in get_user_model().objects.using(alias).select_for_update(
                no_key=connections[alias].features.has_select_for_no_key_update,
            ).filter(pk__in=ids).order_by('pk')}
            if len(usuarios) != len(ids):
                raise ValidationError('User inexistente.')
            if not usuarios[operador_id].is_active:
                raise ValidationError('O operador deve estar ativo.')
            atual_pessoa = Pessoa.objects.using(alias).select_for_update().get(pk=pessoa_id)
            if atual_pessoa.usuario_id != observado:
                raise ConflitoAssociacaoUsuario('A projeção mudou durante a operação; releia o estado.')
            historico = PessoaUsuarioVinculo.objects.using(alias).filter(pessoa_id=pessoa_id)
            atual = historico.select_for_update().filter(fim__isnull=True).first()
            if atual is None:
                if historico.exists() or observado is not None:
                    raise ConflitoAssociacaoUsuario('Associação legada ou histórico divergente requer tratamento controlado.')
            elif atual.usuario_id != observado:
                raise ConflitoAssociacaoUsuario('Projeção e vínculo corrente divergem.')
            if esperado_id is not None and (atual is None or atual.pk != esperado_id):
                raise ConflitoAssociacaoUsuario('O vínculo esperado não é mais corrente.')
            if atual is not None and atual.usuario_id == usuario_id:
                return atual
            if atual is not None and esperado_id is None:
                raise ConflitoAssociacaoUsuario('Informe o vínculo corrente esperado para alterar a associação.')
            if usuario_id is not None and (
                Pessoa.objects.using(alias).filter(usuario_id=usuario_id).exclude(pk=pessoa_id).exists()
                or PessoaUsuarioVinculo.objects.using(alias).filter(usuario_id=usuario_id, fim__isnull=True).exclude(pessoa_id=pessoa_id).exists()
            ):
                raise ConflitoAssociacaoUsuario('User já associado a outra Pessoa.')
            instante = timezone.now()
            if atual is not None:
                atual.fim = instante
                atual.encerrado_por_id = operador_id
                atual.save(using=alias, update_fields=['fim', 'encerrado_por', 'updated_at'])
            novo = PessoaUsuarioVinculo.objects.db_manager(alias).create(
                pessoa=atual_pessoa, usuario_id=usuario_id, revisao=1 if atual is None else atual.revisao + 1,
                inicio=instante, criado_por_id=operador_id, motivo=motivo, origem=origem,
            )
            _atualizar_projecao(atual_pessoa, usuario_id, instante)
            return novo
    except IntegrityError as exc:
        raise ConflitoAssociacaoUsuario('Conflito de associação; releia o estado corrente.') from exc


def associar_usuario_a_pessoa(pessoa, usuario, operador, motivo, vinculo_esperado=None, origem=OrigemPessoaUsuarioVinculo.MAINTENANCE):
    if usuario is None:
        raise ValidationError({'usuario': 'Use a operação explícita de desvinculação.'})
    return _alterar(pessoa, usuario, operador, motivo, vinculo_esperado, origem)


def desvincular_usuario_da_pessoa(pessoa, operador, motivo, vinculo_esperado=None, origem=OrigemPessoaUsuarioVinculo.MAINTENANCE):
    return _alterar(pessoa, None, operador, motivo, vinculo_esperado, origem)
