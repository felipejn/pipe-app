from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import StatementError

from app import create_app, db
from app.auth.models import User
from app.inventario.models import InventarioProduto, InventarioVariante, InventarioMovimento


@pytest.fixture
def contexto():
    app = create_app('testing')
    with app.app_context():
        db.create_all(); u = User(username='decimal', email='decimal@example.test', password_hash='x')
        db.session.add(u); db.session.flush()
        p = InventarioProduto(user_id=u.id, nome='P', custo_padrao=Decimal('1.2345'), preco_padrao=Decimal('9.99'))
        db.session.add(p); db.session.flush()
        v = InventarioVariante(user_id=u.id, produto_id=p.id, sku='D', custo=Decimal('2.0001'), preco=Decimal('3.21'), stock_minimo=Decimal('0.125'))
        db.session.add(v); db.session.flush()
        m = InventarioMovimento(user_id=u.id, variante_id=v.id, tipo='entrada', quantidade=Decimal('1.125'), motivo='compra')
        db.session.add(m); db.session.commit()
        yield p, v, m
        db.session.remove(); db.drop_all()


def test_ida_volta_exacta_sem_perda(contexto):
    p, v, m = contexto
    db.session.expire_all()
    assert db.session.get(InventarioProduto, p.id).custo_padrao == Decimal('1.2345')
    assert db.session.get(InventarioProduto, p.id).preco_padrao == Decimal('9.99')
    assert db.session.get(InventarioVariante, v.id).custo == Decimal('2.0001')
    assert db.session.get(InventarioVariante, v.id).preco == Decimal('3.21')
    assert db.session.get(InventarioVariante, v.id).stock_minimo == Decimal('0.125')
    assert db.session.get(InventarioMovimento, m.id).quantidade == Decimal('1.125')


def test_tipo_fisico_integer_sqlite(contexto):
    for table, column in [('inventario_produto','custo_padrao'), ('inventario_variante','stock_minimo'), ('inventario_movimento','quantidade')]:
        rows = db.session.execute(text(f'PRAGMA table_info({table})')).mappings().all()
        assert next(row['type'] for row in rows if row['name'] == column) == 'INTEGER'
    raw = db.session.execute(text('SELECT custo_padrao FROM inventario_produto')).scalar()
    assert isinstance(raw, int) and raw == 12345


@pytest.mark.parametrize('column,value', [('custo_padrao','1.00001'), ('preco_padrao','1.001')])
def test_rejeita_precisao_excessiva(contexto, column, value):
    p, _, _ = contexto; setattr(p, column, value)
    with pytest.raises(StatementError) as exc: db.session.flush()
    assert isinstance(exc.value.orig, ValueError)


@pytest.mark.parametrize('value', [1.25, float('nan'), float('inf')])
def test_rejeita_float_sem_converter(contexto, value):
    p, _, _ = contexto; p.custo_padrao = value
    with pytest.raises(StatementError) as exc: db.session.flush()
    assert isinstance(exc.value.orig, TypeError)


def test_rejeita_decimal_invalido_e_negativo(contexto):
    p, _, _ = contexto; p.custo_padrao = 'nao-decimal'
    with pytest.raises(StatementError) as exc: db.session.flush()
    assert isinstance(exc.value.orig, ValueError)
    db.session.rollback(); p.custo_padrao = Decimal('-0.0001')
    with pytest.raises(StatementError) as exc: db.session.flush()
    assert isinstance(exc.value.orig, ValueError)
