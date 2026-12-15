"""Rotas de arquivar, reactivar e eliminar produtos."""
from decimal import Decimal

import pytest

from app import create_app, db
from app.auth.models import User
from app.inventario import services
from app.inventario.models import InventarioProduto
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


def _utilizador(app, nome, modulo=True):
    with app.app_context():
        utilizador = User(
            username=nome, email=f'{nome}@example.test', password_hash='x',
        )
        db.session.add(utilizador)
        db.session.flush()
        db.session.add(UserModulo(
            user_id=utilizador.id, modulo_slug='inventario', ativo=modulo,
        ))
        db.session.commit()
        return utilizador.id


def _autenticar(client, user_id):
    with client.session_transaction() as sessao:
        sessao['_user_id'] = str(user_id)
        sessao['_fresh'] = True


def _produto(uid, nome='Produto', stock=None):
    produto = services.criar_produto(uid, nome=nome)
    if stock is not None:
        variante = services.criar_variante(uid, produto.id, sku=None)
        services.registar_entrada(uid, variante.id, Decimal(stock), motivo='compra')
    return produto


def test_detalhe_produto_sem_movimentos_mostra_arquivar_e_eliminar(app, client):
    uid = _utilizador(app, 'detalhe_acoes')
    produto = _produto(uid)
    _autenticar(client, uid)

    html = client.get(f'/inventario/produtos/{produto.id}').get_data(as_text=True)

    assert f'/inventario/produtos/{produto.id}/arquivar' in html
    assert f'/inventario/produtos/{produto.id}/eliminar' in html
    assert 'Eliminar produto' in html


def test_detalhe_produto_com_movimentos_so_mostra_arquivar(app, client):
    uid = _utilizador(app, 'detalhe_com_historico')
    produto = _produto(uid, stock='4')
    _autenticar(client, uid)

    html = client.get(f'/inventario/produtos/{produto.id}').get_data(as_text=True)

    assert f'/inventario/produtos/{produto.id}/arquivar' in html
    assert f'/inventario/produtos/{produto.id}/eliminar' not in html
    assert 'movimentos registados' in html


def test_detalhe_produto_arquivado_mostra_reactivar(app, client):
    uid = _utilizador(app, 'detalhe_reactivar')
    produto = _produto(uid)
    services.arquivar_produto(uid, produto.id)
    _autenticar(client, uid)

    html = client.get(f'/inventario/produtos/{produto.id}').get_data(as_text=True)

    assert f'/inventario/produtos/{produto.id}/reactivar' in html
    assert f'/inventario/produtos/{produto.id}/arquivar' not in html
    assert '>Reactivar</a>' in html


def test_confirmacao_arquivar_mostra_stock_restante(app, client):
    uid = _utilizador(app, 'confirmar_stock')
    produto = _produto(uid, stock='7.5')
    _autenticar(client, uid)

    resposta = client.get(f'/inventario/produtos/{produto.id}/arquivar')

    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert '7,5' in html
    assert 'stock' in html.lower()
    assert 'name="csrf_token"' in html


def test_post_arquivar_e_reactivar_produto(app, client):
    uid = _utilizador(app, 'arquivar_reactivar')
    produto = _produto(uid)
    _autenticar(client, uid)

    resposta = client.post(f'/inventario/produtos/{produto.id}/arquivar')
    assert resposta.status_code == 302
    with app.app_context():
        guardado = db.session.get(InventarioProduto, produto.id)
        assert guardado.arquivado is True and guardado.ativo is False

    resposta = client.post(
        f'/inventario/produtos/{produto.id}/reactivar', follow_redirects=True,
    )
    assert resposta.status_code == 200
    assert 'Produto reactivado.' in resposta.get_data(as_text=True)
    with app.app_context():
        guardado = db.session.get(InventarioProduto, produto.id)
        assert guardado.arquivado is False and guardado.ativo is True


