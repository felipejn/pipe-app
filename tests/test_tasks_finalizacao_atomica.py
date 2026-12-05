"""Testes da finalização e libertação atómicas (Etapa 4.2.2.5).

Valida que a finalização da TaskRun, a libertação da reserva e a respetiva
auditoria ocorrem numa única transação SQLite (BEGIN IMMEDIATE + um único
commit), sem estados parciais.

Toda a base de dados é temporária (ficheiro em tmp_path) — nunca toca em
instance/ nem em bases de dados de produção.
"""
import threading
import time
from unittest.mock import patch

import pytest
from sqlalchemy import select, text

from app.tasks import models, registry
from app.tasks.executor import Executor
from app.tasks.reservation import (
    adquirir_reserva,
    finalizar_execucao_e_libertar_reserva,
    libertar_reserva,
)
from app.tasks.reservation import ResultadoFinalizacao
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
    u = f'sqlite:///{tmp_path}/atomica.db'
    models.criar_esquema(u)
    yield u
    models.limpar_cache()


# ── Helpers ──────────────────────────────────────────────────────────────────

def _registar_tarefa(tarefa_id: str, nome: str = None,
                     categoria: str = 'sistema'):
    @task(id=tarefa_id, nome=nome or tarefa_id, categoria=categoria)
    def _corpo():
        return 'ok'
    return _corpo


def _criar_schema(uri):
    models.criar_esquema(uri)


def _inserir_taskqueue(sessao, task_id: str, *,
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
                       autorizacao='autorizada'):
    from datetime import timedelta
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


def _inserir_taskrun(sessao, task_id: str, *, estado='em_execucao',
                     run_id=None, chave=None, tentativas=1,
                     inicio=None, fim=None, erro=None):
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


def _criar_taskrun_commitada(uri, task_id: str, estado='em_execucao',
                             inicio=None):
    sessao = models.obter_sessao(uri)
    try:
        run = _inserir_taskrun(
            sessao, task_id, estado=estado, inicio=inicio)
        sessao.commit()
        return run.id
    finally:
        sessao.close()


def _ler_run(uri, run_id):
    with models.obter_sessao(uri) as sessao:
        return sessao.get(models.TaskRun, run_id)


def _ler_reserva(uri, task_id: str):
    with models.obter_sessao(uri) as sessao:
        linha = sessao.get(models.TaskQueue, task_id)
        if linha is None:
            return None
        return {campo: getattr(linha, campo)
                for campo in models._CAMPOS_RESERVA}


def _contar_auditoria(uri, task_id: str, acao: str = 'libertar') -> int:
    with models.obter_sessao(uri) as sessao:
        q = sessao.query(models.TaskQueueAudit).filter_by(task_id=task_id)
        if acao is not None:
            q = q.filter_by(acao=acao)
        return q.count()


# ── 1. Finalização normal ──


def test_finalizacao_normal_taskrun_terminal_reserva_ociosa_auditoria(uri):
    """Finalização normal: TaskRun terminal, reserva ociosa e auditoria
    presente numa única transação."""
    _criar_schema(uri)
    _registar_tarefa('t_ok')
    execucao_id = _criar_taskrun_commitada(uri, 't_ok')
    sessao = models.obter_sessao(uri)
    try:
        _inserir_taskqueue(sessao, 't_ok')
        sessao.commit()
    finally:
        sessao.close()

    r = finalizar_execucao_e_libertar_reserva(
        uri, task_id='t_ok', execucao_id=execucao_id, tentativas=1,
        estado='sucesso', reserva_versao=1, responsavel='worker-antigo',
        mensagem='feito', motivo='fim de execução')

    assert r.sucesso is True
    assert r.task_run_atualizada is True
    assert r.reserva_libertada is True
    assert r.auditoria_persistida is True

    run = _ler_run(uri, execucao_id)
    assert run.estado == 'sucesso'
    assert run.fim is not None
    assert run.mensagem == 'feito'

    reserva = _ler_reserva(uri, 't_ok')
    assert reserva is not None
    assert all(v is None for v in reserva.values())

    assert _contar_auditoria(uri, 't_ok', 'libertar') == 1


# ── 2. Atomicidade: exceção na auditoria → rollback total ──


