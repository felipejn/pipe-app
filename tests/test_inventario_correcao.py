"""Testes da Fase 3 — Tarefa 3.4/3.5: Correção de quantidades (preview + gravação atómica)."""
from decimal import Decimal
import json
from itsdangerous import TimestampSigner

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


def _stock(user_id, variante_id):
    return services.obter_stock_variante(user_id, variante_id)


# ── Acesso ────────────────────────────────────────────────────────────────

def test_corrigir_anonimo_redirecciona_login(client):
    r = client.get('/inventario/corrigir/1')
    assert r.status_code == 302 and '/auth/login' in r.headers['Location']


def test_corrigir_sem_modulo_recebe_403(app, client):
    uid = _utilizador(app, 'corr_sem_modulo', activo=False)
    _artigo(uid)
    _autenticar(client, uid)
    assert client.get('/inventario/corrigir/1').status_code == 403


def test_corrigir_artigo_alheio_404(app, client):
    dono = _utilizador(app, 'corr_dono')
    intruso = _utilizador(app, 'corr_intruso')
    _, v = _artigo(dono, stock='5')
    _autenticar(client, intruso)
    assert client.get(f'/inventario/corrigir/{v.id}').status_code == 404


def test_corrigir_artigo_arquivado_redirect(app, client):
    uid = _utilizador(app, 'corr_arquivado')
    _, v = _artigo(uid, stock='5')
    services.eliminar_variante(uid, v.id)  # tem histórico -> arquiva
    _autenticar(client, uid)
    r = client.get(f'/inventario/corrigir/{v.id}')
    assert r.status_code == 302
    assert b'/inventario/stock' in r.headers['Location'].encode()


# ── Preview (passo 1, sem gravar) ────────────────────────────────────────

def test_preview_mostra_stock_e_pergunta_contagem(app, client):
    uid = _utilizador(app, 'corr_preview')
    _, v = _artigo(uid, stock='7')
    _autenticar(client, uid)

    r = client.get(f'/inventario/corrigir/{v.id}')
    assert r.status_code == 200
    assert b'Temos registado' in r.data
    assert b'7' in r.data
    assert b'Quantas unidades contaste' in r.data
    # Não mostra SKU/variante técnica
    assert b'SKU' not in r.data and b'Variante' not in r.data


def test_preview_diferenca_positiva(app, client):
    uid = _utilizador(app, 'corr_positiva')
    _, v = _artigo(uid, stock='5')
    _autenticar(client, uid)

    # Passo 1: submete contagem 9 (stock actual 5 -> diferença +4)
    r = client.post(f'/inventario/corrigir/{v.id}', data={'quantidade': '9'})
    assert r.status_code == 200
    assert b'Faltam registar' in r.data
    assert b'+4' in r.data
    assert b'Passamos a ter 9' in r.data
    # Stock NÃO mudou
    assert _stock(uid, v.id) == Decimal('5')


def test_preview_diferenca_negativa(app, client):
    uid = _utilizador(app, 'corr_negativa')
    _, v = _artigo(uid, stock='10')
    _autenticar(client, uid)

    r = client.post(f'/inventario/corrigir/{v.id}', data={'quantidade': '6'})
    assert r.status_code == 200
    assert b'Sobram registadas' in r.data
    assert b'4' in r.data
    assert b'Passamos a ter 6' in r.data
    assert _stock(uid, v.id) == Decimal('10')


def test_preview_igualdade_sem_movimento(app, client):
    uid = _utilizador(app, 'corr_igual')
    _, v = _artigo(uid, stock='5')
    _autenticar(client, uid)

    r = client.post(f'/inventario/corrigir/{v.id}', data={'quantidade': '5'})
    assert r.status_code == 200
    assert b'J' in r.data  # "Já estava correcto"
    assert _stock(uid, v.id) == Decimal('5')
    # Sem token de confirmação nem botão "Confirmar e gravar"
    assert b'Confirmar e gravar' not in r.data


