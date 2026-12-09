from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from app import create_app, db
from app.auth.models import User
from app.inventario import services
from app.inventario.models import (
    InventarioCategoria, InventarioMovimento, InventarioProduto,
    InventarioSkuSequencia, InventarioVariante,
)


@pytest.fixture
def contexto():
    app = create_app('testing')
    with app.app_context():
        db.create_all()
        utilizador = User(username='servicos', email='servicos@example.test', password_hash='x')
        outro = User(username='servicos2', email='servicos2@example.test', password_hash='x')
        db.session.add_all([utilizador, outro])
        db.session.commit()
        yield app, utilizador.id, outro.id
        db.session.remove()
        db.drop_all()


def _produto(uid, nome='Produto', **kwargs):
    return services.criar_produto(uid, nome=nome, **kwargs)


def test_categorias_criar_listar_alterar_eliminar_e_isolamento(contexto):
    _, uid, outro_uid = contexto
    categoria = services.criar_categoria(uid, '  Roupa  ')
    assert categoria.nome == 'Roupa'
    assert [c.nome for c in services.listar_categorias(uid)] == ['Roupa']
    assert services.listar_categorias(outro_uid) == []
    alterada = services.alterar_categoria(uid, categoria.id, 'Vestuário')
    assert alterada.nome == 'Vestuário'
    with pytest.raises(services.NaoEncontrado):
        services.alterar_categoria(outro_uid, categoria.id, 'Alheia')
    services.eliminar_categoria(uid, categoria.id)
    assert services.listar_categorias(uid) == []


def test_categoria_valida_nome_e_duplicacao(contexto):
    _, uid, outro_uid = contexto
    services.criar_categoria(uid, 'A')
    with pytest.raises(services.ValidacaoInventario):
        services.criar_categoria(uid, ' A ')
    assert services.criar_categoria(outro_uid, 'A').nome == 'A'
    with pytest.raises(services.ValidacaoInventario):
        services.criar_categoria(uid, '   ')
    area = services.criar_categoria(uid, 'área')
    with pytest.raises(services.ValidacaoInventario):
        services.criar_categoria(uid, 'ÁREA')
    assert services.alterar_categoria(uid, area.id, 'Atelier').nome == 'Atelier'


def test_categoria_com_produtos_nao_pode_ser_eliminada(contexto):
    _, uid, _ = contexto
    categoria = services.criar_categoria(uid, 'A')
    _produto(uid, categoria_id=categoria.id)
    with pytest.raises(services.RecursoEmUso):
        services.eliminar_categoria(uid, categoria.id)


def test_produtos_edicao_listagem_referencias_e_precos(contexto):
    _, uid, outro_uid = contexto
    categoria = services.criar_categoria(uid, 'A')
    p = _produto(uid, categoria_id=categoria.id, custo_padrao=Decimal('2.1234'), preco_padrao=Decimal('9.99'))
    assert services.listar_produtos(uid)[0].id == p.id
    assert services.listar_produtos(outro_uid) == []
    editado = services.editar_produto(uid, p.id, nome='Novo', custo_padrao='3.0000')
    assert editado.nome == 'Novo' and editado.custo_padrao == Decimal('3.0000')
    with pytest.raises(services.NaoEncontrado):
        services.editar_produto(outro_uid, p.id, nome='Fora')
    with pytest.raises(services.NaoEncontrado):
        services.editar_produto(uid, p.id, categoria_id=99999)
    with pytest.raises(services.ValidacaoInventario):
        services.editar_produto(uid, p.id, preco_padrao=-1)


