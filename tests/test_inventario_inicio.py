"""Testes da Fase 1 do redesign — ecrã inicial e navegação do Inventário."""
from decimal import Decimal

import pytest

from app import create_app, db
from app.auth.models import User
from app.inventario import services
from app.modulos.models import UserModulo


@pytest.fixture
def app():
    app = create_app('testing')
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()


@pytest.fixture
def client(app):
    return app.test_client()


def _criar_utilizador(app, nome, inventario=True):
    with app.app_context():
        utilizador = User(
            username=nome,
            email=f'{nome}@example.test',
            password_hash='hash-de-teste',
        )
        db.session.add(utilizador)
        db.session.flush()
        db.session.add(UserModulo(
            user_id=utilizador.id, modulo_slug='inventario', ativo=inventario,
        ))
        db.session.commit()
        return utilizador.id


def _autenticar(client, user_id):
    with client.session_transaction() as sessao:
        sessao['_user_id'] = str(user_id)
        sessao['_fresh'] = True


def test_inicio_anonimo_redirecciona_para_login(client):
    resposta = client.get('/inventario/')

    assert resposta.status_code == 302
    assert '/auth/login' in resposta.headers['Location']


def test_inicio_sem_modulo_activo_recebe_403(app, client):
    user_id = _criar_utilizador(app, 'inicio_sem_modulo', inventario=False)
    _autenticar(client, user_id)

    resposta = client.get('/inventario/')

    assert resposta.status_code == 403


def test_inicio_apresenta_as_quatro_tarefas_e_a_nova_navegacao(app, client):
    user_id = _criar_utilizador(app, 'inicio_tarefas')
    _autenticar(client, user_id)

    resposta = client.get('/inventario/')

    assert resposta.status_code == 200
    for texto in (b'Receber produtos', b'Entregar produtos',
                  b'Consultar stock', b'Ver hist'):
        assert texto in resposta.data
    # Navegação: Início (actual), Produtos e Categorias — sem ligações mortas.
    assert b'href="/inventario/"' in resposta.data
    assert b'href="/inventario/produtos"' in resposta.data
    assert b'href="/inventario/categorias"' in resposta.data
    assert b'aria-current="page"' in resposta.data
    assert b'Configura' in resposta.data


def test_inicio_vazio_convida_a_criar_primeiro_produto(app, client):
    user_id = _criar_utilizador(app, 'inicio_vazio')
    _autenticar(client, user_id)

    resposta = client.get('/inventario/')

    assert resposta.status_code == 200
    assert b'Ainda n' in resposta.data
    assert b'/inventario/produtos/novo' in resposta.data


def test_inicio_avisa_artigos_em_falta_e_baixos(app, client):
    user_id = _criar_utilizador(app, 'inicio_avisos')
    produto = services.criar_produto(user_id, nome='Caneca')
    sem_stock = services.criar_variante(user_id, produto.id, tamanho='M')
    baixo = services.criar_variante(
        user_id, produto.id, tamanho='L', stock_minimo=Decimal('5'),
    )
    services.registar_entrada(user_id, baixo.id, Decimal('2'), motivo='compra')
    assert sem_stock.id != baixo.id
    _autenticar(client, user_id)

    resposta = client.get('/inventario/')

    assert resposta.status_code == 200
    assert b'em falta' in resposta.data.lower()
    assert b'quase a acabar' in resposta.data.lower()


def test_navegacao_mantem_produtos_e_categorias_activos(app, client):
    user_id = _criar_utilizador(app, 'inicio_nav')
    _autenticar(client, user_id)

    produtos = client.get('/inventario/produtos')
    categorias = client.get('/inventario/categorias')

    assert produtos.status_code == 200
    assert categorias.status_code == 200
    for resposta in (produtos, categorias):
        assert b'href="/inventario/"' in resposta.data
        assert b'href="/inventario/produtos"' in resposta.data
        assert b'href="/inventario/categorias"' in resposta.data
        assert b'aria-current="page"' in resposta.data
