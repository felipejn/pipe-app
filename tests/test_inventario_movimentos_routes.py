"""Testes de rotas de registo de movimentos (Tarefa 6.2)."""
import re
from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from app import create_app, db
from app.auth.models import User
from app.inventario import services
from app.inventario.models import InventarioMovimento, InventarioProduto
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


def _criar_utilizador(app, nome, inventario=None):
    with app.app_context():
        utilizador = User(
            username=nome,
            email=f'{nome}@example.test',
            password_hash='hash-de-teste',
        )
        db.session.add(utilizador)
        db.session.flush()
        if inventario is not None:
            db.session.add(UserModulo(
                user_id=utilizador.id, modulo_slug='inventario', ativo=inventario,
            ))
        db.session.commit()
        return utilizador.id


def _autenticar(client, user_id):
    with client.session_transaction() as sessao:
        sessao['_user_id'] = str(user_id)
        sessao['_fresh'] = True


def _token_csrf(client):
    resposta = client.get('/modulos/loja')
    assert resposta.status_code == 200
    correspondencia = re.search(
        rb'<meta name="csrf-token" content="([^"]+)"', resposta.data,
    )
    assert correspondencia is not None
    return correspondencia.group(1).decode()


def _setup_variante(app, uid, *, arquivar_variante=False, arquivar_produto=False):
    with app.app_context():
        produto = services.criar_produto(uid, nome='Produto teste')
        variante = services.criar_variante(uid, produto.id, sku='SPZ-000001')
        if arquivar_variante:
            services.registar_entrada(uid, variante.id, Decimal('1.000'), motivo='compra')
            services.eliminar_variante(uid, variante.id)  # arquiva por ter histórico
        if arquivar_produto:
            services.arquivar_produto(uid, produto.id)
        return produto.id, variante.id


def test_get_exige_login(client):
    resposta = client.get('/inventario/variantes/1/movimentos')
    assert resposta.status_code == 302
    assert '/auth/login' in resposta.headers['Location']


def test_get_exige_modulo_activo(app, client, monkeypatch):
    user_id = _criar_utilizador(app, 'modulo_inactivo_mov', False)
    _autenticar(client, user_id)
    monkeypatch.setattr(
        'app.inventario.routes.render_template',
        lambda *args, **kwargs: ('renderizado', 200),
    )
    resposta = client.get('/inventario/variantes/1/movimentos')
    assert resposta.status_code == 403


def test_get_variante_inexistente_devolve_404(app, client, monkeypatch):
    user_id = _criar_utilizador(app, 'mov_inexistente', True)
    _autenticar(client, user_id)
    monkeypatch.setattr(
        'app.inventario.routes.render_template',
        lambda *args, **kwargs: ('renderizado', 200),
    )
    resposta = client.get('/inventario/variantes/999999/movimentos')
    assert resposta.status_code == 404


def test_get_variante_alheia_devolve_404(app, client, monkeypatch):
    uid = _criar_utilizador(app, 'mov_dono', True)
    outro_uid = _criar_utilizador(app, 'mov_alheio', True)
    _, variante_id = _setup_variante(app, outro_uid)
    _autenticar(client, uid)
    monkeypatch.setattr(
        'app.inventario.routes.render_template',
        lambda *args, **kwargs: ('renderizado', 200),
    )
    resposta = client.get(f'/inventario/variantes/{variante_id}/movimentos')
    assert resposta.status_code == 404


def test_get_variante_arquivada_redireciona_com_aviso(app, client):
    uid = _criar_utilizador(app, 'mov_arquivada', True)
    _, variante_id = _setup_variante(app, uid, arquivar_variante=True)
    _autenticar(client, uid)
    resposta = client.get(f'/inventario/variantes/{variante_id}/movimentos', follow_redirects=True)
    assert resposta.status_code == 200
    assert 'Não é possível registar movimentos' in resposta.get_data(as_text=True)