def test_variante_sku_automatico_manual_normalizado_e_sequencia(contexto):
    _, uid, _ = contexto
    p = _produto(uid)
    v1 = services.criar_variante(uid, p.id, sku=None)
    assert v1.sku == 'SPZ-000001'
    v2 = services.criar_variante(uid, p.id, sku='manual-azul', tamanho='M')
    assert v2.sku == 'MANUAL-AZUL'
    v3 = services.criar_variante(uid, p.id, sku='spz-000010', cor='azul')
    assert v3.sku == 'SPZ-000010'
    with contexto[0].app_context():
        assert db.session.get(InventarioSkuSequencia, uid).proximo_numero == 11
    assert services.criar_variante(uid, p.id, sku=None, tamanho='G').sku == 'SPZ-000011'
    with pytest.raises(services.ValidacaoInventario):
        services.criar_variante(uid, p.id, sku='spz-000002')
    with pytest.raises(services.ValidacaoInventario):
        services.criar_variante(uid, p.id, sku='SPZ-000000')
    with pytest.raises(services.ValidacaoInventario):
        services.criar_variante(uid, p.id, sku='spz-abc')


def test_sku_manual_unico_por_utilizador(contexto):
    _, uid, outro_uid = contexto
    p1, p2 = _produto(uid), _produto(outro_uid)
    services.criar_variante(uid, p1.id, sku='abc-1')
    assert services.criar_variante(outro_uid, p2.id, sku='ABC-1').sku == 'ABC-1'
    with pytest.raises(services.ValidacaoInventario):
        services.criar_variante(uid, p1.id, sku='ABC-1')


@pytest.mark.parametrize(('tamanho', 'cor'), [('M', 'azul'), ('M', None), (None, 'azul'), (None, None)])
def test_combinacoes_tamanho_cor_unicas_em_servico(contexto, tamanho, cor):
    _, uid, _ = contexto
    p = _produto(uid)
    services.criar_variante(uid, p.id, sku='A', tamanho=tamanho, cor=cor)
    with pytest.raises(services.ValidacaoInventario):
        services.criar_variante(uid, p.id, sku='B', tamanho=tamanho, cor=cor)


def test_lote_de_variantes_cartesiano_e_rollback_total(contexto):
    app, uid, _ = contexto
    p = _produto(uid)
    variantes = services.criar_variantes_lote(uid, p.id, tamanhos=['P', 'M', 'G'], cores=['azul', 'branco'])
    assert len(variantes) == 6
    assert [v.sku for v in variantes] == [f'SPZ-{n:06d}' for n in range(1, 7)]
    with pytest.raises(services.ValidacaoInventario):
        services.criar_variantes_lote(uid, p.id, tamanhos=['P', 'M'], cores=['azul', 'azul'])
    with app.app_context():
        assert db.session.query(InventarioVariante).count() == 6
        assert db.session.get(InventarioSkuSequencia, uid).proximo_numero == 7


def test_erro_a_meio_do_lote_reverte_variantes_e_sequencia(contexto):
    app, uid, _ = contexto
    p = _produto(uid)
    services.criar_variante(uid, p.id, sku=None, tamanho='M', cor='azul')
    with pytest.raises(services.ValidacaoInventario):
        services.criar_variantes_lote(uid, p.id, tamanhos=['P', 'M'], cores=['azul'])
    with app.app_context():
        variantes = db.session.query(InventarioVariante).filter_by(produto_id=p.id).all()
        assert [(v.tamanho, v.cor, v.sku) for v in variantes] == [('M', 'azul', 'SPZ-000001')]
        assert db.session.get(InventarioSkuSequencia, uid).proximo_numero == 2


def test_eliminar_sku_nao_reutiliza_numero(contexto):
    app, uid, _ = contexto
    p = _produto(uid)
    primeira = services.criar_variante(uid, p.id, sku=None)
    services.eliminar_variante(uid, primeira.id)
    segunda = services.criar_variante(uid, p.id, sku=None)
    assert segunda.sku == 'SPZ-000002'
    with app.app_context():
        assert db.session.get(InventarioSkuSequencia, uid).proximo_numero == 3


def test_listagem_de_variantes_e_reactivacao_exige_produto_activo(contexto):
    _, uid, _ = contexto
    p = _produto(uid)
    v = services.criar_variante(uid, p.id, sku=None)
    assert [item.id for item in services.listar_variantes(uid, p.id)] == [v.id]
    services.arquivar_produto(uid, p.id)
    with pytest.raises(services.ValidacaoInventario):
        services.reactivar_variante(uid, v.id)


