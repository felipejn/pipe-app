from datetime import datetime
from decimal import Decimal

import pytest
from flask_wtf.csrf import generate_csrf
from werkzeug.datastructures import MultiDict

from app import create_app
from app.inventario.forms import (  # noqa: F401 - RED until forms are implemented
    CategoriaForm,
    MovimentoForm,
    ProdutoForm,
    VarianteForm,
    VarianteLoteForm,
)


@pytest.fixture
def app():
    return create_app('testing')


def _validar(app, form_class, dados):
    with app.test_request_context('/', method='POST'):
        form = form_class(formdata=MultiDict(dados))
        valido = form.validate()
        return valido, form


def test_categoria_nome_obrigatorio_e_limite(app):
    valido, form = _validar(app, CategoriaForm, {'nome': '  '})
    assert not valido
    assert 'nome' in form.errors

    valido, form = _validar(app, CategoriaForm, {'nome': 'C' * 100})
    assert valido
    assert form.nome.data == 'C' * 100

    valido, form = _validar(app, CategoriaForm, {'nome': 'C' * 101})
    assert not valido
    assert 'nome' in form.errors


def test_produto_nome_limites_categoria_e_campos_opcionais(app):
    dados = {'nome': 'P' * 200}
    valido, form = _validar(app, ProdutoForm, dados)
    assert valido
    assert form.categoria_id.data is None
    assert form.descricao.data is None
    assert form.custo_padrao.data is None
    assert form.preco_padrao.data is None

    valido, form = _validar(app, ProdutoForm, {'nome': 'P' * 201})
    assert not valido
    assert 'nome' in form.errors

    valido, form = _validar(app, ProdutoForm, {'nome': 'P', 'categoria_id': 'abc'})
    assert not valido
    assert 'categoria_id' in form.errors

    valido, form = _validar(app, ProdutoForm, {'nome': 'P', 'categoria_id': '-1'})
    assert not valido
    assert 'categoria_id' in form.errors


def test_produto_descricao_limite_maximo(app):
    valido, form = _validar(
        app, ProdutoForm, {'nome': 'Produto', 'descricao': 'D' * 2000},
    )
    assert valido
    assert len(form.descricao.data) == 2000

    valido, form = _validar(
        app, ProdutoForm, {'nome': 'Produto', 'descricao': 'D' * 2001},
    )
    assert not valido
    assert 'descricao' in form.errors
    assert len(form.descricao.data) == 2001


@pytest.mark.parametrize(
    ('field', 'value', 'valid'),
    [
        ('custo_padrao', '12.3456', True),
        ('custo_padrao', '12.34567', False),
        ('preco_padrao', '12.34', True),
        ('preco_padrao', '12.345', False),
        ('custo_padrao', 'NaN', False),
        ('preco_padrao', 'Infinity', False),
        ('custo_padrao', '-0.0001', False),
        ('preco_padrao', '-0.01', False),
        ('custo_padrao', '', True),
        ('preco_padrao', '', True),
        ('custo_padrao', 'inválido', False),
    ],
)
def test_produto_valida_monetarios_com_decimal(app, field, value, valid):
    valido, form = _validar(app, ProdutoForm, {'nome': 'Produto', field: value})
    assert valido is valid
    if valid and value:
        assert isinstance(getattr(form, field).data, Decimal)


@pytest.mark.parametrize(
    ('field', 'length', 'valid'),
    [
        ('sku', 40, True), ('sku', 41, False),
        ('tamanho', 50, True), ('tamanho', 51, False),
        ('cor', 50, True), ('cor', 51, False),
        ('unidade', 10, True), ('unidade', 11, False),
    ],
)
def test_variante_respeita_limites_das_colunas(app, field, length, valid):
    valido, _ = _validar(app, VarianteForm, {field: 'X' * length})
    assert valido is valid


