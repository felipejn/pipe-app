"""Testes da Tarefa 5.1 — listagem de variantes por produto."""
from decimal import Decimal

import pytest
from sqlalchemy import event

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


def test_listagem_variantes_exige_login(client):
    resposta = client.get('/inventario/produtos/1/variantes')

    assert resposta.status_code == 302
    assert '/auth/login' in resposta.headers['Location']


@pytest.mark.parametrize('estado_modulo', [None, False])
def test_listagem_variantes_exige_modulo_activo(app, client, estado_modulo):
    user_id = _criar_utilizador(app, f'sem_modulo_variantes_{estado_modulo}', estado_modulo)
    _autenticar(client, user_id)

    resposta = client.get('/inventario/produtos/1/variantes')

    assert resposta.status_code == 403


def test_listagem_variantes_produto_inexistente_devolve_404(app, client):
    user_id = _criar_utilizador(app, 'variantes_produto_inexistente', True)
    _autenticar(client, user_id)

    resposta = client.get('/inventario/produtos/999999/variantes')

    assert resposta.status_code == 404


def test_listagem_variantes_produto_alheio_devolve_404(app, client):
    user_id = _criar_utilizador(app, 'variantes_utilizador_a', True)
    outro_id = _criar_utilizador(app, 'variantes_utilizador_b', True)
    produto = services.criar_produto(outro_id, nome='Produto alheio')
    _autenticar(client, user_id)

    resposta = client.get(f'/inventario/produtos/{produto.id}/variantes')

    assert resposta.status_code == 404


def test_listagem_variantes_sem_variantes_mostra_estado_vazio(app, client):
    user_id = _criar_utilizador(app, 'variantes_sem_variantes', True)
    produto = services.criar_produto(user_id, nome='Produto sem variantes')
    _autenticar(client, user_id)

    resposta = client.get(f'/inventario/produtos/{produto.id}/variantes')

    assert resposta.status_code == 200
    assert 'Ainda não há variantes.'.encode() in resposta.data
    assert b'Gerir variantes' not in resposta.data


def test_listagem_variantes_apresenta_dados(app, client):
    user_id = _criar_utilizador(app, 'variantes_apresenta', True)
    produto = services.criar_produto(
        user_id, nome='T-shirt',
        custo_padrao=Decimal('5.0000'), preco_padrao=Decimal('12.00'),
    )
    v1 = services.criar_variante(
        user_id, produto.id, sku='SKU-001', tamanho='M', cor='Azul',
        custo=Decimal('6.0000'), preco=Decimal('15.00'),
    )
    v2 = services.criar_variante(
        user_id, produto.id, sku='SKU-002', tamanho='L', cor='Verde',
        stock_minimo=Decimal('2.000'),
    )
    _autenticar(client, user_id)

    resposta = client.get(f'/inventario/produtos/{produto.id}/variantes')

    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert 'SKU-001' in html
    assert 'SKU-002' in html
    assert 'M' in html
    assert 'L' in html
    assert 'Azul' in html
    assert 'Verde' in html
    assert 'un' in html
    # v1 tem custo/preço próprios (formatação PT-PT)
    assert '6,0000' in html
    assert '15,00' in html
    assert 'Próprio' in html
    # v2 herda do produto
    assert '5,0000' in html
    assert '12,00' in html
    assert 'Herdado' in html
    assert b'Gerir variantes' not in resposta.data