def test_get_produto_inactivo_redireciona_com_aviso(app, client):
    uid = _criar_utilizador(app, 'mov_produto_inactivo', True)
    produto_id, variante_id = _setup_variante(app, uid, arquivar_produto=True)
    _autenticar(client, uid)
    resposta = client.get(f'/inventario/variantes/{variante_id}/movimentos', follow_redirects=True)
    assert resposta.status_code == 200
    assert 'Não é possível registar movimentos' in resposta.get_data(as_text=True)


def test_get_variante_activa_apresenta_formulario(app, client):
    uid = _criar_utilizador(app, 'mov_activa', True)
    _, variante_id = _setup_variante(app, uid)
    _autenticar(client, uid)
    app.config['WTF_CSRF_ENABLED'] = True

    resposta = client.get(f'/inventario/variantes/{variante_id}/movimentos')
    assert resposta.status_code == 200
    assert b'name="csrf_token"' in resposta.data
    assert b'SPZ-000001' in resposta.data
    assert b'Registar movimento' in resposta.data
    assert b'Entrada' in resposta.data
    assert 'Saída'.encode() in resposta.data
    assert b'Ajuste' in resposta.data


def _post_movimento(client, token, variante_id, tipo='entrada', quantidade='2.000',
                   motivo='compra', sentido='', nota='', data_movimento=''):
    dados = {
        'csrf_token': token,
        'tipo': tipo,
        'quantidade': quantidade,
        'motivo': motivo,
        'nota': nota,
    }
    if sentido:
        dados['sentido'] = sentido
    if data_movimento:
        dados['data_movimento'] = data_movimento
    return client.post(f'/inventario/variantes/{variante_id}/movimentos', data=dados)


def test_post_entrada_registra_movimento_e_redireciona(app, client):
    uid = _criar_utilizador(app, 'mov_entrada', True)
    _, variante_id = _setup_variante(app, uid)
    _autenticar(client, uid)
    app.config['WTF_CSRF_ENABLED'] = True
    token = _token_csrf(client)

    resposta = _post_movimento(client, token, variante_id, tipo='entrada', quantidade='2.500', motivo='compra')

    assert resposta.status_code == 302
    assert '/inventario/produtos/' in resposta.headers['Location']
    assert 'variantes' in resposta.headers['Location']
    with app.app_context():
        movimentos = services.listar_movimentos(uid, variante_id)
        assert movimentos['total'] == 1
        assert movimentos['itens'][0].tipo == 'entrada'
        assert movimentos['itens'][0].quantidade == Decimal('2.500')
        assert movimentos['itens'][0].sentido is None
        assert _servicos_stock(uid, variante_id) == Decimal('2.500')


def test_post_saida_registra_movimento_e_reduz_stock(app, client):
    uid = _criar_utilizador(app, 'mov_saida', True)
    _, variante_id = _setup_variante(app, uid)
    services.registar_entrada(uid, variante_id, Decimal('5.000'), motivo='compra')
    _autenticar(client, uid)
    app.config['WTF_CSRF_ENABLED'] = True
    token = _token_csrf(client)

    resposta = _post_movimento(client, token, variante_id, tipo='saida', quantidade='2.000', motivo='venda')

    assert resposta.status_code == 302
    assert '/inventario/produtos/' in resposta.headers['Location']
    assert 'variantes' in resposta.headers['Location']
    with app.app_context():
        movimentos = services.listar_movimentos(uid, variante_id)
        assert movimentos['total'] == 2
        assert movimentos['itens'][0].tipo == 'saida'
        assert _servicos_stock(uid, variante_id) == Decimal('3.000')


def test_post_ajuste_com_sentido_registra_movimento(app, client):
    uid = _criar_utilizador(app, 'mov_ajuste', True)
    _, variante_id = _setup_variante(app, uid)
    _autenticar(client, uid)
    app.config['WTF_CSRF_ENABLED'] = True
    token = _token_csrf(client)

    resposta = _post_movimento(
        client, token, variante_id, tipo='ajuste', quantidade='1.500',
        motivo='contagem', sentido='aumentar',
    )

    assert resposta.status_code == 302
    with app.app_context():
        movimentos = services.listar_movimentos(uid, variante_id)
        assert movimentos['total'] == 1
        assert movimentos['itens'][0].tipo == 'ajuste'
        assert movimentos['itens'][0].sentido == 'aumentar'


