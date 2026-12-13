from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from app import create_app, db
from app.auth.models import User
from app.inventario import services
from app.inventario.models import InventarioMovimento, InventarioProduto, InventarioVariante


@pytest.fixture
def contexto():
    app = create_app('testing')
    with app.app_context():
        db.create_all()
        utilizador = User(username='movimentos', email='movimentos@example.test', password_hash='x')
        outro = User(username='movimentos2', email='movimentos2@example.test', password_hash='x')
        db.session.add_all([utilizador, outro])
        db.session.commit()
        yield app, utilizador.id, outro.id
        db.session.remove()
        db.drop_all()


def _variante(uid, produto_id, sku=None, tamanho=None):
    return services.criar_variante(
        uid, produto_id, sku=sku, tamanho=tamanho, stock_minimo=Decimal('0')
    )


def test_listar_movimentos_por_variante_e_isolamento(contexto):
    _, uid, outro_uid = contexto
    p = services.criar_produto(uid, nome='Produto')
    v = _variante(uid, p.id, sku='SPZ-000001')
    p2 = services.criar_produto(outro_uid, nome='Produto alheio')
    v2 = _variante(outro_uid, p2.id, sku='SPZ-000002')

    agora = datetime.utcnow()
    services.registar_entrada(uid, v.id, Decimal('2.000'), motivo='compra',
                              data_movimento=agora - timedelta(days=2))
    services.registar_saida(uid, v.id, Decimal('1.000'), motivo='venda',
                            data_movimento=agora - timedelta(days=1))
    services.registar_entrada(outro_uid, v2.id, Decimal('5.000'), motivo='compra',
                              data_movimento=agora)

    resultado = services.listar_movimentos(uid, v.id)
    assert resultado['total'] == 2
    assert [m.tipo for m in resultado['itens']] == ['saida', 'entrada']
    assert all(m.variante_id == v.id for m in resultado['itens'])

    # Isolamento: utilizador alheio não vê movimentos da variante
    resultado_outro = services.listar_movimentos(outro_uid, v2.id)
    assert resultado_outro['total'] == 1
    assert resultado_outro['itens'][0].variante_id == v2.id


def test_listar_movimentos_variante_inexistente_e_alheia(contexto):
    _, uid, outro_uid = contexto
    p = services.criar_produto(uid, nome='Produto')
    v = _variante(uid, p.id, sku='SPZ-000001')

    with pytest.raises(services.NaoEncontrado):
        services.listar_movimentos(uid, 999999)

    p2 = services.criar_produto(outro_uid, nome='Produto alheio')
    v2 = _variante(outro_uid, p2.id, sku='SPZ-000002')
    with pytest.raises(services.NaoEncontrado):
        services.listar_movimentos(uid, v2.id)


def test_listar_movimentos_variante_arquivada(contexto):
    _, uid, _ = contexto
    p = services.criar_produto(uid, nome='Produto')
    v = _variante(uid, p.id, sku='SPZ-000001')
    services.registar_entrada(uid, v.id, Decimal('1.000'), motivo='compra')

    resultado = services.eliminar_variante(uid, v.id)
    assert resultado.arquivado

    # Variante arquivada ainda permite consultar o histórico
    resultado = services.listar_movimentos(uid, v.id)
    assert resultado['total'] == 1
    assert resultado['itens'][0].tipo == 'entrada'


def test_listar_movimentos_sem_historico(contexto):
    _, uid, _ = contexto
    p = services.criar_produto(uid, nome='Produto')
    v = _variante(uid, p.id, sku='SPZ-000001')

    resultado = services.listar_movimentos(uid, v.id)
    assert resultado['total'] == 0
    assert resultado['itens'] == []
    assert resultado['pagina'] == 1
    assert resultado['por_pagina'] == 25
    assert resultado['total_paginas'] == 0


