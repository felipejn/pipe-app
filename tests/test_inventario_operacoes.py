"""Testes da Fase 2 — fluxos Receber/Entregar do Inventário.

Cobre autenticação/permissões, pesquisa com stock, validação de quantidade,
confirmação antes de gravar, stock insuficiente, gravação e stock actualizado.
"""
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


def _artigo(user_id, nome='T-shirt', tamanho='M', cor='Azul', stock='5', **kw):
    produto = services.criar_produto(user_id, nome=nome)
    variante = services.criar_variante(user_id, produto.id, tamanho=tamanho, cor=cor, **kw)
    if Decimal(stock) > 0:
        services.registar_entrada(user_id, variante.id, Decimal(stock), motivo='compra')
    return produto, variante


def _stock(user_id, variante_id):
    return services.obter_stock_variante(user_id, variante_id)


# ── Acesso ────────────────────────────────────────────────────────────────

def test_receber_anonimo_redirecciona_login(client):
    r = client.get('/inventario/receber')
    assert r.status_code == 302 and '/auth/login' in r.headers['Location']


def test_entregar_sem_modulo_recebe_403(app, client):
    uid = _utilizador(app, 'op_sem_modulo', activo=False)
    _autenticar(client, uid)
    assert client.get('/inventario/entregar').status_code == 403
    _, v = _artigo(uid)
    assert client.get(f'/inventario/entregar/{v.id}').status_code == 403


# ── Pesquisa com stock visível ────────────────────────────────────────────

def test_pesquisa_por_nome_mostra_stock_imediato(app, client):
    uid = _utilizador(app, 'op_busca_nome')
    _artigo(uid, nome='T-shirt', stock='7')
    _artigo(uid, nome='Caneca', stock='2')
    _autenticar(client, uid)

    r = client.get('/inventario/receber?q=tshirt')
    assert r.status_code == 200
    assert b'T-shirt' in r.data and b'7' in r.data
    assert b'Caneca' not in r.data


def test_pesquisa_por_tamanho_cor_e_codigo(app, client):
    uid = _utilizador(app, 'op_busca_variantes')
    _, v = _artigo(uid, tamanho='XL', cor='Vermelho', stock='3')
    outro_uid = _utilizador(app, 'op_outro_dono')
    _artigo(outro_uid, nome='SegredoAlheio', stock='9')
    _autenticar(client, uid)

    for termo in ('xl', 'vermelho', v.sku.lower()):
        r = client.get(f'/inventario/entregar?q={termo}')
        assert r.status_code == 200, termo
        assert b'T-shirt' in r.data, termo
    assert b'SegredoAlheio' not in client.get('/inventario/receber?q=segredo').data


# ── Ecrã da operação ──────────────────────────────────────────────────────

def test_form_receber_mostra_stock_e_motivos_simples(app, client):
    uid = _utilizador(app, 'op_form')
    _, v = _artigo(uid, stock='5')
    _autenticar(client, uid)

    r = client.get(f'/inventario/receber/{v.id}')
    assert r.status_code == 200
    assert b'5' in r.data
    assert b'Chegou uma compra' in r.data
    assert b'Produzi' in r.data
    assert b'SKU' not in r.data and b'Variante' not in r.data


def test_form_entregar_motivos_de_saida(app, client):
    uid = _utilizador(app, 'op_form_saida')
    _, v = _artigo(uid, stock='5')
    _autenticar(client, uid)

    r = client.get(f'/inventario/entregar/{v.id}')
    assert r.status_code == 200
    assert b'Entreguei ou vendi' in r.data
    assert b'Perdeu-se ou estragou-se' in r.data


def test_operacao_de_outro_utilizador_recebe_404(app, client):
    dono = _utilizador(app, 'op_dono')
    intruso = _utilizador(app, 'op_intruso')
    _, v = _artigo(dono)
    _autenticar(client, intruso)
    assert client.get(f'/inventario/receber/{v.id}').status_code == 404


def test_artigo_arquivado_nao_permite_operacao(app, client):
    uid = _utilizador(app, 'op_arquivado')
    _, v = _artigo(uid, stock='4')
    services.eliminar_variante(uid, v.id)  # tem histórico -> arquiva
    _autenticar(client, uid)

    r = client.get(f'/inventario/receber/{v.id}')
    assert r.status_code == 302
    assert b'/inventario/receber' in r.headers['Location'].encode()


# ── Confirmação antes de gravar ───────────────────────────────────────────

