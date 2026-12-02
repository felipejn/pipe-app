"""Persistência do sistema de tarefas — BD própria, separada da funcional.

Guarda histórico de execuções (`task_execution`), configurações de agendamento
(`task_config`), pedidos manuais (`task_pedido`), heartbeat do worker
(`task_heartbeat`) e histórico de backups (`backup_registo`) num SQLite próprio
(`instance/tasks.db` por omissão).

Decisões de desenho (Etapa 1 aprovada):
- Engine SQLAlchemy própria, independente do Flask-SQLAlchemy — o scheduler
  não depende da app web.
- Ficheiros nascem em `journal_mode=WAL` com `busy_timeout=5000` (leituras
  concorrentes web+worker). As PRAGMAs são registadas APENAS nestas engines —
  a BD funcional `pipe.db` só muda para WAL numa operação controlada com
  backup e verificação (fase de deploy), nunca aqui.
- Horas armazenadas em UTC sem fuso (formato neutro para comparações); os
  horários de negócio usam Europe/Lisbon na camada de agendamento.
- Nunca cria esquemas em `instance/` nos testes: `TestingConfig` usa memória.
"""
import os
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import (Boolean, Date, DateTime, Float, Integer, String, Text,
                        UniqueConstraint, create_engine, event, select,
                        update)
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import (DeclarativeBase, Mapped, Session, mapped_column,
                            sessionmaker)
from sqlalchemy.pool import StaticPool

# ── Estados (espelham o briefing 4.4 + recuperação) ────────────────────────
ESTADOS_EXECUCAO = ('pendente', 'em_execucao', 'sucesso', 'falha',
                    'cancelada', 'bloqueada', 'interrompida', 'ignorada')
ESTADOS_PEDIDO = ('pendente', 'reclamado', 'processado', 'falhou',
                  'abandonado', 'cancelado')
ORIGENS = ('auto', 'manual')


