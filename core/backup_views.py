from django.contrib import admin
from django.urls import path
from django.http import HttpResponse, FileResponse, JsonResponse, HttpResponseForbidden
from django.shortcuts import render, redirect
from django.contrib.admin.views.decorators import staff_member_required
from django.utils.decorators import method_decorator
from django.views import View
from django.core.management import call_command
from django.core import serializers
from django.apps import apps
from functools import wraps
from deploy.models import BackupHistorico
from django.core.files.storage import default_storage, FileSystemStorage
from django.conf import settings
from pathlib import Path
import stat

import subprocess
import os
import datetime
import io
import sys
import json
import threading
import zipfile
import uuid
import re
import tempfile
import logging
import hashlib
from django.db import connections, close_old_connections
from django.utils import timezone
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


def _backup_dir():
    """Seleciona o diretório operacional; configuração explícita deve ser privada."""
    configured = os.environ.get('GEREIGREJA_BACKUP_DIR')
    if not configured:
        os.makedirs('backup', mode=0o700, exist_ok=True)
        return 'backup'

    directory = Path(configured)
    if not directory.is_absolute() or directory.resolve() != directory:
        raise BackupConfiguracaoInvalida('Diretório privado de backups inválido.')
    public_roots = [settings.MEDIA_ROOT, settings.STATIC_ROOT]
    if isinstance(default_storage, FileSystemStorage):
        public_roots.append(default_storage.location)
    for root in public_roots:
        if root:
            root = Path(root).resolve()
            if directory.is_relative_to(root) or root.is_relative_to(directory):
                raise BackupConfiguracaoInvalida('Backups não podem compartilhar diretório com mídia ou arquivos estáticos.')
    directory.mkdir(mode=0o700, exist_ok=True)
    info = directory.stat()
    if not stat.S_ISDIR(info.st_mode) or info.st_mode & 0o077:
        raise BackupConfiguracaoInvalida('Diretório de backups exige permissões privadas (0700).')
    if hasattr(os, 'geteuid') and info.st_uid != os.geteuid():
        raise BackupConfiguracaoInvalida('Diretório de backups pertence a outro usuário.')
    return str(directory)


def _backup_path(filename):
    if not filename or filename in ('.', '..') or '/' in filename or chr(92) in filename:
        raise BackupConfiguracaoInvalida('Nome de arquivo de backup inválido.')
    path = os.path.join(_backup_dir(), filename)
    if os.path.islink(path):
        raise BackupConfiguracaoInvalida('Arquivo de backup inválido.')
    return path


def _backup_pg_tool(name):
    configured = os.environ.get('GEREIGREJA_BACKUP_PG_BIN')
    if not configured:
        return name
    binary = Path(configured) / name
    if not binary.is_absolute() or not binary.is_file() or not os.access(binary, os.X_OK):
        raise BackupConfiguracaoInvalida('Cliente PostgreSQL de backup não disponível.')
    return str(binary)


def _is_ajax_request(request):
    return request.headers.get('X-Requested-With') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', '')


def _backup_access_denied(request, message='Acesso negado. Esta operação é restrita ao superusuário da plataforma.'):
    if _is_ajax_request(request):
        return JsonResponse({'erro': message, 'codigo': 'acesso_negado'}, status=403)
    return HttpResponseForbidden(message)


def _backup_login_required(request):
    message = 'Sessão expirada. Faça login novamente para continuar.'
    if _is_ajax_request(request):
        return JsonResponse({'erro': message, 'codigo': 'sessao_expirada'}, status=401)
    return redirect(f"/admin/login/?next={request.get_full_path()}")


def superuser_backup_required(view_func):
    """Restringe backup global ao superusuário da plataforma (não inclui admin de ministério)."""
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return _backup_login_required(request)
        if not request.user.is_superuser:
            return _backup_access_denied(request)
        return view_func(request, *args, **kwargs)
    return _wrapped