def test_excecao_na_auditoria_provoca_rollback_total(uri, monkeypatch):
    """Exceção na inserção da auditoria: rollback total, TaskRun não
    finalizada, reserva não libertada, sem auditoria parcial."""
    _criar_schema(uri)
    _registar_tarefa('t_boom')
    execucao_id = _criar_taskrun_commitada(uri, 't_boom')
    sessao = models.obter_sessao(uri)
    try:
        _inserir_taskqueue(sessao, 't_boom')
        sessao.commit()
    finally:
        sessao.close()

    def _boom_init(self, *args, **kwargs):
        raise RuntimeError('falha simulada na auditoria')

    with patch.object(models.TaskQueueAudit, '__init__', _boom_init):
        with pytest.raises(RuntimeError, match='falha simulada na auditoria'):
            finalizar_execucao_e_libertar_reserva(
                uri, task_id='t_boom', execucao_id=execucao_id,
                tentativas=1, estado='sucesso', reserva_versao=1,
                responsavel='worker-antigo', motivo='fim de execução')

    # Rollback total: nada foi alterado.
    run = _ler_run(uri, execucao_id)
    assert run.estado == 'em_execucao'

    reserva = _ler_reserva(uri, 't_boom')
    assert reserva is not None
    assert all(v is not None for v in reserva.values())

    assert _contar_auditoria(uri, 't_boom', 'libertar') == 0


# ── 5. task_id incompatível com execucao_id ──


def test_task_id_incompativel_nao_altera_nada(uri):
    """task_id diferente do da TaskRun: não altera nada (UPDATE afeta 0
    linhas na TaskRun por causa do WHERE task_id)."""
    _criar_schema(uri)
    _registar_tarefa('t_a')
    _registar_tarefa('t_b')
    execucao_id = _criar_taskrun_commitada(uri, 't_a')
    sessao = models.obter_sessao(uri)
    try:
        _inserir_taskqueue(sessao, 't_a')
        _inserir_taskqueue(sessao, 't_b')
        sessao.commit()
    finally:
        sessao.close()

    r = finalizar_execucao_e_libertar_reserva(
        uri, task_id='t_b', execucao_id=execucao_id, tentativas=1,
        estado='sucesso', reserva_versao=1, responsavel='worker-antigo',
        motivo='fim de execução')

    assert r.sucesso is False
    assert 'task_run_nao_encontrada' in r.motivo

    # Nada alterado.
    run = _ler_run(uri, execucao_id)
    assert run.estado == 'em_execucao'
    reserva = _ler_reserva(uri, 't_a')
    assert reserva is not None
    assert all(v is not None for v in reserva.values())
    assert _contar_auditoria(uri, 't_a', 'libertar') == 0


# ── 6. Reserva inexistente: rollback da finalização ──


def test_reserva_inexistente_rollback_da_finalizacao(uri):
    """Reserva inexistente: rollback integral, TaskRun não fica terminal,
    sem auditoria."""
    _criar_schema(uri)
    _registar_tarefa('t_sem_reserva')
    execucao_id = _criar_taskrun_commitada(uri, 't_sem_reserva')
    # Não criar TaskQueue para 't_sem_reserva'.

    r = finalizar_execucao_e_libertar_reserva(
        uri, task_id='t_sem_reserva', execucao_id=execucao_id,
        tentativas=1, estado='sucesso', reserva_versao=1,
        responsavel='worker-antigo', motivo='fim de execução')

    assert r.sucesso is False
    assert 'reserva_incompativel' in r.motivo

    # TaskRun revertida (não ficou terminal).
    run = _ler_run(uri, execucao_id)
    assert run.estado == 'em_execucao'

    assert _contar_auditoria(uri, 't_sem_reserva', 'libertar') == 0


# ── 11. Exceção inesperada na transação: rollback + relança ──


def test_excecao_inesperada_propagada_com_rollback(uri, monkeypatch):
    """Exceção inesperada durante a transação: rollback integral, nenhuma
    alteração parcial, exceção propagada."""
    _criar_schema(uri)
    _registar_tarefa('t_exc')
    execucao_id = _criar_taskrun_commitada(uri, 't_exc')
    sessao = models.obter_sessao(uri)
    try:
        _inserir_taskqueue(sessao, 't_exc')
        sessao.commit()
    finally:
        sessao.close()

    def _boom_begin(*args, **kwargs):
        raise RuntimeError('erro inesperado na base de dados')

    with patch('app.tasks.reservation._iniciar_transacao_imediata',
               _boom_begin):
        with pytest.raises(RuntimeError, match='erro inesperado na base de dados'):
            finalizar_execucao_e_libertar_reserva(
                uri, task_id='t_exc', execucao_id=execucao_id,
                tentativas=1, estado='sucesso', reserva_versao=1,
                responsavel='worker-antigo', motivo='fim de execução')

    # Rollback total: nada alterado.
    run = _ler_run(uri, execucao_id)
    assert run.estado == 'em_execucao'
    reserva = _ler_reserva(uri, 't_exc')
    assert reserva is not None
    assert all(v is not None for v in reserva.values())
    assert _contar_auditoria(uri, 't_exc', 'libertar') == 0


# ── 12. Compensação continua funcional ──


