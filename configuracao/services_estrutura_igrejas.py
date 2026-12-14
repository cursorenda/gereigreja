"""Validação de estrutura de igrejas (Sede/Regional/Congregação/Independente).

Regras (Jornadas / revisão 3):
- Independente é a única unidade da sua estrutura.
- Rede pode começar apenas com a Sede; deve ter uma única Sede principal.
- Regional ligada diretamente à Sede do mesmo ministério.
- Congregação ligada a uma Regional do mesmo ministério por padrão.
- Config do ministério pode permitir Congregação vinculada diretamente à Sede.
- Legados inconsistentes: não corrigir automaticamente; bloquear apenas mudanças
  estruturais novas/inválidas e expor pendências para revisão.
"""

from __future__ import annotations

from typing import Iterable, Optional

from django.core.exceptions import ValidationError


def _same_ministerio(superior, ministerio_id: Optional[int]) -> bool:
    return bool(superior and ministerio_id and superior.ministerio_id == ministerio_id)


def _lock_ministerio(ministerio_id) -> None:
    """Serializa validações estruturais por ministério quando em transação."""
    if not ministerio_id:
        return
    from django.db import transaction
    from configuracao.models import Ministerio
    if not transaction.get_connection().in_atomic_block:
        return
    Ministerio.objects.select_for_update(of=('self',)).filter(pk=ministerio_id).first()


def congregacoes_vinculadas_diretamente_a_sede(ministerio) -> "list":
    """Congregações cujo superior é uma Sede do mesmo ministério."""
    from configuracao.models import Igreja

    if not ministerio or not getattr(ministerio, "pk", None):
        return []
    return list(
        Igreja.objects.filter(
            ministerio=ministerio,
            tipo_igreja="congregacao",
            igreja_superior__tipo_igreja="sede",
            igreja_superior__ministerio=ministerio,
        ).select_related("igreja_superior").order_by("nome_igreja", "id")
    )


def pendencias_estrutura_ministerio(ministerio) -> list[dict]:
    """Lista pendências estruturais existentes (não corrige nada)."""
    from configuracao.models import Igreja

    if not ministerio or not getattr(ministerio, "pk", None):
        return []
    igrejas = list(Igreja.objects.filter(ministerio=ministerio).select_related("igreja_superior"))
    pendencias = []
    for igreja in igrejas:
        issues = issues_estrutura_igreja(
            tipo_igreja=igreja.tipo_igreja,
            igreja_superior=igreja.igreja_superior,
            ministerio=ministerio,
            instance=igreja,
            igrejas=igrejas,
        )
        for issue in issues:
            pendencias.append({"igreja_id": igreja.pk, "igreja": igreja.nome_igreja, "tipo": igreja.tipo_igreja, "issue": issue})
    return pendencias


def has_structural_change(*, instance, tipo_igreja: str, igreja_superior_id, ministerio_id) -> bool:
    """True quando tipo/superior/ministério mudam (ou é criação)."""
    if instance is None or not getattr(instance, "pk", None):
        return True
    old_superior_id = getattr(instance, "igreja_superior_id", None)
    old_tipo = getattr(instance, "tipo_igreja", None)
    old_ministerio_id = getattr(instance, "ministerio_id", None)
    return (
        str(old_tipo or "") != str(tipo_igreja or "")
        or (old_superior_id or None) != (igreja_superior_id or None)
        or (old_ministerio_id or None) != (ministerio_id or None)
    )


def _criaria_ciclo_superior(*, instance_pk, igreja_superior) -> bool:
    """Detecta auto-referência/ciclo ao subir a cadeia de superiores."""
    if not instance_pk or igreja_superior is None:
        return False
    superior_id = getattr(igreja_superior, "pk", None)
    if not superior_id:
        return False
    if superior_id == instance_pk:
        return True
    from configuracao.models import Igreja
    seen = {instance_pk}
    current_id = superior_id
    # sobe a cadeia pelo banco (estado atual); suficiente para rede pequena
    while current_id:
        if current_id in seen:
            return True
        seen.add(current_id)
        row = Igreja.objects.filter(pk=current_id).values_list("igreja_superior_id", flat=True).first()
        if row is None:
            return False
        current_id = row
    return False