def _rotacao_backups(dias_retencao=30):
    """Remove backups mais antigos que dias_retencao dias (padrão: 30 dias)."""
    try:
        _backup_dir()
        limite_data = timezone.now() - datetime.timedelta(days=dias_retencao)
        backups_antigos = BackupHistorico.objects.filter(criado_em__lt=limite_data)
        
        deletados = 0
        for backup in backups_antigos:
            # Tentar deletar arquivo físico
            try:
                filepath = _backup_path(backup.arquivo)
                if os.path.exists(filepath):
                    os.remove(filepath)
                if os.path.exists(filepath + '.sha256'):
                    os.remove(filepath + '.sha256')
            except Exception:
                pass
            
            # Registrar em log
            try:
                log_path = _backup_path('backup_log.txt')
                ts = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
                with open(log_path, 'a', encoding='utf-8') as lf:
                    lf.write(f"{ts} - Backup rotacionado (deletado): {backup.arquivo}\n")
            except Exception:
                pass
            
            # Deletar do banco
            backup.delete()
            deletados += 1
        
        if deletados > 0:
            try:
                log_path = _backup_path('backup_log.txt')
                with open(log_path, 'a', encoding='utf-8') as lf:
                    lf.write(f"--- Total deletado por rotação: {deletados} backup(s)\n")
            except Exception:
                pass
    except Exception:
        pass


def _sha256_arquivo(filepath):
    digest = hashlib.sha256()
    with open(filepath, 'rb') as origem:
        for bloco in iter(lambda: origem.read(1024 * 1024), b''):
            digest.update(bloco)
    return digest.hexdigest()


def _registrar_integridade(filepath):
    digest = _sha256_arquivo(filepath)
    with tempfile.NamedTemporaryFile(mode='w', encoding='ascii', dir=os.path.dirname(filepath), delete=False) as f:
        temp_path = f.name
        try:
            f.write(f'{digest}  {os.path.basename(filepath)}\n')
            f.close()
            os.replace(temp_path, filepath + '.sha256')
        finally:
            if os.path.exists(temp_path):
                os.unlink(temp_path)


def _registrar_backup(request, filename, filepath, tipo, *, estrito=False):
    """Registra backup em log de arquivo e no banco de dados. Executa rotação de backups antigos."""
    # Log em arquivo (compatibilidade com rotina existente)
    try:
        log_path = _backup_path('backup_log.txt')
        ts = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
        with open(log_path, 'a', encoding='utf-8') as lf:
            lf.write(f"{ts} - Backup criado: {filename}\n")
    except Exception:
        pass

    # Persistencia no banco (fonte de verdade para producao)
    try:
        tamanho_bytes = os.path.getsize(filepath) if os.path.exists(filepath) else 0
        if estrito and tamanho_bytes <= 0:
            raise RuntimeError('Arquivo de backup ausente ou vazio.')
        if estrito:
            _registrar_integridade(filepath)
        BackupHistorico.objects.create(
            arquivo=filename,
            tipo=tipo,
            tamanho_bytes=tamanho_bytes,
            usuario=request.user if request.user.is_authenticated else None,
        )
    except Exception:
        if estrito:
            raise
    
    # Executar rotação de backups antigos (a cada novo backup)
    _rotacao_backups(dias_retencao=30)


def _executar_backup_json(filepath, *, estrito=False):
    """Gera backup JSON válido de forma incremental, ignorando modelos com falha."""
    excluded_app_labels = {
        'contenttypes',
        'admin',
        'sessions',
    }
    excluded_model_labels = {
        'auth.permission',
        'admin.logentry',
        'sessions.session',
        'contenttypes.contenttype',
    }

    models_to_dump = []
    for model in apps.get_models():
        meta = model._meta
        app_label = meta.app_label
        model_label = f'{app_label}.{meta.model_name}'

        if app_label in excluded_app_labels:
            continue
        if model_label in excluded_model_labels:
            continue
        if meta.proxy or not meta.managed:
            continue

        models_to_dump.append(model)

    serialized_any = False
    errors = []

    with open(filepath, 'w', encoding='utf-8') as out:
        out.write('[\n')

        for model in models_to_dump:
            model_label = f'{model._meta.app_label}.{model._meta.model_name}'
            try:
                queryset = model._default_manager.all().iterator(chunk_size=200)

                for obj in queryset:
                    payload = serializers.serialize('json', [obj], ensure_ascii=False)
                    item = payload[1:-1].strip()
                    if not item:
                        continue

                    if serialized_any:
                        out.write(',\n')

                    out.write(item)
                    serialized_any = True
            except Exception as exc:
                errors.append(f'{model_label}: {exc}')

        out.write('\n]\n')

    if not serialized_any:
        detail = '; '.join(errors[:5]) if errors else 'nenhum registro encontrado'
        raise RuntimeError(f'Falha ao gerar backup JSON: {detail}')

    if errors:
        if estrito:
            raise RuntimeError('Backup JSON incompleto.')
        try:
            log_path = _backup_path('backup_log.txt')
            ts = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
            with open(log_path, 'a', encoding='utf-8') as lf:
                lf.write(f"{ts} - Backup JSON com modelos ignorados: {len(errors)}\n")
                for err in errors[:20]:
                    lf.write(f"  - {err}\n")
        except Exception:
            pass


