"""Testes isolados da reconciliação segura de execuções e reservas (Bloco 3B).

Toda a base de dados é temporária (ficheiro em tmp_path) — nunca toca em
instance/ nem em bases de dados de produção.

A identidade do processo é simulada via `patch` de `classificar_identidade`,
para evitar dependência de /proc e tornar os testes determinísticos.
"""
from datetime import timedelta
from unittest.mock import patch

import pytest
from sqlalchemy import select

from app.tasks import models, registry
from app.tasks.executor import Executor
from app.tasks.process_identity import (
    IdentidadeProcesso,
    PROCESSO_TERMINADO,
)
from app.tasks.registry import task


@pytest.fixture(autouse=True)
def _isolar(monkeypatch):
    """Nenhum teste toca na BD real: cache limpo e registry vazio a cada teste."""
    monkeypatch.setenv('TASKS_DATABASE_URI', 'sqlite:///:memory:')
    models.limpar_cache()
    registry.limpar_registo()
    yield
    registry.limpar_registo()
    models.limpar_cache()


@pytest.fixture
def uri(tmp_path):
    u = f'sqlite:///{tmp_path}/recon.db'
    models.criar_esquema(u)
    yield u
    models.limpar_cache()


# ── Helpers ──────────────────────────────────────────────────────────────────

def _registar_tarefa(tarefa_id: str, nome: str = None, categoria: str = ''):
    @task(id=tarefa_id, nome=nome or tarefa_id, categoria=categoria)
    def _corpo():
        return None
    return _corpo


def _criar_schema(uri):
    models.criar_esquema(uri)


def _inserir_taskqueue(
    sessao,
    task_id: str,
    *,
    estado_operacional='em_execucao',
    reserva_versao=1,
    reservado_por='worker-antigo',
    reservado_por_pid=1234,
    reservado_por_boot_id='boot-antigo',
    reservado_por_starttime_ticks=1000,
    reservado_por_starttime_hz=100,
    reservado_por_pid_namespace='ns-antigo',
    reservado_por_container_id='ctr-antigo',
    reserva_expira_em=None,
    autorizacao='autorizada',
):
    if reserva_expira_em is None and estado_operacional == 'em_execucao':
        reserva_expira_em = models.agora() + timedelta(seconds=3600)
    linha = models.TaskQueue(
        task_id=task_id,
        autorizacao=autorizacao,
        estado_operacional=estado_operacional,
        reserva_versao=reserva_versao,
        reservado_por=reservado_por,
        reservado_por_pid=reservado_por_pid,
        reservado_por_boot_id=reservado_por_boot_id,
        reservado_por_starttime_ticks=reservado_por_starttime_ticks,
        reservado_por_starttime_hz=reservado_por_starttime_hz,
        reservado_por_pid_namespace=reservado_por_pid_namespace,
        reservado_por_container_id=reservado_por_container_id,
        reserva_expira_em=reserva_expira_em,
    )
    sessao.add(linha)
    sessao.flush()
    return linha


def _inserir_taskrun(
    sessao,
    task_id: str,
    *,
    estado='em_execucao',
    run_id=None,
    chave=None,
    tentativas=1,
    inicio=None,
    fim=None,
    erro=None,
):
    run = models.TaskRun(
        task_id=task_id,
        chave_idempotencia=chave,
        estado=estado,
        origem='auto',
        inicio=inicio or models.agora(),
        fim=fim,
        duracao_ms=None,
        mensagem=None,
        erro=erro,
        tentativas=tentativas,
        pedido_id=None,
    )
    sessao.add(run)
    sessao.flush()
    return run


def _contar_auditorias_reconciliacao(sessao, task_id: str) -> int:
    return sessao.query(models.TaskQueueAudit).filter_by(
        task_id=task_id, acao='reconciliar').count()


def _reserva_ocupada(sessao, task_id: str) -> bool:
    linha = sessao.get(models.TaskQueue, task_id)
    return linha is not None and linha.estado_operacional == 'em_execucao'


def _reserva_liberta(sessao, task_id: str) -> bool:
    linha = sessao.get(models.TaskQueue, task_id)
    return (
        linha is not None
        and linha.estado_operacional == 'ocioso'
        and all(getattr(linha, c) is None for c in models._CAMPOS_RESERVA)
    )


def _run_em_execucao(sessao, task_id: str):
    return sessao.execute(
        select(models.TaskRun).where(
            models.TaskRun.task_id == task_id,
            models.TaskRun.estado == 'em_execucao',
        )
    ).scalars().all()