def test_variante_campos_opcionais_e_defaults(app):
    valido, form = _validar(app, VarianteForm, {})
    assert valido
    assert form.sku.data is None
    assert form.tamanho.data is None
    assert form.cor.data is None
    assert form.custo.data is None
    assert form.preco.data is None
    assert form.stock_minimo.data == Decimal('0.000')
    assert form.unidade.data == 'un'


def test_sku_explicitamente_vazio_fica_none_para_geracao_automatica(app):
    valido, form = _validar(app, VarianteForm, {'sku': ''})
    assert valido
    assert form.sku.data is None


@pytest.mark.parametrize(
    ('field', 'value', 'valid'),
    [
        ('custo', '1.2345', True), ('custo', '1.23456', False),
        ('preco', '1.23', True), ('preco', '1.234', False),
        ('stock_minimo', '0.125', True), ('stock_minimo', '0.1251', False),
        ('custo', 'NaN', False), ('preco', '-Infinity', False),
        ('stock_minimo', '-0.001', False),
        ('custo', '', True), ('preco', '', True), ('stock_minimo', '', True),
    ],
)
def test_variante_valida_decimais_sem_float_ou_arredondamento(app, field, value, valid):
    valido, form = _validar(app, VarianteForm, {field: value})
    assert valido is valid
    if valid and value:
        assert isinstance(getattr(form, field).data, Decimal)


def _dados_lote(tamanhos=(), cores=()):
    dados = {}
    dados.update({f'tamanhos-{i}': value for i, value in enumerate(tamanhos)})
    dados.update({f'cores-{i}': value for i, value in enumerate(cores)})
    return dados


def test_lote_preserva_eixos_e_permite_variante_base(app):
    valido, form = _validar(
        app, VarianteLoteForm,
        _dados_lote(('S', 'M'), ('Azul', 'Verde')),
    )
    assert valido
    assert form.tamanhos.data == ['S', 'M']
    assert form.cores.data == ['Azul', 'Verde']

    valido, form = _validar(app, VarianteLoteForm, {})
    assert valido
    assert form.tamanhos.data == []
    assert form.cores.data == []


@pytest.mark.parametrize(
    ('eixo', 'comprimento', 'esperado'),
    [
        ('tamanhos', 50, True),
        ('tamanhos', 51, False),
        ('cores', 50, True),
        ('cores', 51, False),
    ],
)
def test_lote_limites_de_tamanho_e_cor_sem_truncagem(app, eixo, comprimento, esperado):
    valor = 'X' * comprimento
    valido, form = _validar(
        app, VarianteLoteForm, _dados_lote(**{eixo: (valor,)}),
    )
    assert valido is esperado
    # Mesmo quando inválido, o valor submetido mantém-se intacto no FieldList.
    assert getattr(form, eixo).data == [valor]


@pytest.mark.parametrize('eixo', ['tamanhos', 'cores'])
def test_lote_limita_cada_eixo_a_dez_entradas(app, eixo):
    valores = tuple(f'V{i}' for i in range(10))
    dados = _dados_lote(**{eixo: valores})
    valido, _ = _validar(app, VarianteLoteForm, dados)
    assert valido

    valores = tuple(f'V{i}' for i in range(11))
    dados = _dados_lote(**{eixo: valores})
    valido, form = _validar(app, VarianteLoteForm, dados)
    assert not valido
    assert eixo in form.errors


def test_lote_limite_maximo_do_cartesiano_e_duplicados_delegados(app):
    valido, form = _validar(
        app, VarianteLoteForm,
        _dados_lote(tuple(f'T{i}' for i in range(10)), tuple(f'C{i}' for i in range(10))),
    )
    assert valido
    assert len(form.tamanhos.data) * len(form.cores.data) == 100


@pytest.mark.parametrize(
    ('field', 'value', 'valid'),
    [
        ('custo', '2.3456', True), ('custo', '2.34567', False),
        ('preco', '3.21', True), ('preco', '3.213', False),
        ('stock_minimo', '0.001', True), ('stock_minimo', '0.0001', False),
        ('custo', 'Infinity', False), ('preco', 'NaN', False),
        ('stock_minimo', '-0.001', False),
    ],
)
def test_lote_valida_decimais(app, field, value, valid):
    valido, form = _validar(app, VarianteLoteForm, {field: value})
    assert valido is valid
    if valid:
        assert isinstance(getattr(form, field).data, Decimal)


