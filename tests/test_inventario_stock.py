"""Testes da Fase 3 — Tarefa 3.1: Stock global (pesquisa partilhada e rota)."""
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


def _utilizador(app, nome, activo=True):
    with app.app_context():
        u = User(username=nome, email=f'{nome}@example.test', password_hash='x')
        db.session.add(u)
        db.session.flush()
        db.session.add(UserModulo(user_id=u.id, modulo_slug='inventario', ativo=activo))
        db.session.commit()
        return u.id


def _autenticar(client, user_id):
    with client.session_transaction() as s:
        s['_user_id'] = str(user_id)
        s['_fresh'] = True


def _artigo(user_id, nome='T-shirt', tamanho='M', cor='Azul', stock='5', minimo='0', **kw):
    produto = services.criar_produto(user_id, nome=nome)
    variante = services.criar_variante(user_id, produto.id, tamanho=tamanho, cor=cor,
                                        stock_minimo=Decimal(minimo), **kw)
    if Decimal(stock) > 0:
        services.registar_entrada(user_id, variante.id, Decimal(stock), motivo='compra')
    return produto, variante


# ── Acesso ────────────────────────────────────────────────────────────────

def test_stock_anonimo_redirecciona_login(client):
    r = client.get('/inventario/stock')
    assert r.status_code == 302 and '/auth/login' in r.headers['Location']


def test_stock_sem_modulo_recebe_403(app, client):
    uid = _utilizador(app, 'stock_sem_modulo', activo=False)
    _autenticar(client, uid)
    assert client.get('/inventario/stock').status_code == 403


# ── Pesquisa partilhada (mesma lógica de Receber/Entregar) ────────────────

def test_stock_sem_pesquisa_mostra_todos_ativos(app, client):
    uid = _utilizador(app, 'stock_todos')
    _artigo(uid, 'Caneca', stock='3')
    _artigo(uid, 'Caderno', stock='7')
    _autenticar(client, uid)

    r = client.get('/inventario/stock')
    assert r.status_code == 200
    assert b'Caneca' in r.data
    assert b'Caderno' in r.data
    assert b'3' in r.data
    assert b'7' in r.data


def test_stock_pesquisa_por_nome_cor_tamanho_codigo(app, client):
    uid = _utilizador(app, 'stock_busca')
    p, v = _artigo(uid, 'T-shirt', 'L', 'Verde', stock='4')
    _artigo(uid, 'Calças', stock='2')  # não corresponde
    _autenticar(client, uid)

    for termo in ('tshirt', 'l', 'verde', v.sku.lower()):
        r = client.get(f'/inventario/stock?q={termo}')
        assert r.status_code == 200, termo
        assert b'T-shirt' in r.data, termo
    assert 'Calças'.encode() not in client.get('/inventario/stock?q=tshirt').data


def test_stock_isolamento_utilizadores(app, client):
    dono = _utilizador(app, 'stock_dono')
    intruso = _utilizador(app, 'stock_intruso')
    _artigo(dono, 'Segredo', stock='9')
    _artigo(intruso, 'Publico', stock='1')
    _autenticar(client, dono)

    r = client.get('/inventario/stock')
    assert r.status_code == 200
    assert b'Segredo' in r.data
    assert b'Publico' not in r.data


def test_stock_nao_mostra_arquivados(app, client):
    uid = _utilizador(app, 'stock_arquivados')
    _, v = _artigo(uid, 'Ativo', stock='5')
    services.eliminar_variante(uid, v.id)  # tem histórico -> arquiva
    _artigo(uid, 'Outro', stock='3')
    _autenticar(client, uid)

    r = client.get('/inventario/stock')
    assert r.status_code == 200
    assert b'Outro' in r.data
    assert b'Ativo' not in r.data


def test_stock_usa_obter_stocks_variantes_em_lote(app, client, monkeypatch):
    """Verifica que a rota chama obter_stocks_variantes uma vez com a lista de IDs."""
    uid = _utilizador(app, 'stock_lote')
    _artigo(uid, 'A', stock='1')
    _artigo(uid, 'B', stock='2')
    _artigo(uid, 'C', stock='3')
    _autenticar(client, uid)

    chamadas = []
    original = services.obter_stocks_variantes
    def espiao(user_id, ids):
        chamadas.append((user_id, list(ids)))
        return original(user_id, ids)
    monkeypatch.setattr(services, 'obter_stocks_variantes', espiao)

    r = client.get('/inventario/stock')
    assert r.status_code == 200
    assert len(chamadas) == 1
    assert chamadas[0][0] == uid
    assert len(chamadas[0][1]) == 3


# ── Template: estrutura esperada ──────────────────────────────────────────

def test_stock_template_mostra_quantidade_estado_e_acoes(app, client):
    uid = _utilizador(app, 'stock_template')
    _, v_esgotado = _artigo(uid, 'Esgotado', stock='0')
    _, v_baixo = _artigo(uid, 'Baixo', stock='2', minimo='5')
    _, v_normal = _artigo(uid, 'Normal', stock='10')
    _autenticar(client, uid)

    r = client.get('/inventario/stock')
    assert r.status_code == 200
    # Quantidade visível
    assert b'0' in r.data and b'2' in r.data and b'10' in r.data
    # Estados em palavras
    assert b'Em falta' in r.data or b'em falta' in r.data.lower()
    assert b'Quase a acabar' in r.data or b'quase a acabar' in r.data.lower()
    assert b'Temos' in r.data
    # Acções
    assert b'Receber' in r.data
    assert b'Entregar' in r.data
    assert b'Corrigir' in r.data
    # Esgotado não tem Entregar
    html = r.data.decode()
    idx_esgotado = html.index('Esgotado')
    idx_entregar = html.index('Entregar')
    assert idx_esgotado < idx_entregar  # Entregar aparece depois, noutro artigo
