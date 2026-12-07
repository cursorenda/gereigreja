"""Atestação opt-in local. Não inicia serviços nem libera banco/ORM.

Exige IP Helper IPv4+IPv6 e CIM independentes, estáveis em duas amostras.
Nenhum erro é convertido em lista vazia. Não elimina a janela TOCTOU:
o futuro supervisor ainda deve atestar PID/endpoint/cluster após o start.
"""
import ipaddress
import json


class PortaIndeterminada(RuntimeError):
    pass


def normalizar_linhas(linhas, porta):
    if not isinstance(linhas, list):
        raise ValueError('Formato de tabela inválido.')
    result = []
    for row in linhas:
        if not isinstance(row, dict) or set(row) != {'endereco', 'porta', 'pid'}:
            raise ValueError('Campos de listener inválidos.')
        if (type(row['pid']) is not int or row['pid'] <= 0
                or type(row['porta']) is not int or row['porta'] != porta
                or not isinstance(row['endereco'], str)):
            raise ValueError('Endpoint/PID inválido.')
        address = str(ipaddress.ip_address(row['endereco']))
        result.append((address, porta, row['pid']))
    return sorted(set(result))


def interpretar_comando(codigo, stdout, porta=55439):
    try:
        if codigo != 0:
            raise ValueError('Comando falhou.')
        value = json.loads(stdout)
        if (not isinstance(value, dict) or set(value) != {'ok', 'observados', 'linhas'}
                or value['ok'] is not True or type(value['observados']) is not int
                or value['observados'] < 1 or not isinstance(value['linhas'], list)
                or len(value['linhas']) > value['observados']):
            raise ValueError('Provider não comprovado.')
        normalizar_linhas(value['linhas'], porta)
        return {'ok': True, 'linhas': value['linhas']}
    except (ValueError, TypeError):
        return {'ok': False, 'motivo': 'comando_ou_formato_recusado', 'codigo': codigo}