def test_listagem_variantes_estado_activos_e_arquivados(app, client):
    user_id = _criar_utilizador(app, 'variantes_estado', True)
    produto = services.criar_produto(user_id, nome='Produto estado')
    activo = services.criar_variante(user_id, produto.id, sku='V-ATIVO', tamanho='M')
    arquivado = services.criar_variante(user_id, produto.id, sku='V-ARQ', tamanho='L')
    services.eliminar_variante(user_id, arquivado.id)  # tem histórico vazio -> eliminado, não arquivado
    # para testar arquivado, cria um movimento primeiro
    v_arquivar = services.criar_variante(user_id, produto.id, sku='V-ARQ2', tamanho='XL')
    services.registar_entrada(user_id, v_arquivar.id, Decimal('5.000'), motivo='compra')
    services.eliminar_variante(user_id, v_arquivar.id)  # com histórico -> arquivada
    _autenticar(client, user_id)

    todos = client.get(f'/inventario/produtos/{produto.id}/variantes')
    activos = client.get(f'/inventario/produtos/{produto.id}/variantes?estado=activos')
    arquivados = client.get(f'/inventario/produtos/{produto.id}/variantes?estado=arquivados')

    assert todos.status_code == 200
    assert activos.status_code == 200
    assert arquivados.status_code == 200

    html_todos = todos.get_data(as_text=True)
    assert 'V-ATIVO' in html_todos
    assert 'V-ARQ2' in html_todos

    html_activos = activos.get_data(as_text=True)
    assert 'V-ATIVO' in html_activos
    assert 'V-ARQ2' not in html_activos

    html_arquivados = arquivados.get_data(as_text=True)
    assert 'V-ARQ2' in html_arquivados
    assert 'V-ATIVO' not in html_arquivados


def test_listagem_variantes_estado_invalido_devolve_400(app, client):
    user_id = _criar_utilizador(app, 'variantes_estado_invalido', True)
    produto = services.criar_produto(user_id, nome='Produto')
    _autenticar(client, user_id)

    resposta = client.get(f'/inventario/produtos/{produto.id}/variantes?estado=invalido')

    assert resposta.status_code == 400


def test_listagem_variantes_isolamento_por_utilizador(app, client):
    user_id = _criar_utilizador(app, 'variantes_isolamento_a', True)
    outro_id = _criar_utilizador(app, 'variantes_isolamento_b', True)
    produto = services.criar_produto(user_id, nome='Produto A')
    services.criar_variante(user_id, produto.id, sku='V-A', tamanho='M')
    produto_b = services.criar_produto(outro_id, nome='Produto B')
    services.criar_variante(outro_id, produto_b.id, sku='V-B', tamanho='L')
    _autenticar(client, user_id)

    resposta = client.get(f'/inventario/produtos/{produto.id}/variantes')

    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert 'V-A' in html
    assert 'V-B' not in html


def test_listagem_variantes_stock_esgotado_baixo_normal(app, client):
    user_id = _criar_utilizador(app, 'variantes_stock', True)
    produto = services.criar_produto(user_id, nome='Produto stock')
    v_esgotado = services.criar_variante(user_id, produto.id, sku='V-ESG', tamanho='S', stock_minimo=Decimal('1.000'))
    v_baixo = services.criar_variante(user_id, produto.id, sku='V-BAIXO', tamanho='M', stock_minimo=Decimal('3.000'))
    v_normal = services.criar_variante(user_id, produto.id, sku='V-NORMAL', tamanho='L', stock_minimo=Decimal('1.000'))

    services.registar_entrada(user_id, v_baixo.id, Decimal('2.000'), motivo='compra')
    services.registar_entrada(user_id, v_normal.id, Decimal('5.000'), motivo='compra')
    _autenticar(client, user_id)

    resposta = client.get(f'/inventario/produtos/{produto.id}/variantes')
    html = resposta.get_data(as_text=True)

    assert 'Esgotado' in html
    assert 'Stock Baixo' in html
    assert 'Normal' in html


