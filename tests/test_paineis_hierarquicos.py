from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group, User
from django.urls import reverse
from django.utils import timezone

from contas.constants import ADMIN_MINISTERIO, LIDERANCA_SECRETARIA, PASTOR_LOCAL, SECRETARIO_LOCAL
from contas.contexto_atuacao import resolver_contextos_atuacao
from contas.models import HierarquiaPermissoes
from configuracao.models import AssinaturaMinisterio, Igreja, Ministerio, PerfilUsuario, Plano


@pytest.fixture
def base_hierarquia_data(db):
    admin_principal = User.objects.create_user(username="admin_principal", password="senha123")
    ministerio = Ministerio.objects.create(
        nome_fantasia="Ministerio Teste",
        administrador_principal=admin_principal,
        ativo=True,
    )

    igreja_a = Igreja.objects.create(ministerio=ministerio, nome_igreja="Igreja A", tipo_igreja="congregacao")
    igreja_b = Igreja.objects.create(ministerio=ministerio, nome_igreja="Igreja B", tipo_igreja="congregacao")

    pastor_local = User.objects.create_user(username="pastor_local", password="senha123")
    alvo_mesma_igreja = User.objects.create_user(username="alvo_a", password="senha123")
    alvo_outra_igreja = User.objects.create_user(username="alvo_b", password="senha123")

    PerfilUsuario.objects.create(user=admin_principal, ministerio=ministerio)

    perfil_pastor = PerfilUsuario.objects.create(user=pastor_local, ministerio=ministerio)
    perfil_pastor.igrejas_permitidas.add(igreja_a)

    perfil_alvo_a = PerfilUsuario.objects.create(user=alvo_mesma_igreja, ministerio=ministerio)
    perfil_alvo_a.igrejas_permitidas.add(igreja_a)

    perfil_alvo_b = PerfilUsuario.objects.create(user=alvo_outra_igreja, ministerio=ministerio)
    perfil_alvo_b.igrejas_permitidas.add(igreja_b)

    grupo_pastor_local, _ = Group.objects.get_or_create(name=PASTOR_LOCAL)
    pastor_local.groups.add(grupo_pastor_local)
    admin_principal.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
    secretaria = User.objects.create_user(username='secretaria_ministerial_hierarquia', password='senha123')
    perfil_secretaria = PerfilUsuario.objects.create(user=secretaria, ministerio=ministerio)
    perfil_secretaria.igrejas_permitidas.add(igreja_a)
    secretaria.groups.add(Group.objects.get_or_create(name=LIDERANCA_SECRETARIA)[0])
    plano = Plano.objects.create(
        nome='ministerio', codigo_plano='fixture_paineis_hierarquia',
        preco_mensal=Decimal('10.00'), preco_anual=Decimal('0.00'),
        ativo=True, limite_membros=10,
        limite_igrejas=Igreja.objects.filter(ministerio=ministerio).count(),
        permite_modulo_secretaria=True, permite_modulo_agenda=False,
        permite_modulo_eventos=False, permite_modulo_financeiro=False,
        permite_modulo_escola_biblica=False, permite_modulo_comunicacao=False,
    )
    agora = timezone.now()
    AssinaturaMinisterio.objects.create(
        ministerio=ministerio, plano=plano, status='ativa', ciclo_pagamento='mensal',
        data_inicio=agora - timedelta(days=1), data_fim=agora + timedelta(days=29),
    )
    from tests.support.pastoral import pastor_explicito_para_teste
    pastor_explicito_para_teste(pastor_local)

    return {
        'admin': admin_principal,
        'secretaria_ministerial': secretaria,
        'ministerio': ministerio,
        "pastor_local": pastor_local,
        "alvo_mesma_igreja": alvo_mesma_igreja,
        "alvo_outra_igreja": alvo_outra_igreja,
        "igreja_a": igreja_a,
    }