def issues_estrutura_igreja(
    *,
    tipo_igreja: str,
    igreja_superior,
    ministerio,
    instance=None,
    igrejas: Optional[Iterable] = None,
) -> list[str]:
    """Retorna problemas estruturais para o estado informado (sem side effects)."""
    from configuracao.models import Igreja

    issues: list[str] = []
    ministerio_id = getattr(ministerio, "pk", None)
    instance_pk = getattr(instance, "pk", None)

    if not ministerio_id:
        return issues

    # auto-referência / ciclo (independe do tipo; normalização de sede/independente
    # acontece no form, mas o service/modelo deve ser seguro por conta própria)
    if igreja_superior is not None and instance_pk and getattr(igreja_superior, "pk", None) == instance_pk:
        issues.append("A igreja não pode ser superior de si mesma.")
        return issues
    if _criaria_ciclo_superior(instance_pk=instance_pk, igreja_superior=igreja_superior):
        issues.append("O vínculo superior criaria um ciclo na estrutura da igreja.")
        return issues

    if igrejas is None:
        _lock_ministerio(ministerio_id)
        qs = Igreja.objects.filter(ministerio_id=ministerio_id)
        if instance_pk:
            qs = qs.exclude(pk=instance_pk)
        igrejas = list(qs.select_related("igreja_superior"))
    else:
        igrejas = [i for i in igrejas if getattr(i, "pk", None) != instance_pk]

    def count_tipo(tipo: str) -> int:
        return sum(1 for i in igrejas if i.tipo_igreja == tipo)

    has_other_churches = len(igrejas) > 0
    has_sede = count_tipo("sede") > 0

    if tipo_igreja == "independente":
        if igreja_superior is not None:
            issues.append("Igreja independente não pode ter igreja superior.")
        if has_other_churches:
            issues.append("Igreja independente deve ser a única unidade da estrutura do ministério.")
        return issues

    # Non-independent: cannot coexist with an independente
    if count_tipo("independente") > 0:
        issues.append("A estrutura já possui uma igreja independente; não é possível adicionar unidades de rede.")
        # still continue to report specific issues

    if tipo_igreja == "sede":
        if igreja_superior is not None:
            issues.append("Igreja sede não pode ter igreja superior.")
        if count_tipo("sede") >= 1:
            issues.append("A estrutura da rede deve ter uma única Sede principal.")
        return issues

    # From here: regional or congregacao require a network (a sede)
    if tipo_igreja == "regional":
        if igreja_superior is None:
            issues.append("Regional deve estar ligada diretamente à Sede do mesmo ministério.")
        elif not _same_ministerio(igreja_superior, ministerio_id):
            issues.append("A igreja superior deve pertencer ao mesmo ministério.")
        elif igreja_superior.tipo_igreja != "sede":
            issues.append("Regional deve estar ligada diretamente à Sede do mesmo ministério.")
        if not has_sede and not (igreja_superior and igreja_superior.tipo_igreja == "sede"):
            issues.append("A rede precisa ter uma Sede antes de cadastrar Regionais.")
        return issues

    if tipo_igreja == "congregacao":
        permite_direto_sede = bool(getattr(ministerio, "permite_congregacao_vinculo_direto_sede", False))
        if igreja_superior is None:
            if permite_direto_sede:
                issues.append("Congregação deve estar ligada a uma Regional ou à Sede do mesmo ministério.")
            else:
                issues.append("Congregação deve estar ligada a uma Regional do mesmo ministério.")
        elif not _same_ministerio(igreja_superior, ministerio_id):
            issues.append("A igreja superior deve pertencer ao mesmo ministério.")
        elif igreja_superior.tipo_igreja == "regional":
            pass
        elif igreja_superior.tipo_igreja == "sede":
            if not permite_direto_sede:
                issues.append("Congregação não pode ser vinculada diretamente à Sede quando a opção está desativada; vincule a uma Regional.")
        else:
            issues.append("Congregação deve estar ligada a uma Regional do mesmo ministério.")
        # Rede must be able to start with only Sede: congregacao without any sede is invalid
        if not has_sede and not (igreja_superior and igreja_superior.tipo_igreja == "sede"):
            issues.append("A rede precisa ter uma Sede antes de cadastrar Congregações.")
        return issues

    # Unknown type - do not block legacy unknowns
    return issues