def test_listagem_variantes_origem_custo_e_preco(app, client):
    user_id = _criar_utilizador(app, 'variantes_origem', True)
    produto = services.criar_produto(
        user_id, nome='Produto origem',
        custo_padrao=Decimal('4.0000'), preco_padrao=Decimal('9.00'),
    )
    v_proprio = services.criar_variante(
        user_id, produto.id, sku='V-PROP', tamanho='M',
        custo=Decimal('7.0000'), preco=Decimal('11.00'),
    )
    v_herdado = services.criar_variante(
        user_id, produto.id, sku='V-HERD', tamanho='L',
    )
    v_nenhum = services.criar_produto(user_id, nome='Produto nenhum')
    v_nenhum_var = services.criar_variante(user_id, v_nenhum.id, sku='V-NEN', tamanho='XL')
    _autenticar(client, user_id)

    resposta = client.get(f'/inventario/produtos/{produto.id}/variantes')
    html = resposta.get_data(as_text=True)

    assert 'Próprio' in html
    assert 'Herdado' in html
    # produto sem custo/preço padrão → não definido
    resposta_nenhum = client.get(f'/inventario/produtos/{v_nenhum.id}/variantes')
    html_nenhum = resposta_nenhum.get_data(as_text=True)
    assert 'Não definido' in html_nenhum


def test_listagem_variantes_apresenta_ligacoes_editar_arquivar(app, client):
    user_id = _criar_utilizador(app, 'variantes_ligacoes', True)
    produto = services.criar_produto(user_id, nome='Produto')
    services.criar_variante(user_id, produto.id, sku='V-X', tamanho='M')
    _autenticar(client, user_id)

    resposta = client.get(f'/inventario/produtos/{produto.id}/variantes')

    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True).lower()
    # edição já implementada (Tarefa 5.2)
    assert 'editar' in html
    # arquivo/reactivação já implementados (Tarefa 5.5): variante ativa → arquivar
    assert 'arquivar' in html
    assert 'reactivar' not in html
    # apenas a ligação ao produto e ao detalhe
    assert 'voltar ao produto' in html


# ── Stock mínimo zero ──────────────────────────────────────────────────────


def test_listagem_variantes_stock_minimo_zero(app, client):
    user_id = _criar_utilizador(app, 'variantes_stock_minimo_zero', True)
    produto = services.criar_produto(user_id, nome='Produto stock min zero')
    # stock_minimo=0, stock=1 → normal (1 > 0)
    v_normal = services.criar_variante(
        user_id, produto.id, sku='V-NZ-NORMAL', tamanho='M',
        stock_minimo=Decimal('0.000'),
    )
    services.registar_entrada(user_id, v_normal.id, Decimal('1.000'), motivo='compra')
    # stock_minimo=0, stock=0 → esgotado
    v_esgotado = services.criar_variante(
        user_id, produto.id, sku='V-NZ-ESG', tamanho='L',
        stock_minimo=Decimal('0.000'),
    )
    _autenticar(client, user_id)

    resposta = client.get(f'/inventario/produtos/{produto.id}/variantes')
    html = resposta.get_data(as_text=True)

    assert 'Normal' in html
    assert 'Esgotado' in html


# ── Precisão decimal e formatação ──────────────────────────────────────────


def test_listagem_variantes_formatacao_decimal(app, client):
    user_id = _criar_utilizador(app, 'variantes_format_decimal', True)
    produto = services.criar_produto(user_id, nome='Produto formato')
    v1 = services.criar_variante(
        user_id, produto.id, sku='V-F-0', tamanho='S',
        custo=Decimal('0'), preco=Decimal('0'), stock_minimo=Decimal('0'),
    )
    v2 = services.criar_variante(
        user_id, produto.id, sku='V-F-12_5', tamanho='M',
        custo=Decimal('12.5'), preco=Decimal('12.5'),
    )
    v3 = services.criar_variante(
        user_id, produto.id, sku='V-F-1234', tamanho='L',
        custo=Decimal('1234.5678'), preco=Decimal('1234.56'),
    )
    # v1 fica com stock 0 (sem entrada registada)
    services.registar_entrada(user_id, v2.id, Decimal('12.5'), motivo='compra')
    services.registar_entrada(user_id, v3.id, Decimal('1234.567'), motivo='compra')
    _autenticar(client, user_id)

    resposta = client.get(f'/inventario/produtos/{produto.id}/variantes')
    html = resposta.get_data(as_text=True)

    # Quantidades em PT-PT, sem zeros decimais supérfluos
    assert '0 un' in html
    assert '12,5 un' in html
    assert '1234,567 un' in html
    assert '12.500' not in html
    # Custo com 4 casas fixas e vírgula decimal
    assert '0,0000' in html
    assert '12,5000' in html
    assert '1234,5678' in html
    # Preço com 2 casas fixas e vírgula decimal
    assert '0,00' in html
    assert '12,50' in html
    assert '1234,56' in html


