"""Testes da Tarefa 5.2 — criação e edição individual de variantes."""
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
                user_id=utilizador.id,
                modulo_slug='inventario',
                ativo=inventario,
            ))
        db.session.commit()
        return utilizador.id


def _autenticar(client, user_id):
    with client.session_transaction() as sessao:
        sessao['_user_id'] = str(user_id)
        sessao['_fresh'] = True


def _criar_produto_e_variante(app, user_id, sku='SKU-001', tamanho='M', cor='Azul',
                              custo=None, preco=None, produto_id=None):
    with app.app_context():
        if produto_id is None:
            produto = services.criar_produto(user_id, nome='Produto teste')
        else:
            produto = db.session.get(InventarioProduto, produto_id)
        variante = services.criar_variante(
            user_id, produto.id, sku=sku, tamanho=tamanho, cor=cor,
            custo=custo, preco=preco,
        )
        return produto.id, variante.id


# ── Criação ─────────────────────────────────────────────────────────────────

def test_criacao_exige_login(client):
    resposta = client.get('/inventario/produtos/1/variantes/nova')

    assert resposta.status_code == 302
    assert '/auth/login' in resposta.headers['Location']


@pytest.mark.parametrize('estado_modulo', [None, False])
def test_criacao_exige_modulo_activo(app, client, estado_modulo):
    user_id = _criar_utilizador(app, f'criacao_sem_modulo_{estado_modulo}', estado_modulo)
    _autenticar(client, user_id)

    resposta = client.get('/inventario/produtos/1/variantes/nova')

    assert resposta.status_code == 403


def test_criacao_produto_inexistente_devolve_404(app, client):
    user_id = _criar_utilizador(app, 'criacao_produto_inexistente', True)
    _autenticar(client, user_id)

    resposta = client.get('/inventario/produtos/999999/variantes/nova')

    assert resposta.status_code == 404


def test_criacao_produto_alheio_devolve_404(app, client):
    user_id = _criar_utilizador(app, 'criacao_utilizador_a', True)
    outro_id = _criar_utilizador(app, 'criacao_utilizador_b', True)
    produto_id = services.criar_produto(outro_id, nome='Produto alheio').id
    _autenticar(client, user_id)

    resposta = client.get(f'/inventario/produtos/{produto_id}/variantes/nova')

    assert resposta.status_code == 404


def test_criacao_get_renderiza_formulario(app, client):
    user_id = _criar_utilizador(app, 'criacao_get', True)
    produto_id = services.criar_produto(user_id, nome='Produto').id
    _autenticar(client, user_id)

    resposta = client.get(f'/inventario/produtos/{produto_id}/variantes/nova')

    assert resposta.status_code == 200
    assert b'Nova variante' in resposta.data
    assert b'name="sku"' in resposta.data
    assert b'name="tamanho"' in resposta.data
    assert b'name="cor"' in resposta.data
    assert b'name="custo"' in resposta.data
    assert b'name="preco"' in resposta.data
    assert b'name="stock_minimo"' in resposta.data
    assert b'name="unidade"' in resposta.data


def test_criacao_sku_vazio_gera_automaticamente(app, client):
    user_id = _criar_utilizador(app, 'criacao_sku_vazio', True)
    produto_id = services.criar_produto(user_id, nome='Produto').id
    _autenticar(client, user_id)

    resposta = client.post(
        f'/inventario/produtos/{produto_id}/variantes/nova',
        data={
            'sku': '', 'tamanho': 'M', 'cor': 'Azul',
            'custo': '10.0000', 'preco': '20.00',
            'stock_minimo': '1.000', 'unidade': 'un',
        },
    )

    assert resposta.status_code == 302
    variante = services.listar_variantes(user_id, produto_id=produto_id)[0]
    assert variante.sku.startswith('SPZ-')
    assert variante.tamanho == 'M'
    assert variante.cor == 'Azul'
    assert variante.custo == Decimal('10.0000')
    assert variante.preco == Decimal('20.00')
    assert variante.stock_minimo == Decimal('1.000')
    assert variante.unidade == 'un'


def test_criacao_sku_manual_preservado(app, client):
    user_id = _criar_utilizador(app, 'criacao_sku_manual', True)
    produto_id = services.criar_produto(user_id, nome='Produto').id
    _autenticar(client, user_id)

    resposta = client.post(
        f'/inventario/produtos/{produto_id}/variantes/nova',
        data={
            'sku': 'MANUAL-01', 'tamanho': 'L', 'cor': 'Verde',
            'custo': '5.0000', 'preco': '12.50',
            'stock_minimo': '2.000', 'unidade': 'un',
        },
    )

    assert resposta.status_code == 302
    variante = services.listar_variantes(user_id, produto_id=produto_id)[0]
    assert variante.sku == 'MANUAL-01'