def _autenticar_com_atuacao(client, usuario, tipo):
    client.force_login(usuario)
    contextos = [ctx for ctx in resolver_contextos_atuacao(usuario) if ctx.tipo == tipo]
    assert len(contextos) == 1
    response = client.post(reverse('contas:contexto_atuacao'), {'chave': contextos[0].chave})
    assert response.status_code == 302
    assert client.session['contexto_atuacao'] == contextos[0].chave
    assert int(client.session['_auth_user_id']) == usuario.pk


@pytest.mark.django_db
def test_pastor_local_nao_atribui_admin_na_propria_igreja(client, base_hierarquia_data):
    pastor_local = base_hierarquia_data["pastor_local"]
    alvo = base_hierarquia_data["alvo_mesma_igreja"]

    grupo_admin, _ = Group.objects.get_or_create(name=ADMIN_MINISTERIO)

    grupos_antes = set(alvo.groups.values_list('pk', flat=True))
    _autenticar_com_atuacao(client, pastor_local, 'pastor-local')
    response = client.post(
        reverse("contas:editar_permissoes_usuario", kwargs={"user_id": alvo.id}),
        {"grupos": [str(grupo_admin.id)]},
        follow=True,
    )

    assert response.status_code == 403
    alvo.refresh_from_db()
    assert not alvo.groups.filter(name=ADMIN_MINISTERIO).exists()
    assert set(alvo.groups.values_list('pk', flat=True)) == grupos_antes


@pytest.mark.django_db
def test_pastor_local_nao_altera_usuario_de_outra_igreja(client, base_hierarquia_data):
    pastor_local = base_hierarquia_data["pastor_local"]
    alvo_outra_igreja = base_hierarquia_data["alvo_outra_igreja"]
    grupo_admin, _ = Group.objects.get_or_create(name=ADMIN_MINISTERIO)

    grupos_antes = set(alvo_outra_igreja.groups.values_list('pk', flat=True))
    _autenticar_com_atuacao(client, pastor_local, 'pastor-local')
    response = client.post(
        reverse("contas:editar_permissoes_usuario", kwargs={"user_id": alvo_outra_igreja.id}),
        {"grupos": [str(grupo_admin.id)]},
        follow=False,
    )

    assert response.status_code == 302
    assert response.url == reverse('secretaria:dashboard')
    alvo_outra_igreja.refresh_from_db()
    assert not alvo_outra_igreja.groups.filter(name=ADMIN_MINISTERIO).exists()
    assert set(alvo_outra_igreja.groups.values_list('pk', flat=True)) == grupos_antes


@pytest.mark.django_db
def test_gestao_vinculos_recusa_atuacao_exclusivamente_pastoral(client, base_hierarquia_data):
    pastor_local = base_hierarquia_data["pastor_local"]
    alvo = base_hierarquia_data["alvo_mesma_igreja"]
    igreja = base_hierarquia_data["igreja_a"]

    _autenticar_com_atuacao(client, pastor_local, 'pastor-local')
    response = client.post(
        reverse("contas:gestao_vinculos_hierarquicos"),
        {
            "usuario_subordinado": str(alvo.id),
            "nivel_superior": PASTOR_LOCAL,
            "igreja": str(igreja.id),
            "ativo": "on",
        },
        follow=True,
    )

    assert response.status_code == 403
    assert not HierarquiaPermissoes.objects.filter(
        usuario_superior=pastor_local,
        usuario_subordinado=alvo,
        nivel_superior=PASTOR_LOCAL,
        ativo=True,
    ).exists()


@pytest.mark.django_db
@pytest.mark.parametrize('ator,tipo', [('admin', 'admin-ministerio'), ('secretaria_ministerial', 'secretaria-ministerial')])
def test_atuacao_ministerial_legitima_atribui_grupo_local(client, base_hierarquia_data, ator, tipo):
    usuario = base_hierarquia_data[ator]
    alvo = base_hierarquia_data['alvo_mesma_igreja']
    grupo = Group.objects.get_or_create(name=SECRETARIO_LOCAL)[0]
    _autenticar_com_atuacao(client, usuario, tipo)

    response = client.post(reverse('contas:editar_permissoes_usuario', args=[alvo.pk]), {'grupos': [grupo.pk]})

    assert response.status_code == 302
    alvo.refresh_from_db()
    assert set(alvo.groups.values_list('pk', flat=True)) == {grupo.pk}
    assert alvo.perfil.ministerio_id == base_hierarquia_data['ministerio'].pk


