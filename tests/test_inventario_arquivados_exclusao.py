"""Produtos arquivados ficam fora das pesquisas e contagens do dia a dia."""
from decimal import Decimal

import pytest

from app import create_app, db
from app.auth.models import User
from app.inventario import services
from app.inventario.models import InventarioMovimento
from app.modulos.models import UserModulo


@pytest.fixture
def app():
    app = create_app('testing')
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def _utilizador(app, nome):
    with app.app_context():
        utilizador = User(
            username=nome, email=f'{nome}@example.test', password_hash='x',
        )
        db.session.add(utilizador)
        db.session.flush()
        db.session.add(UserModulo(
            user_id=utilizador.id, modulo_slug='inventario', ativo=True,
        ))
        db.session.commit()
        return utilizador.id


def _autenticar(client, user_id):
    with client.session_transaction() as sessao:
        sessao['_user_id'] = str(user_id)
        sessao['_fresh'] = True


def _produto_com_variante(uid, nome, sku, *, stock=None, stock_minimo='0'):
    produto = services.criar_produto(uid, nome=nome)
    variante = services.criar_variante(
        uid, produto.id, sku=sku, stock_minimo=Decimal(stock_minimo))
    if stock is not None:
        services.registar_entrada(
            uid, variante.id, Decimal(stock), motivo='compra')
    return produto, variante


def test_receber_e_entregar_nao_encontram_produto_arquivado(app, client):
    uid = _utilizador(app, 'excluir_operacoes')
    visivel, _ = _produto_com_variante(
        uid, 'Produto visivel', 'VIS-1', stock='3')
    fantasma, _ = _produto_com_variante(
        uid, 'Produto fantasma', 'FAN-1', stock='3')
    services.arquivar_produto(uid, fantasma.id)
    _autenticar(client, uid)

    receber = client.get('/inventario/receber?q=Produto').get_data(as_text=True)
    entregar = client.get('/inventario/entregar?q=Produto').get_data(as_text=True)

    assert 'Produto visivel' in receber
    assert 'Produto fantasma' not in receber
    assert 'Produto visivel' in entregar
    assert 'Produto fantasma' not in entregar


@pytest.mark.parametrize('filtro', ['todos', 'com-stock', 'baixo', 'esgotados'])
def test_stock_exclui_produto_arquivado_em_todos_os_filtros(app, client, filtro):
    uid = _utilizador(app, f'excluir_stock_{filtro}')
    arquivado = services.criar_produto(uid, nome='Produto fantasma')
    services.criar_variante(
        uid, arquivado.id, sku='FAN-0', tamanho='P',
        stock_minimo=Decimal('1'))
    baixo = services.criar_variante(
        uid, arquivado.id, sku='FAN-BAIXO', tamanho='M',
        stock_minimo=Decimal('2'))
    normal = services.criar_variante(
        uid, arquivado.id, sku='FAN-NORMAL', tamanho='G')
    services.registar_entrada(uid, baixo.id, Decimal('1'), motivo='compra')
    services.registar_entrada(uid, normal.id, Decimal('9'), motivo='compra')
    services.arquivar_produto(uid, arquivado.id)
    _autenticar(client, uid)

    html = client.get(
        '/inventario/stock', query_string={'filtro': filtro},
    ).get_data(as_text=True)

    assert 'Produto fantasma' not in html
    assert 'FAN-' not in html


def test_inicio_nao_conta_arquivados_e_bate_certo_com_o_stock(app, client):
    uid = _utilizador(app, 'excluir_inicio')
    activo, activo_variante = _produto_com_variante(
        uid, 'Produto activo', 'ACT-1', stock='1', stock_minimo='2')
    arquivado, arquivado_variante = _produto_com_variante(
        uid, 'Produto fantasma', 'FAN-1', stock='1', stock_minimo='2')
    services.arquivar_produto(uid, arquivado.id)
    _autenticar(client, uid)

    inicio = client.get('/inventario/').get_data(as_text=True)
    stock_baixo = client.get(
        '/inventario/stock?filtro=baixo').get_data(as_text=True)

    assert '1 quase a acabar' in inicio
    assert 'Produto fantasma' not in inicio
    assert '1 artigo(s)' in stock_baixo
    assert 'Produto fantasma' not in stock_baixo


