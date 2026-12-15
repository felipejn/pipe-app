"""Arquivar, reactivar e eliminar produtos (com e sem histórico)."""
from decimal import Decimal

import pytest

from app import create_app, db
from app.auth.models import User
from app.inventario import services
from app.inventario.models import InventarioProduto, InventarioVariante


@pytest.fixture
def contexto():
    app = create_app('testing')
    with app.app_context():
        db.create_all()
        utilizador = User(username='arquivo', email='arquivo@example.test', password_hash='x')
        outro = User(username='arquivo2', email='arquivo2@example.test', password_hash='x')
        db.session.add_all([utilizador, outro])
        db.session.commit()
        yield app, utilizador.id, outro.id
        db.session.remove()
        db.drop_all()


def _produto(uid, nome='Produto'):
    return services.criar_produto(uid, nome=nome)


def test_arquivar_produto_preserva_estado_das_variantes(contexto):
    app, uid, _ = contexto
    produto = _produto(uid)
    variante = services.criar_variante(uid, produto.id, sku=None)
    services.registar_entrada(uid, variante.id, Decimal('2'), motivo='compra')

    resultado = services.arquivar_produto(uid, produto.id)

    assert resultado.ativo is False
    assert resultado.arquivado is True
    with app.app_context():
        guardada = db.session.get(InventarioVariante, variante.id)
        assert guardada.ativo is True
        assert guardada.arquivada is False

    services.reactivar_produto(uid, produto.id)
    with app.app_context():
        reactivado = db.session.get(InventarioProduto, produto.id)
        guardada = db.session.get(InventarioVariante, variante.id)
        assert reactivado.ativo is True and reactivado.arquivado is False
        assert guardada.ativo is True and guardada.arquivada is False


def test_eliminar_produto_com_historico_arquiva_so_o_produto(contexto):
    app, uid, _ = contexto
    produto = _produto(uid)
    variante = services.criar_variante(uid, produto.id, sku=None)
    services.registar_entrada(uid, variante.id, Decimal('1'), motivo='compra')

    resultado = services.eliminar_produto(uid, produto.id)

    assert resultado == services.ResultadoEliminacao(False, True, produto.id)
    with app.app_context():
        guardado = db.session.get(InventarioProduto, produto.id)
        guardada = db.session.get(InventarioVariante, variante.id)
        assert guardado.arquivado is True
        assert guardada.ativo is True
        assert guardada.arquivada is False


def test_tem_movimentos_produto(contexto):
    _, uid, outro_uid = contexto
    produto = _produto(uid)
    variante = services.criar_variante(uid, produto.id, sku=None)

    assert services.tem_movimentos_produto(uid, produto.id) is False
    services.registar_entrada(uid, variante.id, Decimal('1'), motivo='compra')
    assert services.tem_movimentos_produto(uid, produto.id) is True

    # Movimento numa variante arquivada também conta.
    outra = services.criar_variante(uid, produto.id, sku=None, tamanho='M')
    services.registar_entrada(uid, outra.id, Decimal('2'), motivo='compra')
    services.eliminar_variante(uid, outra.id)
    assert services.tem_movimentos_produto(uid, produto.id) is True
    with pytest.raises(services.NaoEncontrado):
        services.tem_movimentos_produto(outro_uid, produto.id)


def test_historico_global_expoe_produto_arquivado(contexto):
    _, uid, _ = contexto
    produto = _produto(uid)
    variante = services.criar_variante(uid, produto.id, sku=None)
    services.registar_entrada(uid, variante.id, Decimal('3'), motivo='compra')
    services.arquivar_produto(uid, produto.id)

    resultado = services.listar_movimentos_global(uid)

    assert resultado['total'] == 1
    assert resultado['itens'][0].produto_arquivado is True


def test_movimentos_e_correcoes_bloqueados_para_produto_arquivado(contexto):
    _, uid, _ = contexto
    produto = _produto(uid)
    variante = services.criar_variante(uid, produto.id, sku=None)
    services.registar_entrada(uid, variante.id, Decimal('1'), motivo='compra')
    services.arquivar_produto(uid, produto.id)

    with pytest.raises(services.ValidacaoInventario):
        services.registar_entrada(uid, variante.id, Decimal('1'), motivo='compra')
    with pytest.raises(services.ValidacaoInventario):
        services.registar_saida(uid, variante.id, Decimal('1'), motivo='venda')
    with pytest.raises(services.ValidacaoInventario):
        services.corrigir_stock_para(
            uid, variante.id, Decimal('5'), Decimal('1'))


def test_arquivar_produto_com_stock_preserva_stock_e_variantes(contexto):
    app, uid, _ = contexto
    produto = _produto(uid)
    variante = services.criar_variante(uid, produto.id, sku=None)
    services.registar_entrada(uid, variante.id, Decimal('7.5'), motivo='compra')

    services.arquivar_produto(uid, produto.id)

    with app.app_context():
        guardada = db.session.get(InventarioVariante, variante.id)
        assert guardada.ativo is True and guardada.arquivada is False
    assert services.obter_stock_produto(uid, produto.id) == Decimal('7.5')


def test_eliminar_variante_de_produto_arquivado_e_recusado(contexto):
    app, uid, _ = contexto
    produto = _produto(uid)
    variante = services.criar_variante(uid, produto.id, sku=None)
    services.arquivar_produto(uid, produto.id)

    with pytest.raises(services.ValidacaoInventario):
        services.eliminar_variante(uid, variante.id)
    with app.app_context():
        guardada = db.session.get(InventarioVariante, variante.id)
        assert guardada is not None and guardada.arquivada is False