def test_listar_movimentos_filtro_tipo(contexto):
    _, uid, _ = contexto
    p = services.criar_produto(uid, nome='Produto')
    v = _variante(uid, p.id, sku='SPZ-000001')
    agora = datetime.utcnow()
    services.registar_entrada(uid, v.id, Decimal('1.000'), motivo='compra',
                              data_movimento=agora)
    services.registar_saida(uid, v.id, Decimal('0.500'), motivo='venda',
                            data_movimento=agora + timedelta(days=1))
    services.registar_ajuste(uid, v.id, Decimal('0.250'), sentido='aumentar',
                             motivo='contagem', data_movimento=agora + timedelta(days=2))

    resultado = services.listar_movimentos(uid, v.id, tipo='entrada')
    assert resultado['total'] == 1
    assert resultado['itens'][0].tipo == 'entrada'

    resultado = services.listar_movimentos(uid, v.id, tipo='ajuste')
    assert resultado['total'] == 1
    assert resultado['itens'][0].sentido == 'aumentar'

    resultado = services.listar_movimentos(uid, v.id, tipo='saida')
    assert resultado['total'] == 1
    assert resultado['itens'][0].tipo == 'saida'


def test_listar_movimentos_filtro_motivo(contexto):
    _, uid, _ = contexto
    p = services.criar_produto(uid, nome='Produto')
    v = _variante(uid, p.id, sku='SPZ-000001')
    agora = datetime.utcnow()
    services.registar_entrada(uid, v.id, Decimal('1.000'), motivo='compra',
                              data_movimento=agora)
    services.registar_entrada(uid, v.id, Decimal('2.000'), motivo='producao',
                              data_movimento=agora + timedelta(days=1))
    services.registar_saida(uid, v.id, Decimal('0.500'), motivo='venda',
                            data_movimento=agora + timedelta(days=2))

    resultado = services.listar_movimentos(uid, v.id, motivo='compra')
    assert resultado['total'] == 1
    assert resultado['itens'][0].motivo == 'compra'

    resultado = services.listar_movimentos(uid, v.id, motivo='venda')
    assert resultado['total'] == 1

    resultado = services.listar_movimentos(uid, v.id, motivo='producao')
    assert resultado['total'] == 1


def test_listar_movimentos_filtro_tipo_e_motivo(contexto):
    _, uid, _ = contexto
    p = services.criar_produto(uid, nome='Produto')
    v = _variante(uid, p.id, sku='SPZ-000001')
    agora = datetime.utcnow()
    services.registar_entrada(uid, v.id, Decimal('1.000'), motivo='compra',
                              data_movimento=agora)
    services.registar_entrada(uid, v.id, Decimal('2.000'), motivo='compra',
                              data_movimento=agora + timedelta(days=1))
    services.registar_saida(uid, v.id, Decimal('0.500'), motivo='venda',
                            data_movimento=agora + timedelta(days=2))

    resultado = services.listar_movimentos(uid, v.id, tipo='entrada', motivo='compra')
    assert resultado['total'] == 2

    resultado = services.listar_movimentos(uid, v.id, tipo='saida', motivo='compra')
    assert resultado['total'] == 0


def test_listar_movimentos_filtro_datas_limites_inclusivos(contexto):
    _, uid, _ = contexto
    p = services.criar_produto(uid, nome='Produto')
    v = _variante(uid, p.id, sku='SPZ-000001')
    base = datetime(2026, 12, 1, 10, 0, 0)
    services.registar_entrada(uid, v.id, Decimal('1.000'), motivo='compra',
                              data_movimento=base)
    services.registar_entrada(uid, v.id, Decimal('2.000'), motivo='compra',
                              data_movimento=base + timedelta(days=1))
    services.registar_entrada(uid, v.id, Decimal('3.000'), motivo='compra',
                              data_movimento=base + timedelta(days=2))

    # Limite inferior inclusivo
    resultado = services.listar_movimentos(uid, v.id, data_de=base.isoformat())
    assert resultado['total'] == 3

    # Limite superior inclusivo
    resultado = services.listar_movimentos(uid, v.id, data_ate=base.isoformat())
    assert resultado['total'] == 1

    # Intervalo fechado
    resultado = services.listar_movimentos(
        uid, v.id, data_de=base.isoformat(), data_ate=(base + timedelta(days=1)).isoformat()
    )
    assert resultado['total'] == 2