@pytest.mark.parametrize('rota, mensagem', [
    ('/inventario/variantes/{variante_id}/movimentos',
     'Não é possível registar movimentos'),
    ('/inventario/receber/{variante_id}',
     'já não está disponível para operações'),
    ('/inventario/entregar/{variante_id}',
     'já não está disponível para operações'),
    ('/inventario/corrigir/{variante_id}',
     'já não está disponível para operações'),
])
def test_operacoes_bloqueadas_para_produto_arquivado(app, client, rota, mensagem):
    uid = _utilizador(app, 'bloqueio_' + rota.split('/')[2])
    produto, variante = _produto_com_variante(
        uid, 'Produto fantasma', 'ARQ-1', stock='2')
    services.arquivar_produto(uid, produto.id)
    _autenticar(client, uid)

    resposta = client.get(
        rota.format(variante_id=variante.id), follow_redirects=True)

    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert mensagem in html
    with app.app_context():
        total = db.session.query(InventarioMovimento).filter_by(
            user_id=uid).count()
        assert total == 1  # apenas a entrada inicial


@pytest.mark.parametrize('rota', [
    '/inventario/receber/{variante_id}',
    '/inventario/entregar/{variante_id}',
])
def test_post_de_operacao_nao_regista_movimento_para_arquivado(app, client, rota):
    uid = _utilizador(app, 'post_' + rota.split('/')[2])
    produto, variante = _produto_com_variante(
        uid, 'Produto arquivado', 'ARQ-POST', stock='2')
    services.arquivar_produto(uid, produto.id)
    _autenticar(client, uid)

    resposta = client.post(
        rota.format(variante_id=variante.id),
        data={'quantidade': '1', 'motivo': 'compra', 'nota': ''},
        follow_redirects=True,
    )

    assert resposta.status_code == 200
    assert 'já não está disponível' in resposta.get_data(as_text=True).lower()
    with app.app_context():
        assert db.session.query(InventarioMovimento).filter_by(
            user_id=uid).count() == 1


def test_variantes_de_produto_arquivado_ficam_sem_acoes_de_gestao(app, client):
    uid = _utilizador(app, 'variantes_arquivado')
    produto, variante = _produto_com_variante(
        uid, 'Produto arquivado', 'ARQ-VAR', stock='2')
    services.arquivar_produto(uid, produto.id)
    _autenticar(client, uid)

    html = client.get(
        f'/inventario/produtos/{produto.id}/variantes').get_data(as_text=True)

    assert 'Ver histórico' in html
    assert 'Nova variante' not in html
    assert 'Variantes em lote' not in html
    assert 'Registar movimento' not in html
    assert '>Editar</a>' not in html
    assert '>Arquivar</button>' not in html
    assert '>Reactivar</button>' not in html
    assert 'Reactiva o produto para gerir as variantes.' in html


def test_historico_por_variante_de_produto_arquivado_continua_acessivel(app, client):
    uid = _utilizador(app, 'hist_variante_arquivada')
    produto, variante = _produto_com_variante(
        uid, 'Produto arquivado', 'ARQ-HIST', stock='2')
    services.arquivar_produto(uid, produto.id)
    _autenticar(client, uid)

    html = client.get(
        f'/inventario/variantes/{variante.id}/movimentos/historico'
    ).get_data(as_text=True)

    assert 'Produto arquivado' in html
    assert 'ARQ-HIST' in html
    assert 'Entrada' in html or 'entrada' in html


def test_arquivar_variante_de_produto_arquivado_e_recusado(app, client):
    uid = _utilizador(app, 'post_variante_arquivado')
    produto, variante = _produto_com_variante(
        uid, 'Produto fantasma', 'ARQ-VAR-POST', stock='2')
    services.arquivar_produto(uid, produto.id)
    _autenticar(client, uid)

    resposta = client.post(
        f'/inventario/variantes/{variante.id}/arquivar', follow_redirects=True)

    assert resposta.status_code == 200
    assert 'O produto tem de estar activo' in resposta.get_data(as_text=True)
    with app.app_context():
        guardada = db.session.get(
            __import__('app.inventario.models', fromlist=['InventarioVariante'])
            .InventarioVariante, variante.id)
        assert guardada is not None and guardada.arquivada is False
