"""Testes do Lote C: bloqueio de entregas sem stock e coerência de estados."""
from decimal import Decimal
from pathlib import Path
import re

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


def _utilizador(app, nome):
    with app.app_context():
        u = User(username=nome, email=f'{nome}@example.test', password_hash='x')
        db.session.add(u)
        db.session.flush()
        db.session.add(UserModulo(user_id=u.id, modulo_slug='inventario', ativo=True))
        db.session.commit()
        return u.id


def _autenticar(client, user_id):
    with client.session_transaction() as s:
        s['_user_id'] = str(user_id)
        s['_fresh'] = True


def _artigo(uid, nome, stock='0', minimo='0'):
    produto = services.criar_produto(uid, nome=nome)
    variante = services.criar_variante(
        uid, produto.id, tamanho='M', cor='Azul', stock_minimo=Decimal(minimo),
    )
    if Decimal(stock) > 0:
        services.registar_entrada(uid, variante.id, Decimal(stock), motivo='compra')
    return produto, variante


def test_entregar_opcao_sem_stock_bloqueia_no_servidor_com_razao(app, client):
    uid = _utilizador(app, 'sem_stock_rota')
    _, variante = _artigo(uid, 'Artigo esgotado')
    _autenticar(client, uid)

    r = client.get(f'/inventario/entregar/{variante.id}')
    assert r.status_code == 302
    assert '/inventario/entregar' in r.headers['Location']

    pagina = client.get(f'/inventario/entregar/{variante.id}', follow_redirects=True)
    assert pagina.status_code == 200
    html = pagina.get_data(as_text=True).lower()
    assert 'sem stock' in html
    assert 'não é possível entregar' in html
    assert 'name="quantidade"' not in pagina.get_data(as_text=True)


def test_post_entrega_sem_stock_nao_grava_movimento(app, client):
    uid = _utilizador(app, 'sem_stock_post')
    _, variante = _artigo(uid, 'Artigo sem stock')
    _autenticar(client, uid)

    for url in (
        f'/inventario/entregar/{variante.id}',
        f'/inventario/entregar/{variante.id}/confirmar',
    ):
        r = client.post(url, data={
            'quantidade': '1', 'motivo': 'venda', 'nota': '',
        })
        assert r.status_code == 302
        assert '/inventario/entregar' in r.headers['Location']
        with app.app_context():
            assert services.obter_stock_variante(uid, variante.id) == Decimal('0')


def test_receber_sem_stock_continua_permitido(app, client):
    uid = _utilizador(app, 'sem_stock_receber')
    _, variante = _artigo(uid, 'Artigo para repor')
    _autenticar(client, uid)

    r = client.get(f'/inventario/receber/{variante.id}')

    assert r.status_code == 200
    assert 'name="quantidade"' in r.get_data(as_text=True)


def test_stock_esgotado_mostra_sem_stock_e_entrega_desactivada(app, client):
    uid = _utilizador(app, 'sem_stock_lista')
    _, esgotado = _artigo(uid, 'Esgotado lista')
    _, normal = _artigo(uid, 'Normal lista', stock='3')
    _autenticar(client, uid)

    r = client.get('/inventario/stock')

    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert 'Sem stock' in html
    assert f'href="/inventario/entregar/{esgotado.id}"' not in html
    assert f'href="/inventario/entregar/{normal.id}"' in html
    assert 'aria-disabled="true"' in html
    assert 'disabled' in html
    assert 'recebe primeiro' in html.lower()


def test_pesquisa_entregar_sem_stock_nao_liga_ao_formulario(app, client):
    uid = _utilizador(app, 'sem_stock_pesquisa')
    _, esgotado = _artigo(uid, 'Artigo pesquisa esgotado')
    _, normal = _artigo(uid, 'Artigo pesquisa normal', stock='2')
    _autenticar(client, uid)

    r = client.get('/inventario/entregar?q=Artigo pesquisa')

    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert 'Sem stock' in html
    assert f'href="/inventario/entregar/{esgotado.id}"' not in html
    assert f'href="/inventario/entregar/{normal.id}"' in html
    assert 'não é possível entregar' in html.lower()


def test_pesquisa_receber_mostra_sem_stock_mas_permanece_ligada(app, client):
    uid = _utilizador(app, 'sem_stock_pesquisa_receber')
    _, esgotado = _artigo(uid, 'Artigo receber esgotado')
    _autenticar(client, uid)

    r = client.get('/inventario/receber?q=Artigo receber')

    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert 'Sem stock' in html
    assert f'href="/inventario/receber/{esgotado.id}"' in html


def test_inicio_cartao_em_falta_abre_stock_filtrado_esgotados(app, client):
    uid = _utilizador(app, 'sem_stock_inicio_link')
    _artigo(uid, 'Artigo em falta')
    _autenticar(client, uid)

    r = client.get('/inventario/')

    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert 'href="/inventario/stock?filtro=esgotados"' in html
    encontrado = re.search(
        r'<a[^>]*href="/inventario/stock\?filtro=esgotados"[^>]*>(.*?)</a>',
        html, re.S,
    )
    assert encontrado is not None
    assert 'em falta' in encontrado.group(1).lower()


def test_contagem_em_falta_coincide_com_filtro_esgotados(app, client):
    uid = _utilizador(app, 'sem_stock_coerencia')
    _artigo(uid, 'Falta A')
    _artigo(uid, 'Falta B')
    _artigo(uid, 'Baixo C', stock='2', minimo='5')
    _artigo(uid, 'Normal D', stock='10')
    _autenticar(client, uid)

    inicio = client.get('/inventario/')
    assert inicio.status_code == 200
    html_inicio = inicio.get_data(as_text=True)
    assert '<strong>2 em falta</strong>' in html_inicio

    filtrado = client.get('/inventario/stock?filtro=esgotados')
    assert filtrado.status_code == 200
    html_filtrado = filtrado.get_data(as_text=True)
    assert '2 artigo(s)' in html_filtrado
    assert 'Falta A' in html_filtrado
    assert 'Falta B' in html_filtrado
    assert 'Baixo C' not in html_filtrado
    assert 'Normal D' not in html_filtrado


def test_css_estados_esgotado_sem_opacidade_global_ou_cor_fixa():
    css = Path('app/static/css/pipe.css').read_text()
    assert '.inv-stock-item.inv-stock-esgotado { opacity: 0.7; }' not in css
    assert 'background: var(--cor-aviso-texto); color: #000;' not in css
    assert 'env(safe-area-inset-bottom)' in css