def test_listar_movimentos_rejeita_data_de_maior_que_data_ate(contexto):
    _, uid, _ = contexto
    p = services.criar_produto(uid, nome='Produto')
    v = _variante(uid, p.id, sku='SPZ-000001')
    base = datetime(2026, 12, 1, 10, 0, 0)

    with pytest.raises(services.ValidacaoInventario):
        services.listar_movimentos(
            uid, v.id,
            data_de=(base + timedelta(days=2)).isoformat(),
            data_ate=base.isoformat(),
        )


def test_listar_movimentos_ordem_deterministica(contexto):
    _, uid, _ = contexto
    p = services.criar_produto(uid, nome='Produto')
    v = _variante(uid, p.id, sku='SPZ-000001')
    base = datetime(2026, 12, 1, 10, 0, 0)
    services.registar_entrada(uid, v.id, Decimal('1.000'), motivo='compra',
                              data_movimento=base)
    services.registar_entrada(uid, v.id, Decimal('2.000'), motivo='compra',
                              data_movimento=base + timedelta(days=1))
    services.registar_entrada(uid, v.id, Decimal('3.000'), motivo='compra',
                              data_movimento=base + timedelta(days=2))

    resultado = services.listar_movimentos(uid, v.id)
    datas = [m.data_movimento for m in resultado['itens']]
    assert datas == sorted(datas, reverse=True)


def test_listar_movimentos_paginacao_primeira_e_ultima(contexto):
    _, uid, _ = contexto
    p = services.criar_produto(uid, nome='Produto')
    v = _variante(uid, p.id, sku='SPZ-000001')
    base = datetime(2026, 12, 1, 10, 0, 0)
    for i in range(7):
        services.registar_entrada(uid, v.id, Decimal('1.000'), motivo='compra',
                                  data_movimento=base + timedelta(days=i))

    resultado = services.listar_movimentos(uid, v.id, pagina=1, por_pagina=3)
    assert resultado['total'] == 7
    assert resultado['pagina'] == 1
    assert resultado['por_pagina'] == 3
    assert resultado['total_paginas'] == 3
    assert len(resultado['itens']) == 3

    resultado = services.listar_movimentos(uid, v.id, pagina=3, por_pagina=3)
    assert resultado['pagina'] == 3
    assert len(resultado['itens']) == 1


def test_listar_movimentos_pagina_fora_do_intervalo_devolve_vazia(contexto):
    _, uid, _ = contexto
    p = services.criar_produto(uid, nome='Produto')
    v = _variante(uid, p.id, sku='SPZ-000001')
    services.registar_entrada(uid, v.id, Decimal('1.000'), motivo='compra')

    resultado = services.listar_movimentos(uid, v.id, pagina=2, por_pagina=1)
    assert resultado['total'] == 1
    assert resultado['total_paginas'] == 1
    assert resultado['pagina'] == 2
    assert resultado['itens'] == []


def test_listar_movimentos_por_pagina_limitado_a_100(contexto):
    _, uid, _ = contexto
    p = services.criar_produto(uid, nome='Produto')
    v = _variante(uid, p.id, sku='SPZ-000001')
    base = datetime(2026, 12, 1, 10, 0, 0)
    for i in range(5):
        services.registar_entrada(uid, v.id, Decimal('1.000'), motivo='compra',
                                  data_movimento=base + timedelta(days=i))

    resultado = services.listar_movimentos(uid, v.id, por_pagina=200)
    assert resultado['por_pagina'] == 100
    assert resultado['total'] == 5
    assert len(resultado['itens']) == 5


