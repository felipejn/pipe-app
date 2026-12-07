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

from __future__ import annotations
import os
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import (Boolean, CheckConstraint, Date, DateTime, Float,
                        ForeignKeyConstraint, Integer, String, Text,
                        UniqueConstraint, create_engine, event, select,
                        text, update)
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from typing import Any, Optional

from sqlalchemy.orm import (DeclarativeBase, Mapped, Session, mapped_column,
                            sessionmaker)
from sqlalchemy.pool import StaticPool

from app.tasks.process_identity import (
    IdentidadeProcesso,
    PROCESSO_TERMINADO,
    classificar_identidade,
)
from app.tasks.registry import ErroRegisto, obter_task

# ── Estados (espelham o briefing 4.4 + recuperação) ────────────────────────
ESTADOS_EXECUCAO = ('pendente', 'em_execucao', 'sucesso', 'falha',
                    'cancelada', 'bloqueada', 'interrompida', 'ignorada')
ESTADOS_PEDIDO = ('pendente', 'reclamado', 'processado', 'falhou',
                  'abandonado', 'cancelado')
ORIGENS = ('auto', 'manual')

# Ação de auditoria para reconciliação segura de execuções e reservas.
_ACAO_RECONCILIACAO = 'reconciliar'

# ── Estados da fila de tarefas (Etapa 1) ─────────────────────────────────────
ESTADOS_AUTORIZACAO = ('bloqueada', 'autorizada', 'suspensa')
ESTADOS_OPERACIONAIS = ('ocioso', 'em_execucao', 'concluida', 'falhou',
                        'interrompida', 'incerta')

# Campos que compõem a identidade de uma reserva. Todos preenchidos ou todos
# vazios, consoante o estado operacional (regras CHECK da tabela task_queue).
_CAMPOS_RESERVA = (
    'reservado_por', 'reservado_por_pid', 'reservado_por_boot_id',
    'reservado_por_starttime_ticks', 'reservado_por_starttime_hz',
    'reservado_por_pid_namespace', 'reservado_por_container_id',
    'reserva_expira_em',
)


def _todos_preenchidos() -> str:
    """Expressão SQL TRUE quando todos os campos de reserva estão preenchidos."""
    return ' AND '.join(f'{campo} IS NOT NULL' for campo in _CAMPOS_RESERVA)


def _todos_vazios() -> str:
    """Expressão SQL TRUE quando todos os campos de reserva estão vazios."""
    return ' AND '.join(f'{campo} IS NULL' for campo in _CAMPOS_RESERVA)


