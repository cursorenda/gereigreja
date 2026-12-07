r"""Inspecao SOMENTE LEITURA do SQLite local do GereIgreja.

Uso no PowerShell:
    python .\inspecionar_planos_sqlite.py
Ou informe um caminho absoluto:
    python .\inspecionar_planos_sqlite.py 'C:\\Gereigreja\\db.sqlite3'

Nao usa Django, nao executa migracoes e nao cria bancos.
"""
import sqlite3
import sys
from pathlib import Path

DEFAULT_DB = Path(r"C:\Gereigreja\db.sqlite3")


def main():
    db = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DB
    db = db.expanduser().resolve()
    print(f"Arquivo consultado: {db}")
    if not db.is_file():
        print("RESULTADO: arquivo nao encontrado. Nenhum banco foi criado.")
        return 1
    print(f"Tamanho: {db.stat().st_size:,} bytes")
    # mode=ro impede criacao/modificacao do arquivo; PRAGMA query_only reforca o bloqueio.
    uri = db.as_uri() + "?mode=ro"
    try:
        with sqlite3.connect(uri, uri=True, timeout=5) as conn:
            conn.execute("PRAGMA query_only = ON")
            exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                ("configuracao_plano",),
            ).fetchone()
            print(f"Tabela configuracao_plano: {'SIM' if exists else 'NAO'}")
            if not exists:
                return 0
            columns = [row[1] for row in conn.execute("PRAGMA table_info(configuracao_plano)")]
            print("Colunas encontradas: " + ", ".join(columns))
            print("Total de registros:", conn.execute("SELECT COUNT(*) FROM configuracao_plano").fetchone()[0])
            required = {"ativo", "is_visible"}
            if not required.issubset(columns):
                print("Nao foi possivel verificar elegibilidade: faltam colunas exigidas.")
                return 0
            print("Elegiveis para landing (ativo=1 e is_visible=1):", conn.execute(
                "SELECT COUNT(*) FROM configuracao_plano WHERE ativo=1 AND is_visible=1"
            ).fetchone()[0])
            if "liberado_publicamente" in columns:
                print("Elegiveis no filtro publico adicional:", conn.execute(
                    "SELECT COUNT(*) FROM configuracao_plano "
                    "WHERE ativo=1 AND is_visible=1 AND liberado_publicamente=1"
                ).fetchone()[0])
            show = [c for c in ("id", "nome", "codigo_plano", "ativo", "is_visible", "liberado_publicamente", "preco_mensal") if c in columns]
            select = ", ".join('"' + c + '"' for c in show)
            print("\nPlanos cadastrados (somente leitura):")
            for row in conn.execute("SELECT " + select + " FROM configuracao_plano ORDER BY id" if "id" in columns else "SELECT " + select + " FROM configuracao_plano"):
                print(" | ".join(f"{name}={value}" for name, value in zip(show, row)))
    except sqlite3.Error as exc:
        print(f"Erro de leitura SQLite: {exc}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