def test_editar_variante_validacoes_e_valor_efectivo(contexto):
    _, uid, _ = contexto
    p = _produto(uid, custo_padrao=Decimal('1.2345'), preco_padrao=Decimal('8.50'))
    v = services.criar_variante(uid, p.id, sku=None, custo=Decimal('2.0001'))
    assert services.custo_efectivo(uid, v.id) == services.ValorEfectivo(Decimal('2.0001'), 'variante')
    assert services.preco_efectivo(uid, v.id) == services.ValorEfectivo(Decimal('8.50'), 'produto')
    services.editar_variante(uid, v.id, preco=Decimal('9.00'))
    assert services.preco_efectivo(uid, v.id) == services.ValorEfectivo(Decimal('9.00'), 'variante')
    with pytest.raises(services.ValidacaoInventario):
        services.editar_variante(uid, v.id, stock_minimo=-1)
    with pytest.raises(services.ValidacaoInventario):
        services.editar_variante(uid, v.id, stock_minimo=None)
    with pytest.raises(services.ValidacaoInventario):
        services.editar_variante(uid, v.id, custo=1.25)


def test_stock_entradas_saidas_ajustes_e_estados(contexto):
    _, uid, _ = contexto
    p = _produto(uid)
    v = services.criar_variante(uid, p.id, sku=None, stock_minimo=Decimal('2.000'))
    services.registar_entrada(uid, v.id, Decimal('5.125'), motivo='compra')
    services.registar_saida(uid, v.id, Decimal('1.000'), motivo='venda')
    services.registar_ajuste(uid, v.id, Decimal('0.500'), sentido='diminuir', motivo='contagem')
    assert services.obter_stock_variante(uid, v.id) == Decimal('3.625')
    assert services.obter_estado_stock(uid, v.id) == 'normal'
    services.registar_saida(uid, v.id, Decimal('1.625'), motivo='venda')
    assert services.obter_stock_variante(uid, v.id) == Decimal('2.000')
    assert services.obter_estado_stock(uid, v.id) == 'stock_baixo'
    services.registar_ajuste(uid, v.id, Decimal('2.000'), sentido='diminuir', motivo='perda')
    assert services.obter_stock_variante(uid, v.id) == Decimal('0.000')
    assert services.obter_estado_stock(uid, v.id) == 'esgotado'


@pytest.mark.parametrize('kwargs', [
    {'quantidade': 0, 'motivo': 'compra'},
    {'quantidade': Decimal('-1'), 'motivo': 'compra'},
    {'quantidade': Decimal('1'), 'motivo': 'invalid'},
])
def test_movimentos_validam_dados_e_nao_deixam_stock_negativo(contexto, kwargs):
    app, uid, _ = contexto
    v = services.criar_variante(uid, _produto(uid).id, sku=None)
    with pytest.raises(services.ValidacaoInventario):
        services.registar_entrada(uid, v.id, **kwargs)
    with pytest.raises(services.StockInsuficiente):
        services.registar_saida(uid, v.id, Decimal('0.001'), motivo='venda')
    with app.app_context():
        assert db.session.query(InventarioMovimento).count() == 0


def test_ajuste_exige_sentido_e_historico_e_imutavel(contexto):
    app, uid, _ = contexto
    v = services.criar_variante(uid, _produto(uid).id, sku=None)
    with pytest.raises(services.ValidacaoInventario):
        services.registar_ajuste(uid, v.id, Decimal('1'), sentido=None, motivo='contagem')
    movimento = services.registar_ajuste(uid, v.id, Decimal('1'), sentido='aumentar', motivo='contagem')
    with pytest.raises(services.MovimentoImutavel):
        services.editar_movimento(uid, movimento.id, nota='alterar')
    with pytest.raises(services.MovimentoImutavel):
        services.eliminar_movimento(uid, movimento.id)
    with app.app_context():
        assert db.session.get(InventarioMovimento, movimento.id) is not None