def test_post_ajuste_sem_sentido_nao_cria_movimento(app, client):
    uid = _criar_utilizador(app, 'mov_ajuste_sem_sentido', True)
    _, variante_id = _setup_variante(app, uid)
    _autenticar(client, uid)
    app.config['WTF_CSRF_ENABLED'] = True
    token = _token_csrf(client)

    resposta = _post_movimento(
        client, token, variante_id, tipo='ajuste', quantidade='1.000', motivo='contagem', sentido='',
    )

    assert resposta.status_code == 200
    with app.app_context():
        assert services.listar_movimentos(uid, variante_id)['total'] == 0
        assert 'O ajuste exige o sentido aumentar ou diminuir.' in resposta.get_data(as_text=True)


def test_post_quantidade_invalida_nao_cria_movimento(app, client):
    uid = _criar_utilizador(app, 'mov_qtd_invalida', True)
    _, variante_id = _setup_variante(app, uid)
    _autenticar(client, uid)
    app.config['WTF_CSRF_ENABLED'] = True
    token = _token_csrf(client)

    resposta = _post_movimento(client, token, variante_id, quantidade='0', motivo='compra')

    assert resposta.status_code == 200
    with app.app_context():
        assert services.listar_movimentos(uid, variante_id)['total'] == 0


def test_post_saida_maior_que_stock_nao_cria_movimento(app, client):
    uid = _criar_utilizador(app, 'mov_stock_insuficiente', True)
    _, variante_id = _setup_variante(app, uid)
    _autenticar(client, uid)
    app.config['WTF_CSRF_ENABLED'] = True
    token = _token_csrf(client)

    resposta = _post_movimento(client, token, variante_id, tipo='saida', quantidade='999.000', motivo='venda')

    assert resposta.status_code == 200
    with app.app_context():
        assert services.listar_movimentos(uid, variante_id)['total'] == 0
        assert 'A operação deixaria o stock negativo.' in resposta.get_data(as_text=True)


def test_post_sem_csrf_devolve_400(app, client):
    uid = _criar_utilizador(app, 'mov_csrf', True)
    _, variante_id = _setup_variante(app, uid)
    _autenticar(client, uid)
    app.config['WTF_CSRF_ENABLED'] = True

    resposta = client.post(
        f'/inventario/variantes/{variante_id}/movimentos',
        data={'tipo': 'entrada', 'quantidade': '1.000', 'motivo': 'compra'},
    )
    assert resposta.status_code == 400
    with app.app_context():
        assert services.listar_movimentos(uid, variante_id)['total'] == 0


def test_post_produto_inactivo_nao_cria_movimento(app, client):
    uid = _criar_utilizador(app, 'mov_produto_inactivo_post', True)
    with app.app_context():
        produto = services.criar_produto(uid, nome='Produto teste')
        variante = services.criar_variante(uid, produto.id, sku='SPZ-000002')
        # Produto inactivo, variante ainda activa (modelo SQLAlchemy, não o DTO)
        modelo_produto = db.session.get(InventarioProduto, produto.id)
        modelo_produto.ativo = False
        db.session.commit()
    _autenticar(client, uid)
    app.config['WTF_CSRF_ENABLED'] = True
    token = _token_csrf(client)

    resposta = client.post(
        f'/inventario/variantes/{variante.id}/movimentos',
        data={
            'csrf_token': token,
            'tipo': 'entrada',
            'quantidade': '1.000',
            'motivo': 'compra',
        },
    )

    assert resposta.status_code == 302
    with app.app_context():
        movimentos = services.listar_movimentos(uid, variante.id)
        assert movimentos['total'] == 0


