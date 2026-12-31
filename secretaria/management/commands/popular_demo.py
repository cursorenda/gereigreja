from django.core.management.base import BaseCommand
from configuracao.models import Ministerio, Igreja
from secretaria.models import Pessoa, TipoPessoa, StatusPessoa
from financeiro.models import Despesas, Receitas
from django.utils import timezone
from django.db import transaction
from django.db.models import Q
from django.core.management.base import CommandError
from demo.services import (
    preparar_identidade_demonstracao, obter_ou_criar_identidade_demonstracao,
    obter_ou_criar_proprietario_demonstracao, preparar_propriedade_demonstracao,
)

NOMES_MEMBROS = (
    'Ana Carolina Ribeiro', 'Marcos Vinícius Almeida', 'Juliana Martins',
    'Paulo Henrique Costa', 'Beatriz Oliveira', 'Lucas Fernandes',
    'Helena Souza', 'Rafael Pereira', 'Cláudia Mendes', 'Daniel Rocha',
)
RECEBIMENTOS = ('Contribuições da comunidade', 'Oferta de gratidão', 'Apoio à obra missionária')
DESPESAS_COMUNIDADE = ('Material de limpeza', 'Manutenção do salão', 'Material para atividades infantis')
NOMES_REGIONAIS = ('Comunidade Betel', 'Comunidade Manancial', 'Comunidade Caminho da Paz')
NOMES_CONGREGACOES = (
    ('Congregação Jardim das Oliveiras', 'Congregação Nova Aliança', 'Congregação Vila Esperança'),
    ('Congregação Boa Semente', 'Congregação Jardim da Paz', 'Congregação Vida Nova'),
    ('Congregação Moriá', 'Congregação Monte das Oliveiras', 'Congregação Novo Amanhecer'),
)


def _fixture_rotulada(model, *, escopo, campo, antigo, novo, defaults):
    """Renomeia somente a fixture identificada, sem trocar PK/FK nem escolher first()."""
    candidatas = model.objects.filter(**escopo).filter(Q(**{campo: antigo}) | Q(**{campo: novo}))
    try:
        registro = candidatas.get()
    except model.DoesNotExist:
        return model.objects.create(**escopo, **{campo: novo}, **defaults)
    except model.MultipleObjectsReturned as exc:
        raise CommandError(f'Fixture ambígua em {model._meta.label}; nenhuma consolidação automática.') from exc
    if getattr(registro, campo) == antigo:
        # Atualização apenas descritiva: não reexecutar efeitos financeiros de save().
        model.objects.filter(pk=registro.pk).update(**{campo: novo})
        setattr(registro, campo, novo)
    return registro