def _adicionar_storage_ao_zip(zipf, storage, path=''):
    """Adiciona arquivos do storage Django ao zip de forma recursiva."""
    total_arquivos = 0
    diretorios, arquivos = storage.listdir(path)

    for nome_arquivo in arquivos:
        storage_path = f'{path}/{nome_arquivo}' if path else nome_arquivo
        with storage.open(storage_path, 'rb') as arquivo_origem:
            zipf.writestr(storage_path, arquivo_origem.read())
        total_arquivos += 1

    for nome_diretorio in diretorios:
        diretorio_path = f'{path}/{nome_diretorio}' if path else nome_diretorio
        total_arquivos += _adicionar_storage_ao_zip(zipf, storage, diretorio_path)

    return total_arquivos

# View para backup JSON (funciona em qualquer ambiente)
@superuser_backup_required
def backup_json(request):
    """Backup usando Django dumpdata - funciona no servidor sem pg_dump"""
    try:
        filename = f"backup_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex}.json"
        filepath = _backup_path(filename)
        
        _preparar_arquivo_privado(filepath)

        # Usar dumpdata em subprocesso com exclusões seguras
        _executar_backup_json(filepath)

        _registrar_backup(request, filename, filepath, 'json')
        
        # Retornar arquivo para download
        response = FileResponse(open(filepath, 'rb'), as_attachment=True, filename=filename)
        return response
    except Exception as e:
        return HttpResponse(f'Erro ao gerar backup JSON: {e}', status=500)

# View para backup SQL (apenas para ambiente local com pg_dump)
# View para backup SQL (apenas para ambiente local com pg_dump)
@superuser_backup_required
def backup_custom(request):
    """Backup usando pg_dump - apenas funciona localmente ou com pg_dump instalado"""
    try:
        filename = f"backup_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex}.dump"
        filepath = _backup_path(filename)
        
        _preparar_arquivo_privado(filepath)
        
        _executar_pg_dump(filepath)
        _registrar_backup(request, filename, filepath, 'dump', estrito=True)
        response = FileResponse(open(filepath, 'rb'), as_attachment=True, filename=filename)
        return response
    except BackupConfiguracaoInvalida as exc:
        return HttpResponse(str(exc), status=503)
    except Exception:
        return HttpResponse('Erro ao gerar backup PostgreSQL.', status=500)

# View para backup SQL
@superuser_backup_required
def backup_sql(request):
    """Backup SQL usando pg_dump - apenas funciona localmente"""
    try:
        filename = f"backup_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex}.sql"
        filepath = _backup_path(filename)
        
        _preparar_arquivo_privado(filepath)
        
        _executar_pg_dump(filepath, formato='p')
        _registrar_backup(request, filename, filepath, 'sql', estrito=True)
        response = FileResponse(open(filepath, 'rb'), as_attachment=True, filename=filename)
        return response
    except BackupConfiguracaoInvalida as exc:
        return HttpResponse(str(exc), status=503)
    except Exception:
        return HttpResponse('Erro ao gerar backup PostgreSQL.', status=500)

# View para backup de arquivos (media)
@superuser_backup_required
def backup_arquivos(request):
    """Backup de todos os arquivos da pasta media (uploads, fotos, documentos)"""
    try:
        import zipfile
        from django.conf import settings
        
        filename = f"backup_arquivos_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex}.zip"
        filepath = _backup_path(filename)
        
        _preparar_arquivo_privado(filepath)

        # Criar ZIP a partir do backend de storage configurado (local ou remoto)
        try:
            with zipfile.ZipFile(filepath, 'w', zipfile.ZIP_DEFLATED) as zipf:
                total_arquivos = _adicionar_storage_ao_zip(zipf, default_storage)
        except NotImplementedError:
            return HttpResponse(
                'O storage atual não suporta listagem de arquivos para gerar ZIP automático. '
                'No ambiente atual, os arquivos estão em storage remoto e exigem rotina específica de exportação.',
                status=400,
            )

        if total_arquivos == 0:
            return HttpResponse(
                'Nenhum arquivo foi encontrado no storage configurado para gerar o ZIP de backup.',
                status=404,
            )
        
        # Verificar se o arquivo foi criado
        if not os.path.exists(filepath) or os.path.getsize(filepath) == 0:
            return HttpResponse('Erro ao criar arquivo de backup.', status=500)

        _registrar_backup(request, filename, filepath, 'zip')
        
        # Retornar arquivo para download
        response = FileResponse(open(filepath, 'rb'), as_attachment=True, filename=filename)
        return response
        
    except Exception as e:
        return HttpResponse(f'Erro ao gerar backup de arquivos: {e}', status=500)