def test_agregacoes_em_lote_preservam_decimal_sem_dupla_escala(contexto):
    _, uid, _ = contexto
    p = _produto(uid)
    v1 = services.criar_variante(uid, p.id, sku=None)
    v2 = services.criar_variante(uid, p.id, sku=None, tamanho='M')
    services.registar_entrada(uid, v1.id, Decimal('1.125'), motivo='compra')
    services.registar_ajuste(uid, v1.id, Decimal('0.001'), sentido='aumentar', motivo='contagem')
    services.registar_entrada(uid, v2.id, Decimal('2.500'), motivo='producao')
    assert services.obter_stock_variante(uid, v1.id) == Decimal('1.126')
    assert services.obter_stock_produto(uid, p.id) == Decimal('3.626')
    mapa = services.obter_stocks_variantes(uid, [v1.id, v2.id])
    assert mapa == {v1.id: Decimal('1.126'), v2.id: Decimal('2.500')}
    assert services.obter_stocks_produtos(uid, [p.id]) == {p.id: Decimal('3.626')}
    assert services.listar_stock_baixo(uid) == []
    assert services.listar_esgotadas(uid) == []


def test_listas_de_stock_baixo_e_esgotado(contexto):
    _, uid, _ = contexto
    p = _produto(uid)
    baixo = services.criar_variante(uid, p.id, sku=None, tamanho='M', stock_minimo=Decimal('2'))
    esgotado = services.criar_variante(uid, p.id, sku=None, tamanho='G', stock_minimo=Decimal('1'))
    services.registar_entrada(uid, baixo.id, Decimal('1.500'), motivo='producao')
    lista_baixo = services.listar_stock_baixo(uid)
    lista_esgotado = services.listar_esgotadas(uid)
    assert [(item.variante.id, item.stock) for item in lista_baixo] == [(baixo.id, Decimal('1.500'))]
    assert [(item.variante.id, item.stock) for item in lista_esgotado] == [(esgotado.id, Decimal('0.000'))]


def test_arquivamento_eliminacao_e_reactivacao(contexto):
    app, uid, _ = contexto
    p = _produto(uid)
    v1 = services.criar_variante(uid, p.id, sku=None)
    v2 = services.criar_variante(uid, p.id, sku=None, tamanho='M')
    services.registar_entrada(uid, v1.id, Decimal('1'), motivo='producao')
    resultado = services.eliminar_variante(uid, v1.id)
    assert resultado.arquivado
    services.eliminar_variante(uid, v2.id)
    with app.app_context():
        assert db.session.get(InventarioVariante, v2.id) is None
    arquivado = services.eliminar_produto(uid, p.id)
    assert arquivado == services.ResultadoEliminacao(False, True, p.id)
    with app.app_context():
        assert not db.session.get(InventarioVariante, v1.id).ativo
    services.reactivar_produto(uid, p.id)
    with app.app_context():
        produto = db.session.get(InventarioProduto, p.id)
        variante = db.session.get(InventarioVariante, v1.id)
        assert produto.ativo and not produto.arquivado
        assert not variante.ativo and variante.arquivada
    services.reactivar_variante(uid, v1.id)
    with app.app_context():
        assert db.session.get(InventarioVariante, v1.id).ativo


def test_produto_sem_historico_apaga_variantes_sem_historico(contexto):
    app, uid, _ = contexto
    p = _produto(uid)
    v = services.criar_variante(uid, p.id, sku=None)
    services.eliminar_produto(uid, p.id)
    with app.app_context():
        assert db.session.get(InventarioProduto, p.id) is None
        assert db.session.get(InventarioVariante, v.id) is None


def test_stock_isolado_por_utilizador(contexto):
    _, uid, outro_uid = contexto
    p = _produto(uid)
    v = services.criar_variante(uid, p.id, sku=None)
    with pytest.raises(services.NaoEncontrado):
        services.obter_stock_variante(outro_uid, v.id)