def test_listar_movimentos_paginacao_invalida(contexto):
    _, uid, _ = contexto
    p = services.criar_produto(uid, nome='Produto')
    v = _variante(uid, p.id, sku='SPZ-000001')

    with pytest.raises(services.ValidacaoInventario):
        services.listar_movimentos(uid, v.id, pagina=0)
    with pytest.raises(services.ValidacaoInventario):
        services.listar_movimentos(uid, v.id, pagina='abc')
    with pytest.raises(services.ValidacaoInventario):
        services.listar_movimentos(uid, v.id, por_pagina=0)
    with pytest.raises(services.ValidacaoInventario):
        services.listar_movimentos(uid, v.id, por_pagina='xyz')


def test_listar_movimentos_filtro_tipo_invalido(contexto):
    _, uid, _ = contexto
    p = services.criar_produto(uid, nome='Produto')
    v = _variante(uid, p.id, sku='SPZ-000001')

    with pytest.raises(services.ValidacaoInventario):
        services.listar_movimentos(uid, v.id, tipo='invalido')


def test_listar_movimentos_filtro_motivo_invalido(contexto):
    _, uid, _ = contexto
    p = services.criar_produto(uid, nome='Produto')
    v = _variante(uid, p.id, sku='SPZ-000001')

    with pytest.raises(services.ValidacaoInventario):
        services.listar_movimentos(uid, v.id, motivo='invalido')


def test_listar_movimentos_data_invalida(contexto):
    _, uid, _ = contexto
    p = services.criar_produto(uid, nome='Produto')
    v = _variante(uid, p.id, sku='SPZ-000001')

    with pytest.raises(services.ValidacaoInventario):
        services.listar_movimentos(uid, v.id, data_de='não-é-uma-data')
    with pytest.raises(services.ValidacaoInventario):
        services.listar_movimentos(uid, v.id, data_ate='não-é-uma-data')


def test_listar_movimentos_devolve_dto_campos(contexto):
    _, uid, _ = contexto
    p = services.criar_produto(uid, nome='Produto')
    v = _variante(uid, p.id, sku='SPZ-000001')
    agora = datetime.utcnow()
    movimento = services.registar_entrada(uid, v.id, Decimal('1.500'), motivo='compra',
                                          data_movimento=agora)

    resultado = services.listar_movimentos(uid, v.id)
    item = resultado['itens'][0]
    assert isinstance(item, services.MovimentoDTO)
    assert item.id == movimento.id
    assert item.user_id == uid
    assert item.variante_id == v.id
    assert item.tipo == 'entrada'
    assert item.sentido is None
    assert item.quantidade == Decimal('1.500')
    assert item.motivo == 'compra'
    assert item.nota is None
    assert item.data_movimento == agora
    assert item.data_criacao is not None


def test_coerencia_stock_atual_e_movimentos(contexto):
    """O stock atual deve ser consistente com a soma dos movimentos registados."""
    _, uid, _ = contexto
    p = services.criar_produto(uid, nome='Produto')
    v = _variante(uid, p.id, sku='SPZ-000001')

    agora = datetime.utcnow()
    services.registar_entrada(uid, v.id, Decimal('5.000'), motivo='compra',
                              data_movimento=agora - timedelta(days=3))
    services.registar_saida(uid, v.id, Decimal('2.000'), motivo='venda',
                            data_movimento=agora - timedelta(days=2))
    services.registar_ajuste(uid, v.id, Decimal('0.500'), sentido='aumentar',
                             motivo='contagem', data_movimento=agora - timedelta(days=1))

    stock_atual = services.obter_stock_variante(uid, v.id)
    # 5.000 - 2.000 + 0.500 = 3.500
    assert stock_atual == Decimal('3.500')

    resultado = services.listar_movimentos(uid, v.id)
    assert resultado['total'] == 3

    soma = Decimal('0')
    for m in resultado['itens']:
        if m.tipo == 'entrada':
            soma += m.quantidade
        elif m.tipo == 'saida':
            soma -= m.quantidade
        elif m.tipo == 'ajuste' and m.sentido == 'aumentar':
            soma += m.quantidade
        elif m.tipo == 'ajuste' and m.sentido == 'diminuir':
            soma -= m.quantidade
    assert soma == stock_atual
