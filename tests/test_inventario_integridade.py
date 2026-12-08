from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError, StatementError

from app import create_app, db
from app.auth.models import User
from app.inventario.models import *  # noqa: F403


@pytest.fixture
def dados():
    app = create_app('testing')
    with app.app_context():
        db.create_all()
        users = [User(username=f'u{i}', email=f'u{i}@example.test', password_hash='x') for i in (1, 2)]
        db.session.add_all(users); db.session.commit()
        yield users
        db.session.remove(); db.drop_all()


def _base(user):
    p = InventarioProduto(user_id=user.id, nome='Produto'); db.session.add(p); db.session.flush()
    return p


def test_pragma_foreign_keys_ativo(dados):
    assert db.session.execute(text('PRAGMA foreign_keys')).scalar() == 1


def test_engine_principal_isola_listener_da_engine_tasks(dados):
    from app.tasks.models import obter_engine
    principal = db.engine
    tarefas = obter_engine('sqlite:///:memory:')
    assert principal is not tarefas
    assert event.contains(principal, 'connect', __import__('app')._activar_foreign_keys_sqlite)
    assert not event.contains(tarefas, 'connect', __import__('app')._activar_foreign_keys_sqlite)
    with tarefas.connect() as conn:
        assert conn.exec_driver_sql('PRAGMA foreign_keys').scalar() == 1


def test_fk_composta_rejeita_categoria_de_outro_utilizador(dados):
    a, b = dados
    c = InventarioCategoria(user_id=a.id, nome='A'); db.session.add(c); db.session.flush()
    db.session.add(InventarioProduto(user_id=b.id, categoria_id=c.id, nome='X'))
    with pytest.raises(IntegrityError): db.session.commit()


def test_fk_composta_rejeita_produto_de_outro_utilizador(dados):
    a, b = dados; p = _base(a)
    db.session.add(InventarioVariante(user_id=b.id, produto_id=p.id, sku='B'))
    with pytest.raises(IntegrityError): db.session.commit()


def test_fk_composta_rejeita_variante_de_outro_utilizador(dados):
    a, b = dados; p = _base(a)
    v = InventarioVariante(user_id=a.id, produto_id=p.id, sku='A'); db.session.add(v); db.session.flush()
    db.session.add(InventarioMovimento(user_id=b.id, variante_id=v.id, tipo='entrada', quantidade=1, motivo='compra'))
    with pytest.raises(IntegrityError): db.session.commit()


@pytest.mark.parametrize('tamanho,cor', [('M','azul'), ('M',None), (None,'azul'), (None,None)])
def test_combinacoes_variante_unicas(dados, tamanho, cor):
    u = dados[0]; p = _base(u)
    db.session.add(InventarioVariante(user_id=u.id, produto_id=p.id, sku='1', tamanho=tamanho, cor=cor)); db.session.commit()
    db.session.add(InventarioVariante(user_id=u.id, produto_id=p.id, sku='2', tamanho=tamanho, cor=cor))
    with pytest.raises(IntegrityError): db.session.commit()


@pytest.mark.parametrize('field,value', [('custo_padrao',-1), ('preco_padrao',-1)])
def test_precos_produto_nao_negativos(dados, field, value):
    p = InventarioProduto(user_id=dados[0].id, nome='X'); setattr(p, field, value); db.session.add(p)
    with pytest.raises((IntegrityError, StatementError)): db.session.commit()


@pytest.mark.parametrize('kwargs', [
    {'tipo':'xxx','sentido':None,'quantidade':1,'motivo':'outro'},
    {'tipo':'entrada','sentido':'aumentar','quantidade':1,'motivo':'outro'},
    {'tipo':'ajuste','sentido':None,'quantidade':1,'motivo':'outro'},
    {'tipo':'entrada','sentido':None,'quantidade':0,'motivo':'outro'},
    {'tipo':'entrada','sentido':None,'quantidade':1,'motivo':'xxx'},
])
def test_check_movimento(dados, kwargs):
    p = _base(dados[0]); v = InventarioVariante(user_id=dados[0].id, produto_id=p.id, sku='S'); db.session.add(v); db.session.flush()
    db.session.add(InventarioMovimento(user_id=dados[0].id, variante_id=v.id, **kwargs))
    with pytest.raises((IntegrityError, StatementError)): db.session.commit()


def test_sequencia_sku_positiva(dados):
    db.session.add(InventarioSkuSequencia(user_id=dados[0].id, proximo_numero=0))
    with pytest.raises(IntegrityError): db.session.commit()