def _chamar_reconciliacao(uri, agora=None):
    """Chama a reconciliação directamente (sem commit) e devolve a sessão."""
    sessao = models.obter_sessao(uri)
    total = models.reconciliar_execucoes(sessao, agora=agora)
    return sessao, total


# ── 1. Uma TaskRun em_execucao + processo terminado → interrompida, reserva libertada, auditoria ──
def test_uma_run_processo_terminado_marca_e_liberta(uri):
    _criar_schema(uri)
    _registar_tarefa('tarefa_a')
    sessao = models.obter_sessao(uri)
    try:
        _inserir_taskqueue(sessao, 'tarefa_a')
        run = _inserir_taskrun(sessao, 'tarefa_a', estado='em_execucao')
        sessao.commit()
    finally:
        sessao.close()

    with patch('app.tasks.models.classificar_identidade',
               return_value=PROCESSO_TERMINADO):
        sessao, total = _chamar_reconciliacao(uri)
        sessao.commit()

    with models.obter_sessao(uri) as s2:
        run_db = s2.get(models.TaskRun, run.id)
        assert run_db.estado == 'interrompida'
        assert run_db.erro is not None
        assert 'reconciliação segura' in run_db.erro
        assert not _reserva_ocupada(s2, 'tarefa_a')
        assert _reserva_liberta(s2, 'tarefa_a')
        assert _contar_auditorias_reconciliacao(s2, 'tarefa_a') == 1
        aud = s2.query(models.TaskQueueAudit).filter_by(
            task_id='tarefa_a', acao='reconciliar').first()
        assert aud.execucao_id == run.id
    assert total == 1


# ── 2. Uma TaskRun em_execucao + processo ativo → tudo inalterado ──
def test_uma_run_processo_ativo_nada_altera(uri):
    _criar_schema(uri)
    _registar_tarefa('tarefa_a')
    sessao = models.obter_sessao(uri)
    try:
        _inserir_taskqueue(sessao, 'tarefa_a')
        _inserir_taskrun(sessao, 'tarefa_a', estado='em_execucao')
        sessao.commit()
    finally:
        sessao.close()

    with patch('app.tasks.models.classificar_identidade',
               return_value='mesmo_processo'):
        sessao, total = _chamar_reconciliacao(uri)
        sessao.commit()

    with models.obter_sessao(uri) as s2:
        runs = _run_em_execucao(s2, 'tarefa_a')
        assert len(runs) == 1
        assert runs[0].estado == 'em_execucao'
        assert _reserva_ocupada(s2, 'tarefa_a')
        assert _contar_auditorias_reconciliacao(s2, 'tarefa_a') == 0
    assert total == 0


# ── 3. Uma TaskRun em_execucao + identidade indeterminada → tudo inalterado ──
def test_uma_run_identidade_indeterminada_nada_altera(uri):
    _criar_schema(uri)
    _registar_tarefa('tarefa_a')
    sessao = models.obter_sessao(uri)
    try:
        _inserir_taskqueue(sessao, 'tarefa_a')
        _inserir_taskrun(sessao, 'tarefa_a', estado='em_execucao')
        sessao.commit()
    finally:
        sessao.close()

    with patch('app.tasks.models.classificar_identidade',
               return_value='indeterminado'):
        sessao, total = _chamar_reconciliacao(uri)
        sessao.commit()

    with models.obter_sessao(uri) as s2:
        runs = _run_em_execucao(s2, 'tarefa_a')
        assert len(runs) == 1
        assert runs[0].estado == 'em_execucao'
        assert _reserva_ocupada(s2, 'tarefa_a')
        assert _contar_auditorias_reconciliacao(s2, 'tarefa_a') == 0
    assert total == 0