def test_caminho_compensacao_continua_funcional(uri):
    """A compensação (libertar_reserva chamada diretamente) continua a
    funcionar para reservas adquiridas antes do início da execução."""
    _criar_schema(uri)
    _registar_tarefa('t_comp')
    sessao = models.obter_sessao(uri)
    try:
        # Reserva já ociosa (sem campos preenchidos): simula "reserva
        # inexistente" para libertar_reserva.
        _inserir_taskqueue(sessao, 't_comp', estado_operacional='ocioso',
                           reserva_versao=1,
                           reservado_por=None, reservado_por_pid=None,
                           reservado_por_boot_id=None,
                           reservado_por_starttime_ticks=None,
                           reservado_por_starttime_hz=None,
                           reservado_por_pid_namespace=None,
                           reservado_por_container_id=None,
                           reserva_expira_em=None)
        sessao.commit()
    finally:
        sessao.close()

    # libertar_reserva continua a funcionar como serviço independente.
    resultado = libertar_reserva(
        uri, task_id='t_comp', reserva_versao=1,
        responsavel='worker-antigo', motivo='compensacao')

    # Reserva inexistente (campos vazios) → não liberta, sem erro grave.
    assert resultado.liberado is False
    assert resultado.motivo == 'reserva_inexistente'


# ── 13. SQLITE_BUSY na finalização atómica (T1) ──


def test_sqlite_busy_finalizacao_atomica(uri):
    """SQLITE_BUSY durante finalização atómica: rollback total, sem
    alterações parciais, resultado de concorrência identificado."""
    _criar_schema(uri)
    _registar_tarefa('t_busy')
    execucao_id = _criar_taskrun_commitada(uri, 't_busy')
    sessao_setup = models.obter_sessao(uri)
    try:
        _inserir_taskqueue(sessao_setup, 't_busy')
        sessao_setup.commit()
    finally:
        sessao_setup.close()

    # Ligação A: inicia BEGIN IMMEDIATE e mantém bloqueio de escrita.
    sessao_a = models.obter_sessao(uri)
    sessao_a.execute(text('BEGIN IMMEDIATE'))

    # Ligação B: tenta finalizar (vai bloquear até busy_timeout expirar).
    r = finalizar_execucao_e_libertar_reserva(
        uri, task_id='t_busy', execucao_id=execucao_id, tentativas=1,
        estado='sucesso', reserva_versao=1, responsavel='worker-antigo',
        motivo='fim de execução')

    # Deve devolver resultado de concorrência.
    assert r.sucesso is False
    assert r.motivo == 'bloqueado_por_concorrencia'

    # TaskRun permanece em_execucao (rollback total).
    run = _ler_run(uri, execucao_id)
    assert run.estado == 'em_execucao'

    # Reserva permanece ocupada com campos originais.
    reserva = _ler_reserva(uri, 't_busy')
    assert reserva is not None
    assert all(v is not None for v in reserva.values())

    # Sem auditoria.
    assert _contar_auditoria(uri, 't_busy', 'libertar') == 0

    # Libertar bloqueio da ligação A.
    sessao_a.rollback()
    sessao_a.close()


# ── 14. Monitor utiliza explicitamente a função transacional (T2) ──


def test_monitora_utiliza_funcao_transacional(uri, monkeypatch):
    """Monitor utiliza explicitamente finalizar_execucao_e_libertar_reserva
    e não chama _finalizar_condicional nem libertar_reserva separadamente."""
    _criar_schema(uri)
    _registar_tarefa('t_mon_trans')
    sessao = models.obter_sessao(uri)
    try:
        run = models.criar_execucao(
            sessao, task_id='t_mon_trans', origem='auto',
            estado='em_execucao', agora=models.agora())
        sessao.add(models.TaskQueue(
            task_id='t_mon_trans', autorizacao='autorizada',
            estado_operacional='em_execucao', reserva_versao=1,
            reservado_por='worker-antigo', reservado_por_pid=1234,
            reservado_por_boot_id='boot-antigo',
            reservado_por_starttime_ticks=1000,
            reservado_por_starttime_hz=100,
            reservado_por_pid_namespace='ns-antigo',
            reservado_por_container_id='ctr-antigo',
            reserva_expira_em=models.agora()))
        sessao.commit()
        execucao_id = run.id
    finally:
        sessao.close()

    chamada_transacional = []
    chamada_finalizar_condicional = []
    chamada_libertar_reserva = []

    def _falsa_transacional(uri, *, task_id, execucao_id, tentativas, estado,
                            reserva_versao, responsavel, mensagem=None,
                            erro=None, motivo='fim de execução'):
        chamada_transacional.append((task_id, execucao_id, tentativas, estado,
                                     reserva_versao, responsavel, motivo))
        return ResultadoFinalizacao(
            sucesso=True, task_id=task_id, execucao_id=execucao_id,
            reserva_versao=reserva_versao, task_run_atualizada=True,
            reserva_libertada=True, auditoria_persistida=True)

    monkeypatch.setattr(
        'app.tasks.executor.finalizar_execucao_e_libertar_reserva',
        _falsa_transacional)
    monkeypatch.setattr(Executor, '_finalizar_condicional',
                        lambda *a, **k: chamada_finalizar_condicional.append(True))
    monkeypatch.setattr('app.tasks.executor.libertar_reserva',
                        lambda *a, **k: chamada_libertar_reserva.append(True))

    class _ThreadFalsa:
        def join(self, timeout=None):
            return None

    executor = Executor(uri, janela_espera=0.05)
    inicio = time.monotonic()
    executor._monitorar_thread(
        _ThreadFalsa(), {'estado': 'sucesso', 'mensagem': 'ok'},
        't_mon_trans', execucao_id, 1, 1, 'worker-antigo', uri, inicio)

    # A função transacional foi chamada.
    assert len(chamada_transacional) == 1
    assert chamada_transacional[0][0] == 't_mon_trans'
    assert chamada_transacional[0][1] == execucao_id
    assert chamada_transacional[0][2] == 1  # tentativas

    # As funções separadas NÃO foram chamadas.
    assert chamada_finalizar_condicional == []
    assert chamada_libertar_reserva == []