def test_rate_limit_post(app, client):
    uid = _criar_utilizador(app, 'mov_rate', True)
    _, variante_id = _setup_variante(app, uid)
    _autenticar(client, uid)
    app.config['WTF_CSRF_ENABLED'] = True
    token = _token_csrf(client)

    respostas = []
    for i in range(11):
        resposta = _post_movimento(client, token, variante_id, tipo='entrada', quantidade='0.001', motivo='compra')
        respostas.append(resposta.status_code)

    # Os primeiros consomem o rate limit; o 11o deve ser 429.
    assert 429 in respostas


def test_variante_arquivada_post_nao_cria_movimento(app, client):
    uid = _criar_utilizador(app, 'mov_arquivada_post', True)
    _, variante_id = _setup_variante(app, uid, arquivar_variante=True)
    _autenticar(client, uid)
    app.config['WTF_CSRF_ENABLED'] = True
    token = _token_csrf(client)

    resposta = _post_movimento(client, token, variante_id, tipo='entrada', quantidade='1.000', motivo='compra')

    assert resposta.status_code == 302  # redireciona com aviso, não chega a chamar serviço
    with app.app_context():
        # O movimento existente (criado para arquivar) permanece, nenhum novo criado
        movimentos = services.listar_movimentos(uid, variante_id)
        assert movimentos['total'] == 1


def test_get_historico_exige_login(client):
    resposta = client.get('/inventario/variantes/1/movimentos/historico')
    assert resposta.status_code == 302
    assert '/auth/login' in resposta.headers['Location']


def test_get_historico_exige_modulo_activo(app, client, monkeypatch):
    user_id = _criar_utilizador(app, 'hist_modulo_inactivo', False)
    _autenticar(client, user_id)
    monkeypatch.setattr(
        'app.inventario.routes.render_template',
        lambda *args, **kwargs: ('renderizado', 200),
    )
    resposta = client.get('/inventario/variantes/1/movimentos/historico')
    assert resposta.status_code == 403


def test_get_historico_variante_inexistente_devolve_404(app, client, monkeypatch):
    user_id = _criar_utilizador(app, 'hist_inexistente', True)
    _autenticar(client, user_id)
    monkeypatch.setattr(
        'app.inventario.routes.render_template',
        lambda *args, **kwargs: ('renderizado', 200),
    )
    resposta = client.get('/inventario/variantes/999999/movimentos/historico')
    assert resposta.status_code == 404


def test_get_historico_variante_alheia_devolve_404(app, client, monkeypatch):
    uid = _criar_utilizador(app, 'hist_dono', True)
    outro_uid = _criar_utilizador(app, 'hist_alheio', True)
    _, variante_id = _setup_variante(app, outro_uid)
    _autenticar(client, uid)
    monkeypatch.setattr(
        'app.inventario.routes.render_template',
        lambda *args, **kwargs: ('renderizado', 200),
    )
    resposta = client.get(f'/inventario/variantes/{variante_id}/movimentos/historico')
    assert resposta.status_code == 404


def _registar_varios_movimentos(app, uid, variante_id):
    agora = datetime.utcnow()
    with app.app_context():
        services.registar_entrada(uid, variante_id, Decimal('2.000'), motivo='compra',
                                  data_movimento=agora - timedelta(days=2))
        services.registar_saida(uid, variante_id, Decimal('1.000'), motivo='venda',
                                data_movimento=agora - timedelta(days=1))
        services.registar_ajuste(uid, variante_id, Decimal('0.500'), sentido='aumentar',
                                 motivo='contagem', data_movimento=agora)


def test_get_historico_apresenta_movimentos_e_stock_atual(app, client):
    uid = _criar_utilizador(app, 'hist_movimentos', True)
    _, variante_id = _setup_variante(app, uid)
    _registar_varios_movimentos(app, uid, variante_id)
    _autenticar(client, uid)

    resposta = client.get(f'/inventario/variantes/{variante_id}/movimentos/historico')
    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert '2 un' in html
    assert '1 un' in html
    assert '0,5 un' in html
    assert '2.000' not in html
    assert '0.500' not in html
    assert 'Compra' in html
    assert 'Venda' in html
    assert 'Contagem' in html
    assert 'Aumentar' in html
    assert 'Stock atual' in html