# ── 4b. Responsável diferente do proprietário → não liberta reserva ──
def test_libertacao_responsavel_diferente_nao_altera_reserva(uri):
    """O UPDATE condicional valida também `reservado_por == responsavel`.
    Um responsável diferente não deve libertar a reserva."""
    _criar_schema(uri)
    _registar_tarefa('tarefa_a')
    sessao = models.obter_sessao(uri)
    try:
        _inserir_taskqueue(sessao, 'tarefa_a')
        _inserir_taskrun(sessao, 'tarefa_a', estado='em_execucao')
        sessao.commit()
    finally:
        sessao.close()

    with patch('app.tasks.models.classificar_identidade',
               return_value=PROCESSO_TERMINADO):
        sessao, total = _chamar_reconciliacao(uri)
        sessao.commit()

    # A reconciliação passa linha.reservado_por como responsavel, pelo que
    # a libertação deve ocorrer (o proprietário coincide consigo mesmo).
    # Validamos a função diretamente com um responsavel diferente.
    with models.obter_sessao(uri) as s2:
        linha = s2.get(models.TaskQueue, 'tarefa_a')
        assert linha is not None
        assert linha.estado_operacional == 'ocioso'  # já libertada acima

    # Agora recriamos o cenário para testar responsavel diferente.
    sessao2 = models.obter_sessao(uri)
    try:
        sessao2.add(models.TaskQueue(
            task_id='tarefa_b', autorizacao='autorizada',
            estado_operacional='em_execucao', reserva_versao=1,
            reservado_por='worker-antigo', reservado_por_pid=1234,
            reservado_por_boot_id='boot-antigo',
            reservado_por_starttime_ticks=1000,
            reservado_por_starttime_hz=100,
            reservado_por_pid_namespace='ns-antigo',
            reservado_por_container_id='ctr-antigo',
            reserva_expira_em=models.agora() + timedelta(seconds=3600)))
        _registar_tarefa('tarefa_b')
        sessao2.commit()
    finally:
        sessao2.close()

    # Chamar _libertar_reserva_na_sessao diretamente com responsavel diferente.
    sessao3 = models.obter_sessao(uri)
    try:
        linha = sessao3.get(models.TaskQueue, 'tarefa_b')
        liberada = models._libertar_reserva_na_sessao(
            sessao3, linha, responsavel='worker-outro',
            motivo='reconciliacao: processo terminado')
        assert liberada is False
        sessao3.rollback()
    finally:
        sessao3.close()

    with models.obter_sessao(uri) as s4:
        linha = s4.get(models.TaskQueue, 'tarefa_b')
        assert linha.estado_operacional == 'em_execucao'  # inalterada
        assert linha.reservado_por == 'worker-antigo'  # inalterado


# ── 4b.2. Reconciliar_execucoes: libertação rejeitada → nada alterado ──
def test_reconciliacao_libertacao_rejeitada_taskrun_intacta(uri):
    """Quando _libertar_reserva_na_sessao devolve False dentro de
    reconciliar_execucoes(), a TaskRun deve continuar em_execucao, a reserva
    deve permanecer ocupada e não deve existir auditoria de sucesso."""
    _criar_schema(uri)
    _registar_tarefa('tarefa_a')
    sessao = models.obter_sessao(uri)
    try:
        _inserir_taskqueue(sessao, 'tarefa_a')
        run = _inserir_taskrun(sessao, 'tarefa_a', estado='em_execucao')
        sessao.commit()
    finally:
        sessao.close()

    def _falsa_libertacao(sessao_arg, linha_arg, *, responsavel, motivo):
        return False

    with patch('app.tasks.models.classificar_identidade',
               return_value=PROCESSO_TERMINADO), \
         patch('app.tasks.models._libertar_reserva_na_sessao',
               side_effect=_falsa_libertacao):
        sessao, total = _chamar_reconciliacao(uri)
        sessao.commit()

    with models.obter_sessao(uri) as s2:
        run_db = s2.get(models.TaskRun, run.id)
        assert run_db.estado == 'em_execucao'  # inalterada
        assert _reserva_ocupada(s2, 'tarefa_a')  # reserva ainda ocupada
        assert _contar_auditorias_reconciliacao(s2, 'tarefa_a') == 0  # sem auditoria
    assert total == 0


# ── 4b.3. Reconciliar_execucoes: exceção na libertação → rollback SAVEPOINT ──
def test_reconciliacao_excecao_libertacao_rollback(uri):
    """Quando _libertar_reserva_na_sessao levanta exceção dentro de
    reconciliar_execucoes(), o SAVEPOINT deve ser desfeito: TaskRun e reserva
    permanecem intactas e não existe auditoria parcial."""
    _criar_schema(uri)
    _registar_tarefa('tarefa_a')
    sessao = models.obter_sessao(uri)
    try:
        _inserir_taskqueue(sessao, 'tarefa_a')
        run = _inserir_taskrun(sessao, 'tarefa_a', estado='em_execucao')
        sessao.commit()
    finally:
        sessao.close()

    def _libertacao_que_falha(sessao_arg, linha_arg, *, responsavel, motivo):
        raise RuntimeError('falha simulada na libertação')

    with patch('app.tasks.models.classificar_identidade',
               return_value=PROCESSO_TERMINADO), \
         patch('app.tasks.models._libertar_reserva_na_sessao',
               side_effect=_libertacao_que_falha):
        sessao = models.obter_sessao(uri)
        try:
            with pytest.raises(RuntimeError, match='falha simulada na libertação'):
                models.reconciliar_execucoes(sessao, agora=models.agora())
        finally:
            sessao.close()  # sem commit: tudo desfeito

    # Nada foi persistido (não houve commit exterior).
    with models.obter_sessao(uri) as s2:
        run_db = s2.get(models.TaskRun, run.id)
        assert run_db.estado == 'em_execucao'  # inalterada
        assert _reserva_ocupada(s2, 'tarefa_a')  # reserva ainda ocupada
        assert _contar_auditorias_reconciliacao(s2, 'tarefa_a') == 0  # sem auditoria


