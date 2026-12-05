"""Serviço isolado de aquisição atómica de reservas (Etapa 4.2.1.1).

Fornece a operação `adquirir_reserva()` que reserva uma tarefa em `task_queue`
de forma atómica, usando transação SQLite `BEGIN IMMEDIATE` e `reserva_versao`
como fencing token.

Não depende do executor, nem do worker, nem do scheduler. É um módulo
independente que gere integralmente o seu próprio ciclo de sessão e transação:
cria uma sessão exclusiva, garante `BEGIN IMMEDIATE` antes de qualquer leitura
ou escrita, faz commit internamente em caso de sucesso ou rejeição auditada,
e faz rollback integral em qualquer falha.

O chamador não precisa de fazer commit nem rollback.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import timedelta
from typing import Optional

from sqlalchemy import select, text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.tasks import models, registry
from app.tasks.process_identity import (
    IdentidadeProcesso,
    obter_identidade_processo,
)
from app.tasks.registry import ErroRegisto

# Lease generoso para reservas de tarefa (cobre tentativas + janela de
# recuperação). Valor em segundos.
LEASE_SEGUNDOS = 3600

# Ação de auditoria para aquisição de reserva.
_ACAO_RESERVA = 'reservar'

# Ação de auditoria para libertação de reserva.
_ACAO_LIBERTACAO = 'libertar'

# Campos que compõem a identidade de uma reserva. Todos preenchidos ou todos
# vazios, consoante o estado operacional (regras CHECK da tabela task_queue).
_CAMPOS_RESERVA = (
    'reservado_por', 'reservado_por_pid',
    'reservado_por_boot_id', 'reservado_por_starttime_ticks',
    'reservado_por_starttime_hz', 'reservado_por_pid_namespace',
    'reservado_por_container_id', 'reserva_expira_em',
)

# Códigos de erro SQLite para bloqueio de concorrência.
_SQLITE_BUSY_CODE = 'SQLITE_BUSY'
_SQLITE_LOCKED_CODE = 'SQLITE_LOCKED'


@dataclass(frozen=True)
class ResultadoAquisicao:
    """Resultado de uma tentativa de aquisição de reserva."""

    adquirido: bool
    task_id: str
    reserva_versao: Optional[int] = None
    estado_operacional: Optional[str] = None
    motivo: Optional[str] = None
    reservado_por: Optional[str] = None
    reservado_por_pid: Optional[int] = None
    reservado_por_boot_id: Optional[str] = None
    reservado_por_starttime_ticks: Optional[int] = None
    reservado_por_starttime_hz: Optional[int] = None
    reservado_por_pid_namespace: Optional[str] = None
    reservado_por_container_id: Optional[str] = None
    reserva_expira_em: Optional[object] = None
    auditoria_persistida: bool = False


@dataclass(frozen=True)
class ResultadoLiberacao:
    """Resultado de uma tentativa de libertação de reserva."""

    liberado: bool
    task_id: str
    reserva_versao: Optional[int] = None
    motivo: Optional[str] = None
    auditoria_persistida: bool = False


@dataclass(frozen=True)
class ResultadoFinalizacao:
    """Resultado de finalização atómica de TaskRun + libertação de reserva.

    ``sucesso`` é True apenas quando a TaskRun foi finalizada, a reserva
    libertada e a auditoria registada numa única transação.
    """

    sucesso: bool
    task_id: str
    execucao_id: Optional[int] = None
    reserva_versao: Optional[int] = None
    task_run_atualizada: bool = False
    reserva_libertada: bool = False
    auditoria_persistida: bool = False
    motivo: Optional[str] = None


def _registar_auditoria_reserva(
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
    identidade: Optional[IdentidadeProcesso],
    erro: Optional[str] = None,
) -> None:
    """Regista entrada de auditoria para aquisição de reserva na mesma
    sessão (antes do flush do chamador)."""
    import json

    detalhes = (
        f'reserva_versao_anterior=None; '
        f'reserva_versao_nova={reserva_versao}'
    )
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
        models.TaskQueueAudit(
            task_id=task_id,
            acao=_ACAO_RESERVA,
            estado_anterior=estado_anterior,
            estado_novo=estado_novo,
            ocorrido_em=models.agora(),
            responsavel=responsavel,
            origem=origem,
            motivo=motivo,
            resultado=resultado,
            erro=erro,
            reserva_versao=reserva_versao,
            identidade_processo_json=identidade_json,
            detalhes=detalhes,
        )
    )


def _registar_auditoria_libertacao(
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
) -> None:
    """Regista entrada de auditoria para libertação de reserva na mesma
    sessão (antes do flush do chamador)."""
    detalhes = (
        f'reserva_versao_anterior={reserva_versao}; '
        f'reserva_versao_nova={reserva_versao}'
    )
    sessao.add(
        models.TaskQueueAudit(
            task_id=task_id,
            acao=_ACAO_LIBERTACAO,
            estado_anterior=estado_anterior,
            estado_novo=estado_novo,
            ocorrido_em=models.agora(),
            responsavel=responsavel,
            origem=origem,
            motivo=motivo,
            resultado=resultado,
            erro=None,
            reserva_versao=reserva_versao,
            identidade_processo_json=None,
            detalhes=detalhes,
        )
    )


def _iniciar_transacao_imediata(sessao: Session) -> None:
    """Inicia transação SQLite com `BEGIN IMMEDIATE` se ainda não houver
    transação ativa na sessão.

    `BEGIN IMMEDIATE` obtém um bloqueio de escrita (RESERVED) imediatamente,
    impedindo que outras transações iniciem escritas até ao commit/rollback.
    É compatível com WAL e `busy_timeout=5000`.

    NOTA: `Session.in_transaction()` indica se a sessão SQLAlchemy considera
    que existe uma transação, mas o SQLAlchemy pode ter iniciado uma
    transação implícita numa operação de escrita anterior. Como esta função
    cria sempre uma sessão nova (veja `adquirir_reserva`), não há transação
    anterior na sessão, pelo que `BEGIN IMMEDIATE` é sempre enviado antes de
    qualquer leitura ou escrita de `task_queue`.
    """
    sessao.execute(text('BEGIN IMMEDIATE'))


def _garante_registro(sessao: Session, task_id: str) -> models.TaskQueue:
    """Garante que existe um registo em `task_queue` para a tarefa.

    Novos registos começam com `autorizacao='bloqueada'` e
    `estado_operacional='ocioso'`. Registos existentes são deixados
    inalterados.
    """
    linha = sessao.get(models.TaskQueue, task_id)
    if linha is None:
        linha = models.TaskQueue(
            task_id=task_id,
            autorizacao='bloqueada',
            estado_operacional='ocioso',
            reserva_versao=0,
        )
        sessao.add(linha)
        sessao.flush()
    return linha


def _preencher_campos_reserva(
    linha: models.TaskQueue,
    identidade: IdentidadeProcesso,
    responsavel: str,
    agora,
) -> int:
    """Preenche todos os campos de reserva e incrementa reserva_versao.

    Devolve a nova versão. Todos os campos são preenchidos (incluindo
    container_id com '' quando não disponível) para satisfazer a
    CHECK constraint `ck_task_queue_em_execucao_reserva_completa`.
    """
    nova_versao = (linha.reserva_versao or 0) + 1
    linha.reserva_versao = nova_versao
    linha.reservado_por = responsavel
    linha.reservado_por_pid = identidade.pid
    linha.reservado_por_boot_id = identidade.boot_id
    linha.reservado_por_starttime_ticks = identidade.starttime_ticks
    linha.reservado_por_starttime_hz = identidade.starttime_hz
    linha.reservado_por_pid_namespace = identidade.pid_namespace
    # container_id é auxiliar: usa string vazia quando não disponível,
    # para nunca deixar o campo NULL quando estado_operacional='em_execucao'.
    # Valor vazio não é identidade confirmada nem prova de término.
    linha.reservado_por_container_id = (
        identidade.container_id or ''
    )
    linha.reserva_expira_em = agora + timedelta(seconds=LEASE_SEGUNDOS)
    linha.estado_operacional = 'em_execucao'
    linha.atualizado_em = agora
    return nova_versao


def _codigo_erro_sqlite(excecao: Exception) -> Optional[str]:
    """Extrai o código de erro SQLite de uma exceção.

    Inspeciona o atributo ``sqlite_errorcode`` da exceção original do
    SQLite (acessível através de ``OperationalError.orig``), sem recorrer
    à correspondência por substring na mensagem.

    Devolve 'SQLITE_BUSY' ou 'SQLITE_LOCKED' (incluindo códigos estendidos,
    através da máscara 0xFF sobre o código base), ou None se o código não
    estiver disponível ou não corresponder a um bloqueio de concorrência.
    Nunca classifica um erro genérico como concorrência apenas porque a
    mensagem contém palavras como BUSY ou LOCKED.
    """
    orig = getattr(excecao, 'orig', None)
    if orig is None:
        return None
    codigo = getattr(orig, 'sqlite_errorcode', None)
    if codigo is None:
        return None
    codigo_base = codigo & 0xFF
    if codigo_base == sqlite3.SQLITE_BUSY:
        return _SQLITE_BUSY_CODE
    if codigo_base == sqlite3.SQLITE_LOCKED:
        return _SQLITE_LOCKED_CODE
    return None


def adquirir_reserva(
    uri: str,
    *,
    task_id: str,
    responsavel: str,
    origem: str = 'auto',
    motivo: str = '',
) -> ResultadoAquisicao:
    """Adquire atómica reserva de uma tarefa.

    Cria a sua própria sessão SQLAlchemy e gere integralmente o ciclo da
    transação:

    1. Cria sessão exclusiva a partir de `models.obter_sessao(uri)`.
    2. Envia `BEGIN IMMEDIATE` antes de qualquer leitura ou escrita.
    3. Executa a aquisição e a auditoria na mesma transação.
    4. Faz commit internamente em caso de sucesso ou rejeição auditada.
    5. Faz rollback integral em qualquer falha.
    6. Fecha sempre a sessão no final.

    Regras:
    - A tarefa deve estar registada no registry (fonte da categoria).
    - Tarefas de categoria 'sistema' dispensam autorização individual.
    - Qualquer outra categoria exige `autorizacao == 'autorizada'`.
    - Não pode existir reserva preenchida (todos os campos de reserva NULL).
    - O estado operacional não pode ser 'em_execucao' nem 'incerta'.
    - Uma lease expirada nunca permite roubar uma reserva.
    - O incremento de `reserva_versao`, a identidade do proprietário e a
      auditoria ocorrem na mesma transação (`BEGIN IMMEDIATE`).

    Devolve `ResultadoAquisicao` com `adquirido=True` quando a reserva foi
    adquirida, ou `adquirido=False` com `motivo` preenchido em caso de
    rejeição (incluindo bloqueio por concorrência). Em caso de exceção
    inesperada de base de dados (que não seja BUSY/LOCKED), faz rollback,
    fecha a sessão e relança a exceção.

    Parâmetros:
        uri: URI da base de dados SQLite (`tasks.db`).
    """
    sessao: Optional[Session] = None
    try:
        # Criar sessão exclusiva para esta operação.
        sessao = models.obter_sessao(uri)

        # 1. A tarefa deve estar registada no registry.
        #    registry.obter_task() consulta apenas o dicionário em memória
        #    _REGISTO (app/tasks/registry.py:108-112), não abre qualquer
        #    ligação à BD e não inicia transação SQLAlchemy. Pode, portanto,
        #    ser executado antes de BEGIN IMMEDIATE.
        try:
            spec = registry.obter_task(task_id)
        except ErroRegisto as erro:
            sessao.close()
            raise ErroRegisto(
                f'tarefa {task_id!r} não registada no registry: {erro}'
            ) from None
        # A categoria vem exclusivamente do registry (fonte de verdade),
        # nunca de um parâmetro do chamador. Só a categoria literal 'sistema'
        # dispensa autorização individual; qualquer outra (incluindo '')
        # exige autorização na fila.
        categoria = spec.categoria

        try:
            # 2. Iniciar transação com BEGIN IMMEDIATE (escrita reservada).
            # A sessão é nova, portanto não existe transação anterior.
            _iniciar_transacao_imediata(sessao)

            # 3. Garantir registo em task_queue (dentro da transação).
            linha = _garante_registro(sessao, task_id)
            estado_anterior = linha.estado_operacional
            versao_antes = linha.reserva_versao

            # 4. Verificar autorização individual.
            #    Tarefas de categoria 'sistema' (obtida do registry) dispensam
            #    autorização individual; todas as outras exigem
            #    autorizacao == 'autorizada' na fila. A coluna autorizacao
            #    nunca é alterada por esta função.
            if categoria != 'sistema' and linha.autorizacao != 'autorizada':
                _registar_auditoria_reserva(
                    sessao,
                    task_id=task_id,
                    estado_anterior=estado_anterior,
                    estado_novo=None,
                    responsavel=responsavel,
                    origem=origem,
                    motivo=motivo or 'tarefa não autorizada',
                    resultado='rejeitado',
                    reserva_versao=None,
                    identidade=None,
                    erro='tarefa não autorizada',
                )
                sessao.commit()
                return ResultadoAquisicao(
                    adquirido=False,
                    task_id=task_id,
                    motivo='tarefa não autorizada',
                    auditoria_persistida=True,
                )

            # 5. Recusar se já existe reserva preenchida (qualquer campo não NULL).
            tem_reserva = any(
                getattr(linha, campo) is not None for campo in _CAMPOS_RESERVA
            )
            if tem_reserva:
                _registar_auditoria_reserva(
                    sessao,
                    task_id=task_id,
                    estado_anterior=estado_anterior,
                    estado_novo=None,
                    responsavel=responsavel,
                    origem=origem,
                    motivo=motivo or 'reserva já existente',
                    resultado='rejeitado',
                    reserva_versao=versao_antes,
                    identidade=None,
                    erro='reserva já existente',
                )
                sessao.commit()
                return ResultadoAquisicao(
                    adquirido=False,
                    task_id=task_id,
                    reserva_versao=versao_antes,
                    motivo='reserva já existente',
                    auditoria_persistida=True,
                )

            # 6. Recusar se estado operacional é em_execucao ou incerta.
            if linha.estado_operacional in ('em_execucao', 'incerta'):
                _registar_auditoria_reserva(
                    sessao,
                    task_id=task_id,
                    estado_anterior=estado_anterior,
                    estado_novo=None,
                    responsavel=responsavel,
                    origem=origem,
                    motivo=motivo or f'tarefa em {linha.estado_operacional}',
                    resultado='rejeitado',
                    reserva_versao=versao_antes,
                    identidade=None,
                    erro=f'tarefa em {linha.estado_operacional}',
                )
                sessao.commit()
                return ResultadoAquisicao(
                    adquirido=False,
                    task_id=task_id,
                    reserva_versao=versao_antes,
                    estado_operacional=linha.estado_operacional,
                    motivo=f'tarefa em {linha.estado_operacional}',
                    auditoria_persistida=True,
                )

            # 7. Obter identidade do processo atual.
            identidade = obter_identidade_processo()

            # 8. Preencher campos de reserva e incrementar versão.
            agora = models.agora()
            nova_versao = _preencher_campos_reserva(
                linha, identidade, responsavel, agora)

            # 9. Registar auditoria na mesma sessão (antes do commit).
            _registar_auditoria_reserva(
                sessao,
                task_id=task_id,
                estado_anterior=estado_anterior,
                estado_novo='em_execucao',
                responsavel=responsavel,
                origem=origem,
                motivo=motivo,
                resultado='sucesso',
                reserva_versao=nova_versao,
                identidade=identidade,
            )

            # 10. Commit único: envia UPDATE de task_queue + INSERT de auditoria
            # numa só transação. Em caso de falha, rollback integral e relança.
            sessao.commit()

            return ResultadoAquisicao(
                adquirido=True,
                task_id=task_id,
                reserva_versao=nova_versao,
                estado_operacional='em_execucao',
                reservado_por=responsavel,
                reservado_por_pid=identidade.pid,
                reservado_por_boot_id=identidade.boot_id,
                reservado_por_starttime_ticks=identidade.starttime_ticks,
                reservado_por_starttime_hz=identidade.starttime_hz,
                reservado_por_pid_namespace=identidade.pid_namespace,
                reservado_por_container_id=identidade.container_id,
                reserva_expira_em=linha.reserva_expira_em,
                auditoria_persistida=True,
            )

        except OperationalError as erro:
            # SQLITE_BUSY ou SQLITE_LOCKED: outro processo detém o bloqueio.
            # Fazer rollback, não afirmar auditoria persistida.
            codigo = _codigo_erro_sqlite(erro)
            if codigo in (_SQLITE_BUSY_CODE, _SQLITE_LOCKED_CODE):
                sessao.rollback()
                return ResultadoAquisicao(
                    adquirido=False,
                    task_id=task_id,
                    motivo='bloqueado por concorrencia',
                    auditoria_persistida=False,
                )
            # Outro OperationalError: rollback e relança.
            sessao.rollback()
            raise
        except ErroRegisto:
            raise
        except Exception:
            sessao.rollback()
            raise

    finally:
        if sessao is not None:
            sessao.close()


def libertar_reserva(
    uri: str,
    *,
    task_id: str,
    reserva_versao: int,
    responsavel: str,
    motivo: str = 'libertacao',
) -> ResultadoLiberacao:
    """Liberta atomicamente uma reserva de tarefa, se e só se a versão e o
    proprietário coincidirem com a reserva existente.

    Cria a sua própria sessão SQLAlchemy e gere integralmente o ciclo da
    transação:

    1. Cria sessão exclusiva a partir de `models.obter_sessao(uri)`.
    2. Envia `BEGIN IMMEDIATE` antes de qualquer leitura ou escrita.
    3. Valida que existe uma reserva preenchida.
    4. Valida estritamente `task_id`, `reserva_versao` e
       `reservado_por == responsavel`.
    5. Limpa os campos da reserva, regista auditoria na mesma transação e
       faz um único commit.
    6. Faz rollback integral em qualquer falha.
    7. Fecha sempre a sessão no final.

    Regras:
    - A versão NÃO é incrementada: serve de fencing token para impedir que
      uma execução antiga liberte uma reserva mais recente.
    - A expiração da lease NUNCA autoriza a libertação.
    - A autorização individual (`autorizacao`) não é alterada.
    - A função não determina se o processo terminou; essa responsabilidade
      pertence à reconciliação futura.
    - Rejeições por versão obsoleta, proprietário diferente ou reserva
      inexistente não alteram a base de dados (sem auditoria).

    Devolve `ResultadoLiberacao` com `liberado=True` quando a reserva foi
    libertada, ou `liberado=False` com `motivo` preenchido em caso de
    rejeição (incluindo bloqueio por concorrência). Em caso de exceção
    inesperada de base de dados (que não seja BUSY/LOCKED), faz rollback,
    fecha a sessão e relança a exceção.
    """
    sessao: Optional[Session] = None
    try:
        # Criar sessão exclusiva para esta operação.
        sessao = models.obter_sessao(uri)

        try:
            # 1. Iniciar transação com BEGIN IMMEDIATE (escrita reservada).
            # A sessão é nova, portanto não existe transação anterior.
            _iniciar_transacao_imediata(sessao)

            # 2. Ler o registo da fila (dentro da transação).
            linha = sessao.get(models.TaskQueue, task_id)

            # 3. Reserva inexistente: registo ausente ou sem campos preenchidos.
            tem_reserva = linha is not None and any(
                getattr(linha, campo) is not None for campo in _CAMPOS_RESERVA
            )
            if not tem_reserva:
                sessao.rollback()
                return ResultadoLiberacao(
                    liberado=False,
                    task_id=task_id,
                    reserva_versao=None,
                    motivo='reserva_inexistente',
                    auditoria_persistida=False,
                )

            # 4. Validar versão (fencing token). Não é incrementada.
            if linha.reserva_versao != reserva_versao:
                sessao.rollback()
                return ResultadoLiberacao(
                    liberado=False,
                    task_id=task_id,
                    reserva_versao=linha.reserva_versao,
                    motivo='versao_obsoleta',
                    auditoria_persistida=False,
                )

            # 5. Validar proprietário.
            if linha.reservado_por != responsavel:
                sessao.rollback()
                return ResultadoLiberacao(
                    liberado=False,
                    task_id=task_id,
                    reserva_versao=linha.reserva_versao,
                    motivo='proprietario_diferente',
                    auditoria_persistida=False,
                )

            # 6. Libertar: limpar todos os campos de reserva e repor estado
            # operacional ocioso (ausência de execução/reserva ativa). A
            # autorização individual permanece inalterada.
            estado_anterior = linha.estado_operacional
            agora = models.agora()
            for campo in _CAMPOS_RESERVA:
                setattr(linha, campo, None)
            linha.estado_operacional = 'ocioso'
            linha.atualizado_em = agora
            # reserva_versao é preservada (não incrementada).

            # 7. Registar auditoria na mesma sessão (antes do commit).
            _registar_auditoria_libertacao(
                sessao,
                task_id=task_id,
                estado_anterior=estado_anterior,
                estado_novo='ocioso',
                responsavel=responsavel,
                origem='auto',
                motivo=motivo,
                resultado='sucesso',
                reserva_versao=reserva_versao,
            )

            # 8. Commit único: UPDATE de task_queue + INSERT de auditoria.
            sessao.commit()

            return ResultadoLiberacao(
                liberado=True,
                task_id=task_id,
                reserva_versao=reserva_versao,
                motivo='libertado',
                auditoria_persistida=True,
            )

        except OperationalError as erro:
            # SQLITE_BUSY ou SQLITE_LOCKED: outro processo detém o bloqueio.
            # Fazer rollback, não afirmar auditoria persistida.
            codigo = _codigo_erro_sqlite(erro)
            if codigo in (_SQLITE_BUSY_CODE, _SQLITE_LOCKED_CODE):
                sessao.rollback()
                return ResultadoLiberacao(
                    liberado=False,
                    task_id=task_id,
                    reserva_versao=None,
                    motivo='bloqueado_por_concorrencia',
                    auditoria_persistida=False,
                )
            # Outro OperationalError: rollback e relança.
            sessao.rollback()
            raise
        except Exception:
            sessao.rollback()
            raise

    finally:
        if sessao is not None:
            sessao.close()


def finalizar_execucao_e_libertar_reserva(
    uri: str,
    *,
    task_id: str,
    execucao_id: int,
    tentativas: int,
    estado: str,
    reserva_versao: int,
    responsavel: str,
    mensagem: str = None,
    erro: str = None,
    motivo: str = 'fim de execução',
) -> ResultadoFinalizacao:
    """Finaliza atómica uma TaskRun e liberta a respetiva reserva.

    Executa, numa única transação SQLite com ``BEGIN IMMEDIATE``:

    1. UPDATE condicional da TaskRun (id, task_id, estado='em_execucao').
    2. UPDATE condicional da TaskQueue (task_id, reserva_versao,
       reservado_por, estado_operacional='em_execucao').
    3. INSERT de auditoria em TaskQueueAudit.
    4. Commit único.

    Se qualquer UPDATE condicional afetar zero linhas, faz rollback integral
    (incluindo a finalização da TaskRun), não cria auditoria e devolve um
    resultado identificável que permite distinguir o caso de uma falha de
    transação.

    Devolve ResultadoFinalizacao com sucesso=True quando todas as operações
    tiveram sucesso. Em caso de exceção inesperada, faz rollback integral,
    relança a exceção e fecha a sessão.
    """
    sessao: Optional[Session] = None
    try:
        sessao = models.obter_sessao(uri)

        # Transação única com bloqueio de escrita imediato.
        _iniciar_transacao_imediata(sessao)

        agora = models.agora()

        # ── A. Ler o início da TaskRun para calcular duracao_ms. ──
        stmt_inicio = (
            select(models.TaskRun.inicio)
            .where(
                models.TaskRun.id == execucao_id,
                models.TaskRun.task_id == task_id,
                models.TaskRun.estado == 'em_execucao',
            )
        )
        inicio_row = sessao.execute(stmt_inicio).fetchone()
        if inicio_row is None:
            # TaskRun inexistente ou já não está em_execucao: não libertar,
            # não auditar, rollback.
            sessao.rollback()
            return ResultadoFinalizacao(
                sucesso=False,
                task_id=task_id,
                execucao_id=execucao_id,
                motivo='task_run_nao_encontrada_ou_nao_em_execucao',
            )

        inicio = inicio_row[0]
        duracao_ms = None
        if inicio is not None:
            duracao_ms = max(0, int((agora - inicio).total_seconds() * 1000))

        # ── A. Finalizar TaskRun (UPDATE condicional). ──
        stmt_run = (
            update(models.TaskRun)
            .where(
                models.TaskRun.id == execucao_id,
                models.TaskRun.task_id == task_id,
                models.TaskRun.estado == 'em_execucao',
            )
            .values(
                estado=estado,
                tentativas=tentativas,
                fim=agora,
                duracao_ms=duracao_ms,
                mensagem=mensagem,
                erro=erro,
            )
        )
        resultado_run = sessao.execute(stmt_run)
        if resultado_run.rowcount != 1:
            sessao.rollback()
            return ResultadoFinalizacao(
                sucesso=False,
                task_id=task_id,
                execucao_id=execucao_id,
                motivo='task_run_nao_encontrada_ou_nao_em_execucao',
            )

        # ── B. Libertar TaskQueue (UPDATE condicional). ──
        # Valida simultaneamente task_id, reserva_versao, reservado_por e
        # estado_operacional='em_execucao' (fencing contra concorrência).
        stmt_queue = (
            update(models.TaskQueue)
            .where(
                models.TaskQueue.task_id == task_id,
                models.TaskQueue.reserva_versao == reserva_versao,
                models.TaskQueue.reservado_por == responsavel,
                models.TaskQueue.estado_operacional == 'em_execucao',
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
                atualizado_em=agora,
            )
        )
        resultado_queue = sessao.execute(stmt_queue)
        if resultado_queue.rowcount != 1:
            # Reserva incompatível ou já libertada: desfaz também a
            # finalização da TaskRun para manter atomicidade integral.
            sessao.rollback()
            return ResultadoFinalizacao(
                sucesso=False,
                task_id=task_id,
                execucao_id=execucao_id,
                reserva_versao=reserva_versao,
                task_run_atualizada=True,
                motivo='reserva_incompativel_ou_nao_encontrada',
            )

        # ── C. Auditoria na mesma transação. ──
        sessao.add(
            models.TaskQueueAudit(
                task_id=task_id,
                acao=_ACAO_LIBERTACAO,
                estado_anterior='em_execucao',
                estado_novo='ocioso',
                ocorrido_em=agora,
                responsavel=responsavel,
                origem='auto',
                motivo=motivo,
                resultado='sucesso',
                erro=None,
                execucao_id=execucao_id,
                reserva_versao=reserva_versao,
                identidade_processo_json=None,
                detalhes=(
                    f'reserva_versao_anterior={reserva_versao}; '
                    f'reserva_versao_nova={reserva_versao}'
                ),
            )
        )

        # ── D. Commit único. ──
        sessao.commit()

        return ResultadoFinalizacao(
            sucesso=True,
            task_id=task_id,
            execucao_id=execucao_id,
            reserva_versao=reserva_versao,
            task_run_atualizada=True,
            reserva_libertada=True,
            auditoria_persistida=True,
        )

    except OperationalError as erro:
        # SQLITE_BUSY ou SQLITE_LOCKED: outro processo detém o bloqueio.
        codigo = _codigo_erro_sqlite(erro)
        if codigo in (_SQLITE_BUSY_CODE, _SQLITE_LOCKED_CODE):
            if sessao is not None:
                sessao.rollback()
            return ResultadoFinalizacao(
                sucesso=False,
                task_id=task_id,
                execucao_id=execucao_id,
                motivo='bloqueado_por_concorrencia',
            )
        # Outro OperationalError: rollback e relança.
        if sessao is not None:
            sessao.rollback()
        raise
    except Exception:
        if sessao is not None:
            sessao.rollback()
        raise
    finally:
        if sessao is not None:
            sessao.close()
