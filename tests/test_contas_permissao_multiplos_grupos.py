import pytest
from django.urls import reverse
from django.contrib.auth.models import User, Group
from contas.constants import TESOUREIRO, EQUIPE_EVENTOS
from contas.contexto_atuacao import resolver_contextos_atuacao
from configuracao.models import Igreja, Ministerio, PerfilUsuario

@pytest.mark.django_db
def test_usuario_multiplos_grupos(client):
    """
    Tesoureiro com outro grupo mantém acesso financeiro sob atuação explícita.
    """
    user = User.objects.create_user('multi@teste.com', password='123')
    group1, _ = Group.objects.get_or_create(name=TESOUREIRO)
    group2, _ = Group.objects.get_or_create(name=EQUIPE_EVENTOS)
    user.groups.add(group1, group2)
    owner = User.objects.create_user('multi-owner')
    ministerio = Ministerio.objects.create(
        nome_fantasia='Ministerio Multiplos Grupos', administrador_principal=owner, ativo=True,
    )
    igreja = Igreja.objects.create(nome_igreja='Igreja Multiplos Grupos', ministerio=ministerio)
    perfil = PerfilUsuario.objects.create(user=user, ministerio=ministerio)
    perfil.igrejas_permitidas.add(igreja)
    client.login(username='multi@teste.com', password='123')
    contextos = resolver_contextos_atuacao(user)
    assert {ctx.tipo for ctx in contextos} == {'tesoureiro', 'equipe-eventos'}
    tesoureiro, = [ctx for ctx in contextos if ctx.tipo == 'tesoureiro' and ctx.igreja_id == igreja.pk]
    response = client.post(reverse('contas:contexto_atuacao'), {'chave': tesoureiro.chave})
    assert response.status_code == 302
    assert client.session['contexto_atuacao'] == tesoureiro.chave
    assert client.session['_auth_user_id'] == str(user.pk)
    url = reverse('financeiro:lista_contas_bancarias')
    resp = client.get(url)
    assert resp.status_code == 200  # Deve acessar pois é Tesoureiro