def test_criacao_sku_duplicado_rejeitado(app, client):
    user_id = _criar_utilizador(app, 'criacao_sku_duplicado', True)
    produto_id = services.criar_produto(user_id, nome='Produto').id
    services.criar_variante(user_id, produto_id, sku='EXISTENTE', tamanho='M')
    _autenticar(client, user_id)

    resposta = client.post(
        f'/inventario/produtos/{produto_id}/variantes/nova',
        data={
            'sku': 'EXISTENTE', 'tamanho': 'L', 'cor': 'Azul',
            'custo': '10.0000', 'preco': '20.00',
            'stock_minimo': '1.000', 'unidade': 'un',
        },
    )

    assert resposta.status_code == 200
    assert 'Já existe uma variante com este SKU.'.encode() in resposta.data


def test_criacao_combo_duplicada_rejeitada(app, client):
    user_id = _criar_utilizador(app, 'criacao_combo_duplicada', True)
    produto_id = services.criar_produto(user_id, nome='Produto').id
    services.criar_variante(user_id, produto_id, sku='SKU-1', tamanho='M', cor='Azul')
    _autenticar(client, user_id)

    resposta = client.post(
        f'/inventario/produtos/{produto_id}/variantes/nova',
        data={
            'sku': 'SKU-2', 'tamanho': 'M', 'cor': 'Azul',
            'custo': '10.0000', 'preco': '20.00',
            'stock_minimo': '1.000', 'unidade': 'un',
        },
    )

    assert resposta.status_code == 200
    assert 'Já existe uma variante com esta combinação de tamanho e cor.'.encode() in resposta.data


def test_criacao_campos_opcionais_omitidos(app, client):
    user_id = _criar_utilizador(app, 'criacao_opcionais', True)
    produto_id = services.criar_produto(user_id, nome='Produto').id
    _autenticar(client, user_id)

    resposta = client.post(
        f'/inventario/produtos/{produto_id}/variantes/nova',
        data={
            'sku': '', 'tamanho': '', 'cor': '',
            'custo': '', 'preco': '', 'stock_minimo': '', 'unidade': 'un',
        },
    )

    assert resposta.status_code == 302
    variantes = services.listar_variantes(user_id, produto_id=produto_id)
    assert len(variantes) == 1
    variante = variantes[0]
    assert variante.sku.startswith('SPZ-')
    assert variante.tamanho is None
    assert variante.cor is None
    assert variante.custo is None
    assert variante.preco is None
    assert variante.stock_minimo == Decimal('0.000')
    assert variante.unidade == 'un'


# ── Edição ──────────────────────────────────────────────────────────────────

def test_edicao_exige_login(client):
    resposta = client.get('/inventario/variantes/1/editar')

    assert resposta.status_code == 302
    assert '/auth/login' in resposta.headers['Location']


@pytest.mark.parametrize('estado_modulo', [None, False])
def test_edicao_exige_modulo_activo(app, client, estado_modulo):
    user_id = _criar_utilizador(app, f'edicao_sem_modulo_{estado_modulo}', estado_modulo)
    _autenticar(client, user_id)

    resposta = client.get('/inventario/variantes/1/editar')

    assert resposta.status_code == 403


def test_edicao_variante_inexistente_devolve_404(app, client):
    user_id = _criar_utilizador(app, 'edicao_inexistente', True)
    _autenticar(client, user_id)

    resposta = client.get('/inventario/variantes/999999/editar')

    assert resposta.status_code == 404


def test_edicao_variante_alheia_devolve_404(app, client):
    user_id = _criar_utilizador(app, 'edicao_utilizador_a', True)
    outro_id = _criar_utilizador(app, 'edicao_utilizador_b', True)
    _, variante_id = _criar_produto_e_variante(app, outro_id)
    _autenticar(client, user_id)

    resposta_get = client.get(f'/inventario/variantes/{variante_id}/editar')
    resposta_post = client.post(
        f'/inventario/variantes/{variante_id}/editar', data={'sku': 'ALTERADO'},
    )

    assert resposta_get.status_code == 404
    assert resposta_post.status_code == 404


def test_edicao_get_preenche_formulario(app, client):
    user_id = _criar_utilizador(app, 'edicao_get', True)
    produto_id, variante_id = _criar_produto_e_variante(
        app, user_id, sku='SKU-ORIG', tamanho='M', cor='Azul',
    )
    _autenticar(client, user_id)

    resposta = client.get(f'/inventario/variantes/{variante_id}/editar')

    assert resposta.status_code == 200
    assert b'SKU-ORIG' in resposta.data
    assert b'M' in resposta.data
    assert b'Azul' in resposta.data