def _agora_actual() -> datetime:
    """UTC sem fuso — neutro para armazenamento e comparações."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def agora() -> datetime:
    """Momento actual (UTC sem fuso)."""
    return _agora_actual()


class Base(DeclarativeBase):
    pass


class TaskRun(Base):
    """Uma execução (ou tentativa reutilizada) de uma tarefa."""

    __tablename__ = 'task_execution'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_id: Mapped[str] = mapped_column(String(80), nullable=False,
                                         index=True)
    # Reservada ANTES do corpo da tarefa correr; única por tarefa (índice
    # composto abaixo — não `unique=True`, que seria global entre tarefas).
    chave_idempotencia: Mapped[str] = mapped_column(String(160),
                                                    nullable=True)
    estado: Mapped[str] = mapped_column(String(20), nullable=False,
                                        default='pendente')
    origem: Mapped[str] = mapped_column(String(10), nullable=False,
                                        default='auto')
    inicio: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    fim: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    duracao_ms: Mapped[int] = mapped_column(Integer, nullable=True)
    mensagem: Mapped[str] = mapped_column(Text, nullable=True)
    erro: Mapped[str] = mapped_column(Text, nullable=True)
    tentativas: Mapped[int] = mapped_column(Integer, nullable=False,
                                            default=0)
    pedido_id: Mapped[int] = mapped_column(Integer, nullable=True)

    __table_args__ = (
        UniqueConstraint('task_id', 'chave_idempotencia',
                         name='uq_execucao_task_chave'),
    )


class TaskConfig(Base):
    """Override de agendamento/activação por tarefa (JSON em `agendamento`)."""

    __tablename__ = 'task_config'

    task_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    agendamento: Mapped[str] = mapped_column(Text, nullable=True)
    activa: Mapped[bool] = mapped_column(Boolean, nullable=False,
                                         default=True)
    timeout_s: Mapped[float] = mapped_column(Float, nullable=True)
    tentativas_max: Mapped[int] = mapped_column(Integer, nullable=True)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class TaskPedido(Base):
    """Pedido vindo da aplicação web (execução manual, toggle, agendamento)."""

    __tablename__ = 'task_pedido'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_id: Mapped[str] = mapped_column(String(80), nullable=False,
                                         index=True)
    tipo: Mapped[str] = mapped_column(String(30), nullable=False,
                                      default='manual')
    estado: Mapped[str] = mapped_column(String(20), nullable=False,
                                        default='pendente')
    criado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    worker_id: Mapped[str] = mapped_column(String(64), nullable=True)
    reclamado_em: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    lease_expira_em: Mapped[datetime] = mapped_column(DateTime,
                                                      nullable=True)
    tentativas: Mapped[int] = mapped_column(Integer, nullable=False,
                                            default=0)
    # Execução responsável pelo pedido (rastreio de pedidos abandonados).
    execucao_id: Mapped[int] = mapped_column(Integer, nullable=True)
    erro: Mapped[str] = mapped_column(Text, nullable=True)


class Heartbeat(Base):
    """Sinal de vida do worker (base da monitorização futura)."""

    __tablename__ = 'task_heartbeat'

    worker_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime,
                                                    nullable=False)


class BackupRegisto(Base):
    """Histórico de backups da BD funcional; vive exclusivamente em tasks.db.

    Guarda o resultado completo (cópia, integridade, SHA-256, restauro e
    retenção) porque `task_execution.mensagem` está limitada a 2000
    caracteres e não serve para diagnóstico de backups.
    """

    __tablename__ = 'backup_registo'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False,
                                                index=True)
    origem: Mapped[str] = mapped_column(String(16), nullable=False,
                                        default='agendada')
    execucao_id: Mapped[int] = mapped_column(Integer, nullable=True)
    ficheiro: Mapped[str] = mapped_column(String(255), nullable=True,
                                          index=True)
    caminho: Mapped[str] = mapped_column(Text, nullable=True)
    tamanho_bytes: Mapped[int] = mapped_column(Integer, nullable=True)
    sha256: Mapped[str] = mapped_column(String(64), nullable=True)
    tabelas_json: Mapped[str] = mapped_column(Text, nullable=True)
    estado_criacao: Mapped[str] = mapped_column(String(16), nullable=False,
                                                default='falha')
    integridade: Mapped[str] = mapped_column(String(16), nullable=False,
                                             default='nao_verificada')
    integridade_detalhe: Mapped[str] = mapped_column(Text, nullable=True)
    restauro: Mapped[str] = mapped_column(String(16), nullable=False,
                                          default='nao_testado')
    restauro_detalhe: Mapped[str] = mapped_column(Text, nullable=True)
    retencao: Mapped[str] = mapped_column(String(16), nullable=False,
                                          default='ignorada')
    retencao_detalhe: Mapped[str] = mapped_column(Text, nullable=True)
    erro: Mapped[str] = mapped_column(Text, nullable=True)
    duracao_ms: Mapped[int] = mapped_column(Integer, nullable=True)
    valido: Mapped[bool] = mapped_column(Boolean, nullable=False,
                                         default=False)
    eliminado_em: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    retencao_motivo: Mapped[str] = mapped_column(Text, nullable=True)


class EuromilhoesSorteio(Base):
    """Coordenação persistente de um sorteio; vive exclusivamente em tasks.db."""
    __tablename__ = 'euromilhoes_sorteios'

    data_sorteio: Mapped[date] = mapped_column(Date, primary_key=True)
    estado: Mapped[str] = mapped_column(String(32), nullable=False,
                                        default='aguarda_resultados')
    proxima_consulta: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    lease_owner: Mapped[str] = mapped_column(String(64), nullable=True)
    lease_expira_em: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    erro: Mapped[str] = mapped_column(Text, nullable=True)
    resultados_json: Mapped[str] = mapped_column(Text, nullable=True)


class EuromilhoesEntrega(Base):
    """Estado independente de entrega por sorteio, utilizador e canal."""
    __tablename__ = 'euromilhoes_entregas'
    __table_args__ = (UniqueConstraint(
        'data_sorteio', 'user_id', 'canal', name='uq_euro_entrega'),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    data_sorteio: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    canal: Mapped[str] = mapped_column(String(16), nullable=False)
    estado: Mapped[str] = mapped_column(String(24), nullable=False,
                                        default='pendente')
    tentativas: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    proxima_tentativa: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    message_id: Mapped[str] = mapped_column(String(128), nullable=True)
    erro: Mapped[str] = mapped_column(Text, nullable=True)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime, nullable=False)


# ── Engines e sessões (cache por URI) ──────────────────────────────────────

_ENGINES: dict = {}
_FABRICAS: dict = {}


def uri_padrao() -> str:
    """URI da BD de tarefas: variável de ambiente > app Flask > config."""
    uri = os.environ.get('TASKS_DATABASE_URI')
    if uri:
        return uri
    try:
        from flask import current_app
        if current_app and 'TASKS_DATABASE_URI' in current_app.config:
            return current_app.config['TASKS_DATABASE_URI']
    except RuntimeError:
        pass  # fora de contexto de aplicação
    from config import Config
    return Config.TASKS_DATABASE_URI


def _aplicar_pragmas(ligacao, _registo):
    """busy_timeout em todas as ligações das engines do scheduler."""
    cursor = ligacao.cursor()
    try:
        cursor.execute('PRAGMA busy_timeout=5000')
        # journal_mode=WAL é aplicado em criar_esquema() para ficheiros —
        # decisão persistente do ficheiro, nunca forçada por ligação.
    finally:
        cursor.close()


def obter_engine(uri: str = None) -> Engine:
    uri = uri or uri_padrao()
    if uri in _ENGINES:
        return _ENGINES[uri]
    kwargs = {'connect_args': {'check_same_thread': False, 'timeout': 5}}
    if ':memory:' in uri:
        kwargs['poolclass'] = StaticPool
    engine = create_engine(uri, **kwargs)
    event.listen(engine, 'connect', _aplicar_pragmas)
    _ENGINES[uri] = engine
    return engine


def obter_sessao(uri: str = None) -> Session:
    uri = uri or uri_padrao()
    if uri not in _FABRICAS:
        _FABRICAS[uri] = sessionmaker(bind=obter_engine(uri),
                                      expire_on_commit=False)
    return _FABRICAS[uri]()


def criar_esquema(uri: str = None) -> None:
    """Cria as tabelas (e activa WAL em ficheiros — BD nova, sem risco)."""
    uri = uri or uri_padrao()
    engine = obter_engine(uri)
    if ':memory:' not in uri:
        with engine.begin() as ligacao:
            ligacao.exec_driver_sql('PRAGMA journal_mode=WAL')
    Base.metadata.create_all(engine)


def limpar_cache() -> None:
    """Fecha e esquece as engines (apenas para testes)."""
    for engine in _ENGINES.values():
        engine.dispose()
    _ENGINES.clear()
    _FABRICAS.clear()


# ── Operações de persistência ──────────────────────────────────────────────

def criar_execucao(sessao: Session, *, task_id: str, origem: str = 'auto',
                   estado: str = 'pendente', pedido_id: int = None,
                   agora: datetime = None) -> TaskRun:
    run = TaskRun(task_id=task_id, estado=estado, origem=origem,
                  inicio=agora or _agora_actual(), tentativas=0,
                  pedido_id=pedido_id)
    sessao.add(run)
    sessao.flush()
    return run


def reservar_execucao(sessao: Session, *, task_id: str, chave: str,
                      origem: str = 'auto', pedido_id: int = None,
                      agora: datetime = None) -> TaskRun:
    """Reserva a chave de idempotência ANTES do corpo da tarefa correr.

    Devolve a execução com `estado='em_execucao'` ou `None` quando a chave já
    está reservada (índice único `(task_id, chave_idempotencia)`). O chamador
    faz `commit()`; em caso de conflito a sessão é rebobinada aqui.
    """
    run = TaskRun(task_id=task_id, chave_idempotencia=chave,
                  estado='em_execucao', origem=origem,
                  inicio=agora or _agora_actual(), tentativas=1,
                  pedido_id=pedido_id)
    sessao.add(run)
    try:
        sessao.flush()
    except IntegrityError:
        sessao.rollback()
        return None
    return run


def criar_pedido(sessao: Session, *, task_id: str, tipo: str = 'manual',
                 agora: datetime = None) -> TaskPedido:
    pedido = TaskPedido(task_id=task_id, tipo=tipo, estado='pendente',
                        criado_em=agora or _agora_actual(), tentativas=0)
    sessao.add(pedido)
    sessao.flush()
    return pedido


def reclamar_pedido(sessao: Session, *, pedido_id: int, worker_id: str,
                    lease_s: int, agora: datetime = None) -> TaskPedido:
    """Reclama atomicamente um pedido pendente (só um worker ganha)."""
    momento = agora or _agora_actual()
    stmt = (
        update(TaskPedido)
        .where(TaskPedido.id == pedido_id,
               TaskPedido.estado == 'pendente')
        .values(estado='reclamado', worker_id=worker_id,
                reclamado_em=momento,
                lease_expira_em=momento + timedelta(seconds=lease_s),
                tentativas=TaskPedido.tentativas + 1, erro=None)
        .execution_options(synchronize_session=False)
    )
    resultado = sessao.execute(stmt)
    if resultado.rowcount != 1:
        return None
    return sessao.get(TaskPedido, pedido_id, populate_existing=True)


def recuperar_pedidos(sessao: Session, *, agora: datetime = None,
                      tentativas_max: int = 3) -> dict:
    """Recupera pedidos abandonados (lease expirada).

    - `tentativas < tentativas_max` → volta a `pendente` (reenfileirado);
    - caso contrário → `abandonado` (fila morta, com motivo).
    """
    momento = agora or _agora_actual()
    abandonados = 0
    reenfileirados = 0
    linhas = sessao.execute(
        select(TaskPedido).where(
            TaskPedido.estado == 'reclamado',
            TaskPedido.lease_expira_em < momento)).scalars().all()
    for pedido in linhas:
        if pedido.tentativas >= tentativas_max:
            pedido.estado = 'abandonado'
            pedido.erro = (f'lease expirada; limite de {tentativas_max} '
                           'tentativas atingido')
            abandonados += 1
        else:
            pedido.estado = 'pendente'
            pedido.erro = 'lease expirada; reenfileirado'
            reenfileirados += 1
    return {'reenfileirados': reenfileirados, 'abandonados': abandonados}


def reconciliar_execucoes(sessao: Session, *,
                          agora: datetime = None) -> int:
    """Marca execuções órfãs `em_execucao` como `interrompida`.

    Chamar no arranque do worker: um processo morto no meio de uma execução
    não pode deixar a tarefa «ocupada» para sempre.
    """
    momento = agora or _agora_actual()
    orfas = sessao.execute(
        select(TaskRun).where(
            TaskRun.estado == 'em_execucao')).scalars().all()
    for run in orfas:
        run.estado = 'interrompida'
        run.fim = momento
        run.erro = 'interrompida por reinício do worker'
        if run.inicio:
            run.duracao_ms = max(
                0, int((momento - run.inicio).total_seconds() * 1000))
    return len(orfas)


def registar_backup(sessao: Session, *, criado_em: datetime = None,
                    origem: str = 'agendada', execucao_id: int = None,
                    ficheiro: str = None, caminho: str = None,
                    tamanho_bytes: int = None, sha256: str = None,
                    tabelas_json: str = None, estado_criacao: str = 'falha',
                    integridade: str = 'nao_verificada',
                    integridade_detalhe: str = None,
                    restauro: str = 'nao_testado',
                    restauro_detalhe: str = None,
                    retencao: str = 'ignorada', retencao_detalhe: str = None,
                    erro: str = None, duracao_ms: int = None,
                    valido: bool = False) -> BackupRegisto:
    registo = BackupRegisto(
        criado_em=criado_em or _agora_actual(), origem=origem,
        execucao_id=execucao_id, ficheiro=ficheiro, caminho=caminho,
        tamanho_bytes=tamanho_bytes, sha256=sha256,
        tabelas_json=tabelas_json, estado_criacao=estado_criacao,
        integridade=integridade, integridade_detalhe=integridade_detalhe,
        restauro=restauro, restauro_detalhe=restauro_detalhe,
        retencao=retencao, retencao_detalhe=retencao_detalhe, erro=erro,
        duracao_ms=duracao_ms, valido=valido)
    sessao.add(registo)
    sessao.flush()
    return registo


def obter_config(sessao: Session, task_id: str) -> TaskConfig:
    return sessao.get(TaskConfig, task_id)


def guardar_config(sessao: Session, *, task_id: str, agendamento: str = None,
                   activa: bool = None, timeout_s: float = None,
                   tentativas_max: int = None,
                   agora: datetime = None) -> TaskConfig:
    """Upsert da configuração; `None` significa «não alterar» esse campo."""
    momento = agora or _agora_actual()
    config = sessao.get(TaskConfig, task_id)
    if config is None:
        config = TaskConfig(task_id=task_id, agendamento=agendamento,
                            activa=True if activa is None else activa,
                            timeout_s=timeout_s,
                            tentativas_max=tentativas_max,
                            atualizado_em=momento)
        sessao.add(config)
        sessao.flush()
        return config
    if agendamento is not None:
        config.agendamento = agendamento
    if activa is not None:
        config.activa = activa
    if timeout_s is not None:
        config.timeout_s = timeout_s
    if tentativas_max is not None:
        config.tentativas_max = tentativas_max
    config.atualizado_em = momento
    return config


def registar_heartbeat(sessao: Session, worker_id: str,
                       agora: datetime = None) -> Heartbeat:
    momento = agora or _agora_actual()
    batida = sessao.get(Heartbeat, worker_id)
    if batida is None:
        batida = Heartbeat(worker_id=worker_id, atualizado_em=momento)
        sessao.add(batida)
    else:
        batida.atualizado_em = momento
    sessao.flush()
    return batida


def obter_heartbeat(sessao: Session, worker_id: str) -> Heartbeat:
    return sessao.get(Heartbeat, worker_id)