# ── 15. Concorrência entre finalização e nova aquisição (T3) ──


def test_concorrencia_finalizacao_vs_nova_aquisicao(uri):
    """Concorrência entre finalização atómica e nova aquisição da mesma tarefa.

    Duas threads executam simultaneamente a finalização e uma tentativa de
    aquisição para o mesmo task_id. O BEGIN IMMEDIATE serializa as escritas,
    pelo que não existe janela em que a reserva fique livre antes da
    finalização da TaskRun. Depois do commit, não existem duas reservas
    simultâneas.
    """
    _criar_schema(uri)
    _registar_tarefa('t_conc')
    execucao_id = _criar_taskrun_commitada(uri, 't_conc')
    sessao_setup = models.obter_sessao(uri)
    try:
        _inserir_taskqueue(sessao_setup, 't_conc')
        sessao_setup.commit()
    finally:
        sessao_setup.close()

    inicio_finalizacao = threading.Event()
    inicio_aquisicao = threading.Event()
    resultado_finalizacao = {}
    resultado_aquisicao = {}

    def thread_finalizacao():
        inicio_finalizacao.set()
        inicio_aquisicao.wait(5)
        r = finalizar_execucao_e_libertar_reserva(
            uri, task_id='t_conc', execucao_id=execucao_id, tentativas=1,
            estado='sucesso', reserva_versao=1, responsavel='worker-antigo',
            motivo='fim de execução')
        resultado_finalizacao['r'] = r

    def thread_aquisicao():
        inicio_aquisicao.set()
        inicio_finalizacao.wait(5)
        r = adquirir_reserva(uri, task_id='t_conc', responsavel='worker-novo',
                             origem='auto', motivo='execucao')
        resultado_aquisicao['r'] = r

    t1 = threading.Thread(target=thread_finalizacao)
    t2 = threading.Thread(target=thread_aquisicao)
    t1.start()
    t2.start()
    t1.join(10)
    t2.join(10)

    # A finalização deve ter sucesso (uma das duas obteve o bloqueio primeiro).
    assert resultado_finalizacao['r'].sucesso is True

    # A aquisição ou foi rejeitada (reserva ainda em execução) ou bloqueada
    # por concorrência; nunca adquiriu uma reserva duplicada.
    r_aq = resultado_aquisicao['r']
    assert r_aq.adquirido is False
    assert r_aq.motivo in ('bloqueado por concorrencia',
                           'tarefa em em_execucao',
                           'reserva já existente')

    # Depois da finalização, a reserva está ociosa e a TaskRun terminal.
    sessao = models.obter_sessao(uri)
    try:
        linha = sessao.get(models.TaskQueue, 't_conc')
        assert linha.estado_operacional == 'ocioso'
        assert all(getattr(linha, c) is None
                   for c in models._CAMPOS_RESERVA)
    finally:
        sessao.close()

    run = _ler_run(uri, execucao_id)
    assert run.estado == 'sucesso'

    # Não existem duas reservas simultâneas (só uma linha TaskQueue).
    sessao = models.obter_sessao(uri)
    try:
        total = sessao.execute(
            select(models.TaskQueue).where(
                models.TaskQueue.task_id == 't_conc')).scalars().all()
        assert len(total) == 1
    finally:
        sessao.close()