def test_get_historico_sem_movimentos(app, client):
    uid = _criar_utilizador(app, 'hist_sem_mov', True)
    _, variante_id = _setup_variante(app, uid)
    _autenticar(client, uid)

    resposta = client.get(f'/inventario/variantes/{variante_id}/movimentos/historico')
    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert 'Ainda não há movimentos' in html


def test_get_historico_variante_arquivada(app, client):
    uid = _criar_utilizador(app, 'hist_arquivada', True)
    _, variante_id = _setup_variante(app, uid, arquivar_variante=True)
    _autenticar(client, uid)

    resposta = client.get(f'/inventario/variantes/{variante_id}/movimentos/historico')
    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert 'Histórico de movimentos' in html


def test_get_historico_filtro_tipo(app, client):
    uid = _criar_utilizador(app, 'hist_filtro_tipo', True)
    _, variante_id = _setup_variante(app, uid)
    _registar_varios_movimentos(app, uid, variante_id)
    _autenticar(client, uid)

    resposta = client.get(f'/inventario/variantes/{variante_id}/movimentos/historico?tipo=entrada')
    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert 'Entrada' in html
    # Só deve haver uma linha de movimento na tabela (filtrada por tipo=entrada)
    import re
    linhas = re.findall(r'<tr>', html)
    # 1 linha de cabeçalho + 1 linha de dados = 2
    assert linhas.count('<tr>') == 2


def test_get_historico_filtro_motivo(app, client):
    uid = _criar_utilizador(app, 'hist_filtro_motivo', True)
    _, variante_id = _setup_variante(app, uid)
    _registar_varios_movimentos(app, uid, variante_id)
    _autenticar(client, uid)

    resposta = client.get(f'/inventario/variantes/{variante_id}/movimentos/historico?motivo=venda')
    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert 'Venda' in html
    import re
    linhas = re.findall(r'<tr>', html)
    # 1 linha de cabeçalho + 1 linha de dados = 2
    assert linhas.count('<tr>') == 2