# ── 4b.4. Passo 2: falha na auditoria → rollback SAVEPOINT (reserva ocupada) ──
def test_reconciliacao_passo2_falha_auditoria_rollback(uri):
    """Quando _registar_auditoria_reconciliacao lança exceção no passo 2,
    o SAVEPOINT deve ser desfeito: a reserva permanece ocupada e não existe
    auditoria de sucesso."""
    _criar_schema(uri)
    _registar_tarefa('tarefa_a')
    sessao = models.obter_sessao(uri)
    try:
        # Reserva ocupada sem TaskRun em_execucao.
        _inserir_taskqueue(sessao, 'tarefa_a')
        sessao.commit()
    finally:
        sessao.close()

    def _auditoria_que_falha(*args, **kwargs):
        raise RuntimeError('falha simulada na auditoria')

    with patch('app.tasks.models.classificar_identidade',
               return_value=PROCESSO_TERMINADO), \
         patch('app.tasks.models._registar_auditoria_reconciliacao',
               side_effect=_auditoria_que_falha):
        sessao = models.obter_sessao(uri)
        try:
            with pytest.raises(RuntimeError, match='falha simulada na auditoria'):
                models.reconciliar_execucoes(sessao, agora=models.agora())
        finally:
            sessao.close()  # sem commit exterior

    # Após rollback do SAVEPOINT, a reserva permanece ocupada.
    with models.obter_sessao(uri) as s2:
        linha = s2.get(models.TaskQueue, 'tarefa_a')
        assert linha.estado_operacional == 'em_execucao'  # ainda ocupada
        assert linha.reservado_por == 'worker-antigo'
        assert linha.reservado_por_pid == 1234
        assert linha.reservado_por_boot_id == 'boot-antigo'
        assert linha.reservado_por_starttime_ticks == 1000
        assert linha.reservado_por_starttime_hz == 100
        assert linha.reservado_por_pid_namespace == 'ns-antigo'
        assert linha.reservado_por_container_id == 'ctr-antigo'
        assert linha.reserva_expira_em is not None
        assert _contar_auditorias_reconciliacao(s2, 'tarefa_a') == 0  # sem auditoria


# ── 4b.5. Passo 2: libertação rejeitada → SAVEPOINT revertido, sem auditoria ──
def test_reconciliacao_passo2_libertacao_rejeitada(uri):
    """Quando _libertar_reserva_na_sessao devolve False no passo 2, o
    SAVEPOINT deve ser revertido, a reserva permanece ocupada e não existe
    auditoria de sucesso."""
    _criar_schema(uri)
    _registar_tarefa('tarefa_a')
    sessao = models.obter_sessao(uri)
    try:
        _inserir_taskqueue(sessao, 'tarefa_a')
        sessao.commit()
    finally:
        sessao.close()

    def _falsa_libertacao(sessao_arg, linha_arg, *, responsavel, motivo):
        return False

    with patch('app.tasks.models.classificar_identidade',
               return_value=PROCESSO_TERMINADO), \
         patch('app.tasks.models._libertar_reserva_na_sessao',
               side_effect=_falsa_libertacao):
        sessao, total = _chamar_reconciliacao(uri)
        sessao.commit()

    with models.obter_sessao(uri) as s2:
        linha = s2.get(models.TaskQueue, 'tarefa_a')
        assert linha.estado_operacional == 'em_execucao'  # ainda ocupada
        assert linha.reservado_por == 'worker-antigo'  # intacto
        assert _contar_auditorias_reconciliacao(s2, 'tarefa_a') == 0  # sem auditoria
    assert total == 0