class Command(BaseCommand):
    help = 'Popula o banco com dados de demonstração (modo demo)'

    def add_arguments(self, parser):
        parser.add_argument('--ministerio-id', type=int)

    @transaction.atomic
    def handle(self, *args, **options):
        identidade = obter_ou_criar_identidade_demonstracao()
        proprietario = obter_ou_criar_proprietario_demonstracao()

        ministerio, _ = Ministerio.objects.get_or_create(
            nome_fantasia="DEMONSTRAÇÃO",
            defaults={
                "cnpj": "00.000.000/0001-00",
                "cidade": "Cidade Demo",
                "estado": "SP",
                "administrador_principal": proprietario,
                "is_demo": True,
            }
        )
        if options.get('ministerio_id') is not None and ministerio.pk != options['ministerio_id']:
            raise CommandError('O tenant solicitado não corresponde à vitrine Demo; operação revertida.')
        # Garante que o ministério demo está ativo e marcado como demo (idempotente)
        if not ministerio.ativo or not ministerio.is_demo:
            ministerio.ativo = True
            ministerio.is_demo = True
            ministerio.save(update_fields=['ativo', 'is_demo'])
        preparar_propriedade_demonstracao(ministerio=ministerio)
        # Cria assinatura gratuita para o ministério demo (necessário para acesso)
        from configuracao.models import AssinaturaMinisterio
        assinatura_demo, _ = AssinaturaMinisterio.objects.get_or_create(
            ministerio=ministerio,
            defaults={
                "data_inicio": timezone.now(),
                "data_fim": timezone.now() + timezone.timedelta(days=3650),  # 10 anos
                "status": "gratuita",
            }
        )
        if assinatura_demo.status != "gratuita":
            assinatura_demo.status = "gratuita"
            assinatura_demo.data_fim = timezone.now() + timezone.timedelta(days=3650)
            assinatura_demo.save()

        # 1 Sede (reusa sede canônica/auto-criada quando existir exatamente uma; evita ambiguidade)
        sedes_existentes = list(Igreja.objects.filter(ministerio=ministerio, tipo_igreja='sede').order_by('id'))
        if len(sedes_existentes) == 1:
            sede_obj = sedes_existentes[0]
            if sede_obj.nome_igreja != 'Igreja Esperança':
                Igreja.objects.filter(pk=sede_obj.pk).update(nome_igreja='Igreja Esperança')
                sede_obj.nome_igreja = 'Igreja Esperança'
        elif len(sedes_existentes) == 0:
            sede_obj = _fixture_rotulada(
                Igreja, escopo={'ministerio': ministerio, 'tipo_igreja': 'sede'}, campo='nome_igreja',
                antigo='Igreja Sede DEMO', novo='Igreja Esperança',
                defaults={'cidade': 'Cidade Demo', 'estado': 'SP'},
            )
        else:
            # Ambíguo (múltiplas sedes pré-existentes): falha fechada, sem regularização automática.
            raise CommandError(
                'Estrutura ministerial ambígua: existem múltiplas igrejas com tipo "sede" no '
                'ministério demo. Regularize manualmente antes de popular a demo.'
            )
        nomes_originais = {sede_obj.pk: 'Igreja Sede DEMO'}

        regionais = []
        for r in range(1, 4):
            regional_obj = _fixture_rotulada(
                Igreja, escopo={'ministerio': ministerio, 'tipo_igreja': 'regional', 'igreja_superior': sede_obj},
                campo='nome_igreja', antigo=f'Regional {r} DEMO', novo=NOMES_REGIONAIS[r-1],
                defaults={'cidade': f'Cidade Regional {r}', 'estado': 'SP'},
            )
            nomes_originais[regional_obj.pk] = f'Regional {r} DEMO'
            regionais.append(regional_obj)

        congregacoes = []
        for idx, regional in enumerate(regionais, start=1):
            for c in range(1, 4):
                congregacao_obj = _fixture_rotulada(
                    Igreja, escopo={'ministerio': ministerio, 'tipo_igreja': 'congregacao', 'igreja_superior': regional},
                    campo='nome_igreja', antigo=f'Congregação {idx}-{c} DEMO', novo=NOMES_CONGREGACOES[idx-1][c-1],
                    defaults={'cidade': f'Cidade Congregação {idx}-{c}', 'estado': 'SP'},
                )
                nomes_originais[congregacao_obj.pk] = f'Congregação {idx}-{c} DEMO'
                congregacoes.append(congregacao_obj)

        # Garante que todas as listas contenham apenas objetos Igreja (não tuplas)
        regionais = [r if not isinstance(r, tuple) else r[0] for r in regionais]
        congregacoes = [c if not isinstance(c, tuple) else c[0] for c in congregacoes]
        todas_igrejas = [sede_obj] + regionais + congregacoes
        # Garante tipos padr?o de pessoa (ponto ?nico compartilhado) e status obrigat?rios
        from secretaria.services_tipos_pessoa import garantir_tipos_pessoa_padrao
        resultado_tipos = garantir_tipos_pessoa_padrao()
        if resultado_tipos.conflicts:
            raise CommandError(
                "Conflito ao garantir tipos padr?o de pessoa: " + "; ".join(resultado_tipos.conflicts)
            )
        tipo_membro = TipoPessoa.objects.get(nome="Membro")
        status_ativo, _ = StatusPessoa.objects.get_or_create(nome="Ativo", defaults={"descricao": "Status ativo demo"})

        # Cria membros em cada igreja
        for igreja in todas_igrejas:
            for i in range(1, 11):
                cpf_legado = f"{igreja.pk:03d}.{i:03d}.000-00"
                # CPF é opcional. IDs de Igreja não têm largura limitada a três
                # dígitos: não gravar um documento sintético maior que a coluna.
                # A chave da fixture é Igreja/email; preservar CPFs já existentes.
                pessoa, _ = Pessoa.objects.get_or_create(
                    igreja=igreja,
                    email=f"{igreja.pk}_{i}@demo.com",
                    defaults={'cpf': cpf_legado if len(cpf_legado) <= 14 else None,
                              'nome': NOMES_MEMBROS[i-1], 'status_pessoa': status_ativo, 'tipo_pessoa': tipo_membro},
                )
                Pessoa.objects.filter(pk=pessoa.pk, nome=f'Membro {nomes_originais[igreja.pk]} {i}').update(nome=NOMES_MEMBROS[i-1])


        # Identidades históricas existentes são preservadas; nenhuma é provisionada.

        from financeiro.models import ContaBancaria, CategoriaDespesa

        # Cria categorias de despesa demo para o ministério
        categoria_despesa_demo = _fixture_rotulada(
            CategoriaDespesa, escopo={'ministerio': ministerio}, campo='nome',
            antigo='Operacional DEMO', novo='Despesas Operacionais', defaults={'padrao_global': True},
        )

        # Cria contas bancárias demo para cada igreja
        contas_por_igreja = {}
        for igreja in todas_igrejas:
            conta = _fixture_rotulada(
                ContaBancaria, escopo={'igreja': igreja}, campo='nome_identificacao',
                antigo='Caixa DEMO', novo='Caixa de Contribuições',
                defaults={
                    "tipo": "caixa_fisico",
                    "saldo_inicial": 1000,
                    "is_principal": True,
                }
            )
            contas_por_igreja[igreja.pk] = conta

        # Cria receitas e despesas associadas a contas/categorias demo
        for igreja in todas_igrejas:
            conta = contas_por_igreja.get(igreja.pk)
            for i in range(1, 4):
                _fixture_rotulada(
                    Receitas,
                    escopo={'igreja': igreja, 'valor': 100 * i, 'conta_bancaria': conta,
                            'categoria': [c[0] for c in Receitas.CATEGORIA_CHOICES][i % len(Receitas.CATEGORIA_CHOICES)]},
                    campo='observacao', antigo=f'Receita Demo {i} - {nomes_originais[igreja.pk]}', novo=RECEBIMENTOS[i-1],
                    defaults={'data': timezone.localdate()},
                )
                despesa = _fixture_rotulada(
                    Despesas,
                    escopo={'igreja': igreja, 'valor': 50 * i, 'conta_bancaria': conta, 'categoria': categoria_despesa_demo},
                    campo='observacao', antigo=f'Despesa Demo {i} - {nomes_originais[igreja.pk]}', novo=DESPESAS_COMUNIDADE[i-1],
                    defaults={'data': timezone.localdate(), 'descricao': DESPESAS_COMUNIDADE[i-1]},
                )
                Despesas.objects.filter(pk=despesa.pk, descricao='').update(descricao=DESPESAS_COMUNIDADE[i-1])

        # --- DADOS DEMO DE EVENTOS ---
        from eventos.models import Evento, ParticipacaoEvento

        tipo_culto = "culto"
        tipo_reuniao = "reuniao"
        tipo_festa = "festa"
        sede = sede_obj
        data_base = timezone.now()
        eventos_demo = [
            {
                "titulo": "Culto de Celebração",
                "tipo": tipo_culto,
                "dias": 1,
                "descricao": "Culto especial de demonstração.",
            },
            {
                "titulo": "Reunião de Líderes",
                "tipo": tipo_reuniao,
                "dias": 1,
                "descricao": "Reunião de líderes para planejamento demo.",
            },
            {
                "titulo": "Festa da Família",
                "tipo": tipo_festa,
                "dias": 2,
                "descricao": "Festa de integração das famílias demo.",
            },
        ]
        eventos_criados = []
        for idx, evento_info in enumerate(eventos_demo):
            evento = _fixture_rotulada(
                Evento, escopo={'igreja': sede}, campo='titulo',
                antigo=evento_info['titulo'] + ' DEMO', novo=evento_info['titulo'],
                defaults={
                    'tipo': evento_info['tipo'], 'quantidade_dias': evento_info['dias'],
                    'descricao': evento_info['descricao'],
                    'data_inicio': data_base + timezone.timedelta(days=idx),
                    'data_fim': (data_base + timezone.timedelta(days=idx+evento_info['dias'])) if evento_info['dias'] > 1 else None,
                    'responsavel': identidade,
                },
            )
            eventos_criados.append(evento)
            # Participações demo: 10 membros aleatórios
            membros_demo = list(Pessoa.objects.filter(igreja=sede, usuario__isnull=True).order_by('pk')[:10])
            for membro in membros_demo:
                ParticipacaoEvento.objects.get_or_create(
                    evento=evento,
                    membro=membro,
                    defaults={'papel': 'PARTICIPANTE', 'status': 'CONFIRMADO', 'tipo_inclusao': 'AUTOMATICA'},
                )

        # --- DADOS DEMO DE NOTIFICAÇÕES ---

        from notificacoes.models import Notificacao, NotificacaoEnviada
        identidade = preparar_identidade_demonstracao(ministerio=ministerio, igreja=sede_obj)
        usuarios_demo = (identidade,)
        ministerio_demo = ministerio
        tipos_notificacao = ["info", "aviso", "financeiro", "membro", "alerta", "sucesso"]
        for user in usuarios_demo:
            for i in range(2):
                _fixture_rotulada(
                    Notificacao, escopo={'user': user, 'ministerio': ministerio_demo}, campo='message',
                    antigo=f'Mensagem demo {i+1} para {user.username}',
                    novo=('Bem-vindo à comunidade! Acompanhe as novidades por aqui.',
                          'Confira a agenda de encontros e atividades desta semana.')[i],
                    defaults={'notification_type': tipos_notificacao[i], 'is_read': (i % 2 == 0)},
                )

        # Notificações enviadas demo
        for i in range(3):
            enviada = _fixture_rotulada(
                NotificacaoEnviada,
                escopo={'usuario': identidade, 'tipo': ['evento', 'aniversario', 'outro'][i],
                        'destinatario': f'destinatario{i+1}@demo.com'}, campo='titulo',
                antigo=f'Notificação Enviada Demo {i+1}',
                novo=('Convite para o Culto de Celebração', 'Felicitações aos aniversariantes', 'Informações da comunidade')[i],
                defaults={'mensagem': 'Acompanhe os encontros e novidades da nossa comunidade.'},
            )
            NotificacaoEnviada.objects.filter(
                pk=enviada.pk, mensagem=f'Esta é uma mensagem de notificação enviada demo {i+1}.',
            ).update(mensagem='Acompanhe os encontros e novidades da nossa comunidade.')

        self.stdout.write(self.style.SUCCESS('Estrutura demo criada: 1 sede, 3 regionais, 9 congregações, membros, lançamentos, eventos e notificações!'))
