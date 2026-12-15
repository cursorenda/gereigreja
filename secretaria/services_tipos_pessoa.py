from __future__ import annotations

from dataclasses import dataclass, field

from django.db import transaction

from .models import TipoPessoa

CANONICAL_TIPOS_PESSOA = ("Membro", "Visitante", "Congregado")


@dataclass
class TiposPessoaSeedResult:
    created: list[str] = field(default_factory=list)
    existing: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.conflicts


def _find_matches(canonical: str):
    exact = []
    case_insensitive = []
    for tp in TipoPessoa.objects.all().only("id", "nome"):
        if tp.nome == canonical:
            exact.append(tp)
        elif tp.nome.casefold() == canonical.casefold():
            case_insensitive.append(tp)
    return exact, case_insensitive


def avaliar_tipos_pessoa_padrao() -> TiposPessoaSeedResult:
    result = TiposPessoaSeedResult()
    for canonical in CANONICAL_TIPOS_PESSOA:
        exact, case_insensitive = _find_matches(canonical)
        matches = exact + case_insensitive
        if len(matches) > 1:
            nomes = ", ".join(f"id={tp.id} nome={tp.nome!r}" for tp in matches)
            result.conflicts.append(
                f"{canonical}: mais de uma correspondência sem distinção de maiúsculas ({nomes})"
            )
            continue
        if len(matches) == 1:
            tp = matches[0]
            if tp.nome != canonical:
                result.conflicts.append(
                    f"{canonical}: correspondência por maiúsculas/minúsculas com grafia divergente (id={tp.id} nome={tp.nome!r})"
                )
            else:
                result.existing.append(canonical)
            continue
        # no match -> would create
    return result


def garantir_tipos_pessoa_padrao() -> TiposPessoaSeedResult:
    """Garante os tipos canônicos Membro, Visitante e Congregado.

    Regras de segurança:
    - Antes de gravar, confere correspondências exatas e case-insensitive.
    - Se houver grafia divergente ou mais de uma correspondência para um nome
      canônico, NÃO grava nada e retorna conflito.
    - Não altera/remove tipos existentes (inclui Novo Convertido, Obreiro e personalizados).
    - Não altera IDs/nomes/vínculos existentes.
    """
    with transaction.atomic():
        result = avaliar_tipos_pessoa_padrao()
        if result.conflicts:
            return result

        # Recheck inside transaction for creation targets only.
        to_create = []
        for canonical in CANONICAL_TIPOS_PESSOA:
            exact, case_insensitive = _find_matches(canonical)
            matches = exact + case_insensitive
            if len(matches) > 1:
                nomes = ", ".join(f"id={tp.id} nome={tp.nome!r}" for tp in matches)
                result.conflicts.append(
                    f"{canonical}: mais de uma correspondência sem distinção de maiúsculas ({nomes})"
                )
            elif len(matches) == 1:
                tp = matches[0]
                if tp.nome != canonical:
                    result.conflicts.append(
                        f"{canonical}: correspondência por maiúsculas/minúsculas com grafia divergente (id={tp.id} nome={tp.nome!r})"
                    )
                elif canonical not in result.existing:
                    result.existing.append(canonical)
            else:
                to_create.append(canonical)

        if result.conflicts:
            # Ensure no writes happen in this execution.
            transaction.set_rollback(True)
            result.created = []
            # existing may contain partial evaluation; keep but it's a conflict run.
            return result

        for canonical in to_create:
            TipoPessoa.objects.create(nome=canonical)
            result.created.append(canonical)

        # Rebuild existing list deterministically (no duplicates)
        existing = []
        for canonical in CANONICAL_TIPOS_PESSOA:
            if canonical not in result.created:
                existing.append(canonical)
        result.existing = existing
        return result