# ── 4. TaskRun em_execucao com reserva já libertada (estado ocioso) → nada ──
def test_run_em_execucao_reserva_ociosa_nada_altera(uri):
    _criar_schema(uri)
    _registar_tarefa('tarefa_a')
    sessao = models.obter_sessao(uri)
    try:
        # Reserva já libertada (estado ocioso, campos de reserva vazios).
        sessao.add(models.TaskQueue(
            task_id='tarefa_a', autorizacao='autorizada',
            estado_operacional='ocioso', reserva_versao=1,
            reservado_por=None, reservado_por_pid=None,
            reservado_por_boot_id=None, reservado_por_starttime_ticks=None,
            reservado_por_starttime_hz=None,
            reservado_por_pid_namespace=None,
            reservado_por_container_id=None, reserva_expira_em=None))
        _inserir_taskrun(sessao, 'tarefa_a', estado='em_execucao')
        sessao.commit()
    finally:
        sessao.close()

    with patch('app.tasks.models.classificar_identidade',
               return_value=PROCESSO_TERMINADO):
        sessao, total = _chamar_reconciliacao(uri)
        sessao.commit()

    with models.obter_sessao(uri) as s2:
        runs = _run_em_execucao(s2, 'tarefa_a')
        assert len(runs) == 1
        assert runs[0].estado == 'em_execucao'
        linha = s2.get(models.TaskQueue, 'tarefa_a')
        assert linha.estado_operacional == 'ocioso'
        assert _contar_auditorias_reconciliacao(s2, 'tarefa_a') == 0
    assert total == 0


# ── 5. TaskRun sem reserva → permanece inalterada ──
def test_run_sem_reserva_permanece_inalterada(uri):
    _criar_schema(uri)
    _registar_tarefa('tarefa_a')
    sessao = models.obter_sessao(uri)
    try:
        # Sem TaskQueue para 'tarefa_a'.
        _inserir_taskrun(sessao, 'tarefa_a', estado='em_execucao')
        sessao.commit()
    finally:
        sessao.close()

    with patch('app.tasks.models.classificar_identidade',
               return_value=PROCESSO_TERMINADO):
        sessao, total = _chamar_reconciliacao(uri)
        sessao.commit()

    with models.obter_sessao(uri) as s2:
        runs = _run_em_execucao(s2, 'tarefa_a')
        assert len(runs) == 1
        assert runs[0].estado == 'em_execucao'
        assert _contar_auditorias_reconciliacao(s2, 'tarefa_a') == 0
    assert total == 0


# ── 6. TaskRun terminal + reserva órfã → preservar TaskRun e libertar reserva ──
def test_run_terminal_reserva_orfã_preserva_run_liberta_reserva(uri):
    _criar_schema(uri)
    _registar_tarefa('tarefa_a')
    sessao = models.obter_sessao(uri)
    try:
        _inserir_taskqueue(sessao, 'tarefa_a')
        # TaskRun terminal (sucesso).
        run = _inserir_taskrun(
            sessao, 'tarefa_a', estado='sucesso',
            erro=None, fim=models.agora())
        sessao.commit()
    finally:
        sessao.close()

    with patch('app.tasks.models.classificar_identidade',
               return_value=PROCESSO_TERMINADO):
        sessao, total = _chamar_reconciliacao(uri)
        sessao.commit()

    with models.obter_sessao(uri) as s2:
        run_db = s2.get(models.TaskRun, run.id)
        assert run_db.estado == 'sucesso'  # preservado
        assert not _reserva_ocupada(s2, 'tarefa_a')
        assert _reserva_liberta(s2, 'tarefa_a')
        assert _contar_auditorias_reconciliacao(s2, 'tarefa_a') == 1
        aud = s2.query(models.TaskQueueAudit).filter_by(
            task_id='tarefa_a', acao='reconciliar').first()
        assert aud.execucao_id is None  # passo 2: sem associação inequívoca
    assert total == 1


# ── 7. Reserva sem TaskRun + processo terminado → libertar, execucao_id=NULL ──
def test_reserva_sem_taskrun_terminado_liberta_execucao_id_null(uri):
    _criar_schema(uri)
    _registar_tarefa('tarefa_a')
    sessao = models.obter_sessao(uri)
    try:
        _inserir_taskqueue(sessao, 'tarefa_a')
        # Sem TaskRun.
        sessao.commit()
    finally:
        sessao.close()

    with patch('app.tasks.models.classificar_identidade',
               return_value=PROCESSO_TERMINADO):
        sessao, total = _chamar_reconciliacao(uri)
        sessao.commit()

    with models.obter_sessao(uri) as s2:
        assert not _reserva_ocupada(s2, 'tarefa_a')
        assert _reserva_liberta(s2, 'tarefa_a')
        assert _contar_auditorias_reconciliacao(s2, 'tarefa_a') == 1
        aud = s2.query(models.TaskQueueAudit).filter_by(
            task_id='tarefa_a', acao='reconciliar').first()
        assert aud.execucao_id is None
    assert total == 1


