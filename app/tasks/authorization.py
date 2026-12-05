"""Serviço de autorização individual e persistente das tarefas.

Gerencia o estado de autorização (`autorizacao`) de cada tarefa registada na
tabela `task_queue`, com auditoria imutável em `task_queue_audit`.

Decisões de desenho (Etapa 2):
- Cada operação recebe a sessão SQLAlchemy do chamador (padrão dos modelos,
  idêntico a `models.reservar_execucao`). A função faz `flush()` para enviar
  as alterações para a transação e validar constraints, mas NÃO faz
  `commit()`. O chamador é responsável por `sessao.commit()` em caso de
  sucesso ou `sessao.rollback()` em caso de falha.
- A alteração de `task_queue` e o respetivo `INSERT` em `task_queue_audit`
  ocorrem na mesma transação (um único `flush()`); qualquer falha faz
  `rollback()` integral.
- Nunca altera `estado_operacional`, campos de reserva, executor nem
  `PIPE_TASKS_ARMADO`. Não integra a autorização na execução real.
- O registry (`app.tasks.registry`) é a fonte dos identificadores de tarefa;
  não há lista manual de nomes.
- Uma operação repetida que não altera o estado é idempotente: não gera uma
  nova entrada de auditoria.
- Transições não permitidas são rejeitadas explicitamente.
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.tasks import models, registry
from app.tasks.registry import ErroRegisto


# ── Mapeamento de operações para estados ─────────────────────────────────────

_OPERACAO_PARA_ESTADO = {
    'autorizar': 'autorizada',
    'suspender': 'suspensa',
    'bloquear': 'bloqueada',
}

_ESTADOS_AUTORIZACAO = (
    'bloqueada',
    'autorizada',
    'suspensa',
)

# Transições explícitas permitidas: (estado_anterior, novo_estado) -> acao.
# Uma transição não listada aqui é rejeitada com ErroRegisto.
_TRANSICOES_PERMITIDAS = {
    ('bloqueada', 'autorizada'): 'autorizar',
    ('suspensa', 'autorizada'): 'autorizar',
    ('autorizada', 'suspensa'): 'suspender',
    ('autorizada', 'bloqueada'): 'bloquear',
    ('suspensa', 'bloqueada'): 'bloquear',
}


def _estado_valido(estado: str) -> bool:
    return estado in _ESTADOS_AUTORIZACAO


def _proxima_ordem_ativacao(sessao: Session) -> int:
    """Devolve a próxima posição de ativação dentro da transação atual.

    Executado dentro da mesma transação da alteração de estado (não fora
    dela), o que, combinado com o `busy_timeout=5000` do engine, serializa
    chamadas concorrentes e impede lost updates na ordem de ativação.
    """
    resultado = sessao.execute(
        text('SELECT COALESCE(MAX(ordem_ativacao), 0) + 1 FROM task_queue')
    ).scalar()
    return int(resultado)


def _registar_auditoria(
    sessao: Session,
    *,
    task_id: str,
    acao: str,
    estado_anterior: Optional[str],
    estado_novo: Optional[str],
    ordem_anterior: Optional[int],
    ordem_nova: Optional[int],
    responsavel: str,
    origem: str,
    motivo: str,
    resultado: str,
) -> None:
    sessao.add(
        models.TaskQueueAudit(
            task_id=task_id,
            acao=acao,
            estado_anterior=estado_anterior,
            estado_novo=estado_novo,
            ocorrido_em=models.agora(),
            responsavel=responsavel,
            origem=origem,
            motivo=motivo,
            resultado=resultado,
            detalhes=(
                f'ordem_ativacao_anterior={ordem_anterior}; '
                f'ordem_ativacao_nova={ordem_nova}'
            ),
        )
    )


def _garante_registro(sessao: Session, task_id: str) -> models.TaskQueue:
    """Garante que existe um registo em `task_queue` para a tarefa.

    Novos registos começam com `autorizacao='bloqueada'` e
    `estado_operacional='ocioso'`. Registos existentes são deixados
    inalterados (não sobrepõe autorizações já existentes).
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
    return linha


def garante_registos_para_registry(sessao: Session) -> int:
    """Garante um registo bloqueado em `task_queue` para cada tarefa do
    registry.

    Registos já existentes são deixados inalterados (não sobrepõe
    autorizações). Devolve o número de registos novos criados.
    """
    criados = 0
    for spec in registry.listar_tasks():
        existente = sessao.get(models.TaskQueue, spec.id)
        if existente is None:
            _garante_registro(sessao, spec.id)
            criados += 1
    sessao.flush()
    return criados


def _validar_transicao(estado_anterior: str, novo_estado: str, acao: str) -> None:
    """Rejeita explicitamente transições que não estão na lista permitida."""
    chave = (estado_anterior, novo_estado)
    if chave not in _TRANSICOES_PERMITIDAS:
        destinos = sorted(
            novo for (origem, novo) in _TRANSICOES_PERMITIDAS
            if origem == estado_anterior
        )
        raise ErroRegisto(
            'transição de autorização não permitida: '
            f'{estado_anterior!r} -> {novo_estado!r} via {acao!r}. '
            f'Transições válidas para {estado_anterior!r}: {destinos}'
        ) from None