def test_preview_contagem_zero(app, client):
    uid = _utilizador(app, 'corr_zero')
    _, v = _artigo(uid, stock='5')
    _autenticar(client, uid)

    r = client.post(f'/inventario/corrigir/{v.id}', data={'quantidade': '0'})
    assert r.status_code == 200
    assert b'Sobram registadas' in r.data or b'Passamos a ter 0' in r.data
    assert _stock(uid, v.id) == Decimal('5')


def test_preview_quantidade_invalida_nao_grava(app, client):
    uid = _utilizador(app, 'corr_qtd_inv')
    _, v = _artigo(uid, stock='5')
    _autenticar(client, uid)

    for qtd in ('', '-1', 'abc'):
        r = client.post(f'/inventario/corrigir/{v.id}', data={'quantidade': qtd})
        assert r.status_code == 200
        assert _stock(uid, v.id) == Decimal('5')


# ── Confirmação com token assinado (passo 2) ────────────────────────────

def _token_valido(app, client, variante_id, contada):
    """Extrai o token do preview para o variante_id (já criado no teste)."""
    # O client já deve estar autenticado quando esta função é chamada
    r = client.post(f'/inventario/corrigir/{variante_id}', data={'quantidade': str(contada)})
    assert r.status_code == 200, f'Preview falhou: {r.status_code} {r.headers.get("Location")}'
    import re
    m = re.search(rb'name="token" value="([^"]+)"', r.data)
    assert m, 'token não encontrado no preview'
    return m.group(1).decode()


def test_confirmar_token_valido_grava_ajuste(app, client):
    uid = _utilizador(app, 'corr_conf_ok')
    _, v = _artigo(uid, stock='5')
    _autenticar(client, uid)
    token = _token_valido(app, client, v.id, '8')

    r = client.post(f'/inventario/corrigir/{v.id}/confirmar', data={'token': token})
    assert r.status_code == 200
    assert b'Corrigido' in r.data
    assert b'Contaste' in r.data and b'8' in r.data
    assert 'tínhamos'.encode() in r.data and b'5' in r.data
    assert _stock(uid, v.id) == Decimal('8')

    # Verifica movimento de ajuste (o último, pois listar_movimentos ordena por data desc)
    resultado = services.listar_movimentos(uid, v.id)
    movs = resultado['itens']
    ajustes = [m for m in movs if m.tipo == 'ajuste' and m.motivo == 'contagem']
    assert len(ajustes) == 1
    m = ajustes[0]
    assert m.tipo == 'ajuste'
    assert m.motivo == 'contagem'
    assert m.sentido == 'aumentar'
    assert m.quantidade == Decimal('3.000')


def test_confirmar_diferenca_negativa_grava_ajuste_diminuir(app, client):
    uid = _utilizador(app, 'corr_conf_neg')
    _, v = _artigo(uid, stock='10')
    _autenticar(client, uid)
    token = _token_valido(app, client, v.id, '6')

    r = client.post(f'/inventario/corrigir/{v.id}/confirmar', data={'token': token})
    assert r.status_code == 200
    assert _stock(uid, v.id) == Decimal('6')
    resultado = services.listar_movimentos(uid, v.id)
    movs = resultado['itens']
    ajustes = [m for m in movs if m.tipo == 'ajuste' and m.motivo == 'contagem']
    assert len(ajustes) == 1
    m = ajustes[0]
    assert m.sentido == 'diminuir'
    assert m.quantidade == Decimal('4.000')


def test_confirmar_token_expirado_recusado(app, client):
    uid = _utilizador(app, 'corr_token_exp')
    _, v = _artigo(uid, stock='5')
    _autenticar(client, uid)
    # Token com assinatura inválida (será rejeitado como "inválido")
    token_invalido = 'token_invalido_expirado'

    r = client.post(f'/inventario/corrigir/{v.id}/confirmar', data={'token': token_invalido}, follow_redirects=True)
    assert r.status_code == 200
    assert b'expirado' in r.data.lower() or b'inv' in r.data.lower() or 'inválido'.encode() in r.data.lower()
    assert _stock(uid, v.id) == Decimal('5')