# Dashboard central de backups
@superuser_backup_required
def backup_central(request):
    """Página central com todos os backups, histórico e barra de progresso."""
    try:
        backups = BackupHistorico.objects.all().order_by('-criado_em')[:50]
        for backup in backups:
            backup.arquivo_disponivel = os.path.isfile(_backup_path(backup.arquivo))
            backup.sha256_disponivel = backup.arquivo_disponivel and os.path.isfile(_backup_path(backup.arquivo + '.sha256'))
        
        # Se for requisição AJAX, retornar JSON
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            backups_list = []
            for backup in backups:
                backups_list.append({
                    'id': backup.id,
                    'arquivo': backup.arquivo,
                    'tipo': backup.tipo,
                    'tamanho_bytes': backup.tamanho_bytes,
                    'criado_em': backup.criado_em.isoformat(),
                    'arquivo_disponivel': backup.arquivo_disponivel,
                    'sha256_disponivel': backup.sha256_disponivel,
                })
            return JsonResponse({
                'backups': backups_list,
                'total_backups': BackupHistorico.objects.count(),
            })
        
        # Caso contrário, retornar template HTML
        context = {
            'backups': backups,
            'total_backups': BackupHistorico.objects.count(),
        }
        return render(request, 'backup/backup_central.html', context)
    except Exception as e:
        return HttpResponse(f'Erro ao listar backups: {e}', status=500)


@superuser_backup_required
def backup_status(request):
    """API endpoint que retorna status de progresso do backup em andamento."""
    try:
        job_id = request.GET.get('job_id')
        if not job_id:
            return JsonResponse({'em_progresso': False, 'percentual': 0, 'estado': 'desconhecido'})
        if not re.fullmatch(r'[0-9a-f]{32}', job_id):
            return JsonResponse({'erro': 'Identificador inválido'}, status=400)
        status_file = _status_path(job_id)
        
        if os.path.exists(status_file):
            with open(status_file, 'r', encoding='utf-8') as f:
                status_data = json.load(f)
            response = JsonResponse(status_data)
            response['Cache-Control'] = 'no-store'
            return response
        else:
            return JsonResponse({'em_progresso': False, 'percentual': 0, 'estado': 'desconhecido'})
    except Exception:
        return JsonResponse({'erro': 'Não foi possível consultar o status.'}, status=500)


def _status_path(job_id):
    return _backup_path(f'.backup_progress_{job_id}.json')


def _registrar_progresso(job_id, percentual, mensagem='', *, estado='executando'):
    """Publica atomicamente o estado de uma execução, inclusive o resultado final."""
    directory = _backup_dir()
    data = {
        'job_id': job_id,
        'estado': estado,
        'em_progresso': estado == 'executando',
        'percentual': percentual,
        'mensagem': mensagem,
        'timestamp': timezone.now().isoformat(),
    }
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=directory, delete=False) as f:
        temp_path = f.name
        try:
            json.dump(data, f, ensure_ascii=False)
            f.close()
            os.replace(temp_path, _status_path(job_id))
        finally:
            if os.path.exists(temp_path):
                os.unlink(temp_path)


class BackupConfiguracaoInvalida(RuntimeError):
    """Erro operacional de configuração com mensagem segura para o administrador."""


def _preparar_arquivo_privado(filepath):
    # O nome inclui um job_id único; nunca sobrescrever um arquivo anterior.
    os.close(os.open(filepath, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))


