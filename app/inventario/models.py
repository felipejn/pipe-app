"""Esquema persistente do módulo Inventário."""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, UniqueConstraint, Index

from app import db
from app.inventario.types import DecimalEscalado


class InventarioCategoria(db.Model):
    __tablename__ = 'inventario_categoria'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('utilizadores.id'), nullable=False, index=True)
    nome = db.Column(db.String(100), nullable=False)
    data_criacao = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    data_atualizacao = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
    __table_args__ = (UniqueConstraint('nome', 'user_id', name='uq_inventario_categoria_nome_user'),
                      UniqueConstraint('id', 'user_id', name='uq_inventario_categoria_id_user'))


class InventarioProduto(db.Model):
    __tablename__ = 'inventario_produto'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('utilizadores.id'), nullable=False, index=True)
    categoria_id = db.Column(db.Integer, nullable=True)
    nome = db.Column(db.String(200), nullable=False)
    descricao = db.Column(db.Text)
    custo_padrao = db.Column(DecimalEscalado(4, nao_negativo=True))
    preco_padrao = db.Column(DecimalEscalado(2, nao_negativo=True))
    ativo = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())
    arquivado = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    data_criacao = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    data_atualizacao = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
    __table_args__ = (
        ForeignKeyConstraint(['categoria_id', 'user_id'], ['inventario_categoria.id', 'inventario_categoria.user_id'], name='fk_inventario_produto_categoria_user'),
        UniqueConstraint('id', 'user_id', name='uq_inventario_produto_id_user'),
        CheckConstraint('custo_padrao IS NULL OR custo_padrao >= 0', name='ck_inventario_produto_custo_nao_negativo'),
        CheckConstraint('preco_padrao IS NULL OR preco_padrao >= 0', name='ck_inventario_produto_preco_nao_negativo'),
    )


class InventarioVariante(db.Model):
    __tablename__ = 'inventario_variante'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('utilizadores.id'), nullable=False, index=True)
    produto_id = db.Column(db.Integer, nullable=False)
    sku = db.Column(db.String(40), nullable=False)
    tamanho = db.Column(db.String(50))
    cor = db.Column(db.String(50))
    custo = db.Column(DecimalEscalado(4, nao_negativo=True))
    preco = db.Column(DecimalEscalado(2, nao_negativo=True))
    stock_minimo = db.Column(DecimalEscalado(3, nao_negativo=True), nullable=False, default=Decimal('0'), server_default='0')
    unidade = db.Column(db.String(10), nullable=False, default='un', server_default='un')
    ativo = db.Column(db.Boolean, nullable=False, default=True, server_default=db.true())
    arquivada = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    data_criacao = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    data_atualizacao = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
    __table_args__ = (
        ForeignKeyConstraint(['produto_id', 'user_id'], ['inventario_produto.id', 'inventario_produto.user_id'], name='fk_inventario_variante_produto_user'),
        UniqueConstraint('id', 'user_id', name='uq_inventario_variante_id_user'),
        UniqueConstraint('user_id', 'sku', name='uq_inventario_variante_user_sku'),
        CheckConstraint('custo IS NULL OR custo >= 0', name='ck_inventario_variante_custo_nao_negativo'),
        CheckConstraint('preco IS NULL OR preco >= 0', name='ck_inventario_variante_preco_nao_negativo'),
        CheckConstraint('stock_minimo >= 0', name='ck_inventario_variante_stock_minimo_nao_negativo'),
        Index('uq_inv_var_prod_tam_cor', 'user_id', 'produto_id', 'tamanho', 'cor', unique=True, sqlite_where=db.text('tamanho IS NOT NULL AND cor IS NOT NULL')),
        Index('uq_inv_var_prod_tam_null', 'user_id', 'produto_id', 'tamanho', unique=True, sqlite_where=db.text('tamanho IS NOT NULL AND cor IS NULL')),
        Index('uq_inv_var_prod_null_cor', 'user_id', 'produto_id', 'cor', unique=True, sqlite_where=db.text('tamanho IS NULL AND cor IS NOT NULL')),
        Index('uq_inv_var_prod_null_null', 'user_id', 'produto_id', unique=True, sqlite_where=db.text('tamanho IS NULL AND cor IS NULL')),
    )


class InventarioMovimento(db.Model):
    __tablename__ = 'inventario_movimento'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('utilizadores.id'), nullable=False, index=True)
    variante_id = db.Column(db.Integer, nullable=False)
    tipo = db.Column(db.String(10), nullable=False)
    sentido = db.Column(db.String(10))
    quantidade = db.Column(DecimalEscalado(3, nao_negativo=True), nullable=False)
    motivo = db.Column(db.String(20), nullable=False)
    nota = db.Column(db.Text)
    data_movimento = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)
    data_criacao = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    __table_args__ = (
        ForeignKeyConstraint(['variante_id', 'user_id'], ['inventario_variante.id', 'inventario_variante.user_id'], name='fk_inventario_movimento_variante_user'),
        CheckConstraint("tipo IN ('entrada','saida','ajuste')", name='ck_inventario_movimento_tipo'),
        CheckConstraint("sentido IS NULL OR sentido IN ('aumentar','diminuir')", name='ck_inventario_movimento_sentido'),
        CheckConstraint('quantidade > 0', name='ck_inventario_movimento_quantidade_positiva'),
        CheckConstraint("motivo IN ('compra','venda','producao','perda','contagem','outro')", name='ck_inventario_movimento_motivo'),
        CheckConstraint("((tipo IN ('entrada','saida')) AND sentido IS NULL) OR (tipo = 'ajuste' AND sentido IS NOT NULL AND sentido IN ('aumentar','diminuir'))", name='ck_inventario_movimento_tipo_sentido'),
    )


class InventarioSkuSequencia(db.Model):
    __tablename__ = 'inventario_sku_sequencia'
    user_id = db.Column(db.Integer, db.ForeignKey('utilizadores.id'), primary_key=True)
    proximo_numero = db.Column(db.Integer, nullable=False, default=1, server_default='1')
    __table_args__ = (CheckConstraint('proximo_numero > 0', name='ck_inventario_sku_sequencia_positivo'),)