def test_edicao_actualiza_campos(app, client):
    user_id = _criar_utilizador(app, 'edicao_actualiza', True)
    produto_id, variante_id = _criar_produto_e_variante(
        app, user_id, sku='SKU-ORIG', tamanho='M', cor='Azul',
    )
    _autenticar(client, user_id)

    resposta = client.post(
        f'/inventario/variantes/{variante_id}/editar',
        data={
            'sku': 'SKU-NOVO', 'tamanho': 'L', 'cor': 'Verde',
            'custo': '15.0000', 'preco': '30.00',
            'stock_minimo': '5.000', 'unidade': 'un',
        },
    )

    assert resposta.status_code == 302
    variante = services.obter_produto(user_id, produto_id)  # apenas para verificar produto existe
    variantes = services.listar_variantes(user_id, produto_id=produto_id)
    atualizada = next(v for v in variantes if v.id == variante_id)
    assert atualizada.sku == 'SKU-NOVO'
    assert atualizada.tamanho == 'L'
    assert atualizada.cor == 'Verde'
    assert atualizada.custo == Decimal('15.0000')
    assert atualizada.preco == Decimal('30.00')
    assert atualizada.stock_minimo == Decimal('5.000')


def test_edicao_sku_vazio_preserva_sku_atual(app, client):
    user_id = _criar_utilizador(app, 'edicao_sku_preserva', True)
    produto_id, variante_id = _criar_produto_e_variante(
        app, user_id, sku='SKU-ATUAL', tamanho='M', cor='Azul',
    )
    _autenticar(client, user_id)

    resposta = client.post(
        f'/inventario/variantes/{variante_id}/editar',
        data={
            'sku': '', 'tamanho': 'L', 'cor': 'Verde',
            'custo': '15.0000', 'preco': '30.00',
            'stock_minimo': '5.000', 'unidade': 'un',
        },
    )

    assert resposta.status_code == 302
    variantes = services.listar_variantes(user_id, produto_id=produto_id)
    atualizada = next(v for v in variantes if v.id == variante_id)
    assert atualizada.sku == 'SKU-ATUAL'


def test_edicao_campos_opcionais_omitidos_preservam_valores(app, client):
    user_id = _criar_utilizador(app, 'edicao_preserva', True)
    produto_id, variante_id = _criar_produto_e_variante(
        app, user_id, sku='SKU-PRESERVA', tamanho='M', cor='Azul',
        custo=Decimal('10.0000'), preco=Decimal('20.00'),
    )
    _autenticar(client, user_id)

    # Enviar sku, tamanho, cor (vazia) e unidade; omitir custo, preco, stock_minimo
    resposta = client.post(
        f'/inventario/variantes/{variante_id}/editar',
        data={
            'sku': 'SKU-PRESERVA', 'tamanho': 'L', 'cor': '',
            'unidade': 'un',
        },
    )

    assert resposta.status_code == 302
    variantes = services.listar_variantes(user_id, produto_id=produto_id)
    atualizada = next(v for v in variantes if v.id == variante_id)
    assert atualizada.sku == 'SKU-PRESERVA'
    assert atualizada.tamanho == 'L'
    # cor enviada como vazio → None (filtro _normalizar_texto_vazio)
    assert atualizada.cor is None
    # custo/preço/stock_minimo omitidos → preservados
    assert atualizada.custo == Decimal('10.0000')
    assert atualizada.preco == Decimal('20.00')
    assert atualizada.stock_minimo == Decimal('0.000')


def test_edicao_variante_arquivada_rejeitada(app, client):
    user_id = _criar_utilizador(app, 'edicao_arquivada', True)
    produto_id = services.criar_produto(user_id, nome='Produto').id
    variante_id = services.criar_variante(
        user_id, produto_id, sku='SKU-ARQ', tamanho='M', cor='Azul',
    ).id
    # Arquivar: registar movimento para ter histórico, depois eliminar (arquiva)
    services.registar_entrada(user_id, variante_id, Decimal('5.000'), motivo='compra')
    services.eliminar_variante(user_id, variante_id)
    _autenticar(client, user_id)

    resposta = client.post(
        f'/inventario/variantes/{variante_id}/editar',
        data={'sku': 'SKU-ARQ', 'tamanho': 'M', 'cor': 'Azul'},
    )

    assert resposta.status_code == 200
    assert 'Uma variante arquivada não pode ser editada.'.encode() in resposta.data


# ── CSRF ────────────────────────────────────────────────────────────────────