def _executar_pg_dump(filepath, formato='c'):
    """Usa a conexão PostgreSQL configurada pelo Django, sem alvo padrão embutido."""
    config = connections['default'].settings_dict
    if config['ENGINE'] != 'django.db.backends.postgresql' or not all(
        config.get(key) for key in ('HOST', 'PORT', 'NAME', 'USER', 'PASSWORD')
    ):
        raise RuntimeError('Configuração PostgreSQL incompleta.')
    env = os.environ.copy()
    for key in ('PGHOST', 'PGHOSTADDR', 'PGPORT', 'PGDATABASE', 'PGUSER', 'PGSERVICE', 'PGSERVICEFILE'):
        env.pop(key, None)
    env['PGPASSWORD'] = config['PASSWORD']
    for option, variable in (('sslmode', 'PGSSLMODE'), ('sslrootcert', 'PGSSLROOTCERT'),
                             ('sslcert', 'PGSSLCERT'), ('sslkey', 'PGSSLKEY')):
        if config.get('OPTIONS', {}).get(option):
            env[variable] = str(config['OPTIONS'][option])
    # Em conexões remotas, não permitir que o backup use TLS sem validar a identidade.
    if config['HOST'] not in ('localhost', '127.0.0.1', '::1'):
        ca = os.environ.get('GEREIGREJA_BACKUP_CA_FILE')
        if ca:
            ca_path = Path(ca)
            if not ca_path.is_absolute() or not ca_path.is_file() or not os.access(ca_path, os.R_OK):
                raise BackupConfiguracaoInvalida('Certificado CA de backup não disponível.')
            env['PGSSLMODE'] = 'verify-full'
            env['PGSSLROOTCERT'] = str(ca_path)
        if env.get('PGSSLMODE') != 'verify-full':
            raise BackupConfiguracaoInvalida('Backup remoto exige TLS verify-full configurado no servidor.')
    env['PGCONNECT_TIMEOUT'] = str(config.get('OPTIONS', {}).get('connect_timeout', 5))
    pg_dump = _backup_pg_tool('pg_dump')
    pg_restore = _backup_pg_tool('pg_restore') if formato == 'c' else None
    subprocess.run([
        pg_dump, '-w', '-h', config['HOST'], '-p', str(config['PORT']),
        '-U', config['USER'], '-d', config['NAME'], '-F', formato, '-b',
        '-f', filepath,
    ], check=True, env=env, timeout=1800, capture_output=True)
    if formato == 'c':
        subprocess.run([pg_restore, '--list', filepath], check=True,
                       timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


@superuser_backup_required
def iniciar_backup(request, tipo):
    """Inicia backup do tipo especificado em thread separada."""
    if request.method != 'POST':
        return JsonResponse({'erro': 'Método não permitido'}, status=405)
    
    tipo_valido = tipo in ['json', 'zip', 'pg_dump']
    if not tipo_valido:
        return JsonResponse({'erro': 'Tipo de backup inválido'}, status=400)

    job_id = uuid.uuid4().hex
    try:
        _registrar_progresso(job_id, 0, 'Backup aguardando execução...')
    except BackupConfiguracaoInvalida as exc:
        return JsonResponse({'erro': str(exc), 'codigo': 'configuracao_backup'}, status=503)
    except OSError:
        return JsonResponse({'erro': 'Não foi possível preparar o backup.'}, status=500)

    def executar_backup_thread():
        filepath = None
        try:
            close_old_connections()
            timestamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
            prefixo = f'{timestamp}_{job_id}'
            if tipo == 'json':
                filename = f"backup_{prefixo}.json"
                filepath = _backup_path(filename)
                _preparar_arquivo_privado(filepath)
                _registrar_progresso(job_id, 10, 'Iniciando geração de dados JSON...')
                _executar_backup_json(filepath, estrito=True)
                tipo_arquivo = 'json'
            
            elif tipo == 'zip':
                filename = f"backup_arquivos_{prefixo}.zip"
                filepath = _backup_path(filename)
                _preparar_arquivo_privado(filepath)
                _registrar_progresso(job_id, 10, 'Iniciando compactação de arquivos...')
                
                import zipfile
                with zipfile.ZipFile(filepath, 'w', zipfile.ZIP_DEFLATED) as zipf:
                    if not _adicionar_storage_ao_zip(zipf, default_storage):
                        raise RuntimeError('Storage vazio.')
                tipo_arquivo = 'zip'
            
            elif tipo == 'pg_dump':
                filename = f"backup_{prefixo}.dump"
                filepath = _backup_path(filename)
                _preparar_arquivo_privado(filepath)
                _registrar_progresso(job_id, 10, 'Iniciando pg_dump...')
                _executar_pg_dump(filepath)
                tipo_arquivo = 'dump'

            _registrar_progresso(job_id, 90, 'Finalizando...')
            _registrar_backup(request, filename, filepath, tipo_arquivo, estrito=True)
        except BackupConfiguracaoInvalida as exc:
            logging.getLogger(__name__).warning('Backup %s: configuração de backup não homologada.', job_id)
            _registrar_progresso(job_id, 0, str(exc), estado='falha')
        except Exception as exc:
            logging.getLogger(__name__).error('Falha no backup %s: %s', job_id, type(exc).__name__)
            _registrar_progresso(job_id, 0, 'Falha ao gerar ou registrar o backup.', estado='falha')
        else:
            _registrar_progresso(job_id, 100, 'Backup concluído.', estado='sucesso')
        finally:
            connections.close_all()
    
    # Iniciar em thread separada
    thread = threading.Thread(target=executar_backup_thread, daemon=True)
    try:
        thread.start()
    except RuntimeError:
        _registrar_progresso(job_id, 0, 'Não foi possível iniciar o backup.', estado='falha')
        return JsonResponse({'erro': 'Não foi possível iniciar o backup.'}, status=500)
    
    return JsonResponse({'sucesso': True, 'job_id': job_id, 'mensagem': f'Backup {tipo} iniciado'})


@superuser_backup_required
def deletar_backup(request, backup_id):
    """Deleta um backup e seu arquivo associado."""
    if request.method != 'DELETE':
        return JsonResponse({'erro': 'Método não permitido'}, status=405)
    
    try:
        backup = BackupHistorico.objects.get(id=backup_id)
        filepath = _backup_path(backup.arquivo)
        
        # Deletar arquivo físico
        if os.path.exists(filepath):
            os.remove(filepath)
        if os.path.exists(filepath + '.sha256'):
            os.remove(filepath + '.sha256')
        
        # Deletar registro do banco
        backup.delete()
        
        return JsonResponse({'sucesso': True, 'mensagem': 'Backup deletado'})
    except BackupHistorico.DoesNotExist:
        return JsonResponse({'erro': 'Backup não encontrado'}, status=404)
    except Exception as e:
        return JsonResponse({'erro': str(e)}, status=500)


@superuser_backup_required
def download_backup(request, backup_id):
    """Download de um arquivo de backup."""
    try:
        backup = BackupHistorico.objects.get(id=backup_id)
        filepath = _backup_path(backup.arquivo)
        
        if not os.path.exists(filepath):
            return HttpResponse('Arquivo não encontrado', status=404)
        manifest = _backup_path(backup.arquivo + '.sha256')
        if request.GET.get('sha256') == '1':
            if not os.path.exists(manifest):
                return HttpResponse('SHA-256 não registrado para este backup.', status=404)
            response = FileResponse(open(manifest, 'rb'), as_attachment=True, filename=backup.arquivo + '.sha256')
            response['Cache-Control'] = 'private, no-store'
            return response
        if os.path.isfile(manifest):
            with open(manifest, encoding='ascii') as f:
                esperado = f.read(64)
            if not re.fullmatch(r'[0-9a-f]{64}', esperado) or _sha256_arquivo(filepath) != esperado:
                return HttpResponse('Integridade SHA-256 divergente. Backup não disponibilizado.', status=409)
        
        response = FileResponse(open(filepath, 'rb'), as_attachment=True, filename=backup.arquivo)
        response['Cache-Control'] = 'private, no-store'
        return response
    except BackupHistorico.DoesNotExist:
        return HttpResponse('Backup não encontrado', status=404)
    except Exception as e:
        return HttpResponse(f'Erro: {e}', status=500)


# URLs para as views de backup
backup_urls = [
    path('backup/', backup_central, name='backup_central'),
    path('backup/status/', backup_status, name='backup_status'),
    path('backup/iniciar/<str:tipo>/', iniciar_backup, name='iniciar_backup'),
    path('backup/deletar/<int:backup_id>/', deletar_backup, name='deletar_backup'),
    path('backup/download/<int:backup_id>/', download_backup, name='download_backup'),
    path('backup/json/', backup_json, name='backup_json'),
    path('backup/arquivos/', backup_arquivos, name='backup_arquivos'),
    path('backup/custom/', backup_custom, name='backup_custom'),
    path('backup/sql/', backup_sql, name='backup_sql'),
]