# ── Ausência de consultas N+1 ─────────────────────────────────────────────


def _contar_queries(app, fn):
    """Executa fn dentro do contexto da app e devolve o número de queries SQL."""
    contador = 0

    def antes(conn, cursor, statement, parameters, context, executemany):
        nonlocal contador
        contador += 1

    with app.app_context():
        event.listen(db.engine, 'before_cursor_execute', antes)
        try:
            fn()
        finally:
            event.remove(db.engine, 'before_cursor_execute', antes)
    return contador


@pytest.mark.parametrize('num_variantes', [1, 10, 50])
def test_listagem_variantes_sem_n_plus_one(app, client, num_variantes):
    user_id = _criar_utilizador(app, f'sem_nplus1_{num_variantes}', True)
    produto = services.criar_produto(user_id, nome='Produto N+1')
    for i in range(num_variantes):
        services.criar_variante(
            user_id, produto.id, sku=f'V-NP1-{i:03d}', tamanho=f'T{i:03d}',
        )

    def listagem():
        with app.test_client() as c:
            _autenticar(c, user_id)
            c.get(f'/inventario/produtos/{produto.id}/variantes')

    queries = _contar_queries(app, listagem)

    # Deve ser um número fixo e independente da quantidade de variantes:
    # produto + variantes + stocks (em lote) + validações internas.
    assert queries <= 8, f'Esperado <= 8 queries para {num_variantes} variantes, obteve {queries}'


def test_listagem_variantes_num_queries_constante(app, client):
    """O número de queries não cresce com o número de variantes."""
    user_id = _criar_utilizador(app, 'queries_constantes', True)

    def listagem_com(n):
        produto = services.criar_produto(user_id, nome=f'Produto queries {n}')
        for i in range(n):
            services.criar_variante(
                user_id, produto.id, sku=f'V-QC-{n}-{i:03d}', tamanho=f'Q{n}-{i:03d}',
            )

        def fn():
            with app.test_client() as c:
                _autenticar(c, user_id)
                c.get(f'/inventario/produtos/{produto.id}/variantes')

        return _contar_queries(app, fn)

    q1 = listagem_com(1)
    q10 = listagem_com(10)
    q50 = listagem_com(50)

    assert q1 == q10 == q50, f'Queries não constantes: 1={q1}, 10={q10}, 50={q50}'
    assert q1 <= 8, f'Esperado <= 8 queries, obteve {q1}'


def test_listagem_variantes_arquivada_apresenta_stock_custo_preco(app, client):
    user_id = _criar_utilizador(app, 'variantes_arquivada_dados', True)
    produto = services.criar_produto(
        user_id, nome='Produto arquivada dados',
        custo_padrao=Decimal('5.0000'), preco_padrao=Decimal('12.00'),
    )
    v_arquivar = services.criar_variante(
        user_id, produto.id, sku='V-ARQ-DADOS', tamanho='XL',
        custo=Decimal('7.0000'), preco=Decimal('15.00'),
    )
    services.registar_entrada(user_id, v_arquivar.id, Decimal('5.000'), motivo='compra')
    services.eliminar_variante(user_id, v_arquivar.id)  # com histórico → arquivada
    _autenticar(client, user_id)

    resposta = client.get(f'/inventario/produtos/{produto.id}/variantes')
    html = resposta.get_data(as_text=True)

    assert 'V-ARQ-DADOS' in html
    assert '5 un' in html  # stock (sem casas supérfluas)
    assert '7,0000' in html  # custo próprio
    assert '15,00' in html  # preço próprio
    assert 'Próprio' in html
    assert 'Reactivar' in html