# ── 8. Reserva sem TaskRun + processo ativo → manter ──
def test_reserva_sem_taskrun_processo_ativo_manter(uri):
    _criar_schema(uri)
    _registar_tarefa('tarefa_a')
    sessao = models.obter_sessao(uri)
    try:
        _inserir_taskqueue(sessao, 'tarefa_a')
        sessao.commit()
    finally:
        sessao.close()

    with patch('app.tasks.models.classificar_identidade',
               return_value='mesmo_processo'):
        sessao, total = _chamar_reconciliacao(uri)
        sessao.commit()

    with models.obter_sessao(uri) as s2:
        assert _reserva_ocupada(s2, 'tarefa_a')
        assert _contar_auditorias_reconciliacao(s2, 'tarefa_a') == 0
    assert total == 0


# ── 9. Reserva sem TaskRun + identidade indeterminada → manter ──
def test_reserva_sem_taskrun_indeterminado_manter(uri):
    _criar_schema(uri)
    _registar_tarefa('tarefa_a')
    sessao = models.obter_sessao(uri)
    try:
        _inserir_taskqueue(sessao, 'tarefa_a')
        sessao.commit()
    finally:
        sessao.close()

    with patch('app.tasks.models.classificar_identidade',
               return_value='indeterminado'):
        sessao, total = _chamar_reconciliacao(uri)
        sessao.commit()

    with models.obter_sessao(uri) as s2:
        assert _reserva_ocupada(s2, 'tarefa_a')
        assert _contar_auditorias_reconciliacao(s2, 'tarefa_a') == 0
    assert total == 0


# ── 10. Várias TaskRuns em_execucao → não alterar nenhuma; libertar apenas reserva ──
def test_varias_runs_em_execucao_nao_altera_runs_liberta_reserva(uri):
    _criar_schema(uri)
    _registar_tarefa('tarefa_a')
    sessao = models.obter_sessao(uri)
    try:
        _inserir_taskqueue(sessao, 'tarefa_a')
        _inserir_taskrun(sessao, 'tarefa_a', estado='em_execucao')
        _inserir_taskrun(sessao, 'tarefa_a', estado='em_execucao')
        sessao.commit()
    finally:
        sessao.close()

    with patch('app.tasks.models.classificar_identidade',
               return_value=PROCESSO_TERMINADO):
        sessao, total = _chamar_reconciliacao(uri)
        sessao.commit()

    with models.obter_sessao(uri) as s2:
        runs = _run_em_execucao(s2, 'tarefa_a')
        assert len(runs) == 2
        for r in runs:
            assert r.estado == 'em_execucao'  # inalteradas
        assert not _reserva_ocupada(s2, 'tarefa_a')
        assert _reserva_liberta(s2, 'tarefa_a')
        assert _contar_auditorias_reconciliacao(s2, 'tarefa_a') == 1
        aud = s2.query(models.TaskQueueAudit).filter_by(
            task_id='tarefa_a', acao='reconciliar').first()
        assert aud.execucao_id is None
    assert total == 1


# ── 11. Nenhuma TaskRun em_execucao, mas histórico terminal → preservar histórico, auditar NULL ──
def test_sem_run_em_execucao_historico_terminal_preserva_audita_null(uri):
    _criar_schema(uri)
    _registar_tarefa('tarefa_a')
    sessao = models.obter_sessao(uri)
    try:
        _inserir_taskqueue(sessao, 'tarefa_a')
        _inserir_taskrun(sessao, 'tarefa_a', estado='falha',
                         erro='erro antigo', fim=models.agora())
        sessao.commit()
    finally:
        sessao.close()

    with patch('app.tasks.models.classificar_identidade',
               return_value=PROCESSO_TERMINADO):
        sessao, total = _chamar_reconciliacao(uri)
        sessao.commit()

    with models.obter_sessao(uri) as s2:
        runs = s2.execute(
            select(models.TaskRun).where(
                models.TaskRun.task_id == 'tarefa_a')).scalars().all()
        assert len(runs) == 1
        assert runs[0].estado == 'falha'  # preservado
        assert not _reserva_ocupada(s2, 'tarefa_a')
        assert _reserva_liberta(s2, 'tarefa_a')
        assert _contar_auditorias_reconciliacao(s2, 'tarefa_a') == 1
        aud = s2.query(models.TaskQueueAudit).filter_by(
            task_id='tarefa_a', acao='reconciliar').first()
        assert aud.execucao_id is None  # passo 2: sem associação inequívoca
    assert total == 1