def test_movimento_campos_tipo_motivo_e_sentido_condicional(app):
    base = {'quantidade': '1.125', 'motivo': 'compra'}
    for tipo in ('entrada', 'saida'):
        valido, form = _validar(
            app, MovimentoForm,
            {**base, 'tipo': tipo, 'sentido': 'aumentar'},
        )
        assert valido
        assert form.sentido.data is None

    valido, form = _validar(
        app, MovimentoForm,
        {**base, 'tipo': 'ajuste', 'sentido': 'diminuir'},
    )
    assert valido
    assert form.sentido.data == 'diminuir'

    valido, form = _validar(app, MovimentoForm, {**base, 'tipo': 'ajuste'})
    assert not valido
    assert 'sentido' in form.errors

    valido, form = _validar(
        app, MovimentoForm,
        {**base, 'tipo': 'outro', 'sentido': 'aumentar'},
    )
    assert not valido
    assert 'tipo' in form.errors


def test_movimento_rejeita_motivo_fora_das_escolhas(app):
    valido, form = _validar(
        app, MovimentoForm,
        {'tipo': 'entrada', 'quantidade': '1.000', 'motivo': 'devolucao'},
    )
    assert not valido
    assert 'motivo' in form.errors


@pytest.mark.parametrize('motivo', ['compra', 'venda', 'producao', 'perda', 'contagem', 'outro'])
def test_movimento_aceita_motivos_permitidos(app, motivo):
    valido, _ = _validar(
        app, MovimentoForm,
        {'tipo': 'entrada', 'quantidade': '1.000', 'motivo': motivo},
    )
    assert valido


@pytest.mark.parametrize(
    ('value', 'valid'),
    [
        ('1.001', True), ('1.0001', False), ('0', False), ('-0.001', False),
        ('NaN', False), ('Infinity', False), ('', False), ('x', False),
    ],
)
def test_movimento_quantidade_positiva_com_precisao_exata(app, value, valid):
    valido, form = _validar(
        app, MovimentoForm,
        {'tipo': 'entrada', 'quantidade': value, 'motivo': 'compra'},
    )
    assert valido is valid
    if valid:
        assert isinstance(form.quantidade.data, Decimal)


def test_movimento_data_movimento_valida_invalida_e_vazia(app):
    base = {'tipo': 'entrada', 'quantidade': '1.000', 'motivo': 'compra'}

    valido, form = _validar(
        app, MovimentoForm,
        {**base, 'data_movimento': '2026-12-09T14:30'},
    )
    assert valido
    assert form.data_movimento.data == datetime(2026, 12, 9, 14, 30)

    valido, form = _validar(
        app, MovimentoForm,
        {**base, 'data_movimento': 'data-invalida'},
    )
    assert not valido
    assert 'data_movimento' in form.errors

    valido, form = _validar(app, MovimentoForm, base)
    assert valido
    assert form.data_movimento.data is None


def test_formularios_rejeitam_csrf_ausente_ou_invalido(app):
    app.config['WTF_CSRF_ENABLED'] = True
    with app.test_request_context('/', method='POST'):
        token = generate_csrf()
        valido, _ = _validar_no_contexto(CategoriaForm, {'nome': 'Categoria', 'csrf_token': token})
        assert valido

        valido, form = _validar_no_contexto(CategoriaForm, {'nome': 'Categoria'})
        assert not valido
        assert 'csrf_token' in form.errors

        valido, form = _validar_no_contexto(
            CategoriaForm, {'nome': 'Categoria', 'csrf_token': 'token-invalido'},
        )
        assert not valido
        assert 'csrf_token' in form.errors


def _validar_no_contexto(form_class, dados):
    form = form_class(formdata=MultiDict(dados))
    return form.validate(), form