def test_criacao_sku_spz_menos_de_6_digitos_rejeitado(app, client):
    user_id = _criar_utilizador(app, 'criacao_sku_spz_curto', True)
    produto_id = services.criar_produto(user_id, nome='Produto').id
    _autenticar(client, user_id)

    resposta = client.post(
        f'/inventario/produtos/{produto_id}/variantes/nova',
        data={
            'sku': 'SPZ-123', 'tamanho': 'M', 'cor': 'Azul',
            'custo': '10.0000', 'preco': '20.00',
            'stock_minimo': '1.000', 'unidade': 'un',
        },
    )

    assert resposta.status_code == 200
    assert 'O prefixo reservado SPZ- exige pelo menos seis algarismos.'.encode() in resposta.data


def test_criacao_sku_mais_de_40_caracteres_rejeitado(app, client):
    user_id = _criar_utilizador(app, 'criacao_sku_longo', True)
    produto_id = services.criar_produto(user_id, nome='Produto').id
    _autenticar(client, user_id)

    sku_longo = 'A' * 41
    resposta = client.post(
        f'/inventario/produtos/{produto_id}/variantes/nova',
        data={
            'sku': sku_longo, 'tamanho': 'M', 'cor': 'Azul',
            'custo': '10.0000', 'preco': '20.00',
            'stock_minimo': '1.000', 'unidade': 'un',
        },
    )

    assert resposta.status_code == 200
    assert 'Field cannot be longer than 40 characters.'.encode() in resposta.data


def test_geracao_automatica_sequencial_por_utilizador(app, client):
    user_id = _criar_utilizador(app, 'criacao_sequencial', True)
    produto_id = services.criar_produto(user_id, nome='Produto').id
    _autenticar(client, user_id)

    cliente = client

    resposta1 = cliente.post(
        f'/inventario/produtos/{produto_id}/variantes/nova',
        data={
            'sku': '', 'tamanho': 'M', 'cor': 'Azul',
            'custo': '10.0000', 'preco': '20.00',
            'stock_minimo': '1.000', 'unidade': 'un',
        },
    )
    assert resposta1.status_code == 302

    produto2 = services.criar_produto(user_id, nome='Produto 2')
    resposta2 = cliente.post(
        f'/inventario/produtos/{produto2.id}/variantes/nova',
        data={
            'sku': '', 'tamanho': 'L', 'cor': 'Verde',
            'custo': '10.0000', 'preco': '20.00',
            'stock_minimo': '1.000', 'unidade': 'un',
        },
    )
    assert resposta2.status_code == 302

    variantes = services.listar_variantes(user_id)
    skus = sorted(v.sku for v in variantes)
    assert skus == ['SPZ-000001', 'SPZ-000002']


def test_post_criacao_exige_csrf(app, client):
    user_id = _criar_utilizador(app, 'csrf_criacao', True)
    produto_id = services.criar_produto(user_id, nome='Produto').id
    _autenticar(client, user_id)
    app.config['WTF_CSRF_ENABLED'] = True

    resposta = client.post(
        f'/inventario/produtos/{produto_id}/variantes/nova',
        data={'sku': 'SKU-TEST', 'tamanho': 'M'},
    )

    assert resposta.status_code == 400


def test_post_edicao_exige_csrf(app, client):
    user_id = _criar_utilizador(app, 'csrf_edicao', True)
    _, variante_id = _criar_produto_e_variante(app, user_id)
    _autenticar(client, user_id)
    app.config['WTF_CSRF_ENABLED'] = True

    resposta = client.post(
        f'/inventario/variantes/{variante_id}/editar',
        data={'sku': 'SKU-ALTERADO'},
    )

    assert resposta.status_code == 400


# ── Lote ───────────────────────────────────────────────────────────────────


def _dados_lote(tamanhos, cores, custo=None, preco=None, stock_minimo=None, unidade='un'):
    data = {}
    for i, t in enumerate(tamanhos):
        data[f'tamanhos-{i}'] = t
    for i, c in enumerate(cores):
        data[f'cores-{i}'] = c
    if custo is not None:
        data['custo'] = str(custo)
    if preco is not None:
        data['preco'] = str(preco)
    if stock_minimo is not None:
        data['stock_minimo'] = str(stock_minimo)
    data['unidade'] = unidade
    return data


def test_lote_exige_login(client):
    resposta = client.get('/inventario/produtos/1/variantes/lote')
    assert resposta.status_code == 302


@pytest.mark.parametrize('estado_modulo', [None, False])
def test_lote_exige_modulo_activo(app, client, estado_modulo):
    user_id = _criar_utilizador(app, f'lote_sem_modulo_{estado_modulo}', estado_modulo)
    _autenticar(client, user_id)

    resposta = client.get('/inventario/produtos/1/variantes/lote')

    assert resposta.status_code == 403


def test_lote_produto_inexistente_devolve_404(app, client):
    user_id = _criar_utilizador(app, 'lote_produto_inexistente', True)
    _autenticar(client, user_id)

    resposta = client.get('/inventario/produtos/999999/variantes/lote')

    assert resposta.status_code == 404


