"""Serviços de domínio do Inventário.

Cada função pública abre e fecha a sua própria sessão. As mutações começam
com ``BEGIN IMMEDIATE`` antes de ler dados que possam influenciar a escrita,
fazem um único commit e revertem a transacção completa perante qualquer erro.
As funções privadas recebem sempre a sessão da operação chamadora.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
import re
import sqlite3

from sqlalchemy import case, cast, func, or_, select, text, Integer
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app import db
from app.inventario.models import (
    InventarioCategoria, InventarioMovimento, InventarioProduto,
    InventarioSkuSequencia, InventarioVariante,
)

TIMEOUT_BLOQUEIO_SEGUNDOS = 5
_ESCALAS = {'custo': 4, 'preco': 2, 'quantidade': 3, 'stock_minimo': 3, 'quantidade_contada': 3, 'stock_esperado': 3}
_MOTIVOS = {'compra', 'venda', 'producao', 'perda', 'contagem', 'outro'}
_SKU_RESERVADO = re.compile(r'^SPZ-(\d{6,})$')


class ErroInventario(Exception):
    """Excepção base para erros de domínio do Inventário."""


class ValidacaoInventario(ErroInventario, ValueError):
    """Dados submetidos não respeitam as regras do Inventário."""


class NaoEncontrado(ErroInventario):
    """Registo inexistente ou pertencente a outro utilizador."""


class RecursoEmUso(ErroInventario):
    """O registo não pode ser eliminado por ter relações dependentes."""


class StockInsuficiente(ErroInventario):
    """A saída ou ajuste deixaria o stock abaixo de zero."""


class ConflitoConcorrencia(ErroInventario):
    """A base de dados permaneceu bloqueada além do timeout configurado."""


class IntegridadeInventario(ErroInventario):
    """Uma constraint persistente rejeitou dados incompatíveis."""


class MovimentoImutavel(ErroInventario):
    """Movimentos históricos só podem ser corrigidos por compensação."""


class StockAlterado(ErroInventario):
    """O stock mudou face ao valor esperado na pré-visualização."""


@dataclass(frozen=True)
class ResultadoCorrecao:
    stock_anterior: Decimal
    quantidade_contada: Decimal
    movimento: 'MovimentoDTO | None'


@dataclass(frozen=True)
class CategoriaDTO:
    id: int
    user_id: int
    nome: str
    data_criacao: datetime
    data_atualizacao: datetime


@dataclass(frozen=True)
class ProdutoDTO:
    id: int
    user_id: int
    categoria_id: int | None
    nome: str
    descricao: str | None
    custo_padrao: Decimal | None
    preco_padrao: Decimal | None
    ativo: bool
    arquivado: bool


@dataclass(frozen=True)
class VarianteDTO:
    id: int
    user_id: int
    produto_id: int
    sku: str
    tamanho: str | None
    cor: str | None
    custo: Decimal | None
    preco: Decimal | None
    stock_minimo: Decimal
    unidade: str
    ativo: bool
    arquivada: bool


@dataclass(frozen=True)
class MovimentoDTO:
    id: int
    user_id: int
    variante_id: int
    tipo: str
    sentido: str | None
    quantidade: Decimal
    motivo: str
    nota: str | None
    data_movimento: datetime
    data_criacao: datetime


@dataclass(slots=True)
class HistoricoGlobalDTO:
    id: int
    data_movimento: datetime
    tipo: str                    # 'entrada' | 'saida' | 'ajuste'
    sentido: str | None          # 'aumentar' | 'diminuir' | None
    quantidade: Decimal
    motivo: str                  # 'compra' | 'venda' | 'producao' | 'perda' | 'contagem' | 'outro'
    nota: str | None
    # Contexto do produto/variante
    produto_id: int
    produto_nome: str
    produto_arquivado: bool
    variante_id: int
    variante_sku: str
    variante_tamanho: str | None
    variante_cor: str | None
    unidade: str


@dataclass(frozen=True)
class ResultadoEliminacao:
    eliminado: bool
    arquivado: bool
    id: int


@dataclass(frozen=True)
class ValorEfectivo:
    valor: Decimal | None
    origem: str | None


@dataclass(frozen=True)
class VarianteStockDTO:
    variante: VarianteDTO
    stock: Decimal


def _nova_sessao() -> Session:
    """Sessão independente da scoped_session HTTP do Flask-SQLAlchemy."""
    return Session(bind=db.engine, expire_on_commit=False)


def _codigo_sqlite(erro: BaseException) -> int | None:
    actual = erro
    while actual is not None:
        codigo = getattr(actual, 'sqlite_errorcode', None)
        if codigo is not None:
            return codigo & 0xFF
        actual = getattr(actual, 'orig', None) or getattr(actual, '__cause__', None)
    return None


def _eh_bloqueio(erro: BaseException) -> bool:
    codigo = _codigo_sqlite(erro)
    if codigo in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
        return True
    texto_erro = str(erro).casefold()
    return 'database is locked' in texto_erro or 'database is busy' in texto_erro


def _escrever(funcao):
    """Executa uma mutação numa sessão nova e numa única transacção SQLite."""
    sessao = _nova_sessao()
    try:
        # A Session inicia o autobegin lógico ao executar. No driver SQLite,
        # nenhuma leitura ocorreu ainda e este BEGIN inicia a transacção real.
        sessao.execute(text('BEGIN IMMEDIATE'))
        resultado = funcao(sessao)
        sessao.commit()
        return resultado
    except OperationalError as erro:
        sessao.rollback()
        if _eh_bloqueio(erro):
            raise ConflitoConcorrencia(
                f'A base de dados permaneceu bloqueada durante '
                f'{TIMEOUT_BLOQUEIO_SEGUNDOS} segundos.'
            ) from erro
        raise
    except IntegrityError as erro:
        sessao.rollback()
        if _eh_bloqueio(erro):
            raise ConflitoConcorrencia('Conflito de bloqueio na base de dados.') from erro
        raise IntegridadeInventario('A base de dados rejeitou a operação por integridade.') from erro
    except Exception:
        sessao.rollback()
        raise
    finally:
        sessao.close()


def _ler(funcao):
    """Executa uma consulta numa sessão própria, sempre fechada no final."""
    sessao = _nova_sessao()
    try:
        return funcao(sessao)
    finally:
        sessao.close()


def _id_utilizador(user_id):
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
        raise ValidacaoInventario('Utilizador inválido.')
    return user_id


def _decimal(valor, campo, *, positivo=False):
    if isinstance(valor, (float, bool)) or not isinstance(valor, (Decimal, int, str)):
        raise ValidacaoInventario(f'{campo} tem de ser Decimal, inteiro ou string decimal; float não é aceite.')
    try:
        numero = valor if isinstance(valor, Decimal) else Decimal(valor)
    except (InvalidOperation, ValueError):
        raise ValidacaoInventario(f'{campo} não é um decimal válido.') from None
    if not numero.is_finite():
        raise ValidacaoInventario(f'{campo} tem de ser finito.')
    casas = _ESCALAS[campo]
    escalado = numero.scaleb(casas)
    if escalado != escalado.to_integral_value():
        raise ValidacaoInventario(f'{campo} admite no máximo {casas} casas decimais.')
    if numero < 0 or (positivo and numero == 0):
        operador = 'positivo' if positivo else 'não negativo'
        raise ValidacaoInventario(f'{campo} tem de ser {operador}.')
    return numero


def _nome(valor, campo, limite):
    if not isinstance(valor, str):
        raise ValidacaoInventario(f'{campo} é obrigatório.')
    valor = valor.strip()
    if not valor or len(valor) > limite:
        raise ValidacaoInventario(f'{campo} tem de conter entre 1 e {limite} caracteres.')
    return valor


def _dto_categoria(modelo):
    return CategoriaDTO(modelo.id, modelo.user_id, modelo.nome,
                        modelo.data_criacao, modelo.data_atualizacao)


def _dto_produto(modelo):
    return ProdutoDTO(modelo.id, modelo.user_id, modelo.categoria_id,
                      modelo.nome, modelo.descricao, modelo.custo_padrao,
                      modelo.preco_padrao, bool(modelo.ativo), bool(modelo.arquivado))


def _dto_variante(modelo):
    return VarianteDTO(modelo.id, modelo.user_id, modelo.produto_id,
                       modelo.sku, modelo.tamanho, modelo.cor, modelo.custo,
                       modelo.preco, modelo.stock_minimo, modelo.unidade,
                       bool(modelo.ativo), bool(modelo.arquivada))


def _dto_movimento(modelo):
    return MovimentoDTO(modelo.id, modelo.user_id, modelo.variante_id,
                        modelo.tipo, modelo.sentido, modelo.quantidade,
                        modelo.motivo, modelo.nota, modelo.data_movimento,
                        modelo.data_criacao)


def _to_historico_global_dto(row) -> HistoricoGlobalDTO:
    """
    Constrói DTO a partir do tuplo (InventarioMovimento, InventarioVariante, InventarioProduto)
    devolvido pelo SELECT explícito de ``listar_movimentos_global``.
    """
    mov, var, prod = row  # tuplo do SELECT explícito
    return HistoricoGlobalDTO(
        id=mov.id,
        data_movimento=mov.data_movimento,
        tipo=mov.tipo,
        sentido=mov.sentido,
        quantidade=mov.quantidade,
        motivo=mov.motivo,
        nota=mov.nota,
        produto_id=prod.id,
        produto_nome=prod.nome,
        produto_arquivado=bool(prod.arquivado),
        variante_id=var.id,
        variante_sku=var.sku,
        variante_tamanho=var.tamanho,
        variante_cor=var.cor,
        unidade=var.unidade,
    )


def _categoria(sessao, user_id, categoria_id):
    item = sessao.scalar(select(InventarioCategoria).where(
        InventarioCategoria.id == categoria_id,
        InventarioCategoria.user_id == user_id,
    ))
    if item is None:
        raise NaoEncontrado('Categoria não encontrada.')
    return item


def _nome_categoria_duplicado(sessao, user_id, nome, excluir_id=None):
    stmt = select(InventarioCategoria).where(InventarioCategoria.user_id == user_id)
    if excluir_id is not None:
        stmt = stmt.where(InventarioCategoria.id != excluir_id)
    existentes = sessao.scalars(stmt).all()
    chave = nome.casefold()
    return any(item.nome.casefold() == chave for item in existentes)


def _produto(sessao, user_id, produto_id):
    item = sessao.scalar(select(InventarioProduto).where(
        InventarioProduto.id == produto_id,
        InventarioProduto.user_id == user_id,
    ))
    if item is None:
        raise NaoEncontrado('Produto não encontrado.')
    return item


def _variante(sessao, user_id, variante_id):
    item = sessao.scalar(select(InventarioVariante).where(
        InventarioVariante.id == variante_id,
        InventarioVariante.user_id == user_id,
    ))
    if item is None:
        raise NaoEncontrado('Variante não encontrada.')
    return item


# ── Categorias ────────────────────────────────────────────────────────────

def criar_categoria(user_id, nome):
    user_id = _id_utilizador(user_id)
    nome = _nome(nome, 'Nome', 100)

    def operacao(sessao):
        if _nome_categoria_duplicado(sessao, user_id, nome):
            raise ValidacaoInventario('Já existe uma categoria com esse nome.')
        item = InventarioCategoria(user_id=user_id, nome=nome)
        sessao.add(item); sessao.flush()
        return _dto_categoria(item)
    return _escrever(operacao)


def alterar_categoria(user_id, categoria_id, nome):
    user_id = _id_utilizador(user_id)
    nome = _nome(nome, 'Nome', 100)

    def operacao(sessao):
        item = _categoria(sessao, user_id, categoria_id)
        if _nome_categoria_duplicado(sessao, user_id, nome, excluir_id=categoria_id):
            raise ValidacaoInventario('Já existe uma categoria com esse nome.')
        item.nome = nome; sessao.flush()
        return _dto_categoria(item)
    return _escrever(operacao)


def listar_categorias(user_id):
    user_id = _id_utilizador(user_id)
    return _ler(lambda sessao: [_dto_categoria(item) for item in sessao.scalars(
        select(InventarioCategoria).where(InventarioCategoria.user_id == user_id)
        .order_by(InventarioCategoria.nome, InventarioCategoria.id)).all()])


def eliminar_categoria(user_id, categoria_id):
    user_id = _id_utilizador(user_id)

    def operacao(sessao):
        item = _categoria(sessao, user_id, categoria_id)
        if sessao.scalar(select(InventarioProduto.id).where(
                InventarioProduto.user_id == user_id,
                InventarioProduto.categoria_id == categoria_id).limit(1)) is not None:
            raise RecursoEmUso('A categoria ainda está associada a produtos.')
        sessao.delete(item); sessao.flush()
        return ResultadoEliminacao(True, False, categoria_id)
    return _escrever(operacao)


# ── Produtos ──────────────────────────────────────────────────────────────

def obter_produto(user_id, produto_id):
    """Devolve o produto do utilizador ou levanta NaoEncontrado."""
    user_id = _id_utilizador(user_id)
    return _ler(lambda sessao: _dto_produto(_produto(sessao, user_id, produto_id)))


def criar_produto(user_id, *, nome, categoria_id=None, descricao=None,
                  custo_padrao=None, preco_padrao=None):
    user_id = _id_utilizador(user_id)
    nome = _nome(nome, 'Nome', 200)
    custo = None if custo_padrao is None else _decimal(custo_padrao, 'custo')
    preco = None if preco_padrao is None else _decimal(preco_padrao, 'preco')

    def operacao(sessao):
        if categoria_id is not None:
            _categoria(sessao, user_id, categoria_id)
        item = InventarioProduto(user_id=user_id, categoria_id=categoria_id,
                                 nome=nome, descricao=descricao,
                                 custo_padrao=custo, preco_padrao=preco)
        sessao.add(item); sessao.flush()
        return _dto_produto(item)
    return _escrever(operacao)


def editar_produto(user_id, produto_id, **campos):
    user_id = _id_utilizador(user_id)
    permitidos = {'nome', 'categoria_id', 'descricao', 'custo_padrao', 'preco_padrao'}
    desconhecidos = set(campos) - permitidos
    if desconhecidos:
        raise ValidacaoInventario(f'Campos não editáveis: {", ".join(sorted(desconhecidos))}.')
    preparados = dict(campos)
    if 'nome' in preparados:
        preparados['nome'] = _nome(preparados['nome'], 'Nome', 200)
    for campo, tipo in (('custo_padrao', 'custo'), ('preco_padrao', 'preco')):
        if campo in preparados and preparados[campo] is not None:
            preparados[campo] = _decimal(preparados[campo], tipo)

    def operacao(sessao):
        item = _produto(sessao, user_id, produto_id)
        if preparados.get('categoria_id') is not None:
            _categoria(sessao, user_id, preparados['categoria_id'])
        for campo, valor in preparados.items():
            setattr(item, campo, valor)
        sessao.flush()
        return _dto_produto(item)
    return _escrever(operacao)


def listar_produtos(user_id, *, incluir_arquivados=True):
    user_id = _id_utilizador(user_id)

    def consulta(sessao):
        stmt = select(InventarioProduto).where(InventarioProduto.user_id == user_id)
        if not incluir_arquivados:
            stmt = stmt.where(InventarioProduto.ativo.is_(True), InventarioProduto.arquivado.is_(False))
        return [_dto_produto(item) for item in sessao.scalars(stmt.order_by(
            InventarioProduto.nome, InventarioProduto.id)).all()]
    return _ler(consulta)


def pesquisar_produtos(user_id, *, termo=None, categoria_id=None, estado='todos'):
    """Pesquisa produtos próprios aplicando filtros directamente na BD."""
    user_id = _id_utilizador(user_id)
    if estado not in ('todos', 'activos', 'arquivados'):
        raise ValidacaoInventario('Estado inválido; use todos, activos ou arquivados.')
    if categoria_id is not None and (
            isinstance(categoria_id, bool)
            or not isinstance(categoria_id, int)
            or categoria_id <= 0):
        raise ValidacaoInventario('Categoria inválida.')
    if termo is not None and not isinstance(termo, str):
        raise ValidacaoInventario('O termo de pesquisa tem de ser texto ou None.')

    termo = termo.strip() if termo is not None else None
    padrao = None
    if termo:
        termo_literal = termo.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
        padrao = f'%{termo_literal}%'

    def consulta(sessao):
        stmt = select(InventarioProduto).where(
            InventarioProduto.user_id == user_id
        )
        if categoria_id is not None:
            _categoria(sessao, user_id, categoria_id)
            stmt = stmt.where(InventarioProduto.categoria_id == categoria_id)
        if padrao is not None:
            stmt = stmt.where(InventarioProduto.nome.ilike(padrao, escape='\\'))
        if estado == 'activos':
            stmt = stmt.where(
                InventarioProduto.ativo.is_(True),
                InventarioProduto.arquivado.is_(False),
            )
        elif estado == 'arquivados':
            stmt = stmt.where(InventarioProduto.arquivado.is_(True))
        return [_dto_produto(item) for item in sessao.scalars(stmt.order_by(
            InventarioProduto.nome, InventarioProduto.id)).all()]

    return _ler(consulta)


def _arquivar_produto(sessao, item):
    # O estado do produto governa: as variantes mantêm o estado que tinham.
    item.ativo = False
    item.arquivado = True
    sessao.flush()
    return _dto_produto(item)


def tem_movimentos_produto(user_id, produto_id):
    """Indica se alguma variante do produto tem movimentos registados."""
    user_id = _id_utilizador(user_id)

    def consulta(sessao):
        _produto(sessao, user_id, produto_id)
        return sessao.scalar(select(InventarioMovimento.id).join(
            InventarioVariante,
            (InventarioVariante.id == InventarioMovimento.variante_id) &
            (InventarioVariante.user_id == InventarioMovimento.user_id),
        ).where(
            InventarioMovimento.user_id == user_id,
            InventarioVariante.produto_id == produto_id,
        ).limit(1)) is not None
    return _ler(consulta)


def arquivar_produto(user_id, produto_id):
    user_id = _id_utilizador(user_id)
    return _escrever(lambda sessao: _arquivar_produto(
        sessao, _produto(sessao, user_id, produto_id)))


def reactivar_produto(user_id, produto_id):
    user_id = _id_utilizador(user_id)

    def operacao(sessao):
        item = _produto(sessao, user_id, produto_id)
        item.ativo = True; item.arquivado = False
        sessao.flush()
        return _dto_produto(item)
    return _escrever(operacao)


def eliminar_produto(user_id, produto_id):
    user_id = _id_utilizador(user_id)

    def operacao(sessao):
        item = _produto(sessao, user_id, produto_id)
        variantes = sessao.scalars(select(InventarioVariante).where(
            InventarioVariante.user_id == user_id,
            InventarioVariante.produto_id == produto_id)).all()
        ids = [variante.id for variante in variantes]
        tem_historico = bool(ids and sessao.scalar(select(InventarioMovimento.id).where(
            InventarioMovimento.user_id == user_id,
            InventarioMovimento.variante_id.in_(ids)).limit(1)) is not None)
        if tem_historico:
            _arquivar_produto(sessao, item)
            return ResultadoEliminacao(False, True, produto_id)
        for variante in variantes:
            sessao.delete(variante)
        sessao.flush()
        sessao.delete(item); sessao.flush()
        return ResultadoEliminacao(True, False, produto_id)
    return _escrever(operacao)


# ── Variantes e SKU ───────────────────────────────────────────────────────

def _normalizar_sku(sessao, user_id, sku, sku_actual=None):
    if sku is None:
        sequencia = sessao.get(InventarioSkuSequencia, user_id)
        if sequencia is None:
            sequencia = InventarioSkuSequencia(user_id=user_id, proximo_numero=1)
            sessao.add(sequencia); sessao.flush()
        numero = sequencia.proximo_numero
        sequencia.proximo_numero = numero + 1
        return f'SPZ-{numero:06d}'
    if not isinstance(sku, str):
        raise ValidacaoInventario('SKU tem de ser texto ou None para geração automática.')
    sku = sku.strip().upper()
    if not sku or len(sku) > 40:
        raise ValidacaoInventario('SKU tem de conter entre 1 e 40 caracteres.')
    if sku.startswith('SPZ-'):
        correspondencia = _SKU_RESERVADO.fullmatch(sku)
        if correspondencia is None:
            raise ValidacaoInventario('O prefixo reservado SPZ- exige pelo menos seis algarismos.')
        numero = int(correspondencia.group(1))
        sku = f'SPZ-{numero:06d}'
        if sku == sku_actual:
            return sku
        sequencia = sessao.get(InventarioSkuSequencia, user_id)
        proximo = sequencia.proximo_numero if sequencia else 1
        if numero == 0 or numero < proximo:
            raise ValidacaoInventario('O número SKU reservado já foi consumido e não pode ser reutilizado.')
        if sequencia is None:
            sequencia = InventarioSkuSequencia(user_id=user_id, proximo_numero=numero + 1)
            sessao.add(sequencia)
        else:
            sequencia.proximo_numero = numero + 1
        sessao.flush()
    return sku


def _normalizar_opcao(valor, campo, limite):
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise ValidacaoInventario(f'{campo} tem de ser texto ou None.')
    valor = valor.strip()
    if not valor or len(valor) > limite:
        raise ValidacaoInventario(f'{campo} vazio ou demasiado longo.')
    return valor


def _validar_produto_activo(produto):
    if not produto.ativo or produto.arquivado:
        raise ValidacaoInventario('O produto tem de estar activo para gerir variantes ou stock.')


def _validar_combinacao(sessao, user_id, produto_id, tamanho, cor, excluir_id=None):
    stmt = select(InventarioVariante.id).where(
        InventarioVariante.user_id == user_id,
        InventarioVariante.produto_id == produto_id,
        InventarioVariante.tamanho.is_(None) if tamanho is None else InventarioVariante.tamanho == tamanho,
        InventarioVariante.cor.is_(None) if cor is None else InventarioVariante.cor == cor,
    )
    if excluir_id is not None:
        stmt = stmt.where(InventarioVariante.id != excluir_id)
    if sessao.scalar(stmt.limit(1)) is not None:
        raise ValidacaoInventario('Já existe uma variante com esta combinação de tamanho e cor.')


def _criar_variante(sessao, user_id, produto, *, sku, tamanho=None, cor=None,
                    custo=None, preco=None, stock_minimo=Decimal('0'), unidade='un'):
    _validar_produto_activo(produto)
    tamanho = _normalizar_opcao(tamanho, 'Tamanho', 50)
    cor = _normalizar_opcao(cor, 'Cor', 50)
    _validar_combinacao(sessao, user_id, produto.id, tamanho, cor)
    custo = None if custo is None else _decimal(custo, 'custo')
    preco = None if preco is None else _decimal(preco, 'preco')
    stock_minimo = _decimal(stock_minimo, 'stock_minimo')
    sku = _normalizar_sku(sessao, user_id, sku)
    if sessao.scalar(select(InventarioVariante.id).where(
            InventarioVariante.user_id == user_id,
            func.upper(InventarioVariante.sku) == sku)) is not None:
        raise ValidacaoInventario('Já existe uma variante com este SKU.')
    unidade = _nome(unidade, 'Unidade', 10)
    item = InventarioVariante(user_id=user_id, produto_id=produto.id, sku=sku,
                              tamanho=tamanho, cor=cor, custo=custo, preco=preco,
                              stock_minimo=stock_minimo, unidade=unidade)
    sessao.add(item); sessao.flush()
    return _dto_variante(item)


def criar_variante(user_id, produto_id, *, sku=None, tamanho=None, cor=None,
                   custo=None, preco=None, stock_minimo=Decimal('0'), unidade='un'):
    user_id = _id_utilizador(user_id)
    return _escrever(lambda sessao: _criar_variante(
        sessao, user_id, _produto(sessao, user_id, produto_id), sku=sku,
        tamanho=tamanho, cor=cor, custo=custo, preco=preco,
        stock_minimo=stock_minimo, unidade=unidade))


def listar_variantes(user_id, produto_id=None, *, incluir_arquivadas=True):
    user_id = _id_utilizador(user_id)

    def consulta(sessao):
        stmt = select(InventarioVariante).where(InventarioVariante.user_id == user_id)
        if produto_id is not None:
            _produto(sessao, user_id, produto_id)
            stmt = stmt.where(InventarioVariante.produto_id == produto_id)
        if not incluir_arquivadas:
            stmt = stmt.where(InventarioVariante.ativo.is_(True),
                              InventarioVariante.arquivada.is_(False))
        return [_dto_variante(item) for item in sessao.scalars(
            stmt.order_by(InventarioVariante.sku, InventarioVariante.id)).all()]
    return _ler(consulta)


def listar_variantes_para_filtro(user_id):
    """
    Retorna todas as variantes activas e não arquivadas do utilizador,
    para popular o select de filtro no histórico global.
    Inclui info do produto para agrupamento/ordenação no template.
    """
    user_id = _id_utilizador(user_id)

    def consulta(sessao):
        return sessao.scalars(select(InventarioVariante).join(
            InventarioProduto,
            (InventarioProduto.id == InventarioVariante.produto_id) &
            (InventarioProduto.user_id == InventarioVariante.user_id),
        ).where(
            InventarioVariante.user_id == user_id,
            InventarioVariante.ativo.is_(True),
            InventarioVariante.arquivada.is_(False),
            InventarioProduto.ativo.is_(True),
            InventarioProduto.arquivado.is_(False),
        ).order_by(
            InventarioProduto.nome,
            InventarioVariante.sku,
        )).all()

    return _ler(consulta)


def editar_variante(user_id, variante_id, **campos):
    user_id = _id_utilizador(user_id)
    permitidos = {'sku', 'tamanho', 'cor', 'custo', 'preco', 'stock_minimo', 'unidade'}
    desconhecidos = set(campos) - permitidos
    if desconhecidos:
        raise ValidacaoInventario(f'Campos não editáveis: {", ".join(sorted(desconhecidos))}.')

    def operacao(sessao):
        item = _variante(sessao, user_id, variante_id)
        if item.arquivada or not item.ativo:
            raise ValidacaoInventario('Uma variante arquivada não pode ser editada.')
        produto = _produto(sessao, user_id, item.produto_id); _validar_produto_activo(produto)
        novos = dict(campos)
        tamanho = _normalizar_opcao(novos.get('tamanho', item.tamanho), 'Tamanho', 50)
        cor = _normalizar_opcao(novos.get('cor', item.cor), 'Cor', 50)
        if 'tamanho' in novos or 'cor' in novos:
            _validar_combinacao(sessao, user_id, item.produto_id, tamanho, cor, excluir_id=item.id)
        if 'sku' in novos:
            sku = _normalizar_sku(sessao, user_id, novos['sku'], sku_actual=item.sku)
            if sessao.scalar(select(InventarioVariante.id).where(
                    InventarioVariante.user_id == user_id,
                    func.upper(InventarioVariante.sku) == sku,
                    InventarioVariante.id != item.id)) is not None:
                raise ValidacaoInventario('Já existe uma variante com este SKU.')
            item.sku = sku
        if 'tamanho' in novos: item.tamanho = tamanho
        if 'cor' in novos: item.cor = cor
        for campo, tipo in (('custo', 'custo'), ('preco', 'preco'), ('stock_minimo', 'stock_minimo')):
            if campo == 'stock_minimo' and campo in novos and novos[campo] is None:
                raise ValidacaoInventario('Stock mínimo é obrigatório.')
            if campo in novos and novos[campo] is not None:
                novos[campo] = _decimal(novos[campo], tipo)
        for campo in ('custo', 'preco', 'stock_minimo', 'unidade'):
            if campo in novos:
                if campo == 'unidade': novos[campo] = _nome(novos[campo], 'Unidade', 10)
                setattr(item, campo, novos[campo])
        sessao.flush()
        return _dto_variante(item)
    return _escrever(operacao)


def criar_variantes_lote(user_id, produto_id, *, tamanhos=None, cores=None,
                         stock_minimo=Decimal('0'), unidade='un', custo=None, preco=None):
    user_id = _id_utilizador(user_id)
    tamanhos = [None] if tamanhos is None else tamanhos
    cores = [None] if cores is None else cores
    if not isinstance(tamanhos, (list, tuple)) or not isinstance(cores, (list, tuple)) or not tamanhos or not cores:
        raise ValidacaoInventario('As listas de tamanhos e cores têm de ser sequências não vazias.')
    tamanhos = [_normalizar_opcao(v, 'Tamanho', 50) for v in tamanhos]
    cores = [_normalizar_opcao(v, 'Cor', 50) for v in cores]
    if len(set(tamanhos)) != len(tamanhos) or len(set(cores)) != len(cores):
        raise ValidacaoInventario('As listas do lote não podem conter valores duplicados.')

    def operacao(sessao):
        produto = _produto(sessao, user_id, produto_id); _validar_produto_activo(produto)
        resultado = []
        for tamanho in tamanhos:
            for cor in cores:
                resultado.append(_criar_variante(
                    sessao, user_id, produto, sku=None, tamanho=tamanho, cor=cor,
                    stock_minimo=stock_minimo, unidade=unidade, custo=custo, preco=preco))
        return resultado
    return _escrever(operacao)


def eliminar_variante(user_id, variante_id):
    user_id = _id_utilizador(user_id)

    def operacao(sessao):
        item = _variante(sessao, user_id, variante_id)
        produto = _produto(sessao, user_id, item.produto_id)
        _validar_produto_activo(produto)
        tem_historico = sessao.scalar(select(InventarioMovimento.id).where(
            InventarioMovimento.user_id == user_id,
            InventarioMovimento.variante_id == variante_id).limit(1)) is not None
        if tem_historico:
            item.ativo = False; item.arquivada = True
            sessao.flush()
            return ResultadoEliminacao(False, True, variante_id)
        sessao.delete(item); sessao.flush()
        return ResultadoEliminacao(True, False, variante_id)
    return _escrever(operacao)


def reactivar_variante(user_id, variante_id):
    user_id = _id_utilizador(user_id)

    def operacao(sessao):
        item = _variante(sessao, user_id, variante_id)
        produto = _produto(sessao, user_id, item.produto_id)
        if not produto.ativo or produto.arquivado:
            raise ValidacaoInventario('Só é possível reactivar variantes de um produto activo.')
        item.ativo = True; item.arquivada = False
        sessao.flush()
        return _dto_variante(item)
    return _escrever(operacao)


# ── Stock e movimentos ────────────────────────────────────────────────────

def _esperar_antes_da_consulta_stock():
    """Ponto sem efeitos para sincronização determinística em testes de corrida."""


def _stock_variantes(sessao, user_id, ids):
    ids = list(dict.fromkeys(ids))
    if not ids:
        return {}
    quantidade_fisica = cast(InventarioMovimento.__table__.c.quantidade, Integer)
    factor = case(
        (InventarioMovimento.tipo == 'entrada', quantidade_fisica),
        (InventarioMovimento.tipo == 'saida', -quantidade_fisica),
        (InventarioMovimento.sentido == 'aumentar', quantidade_fisica),
        else_=-quantidade_fisica,
    )
    stmt = select(InventarioMovimento.variante_id, func.sum(factor)).where(
        InventarioMovimento.user_id == user_id,
        InventarioMovimento.variante_id.in_(ids),
    ).group_by(InventarioMovimento.variante_id)
    linhas = sessao.execute(stmt).all()
    resultado = {variante_id: Decimal(int(total)).scaleb(-3)
                 for variante_id, total in linhas}
    return {variante_id: resultado.get(variante_id, Decimal('0.000')) for variante_id in ids}


def obter_stocks_variantes(user_id, variante_ids):
    user_id = _id_utilizador(user_id)
    ids = list(dict.fromkeys(variante_ids))

    def consulta(sessao):
        existentes = set(sessao.scalars(select(InventarioVariante.id).where(
            InventarioVariante.user_id == user_id,
            InventarioVariante.id.in_(ids))).all()) if ids else set()
        if existentes != set(ids):
            raise NaoEncontrado('Uma ou mais variantes não foram encontradas.')
        return _stock_variantes(sessao, user_id, ids)
    return _ler(consulta)


def obter_stock_variante(user_id, variante_id):
    return obter_stocks_variantes(user_id, [variante_id])[variante_id]


def obter_stock_produto(user_id, produto_id):
    return obter_stocks_produtos(user_id, [produto_id])[produto_id]


def obter_stocks_produtos(user_id, produto_ids):
    user_id = _id_utilizador(user_id)
    ids = list(dict.fromkeys(produto_ids))

    def consulta(sessao):
        produtos = set(sessao.scalars(select(InventarioProduto.id).where(
            InventarioProduto.user_id == user_id,
            InventarioProduto.id.in_(ids))).all()) if ids else set()
        if produtos != set(ids):
            raise NaoEncontrado('Um ou mais produtos não foram encontrados.')
        variantes = sessao.execute(select(InventarioVariante.id, InventarioVariante.produto_id).where(
            InventarioVariante.user_id == user_id,
            InventarioVariante.produto_id.in_(ids))).all() if ids else []
        stocks = _stock_variantes(sessao, user_id, [v_id for v_id, _ in variantes])
        resultado = {produto_id: Decimal('0.000') for produto_id in ids}
        for variante_id, produto_id in variantes:
            resultado[produto_id] += stocks[variante_id]
        return resultado
    return _ler(consulta)


def obter_estado_stock(user_id, variante_id):
    quantidade, minimo = _ler(lambda sessao: (
        _stock_variantes(sessao, user_id, [
            _variante(sessao, _id_utilizador(user_id), variante_id).id])[variante_id],
        sessao.scalar(select(InventarioVariante.stock_minimo).where(
            InventarioVariante.id == variante_id,
            InventarioVariante.user_id == user_id))))
    if quantidade == 0:
        return 'esgotado'
    if quantidade <= minimo:
        return 'stock_baixo'
    return 'normal'


def listar_movimentos(user_id, variante_id, *, tipo=None, motivo=None,
                      data_de=None, data_ate=None, pagina=1, por_pagina=25):
    """Lista movimentos de uma variante com paginação e filtros."""
    user_id = _id_utilizador(user_id)

    try:
        pagina = int(pagina)
    except (TypeError, ValueError):
        raise ValidacaoInventario('Página inválida.')
    if pagina < 1:
        raise ValidacaoInventario('A página deve ser superior a zero.')

    try:
        por_pagina = int(por_pagina)
    except (TypeError, ValueError):
        raise ValidacaoInventario('Resultados por página inválidos.')
    if por_pagina < 1:
        raise ValidacaoInventario('Resultados por página devem ser superiores a zero.')
    if por_pagina > 100:
        por_pagina = 100

    if tipo is not None and tipo not in {'entrada', 'saida', 'ajuste'}:
        raise ValidacaoInventario('Tipo de movimento inválido.')
    if motivo is not None and motivo not in _MOTIVOS:
        raise ValidacaoInventario('Motivo de movimento inválido.')

    if data_de is not None:
        if isinstance(data_de, str):
            try:
                data_de = datetime.fromisoformat(data_de)
            except ValueError:
                raise ValidacaoInventario('Data de início inválida.')
        elif not isinstance(data_de, datetime):
            raise ValidacaoInventario('Data de início inválida.')
    if data_ate is not None:
        if isinstance(data_ate, str):
            try:
                data_ate = datetime.fromisoformat(data_ate)
            except ValueError:
                raise ValidacaoInventario('Data de fim inválida.')
        elif not isinstance(data_ate, datetime):
            raise ValidacaoInventario('Data de fim inválida.')
    if data_de is not None and data_ate is not None and data_de > data_ate:
        raise ValidacaoInventario('A data de início não pode ser posterior à data de fim.')

    def consulta(sessao):
        _variante(sessao, user_id, variante_id)

        base = select(InventarioMovimento).where(
            InventarioMovimento.user_id == user_id,
            InventarioMovimento.variante_id == variante_id,
        )
        if tipo is not None:
            base = base.where(InventarioMovimento.tipo == tipo)
        if motivo is not None:
            base = base.where(InventarioMovimento.motivo == motivo)
        if data_de is not None:
            base = base.where(InventarioMovimento.data_movimento >= data_de)
        if data_ate is not None:
            base = base.where(InventarioMovimento.data_movimento <= data_ate)

        total = sessao.scalar(select(func.count()).select_from(base.subquery())) or 0

        stmt = base.order_by(
            InventarioMovimento.data_movimento.desc(),
            InventarioMovimento.id.desc(),
        ).offset((pagina - 1) * por_pagina).limit(por_pagina)

        itens = [_dto_movimento(linha) for linha in sessao.scalars(stmt).all()]

        total_paginas = (total + por_pagina - 1) // por_pagina if total else 0

        return {
            'itens': itens,
            'total': total,
            'pagina': pagina,
            'por_pagina': por_pagina,
            'total_paginas': total_paginas,
        }

    return _ler(consulta)


def listar_movimentos_global(user_id, *, termo=None, produto_id=None, variante_id=None,
                             tipo=None, motivo=None, data_de=None, data_ate=None,
                             pagina=1, por_pagina=25):
    """
    Lista todos os movimentos do utilizador com JOIN a variantes e produtos.
    Seleciona explicitamente os 3 modelos para construção do DTO.
    O filtro `data_ate` usa limite superior exclusivo (acrescenta 1 minuto)
    para incluir todos os segundos do minuto selecionado no `datetime-local`.
    Retorna dict: {itens: list[HistoricoGlobalDTO], total, pagina, por_pagina, total_paginas}
    """
    user_id = _id_utilizador(user_id)

    # Validação de paginação (reutilizar lógica existente)
    try:
        pagina = int(pagina)
    except (TypeError, ValueError):
        raise ValidacaoInventario('Página inválida.')
    if pagina < 1:
        raise ValidacaoInventario('A página deve ser superior a zero.')

    try:
        por_pagina = int(por_pagina)
    except (TypeError, ValueError):
        raise ValidacaoInventario('Resultados por página inválidos.')
    if por_pagina < 1:
        raise ValidacaoInventario('Resultados por página devem ser superiores a zero.')
    if por_pagina > 100:
        por_pagina = 100

    # Validação de filtros controlados
    if tipo is not None and tipo not in {'entrada', 'saida', 'ajuste'}:
        raise ValidacaoInventario('Tipo de movimento inválido.')
    if motivo is not None and motivo not in _MOTIVOS:
        raise ValidacaoInventario('Motivo de movimento inválido.')

    # Parsing de datas
    if data_de is not None:
        if isinstance(data_de, str):
            try:
                data_de = datetime.fromisoformat(data_de)
            except ValueError:
                raise ValidacaoInventario('Data de início inválida.')
        elif not isinstance(data_de, datetime):
            raise ValidacaoInventario('Data de início inválida.')
    if data_ate is not None:
        if isinstance(data_ate, str):
            try:
                data_ate = datetime.fromisoformat(data_ate)
            except ValueError:
                raise ValidacaoInventario('Data de fim inválida.')
        elif not isinstance(data_ate, datetime):
            raise ValidacaoInventario('Data de fim inválida.')
        # Ajuste: limite superior exclusivo — acrescenta 1 minuto
        # datetime-local tem precisão de minutos; assim incluímos todos os segundos do minuto selecionado
        data_ate = data_ate + timedelta(minutes=1)
    if data_de is not None and data_ate is not None and data_de >= data_ate:
        # data_ate já tem +1min; comparar com >= para detectar intervalo inválido ou vazio
        raise ValidacaoInventario('A data de início não pode ser posterior ou igual à data de fim.')

    def consulta(sessao):
        # Base query com SELECT explícito dos 3 modelos + JOINs
        base = select(
            InventarioMovimento,
            InventarioVariante,
            InventarioProduto
        ).join(
            InventarioVariante,
            (InventarioVariante.id == InventarioMovimento.variante_id) &
            (InventarioVariante.user_id == InventarioMovimento.user_id)
        ).join(
            InventarioProduto,
            (InventarioProduto.id == InventarioVariante.produto_id) &
            (InventarioProduto.user_id == InventarioVariante.user_id)
        ).where(
            InventarioMovimento.user_id == user_id
        )

        # Filtros
        if termo:
            termo_like = f'%{termo}%'
            base = base.where(
                or_(
                    InventarioProduto.nome.ilike(termo_like),
                    InventarioVariante.sku.ilike(termo_like),
                    InventarioVariante.tamanho.ilike(termo_like),
                    InventarioVariante.cor.ilike(termo_like),
                )
            )
        if produto_id is not None:
            base = base.where(InventarioVariante.produto_id == produto_id)
        if variante_id is not None:
            base = base.where(InventarioMovimento.variante_id == variante_id)
        if tipo is not None:
            base = base.where(InventarioMovimento.tipo == tipo)
        if motivo is not None:
            base = base.where(InventarioMovimento.motivo == motivo)
        if data_de is not None:
            base = base.where(InventarioMovimento.data_movimento >= data_de)
        if data_ate is not None:
            # Limite superior EXCLUSIVO: data_movimento < data_ate (já ajustado +1min)
            base = base.where(InventarioMovimento.data_movimento < data_ate)

        # Total para paginação (count na subquery mantém JOINs e filtros)
        total = sessao.scalar(select(func.count()).select_from(base.subquery())) or 0

        # Ordenação determinística + paginação
        stmt = base.order_by(
            InventarioMovimento.data_movimento.desc(),
            InventarioMovimento.id.desc(),
        ).offset((pagina - 1) * por_pagina).limit(por_pagina)

        # Converter para DTO — row é tuplo (mov, var, prod)
        itens = [_to_historico_global_dto(row) for row in sessao.execute(stmt).all()]

        total_paginas = (total + por_pagina - 1) // por_pagina if total else 0

        return {
            'itens': itens,
            'total': total,
            'pagina': pagina,
            'por_pagina': por_pagina,
            'total_paginas': total_paginas,
        }

    return _ler(consulta)


def _listar_por_estado(user_id, *, esgotadas):
    user_id = _id_utilizador(user_id)

    def consulta(sessao):
        variantes = sessao.scalars(select(InventarioVariante).join(
            InventarioProduto,
            (InventarioProduto.id == InventarioVariante.produto_id) &
            (InventarioProduto.user_id == InventarioVariante.user_id),
        ).where(InventarioVariante.user_id == user_id,
                InventarioVariante.ativo.is_(True),
                InventarioVariante.arquivada.is_(False),
                InventarioProduto.ativo.is_(True),
                InventarioProduto.arquivado.is_(False))).all()
        stocks = _stock_variantes(sessao, user_id, [v.id for v in variantes])
        resultado = []
        for variante in variantes:
            stock = stocks[variante.id]
            if (stock == 0) if esgotadas else (stock > 0 and stock <= variante.stock_minimo):
                resultado.append(VarianteStockDTO(_dto_variante(variante), stock))
        return resultado
    return _ler(consulta)


def listar_stock_baixo(user_id):
    return _listar_por_estado(user_id, esgotadas=False)


def listar_esgotadas(user_id):
    return _listar_por_estado(user_id, esgotadas=True)


def _registar_movimento(sessao, user_id, variante_id, *, tipo, sentido,
                        quantidade, motivo, nota=None, data_movimento=None):
    variante = _variante(sessao, user_id, variante_id)
    produto = _produto(sessao, user_id, variante.produto_id)
    _validar_produto_activo(produto)
    if not variante.ativo or variante.arquivada:
        raise ValidacaoInventario('A variante tem de estar activa para registar movimentos.')
    if not isinstance(motivo, str) or motivo not in _MOTIVOS:
        raise ValidacaoInventario('Motivo de movimento inválido.')
    quantidade = _decimal(quantidade, 'quantidade', positivo=True)
    if not isinstance(tipo, str) or tipo not in {'entrada', 'saida', 'ajuste'}:
        raise ValidacaoInventario('Tipo de movimento inválido.')
    if (tipo == 'ajuste' and (not isinstance(sentido, str) or sentido not in {'aumentar', 'diminuir'})) or (tipo != 'ajuste' and sentido is not None):
        raise ValidacaoInventario('Sentido inválido para o tipo de movimento.')
    if tipo == 'saida' or (tipo == 'ajuste' and sentido == 'diminuir'):
        _esperar_antes_da_consulta_stock()
        stock_actual = _stock_variantes(sessao, user_id, [variante_id])[variante_id]
        if quantidade > stock_actual:
            raise StockInsuficiente('A operação deixaria o stock negativo.')
    movimento = InventarioMovimento(
        user_id=user_id, variante_id=variante_id, tipo=tipo, sentido=sentido,
        quantidade=quantidade, motivo=motivo, nota=nota,
        data_movimento=data_movimento or datetime.utcnow())
    sessao.add(movimento); sessao.flush()
    return _dto_movimento(movimento)


def registar_entrada(user_id, variante_id, quantidade, *, motivo, nota=None, data_movimento=None):
    user_id = _id_utilizador(user_id)
    return _escrever(lambda sessao: _registar_movimento(
        sessao, user_id, variante_id, tipo='entrada', sentido=None,
        quantidade=quantidade, motivo=motivo, nota=nota, data_movimento=data_movimento))


def registar_saida(user_id, variante_id, quantidade, *, motivo, nota=None, data_movimento=None):
    user_id = _id_utilizador(user_id)
    return _escrever(lambda sessao: _registar_movimento(
        sessao, user_id, variante_id, tipo='saida', sentido=None,
        quantidade=quantidade, motivo=motivo, nota=nota, data_movimento=data_movimento))


def registar_ajuste(user_id, variante_id, quantidade, *, sentido, motivo,
                    nota=None, data_movimento=None):
    user_id = _id_utilizador(user_id)
    return _escrever(lambda sessao: _registar_movimento(
        sessao, user_id, variante_id, tipo='ajuste', sentido=sentido,
        quantidade=quantidade, motivo=motivo, nota=nota, data_movimento=data_movimento))


def custo_efectivo(user_id, variante_id):
    return _valor_efectivo(user_id, variante_id, 'custo', 'custo_padrao')


def preco_efectivo(user_id, variante_id):
    return _valor_efectivo(user_id, variante_id, 'preco', 'preco_padrao')


def _valor_efectivo(user_id, variante_id, campo_variante, campo_produto):
    user_id = _id_utilizador(user_id)

    def consulta(sessao):
        variante = _variante(sessao, user_id, variante_id)
        produto = _produto(sessao, user_id, variante.produto_id)
        valor = getattr(variante, campo_variante)
        if valor is not None:
            return ValorEfectivo(valor, 'variante')
        valor = getattr(produto, campo_produto)
        return ValorEfectivo(valor, 'produto' if valor is not None else None)
    return _ler(consulta)


def corrigir_stock_para(user_id, variante_id, quantidade_contada, stock_esperado):
    """Compara stock actual com stock_esperado e grava ajuste na MESMA transação.

    - Se stock_actual != stock_esperado → levanta StockAlterado (sem escrever).
    - Se quantidade_contada == stock_actual → devolve ResultadoCorrecao sem movimento.
    - Caso contrário grava ajuste (contagem) via _registar_movimento na mesma sessão.
    """
    user_id = _id_utilizador(user_id)
    quantidade_contada = _decimal(quantidade_contada, 'quantidade_contada', positivo=False)
    stock_esperado = _decimal(stock_esperado, 'stock_esperado', positivo=False)

    def operacao(sessao):
        variante = _variante(sessao, user_id, variante_id)
        produto = _produto(sessao, user_id, variante.produto_id)
        _validar_produto_activo(produto)
        if not variante.ativo or variante.arquivada:
            raise ValidacaoInventario('Este artigo já não está disponível para operações.')
        _esperar_antes_da_consulta_stock()
        stock_actual = _stock_variantes(sessao, user_id, [variante_id])[variante_id]
        if stock_actual != stock_esperado:
            raise StockAlterado('O stock foi alterado por outra operação. Tente novamente.')
        if quantidade_contada == stock_actual:
            return ResultadoCorrecao(stock_actual, quantidade_contada, None)
        diferenca = quantidade_contada - stock_actual
        sentido = 'aumentar' if diferenca > 0 else 'diminuir'
        mov_dto = _registar_movimento(
            sessao, user_id, variante_id,
            tipo='ajuste', sentido=sentido,
            quantidade=abs(diferenca), motivo='contagem', nota=None)
        return ResultadoCorrecao(stock_actual, quantidade_contada, mov_dto)

    return _escrever(operacao)


def editar_movimento(*args, **kwargs):
    raise MovimentoImutavel('Movimentos são imutáveis; registe um movimento compensatório.')


def eliminar_movimento(*args, **kwargs):
    raise MovimentoImutavel('Movimentos são imutáveis; registe um movimento compensatório.')