# ── 12. UPDATE condicional da TaskRun: duração_ms calculada quando há início ──
def test_update_condicional_calcula_duracao_ms(uri):
    _criar_schema(uri)
    _registar_tarefa('tarefa_a')
    inicio = models.agora() - timedelta(seconds=10)
    sessao = models.obter_sessao(uri)
    try:
        _inserir_taskqueue(sessao, 'tarefa_a')
        run = _inserir_taskrun(
            sessao, 'tarefa_a', estado='em_execucao', inicio=inicio)
        sessao.commit()
    finally:
        sessao.close()

    momento_fixo = models.agora()
    with patch('app.tasks.models.classificar_identidade',
               return_value=PROCESSO_TERMINADO), \
         patch('app.tasks.models._agora_actual', return_value=momento_fixo):
        sessao, total = _chamar_reconciliacao(uri)
        sessao.commit()

    with models.obter_sessao(uri) as s3:
        run_db = s3.get(models.TaskRun, run.id)
        assert run_db.estado == 'interrompida'
        assert run_db.fim is not None
        # duração_ms deve cobrir os ~10 segundos de início até agora.
        assert run_db.duracao_ms is not None
        assert run_db.duracao_ms >= 9000
        assert not _reserva_ocupada(s3, 'tarefa_a')
        assert _reserva_liberta(s3, 'tarefa_a')
    assert total == 1


# ── 13. Dois reconciliadores concorrentes → sem dupla libertação nem corrupção ──
def test_dois_reconciliadores_concorrentes_sem_dupla_libertacao(uri):
    _criar_schema(uri)
    _registar_tarefa('tarefa_a')
    sessao = models.obter_sessao(uri)
    try:
        _inserir_taskqueue(sessao, 'tarefa_a')
        _inserir_taskrun(sessao, 'tarefa_a', estado='em_execucao')
        sessao.commit()
    finally:
        sessao.close()

    # Primeiro reconciliador.
    with patch('app.tasks.models.classificar_identidade',
               return_value=PROCESSO_TERMINADO):
        s1, total1 = _chamar_reconciliacao(uri)
        s1.commit()

    # Segundo reconciliador: já não há nada para fazer.
    with patch('app.tasks.models.classificar_identidade',
               return_value=PROCESSO_TERMINADO):
        s2, total2 = _chamar_reconciliacao(uri)
        s2.commit()

    with models.obter_sessao(uri) as s3:
        runs = _run_em_execucao(s3, 'tarefa_a')
        assert len(runs) == 0  # já foi marcada como interrompida
        run_db = s3.execute(
            select(models.TaskRun).where(
                models.TaskRun.task_id == 'tarefa_a')).scalars().first()
        assert run_db is not None
        assert run_db.estado == 'interrompida'
        assert _reserva_liberta(s3, 'tarefa_a')
        # Apenas uma entrada de auditoria (sem dupla libertação).
        assert _contar_auditorias_reconciliacao(s3, 'tarefa_a') == 1
    assert total1 == 1
    assert total2 == 0


# ── 14. Falha na inserção da auditoria → rollback integral ──
def test_falha_auditoria_rollback_integral(uri):
    _criar_schema(uri)
    _registar_tarefa('tarefa_a')
    sessao = models.obter_sessao(uri)
    try:
        _inserir_taskqueue(sessao, 'tarefa_a')
        _inserir_taskrun(sessao, 'tarefa_a', estado='em_execucao')
        sessao.commit()
    finally:
        sessao.close()

    def _boom(*args, **kwargs):
        raise RuntimeError('falha simulada na auditoria')

    with patch('app.tasks.models.classificar_identidade',
               return_value=PROCESSO_TERMINADO), \
         patch.object(models.TaskQueueAudit, '__init__', _boom):
        sessao = models.obter_sessao(uri)
        try:
            with pytest.raises(RuntimeError, match='falha simulada na auditoria'):
                models.reconciliar_execucoes(sessao, agora=models.agora())
        finally:
            sessao.close()  # rollback implícito (sem commit)

    # Nada foi persistido (não houve commit).
    with models.obter_sessao(uri) as s3:
        assert _reserva_ocupada(s3, 'tarefa_a')
        runs = _run_em_execucao(s3, 'tarefa_a')
        assert len(runs) == 1
        assert runs[0].estado == 'em_execucao'
        assert _contar_auditorias_reconciliacao(s3, 'tarefa_a') == 0