def issues_mudanca_para_subordinadas(
    *,
    instance,
    novo_tipo: str,
    nova_igreja_superior,
    novo_ministerio,
    novo_ministerio_id=None,
) -> list[str]:
    """Bloqueia mudança estrutural que invalidaria unidades subordinadas diretas."""
    from configuracao.models import Igreja

    if instance is None or not getattr(instance, "pk", None):
        return []
    novo_ministerio_id = novo_ministerio_id or getattr(novo_ministerio, "pk", None)
    permite_direto_sede = bool(getattr(novo_ministerio, "permite_congregacao_vinculo_direto_sede", False))

    filhos = list(Igreja.objects.filter(igreja_superior_id=instance.pk).only(
        "id", "nome_igreja", "tipo_igreja", "ministerio_id"
    ))
    if not filhos:
        return []

    conflitos = []
    for filho in filhos:
        motivo = None
        if novo_ministerio_id and filho.ministerio_id != novo_ministerio_id:
            motivo = "ficaria vinculada a uma unidade de outro ministério"
        elif filho.tipo_igreja == "regional":
            if novo_tipo != "sede":
                motivo = "Regional precisa ficar ligada diretamente à Sede"
        elif filho.tipo_igreja == "congregacao":
            if novo_tipo == "regional":
                motivo = None  # congregação sob regional é válido
            elif novo_tipo == "sede":
                if not permite_direto_sede:
                    motivo = "Congregação não pode ficar diretamente sob a Sede com a opção desativada"
            else:
                motivo = "Congregação precisa ficar ligada a uma Regional (ou à Sede, quando permitido)"
        elif filho.tipo_igreja in ("sede", "independente"):
            motivo = "unidade deste tipo não pode ter igreja superior"
        # tipos desconhecidos: não bloquear
        if motivo:
            conflitos.append(f"{filho.nome_igreja} ({filho.tipo_igreja}): {motivo}")

    if not conflitos:
        return []
    nomes = "; ".join(conflitos[:10])
    sufixo = "" if len(conflitos) <= 10 else f" (+{len(conflitos)-10} outras)"
    return [
        "A alteração estrutural não pode ser concluída porque invalidaria unidades subordinadas. "
        f"Revise antes: {nomes}{sufixo}."
    ]


def validate_igreja_estrutura(
    *,
    tipo_igreja: str,
    igreja_superior,
    ministerio,
    instance=None,
    igrejas=None,
    enforce: bool = True,
) -> list[str]:
    """Retorna issues; levanta ValidationError se enforce=True e houver issues."""
    issues = issues_estrutura_igreja(
        tipo_igreja=tipo_igreja,
        igreja_superior=igreja_superior,
        ministerio=ministerio,
        instance=instance,
        igrejas=igrejas,
    )
    # Checar impacto em subordinadas quando for mudança estrutural de unidade existente.
    if instance is not None and getattr(instance, "pk", None):
        from configuracao.models import Igreja
        old = Igreja.objects.filter(pk=instance.pk).only('tipo_igreja', 'igreja_superior_id', 'ministerio_id').first()
        reference = old if old is not None else instance
        mudou = has_structural_change(
            instance=reference,
            tipo_igreja=tipo_igreja,
            igreja_superior_id=getattr(igreja_superior, "pk", None),
            ministerio_id=getattr(ministerio, "pk", None),
        )
        if mudou:
            issues.extend(issues_mudanca_para_subordinadas(
                instance=instance,
                novo_tipo=tipo_igreja,
                nova_igreja_superior=igreja_superior,
                novo_ministerio=ministerio,
                novo_ministerio_id=getattr(ministerio, "pk", None),
            ))
    if enforce and issues:
        raise ValidationError(issues)
    return issues


def validate_ministerio_pode_desativar_vinculo_direto_sede(ministerio) -> list[str]:
    """Retorna mensagens bloqueantes ao desativar vínculo direto congregação->Sede."""
    if not ministerio or not getattr(ministerio, "pk", None):
        return []
    _lock_ministerio(ministerio.pk)
    conflitantes = congregacoes_vinculadas_diretamente_a_sede(ministerio)
    if not conflitantes:
        return []
    nomes = ", ".join(c.nome_igreja for c in conflitantes[:10])
    sufixo = "" if len(conflitantes) <= 10 else f" (+{len(conflitantes)-10} outras)"
    return [
        "Não é possível desativar o vínculo direto de congregações à Sede enquanto houver congregações vinculadas diretamente à Sede. "
        f"Vincule estas congregações a uma Regional antes de concluir: {nomes}{sufixo}."
    ]