def test_confirmar_token_adulterado_recusado(app, client):
    uid = _utilizador(app, 'corr_token_adult')
    _, v = _artigo(uid, stock='5')
    _autenticar(client, uid)
    token = _token_valido(app, client, v.id, '8')
    token_adulterado = token[:-1] + ('x' if token[-1] != 'x' else 'y')

    r = client.post(f'/inventario/corrigir/{v.id}/confirmar', data={'token': token_adulterado}, follow_redirects=True)
    assert r.status_code == 200
    assert _stock(uid, v.id) == Decimal('5')


def test_confirmar_token_outro_utilizador_recusado(app, client):
    dono = _utilizador(app, 'corr_token_dono')
    intruso = _utilizador(app, 'corr_token_intruso')
    _, v = _artigo(dono, stock='5')
    _autenticar(client, intruso)
    # Token gerado pelo dono
    # Cria token base64 válido mas para outro utilizador
    from itsdangerous import TimestampSigner
    import base64, json
    signer = TimestampSigner(app.config['SECRET_KEY'])
    payload = json.dumps({'u': dono, 'v': v.id, 'e': '5', 'c': '8'}).encode()
    signed = signer.sign(payload)
    token = base64.urlsafe_b64encode(signed).decode()

    r = client.post(f'/inventario/corrigir/{v.id}/confirmar', data={'token': token})
    # O artigo pertence a outro utilizador -> redirecciona para o formulário de correção
    assert r.status_code == 302
    assert _stock(dono, v.id) == Decimal('5')


def test_confirmar_token_variante_trocada_recusado(app, client):
    uid = _utilizador(app, 'corr_token_var')
    _, v1 = _artigo(uid, stock='5')
    _, v2 = _artigo(uid, stock='3', tamanho='L')
    _autenticar(client, uid)
    # Token para v1, mas confirmando em v2
    token = _token_valido(app, client, v1.id, '8')
    r = client.post(f'/inventario/corrigir/{v2.id}/confirmar', data={'token': token})
    # Token para v1, mas confirmando em v2 -> redirecciona para o formulário de v2
    assert r.status_code == 302
    assert _stock(uid, v2.id) == Decimal('3')


# ── Serviço atómico: StockAlterado entre preview e confirmar ────────────

def test_servico_corrigir_stock_para_stock_alterado(app):
    """Chamada directa ao serviço com stock_esperado desactualizado levanta StockAlterado."""
    with app.app_context():
        uid = _utilizador(app, 'corr_serv_alterado')
        _, v = _artigo(uid, stock='5')
        # Outra operação muda o stock
        services.registar_entrada(uid, v.id, Decimal('3'), motivo='compra')
        assert _stock(uid, v.id) == Decimal('8')

        with pytest.raises(services.StockAlterado):
            services.corrigir_stock_para(uid, v.id, Decimal('7'), Decimal('5'))
        # Stock inalterado
        assert _stock(uid, v.id) == Decimal('8')


def test_servico_corrigir_stock_para_igualdade_sem_movimento(app):
    with app.app_context():
        uid = _utilizador(app, 'corr_serv_igual')
        _, v = _artigo(uid, stock='5')
        res = services.corrigir_stock_para(uid, v.id, Decimal('5'), Decimal('5'))
        assert res.movimento is None
        assert _stock(uid, v.id) == Decimal('5')


def test_servico_corrigir_stock_para_positivo(app):
    with app.app_context():
        uid = _utilizador(app, 'corr_serv_pos')
        _, v = _artigo(uid, stock='5')
        res = services.corrigir_stock_para(uid, v.id, Decimal('9'), Decimal('5'))
        assert res.movimento is not None
        assert res.movimento.tipo == 'ajuste'
        assert res.movimento.motivo == 'contagem'
        assert res.movimento.sentido == 'aumentar'
        assert res.movimento.quantidade == Decimal('4.000')
        assert _stock(uid, v.id) == Decimal('9')


# ── Concorrência: duas correcções com mesmo stock_esperado ──────────────