def test_lote_produto_alheio_devolve_404(app, client):
    user_id = _criar_utilizador(app, 'lote_utilizador_a', True)
    outro_id = _criar_utilizador(app, 'lote_utilizador_b', True)
    produto_id = services.criar_produto(outro_id, nome='Produto alheio').id
    _autenticar(client, user_id)

    resposta = client.get(f'/inventario/produtos/{produto_id}/variantes/lote')

    assert resposta.status_code == 404


def test_lote_get_renderiza_formulario(app, client):
    user_id = _criar_utilizador(app, 'lote_get', True)
    produto_id = services.criar_produto(user_id, nome='Produto lote').id
    _autenticar(client, user_id)

    resposta = client.get(f'/inventario/produtos/{produto_id}/variantes/lote')

    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True).lower()
    assert 'variantes em lote' in html
    assert 'tamanho' in html
    assert 'cor' in html
    assert 'custo' in html
    assert 'preço' in html


def test_lote_tamanhos_e_cores(app, client):
    user_id = _criar_utilizador(app, 'lote_tc', True)
    produto_id = services.criar_produto(user_id, nome='Produto lote').id
    _autenticar(client, user_id)

    resposta = client.post(
        f'/inventario/produtos/{produto_id}/variantes/lote',
        data=_dados_lote(['M', 'L'], ['Azul', 'Verde']),
    )

    assert resposta.status_code == 302
    variantes = services.listar_variantes(user_id, produto_id=produto_id)
    assert len(variantes) == 4
    skus = sorted(v.sku for v in variantes)
    assert skus == ['SPZ-000001', 'SPZ-000002', 'SPZ-000003', 'SPZ-000004']
    combinacoes = {(v.tamanho, v.cor) for v in variantes}
    assert combinacoes == {('M', 'Azul'), ('M', 'Verde'), ('L', 'Azul'), ('L', 'Verde')}
    assert all(v.unidade == 'un' for v in variantes)


def test_lote_apenas_tamanhos(app, client):
    user_id = _criar_utilizador(app, 'lote_apenas_tamanhos', True)
    produto_id = services.criar_produto(user_id, nome='Produto lote').id
    _autenticar(client, user_id)

    resposta = client.post(
        f'/inventario/produtos/{produto_id}/variantes/lote',
        data=_dados_lote(['M', 'L'], []),
    )

    assert resposta.status_code == 302
    variantes = services.listar_variantes(user_id, produto_id=produto_id)
    assert len(variantes) == 2
    assert all(v.cor is None for v in variantes)
    assert {v.tamanho for v in variantes} == {'M', 'L'}


def test_lote_apenas_cores(app, client):
    user_id = _criar_utilizador(app, 'lote_apenas_cores', True)
    produto_id = services.criar_produto(user_id, nome='Produto lote').id
    _autenticar(client, user_id)

    resposta = client.post(
        f'/inventario/produtos/{produto_id}/variantes/lote',
        data=_dados_lote([], ['Azul', 'Verde']),
    )

    assert resposta.status_code == 302
    variantes = services.listar_variantes(user_id, produto_id=produto_id)
    assert len(variantes) == 2
    assert all(v.tamanho is None for v in variantes)
    assert {v.cor for v in variantes} == {'Azul', 'Verde'}


def test_lote_ambos_eixos_vazios(app, client):
    user_id = _criar_utilizador(app, 'lote_ambos_vazios', True)
    produto_id = services.criar_produto(user_id, nome='Produto lote').id
    _autenticar(client, user_id)

    resposta = client.post(
        f'/inventario/produtos/{produto_id}/variantes/lote',
        data=_dados_lote([], []),
    )

    assert resposta.status_code == 302
    variantes = services.listar_variantes(user_id, produto_id=produto_id)
    assert len(variantes) == 1
    assert variantes[0].tamanho is None
    assert variantes[0].cor is None


def test_lote_limite_10_valores_por_eixo(app, client):
    user_id = _criar_utilizador(app, 'lote_limite', True)
    produto_id = services.criar_produto(user_id, nome='Produto lote').id
    _autenticar(client, user_id)

    data = _dados_lote([f'T{i}' for i in range(11)], [])

    resposta = client.post(
        f'/inventario/produtos/{produto_id}/variantes/lote',
        data=data,
    )

    assert resposta.status_code == 200
    assert 'Cada eixo pode ter no máximo 10 valores.'.encode() in resposta.data
    variantes = services.listar_variantes(user_id, produto_id=produto_id)
    assert len(variantes) == 0


