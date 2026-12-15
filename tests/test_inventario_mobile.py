"""Testes estruturais do refactor mobile do Inventário (Lote B)."""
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


def _criar_utilizador(app, nome):
    with app.app_context():
        utilizador = User(
            username=nome,
            email=f'{nome}@example.test',
            password_hash='hash-de-teste',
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


def _nav_mobile(html):
    encontrado = re.search(
        r'<nav[^>]*class="[^"]*inv-nav-mobile[^"]*"[^>]*>.*?</nav>',
        html, re.S,
    )
    assert encontrado is not None
    return encontrado.group(0)


def _nav_desktop(html):
    encontrado = re.search(
        r'<nav[^>]*class="[^"]*inv-nav(?:\s[^"]*)?"[^>]*>.*?</nav>',
        html, re.S,
    )
    assert encontrado is not None
    return encontrado.group(0)


def test_variantes_tem_tabela_desktop_e_cartoes_mobile(app, client):
    uid = _criar_utilizador(app, 'mobile_variantes')
    produto = services.criar_produto(uid, nome='T-shirt')
    services.criar_variante(
        uid, produto.id, sku='SKU-MOBILE-1', tamanho='M', cor='Azul',
        unidade='un',
    )
    _autenticar(client, uid)

    r = client.get(f'/inventario/produtos/{produto.id}/variantes')

    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert 'inventario-variantes-tabela' in html
    assert 'inventario-variantes-cartoes' in html
    assert 'inventario-variante-cartao' in html
    assert 'SKU-MOBILE-1' in html
    assert 'Registar movimento' in html
    assert 'Ver histórico' in html


def test_cartao_mobile_omite_atributos_vazios(app, client):
    uid = _criar_utilizador(app, 'mobile_variantes_vazias')
    produto = services.criar_produto(uid, nome='Produto simples')
    services.criar_variante(uid, produto.id, sku='SKU-SEM-OPCOES')
    _autenticar(client, uid)

    r = client.get(f'/inventario/produtos/{produto.id}/variantes')

    assert r.status_code == 200
    html = r.get_data(as_text=True)
    inicio = html.index('inventario-variantes-cartoes')
    cartoes = html[inicio:]
    assert 'SKU-SEM-OPCOES' in cartoes
    assert '<dt>Tamanho</dt>' not in cartoes
    assert '<dt>Cor</dt>' not in cartoes
    assert 'Tamanho —' not in cartoes
    assert 'Cor —' not in cartoes


def test_navegacao_mobile_tem_links_compactos_e_inicio_activo(app, client):
    uid = _criar_utilizador(app, 'mobile_nav_inicio')
    _autenticar(client, uid)

    r = client.get('/inventario/')

    assert r.status_code == 200
    nav = _nav_mobile(r.get_data(as_text=True))
    assert nav.count('<a ') == 4
    for href, rotulo in (
        ('/inventario/', 'Início'),
        ('/inventario/stock', 'Stock'),
        ('/inventario/historico', 'Histórico'),
        ('/inventario/produtos', 'Produtos'),
    ):
        assert f'href="{href}"' in nav
        assert rotulo in nav
    assert 'aria-current="page"' in nav
    assert 'Categorias' not in nav


def test_navegacao_desktop_preservada_com_configuracao(app, client):
    uid = _criar_utilizador(app, 'mobile_nav_desktop')
    _autenticar(client, uid)

    r = client.get('/inventario/stock')

    assert r.status_code == 200
    html = r.get_data(as_text=True)
    desktop = _nav_desktop(html)
    assert 'Categorias' in desktop
    assert 'Configuração' in desktop
    assert 'aria-current="page"' in desktop


def test_css_mobile_usa_cartoes_e_safe_area():
    css = Path('app/static/css/pipe.css').read_text()
    assert '.inventario-variantes-cartoes' in css
    assert '.inventario-variante-cartao' in css
    assert '.inv-nav-mobile' in css
    assert 'env(safe-area-inset-bottom)' in css
    assert 'white-space: nowrap' in css
