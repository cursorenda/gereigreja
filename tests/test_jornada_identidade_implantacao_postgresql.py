"""
Testes de concorrência real (PostgreSQL) para identificação de implantação na Jornada.
Executar apenas com settings P3.13 descartável autorizado:
  manage.py test tests.test_jornada_identidade_implantacao_postgresql --settings=core.settings_test_postgresql -v 2
"""
import threading
import time
from datetime import timedelta
from unittest import mock, skipUnless

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection, connections
from django.test import Client, TransactionTestCase
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from configuracao.models import AssinaturaMinisterio, Igreja, Ministerio, PerfilUsuario, Plano
from contas.constants import ADMIN_MINISTERIO
from contas.contexto_atuacao import resolver_contextos_atuacao

User = get_user_model()

IS_POSTGRES = connection.vendor == 'postgresql'
SKIP_REASON = 'Teste de concorrência real exige PostgreSQL descartável (P3.13). Não comprova concorrência em SQLite/outros backends.'


@skipUnless(IS_POSTGRES, SKIP_REASON)
class JornadaIdentidadeImplantacaoPostgreSQLTests(TransactionTestCase):
    databases = {'default'}

    def _garantir_assinatura(self, ministerio):
        plano, _ = Plano.objects.get_or_create(codigo_plano='pioneiro', defaults={'nome': 'Pioneiro', 'preco_mensal': 0, 'preco_anual': 0, 'ativo': True, 'is_visible': True, 'liberado_publicamente': True, 'contratacao_publica_liberada': True})
        AssinaturaMinisterio.objects.get_or_create(ministerio=ministerio, defaults={'plano': plano, 'status': 'ativa', 'data_inicio': timezone.now(), 'data_fim': timezone.now() + timedelta(days=365)})

    def _criar_independente(self, email='admin@exemplo.com', confirmada=True):
        user = User.objects.create_user(username=email, email=email, password='SenhaForte123!@#', first_name='Ana', last_name='Admin')
        m = Ministerio.objects.create(nome_fantasia='Igreja Vida Nova', administrador_principal=user, ativo=True)
        if confirmada:
            m.jornada_estrutura_organizada_em = timezone.now()
            m.save(update_fields=['jornada_estrutura_organizada_em'])
        igreja = Igreja.objects.get(ministerio=m)
        igreja.nome_igreja = 'Igreja Vida Nova'
        igreja.tipo_igreja = 'independente'
        igreja.cidade = 'Teofilo Otoni'
        igreja.estado = 'MG'
        igreja.igreja_superior = None
        igreja.save()
        PerfilUsuario.objects.get_or_create(user=user, defaults={'ministerio': m})
        g, _ = Group.objects.get_or_create(name=ADMIN_MINISTERIO)
        user.groups.add(g)
        self._garantir_assinatura(m)
        return user, m, igreja

    def _criar_admin_extra(self, ministerio, email, nome='Beto'):
        user = User.objects.create_user(username=email, email=email, password='SenhaForte123!@#', first_name=nome, last_name='Outro')
        PerfilUsuario.objects.get_or_create(user=user, defaults={'ministerio': ministerio})
        g, _ = Group.objects.get_or_create(name=ADMIN_MINISTERIO)
        user.groups.add(g)
        return user

    def _client_autenticado(self, user, ministerio, igreja):
        client = Client()
        ok = client.login(username=user.email, password='SenhaForte123!@#')
        self.assertTrue(ok, 'login falhou')
        contextos = resolver_contextos_atuacao(user)
        admin = [c for c in contextos if c.tipo == 'admin-ministerio' and str(c.escopo_id) == str(ministerio.id)]
        self.assertTrue(admin, f'contexto admin não encontrado: {contextos}')
        session = client.session
        session['contexto_atuacao'] = admin[0].chave
        session['igreja_ativa_id'] = igreja.id
        session.save()
        return client

    def _versao(self, ministerio):
        ministerio.refresh_from_db()
        dt = ministerio.jornada_implantacao_atualizada_em
        return dt.isoformat() if dt else ''

    def _post_payload(self, *, funcao, conduz, versao_vista, destino='continuar', confirmar=False):
        data = {
            'acao': 'salvar_identificacao_implantacao',
            'funcao_declarada': funcao,
            'conduz_implantacao': conduz,
            'destino': destino,
            'versao_vista': versao_vista,
        }
        if confirmar:
            data['confirmar_substituicao'] = '1'
        return data

    def _capturar_contexto_resposta(self, resp):
        """Extrai apenas marcadores sintéticos seguros do contexto (sem cookies/tokens/HTML integral)."""
        ctx = {}
        keys = (
            'conflito_versao_identificacao',
            'confirmar_substituicao_identificacao',
            'implantacao_versao',
            'destino_original',
            'autor_registro_anterior',
        )
        raw_ctx = getattr(resp, 'context', None)
        if raw_ctx is not None:
            for key in keys:
                try:
                    value = raw_ctx.get(key)
                except Exception:
                    value = '<indisponivel>'
                # normaliza valores para tipos simples/seguros em diagnóstico
                if hasattr(value, 'isoformat'):
                    value = value.isoformat()
                elif isinstance(value, (str, bool, int)) or value is None:
                    pass
                else:
                    value = str(value)
                ctx[key] = value
        return ctx

    def _extrair_marcador_conflito(self, content):
        """Retorna trecho curto e sintético ao redor do marcador de conflito, se existir."""
        marker = 'Conflito de atualização.'
        idx = content.find(marker)
        if idx == -1:
            return ''
        start = max(0, idx - 40)
        end = min(len(content), idx + 120)
        return content[start:end]

    def _executar_concorrente(self, *, c1, c2, payload1, payload2):
        """Executa dois POSTs reais simultâneos; pausa o 1º dentro da transação após select_for_update."""
        url = reverse('configuracao:jornada_estrutura_igreja')
        barrier = threading.Barrier(2, timeout=15)
        first_inside = threading.Event()
        release_first = threading.Event()
        results = {}
        errors = []
        first_holder = {'thread': None}
        holder_lock = threading.Lock()
        worker_pids = {}
        pid_lock = threading.Lock()

        from django.db.models.query import QuerySet
        real_select_for_update = QuerySet.select_for_update
        real_get = QuerySet.get
        real_ministerio_save = Ministerio.save
        winner_save_info = {}

        def wrapped_select_for_update(self_qs, *a, **kw):
            qs = real_select_for_update(self_qs, *a, **kw)
            model = getattr(self_qs, 'model', None)
            if model is Ministerio and threading.current_thread().name in ('worker1', 'worker2'):
                qs._p313_mark = True
            return qs

        def instrumented_ministerio_save(self_min, *args, **kwargs):
            result = real_ministerio_save(self_min, *args, **kwargs)
            # captura versão produzida pela gravação vencedora após save efetivo (dentro da transação)
            update_fields = kwargs.get('update_fields')
            tracked = {'jornada_implantacao_funcao', 'jornada_implantacao_conduz', 'jornada_implantacao_atualizada_em', 'jornada_implantacao_registrada_por'}
            name = threading.current_thread().name
            if name in ('worker1', 'worker2') and self_min.jornada_implantacao_atualizada_em is not None:
                if update_fields is None or tracked.intersection(set(update_fields)):
                    with holder_lock:
                        is_holder = first_holder.get('thread') == name
                    # registra o primeiro save de identificação do vencedor (após save real)
                    if is_holder and 'winner_saved_version' not in winner_save_info:
                        winner_save_info['winner_saved_version'] = self_min.jornada_implantacao_atualizada_em.isoformat()
                        winner_save_info['winner_saved_by'] = name
                        winner_save_info['winner_saved_ministerio_id'] = self_min.pk
                        winner_save_info['winner_saved_funcao'] = self_min.jornada_implantacao_funcao
                        winner_save_info['winner_saved_conduz'] = self_min.jornada_implantacao_conduz
                        winner_save_info['winner_saved_registrada_por_id'] = self_min.jornada_implantacao_registrada_por_id
            return result

        def instrumented_get(qs, *args, **kwargs):
            model = getattr(qs, 'model', None)
            marked = model is Ministerio and getattr(qs, '_p313_mark', False) and threading.current_thread().name in ('worker1', 'worker2')
            if marked:
                name = threading.current_thread().name
                # captura PID real do worker ANTES do SELECT FOR UPDATE efetivo (real_get bloqueante)
                with connections['default'].cursor() as cursor:
                    cursor.execute('SELECT pg_backend_pid()')
                    pid = int(cursor.fetchone()[0])
                with pid_lock:
                    worker_pids[name] = pid
                # o SELECT FOR UPDATE real acontece aqui; o 2º worker bloqueia neste ponto
                obj = real_get(qs, *args, **kwargs)
                # somente após aquisição efetiva do bloqueio (real_get retornou) define vencedor real
                with holder_lock:
                    if first_holder['thread'] is None:
                        first_holder['thread'] = name
                        first_holder['pid'] = pid
                        is_first = True
                    else:
                        is_first = first_holder['thread'] == name
                if is_first:
                    first_inside.set()
                    got = release_first.wait(timeout=15)
                    if not got:
                        raise TimeoutError(f'{name}: timeout aguardando liberação do lock (release_first)')
                return obj
            return real_get(qs, *args, **kwargs)

        def worker(name, client, payload):
            connections.close_all()
            try:
                barrier.wait(timeout=15)
                resp = client.post(url, payload)
                content = resp.content.decode('utf-8', errors='ignore')
                results[name] = {
                    'status': resp.status_code,
                    'location': resp.get('Location', ''),
                    'context': self._capturar_contexto_resposta(resp),
                    'conflict_marker': self._extrair_marcador_conflito(content),
                    'has_confirmacao_marker': 'Confirmo que desejo substituir o registro anterior' in content,
                    'has_invite_text': 'Convidar Novo Usuário' in content,
                    'content_len': len(content),
                }
            except Exception as e:
                errors.append((name, repr(e)))
            finally:
                try:
                    connections.close_all()
                except Exception:
                    pass

        monitor_info = {
            'blocked_seen': False,
            'blocking_rows': [],
            'first_pid': None,
            'second_pid': None,
            'first_thread': None,
            'second_thread': None,
            'worker_pids_snapshot': {},
            'winner_saved_version': None,
            'winner_save_info': {},
        }

        with mock.patch.object(QuerySet, 'select_for_update', wrapped_select_for_update), \
             mock.patch.object(QuerySet, 'get', instrumented_get), \
             mock.patch.object(Ministerio, 'save', instrumented_ministerio_save):
            t1 = threading.Thread(target=worker, name='worker1', args=('worker1', c1, payload1), daemon=True)
            t2 = threading.Thread(target=worker, name='worker2', args=('worker2', c2, payload2), daemon=True)
            t1.start()
            t2.start()
            try:
                self.assertTrue(first_inside.wait(timeout=15), 'nenhum worker adquiriu o lock a tempo')
                monitor_info['first_thread'] = first_holder['thread']
                monitor_info['first_pid'] = first_holder.get('pid')
                second_thread = 'worker2' if first_holder['thread'] == 'worker1' else 'worker1'
                monitor_info['second_thread'] = second_thread

                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    with pid_lock:
                        monitor_info['worker_pids_snapshot'] = dict(worker_pids)
                    with connection.cursor() as cursor:
                        cursor.execute("""
                            SELECT blocked.pid, pg_blocking_pids(blocked.pid) AS blockers
                            FROM pg_stat_activity blocked
                            WHERE blocked.datname = current_database()
                              AND cardinality(pg_blocking_pids(blocked.pid)) > 0
                        """)
                        rows = cursor.fetchall()
                    known = set(monitor_info['worker_pids_snapshot'].values())
                    relevant = [r for r in rows if int(r[0]) in known or any(int(b) in known for b in (r[1] or []))]
                    if relevant:
                        monitor_info['blocking_rows'] = [(int(r[0]), [int(b) for b in (r[1] or [])]) for r in rows]
                        for blocked_pid, blockers in monitor_info['blocking_rows']:
                            if monitor_info['first_pid'] and int(monitor_info['first_pid']) in blockers:
                                monitor_info['second_pid'] = blocked_pid
                        # prova forte: segundo worker reportou PID, apareceu bloqueado e bloqueador é o primeiro
                        second_reported = monitor_info['worker_pids_snapshot'].get(second_thread)
                        if second_reported is not None and monitor_info['second_pid'] == int(second_reported):
                            monitor_info['blocked_seen'] = True
                            break
                    time.sleep(0.05)

                # fallback: se viu bloqueio pelo first_pid mas PID do segundo ainda não mapeado por nome, aceita só se IDs batem
                if not monitor_info['blocked_seen'] and monitor_info['second_pid'] is not None:
                    second_reported = monitor_info['worker_pids_snapshot'].get(second_thread)
                    if second_reported is not None and int(second_reported) == int(monitor_info['second_pid']):
                        monitor_info['blocked_seen'] = True

                self.assertTrue(monitor_info['blocked_seen'], f'bloqueio real não observado (primeiro bloqueando segundo): {monitor_info}')
                self.assertIsNotNone(monitor_info['first_pid'], f'PID do primeiro worker não capturado: {monitor_info}')
                self.assertIsNotNone(monitor_info['second_pid'], f'PID do segundo worker bloqueado não identificado: {monitor_info}')
                second_reported = monitor_info['worker_pids_snapshot'].get(second_thread)
                self.assertIsNotNone(second_reported, f'PID reportado pelo segundo worker ausente: {monitor_info}')
                self.assertEqual(int(second_reported), int(monitor_info['second_pid']), f'PID bloqueado não corresponde ao PID reportado pelo segundo worker: {monitor_info}')
                self.assertNotEqual(int(monitor_info['first_pid']), int(monitor_info['second_pid']), f'PIDs devem ser diferentes (conexões independentes): {monitor_info}')
                blockers_do_segundo = next((blockers for blocked, blockers in monitor_info['blocking_rows'] if blocked == int(monitor_info['second_pid'])), [])
                self.assertIn(int(monitor_info['first_pid']), blockers_do_segundo, f'segundo worker não estava bloqueado pelo primeiro: {monitor_info}')
            finally:
                release_first.set()
                t1.join(timeout=20)
                t2.join(timeout=20)
        monitor_info['winner_save_info'] = dict(winner_save_info)
        monitor_info['winner_saved_version'] = winner_save_info.get('winner_saved_version')

        self.assertFalse(t1.is_alive(), f'worker1 não finalizou (possível deadlock/travamento): {monitor_info}')
        self.assertFalse(t2.is_alive(), f'worker2 não finalizou (possível deadlock/travamento): {monitor_info}')
        self.assertEqual(errors, [], f'Erros em threads: {errors!r} | monitor={monitor_info}')
        self.assertIn('worker1', results)
        self.assertIn('worker2', results)
        return results, monitor_info

    def _assert_conflict_response(self, response_data, *, expected_winner_version, expected_winner_name=None):
        ctx = response_data.get('context') or {}
        diagnostics = {
            'status': response_data.get('status'),
            'location': response_data.get('location'),
            'context': ctx,
            'conflict_marker_excerpt': response_data.get('conflict_marker', ''),
            'has_confirmacao_marker': response_data.get('has_confirmacao_marker'),
            'has_invite_text': response_data.get('has_invite_text'),
        }
        self.assertEqual(response_data.get('status'), 200, f'resposta de conflito deveria ser HTTP 200: {diagnostics}')
        self.assertFalse(str(response_data.get('location') or '').startswith('/contas/convidar/'), f'conflito não pode redirecionar para convite: {diagnostics}')
        self.assertFalse(response_data.get('has_invite_text'), f'conflito não deve renderizar fluxo de convite: {diagnostics}')
        # flag explícita de conflito de versão (não confundir com confirmação sem conflito)
        self.assertIs(ctx.get('conflito_versao_identificacao'), True, f'flag conflito_versao_identificacao ausente/falsa: {diagnostics}')
        self.assertIsNot(ctx.get('confirmar_substituicao_identificacao'), True, f'resposta de conflito de versão não deve exigir confirmação: {diagnostics}')
        # versão apresentada deve ser a versão atual preservada (vencedor)
        self.assertEqual(ctx.get('implantacao_versao'), expected_winner_version, f'versão exibida não é a versão vencedora preservada: {diagnostics}')
        # marcador HTML específico do conflito (template preservado)
        self.assertIn('Conflito de atualização.', response_data.get('conflict_marker', ''), f'marcador HTML específico de conflito ausente: {diagnostics}')
        self.assertIn('O registro atual foi preservado.', response_data.get('conflict_marker', ''), f'marcador de preservação do registro ausente: {diagnostics}')
        if expected_winner_name is not None:
            # nome do autor do registro preservado deve estar no contexto exibido
            self.assertEqual(ctx.get('autor_registro_anterior'), expected_winner_name, f'autor do registro preservado não corresponde ao vencedor: {diagnostics}')

    def _assert_redirect(self, response_data, expected_location):
        self.assertEqual(response_data['status'], 302)
        self.assertIn(expected_location, response_data['location'])

    def _emitir_evidencia(self, *, cenario, monitor, results, versao_inicial, winner_saved_version, versao_final, vencedor_payload, vencedor_user_id, loser_user_id):
        """Evidência sintética (sem credenciais/cookies/tokens/HTML integral)."""
        evidence = {
            'cenario': cenario,
            'worker_pids': monitor.get('worker_pids_snapshot'),
            'first_pid': monitor.get('first_pid'),
            'second_pid': monitor.get('second_pid'),
            'blocked_seen': monitor.get('blocked_seen'),
            'blocking_rows': monitor.get('blocking_rows'),
            'winner_thread': monitor.get('first_thread'),
            'loser_thread': monitor.get('second_thread'),
            'status_worker1': (results.get('worker1') or {}).get('status'),
            'status_worker2': (results.get('worker2') or {}).get('status'),
            'versao_inicial': versao_inicial,
            'versao_vencedora_capturada_no_save': winner_saved_version,
            'versao_final_persistida': versao_final,
            'vencedor_user_id': vencedor_user_id,
            'perdedor_user_id': loser_user_id,
            'vencedor_payload': vencedor_payload,
        }
        print(f'[P313-EVIDENCIA] {evidence}')
        return evidence

    def test_a_dois_admins_criam_primeiro_registro_simultaneamente(self):
        user1, m, igreja = self._criar_independente('a1@exemplo.com')
        user2 = self._criar_admin_extra(m, 'a2@exemplo.com', nome='Beto')
        c1 = self._client_autenticado(user1, m, igreja)
        c2 = self._client_autenticado(user2, m, igreja)
        p1 = self._post_payload(funcao='ajudando_implantacao', conduz='nao', versao_vista='', destino='convidar')
        p2 = self._post_payload(funcao='secretario', conduz='sim', versao_vista='', destino='convidar')
        results, monitor = self._executar_concorrente(c1=c1, c2=c2, payload1=p1, payload2=p2)

        winner_name = monitor['first_thread']
        loser_name = monitor['second_thread']
        winner = results[winner_name]
        loser = results[loser_name]
        winner_user = user1 if winner_name == 'worker1' else user2
        loser_user = user2 if winner_name == 'worker1' else user1
        winner_payload = p1 if winner_name == 'worker1' else p2
        loser_payload = p2 if winner_name == 'worker1' else p1

        # vencedor salvou e foi para convite; perdedor recebeu conflito e NÃO foi para convite
        self._assert_redirect(winner, '/contas/convidar/')

        winner_saved_version = monitor.get('winner_saved_version')
        self.assertIsNotNone(winner_saved_version, f'versão vencedora não capturada no save efetivo: {monitor.get("winner_save_info")}')

        m.refresh_from_db()
        winner_version = self._versao(m)
        self.assertIsNotNone(m.jornada_implantacao_atualizada_em)
        self.assertEqual(winner_saved_version, winner_version, 'versão capturada no save deve corresponder à versão persistida final')
        self.assertEqual(m.jornada_implantacao_funcao, winner_payload['funcao_declarada'])
        self.assertEqual(m.jornada_implantacao_conduz, winner_payload['conduz_implantacao'])
        self.assertEqual(m.jornada_implantacao_registrada_por_id, winner_user.id)
        self.assertNotEqual(m.jornada_implantacao_registrada_por_id, loser_user.id)
        self.assertNotEqual((m.jornada_implantacao_funcao, m.jornada_implantacao_conduz), (loser_payload['funcao_declarada'], loser_payload['conduz_implantacao']))

        self._assert_conflict_response(loser, expected_winner_version=winner_version, expected_winner_name=winner_user.get_full_name())
        self.assertEqual(loser['context'].get('implantacao_versao'), winner_saved_version, 'versão exibida no conflito deve corresponder à versão capturada no save vencedor')

        # após conflito, registro/versão permanecem os do vencedor
        m.refresh_from_db()
        self.assertEqual(self._versao(m), winner_version)
        self.assertEqual(m.jornada_implantacao_registrada_por_id, winner_user.id)
        self.assertEqual(m.jornada_implantacao_funcao, winner_payload['funcao_declarada'])
        self.assertEqual(m.jornada_implantacao_conduz, winner_payload['conduz_implantacao'])

        self._emitir_evidencia(
            cenario='A_primeiro_registro_simultaneo',
            monitor=monitor,
            results=results,
            versao_inicial='',
            winner_saved_version=winner_saved_version,
            versao_final=winner_version,
            vencedor_payload=winner_payload,
            vencedor_user_id=winner_user.id,
            loser_user_id=loser_user.id,
        )

    def test_b_dois_admins_atualizam_mesma_versao_simultaneamente_com_confirmacao(self):
        autor, m, igreja = self._criar_independente('autor@exemplo.com')
        admin1 = self._criar_admin_extra(m, 'b1@exemplo.com', nome='Beto')
        admin2 = self._criar_admin_extra(m, 'b2@exemplo.com', nome='Caio')
        c_autor = self._client_autenticado(autor, m, igreja)
        url = reverse('configuracao:jornada_estrutura_igreja')
        r0 = c_autor.post(url, self._post_payload(funcao='ajudando_implantacao', conduz='nao', versao_vista=''))
        self.assertEqual(r0.status_code, 302)
        versao_inicial = self._versao(m)

        c1 = self._client_autenticado(admin1, m, igreja)
        c2 = self._client_autenticado(admin2, m, igreja)
        p1 = self._post_payload(funcao='secretario', conduz='sim', versao_vista=versao_inicial, confirmar=True, destino='convidar')
        p2 = self._post_payload(funcao='tesoureiro', conduz='nao', versao_vista=versao_inicial, confirmar=True, destino='convidar')
        results, monitor = self._executar_concorrente(c1=c1, c2=c2, payload1=p1, payload2=p2)

        winner_name = monitor['first_thread']
        loser_name = monitor['second_thread']
        winner = results[winner_name]
        loser = results[loser_name]
        winner_user = admin1 if winner_name == 'worker1' else admin2
        winner_payload = p1 if winner_name == 'worker1' else p2
        loser_payload = p2 if winner_name == 'worker1' else p1

        self._assert_redirect(winner, '/contas/convidar/')

        winner_saved_version = monitor.get('winner_saved_version')
        self.assertIsNotNone(winner_saved_version, f'versão vencedora não capturada no save efetivo: {monitor.get("winner_save_info")}')

        m.refresh_from_db()
        winner_version = self._versao(m)
        self.assertEqual(winner_saved_version, winner_version, 'versão capturada no save deve corresponder à versão persistida final')
        self.assertNotEqual(winner_version, versao_inicial)
        # avanço temporal estrito (não apenas string diferente)
        dt_inicial = parse_datetime(versao_inicial)
        dt_vencedora = parse_datetime(winner_saved_version)
        dt_final = parse_datetime(winner_version)
        self.assertIsNotNone(dt_inicial)
        self.assertIsNotNone(dt_vencedora)
        self.assertIsNotNone(dt_final)
        self.assertGreater(dt_vencedora, dt_inicial, 'versão vencedora deve avançar estritamente em relação à versão inicial')
        self.assertEqual(dt_vencedora, dt_final, 'versão capturada no save e versão final devem ser o mesmo instante')
        self.assertEqual(m.jornada_implantacao_registrada_por_id, winner_user.id)
        self.assertEqual(m.jornada_implantacao_funcao, winner_payload['funcao_declarada'])
        self.assertEqual(m.jornada_implantacao_conduz, winner_payload['conduz_implantacao'])
        self.assertNotEqual((m.jornada_implantacao_funcao, m.jornada_implantacao_conduz), (loser_payload['funcao_declarada'], loser_payload['conduz_implantacao']))

        self._assert_conflict_response(loser, expected_winner_version=winner_version, expected_winner_name=winner_user.get_full_name())
        self.assertEqual(loser['context'].get('implantacao_versao'), winner_saved_version, 'versão exibida no conflito deve corresponder à versão capturada no save vencedor')

        # após conflito, versão vencedora permanece inalterada
        m.refresh_from_db()
        self.assertEqual(self._versao(m), winner_version)
        self.assertEqual(m.jornada_implantacao_registrada_por_id, winner_user.id)
        self.assertEqual(m.jornada_implantacao_funcao, winner_payload['funcao_declarada'])
        self.assertEqual(m.jornada_implantacao_conduz, winner_payload['conduz_implantacao'])

        self._emitir_evidencia(
            cenario='B_dois_admins_mesma_versao_confirmacao',
            monitor=monitor,
            results=results,
            versao_inicial=versao_inicial,
            winner_saved_version=winner_saved_version,
            versao_final=winner_version,
            vencedor_payload=winner_payload,
            vencedor_user_id=winner_user.id,
            loser_user_id=(admin2 if winner_name == 'worker1' else admin1).id,
        )

    def test_c_confirmacao_substituicao_desatualizada_apos_atualizacao_concorrente(self):
        autor, m, igreja = self._criar_independente('cautor@exemplo.com')
        admin_b = self._criar_admin_extra(m, 'cb@exemplo.com', nome='Beto')
        admin_a = self._criar_admin_extra(m, 'ca@exemplo.com', nome='Caio')
        url = reverse('configuracao:jornada_estrutura_igreja')
        c_autor = self._client_autenticado(autor, m, igreja)
        self.assertEqual(c_autor.post(url, self._post_payload(funcao='ajudando_implantacao', conduz='nao', versao_vista='')).status_code, 302)
        versao_x = self._versao(m)

        # Admin B abre tela e recebe pedido de confirmação (versão X)
        c_b = self._client_autenticado(admin_b, m, igreja)
        resp_confirm = c_b.post(url, self._post_payload(funcao='dirigente', conduz='sim', versao_vista=versao_x, confirmar=False))
        self.assertEqual(resp_confirm.status_code, 200)
        self.assertContains(resp_confirm, 'Confirmo que desejo substituir o registro anterior')
        self.assertIs(resp_confirm.context['confirmar_substituicao_identificacao'], True)
        self.assertIs(resp_confirm.context['conflito_versao_identificacao'], False)

        # Admin A salva antes (versão vira Y)
        c_a = self._client_autenticado(admin_a, m, igreja)
        payload_a = self._post_payload(funcao='secretario', conduz='sim', versao_vista=versao_x, confirmar=True, destino='convidar')
        resp_a = c_a.post(url, payload_a)
        self.assertEqual(resp_a.status_code, 302)
        self.assertIn('/contas/convidar/', resp_a.get('Location', ''))
        m.refresh_from_db()
        versao_y = self._versao(m)
        self.assertNotEqual(versao_y, versao_x)
        self.assertEqual(m.jornada_implantacao_registrada_por_id, admin_a.id)
        self.assertEqual(m.jornada_implantacao_funcao, payload_a['funcao_declarada'])
        self.assertEqual(m.jornada_implantacao_conduz, payload_a['conduz_implantacao'])

        # Admin B confirma substituição com versão desatualizada X
        payload_b = self._post_payload(funcao='dirigente', conduz='sim', versao_vista=versao_x, confirmar=True, destino='convidar')
        resp_b = c_b.post(url, payload_b)
        self.assertEqual(resp_b.status_code, 200)
        self.assertFalse(str(resp_b.get('Location') or '').startswith('/contas/convidar/'))
        self.assertIs(resp_b.context['conflito_versao_identificacao'], True)
        self.assertIsNot(resp_b.context['confirmar_substituicao_identificacao'], True)
        self.assertEqual(resp_b.context['implantacao_versao'], versao_y)
        self.assertContains(resp_b, 'Conflito de atualização.')
        self.assertContains(resp_b, 'O registro atual foi preservado.')

        m.refresh_from_db()
        # registro vencedor (A) preservado; B não alterou
        self.assertEqual(m.jornada_implantacao_funcao, payload_a['funcao_declarada'])
        self.assertEqual(m.jornada_implantacao_conduz, payload_a['conduz_implantacao'])
        self.assertEqual(m.jornada_implantacao_registrada_por_id, admin_a.id)
        self.assertEqual(self._versao(m), versao_y)
        # avanço temporal estrito (Y após X)
        dt_x = parse_datetime(versao_x)
        dt_y = parse_datetime(versao_y)
        self.assertIsNotNone(dt_x)
        self.assertIsNotNone(dt_y)
        self.assertGreater(dt_y, dt_x, 'versão Y deve avançar estritamente em relação à versão X')

        print("[P313-EVIDENCIA] " + str({
            'cenario': 'C_confirmacao_desatualizada_sequencial',
            'worker_pids': 'n/a-sequencial',
            'first_pid': 'n/a',
            'second_pid': 'n/a',
            'blocked_seen': 'n/a',
            'winner_thread': 'n/a',
            'status_worker1': resp_a.status_code,
            'status_worker2': resp_b.status_code,
            'versao_inicial': versao_x,
            'versao_vencedora_capturada_no_save': versao_y,
            'versao_final_persistida': self._versao(m),
            'vencedor_user_id': admin_a.id,
            'perdedor_user_id': admin_b.id,
            'vencedor_payload': payload_a,
        }))

    def test_d_duas_abas_mesmo_autor_atualizam_simultaneamente(self):
        autor, m, igreja = self._criar_independente('dautor@exemplo.com')
        c1 = self._client_autenticado(autor, m, igreja)
        c2 = self._client_autenticado(autor, m, igreja)
        url = reverse('configuracao:jornada_estrutura_igreja')
        self.assertEqual(c1.post(url, self._post_payload(funcao='ajudando_implantacao', conduz='nao', versao_vista='')).status_code, 302)
        versao_inicial = self._versao(m)

        p1 = self._post_payload(funcao='secretario', conduz='sim', versao_vista=versao_inicial, destino='convidar')
        p2 = self._post_payload(funcao='tesoureiro', conduz='nao', versao_vista=versao_inicial, destino='convidar')
        results, monitor = self._executar_concorrente(c1=c1, c2=c2, payload1=p1, payload2=p2)

        winner_name = monitor['first_thread']
        loser_name = monitor['second_thread']
        winner = results[winner_name]
        loser = results[loser_name]
        winner_payload = p1 if winner_name == 'worker1' else p2
        loser_payload = p2 if winner_name == 'worker1' else p1

        self._assert_redirect(winner, '/contas/convidar/')

        winner_saved_version = monitor.get('winner_saved_version')
        self.assertIsNotNone(winner_saved_version, f'versão vencedora não capturada no save efetivo: {monitor.get("winner_save_info")}')

        m.refresh_from_db()
        winner_version = self._versao(m)
        self.assertEqual(winner_saved_version, winner_version, 'versão capturada no save deve corresponder à versão persistida final')
        self.assertNotEqual(winner_version, versao_inicial)
        # avanço temporal estrito (não apenas string diferente)
        dt_inicial = parse_datetime(versao_inicial)
        dt_vencedora = parse_datetime(winner_saved_version)
        dt_final = parse_datetime(winner_version)
        self.assertIsNotNone(dt_inicial)
        self.assertIsNotNone(dt_vencedora)
        self.assertIsNotNone(dt_final)
        self.assertGreater(dt_vencedora, dt_inicial, 'versão vencedora deve avançar estritamente em relação à versão inicial')
        self.assertEqual(dt_vencedora, dt_final, 'versão capturada no save e versão final devem ser o mesmo instante')
        self.assertEqual(m.jornada_implantacao_registrada_por_id, autor.id)
        self.assertEqual(m.jornada_implantacao_funcao, winner_payload['funcao_declarada'])
        self.assertEqual(m.jornada_implantacao_conduz, winner_payload['conduz_implantacao'])
        self.assertNotEqual((m.jornada_implantacao_funcao, m.jornada_implantacao_conduz), (loser_payload['funcao_declarada'], loser_payload['conduz_implantacao']))

        self._assert_conflict_response(loser, expected_winner_version=winner_version, expected_winner_name=autor.get_full_name())
        self.assertEqual(loser['context'].get('implantacao_versao'), winner_saved_version, 'versão exibida no conflito deve corresponder à versão capturada no save vencedor')

        # após conflito, versão vencedora permanece inalterada
        m.refresh_from_db()
        self.assertEqual(self._versao(m), winner_version)
        self.assertEqual(m.jornada_implantacao_registrada_por_id, autor.id)
        self.assertEqual(m.jornada_implantacao_funcao, winner_payload['funcao_declarada'])
        self.assertEqual(m.jornada_implantacao_conduz, winner_payload['conduz_implantacao'])

        self._emitir_evidencia(
            cenario='D_duas_abas_mesmo_autor',
            monitor=monitor,
            results=results,
            versao_inicial=versao_inicial,
            winner_saved_version=winner_saved_version,
            versao_final=winner_version,
            vencedor_payload=winner_payload,
            vencedor_user_id=autor.id,
            loser_user_id=autor.id,
        )