def test_lote_combinacoes_maximas_100(app, client):
    user_id = _criar_utilizador(app, 'lote_100', True)
    produto_id = services.criar_produto(user_id, nome='Produto lote').id
    _autenticar(client, user_id)

    data = _dados_lote(
        [f'T{i:02d}' for i in range(10)],
        [f'C{i:02d}' for i in range(10)],
    )

    resposta = client.post(
        f'/inventario/produtos/{produto_id}/variantes/lote',
        data=data,
    )

    assert resposta.status_code == 302
    variantes = services.listar_variantes(user_id, produto_id=produto_id)
    assert len(variantes) == 100


def test_lote_valores_duplicados_rejeitados(app, client):
    user_id = _criar_utilizador(app, 'lote_dup', True)
    produto_id = services.criar_produto(user_id, nome='Produto lote').id
    _autenticar(client, user_id)

    resposta = client.post(
        f'/inventario/produtos/{produto_id}/variantes/lote',
        data=_dados_lote(['M', 'M'], ['Azul']),
    )

    assert resposta.status_code == 200
    assert 'As listas do lote não podem conter valores duplicados.'.encode() in resposta.data
    variantes = services.listar_variantes(user_id, produto_id=produto_id)
    assert len(variantes) == 0


def test_lote_campos_comuns_app_dos_a_todas(app, client):
    user_id = _criar_utilizador(app, 'lote_campos', True)
    produto_id = services.criar_produto(user_id, nome='Produto lote').id
    _autenticar(client, user_id)

    resposta = client.post(
        f'/inventario/produtos/{produto_id}/variantes/lote',
        data=_dados_lote(['M'], ['Azul'],
                         custo=Decimal('10.0000'), preco=Decimal('20.00'),
                         stock_minimo=Decimal('5.000'), unidade='kg'),
    )

    assert resposta.status_code == 302
    variantes = services.listar_variantes(user_id, produto_id=produto_id)
    assert len(variantes) == 1
    v = variantes[0]
    assert v.custo == Decimal('10.0000')
    assert v.preco == Decimal('20.00')
    assert v.stock_minimo == Decimal('5.000')
    assert v.unidade == 'kg'


def test_lote_rollback_em_falha(app, client):
    user_id = _criar_utilizador(app, 'lote_rollback', True)
    produto_id = services.criar_produto(user_id, nome='Produto lote').id
    services.criar_variante(user_id, produto_id, sku='SKU-EXIST', tamanho='M', cor='Azul')
    _autenticar(client, user_id)

    # Lote inclui uma combinação já existente → falha atómica, nada é criado
    resposta = client.post(
        f'/inventario/produtos/{produto_id}/variantes/lote',
        data=_dados_lote(['M'], ['Azul', 'Verde']),
    )

    assert resposta.status_code == 200
    assert 'Já existe uma variante com esta combinação de tamanho e cor.'.encode() in resposta.data
    variantes = services.listar_variantes(user_id, produto_id=produto_id)
    assert len(variantes) == 1
    assert variantes[0].sku == 'SKU-EXIST'


def test_lote_sku_sequencial_por_utilizador(app, client):
    user_id = _criar_utilizador(app, 'lote_seq', True)
    produto1_id = services.criar_produto(user_id, nome='Produto 1').id
    produto2_id = services.criar_produto(user_id, nome='Produto 2').id
    _autenticar(client, user_id)

    client.post(
        f'/inventario/produtos/{produto1_id}/variantes/lote',
        data=_dados_lote(['M'], ['Azul']),
    )
    client.post(
        f'/inventario/produtos/{produto2_id}/variantes/lote',
        data=_dados_lote(['L'], ['Verde']),
    )

    variantes = services.listar_variantes(user_id)
    skus = sorted(v.sku for v in variantes)
    assert skus == ['SPZ-000001', 'SPZ-000002']


def test_post_lote_exige_csrf(app, client):
    user_id = _criar_utilizador(app, 'lote_csrf', True)
    produto_id = services.criar_produto(user_id, nome='Produto lote').id
    _autenticar(client, user_id)
    app.config['WTF_CSRF_ENABLED'] = True

    resposta = client.post(
        f'/inventario/produtos/{produto_id}/variantes/lote',
        data=_dados_lote(['M'], ['Azul']),
    )

    assert resposta.status_code == 400


def _criar_movimento(app, user_id, variante_id, tipo='entrada', quantidade='1', motivo='compra'):
    with app.app_context():
        db.session.add(InventarioMovimento(
            user_id=user_id, variante_id=variante_id, tipo=tipo,
            quantidade=quantidade, motivo=motivo,
        ))
        db.session.commit()


# ── Arquivar / Reactivar ───────────────────────────────────────────────────


def test_arquivar_exige_login(client):
    resposta = client.post('/inventario/variantes/1/arquivar')
    assert resposta.status_code == 302


def test_reactivar_exige_login(client):
    resposta = client.post('/inventario/variantes/1/reactivar')
    assert resposta.status_code == 302