def test_confirmacao_receber_sem_gravar_e_depois_grava(app, client):
    uid = _utilizador(app, 'op_conf_receber')
    _, v = _artigo(uid, stock='5')
    _autenticar(client, uid)

    passo = client.post(f'/inventario/receber/{v.id}',
                        data={'quantidade': '3', 'motivo': 'compra', 'nota': ''})
    assert passo.status_code == 200
    assert b'Confirmar' in passo.data
    assert _stock(uid, v.id) == Decimal('5')  # ainda nada gravado

    r = client.post(f'/inventario/receber/{v.id}/confirmar',
                    data={'quantidade': '3', 'motivo': 'compra', 'nota': ''},
                    follow_redirects=True)
    assert r.status_code == 200
    assert b'Recebemos 3' in r.data
    assert b'Receber outro' in r.data and b'Entregar outro' in r.data
    assert _stock(uid, v.id) == Decimal('8')


def test_confirmacao_entregar_actualiza_stock(app, client):
    uid = _utilizador(app, 'op_conf_entregar')
    _, v = _artigo(uid, stock='5')
    _autenticar(client, uid)

    r = client.post(f'/inventario/entregar/{v.id}/confirmar',
                    data={'quantidade': '2', 'motivo': 'venda', 'nota': ''},
                    follow_redirects=True)
    assert r.status_code == 200
    assert b'Entreg' in r.data and b'2' in r.data
    assert b'Entregar outro' in r.data
    assert _stock(uid, v.id) == Decimal('3')


# ── Validações ────────────────────────────────────────────────────────────

@pytest.mark.parametrize('quantidade', ['', '0', '-1', 'abc'])
def test_quantidade_invalida_nao_grava(app, client, quantidade):
    uid = _utilizador(app, f'op_qtd_{len(quantidade)}_{quantidade.replace("-","m").replace("a","x") or "vazio"}')
    _, v = _artigo(uid, stock='5')
    _autenticar(client, uid)

    r = client.post(f'/inventario/receber/{v.id}',
                    data={'quantidade': quantidade, 'motivo': 'compra', 'nota': ''})
    assert r.status_code == 200
    assert _stock(uid, v.id) == Decimal('5')


def test_entregar_acima_do_stock_avisa_sem_gravar(app, client):
    uid = _utilizador(app, 'op_sem_stock')
    _, v = _artigo(uid, stock='2')
    _autenticar(client, uid)

    r = client.post(f'/inventario/entregar/{v.id}',
                    data={'quantidade': '5', 'motivo': 'venda', 'nota': ''})
    assert r.status_code == 200
    assert 'Só temos 2'.encode() in r.data
    assert _stock(uid, v.id) == Decimal('2')

    # Confirmação adulterada também é recusada pelo serviço.
    r2 = client.post(f'/inventario/entregar/{v.id}/confirmar',
                     data={'quantidade': '5', 'motivo': 'venda', 'nota': ''})
    assert r2.status_code in (200, 302)
    assert _stock(uid, v.id) == Decimal('2')


def test_motivo_inadequado_a_operacao_nao_grava(app, client):
    uid = _utilizador(app, 'op_motivo')
    _, v = _artigo(uid, stock='5')
    _autenticar(client, uid)

    r = client.post(f'/inventario/receber/{v.id}',
                    data={'quantidade': '1', 'motivo': 'venda', 'nota': ''})
    assert r.status_code == 200
    assert _stock(uid, v.id) == Decimal('5')


@pytest.mark.parametrize('valor, texto, valor_input', [
    ('2.5', '2,5', '2.5'),
    ('5', '5', '5'),
])
def test_formatacao_quantidade_separa_texto_e_valor_de_input(
        app, valor, texto, valor_input):
    from app.inventario.routes import _fmt_quantidade, _fmt_quantidade_input

    assert _fmt_quantidade(Decimal(valor)) == texto
    assert _fmt_quantidade_input(Decimal(valor)) == valor_input


def test_confirmacao_preserva_ponto_decimal_no_input_oculto(app, client):
    import re

    uid = _utilizador(app, 'op_conf_decimal')
    _, v = _artigo(uid, stock='5')
    _autenticar(client, uid)

    passo = client.post(f'/inventario/receber/{v.id}',
                        data={'quantidade': '2.5', 'motivo': 'compra', 'nota': ''})
    assert passo.status_code == 200
    html = passo.get_data(as_text=True)
    assert 'Vamos receber <strong>2,5</strong>' in html
    campo = re.search(r'name="quantidade" value="([^"]+)"', html)
    assert campo is not None
    assert campo.group(1) == '2.5'

    r = client.post(f'/inventario/receber/{v.id}/confirmar',
                    data={'quantidade': campo.group(1), 'motivo': 'compra', 'nota': ''},
                    follow_redirects=True)
    assert r.status_code == 200
    assert _stock(uid, v.id) == Decimal('7.5')


def test_formularios_de_quantidade_nao_convertem_valor_para_virgula():
    from pathlib import Path

    for nome in ('operacao_form.html', 'correcao_form.html'):
        template = Path('app/templates/inventario', nome).read_text()
        assert "replace('.', ',')" not in template