def test_saida_concorrente_serializa_e_consulta_saldo_actualizado(tmp_path, monkeypatch):
    from config import TestingConfig, config

    class ConfigFicheiro(TestingConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'inventario-concorrencia.db'}"

    monkeypatch.setitem(config, 'testing', ConfigFicheiro)
    app = create_app('testing')
    with app.app_context():
        db.create_all()
        u = User(username='corrida', email='corrida@example.test', password_hash='x')
        db.session.add(u); db.session.commit()
        uid = u.id
        p = services.criar_produto(uid, nome='Concorrência')
        v = services.criar_variante(uid, p.id, sku=None)
        vid = v.id
        services.registar_entrada(uid, vid, Decimal('1.000'), motivo='compra')
        engine = db.engine
    monkeypatch.setattr(services, '_esperar_antes_da_consulta_stock', lambda: __import__('time').sleep(0.1))

    def sair():
        with app.app_context():
            try:
                services.registar_saida(uid, vid, Decimal('0.700'), motivo='venda')
                return 'ok'
            except services.StockInsuficiente:
                return 'insuficiente'

    with ThreadPoolExecutor(max_workers=2) as pool:
        resultados = list(pool.map(lambda _: sair(), range(2)))
    assert sorted(resultados) == ['insuficiente', 'ok']
    with app.app_context():
        assert services.obter_stock_variante(uid, vid) == Decimal('0.300')
        assert db.session.query(InventarioMovimento).filter_by(tipo='saida').count() == 1
    engine.dispose()


def test_sku_automatico_concorrente_nao_duplica(tmp_path, monkeypatch):
    from config import TestingConfig, config

    class ConfigFicheiro(TestingConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'inventario-sku-concorrencia.db'}"

    monkeypatch.setitem(config, 'testing', ConfigFicheiro)
    app = create_app('testing')
    with app.app_context():
        db.create_all()
        u = User(username='sku-corrida', email='sku-corrida@example.test', password_hash='x')
        db.session.add(u); db.session.commit()
        uid = u.id
        p = services.criar_produto(uid, nome='Concorrência SKU')
        produto_id = p.id

    def criar(tamanho):
        with app.app_context():
            return services.criar_variante(uid, produto_id, sku=None, tamanho=tamanho).sku

    with ThreadPoolExecutor(max_workers=2) as pool:
        skus = list(pool.map(criar, ['P', 'M']))
    assert sorted(skus) == ['SPZ-000001', 'SPZ-000002']
    with app.app_context():
        assert db.session.get(InventarioSkuSequencia, uid).proximo_numero == 3
        db.engine.dispose()


def test_timeout_sqlite_principal_vira_conflito_de_concorrencia(tmp_path, monkeypatch):
    from config import TestingConfig, config

    class ConfigFicheiro(TestingConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'inventario-bloqueio.db'}"

    monkeypatch.setitem(config, 'testing', ConfigFicheiro)
    app = create_app('testing')
    with app.app_context():
        db.create_all()
        u = User(username='bloqueio', email='bloqueio@example.test', password_hash='x')
        db.session.add(u); db.session.commit()
        uid = u.id
        from app.tasks.models import obter_engine
        engine_tarefas = obter_engine('sqlite:///:memory:')
        assert engine_tarefas is not db.engine
        assert app.config['SQLALCHEMY_ENGINE_OPTIONS']['connect_args']['timeout'] == 5
        with engine_tarefas.connect() as ligacao_tarefas:
            assert ligacao_tarefas.exec_driver_sql('PRAGMA foreign_keys').scalar() == 1
            assert ligacao_tarefas.exec_driver_sql('PRAGMA busy_timeout').scalar() == 5000
        ligacao = db.engine.connect()
        assert ligacao.exec_driver_sql('PRAGMA busy_timeout').scalar() == 5000
        ligacao.exec_driver_sql('BEGIN IMMEDIATE')
        with pytest.raises(services.ConflitoConcorrencia):
            services.criar_categoria(uid, 'Bloqueada')
        ligacao.rollback()
        ligacao.close()
        assert db.session.query(InventarioCategoria).count() == 0
        db.engine.dispose()
