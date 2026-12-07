import datetime
import logging
import zipfile
from xml.etree.ElementTree import ParseError

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from contas.contexto_atuacao_sessao import obter_contexto_atuacao_ativo
from contas.page_permissions import user_can_access_page
from core.utils import get_igrejas_selecionaveis
from configuracao.services_assinatura import bloquear_ministerio_capacidade, salvar_pessoa_com_capacidade

from .forms_importacao import ImportacaoPessoasForm
from .forms import validar_cpf
from .models import Igreja, Pessoa, StatusPessoa, TipoPessoa


logger = logging.getLogger(__name__)


def _igrejas_no_escopo_importacao(request):
    user = request.user

    if user.is_superuser:
        igreja_ativa = getattr(request, 'igreja_ativa', None)
        if igreja_ativa is None:
            return Igreja.objects.none()
        return Igreja.objects.filter(pk=igreja_ativa.pk)

    contexto = obter_contexto_atuacao_ativo(request)
    if contexto is None or contexto.ministerio_id is None:
        return Igreja.objects.none()

    igrejas = getattr(request, 'igrejas_permitidas', None)
    if igrejas is None:
        igrejas = get_igrejas_selecionaveis(user)
    igrejas = igrejas.filter(ministerio_id=contexto.ministerio_id)

    if contexto.tipo in {'pastor-local', 'secretario-local'}:
        if (
            contexto.escopo_tipo != 'igreja'
            or contexto.igreja_id != contexto.escopo_id
            or getattr(getattr(request, 'igreja_ativa', None), 'pk', None) != contexto.igreja_id
        ):
            return Igreja.objects.none()
        return igrejas.filter(pk=contexto.igreja_id)

    if contexto.tipo == 'admin-ministerio' and contexto.escopo_tipo == 'ministerio':
        return igrejas

    return Igreja.objects.none()


def _resolver_igreja_importacao(nome, igrejas):
    if not nome:
        return None, 'Igreja obrigatória ou não encontrada'

    candidatas = igrejas.filter(nome_igreja__iexact=str(nome).strip())
    quantidade = candidatas.count()
    if quantidade == 0:
        return None, 'Igreja não encontrada no escopo autorizado'
    if quantidade > 1:
        return None, 'Nome de igreja ambíguo no escopo autorizado'
    return candidatas.first(), None


