"""Formulários WTForms do módulo Inventário."""
from decimal import Decimal

from flask_wtf import FlaskForm
from wtforms import (
    DateTimeLocalField,
    DecimalField,
    FieldList,
    IntegerField,
    SelectField,
    StringField,
    TextAreaField,
)
from wtforms.validators import (
    DataRequired,
    Length,
    NumberRange,
    Optional,
    ValidationError,
)


_MOTIVOS_MOVIMENTO = (
    ('compra', 'Compra'),
    ('venda', 'Venda'),
    ('producao', 'Produção'),
    ('perda', 'Perda'),
    ('contagem', 'Contagem'),
    ('outro', 'Outro'),
)
_TIPOS_MOVIMENTO = (
    ('entrada', 'Entrada'),
    ('saida', 'Saída'),
    ('ajuste', 'Ajuste'),
)
_SENTIDOS_AJUSTE = {'aumentar', 'diminuir'}
_MAX_EIXO_LOTE = 10
_STOCK_MINIMO_DEFAULT = Decimal('0.000')


def _normalizar_texto_vazio(valor):
    if not isinstance(valor, str):
        return valor
    valor = valor.strip()
    return valor or None


def _validar_decimal(*, casas, nao_negativo=False, positivo=False, obrigatorio=False):
    """Valida precisão sem quantizar nem converter o Decimal para float."""
    def validar(form, campo):
        valor = campo.data
        if valor is None:
            if obrigatorio and not campo.errors:
                raise ValidationError('Este campo é obrigatório.')
            return
        if not isinstance(valor, Decimal) or not valor.is_finite():
            raise ValidationError('Introduza um valor decimal finito.')

        # Conta as casas significativas sem Decimal.quantize()/normalize(),
        # que podem arredondar usando o contexto decimal corrente.
        digitos = list(valor.as_tuple().digits)
        expoente = valor.as_tuple().exponent
        while digitos and digitos[-1] == 0:
            digitos.pop()
            expoente += 1
        casas_decimais = max(-expoente, 0)
        if casas_decimais > casas:
            raise ValidationError(f'Admite no máximo {casas} casas decimais.')
        if nao_negativo and valor < 0:
            raise ValidationError('O valor não pode ser negativo.')
        if positivo and valor <= 0:
            raise ValidationError('O valor tem de ser superior a zero.')

    return validar


def _validar_eixo_lote(form, campo):
    if len(campo.entries) > _MAX_EIXO_LOTE:
        raise ValidationError(
            f'Cada eixo pode ter no máximo {_MAX_EIXO_LOTE} valores.'
        )


class _FormStockMinimoDefault:
    """Restaura o default depois de Optional aceitar um campo vazio."""

    def validate(self, extra_validators=None):
        valido = super().validate(extra_validators=extra_validators)
        campo = self.stock_minimo
        if campo.data is None and not campo.errors:
            campo.data = _STOCK_MINIMO_DEFAULT
        return valido


class CategoriaForm(FlaskForm):
    nome = StringField(
        'Nome',
        filters=[_normalizar_texto_vazio],
        validators=[DataRequired(), Length(min=1, max=100)],
    )


class ProdutoForm(FlaskForm):
    nome = StringField(
        'Nome',
        filters=[_normalizar_texto_vazio],
        validators=[DataRequired(), Length(min=1, max=200)],
    )
    categoria_id = IntegerField(
        'Categoria', validators=[Optional(), NumberRange(min=1)]
    )
    descricao = TextAreaField(
        'Descrição', filters=[_normalizar_texto_vazio],
        validators=[Optional(), Length(max=2000)],
    )
    custo_padrao = DecimalField(
        'Custo padrão', places=4,
        validators=[Optional(), _validar_decimal(casas=4, nao_negativo=True)],
    )
    preco_padrao = DecimalField(
        'Preço padrão', places=2,
        validators=[Optional(), _validar_decimal(casas=2, nao_negativo=True)],
    )


class VarianteForm(_FormStockMinimoDefault, FlaskForm):
    sku = StringField(
        'SKU', filters=[_normalizar_texto_vazio],
        validators=[Optional(), Length(max=40)],
    )
    tamanho = StringField(
        'Tamanho', filters=[_normalizar_texto_vazio],
        validators=[Optional(), Length(max=50)],
    )
    cor = StringField(
        'Cor', filters=[_normalizar_texto_vazio],
        validators=[Optional(), Length(max=50)],
    )
    custo = DecimalField(
        'Custo', places=4,
        validators=[Optional(), _validar_decimal(casas=4, nao_negativo=True)],
    )
    preco = DecimalField(
        'Preço', places=2,
        validators=[Optional(), _validar_decimal(casas=2, nao_negativo=True)],
    )
    stock_minimo = DecimalField(
        'Stock mínimo', places=3, default=_STOCK_MINIMO_DEFAULT,
        validators=[Optional(), _validar_decimal(casas=3, nao_negativo=True)],
    )
    unidade = StringField(
        'Unidade', default='un', filters=[_normalizar_texto_vazio],
        validators=[DataRequired(), Length(min=1, max=10)],
    )