def test_concorrencia_duas_correcoes_mesmo_esperado(app):
    """Duas threads tentam corrigir com o mesmo stock_esperado -> uma grava, outra StockAlterado."""
    import time
    from concurrent.futures import ThreadPoolExecutor

    # Base em ficheiro para isolamento real (padrão test_saida_concorrente...)
    from config import TestingConfig, config
    import tempfile

    # Guarda o config original para restaurar no fim
    config_original = config.get('testing')

    try:
        with tempfile.TemporaryDirectory() as tmp:
            class Cfg(TestingConfig):
                SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp}/corr_concorrencia.db"
            config['testing'] = Cfg
            app2 = create_app('testing')
            with app2.app_context():
                db.create_all()
                u = User(username='corr_conc', email='conc@test', password_hash='x')
                db.session.add(u); db.session.commit()
                uid = u.id
                p = services.criar_produto(uid, nome='Concorrência')
                v = services.criar_variante(uid, p.id)
                vid = v.id
                services.registar_entrada(uid, vid, Decimal('5'), motivo='compra')
                engine = db.engine

            def corrigir(contada):
                with app2.app_context():
                    try:
                        return services.corrigir_stock_para(uid, vid, Decimal(str(contada)), Decimal('5'))
                    except services.StockAlterado:
                        return 'alterado'

            with ThreadPoolExecutor(max_workers=2) as pool:
                futuros = [pool.submit(corrigir, c) for c in (8, 6)]
                resultados = [f.result() for f in futuros]

            with app2.app_context():
                stock_final = services.obter_stock_variante(uid, vid)
                movs = services.listar_movimentos(uid, vid)
                engine.dispose()

        # Exatamente uma grava, a outra StockAlterado
        alterados = [r for r in resultados if r == 'alterado']
        ok = [r for r in resultados if r != 'alterado']
        assert len(alterados) == 1 and len(ok) == 1
        # Stock final é a contagem da vencedora (8 ou 6)
        assert stock_final in (Decimal('8'), Decimal('6'))
        # Exatamente um movimento de ajuste
        ajustes = [m for m in movs['itens'] if m.tipo == 'ajuste']
        assert len(ajustes) == 1
    finally:
        # Restaura o config original para não poluir testes seguintes
        if config_original is not None:
            config['testing'] = config_original


# ── Preview → stock muda → novo preview (sem gravar) ────────────────────

def test_preview_stock_muda_entre_preview_e_confirmar(app, client):
    """Se o stock mudar entre o preview e o confirmar, deve mostrar novo preview sem gravar."""
    uid = _utilizador(app, 'corr_stock_muda')
    _, v = _artigo(uid, stock='5')
    _autenticar(client, uid)

    # Preview com contagem 8 (stock 5 -> diff +3)
    r1 = client.post(f'/inventario/corrigir/{v.id}', data={'quantidade': '8'})
    assert r1.status_code == 200
    import re
    m = re.search(rb'name="token" value="([^"]+)"', r1.data)
    token = m.group(1).decode()

    # Outra operação muda o stock ANTES do confirmar
    with app.app_context():
        services.registar_entrada(uid, v.id, Decimal('2'), motivo='compra')
        assert _stock(uid, v.id) == Decimal('7')

    # Confirmar com token antigo -> deve mostrar NOVO preview (stock 7, contada 8 -> diff +1)
    r2 = client.post(f'/inventario/corrigir/{v.id}/confirmar', data={'token': token}, follow_redirects=True)
    assert r2.status_code == 200
    # Não gravou ainda (ainda em preview)
    assert b'Faltam registar' in r2.data or b'Passamos a ter' in r2.data
    # O novo preview deve referir o stock actual (7)
    assert b'7' in r2.data
    # Stock continua 7 (nada gravado)
    with app.app_context():
        assert _stock(uid, v.id) == Decimal('7')

    # Novo token do novo preview
    m2 = re.search(rb'name="token" value="([^"]+)"', r2.data)
    token2 = m2.group(1).decode()

    # Confirmar o novo preview -> grava
    r3 = client.post(f'/inventario/corrigir/{v.id}/confirmar', data={'token': token2}, follow_redirects=True)
    assert r3.status_code == 200
    with app.app_context():
        assert _stock(uid, v.id) == Decimal('8')
        movs = services.listar_movimentos(uid, v.id)
        assert len([m for m in movs['itens'] if m.tipo == 'ajuste']) == 1