def test_eliminar_produto_sem_movimentos_e_permanente(app, client):
    uid = _utilizador(app, 'eliminar_sem_mov')
    produto = _produto(uid)
    _autenticar(client, uid)

    confirmacao = client.get(f'/inventario/produtos/{produto.id}/eliminar')
    assert 'permanente' in confirmacao.get_data(as_text=True)

    resposta = client.post(
        f'/inventario/produtos/{produto.id}/eliminar', follow_redirects=True,
    )

    assert resposta.status_code == 200
    assert 'Produto eliminado.' in resposta.get_data(as_text=True)
    with app.app_context():
        assert db.session.get(InventarioProduto, produto.id) is None


def test_eliminar_produto_com_movimentos_arquiva_e_preserva(app, client):
    uid = _utilizador(app, 'eliminar_com_mov')
    produto = _produto(uid, stock='2')
    _autenticar(client, uid)

    resposta = client.post(
        f'/inventario/produtos/{produto.id}/eliminar', follow_redirects=True,
    )

    html = resposta.get_data(as_text=True)
    assert 'Produto arquivado' in html
    assert 'histórico' in html.lower()
    with app.app_context():
        guardado = db.session.get(InventarioProduto, produto.id)
        assert guardado.arquivado is True


@pytest.mark.parametrize('acao', ['arquivar', 'reactivar', 'eliminar'])
def test_acoes_produto_alheio_devolvem_404(app, client, acao):
    uid = _utilizador(app, f'alheio_{acao}')
    outro = _utilizador(app, f'dono_{acao}')
    produto = _produto(outro)
    _autenticar(client, uid)

    assert client.get(f'/inventario/produtos/{produto.id}/{acao}').status_code == 404
    assert client.post(f'/inventario/produtos/{produto.id}/{acao}').status_code == 404


@pytest.mark.parametrize('acao', ['arquivar', 'reactivar', 'eliminar'])
def test_acoes_produto_exigem_csrf(app, client, acao):
    uid = _utilizador(app, f'csrf_{acao}')
    produto = _produto(uid)
    _autenticar(client, uid)
    app.config['WTF_CSRF_ENABLED'] = True

    resposta = client.post(f'/inventario/produtos/{produto.id}/{acao}')

    assert resposta.status_code == 400
    with app.app_context():
        guardado = db.session.get(InventarioProduto, produto.id)
        assert guardado is not None and guardado.arquivado is False


def test_listagem_por_defeito_mostra_apenas_produtos_activos(app, client):
    uid = _utilizador(app, 'lista_por_defeito')
    services.criar_produto(uid, nome='Produto visivel')
    arquivado = services.criar_produto(uid, nome='Produto escondido')
    services.arquivar_produto(uid, arquivado.id)
    _autenticar(client, uid)

    html = client.get('/inventario/produtos').get_data(as_text=True)

    assert 'Produto visivel' in html
    assert 'Produto escondido' not in html
    assert 'value="activos" selected' in html


def test_listagem_por_defeito_com_apenas_arquivados_explica_filtro(app, client):
    uid = _utilizador(app, 'lista_so_arquivados')
    arquivado = services.criar_produto(uid, nome='Produto escondido')
    services.arquivar_produto(uid, arquivado.id)
    _autenticar(client, uid)

    html = client.get('/inventario/produtos').get_data(as_text=True)

    assert 'Ainda não tens produtos activos.' in html
    assert 'estado=arquivados' in html


def test_listagem_filtro_arquivados_mostra_badge(app, client):
    uid = _utilizador(app, 'lista_arquivados_badge')
    arquivado = services.criar_produto(uid, nome='Produto escondido')
    services.arquivar_produto(uid, arquivado.id)
    _autenticar(client, uid)

    html = client.get('/inventario/produtos?estado=arquivados').get_data(as_text=True)

    assert 'Produto escondido' in html
    assert 'inventario-estado-produto arquivado' in html
    assert '>Arquivado</span>' in html


def test_confirmacao_eliminar_com_historico_explica_impossibilidade(app, client):
    uid = _utilizador(app, 'eliminar_confirmar_historico')
    produto = _produto(uid, stock='3')
    _autenticar(client, uid)

    html = client.get(
        f'/inventario/produtos/{produto.id}/eliminar').get_data(as_text=True)

    assert 'não pode ser eliminado' in html
    assert 'Arquivar em vez disso' in html
    assert 'Vamos eliminar' not in html
    assert 'de forma' not in html