@permission_required('secretaria.add_pessoa', raise_exception=True)
def importar_pessoas(request):
    if not request.user.is_superuser and not user_can_access_page(
        request.user, 'secretaria_pessoas', request=request,
    ):
        raise PermissionDenied

    igrejas_autorizadas = _igrejas_no_escopo_importacao(request)
    if not igrejas_autorizadas.exists():
        if request.method == 'GET' and not request.user.is_superuser:
            return redirect('contas:contexto_atuacao')
        raise PermissionDenied

    if request.method == 'POST':
        form = ImportacaoPessoasForm(request.POST, request.FILES)
        if form.is_valid():
            arquivo = form.cleaned_data['arquivo']
            try:
                wb = load_workbook(arquivo, read_only=True, data_only=True)
            except (
                InvalidFileException, zipfile.BadZipFile, OSError, ValueError,
                KeyError, ParseError,
            ):
                form.add_error('arquivo', 'Não foi possível ler o arquivo Excel enviado.')
                return render(request, 'secretaria/importar_pessoas.html', {'form': form})

            try:
                ws = wb.active
                linhas_planilha = list(ws.iter_rows(min_row=2, values_only=True))
            finally:
                wb.close()

            erros = []
            pessoas_criadas = 0
            for idx, row in enumerate(linhas_planilha, start=2):
                if len(row) < 16:
                    erros.append({
                        'linha': idx,
                        'erros': ['A linha deve conter as 16 colunas do modelo'],
                    })
                    continue

                (
                    cpf, nome, nome_pai, nome_mae, nascimento, genero, igreja_nome,
                    status_nome, tipo_nome, rua, numero, bairro, cidade, estado,
                    telefone, email,
                ) = row[:16]
                linha_erros = []

                if not nome:
                    linha_erros.append('Nome obrigatório')

                nascimento_dt = None
                if not nascimento:
                    linha_erros.append('Data de nascimento obrigatória')
                else:
                    try:
                        if isinstance(nascimento, str):
                            nascimento_dt = datetime.datetime.strptime(
                                nascimento.strip(), '%d/%m/%Y',
                            ).date()
                        elif isinstance(nascimento, datetime.date):
                            nascimento_dt = nascimento
                        else:
                            raise ValueError
                    except (TypeError, ValueError):
                        linha_erros.append(
                            'Data de nascimento deve estar no formato dd/mm/aaaa',
                        )

                if genero not in ('M', 'F'):
                    linha_erros.append('Gênero deve ser M ou F')

                cpf_validado = None
                if not cpf:
                    linha_erros.append('CPF obrigatório')
                else:
                    try:
                        cpf_validado = validar_cpf(str(cpf))
                    except ValidationError as erro:
                        linha_erros.append(f'CPF inválido: {erro}')

                igreja, erro_igreja = _resolver_igreja_importacao(
                    igreja_nome, igrejas_autorizadas,
                )
                if erro_igreja:
                    linha_erros.append(erro_igreja)

                status = StatusPessoa.objects.filter(
                    nome__iexact=status_nome,
                ).first() if status_nome else None
                tipo = TipoPessoa.objects.filter(
                    nome__iexact=tipo_nome,
                ).first() if tipo_nome else None
                if not tipo:
                    linha_erros.append('Tipo obrigatório ou não encontrado')
                if not status:
                    linha_erros.append('Status obrigatório ou não encontrado')

                if linha_erros:
                    erros.append({'linha': idx, 'erros': linha_erros})
                    continue

                cpf_bruto = str(cpf).strip()
                cpf_mascarado = (
                    f'{cpf_validado[:3]}.{cpf_validado[3:6]}.'
                    f'{cpf_validado[6:9]}-{cpf_validado[9:]}'
                )
                try:
                    with transaction.atomic():
                        bloquear_ministerio_capacidade(pk=igreja.ministerio_id)
                        pessoa_obj = Pessoa.objects.filter(
                            cpf__in=[cpf_validado, cpf_mascarado, cpf_bruto],
                        ).first()

                        if pessoa_obj and pessoa_obj.igreja_id != igreja.pk:
                            raise ValidationError(
                                'Pessoa com este CPF já existe em outra igreja; '
                                'use o fluxo de Transferências.'
                            )

                        if pessoa_obj is None:
                            pessoa_obj = Pessoa(cpf=cpf_mascarado)

                        pessoa_obj.nome = nome
                        pessoa_obj.nome_pai = nome_pai
                        pessoa_obj.nome_mae = nome_mae
                        pessoa_obj.nascimento = nascimento_dt
                        pessoa_obj.genero = genero
                        pessoa_obj.igreja = igreja
                        pessoa_obj.status_pessoa = status
                        pessoa_obj.tipo_pessoa = tipo
                        pessoa_obj.rua = rua
                        pessoa_obj.numero_casa = numero
                        pessoa_obj.bairro_distrito = bairro
                        pessoa_obj.cidade = cidade
                        pessoa_obj.estado = estado
                        pessoa_obj.telefone = telefone
                        pessoa_obj.email = email
                        salvar_pessoa_com_capacidade(pessoa_obj)
                    pessoas_criadas += 1
                except (ValidationError, IntegrityError) as erro:
                    erros.append({
                        'linha': idx,
                        'erros': [f'Erro ao salvar pessoa: {erro}'],
                    })
                    logger.warning(
                        'Falha ao importar Pessoa na linha %s pelo usuário %s: %s',
                        idx, request.user.pk, erro,
                    )

            usuario = request.user.username
            if erros:
                messages.warning(
                    request,
                    f'{pessoas_criadas} pessoas importadas, {len(erros)} linhas com erro.',
                )
                logger.info(
                    'Importação de Pessoas por %s: %s importadas, %s linhas com erro.',
                    usuario, pessoas_criadas, len(erros),
                )
                return render(
                    request, 'secretaria/importar_pessoas.html',
                    {'form': form, 'erros': erros},
                )

            messages.success(
                request,
                f'Importação concluída! {pessoas_criadas} pessoas cadastradas.',
            )
            logger.info(
                'Importação de Pessoas por %s: %s importadas, sem erros.',
                usuario, pessoas_criadas,
            )
            return redirect('secretaria:lista_membros')
    else:
        form = ImportacaoPessoasForm()

    return render(request, 'secretaria/importar_pessoas.html', {'form': form})
