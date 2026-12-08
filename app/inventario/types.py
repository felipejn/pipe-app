"""Tipos de precisão decimal exacta armazenados como inteiros escalados."""
from decimal import Decimal, InvalidOperation

from sqlalchemy.types import Integer, TypeDecorator


class DecimalEscalado(TypeDecorator):
    """Decimal sem float, guardado em INTEGER na escala indicada."""

    impl = Integer
    cache_ok = True

    def __init__(self, casas, *, nao_negativo=False):
        self.casas = casas
        self.factor = 10 ** casas
        self.nao_negativo = nao_negativo
        super().__init__()

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, float) or isinstance(value, bool):
            raise TypeError('São aceites Decimal, inteiro ou string decimal; float não é aceite.')
        if not isinstance(value, (Decimal, int, str)):
            raise TypeError('Valor decimal inválido.')
        try:
            decimal = value if isinstance(value, Decimal) else Decimal(value)
        except (InvalidOperation, ValueError):
            raise ValueError('Valor decimal inválido.') from None
        if not decimal.is_finite():
            raise ValueError('O valor tem de ser finito.')
        scaled = decimal * self.factor
        integral = scaled.to_integral_value()
        if scaled != integral:
            raise ValueError(f'O valor excede {self.casas} casas decimais.')
        result = int(integral)
        if self.nao_negativo and result < 0:
            raise ValueError('O valor não pode ser negativo.')
        return result

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return Decimal(int(value)).scaleb(-self.casas)