class VarianteLoteForm(_FormStockMinimoDefault, FlaskForm):
    tamanhos = FieldList(
        StringField(
            'Tamanho', filters=[_normalizar_texto_vazio],
            validators=[Optional(), Length(max=50)],
        ),
        min_entries=0,
        validators=[_validar_eixo_lote],
    )
    cores = FieldList(
        StringField(
            'Cor', filters=[_normalizar_texto_vazio],
            validators=[Optional(), Length(max=50)],
        ),
        min_entries=0,
        validators=[_validar_eixo_lote],
    )
    custo = DecimalField(
        'Custo', places=4,
        validators=[Optional(), _validar_decimal(casas=4, nao_negativo=True)],
    )
    preco = DecimalField(
        'Preço', places=2,
        validators=[Optional(), _validar_decimal(casas=2, nao_negativo=True)],
    )
    stock_minimo = DecimalField(
        'Stock mínimo', places=3, default=_STOCK_MINIMO_DEFAULT,
        validators=[Optional(), _validar_decimal(casas=3, nao_negativo=True)],
    )
    unidade = StringField(
        'Unidade', default='un', filters=[_normalizar_texto_vazio],
        validators=[DataRequired(), Length(min=1, max=10)],
    )


class CorrecaoForm(FlaskForm):
    """Correção de quantidade: 'Quantas unidades contaste?' (aceita zero)."""
    quantidade = DecimalField(
        'Quantas unidades contaste?', places=3,
        validators=[_validar_decimal(casas=3, nao_negativo=True, obrigatorio=True)],
    )


class OperacaoStockForm(FlaskForm):
    """Quantidade e motivo de uma receção/entrega (Fase 2 do redesign).

    O tipo (entrada/saída) vem da rota — nunca de um campo do formulário —
    e as escolhas de ``motivo`` são definidas pela rota conforme a operação.
    """

    quantidade = DecimalField(
        'Quantidade', places=3,
        validators=[_validar_decimal(casas=3, positivo=True, obrigatorio=True)],
    )
    motivo = SelectField('Motivo', validators=[DataRequired()])
    nota = TextAreaField(
        'Nota (opcional)', filters=[_normalizar_texto_vazio], validators=[Optional()]
    )


class MovimentoForm(FlaskForm):
    tipo = SelectField(
        'Tipo', choices=_TIPOS_MOVIMENTO, validators=[DataRequired()]
    )
    # A escolha é validada condicionalmente: em entrada/saída qualquer valor
    # enviado é ignorado e normalizado para None.
    sentido = SelectField(
        'Sentido', choices=[('', 'Seleccione'), ('aumentar', 'Aumentar'), ('diminuir', 'Diminuir')],
        default='', validate_choice=False,
    )
    quantidade = DecimalField(
        'Quantidade', places=3,
        validators=[_validar_decimal(casas=3, positivo=True, obrigatorio=True)],
    )
    motivo = SelectField(
        'Motivo', choices=_MOTIVOS_MOVIMENTO, validators=[DataRequired()]
    )
    nota = TextAreaField(
        'Nota', filters=[_normalizar_texto_vazio], validators=[Optional()]
    )
    data_movimento = DateTimeLocalField(
        'Data do movimento', format='%Y-%m-%dT%H:%M', validators=[Optional()]
    )

    def validate_sentido(self, campo):
        if self.tipo.data in {'entrada', 'saida'}:
            campo.data = None
            return
        if self.tipo.data == 'ajuste' and campo.data not in _SENTIDOS_AJUSTE:
            raise ValidationError('O ajuste exige o sentido aumentar ou diminuir.')


class HistoricoFiltrosForm(FlaskForm):
    """Filtros do histórico global de movimentos (GET, sem CSRF)."""
    q = StringField('Pesquisa', validators=[Optional(), Length(max=200)])
    produto_id = IntegerField('Produto', validators=[Optional(), NumberRange(min=1)])
    variante_id = IntegerField('Variante', validators=[Optional(), NumberRange(min=1)])
    tipo = SelectField('Tipo', choices=[
        ('', 'Todos'), ('entrada', 'Entrada'), ('saida', 'Saída'), ('ajuste', 'Ajuste')
    ], validators=[Optional()])
    motivo = SelectField('Motivo', choices=[
        ('', 'Todos'), ('compra', 'Compra'), ('venda', 'Venda'),
        ('producao', 'Produção'), ('perda', 'Perda'), ('contagem', 'Contagem'), ('outro', 'Outro')
    ], validators=[Optional()])
    data_de = StringField('Data de início', validators=[Optional()])  # ISO format (YYYY-MM-DDTHH:MM)
    data_ate = StringField('Data de fim', validators=[Optional()])    # ISO format (YYYY-MM-DDTHH:MM)
    pagina = IntegerField('Página', default=1, validators=[NumberRange(min=1)])
    por_pagina = IntegerField('Por página', default=25, validators=[NumberRange(min=1, max=100)])