def _alterar_autorizacao(
    sessao: Session,
    *,
    task_id: str,
    novo_estado: str,
    acao: str,
    responsavel: str,
    origem: str,
    motivo: str,
) -> bool:
    """Altera a autorização de uma tarefa numa única transação.

    Responsabilidade do chamador: fazer `sessao.commit()` em caso de sucesso
    ou `sessao.rollback()` em caso de falha. Esta função não faz `commit`.

    Devolve `True` quando o estado foi alterado (auditoria gravada na mesma
    transação), `False` quando a operação foi idempotente (estado já igual,
    sem auditoria e sem tocar na sessão do chamador).
    Levanta `ErroRegisto` quando a tarefa não está registada no registry
    ou quando a transição não é permitida.
    Levanta `IntegrityError` (ou outra exceção de base de dados) quando a
    gravação falha; a sessão fica num estado conhecido (`rollback` já feito).
    """
    # 1. A tarefa deve estar registada no registry.
    try:
        registry.obter_task(task_id)
    except ErroRegisto as erro:
        raise ErroRegisto(
            f'tarefa {task_id!r} não registada no registry: {erro}'
        ) from None

    # 2. Lê o registo existente (se houver). Não cria ainda: só criamos
    #    depois de validar a transição, para não deixar registo pendente na
    #    sessão do chamador caso a transição seja rejeitada.
    linha = sessao.get(models.TaskQueue, task_id)
    estado_anterior = linha.autorizacao if linha is not None else 'bloqueada'
    ordem_anterior = linha.ordem_ativacao if linha is not None else None

    # 3. Idempotência: estado já igual, sem alteração nem auditoria.
    #    Devolvemos False sem commit nem rollback, preservando alterações
    #    pendentes não relacionadas que o chamador tenha na sessão.
    if estado_anterior == novo_estado:
        return False

    # 4. Validação explícita da transição permitida. Feita antes de criar
    # qualquer registo, para que uma transição inválida não deixe objeto
    # pendente na sessão.
    _validar_transicao(estado_anterior, novo_estado, acao)

    # 5. Só agora garante registo em task_queue (se não existir).
    # Não altera autorizações já existentes.
    if linha is None:
        linha = models.TaskQueue(
            task_id=task_id,
            autorizacao='bloqueada',
            estado_operacional='ocioso',
            reserva_versao=0,
        )
        sessao.add(linha)

    # 6. Atualiza o objeto da sessão diretamente (sincronização correta).
    linha.autorizacao = novo_estado
    linha.atualizado_em = models.agora()

    # 7. Ordem de ativação: atribui apenas na transição para 'autorizada'
    # quando não há ordem ou quando vem de 'bloqueada' (reautorização
    # após bloqueio recebe nova posição no final). Suspender/bloquear
    # não tocam na ordem.
    if novo_estado == 'autorizada' and (
        ordem_anterior is None or estado_anterior == 'bloqueada'
    ):
        linha.ordem_ativacao = _proxima_ordem_ativacao(sessao)
    ordem_nova = linha.ordem_ativacao

    # 8. Auditoria na mesma sessão (antes do flush).
    _registar_auditoria(
        sessao,
        task_id=task_id,
        acao=acao,
        estado_anterior=estado_anterior,
        estado_novo=novo_estado,
        ordem_anterior=ordem_anterior,
        ordem_nova=ordem_nova,
        responsavel=responsavel,
        origem=origem,
        motivo=motivo,
        resultado='sucesso',
    )

    # 9. Flush único: envia INSERT/UPDATE de task_queue + INSERT de auditoria
    # numa só transação. Em caso de falha (ex.: constraint, trigger), faz
    # rollback integral e relança a exceção.
    try:
        sessao.flush()
    except Exception:
        sessao.rollback()
        raise

    return True


# ── API pública ──────────────────────────────────────────────────────────────

def autorizar_tarefa(
    sessao: Session,
    task_id: str,
    responsavel: str,
    origem: str = 'manual',
    motivo: str = '',
) -> bool:
    """Autoriza uma tarefa registada (`bloqueada` → `autorizada`).

    Devolve `True` se a autorização foi concedida, `False` se já estava
    autorizada (idempotente, sem auditoria).
    O chamador é responsável por `sessao.commit()` / `sessao.rollback()`.
    """
    return _alterar_autorizacao(
        sessao,
        task_id=task_id,
        novo_estado='autorizada',
        acao='autorizar',
        responsavel=responsavel,
        origem=origem,
        motivo=motivo,
    )


def suspender_tarefa(
    sessao: Session,
    task_id: str,
    responsavel: str,
    origem: str = 'manual',
    motivo: str = '',
) -> bool:
    """Suspende uma tarefa autorizada (`autorizada` → `suspensa`).

    Devolve `True` se a suspensão foi aplicada, `False` se já estava suspensa
    (idempotente, sem auditoria).
    O chamador é responsável por `sessao.commit()` / `sessao.rollback()`.
    """
    return _alterar_autorizacao(
        sessao,
        task_id=task_id,
        novo_estado='suspensa',
        acao='suspender',
        responsavel=responsavel,
        origem=origem,
        motivo=motivo,
    )


def bloquear_tarefa(
    sessao: Session,
    task_id: str,
    responsavel: str,
    origem: str = 'manual',
    motivo: str = '',
) -> bool:
    """Bloqueia uma tarefa (`autorizada` ou `suspensa` → `bloqueada`).

    Devolve `True` se o bloqueio foi aplicado, `False` se já estava bloqueada
    (idempotente, sem auditoria).
    O chamador é responsável por `sessao.commit()` / `sessao.rollback()`.
    """
    return _alterar_autorizacao(
        sessao,
        task_id=task_id,
        novo_estado='bloqueada',
        acao='bloquear',
        responsavel=responsavel,
        origem=origem,
        motivo=motivo,
    )