def test_get_historico_filtro_datas(app, client):
    uid = _criar_utilizador(app, 'hist_filtro_data', True)
    _, variante_id = _setup_variante(app, uid)
    agora = datetime.utcnow()
    with app.app_context():
        services.registar_entrada(uid, variante_id, Decimal('1.000'), motivo='compra',
                                  data_movimento=agora - timedelta(days=2))
        services.registar_saida(uid, variante_id, Decimal('1.000'), motivo='venda',
                                data_movimento=agora)
    _autenticar(client, uid)

    de = (agora - timedelta(days=1)).strftime('%Y-%m-%dT%H:%M')
    ate = (agora + timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M')
    resposta = client.get(
        f'/inventario/variantes/{variante_id}/movimentos/historico?data_de={de}&data_ate={ate}'
    )
    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert 'Venda' in html


def test_get_historico_data_invalida(app, client):
    uid = _criar_utilizador(app, 'hist_data_invalida', True)
    _, variante_id = _setup_variante(app, uid)
    _autenticar(client, uid)

    resposta = client.get(f'/inventario/variantes/{variante_id}/movimentos/historico?data_de=abc')
    assert resposta.status_code == 302  # redirect com flash de erro


def test_get_historico_intervalo_invertido(app, client):
    uid = _criar_utilizador(app, 'hist_intervalo_invertido', True)
    _, variante_id = _setup_variante(app, uid)
    agora = datetime.utcnow()
    de = (agora + timedelta(days=2)).strftime('%Y-%m-%dT%H:%M')
    ate = (agora + timedelta(days=1)).strftime('%Y-%m-%dT%H:%M')
    _autenticar(client, uid)

    resposta = client.get(
        f'/inventario/variantes/{variante_id}/movimentos/historico?data_de={de}&data_ate={ate}'
    )
    assert resposta.status_code == 302  # redirect com flash de erro


def test_get_historico_paginacao_preserva_filtros(app, client):
    uid = _criar_utilizador(app, 'hist_paginacao', True)
    _, variante_id = _setup_variante(app, uid)
    agora = datetime.utcnow()
    with app.app_context():
        for i in range(5):
            services.registar_entrada(uid, variante_id, Decimal('1.000'), motivo='compra',
                                      data_movimento=agora + timedelta(minutes=i))
    _autenticar(client, uid)

    resposta = client.get(
        f'/inventario/variantes/{variante_id}/movimentos/historico?tipo=entrada&pagina=1&por_pagina=2'
    )
    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    # Verificar que os filtros estão preservados nos links de paginação
    assert 'tipo=entrada' in html
    assert 'por_pagina=2' in html


def test_get_historico_link_na_listagem_de_variantes(app, client):
    uid = _criar_utilizador(app, 'hist_link_listagem', True)
    _, variante_id = _setup_variante(app, uid)
    _autenticar(client, uid)

    resposta = client.get(f'/inventario/produtos/1/variantes')
    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert 'movimentos/historico' in html


def test_get_historico_produto_arquivado_variante_ativa(app, client):
    uid = _criar_utilizador(app, 'hist_produto_arquivado', True)
    produto_id, variante_id = _setup_variante(app, uid)
    _registar_varios_movimentos(app, uid, variante_id)
    # Arquiva o produto, mantendo a variante ativa
    with app.app_context():
        modelo_produto = db.session.get(InventarioProduto, produto_id)
        modelo_produto.arquivado = True
        db.session.commit()
    _autenticar(client, uid)

    # O histórico ainda deve ser acessível (variante ativa)
    resposta = client.get(f'/inventario/variantes/{variante_id}/movimentos/historico')
    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert 'Histórico de movimentos' in html
    assert 'Compra' in html


def test_listagem_variantes_mostra_registo_movimento_variante_ativa_produto_ativo(app, client):
    uid = _criar_utilizador(app, 'list_registo_ativo', True)
    produto_id, variante_id = _setup_variante(app, uid)
    _autenticar(client, uid)

    resposta = client.get(f'/inventario/produtos/{produto_id}/variantes')
    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    esperado = f'href="/inventario/variantes/{variante_id}/movimentos"'
    assert esperado in html
    assert 'Registar movimento' in html
    assert 'movimentos/historico' in html


def test_listagem_variantes_oculta_registo_movimento_variante_arquivada(app, client):
    uid = _criar_utilizador(app, 'list_registo_arquivada', True)
    produto_id, variante_id = _setup_variante(app, uid, arquivar_variante=True)
    _autenticar(client, uid)

    resposta = client.get(f'/inventario/produtos/{produto_id}/variantes')
    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert 'Registar movimento' not in html
    assert f'movimentos/{variante_id}' not in html
    assert 'movimentos/historico' in html


def test_listagem_variantes_oculta_registo_movimento_produto_inativo(app, client):
    uid = _criar_utilizador(app, 'list_registo_prod_inativo', True)
    with app.app_context():
        produto = services.criar_produto(uid, nome='Produto inativo')
        variante = services.criar_variante(uid, produto.id, sku='SPZ-000003')
        modelo_produto = db.session.get(InventarioProduto, produto.id)
        modelo_produto.ativo = False
        db.session.commit()
    _autenticar(client, uid)

    resposta = client.get(f'/inventario/produtos/{produto.id}/variantes')
    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert 'Registar movimento' not in html
    assert f'movimentos/{variante.id}' not in html
    assert 'movimentos/historico' in html


def test_listagem_variantes_registo_movimento_aponta_para_variante_correta(app, client):
    uid = _criar_utilizador(app, 'list_registo_url', True)
    produto_id, variante_id = _setup_variante(app, uid)
    _autenticar(client, uid)

    resposta = client.get(f'/inventario/produtos/{produto_id}/variantes')
    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    esperado = f'href="/inventario/variantes/{variante_id}/movimentos"'
    assert esperado in html


def _servicos_stock(uid, variante_id):
    return services.obter_stock_variante(uid, variante_id)