# ── 15. Lease expirada sem prova de morte → não libertar ──
def test_lease_expirada_sem_prova_morte_nao_liberta(uri):
    _criar_schema(uri)
    _registar_tarefa('tarefa_a')
    sessao = models.obter_sessao(uri)
    try:
        _inserir_taskqueue(
            sessao, 'tarefa_a',
            reserva_expira_em=models.agora() - timedelta(seconds=60),
        )
        _inserir_taskrun(sessao, 'tarefa_a', estado='em_execucao')
        sessao.commit()
    finally:
        sessao.close()

    # classificar_identidade devolve INDETERMINADO (sem prova de término).
    with patch('app.tasks.models.classificar_identidade',
               return_value='indeterminado'):
        sessao, total = _chamar_reconciliacao(uri)
        sessao.commit()

    with models.obter_sessao(uri) as s2:
        assert _reserva_ocupada(s2, 'tarefa_a')
        runs = _run_em_execucao(s2, 'tarefa_a')
        assert len(runs) == 1
        assert runs[0].estado == 'em_execucao'
        assert _contar_auditorias_reconciliacao(s2, 'tarefa_a') == 0
    assert total == 0


# ── 16. Auditoria append-only continua protegida ──
def test_auditoria_append_only_protegida(uri):
    _criar_schema(uri)
    _registar_tarefa('tarefa_a')
    sessao = models.obter_sessao(uri)
    try:
        _inserir_taskqueue(sessao, 'tarefa_a')
        _inserir_taskrun(sessao, 'tarefa_a', estado='em_execucao')
        sessao.commit()
    finally:
        sessao.close()

    with patch('app.tasks.models.classificar_identidade',
               return_value=PROCESSO_TERMINADO):
        sessao, total = _chamar_reconciliacao(uri)
        sessao.commit()

    with models.obter_sessao(uri) as s2:
        aud = s2.query(models.TaskQueueAudit).filter_by(
            task_id='tarefa_a', acao='reconciliar').first()
        assert aud is not None
        aud_id = aud.id
        # Tentativa de UPDATE deve falhar (trigger append-only).
        from sqlalchemy.exc import IntegrityError
        try:
            aud.resultado = 'alterado'
            s2.commit()
            pytest.fail('UPDATE na auditoria deveria ter falhado')
        except IntegrityError:
            s2.rollback()
    assert total == 1


# ── 17. Execução sem reserva não é marcada como interrompida ──
def test_execucao_sem_reserva_nao_marcada_interrompida(uri):
    _criar_schema(uri)
    _registar_tarefa('tarefa_a')
    sessao = models.obter_sessao(uri)
    try:
        # TaskRun sem TaskQueue correspondente.
        _inserir_taskrun(sessao, 'tarefa_a', estado='em_execucao')
        sessao.commit()
    finally:
        sessao.close()

    with patch('app.tasks.models.classificar_identidade',
               return_value=PROCESSO_TERMINADO):
        sessao, total = _chamar_reconciliacao(uri)
        sessao.commit()

    with models.obter_sessao(uri) as s2:
        runs = _run_em_execucao(s2, 'tarefa_a')
        assert len(runs) == 1
        assert runs[0].estado == 'em_execucao'
        assert _contar_auditorias_reconciliacao(s2, 'tarefa_a') == 0
    assert total == 0


# ── 18. Nenhuma tarefa é executada ou reenfileirada pela reconciliação ──
def test_reconciliacao_nao_executa_nem_reenfileira(uri):
    _criar_schema(uri)
    executado = []

    tarefa_id = 'tarefa_recon_nao_executa'

    @task(id=tarefa_id, nome=tarefa_id, categoria='')
    def _corpo():
        executado.append(True)
        return None

    sessao = models.obter_sessao(uri)
    try:
        _inserir_taskqueue(sessao, tarefa_id)
        _inserir_taskrun(sessao, tarefa_id, estado='em_execucao')
        sessao.commit()
    finally:
        sessao.close()

    with patch('app.tasks.models.classificar_identidade',
               return_value=PROCESSO_TERMINADO):
        sessao, total = _chamar_reconciliacao(uri)
        sessao.commit()

    assert executado == []  # nenhum corpo executado
    assert total == 1
    with models.obter_sessao(uri) as s2:
        assert not _reserva_ocupada(s2, tarefa_id)
        runs = s2.execute(
            select(models.TaskRun).where(
                models.TaskRun.task_id == tarefa_id)).scalars().all()
        assert len(runs) == 1
        assert runs[0].estado == 'interrompida'