@pytest.mark.parametrize('estado_modulo', [None, False])
def test_arquivar_exige_modulo_activo(app, client, estado_modulo):
    user_id = _criar_utilizador(app, f'arquivar_sem_modulo_{estado_modulo}', estado_modulo)
    produto_id = services.criar_produto(user_id, nome='Produto').id
    _, variante_id = _criar_produto_e_variante(app, user_id, produto_id=produto_id)
    _autenticar(client, user_id)

    resposta = client.post(f'/inventario/variantes/{variante_id}/arquivar')

    assert resposta.status_code == 403


@pytest.mark.parametrize('estado_modulo', [None, False])
def test_reactivar_exige_modulo_activo(app, client, estado_modulo):
    user_id = _criar_utilizador(app, f'reativar_sem_modulo_{estado_modulo}', estado_modulo)
    produto_id = services.criar_produto(user_id, nome='Produto').id
    _, variante_id = _criar_produto_e_variante(app, user_id, produto_id=produto_id)
    _autenticar(client, user_id)

    resposta = client.post(f'/inventario/variantes/{variante_id}/reactivar')

    assert resposta.status_code == 403


def test_arquivar_variante_inexistente_devolve_404(app, client):
    user_id = _criar_utilizador(app, 'arquivar_inexistente', True)
    _autenticar(client, user_id)

    resposta = client.post('/inventario/variantes/999999/arquivar')

    assert resposta.status_code == 404


def test_reactivar_variante_inexistente_devolve_404(app, client):
    user_id = _criar_utilizador(app, 'reactivar_inexistente', True)
    _autenticar(client, user_id)

    resposta = client.post('/inventario/variantes/999999/reactivar')

    assert resposta.status_code == 404


def test_arquivar_variante_alheia_devolve_404(app, client):
    user_id = _criar_utilizador(app, 'arquivar_alheio_a', True)
    outro_id = _criar_utilizador(app, 'arquivar_alheio_b', True)
    produto_id = services.criar_produto(outro_id, nome='Produto alheio').id
    _, variante_id = _criar_produto_e_variante(app, outro_id, produto_id=produto_id)
    _autenticar(client, user_id)

    resposta = client.post(f'/inventario/variantes/{variante_id}/arquivar')

    assert resposta.status_code == 404


def test_reactivar_variante_alheia_devolve_404(app, client):
    user_id = _criar_utilizador(app, 'reactivar_alheio_a', True)
    outro_id = _criar_utilizador(app, 'reactivar_alheio_b', True)
    produto_id = services.criar_produto(outro_id, nome='Produto alheio').id
    _, variante_id = _criar_produto_e_variante(app, outro_id, produto_id=produto_id)
    _autenticar(client, user_id)

    resposta = client.post(f'/inventario/variantes/{variante_id}/reactivar')

    assert resposta.status_code == 404


def test_arquivar_rejeita_get(app, client):
    user_id = _criar_utilizador(app, 'arquivar_get', True)
    produto_id = services.criar_produto(user_id, nome='Produto').id
    _, variante_id = _criar_produto_e_variante(app, user_id, produto_id=produto_id)
    _autenticar(client, user_id)

    resposta = client.get(f'/inventario/variantes/{variante_id}/arquivar')

    assert resposta.status_code == 405


def test_reactivar_rejeita_get(app, client):
    user_id = _criar_utilizador(app, 'reactivar_get', True)
    produto_id = services.criar_produto(user_id, nome='Produto').id
    _, variante_id = _criar_produto_e_variante(app, user_id, produto_id=produto_id)
    _autenticar(client, user_id)

    resposta = client.get(f'/inventario/variantes/{variante_id}/reactivar')

    assert resposta.status_code == 405


def test_post_arquivar_exige_csrf(app, client):
    user_id = _criar_utilizador(app, 'arquivar_csrf', True)
    produto_id = services.criar_produto(user_id, nome='Produto').id
    _, variante_id = _criar_produto_e_variante(app, user_id, produto_id=produto_id)
    _autenticar(client, user_id)
    app.config['WTF_CSRF_ENABLED'] = True

    resposta = client.post(f'/inventario/variantes/{variante_id}/arquivar')

    assert resposta.status_code == 400


def test_post_reactivar_exige_csrf(app, client):
    user_id = _criar_utilizador(app, 'reactivar_csrf', True)
    produto_id = services.criar_produto(user_id, nome='Produto').id
    _, variante_id = _criar_produto_e_variante(app, user_id, produto_id=produto_id)
    _autenticar(client, user_id)
    app.config['WTF_CSRF_ENABLED'] = True

    resposta = client.post(f'/inventario/variantes/{variante_id}/reactivar')

    assert resposta.status_code == 400