def issues_exclusao_igreja(igreja) -> list[str]:
    """Impede exclusão que deixaria unidades subordinadas órfãs/sem vínculo válido."""
    if igreja is None or not getattr(igreja, "pk", None):
        return []
    from configuracao.models import Igreja
    filhos = list(Igreja.objects.filter(igreja_superior_id=igreja.pk).only(
        "id", "nome_igreja", "tipo_igreja"
    ).order_by("nome_igreja", "id"))
    if not filhos:
        return []
    nomes = ", ".join(f"{f.nome_igreja} ({f.tipo_igreja})" for f in filhos[:10])
    sufixo = "" if len(filhos) <= 10 else f" (+{len(filhos)-10} outras)"
    return [
        f"Não é possível excluir a igreja \"{igreja.nome_igreja}\" porque existem unidades subordinadas vinculadas a ela. "
        f"Reorganize antes (redefina o vínculo superior ou remova essas unidades): {nomes}{sufixo}."
    ]


def bloquear_exclusao_igreja_com_subordinadas(igreja) -> None:
    issues = issues_exclusao_igreja(igreja)
    if issues:
        raise ValidationError(issues)


def resumo_estrutura_ministerio(ministerio) -> dict:
    '''Resumo para a primeira meta das Jornadas (somente leitura).'''
    from configuracao.models import Igreja

    if not ministerio or not getattr(ministerio, 'pk', None):
        return {'tipo': 'indefinido', 'total': 0, 'sedes': [], 'regionais': [], 'congregacoes': [], 'independentes': [], 'congregacoes_direto_sede': []}
    igrejas = list(Igreja.objects.filter(ministerio=ministerio).select_related('igreja_superior').order_by('tipo_igreja', 'nome_igreja', 'id'))
    sedes = [i for i in igrejas if i.tipo_igreja == 'sede']
    regionais = [i for i in igrejas if i.tipo_igreja == 'regional']
    congregacoes = [i for i in igrejas if i.tipo_igreja == 'congregacao']
    independentes = [i for i in igrejas if i.tipo_igreja == 'independente']
    diretas = [c for c in congregacoes if c.igreja_superior_id and any(s.pk == c.igreja_superior_id for s in sedes)]
    if independentes and len(igrejas) == 1:
        tipo = 'independente'
    elif sedes or regionais or congregacoes:
        tipo = 'rede'
    elif independentes:
        tipo = 'independente_inconsistente'
    else:
        tipo = 'indefinido'
    return {
        'tipo': tipo,
        'total': len(igrejas),
        'sedes': sedes,
        'regionais': regionais,
        'congregacoes': congregacoes,
        'independentes': independentes,
        'congregacoes_direto_sede': diretas,
        'permite_congregacao_direto_sede': bool(getattr(ministerio, 'permite_congregacao_vinculo_direto_sede', False)),
    }


def avaliar_estrutura_para_jornada(ministerio) -> dict:
    '''Avalia estrutura para conclusão da meta 'Organize a estrutura da sua igreja'.

    Não corrige dados. Retorna pendências legadas e se a estrutura atual é confirmável.
    '''
    resumo = resumo_estrutura_ministerio(ministerio)
    pendencias = pendencias_estrutura_ministerio(ministerio)
    sedes = resumo['sedes']
    independentes = resumo['independentes']
    regionais = resumo['regionais']
    congregacoes = resumo['congregacoes']
    total = resumo['total']

    motivos_bloqueio = []
    # inconsistências estruturais legadas detectadas
    if pendencias:
        motivos_bloqueio.append('Existem vínculos que precisam de revisão.')
    # regras mínimas para confirmação
    if resumo['tipo'] == 'independente':
        if total != 1:
            motivos_bloqueio.append('A estrutura independente deve conter uma única igreja.')
    elif resumo['tipo'] == 'rede':
        if len(sedes) != 1:
            motivos_bloqueio.append('A rede deve ter exatamente uma Sede principal.')
        if independentes:
            motivos_bloqueio.append('A rede não pode coexistir com igreja independente.')
        # regionais devem apontar para sede (pendencias já pegam), congregações conforme opção
        # sede única com nada mais é válido
    else:
        motivos_bloqueio.append('Não foi possível confirmar a estrutura atual.')

    # de-dup preservando ordem
    seen = set(); dedup = []
    for m in motivos_bloqueio:
        if m not in seen:
            seen.add(m); dedup.append(m)

    pode_confirmar_independente = (len(independentes) == 1 and total == 1 and not pendencias)
    # rede confirmável: exatamente 1 sede, nenhuma independente, sem pendências
    pode_confirmar_rede = (len(sedes) == 1 and not independentes and not pendencias)

    return {
        'resumo': resumo,
        'pendencias': pendencias,
        'motivos_bloqueio': dedup,
        'pode_confirmar_independente': pode_confirmar_independente,
        'pode_confirmar_rede': pode_confirmar_rede,
    }