def _agora_actual() -> datetime:
    """UTC sem fuso — neutro para armazenamento e comparações."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def agora() -> datetime:
    """Momento actual (UTC sem fuso)."""
    return _agora_actual()


# Sentinela: distingue "campo nao enviado" (nao alterar) de
# None passado explicitamente (limpar override / definir NULL).
_NAO_ENVIADO = object()


def _eh_colisao_chave_task_config(erro: IntegrityError) -> bool:
    """True apenas para colisao de chave primaria/unica em task_config.task_id.

    Distingue a colisao de PK (criacao concorrente) de outros erros de
    integridade, que nao devem ser convertidos em conflito de versao.
    """
    msg = str(erro).lower()
    return 'task_config.task_id' in msg and (
        'unique' in msg or 'primary key' in msg)


def _garante_registro_task_queue(sessao: Session, task_id: str) -> TaskQueue:
    """Garante registo em task_queue (necessario para FK de task_queue_audit).

    Nao altera registos existentes. Criados com autorizacao bloqueada e
    estado ocioso, sem campos de reserva (compatível com as CHECKs).
    """
    linha = sessao.get(TaskQueue, task_id)
    if linha is None:
        linha = TaskQueue(
            task_id=task_id,
            autorizacao='bloqueada',
            estado_operacional='ocioso',
            reserva_versao=0,
        )
        sessao.add(linha)
        sessao.flush()
    return linha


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
    versao: Mapped[int] = mapped_column(Integer, nullable=False,
                                        default=0)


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


class TaskQueue(Base):
    """Fila de tarefas do PIPE: estado de autorização e operacional de cada
    tarefa registada, com reserva protegida por fencing token e identidade do
    worker proprietário.

    Vive exclusivamente em `tasks.db`; sem ligação à BD funcional `pipe.db`.
    """

    __tablename__ = 'task_queue'

    task_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    autorizacao: Mapped[str] = mapped_column(
        String(16), nullable=False, default='bloqueada')
    ordem_ativacao: Mapped[int] = mapped_column(Integer, nullable=True)
    estado_operacional: Mapped[str] = mapped_column(
        String(16), nullable=False, default='ocioso')
    reserva_versao: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0)
    reservado_por: Mapped[str] = mapped_column(String(64), nullable=True)
    reservado_por_pid: Mapped[int] = mapped_column(Integer, nullable=True)
    reservado_por_boot_id: Mapped[str] = mapped_column(String(64),
                                                       nullable=True)
    reservado_por_starttime_ticks: Mapped[int] = mapped_column(
        Integer, nullable=True)
    reservado_por_starttime_hz: Mapped[int] = mapped_column(
        Integer, nullable=True)
    reservado_por_pid_namespace: Mapped[str] = mapped_column(
        String(64), nullable=True)
    reservado_por_container_id: Mapped[str] = mapped_column(
        String(64), nullable=True)
    reserva_expira_em: Mapped[datetime] = mapped_column(
        DateTime, nullable=True)
    criado_em: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_agora_actual)
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_agora_actual,
        onupdate=_agora_actual)

    __table_args__ = (
        # Autorização: só os valores definidos.
        # SQLite não permite CHECK com lista de valores em algumas versões
        # antigas, mas a expressão IN é suportada em todas as versões modernas.
        # Todas as CHECKs são aplicadas pelo SQLite, não apenas pelo Python.
        # fmt: off
        CheckConstraint(
            f'autorizacao IN ({", ".join(repr(e) for e in ESTADOS_AUTORIZACAO)})',
            name='ck_task_queue_autorizacao'),
        CheckConstraint(
            f'estado_operacional IN ({", ".join(repr(e) for e in ESTADOS_OPERACIONAIS)})',
            name='ck_task_queue_estado_operacional'),
        # em_execucao exige todos os campos de reserva preenchidos.
        CheckConstraint(
            f'(estado_operacional != \'em_execucao\') OR ({_todos_preenchidos()})',
            name='ck_task_queue_em_execucao_reserva_completa'),
        # ocioso, concluida, falhou, interrompida exigem todos os campos vazios.
        CheckConstraint(
            f"(estado_operacional NOT IN ('ocioso', 'concluida', 'falhou', "
            f"'interrompida')) OR ({_todos_vazios()})",
            name='ck_task_queue_sem_reserva_quando_inativa'),
        # incerta permite todos preenchidos ou todos vazios, nunca misto.
        CheckConstraint(
            f"(estado_operacional != 'incerta') OR "
            f"(({_todos_preenchidos()}) OR ({_todos_vazios()}))",
            name='ck_task_queue_incerta_reserva_uniforme'),
        # fmt: on
    )


class TaskQueueAudit(Base):
    """Auditoria imutável de alterações da fila de tarefas.

    Registada por operação futura (aquisição, renovação, finalização,
    reconciliação, mudança de autorização). Nunca é editada nem eliminada
    através da aplicação; a proteção é reforçada por triggers SQLite.
    """

    __tablename__ = 'task_queue_audit'

    id: Mapped[int] = mapped_column(Integer, primary_key=True,
                                    autoincrement=True)
    task_id: Mapped[str] = mapped_column(
        String(80), nullable=False, index=True)
    acao: Mapped[str] = mapped_column(String(32), nullable=False)
    estado_anterior: Mapped[str] = mapped_column(String(32), nullable=True)
    estado_novo: Mapped[str] = mapped_column(String(32), nullable=True)
    ocorrido_em: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_agora_actual)
    responsavel: Mapped[str] = mapped_column(String(64), nullable=True)
    origem: Mapped[str] = mapped_column(String(16), nullable=False,
                                        default='auto')
    motivo: Mapped[str] = mapped_column(Text, nullable=True)
    resultado: Mapped[str] = mapped_column(String(16), nullable=False,
                                           default='sucesso')
    erro: Mapped[str] = mapped_column(Text, nullable=True)
    execucao_id: Mapped[int] = mapped_column(Integer, nullable=True)
    reserva_versao: Mapped[int] = mapped_column(Integer, nullable=True)
    identidade_processo_json: Mapped[str] = mapped_column(Text, nullable=True)
    detalhes: Mapped[str] = mapped_column(Text, nullable=True)

    __table_args__ = (
        # fmt: off
        ForeignKeyConstraint(
            ['task_id'], ['task_queue.task_id'],
            name='fk_task_queue_audit_task_id'),
        # fmt: on
    )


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
    """busy_timeout e foreign_keys em todas as ligações das engines do
    scheduler. foreign_keys=ON é obrigatório para as CHECKs e FKs da
    task_queue_audit serem aplicadas pelo SQLite."""
    cursor = ligacao.cursor()
    try:
        cursor.execute('PRAGMA busy_timeout=5000')
        cursor.execute('PRAGMA foreign_keys=ON')
        # journal_mode=WAL é aplicado em criar_esquema() para ficheiros —
        # decisão persistente do ficheiro, nunca forçada por ligação.
    finally:
        cursor.close()


def obter_engine(uri: str = None, isolation_level: str = None) -> Engine:
    uri = uri or uri_padrao()
    if uri in _ENGINES:
        return _ENGINES[uri]
    kwargs = {'connect_args': {'check_same_thread': False, 'timeout': 5}}
    if ':memory:' in uri:
        kwargs['poolclass'] = StaticPool
    if isolation_level:
        kwargs['isolation_level'] = isolation_level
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


_TRIGGERS_AUDITORIA = (
    """
    CREATE TRIGGER IF NOT EXISTS task_queue_audit_protege_update
    BEFORE UPDATE ON task_queue_audit
    BEGIN
        SELECT RAISE(ABORT, 'audit trail is immutable: UPDATE not allowed');
    END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS task_queue_audit_protege_delete
    BEFORE DELETE ON task_queue_audit
    BEGIN
        SELECT RAISE(ABORT, 'audit trail is immutable: DELETE not allowed');
    END
    """,
)


def criar_esquema(uri: str = None) -> None:
    """Cria as tabelas (e activa WAL em ficheiros — BD nova, sem risco).

    A criação é aditiva: não altera tabelas existentes, não apaga dados e não
    recria a base de dados. Os triggers de proteção da auditoria são criados
    de forma idempotente (`IF NOT EXISTS`), pelo que chamar esta função
    repetidamente é seguro.
    """
    uri = uri or uri_padrao()
    engine = obter_engine(uri)
    if ':memory:' not in uri:
        with engine.begin() as ligacao:
            ligacao.exec_driver_sql('PRAGMA journal_mode=WAL')
    Base.metadata.create_all(engine)
    # task_config nao e gerida por Alembic (e sim por criar_esquema).
    # O create_all nao altera tabelas ja existentes, pelo que em BDs
    # antigas adicionamos a coluna versao aqui, de forma condicional.
    with engine.begin() as ligacao:
        colunas_existentes = [
            linha[1] for linha in ligacao.exec_driver_sql(
                'PRAGMA table_info(task_config)'
            ).fetchall()
        ]
        if 'versao' not in colunas_existentes:
            ligacao.exec_driver_sql(
                'ALTER TABLE task_config ADD COLUMN versao '
                'INTEGER NOT NULL DEFAULT 0'
            )
    with engine.begin() as ligacao:
        for trigger_sql in _TRIGGERS_AUDITORIA:
            ligacao.exec_driver_sql(trigger_sql)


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


def _tem_reserva_preenchida(linha: Optional[TaskQueue]) -> bool:
    """Devolve True se a linha da TaskQueue tem uma reserva preenchida.

    Uma reserva está preenchida quando todos os campos de identidade estão
    não-NULL (regras CHECK da tabela task_queue).
    """
    if linha is None:
        return False
    return all(
        getattr(linha, campo) is not None for campo in _CAMPOS_RESERVA)


def _construir_identidade_da_reserva(linha: TaskQueue) -> IdentidadeProcesso:
    """Constrói um IdentidadeProcesso a partir dos campos de reserva de
    uma linha TaskQueue."""
    return IdentidadeProcesso(
        pid=linha.reservado_por_pid,
        boot_id=linha.reservado_por_boot_id,
        starttime_ticks=linha.reservado_por_starttime_ticks,
        starttime_hz=linha.reservado_por_starttime_hz,
        pid_namespace=linha.reservado_por_pid_namespace,
        container_id=linha.reservado_por_container_id,
    )


def _libertar_reserva_na_sessao(
    sessao: Session,
    linha: TaskQueue,
    *,
    responsavel: str,
    motivo: str,
) -> bool:
    """Liberta uma reserva dentro da sessão e transação do chamador.

    Faz UPDATE condicional na TaskQueue validando reserva_versão e
    estado_operacional='em_execucao' (fencing contra concorrência). Limpa
    todos os campos de reserva e repor estado_operacional='ocioso'.
    Não faz commit: pertence à transação do chamador.

    Devolve True se a libertação foi efectuada (rowcount == 1), False se
    a reserva já tinha sido alterada por outra transação.
    """
    versao = linha.reserva_versao
    stmt = (
        update(TaskQueue)
        .where(
            TaskQueue.task_id == linha.task_id,
            TaskQueue.reserva_versao == versao,
            TaskQueue.estado_operacional == 'em_execucao',
            TaskQueue.reservado_por == responsavel,
        )
        .values(
            reservado_por=None,
            reservado_por_pid=None,
            reservado_por_boot_id=None,
            reservado_por_starttime_ticks=None,
            reservado_por_starttime_hz=None,
            reservado_por_pid_namespace=None,
            reservado_por_container_id=None,
            reserva_expira_em=None,
            estado_operacional='ocioso',
            atualizado_em=agora(),
        )
    )
    resultado = sessao.execute(stmt)
    return resultado.rowcount == 1


def _registar_auditoria_reconciliacao(
    sessao: Session,
    *,
    task_id: str,
    estado_anterior: Optional[str],
    estado_novo: Optional[str],
    responsavel: str,
    origem: str,
    motivo: str,
    resultado: str,
    reserva_versao: Optional[int],
    execucao_id: Optional[int],
    identidade: Optional[IdentidadeProcesso],
    detalhes: str,
) -> None:
    """Regista entrada de auditoria para reconciliação na mesma sessão.

    Inserida antes do commit do chamador; protegida pelos triggers
    append-only de task_queue_audit.
    """
    import json

    identidade_json = None
    if identidade is not None:
        identidade_json = json.dumps(
            {
                'pid': identidade.pid,
                'boot_id': identidade.boot_id,
                'starttime_ticks': identidade.starttime_ticks,
                'starttime_hz': identidade.starttime_hz,
                'pid_namespace': identidade.pid_namespace,
                'container_id': identidade.container_id,
            }
        )
    sessao.add(
        TaskQueueAudit(
            task_id=task_id,
            acao=_ACAO_RECONCILIACAO,
            estado_anterior=estado_anterior,
            estado_novo=estado_novo,
            ocorrido_em=agora(),
            responsavel=responsavel,
            origem=origem,
            motivo=motivo,
            resultado=resultado,
            erro=None,
            execucao_id=execucao_id,
            reserva_versao=reserva_versao,
            identidade_processo_json=identidade_json,
            detalhes=detalhes,
        )
    )


def reconciliar_execucoes(sessao: Session, *,
                          agora: datetime = None) -> int:
    """Reconciliação segura de execuções e reservas órfãs.

    Baseada na identidade do processo e na reserva persistente. Só recupera
    situações em que exista prova suficiente (classificação
    PROCESSO_TERMINADO com identidade completa) de que o processo
    proprietário terminou. Nunca repete automaticamente uma tarefa.

    Deve ser chamada dentro de uma transação com `BEGIN IMMEDIATE` já
    iniciada (o chamador `reconciliar_orfaos()` inicia-a). Faz commit no
    chamador.

    Regras:
    - TaskRun em_execucao com reserva, exatamente uma, processo terminado:
      marcar TaskRun como interrompida e libertar a reserva.
    - TaskRun em_execucao com reserva, mais de uma: não alterar TaskRuns;
      libertar apenas a reserva se a identidade permitir.
    - TaskRun em_execucao sem reserva: manter inalterada (investigação).
    - Reserva em_execucao sem TaskRun em_execucao, processo terminado:
      libertar apenas a reserva; preservar TaskRun terminal se existir.
    - Identidade MESMO_PROCESSO, INDETERMINADO ou incompleta: não alterar.

    Devolve o número de reservas libertadas ou TaskRuns marcadas.
    """
    momento = agora or _agora_actual()
    tratadas = 0

    # Iniciar transação com BEGIN IMMEDIATE se ainda não houver uma ativa.
    if not sessao.in_transaction():
        sessao.execute(text('BEGIN IMMEDIATE'))

    # ── 1. TaskRuns em_execucao ────────────────────────────────────────
    runs = sessao.execute(
        select(TaskRun).where(TaskRun.estado == 'em_execucao')
    ).scalars().all()

    # Agrupar por task_id para detetar ambiguidade (várias runs same task).
    runs_por_task: dict[str, list[TaskRun]] = {}
    for run in runs:
        runs_por_task.setdefault(run.task_id, []).append(run)

    for task_id, runs_task in runs_por_task.items():
        linha = sessao.get(TaskQueue, task_id)

        # 2.2: TaskRun sem reserva — manter inalterada para investigação.
        if not _tem_reserva_preenchida(linha):
            continue

        identidade = _construir_identidade_da_reserva(linha)
        classificacao = classificar_identidade(identidade)

        # MESMO_PROCESSO, INDETERMINADO ou identidade incompleta: não alterar.
        if classificacao != PROCESSO_TERMINADO:
            continue

        # Identidade completa e processo terminado.
        n_runs = len(runs_task)

        if n_runs == 1:
            # Caso 2.1 com exatamente uma candidata: UPDATE condicional.
            savepoint = sessao.begin_nested()
            try:
                stmt = (
                    update(TaskRun)
                    .where(
                        TaskRun.id == runs_task[0].id,
                        TaskRun.estado == 'em_execucao',
                    )
                    .values(
                        estado='interrompida',
                        fim=momento,
                        erro='interrompida por reconciliação segura '
                             '(processo proprietário terminado)',
                    )
                )
                if runs_task[0].inicio:
                    stmt = stmt.values(
                        duracao_ms=max(
                            0, int((momento - runs_task[0].inicio)
                                   .total_seconds() * 1000))
                    )
                resultado_run = sessao.execute(stmt)
                if resultado_run.rowcount != 1:
                    # Outra transação já finalizou: não libertar a reserva.
                    savepoint.rollback()
                    continue

                liberada = _libertar_reserva_na_sessao(
                    sessao, linha, responsavel=linha.reservado_por,
                    motivo='reconciliacao: processo terminado')
                if not liberada:
                    # Libertação rejeitada: desfazer o UPDATE da TaskRun para
                    # manter atomicidade por reserva reconciliada.
                    savepoint.rollback()
                    continue

                _registar_auditoria_reconciliacao(
                    sessao,
                    task_id=task_id,
                    estado_anterior='em_execucao',
                    estado_novo='interrompida',
                    responsavel=linha.reservado_por,
                    origem='auto',
                    motivo='reconciliacao: processo terminado',
                    resultado='sucesso',
                    reserva_versao=linha.reserva_versao,
                    execucao_id=runs_task[0].id,
                    identidade=identidade,
                    detalhes=(
                        f'task_run_id={runs_task[0].id}; '
                        f'tarefa com exatamente uma execução em_execucao; '
                        f'processo proprietário classificado como terminado; '
                        f'tarefa marcada como interrompida e reserva libertada'
                    ),
                )
                savepoint.commit()
            except Exception:
                savepoint.rollback()
                raise
            tratadas += 1

        elif n_runs > 1:
            # Caso 2.1 com mais de uma: não escolher arbitrariamente.
            # Não alterar TaskRuns. Libertar apenas a reserva se identidade
            # permitir (já confirmada como PROCESSO_TERMINADO acima).
            savepoint = sessao.begin_nested()
            try:
                liberada = _libertar_reserva_na_sessao(
                    sessao, linha, responsavel=linha.reservado_por,
                    motivo='reconciliacao: processo terminado')
                if not liberada:
                    savepoint.rollback()
                    continue

                _registar_auditoria_reconciliacao(
                    sessao,
                    task_id=task_id,
                    estado_anterior='em_execucao',
                    estado_novo='em_execucao',
                    responsavel=linha.reservado_por,
                    origem='auto',
                    motivo='reconciliacao: processo terminado',
                    resultado='sucesso',
                    reserva_versao=linha.reserva_versao,
                    execucao_id=None,
                    identidade=identidade,
                    detalhes=(
                        f'n_task_runs_em_execucao={n_runs}; '
                        f'ambiguidade: mais de uma execução em_execucao para '
                        f'o mesmo task_id; TaskRuns deixadas para investigação '
                        f'manual; reserva libertada'
                    ),
                )
                savepoint.commit()
            except Exception:
                savepoint.rollback()
                raise
            tratadas += 1

    # ── 2. Reservas em_execucao sem TaskRun em_execucao correspondente ──
    # (casos 2.3: TaskRun terminal + reserva ocupada; 2.4: reserva sem TaskRun)
    reservas = sessao.execute(
        select(TaskQueue).where(
            TaskQueue.estado_operacional == 'em_execucao')
    ).scalars().all()

    for linha in reservas:
        # Se já foi libertada no passo 1, os campos estão NULL: pular.
        if not _tem_reserva_preenchida(linha):
            continue

        identidade = _construir_identidade_da_reserva(linha)
        classificacao = classificar_identidade(identidade)

        if classificacao != PROCESSO_TERMINADO:
            continue

        savepoint = sessao.begin_nested()
        try:
            liberada = _libertar_reserva_na_sessao(
                sessao, linha, responsavel=linha.reservado_por,
                motivo='reconciliacao: processo terminado')
            if not liberada:
                # Libertação rejeitada: desfazer o SAVEPOINT para manter
                # a reserva intacta e não registar auditoria de sucesso.
                savepoint.rollback()
                continue

            # execucao_id é sempre NULL no passo 2: a mera existência de uma
            # TaskRun terminal para o mesmo task_id não prova que pertence à
            # reserva atual (não há FK entre TaskRun e TaskQueue).
            execucao_id = None

            _registar_auditoria_reconciliacao(
                sessao,
                task_id=linha.task_id,
                estado_anterior='em_execucao',
                estado_novo='ocioso',
                responsavel=linha.reservado_por,
                origem='auto',
                motivo='reconciliacao: processo terminado',
                resultado='sucesso',
                reserva_versao=linha.reserva_versao,
                execucao_id=execucao_id,
                identidade=identidade,
                detalhes=(
                    'reserva sem TaskRun em_execucao correspondente; '
                    'processo proprietário classificado como terminado; '
                    'reserva libertada; '
                    'sem_execucao_inequivoca'
                ),
            )
            savepoint.commit()
        except Exception:
            savepoint.rollback()
            raise
        tratadas += 1

    return tratadas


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
    """Upsert da configuração (sem versão, sem auditoria).

    Semântica do None: None significa «não alterar» esse campo.
    Mantida por retrocompatibilidade. Futuras rotas administrativas devem
    utilizar exclusivamente configurar_config(), que distingue campo não
    enviado (_NAO_ENVIADO, não altera) de None passado explicitamente
    (limpa override / define NULL), incrementa a versão e grava auditoria.
    """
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


def configurar_config(
    sessao: Session,
    *,
    task_id: str,
    agendamento: Any = _NAO_ENVIADO,
    activa: Any = _NAO_ENVIADO,
    timeout_s: Any = _NAO_ENVIADO,
    tentativas_max: Any = _NAO_ENVIADO,
    versao_esperada: Any = _NAO_ENVIADO,
    agora: datetime = None,
    responsavel: str = None,
    origem: str = 'manual',
    motivo: str = None,
) -> tuple:
    """Configura (upsert) a override de agendamento de uma tarefa com
    versionamento e auditoria.

    Regras:
    - ``_NAO_ENVIADO`` (valor por omissao de cada parametro): o campo nao
      foi enviado pelo chamador; nao se altera.
    - ``None`` passado explicitamente: limpa o override desse campo
      (define NULL; para ``activa`` nao se aplica, nao e nullable).
    - A versao so incrementa quando existe uma alteracao efetiva
      (criacao inicial começa em 0).
    - A alteracao e a auditoria ocorrem na mesma sessao/transacao; o
      chamador e responsavel pelo commit. Se a auditoria falhar, a sessao
      faz rollback e nada fica persistido.
    - Antes de qualquer escrita de TaskConfig, a funcao executa um UPDATE
      condicional atomico no SQLite (``WHERE versao = :versao_lida``),
      que impede lost updates entre sessoes concorrentes. A sessao deve
      estar sem transacao SQLite previa; caso contrario, a funcao levanta
      RuntimeError. O chamador deve executar sessao.rollback() quando a
      funcao levanta excecao.
    - Devolve (config, alterado). alterado e True apenas se houve mudanca
      (criacao ou atualizacao efetiva).
    - ``versao_esperada`` (opcional, default ``_NAO_ENVIADO``): controlo de
      concorrencia otimista. Quando fornecido (inteiro >= 0), a escrita e
      validada atomicamente contra essa versao:
      * actualizacao: ``UPDATE ... WHERE versao = :versao_esperada``; se
        ``rowcount == 0`` ha conflito e toda a transacao (config + auditoria)
        e revertida;
      * criacao (linha ausente): so e permitida ``versao_esperada == 0``; a
        colisao de chave primaria (criacao concorrente) e tratada como conflito,
        distinguindo-a de outros erros de integridade.
      Quando omitido, mantem-se o comportamento anterior (versao lida da BD).
    """
    momento = agora or _agora_actual()

    if versao_esperada is not _NAO_ENVIADO:
        if (not isinstance(versao_esperada, int)
                or isinstance(versao_esperada, bool)
                or versao_esperada < 0):
            raise ValueError(
                'versao_esperada tem de ser um inteiro nao negativo '
                f'(recebido: {versao_esperada!r}).')

    # Validar task_id contra o registry antes de qualquer escrita. Tarefas
    # inexistentes sao rejeitadas antes de criar registos em task_queue,
    # task_config ou task_queue_audit.
    try:
        obter_task(task_id)
    except ErroRegisto:
        raise

    # configurar_config() exige uma sessao sem transacao SQLite previa.
    # in_transaction == True nao garante bloqueio de escrita (pode ser uma
    # transacao de leitura iniciada com BEGIN seguido de SELECT), pelo que a
    # operacao e rejeitada com excecao clara para evitar lost updates.
    # O isolamento de escrita e garantido por um UPDATE condicional
    # (versao = versao_lida) abaixo, que e atomico no SQLite e impede lost
    # updates entre sessoes concorrentes.
    dbapi_conn = sessao.connection()._dbapi_connection
    if dbapi_conn.in_transaction:
        raise RuntimeError(
            'configurar_config() requer uma sessao sem transacao SQLite '
            'previa. A sessao atual ja tem uma transacao ativa, pelo que nao '
            'e possivel garantir o isolamento da escrita.')

    # Desactivar o autoflush do SQLAlchemy para evitar que o ORM escreva
    # alteracoes na BD antes do UPDATE condicional atomico, o que contornaria
    # a protecao WHERE versao = :versao_lida.
    autoflush_estado = sessao.autoflush
    sessao.autoflush = False
    try:
        # Ler a configuracao para aplicar alteracoes em memoria.
        config = sessao.get(TaskConfig, task_id)
        if config is None:
            # Criacao: versao_esperada (quando fornecida) tem de ser 0.
            if versao_esperada is not _NAO_ENVIADO and versao_esperada != 0:
                raise ValueError(
                    f'Conflito de concorrencia em task_config para {task_id!r}: '
                    f'a configuracao nao existe mas foi esperada a versao '
                    f'{versao_esperada}.')
            config = TaskConfig(
                task_id=task_id,
                agendamento=None,
                activa=True,
                timeout_s=None,
                tentativas_max=None,
                atualizado_em=momento,
                versao=0,
            )
            sessao.add(config)
            try:
                sessao.flush()
            except IntegrityError as erro:
                sessao.rollback()
                if _eh_colisao_chave_task_config(erro):
                    raise ValueError(
                        f'Conflito de concorrencia em task_config para '
                        f'{task_id!r}: a configuracao foi criada por outra '
                        f'transacao.') from None
                raise
            criado = True
        else:
            criado = False

        # Versao lida e valores anteriores (para auditoria).
        if criado:
            versao_lida = 0
            anterior = {
                'agendamento': None,
                'activa': True,
                'timeout_s': None,
                'tentativas_max': None,
            }
        else:
            versao_lida = config.versao
            anterior = {
                'agendamento': config.agendamento,
                'activa': config.activa,
                'timeout_s': config.timeout_s,
                'tentativas_max': config.tentativas_max,
            }

        alterado = criado
        valores_novos = {}

        def _aplicar(nome, valor_recebido, valor_atual):
            nonlocal alterado
            if valor_recebido is _NAO_ENVIADO:
                return  # campo nao enviado: nao alterar
            if valor_recebido == valor_atual:
                return  # valor igual: nao e alteracao efetiva
            setattr(config, nome, valor_recebido)
            alterado = True
            valores_novos[nome] = {'antes': anterior[nome],
                                   'depois': valor_recebido}

        _aplicar('agendamento', agendamento, anterior['agendamento'])
        _aplicar('activa', activa, anterior['activa'])
        _aplicar('timeout_s', timeout_s, anterior['timeout_s'])
        _aplicar('tentativas_max', tentativas_max,
                 anterior['tentativas_max'])

        if not criado and not alterado:
            return config, False

        # Actualizacao efetiva: usar UPDATE condicional atomico no SQLite.
        # Apenas escreve se a versao na BD ainda corresponder à lida.
        # Se outra transacao alterou entre tempo, o rowcount e 0 e rejeitamos
        # para evitar lost update.
        if not criado:
            # versao_esperada (quando fornecida) e usada directamente na
            # guarda atomica; caso contrario usa-se a versao lida da BD.
            versao_cond = (versao_lida if versao_esperada is _NAO_ENVIADO
                           else versao_esperada)
            resultado = sessao.execute(
                text(
                    'UPDATE task_config SET '
                    'versao = versao + 1, '
                    'agendamento = :agendamento, '
                    'activa = :activa, '
                    'timeout_s = :timeout_s, '
                    'tentativas_max = :tentativas_max, '
                    'atualizado_em = :atualizado_em '
                    'WHERE task_id = :task_id AND versao = :versao_cond'),
                {
                    'task_id': task_id,
                    'agendamento': config.agendamento,
                    'activa': config.activa,
                    'timeout_s': config.timeout_s,
                    'tentativas_max': config.tentativas_max,
                    'atualizado_em': momento,
                    'versao_cond': versao_cond,
                })
            if resultado.rowcount == 0:
                sessao.rollback()
                raise ValueError(
                    f'Conflito de concorrencia em task_config para '
                    f'{task_id!r}: versao esperada={versao_cond} nao corresponde '
                    f'a versao actual na BD (alterada por outra transacao).')
            config.versao = versao_cond + 1
            # Expire a instancia ORM para descartar alteracoes pendentes e
            # evitar que o flush final reescreva campos sem a condicao
            # WHERE versao = :versao_lida, contornando a protecao contra
            # lost updates.
            sessao.expire(config)

        # Garantir registo em task_queue (necessario para FK da auditoria).
        _garante_registro_task_queue(sessao, task_id)

        # Auditoria na mesma sessao (antes do flush do chamador).
        import json
        sessao.add(
            TaskQueueAudit(
                task_id=task_id,
                acao='reconfigurar',
                estado_anterior=('criado' if criado else 'actualizado'),
                estado_novo=f'versao={config.versao}',
                ocorrido_em=momento,
                responsavel=responsavel,
                origem=origem,
                motivo=motivo,
                resultado='sucesso',
                detalhes=json.dumps(
                    {
                        'criado': criado,
                        'versao': config.versao,
                        'alteracoes': valores_novos,
                    },
                    ensure_ascii=False,
                ),
            )
        )
    finally:
        sessao.autoflush = autoflush_estado

    sessao.flush()
    return config, True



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
