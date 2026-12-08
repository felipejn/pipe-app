from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError

from app import create_app, db
from app.auth.models import User
from app.inventario.models import (InventarioCategoria, InventarioProduto,
                                   InventarioVariante, InventarioMovimento)


@pytest.fixture
def contexto():
    app = create_app('testing')
    with app.app_context():
        db.create_all()
        user = User(username='inv1', email='inv1@example.test', password_hash='x')
        db.session.add(user); db.session.commit()
        yield user
        db.session.remove(); db.drop_all()


def test_criacao_entidades_e_defaults(contexto):
    u = contexto
    c = InventarioCategoria(user_id=u.id, nome='Roupa')
    db.session.add(c); db.session.flush()
    p = InventarioProduto(user_id=u.id, categoria_id=c.id, nome='Camisola')
    db.session.add(p); db.session.flush()
    v = InventarioVariante(user_id=u.id, produto_id=p.id, sku='SKU-1')
    db.session.add(v); db.session.flush()
    m = InventarioMovimento(user_id=u.id, variante_id=v.id, tipo='entrada', quantidade=Decimal('1.125'), motivo='compra')
    db.session.add(m); db.session.commit()
    assert v.unidade == 'un' and v.stock_minimo == Decimal('0.000')
    assert v.ativo and not v.arquivada and p.ativo and not p.arquivado
    assert m.quantidade == Decimal('1.125')


@pytest.mark.parametrize('duplicate', [True, False])
def test_categoria_nome_unico_por_utilizador(contexto, duplicate):
    u = contexto
    db.session.add(InventarioCategoria(user_id=u.id, nome='A'))
    if not duplicate:
        other = User(username='inv2', email='inv2@example.test', password_hash='x')
        db.session.add(other); db.session.flush()
    db.session.add(InventarioCategoria(user_id=u.id if duplicate else other.id, nome='A'))
    if duplicate:
        with pytest.raises(IntegrityError): db.session.commit()
    else:
        db.session.commit()


def test_campos_obrigatorios(contexto):
    with pytest.raises(IntegrityError):
        db.session.add(InventarioCategoria(user_id=contexto.id, nome=None)); db.session.commit()