def consultar_cim(porta):
    """Sem perfil, sem shell, sem proxy/segredo; somente metadados locais TCP."""
    if type(porta) is not int or not 1 <= porta <= 65535:
        raise ValueError('Porta inválida antes de construir comando.')
    import os
    import subprocess
    from pathlib import Path
    script = (
        "$ErrorActionPreference='Stop';try {"
        "$all=@(Get-NetTCPConnection -State Listen -ErrorAction Stop);"
        f"$rows=@($all | Where-Object LocalPort -eq {porta} | ForEach-Object {{"
        "@{endereco=[string]$_.LocalAddress;porta=[int]$_.LocalPort;pid=[int]$_.OwningProcess}});"
        "@{ok=$true;observados=$all.Count;linhas=$rows}|ConvertTo-Json -Compress -Depth 4"
        "}catch{exit 7}"
    )
    exe = Path(os.environ['SYSTEMROOT']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    try:
        completed = subprocess.run([str(exe), '-NoProfile', '-NonInteractive', '-Command', script],
            # Nenhum settings/PG/proxy/PSModulePath herdado é repassado ao CIM.
            env={k: v for k, v in os.environ.items()
                 if k.upper() in {'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'TEMP', 'TMP'}},
            capture_output=True, text=True,
            encoding='utf-8', errors='replace', timeout=10,
            creationflags=subprocess.CREATE_NO_WINDOW)
        if completed.stderr.strip():
            return {'ok': False, 'motivo': 'stderr_comando', 'codigo': completed.returncode}
        return interpretar_comando(completed.returncode, completed.stdout, porta)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {'ok': False, 'motivo': 'comando_indisponivel'}


def consultar_nativa(porta):
    """DWORD explícito, cabeçalho alinhado, limites e retries só para buffer."""
    if type(porta) is not int or not 1 <= porta <= 65535:
        raise ValueError('Porta inválida antes de consultar API.')
    import ctypes as c
    from ctypes import wintypes as w
    import socket
    import sys
    if sys.platform != 'win32':
        return {'ok': False, 'motivo': 'plataforma_incompativel'}

    class Row4(c.Structure):
        _fields_ = [(name, w.DWORD) for name in ('state', 'local', 'port', 'remote', 'remoteport', 'pid')]

    class Row6(c.Structure):
        _fields_ = [('local', c.c_ubyte * 16), ('scope', w.DWORD), ('port', w.DWORD),
                    ('remote', c.c_ubyte * 16), ('remotescope', w.DWORD),
                    ('remoteport', w.DWORD), ('state', w.DWORD), ('pid', w.DWORD)]

    def tabela(f, af, rowclass):
        class Table(c.Structure):
            _fields_ = [('count', w.DWORD), ('rows', rowclass * 1)]
        size = w.DWORD()
        code = int(f(None, c.byref(size), False, af, 3, 0))
        if code not in (0, 122):
            return None, {'codigo': code, 'familia': af}
        for _ in range(3):
            if not Table.rows.offset <= size.value <= 16 * 1024 * 1024:
                return None, {'motivo': 'buffer_invalido', 'familia': af}
            buffer = c.create_string_buffer(size.value)
            code = int(f(buffer, c.byref(size), False, af, 3, 0))
            if code == 122:
                continue
            if code != 0:
                return None, {'codigo': code, 'familia': af}
            if size.value > len(buffer) or size.value < Table.rows.offset:
                return None, {'motivo': 'buffer_divergente'}
            count = w.DWORD.from_buffer_copy(buffer).value
            if Table.rows.offset + count * c.sizeof(rowclass) > size.value:
                return None, {'motivo': 'contagem_invalida'}
            rows = []
            for index in range(count):
                row = rowclass.from_buffer_copy(buffer, Table.rows.offset + index * c.sizeof(rowclass))
                number = socket.ntohs(row.port & 0xffff)
                if row.state != 2:
                    return None, {'motivo': 'estado_nao_listener'}
                if number != porta:
                    continue
                raw = row.local.to_bytes(4, 'little') if af == 2 else bytes(row.local)
                address = str(ipaddress.ip_address(raw))
                if af == 23 and row.scope:
                    address += '%' + str(row.scope)
                rows.append({'endereco': address, 'porta': number, 'pid': int(row.pid)})
            return rows, None
        return None, {'motivo': 'buffer_instavel'}

    try:
        library = c.WinDLL('iphlpapi', use_last_error=True)
        f = library.GetExtendedTcpTable
        f.argtypes = [w.LPVOID, c.POINTER(w.DWORD), w.BOOL, w.ULONG, c.c_int, w.ULONG]
        f.restype = w.DWORD
        result = []
        for af, rowclass in ((2, Row4), (23, Row6)):
            rows, error = tabela(f, af, rowclass)
            if error:
                return {'ok': False, **error}
            result.extend(rows)
        normalizar_linhas(result, porta)
        return {'ok': True, 'linhas': result}
    except (OSError, ValueError, TypeError):
        return {'ok': False, 'motivo': 'api_ou_formato_recusado'}


def atestar_porta(porta=55439, *, nativa=None, independente=None):
    if type(porta) is not int or not 1 <= porta <= 65535:
        raise ValueError('Porta inválida.')
    fontes = (nativa or consultar_nativa, independente or consultar_cim)
    anteriores = None
    evidencias = []
    for _ in range(2):
        amostra = []
        for fonte in fontes:
            try:
                result = fonte(porta)
                if not isinstance(result, dict) or result.get('ok') is not True:
                    evidence = {k: result[k] for k in ('codigo', 'familia', 'motivo') if isinstance(result, dict) and k in result}
                    return {'estado': 'indeterminada', 'motivo': 'fonte_falhou', 'evidencias': [*evidencias, evidence]}
                amostra.append(normalizar_linhas(result['linhas'], porta))
            except (OSError, ValueError, TypeError, KeyError):
                return {'estado': 'indeterminada', 'motivo': 'fonte_recusada'}
        if amostra[0] != amostra[1] or (anteriores is not None and anteriores != amostra[0]):
            return {'estado': 'indeterminada', 'motivo': 'fontes_divergentes_ou_corrida'}
        anteriores = amostra[0]
        evidencias.append({'fontes_concordantes': True})
    return {'estado': 'ocupada' if anteriores else 'livre', 'porta': porta,
            'linhas': anteriores, 'evidencias': evidencias}


def exigir_livre(resultado):
    if (resultado.get('estado') != 'livre' or resultado.get('linhas') != []
            or resultado.get('evidencias') != [{'fontes_concordantes': True}] * 2):
        raise PortaIndeterminada('Start recusado: porta ocupada ou não atestada.')


def exigir_pid(resultado, pid):
    if (type(pid) is not int or pid <= 0 or resultado.get('estado') != 'ocupada'
            or resultado.get('linhas') != [('127.0.0.1', resultado.get('porta'), pid)]
            or resultado.get('evidencias') != [{'fontes_concordantes': True}] * 2):
        raise PortaIndeterminada('Listener/PID divergente ou não atestado.')


def bind_efemero(*, criar_socket=None):
    """Diagnóstico auxiliar: SOMENTE port=0, sem listen; não atesta a 55439."""
    import socket
    sock = None
    try:
        sock = criar_socket() if criar_socket else socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(('127.0.0.1', 0))
        if not 1 <= sock.getsockname()[1] <= 65535:
            raise ValueError('Porta efêmera inválida.')
        return {'estado': 'bind_efemero_confirmado'}
    except (OSError, ValueError):
        return {'estado': 'indeterminada'}
    finally:
        if sock is not None:
            sock.close()