def test_arquivar_variante_sem_movimentos_elimina(app, client):
    user_id = _criar_utilizador(app, 'arquivar_sem_mov', True)
    produto_id = services.criar_produto(user_id, nome='Produto').id
    _, variante_id = _criar_produto_e_variante(app, user_id, produto_id=produto_id)
    _autenticar(client, user_id)

    resposta = client.post(
        f'/inventario/variantes/{variante_id}/arquivar', follow_redirects=True,
    )

    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert 'Variante eliminada.' in html
    variantes = services.listar_variantes(user_id, produto_id=produto_id, incluir_arquivadas=True)
    assert len(variantes) == 0


def test_arquivar_variante_com_movimentos_arquiva_e_preserva_historico(app, client):
    user_id = _criar_utilizador(app, 'arquivar_com_mov', True)
    produto_id = services.criar_produto(user_id, nome='Produto').id
    _, variante_id = _criar_produto_e_variante(app, user_id, produto_id=produto_id)
    _criar_movimento(app, user_id, variante_id)
    _autenticar(client, user_id)

    resposta = client.post(
        f'/inventario/variantes/{variante_id}/arquivar', follow_redirects=True,
    )

    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert 'Variante arquivada.' in html
    assert 'histórico de movimentos foi preservado' in html
    variantes = services.listar_variantes(user_id, produto_id=produto_id, incluir_arquivadas=True)
    assert len(variantes) == 1
    assert variantes[0].arquivada is True
    assert variantes[0].ativo is False
    # histórico preservado: movimento ainda existe na BD
    with app.app_context():
        count = db.session.query(InventarioMovimento).filter_by(
            user_id=user_id, variante_id=variante_id
        ).count()
        assert count >= 1


def test_reactivar_variante_arquivada(app, client):
    user_id = _criar_utilizador(app, 'reactivar_arquivada', True)
    produto_id = services.criar_produto(user_id, nome='Produto').id
    _, variante_id = _criar_produto_e_variante(app, user_id, produto_id=produto_id)
    _criar_movimento(app, user_id, variante_id)  # com movimentos → arquiva, não elimina
    services.eliminar_variante(user_id, variante_id)  # arquiva
    _autenticar(client, user_id)

    resposta = client.post(
        f'/inventario/variantes/{variante_id}/reactivar', follow_redirects=True,
    )

    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert 'Variante reactivada.' in html
    variantes = services.listar_variantes(user_id, produto_id=produto_id, incluir_arquivadas=True)
    assert len(variantes) == 1
    assert variantes[0].arquivada is False
    assert variantes[0].ativo is True


def test_reactivar_bloqueado_se_produto_arquivado(app, client):
    user_id = _criar_utilizador(app, 'reactivar_produto_arquivado', True)
    produto_id = services.criar_produto(user_id, nome='Produto').id
    _, variante_id = _criar_produto_e_variante(app, user_id, produto_id=produto_id)
    _criar_movimento(app, user_id, variante_id)  # com movimentos → arquiva, não elimina
    # primeiro arquivar a variante (com movimentos → fica arquivada), ainda com produto activo
    services.eliminar_variante(user_id, variante_id)
    # só depois arquivar o produto
    with app.app_context():
        produto = db.session.get(InventarioProduto, produto_id)
        produto.arquivado = True
        produto.ativo = False
        db.session.commit()

    _autenticar(client, user_id)

    resposta = client.post(
        f'/inventario/variantes/{variante_id}/reactivar', follow_redirects=True,
    )

    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert 'Só é possível reactivar variantes de um produto activo.' in html
    variantes = services.listar_variantes(user_id, produto_id=produto_id, incluir_arquivadas=True)
    assert variantes[0].arquivada is True

def test_listagem_apresenta_acoes_arquivar_reactivar(app, client):
    user_id = _criar_utilizador(app, 'listagem_acoes', True)
    produto_id = services.criar_produto(user_id, nome='Produto').id
    _, variante_id = _criar_produto_e_variante(app, user_id, produto_id=produto_id)
    _criar_movimento(app, user_id, variante_id)  # com movimentos → arquiva, não elimina
    _autenticar(client, user_id)

    # Variante ativa → mostra "Editar" e "Arquivar"
    resposta = client.get(f'/inventario/produtos/{produto_id}/variantes')
    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True).lower()
    assert 'editar' in html
    assert 'arquivar' in html
    assert 'reactivar' not in html

    # Arquivar a variante (com movimentos → fica arquivada)
    client.post(f'/inventario/variantes/{variante_id}/arquivar')

    # Variante arquivada → mostra "Reactivar" em vez de "Editar"/"Arquivar"
    resposta2 = client.get(f'/inventario/produtos/{produto_id}/variantes')
    assert resposta2.status_code == 200
    html2 = resposta2.get_data(as_text=True).lower()
    assert 'reactivar' in html2