@pytest.mark.django_db
def test_secretaria_ministerial_nao_atribui_admin(client, base_hierarquia_data):
    alvo = base_hierarquia_data['alvo_mesma_igreja']
    grupo_admin = Group.objects.get(name=ADMIN_MINISTERIO)
    grupos_antes = set(alvo.groups.values_list('pk', flat=True))
    _autenticar_com_atuacao(client, base_hierarquia_data['secretaria_ministerial'], 'secretaria-ministerial')

    response = client.post(reverse('contas:editar_permissoes_usuario', args=[alvo.pk]), {'grupos': [grupo_admin.pk]})

    assert response.status_code == 200
    assert 'grupos' in response.context['form'].errors
    alvo.refresh_from_db()
    assert set(alvo.groups.values_list('pk', flat=True)) == grupos_antes


@pytest.mark.django_db
def test_admin_com_atuacao_cria_vinculo_hierarquico(client, base_hierarquia_data):
    cenario = base_hierarquia_data
    _autenticar_com_atuacao(client, cenario['admin'], 'admin-ministerio')

    response = client.post(reverse('contas:gestao_vinculos_hierarquicos'), {
        'usuario_subordinado': cenario['alvo_mesma_igreja'].pk,
        'nivel_superior': ADMIN_MINISTERIO, 'igreja': cenario['igreja_a'].pk, 'ativo': 'on',
    })

    assert response.status_code == 302
    vinculo = HierarquiaPermissoes.objects.get()
    assert vinculo.usuario_superior_id == cenario['admin'].pk
    assert vinculo.usuario_subordinado_id == cenario['alvo_mesma_igreja'].pk
    assert vinculo.igreja_id == cenario['igreja_a'].pk
    assert vinculo.nivel_superior == ADMIN_MINISTERIO
    assert vinculo.ativo is True


@pytest.mark.django_db
def test_admin_sem_atuacao_nao_altera_grupos_nem_cria_vinculo(client, base_hierarquia_data):
    cenario = base_hierarquia_data
    alvo = cenario['alvo_mesma_igreja']
    grupo = Group.objects.get_or_create(name=SECRETARIO_LOCAL)[0]
    client.force_login(cenario['admin'])
    assert 'contexto_atuacao' not in client.session

    editar = client.post(reverse('contas:editar_permissoes_usuario', args=[alvo.pk]), {'grupos': [grupo.pk]})
    vincular = client.post(reverse('contas:gestao_vinculos_hierarquicos'), {
        'usuario_subordinado': alvo.pk, 'nivel_superior': ADMIN_MINISTERIO,
        'igreja': cenario['igreja_a'].pk, 'ativo': 'on',
    })

    assert editar.status_code == vincular.status_code == 403
    alvo.refresh_from_db()
    assert not alvo.groups.exists()
    assert not HierarquiaPermissoes.objects.exists()


@pytest.mark.django_db
def test_atuacao_admin_nao_altera_usuario_de_outro_ministerio(client, base_hierarquia_data):
    dono = User.objects.create_user(username='dono_outro_ministerio_hierarquia')
    ministerio = Ministerio.objects.create(nome_fantasia='Outro Ministério Hierarquia', administrador_principal=dono, ativo=True)
    PerfilUsuario.objects.create(user=dono, ministerio=ministerio)
    grupo = Group.objects.get_or_create(name=SECRETARIO_LOCAL)[0]
    _autenticar_com_atuacao(client, base_hierarquia_data['admin'], 'admin-ministerio')

    response = client.post(reverse('contas:editar_permissoes_usuario', args=[dono.pk]), {'grupos': [grupo.pk]})

    assert response.status_code == 302
    assert response.url == reverse('secretaria:dashboard')
    dono.refresh_from_db()
    assert not dono.groups.exists()
    assert dono.perfil.ministerio_id == ministerio.pk
    assert not HierarquiaPermissoes.objects.exists()
