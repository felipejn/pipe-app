"""Reconfiguração dinâmica do scheduler (Fase 2, Bloco 2).

Cobre `SchedulerTarefas.reconfigurar()`, `obter_proxima_execucao()` e
`recarregar_tudo()`. O runtime é isolado da BD funcional, como no restante
infraestrutura de tarefas.

O scheduler é arrancado (pausado) em cada teste: `replace_existing` só é
aplicado com o scheduler em execução; com o scheduler parado os jobs ficam
meramente pendentes e duplicariam.
"""
import logging
import threading

import pytest

from app import create_app
from app.tasks import models, registry
from app.tasks.executor import Executor
from app.tasks.registry import task
from app.tasks.schedules import (
    FUSO_PADRAO,
    ErroAgendamento,
    agendamento_de_dict,
    diario,
    para_trigger,
)


@pytest.fixture
def runtime(tmp_path):
    app = create_app('testing')
    uri = 'sqlite:///{}'.format(tmp_path / 'tasks.db')
    app.config['TASKS_DATABASE_URI'] = uri
    app.config['PIPE_TASKS_ARMADO'] = '0'
    models.limpar_cache()
    models.criar_esquema(uri)
    registry.limpar_registo()
    yield app, uri
    registry.limpar_registo()
    models.limpar_cache()


@pytest.fixture
def make_scheduler(runtime):
    """Cria e arranca um `SchedulerTarefas`, encerrando-o no fim do teste."""
    app, uri = runtime
    criados = []

    def _criar(executor=None):
        from app.tasks.scheduler import SchedulerTarefas
        scheduler = SchedulerTarefas(app, executor or Executor(uri))
        scheduler.iniciar()
        criados.append(scheduler)
        return scheduler

    yield _criar
    for scheduler in criados:
        scheduler.encerrar()


def _ids_jobs(scheduler):
    return [job.id for job in scheduler.scheduler.get_jobs()
            if job.id.startswith('task:')]


# ── Adição e substituição ─────────────────────────────────────────────────

def test_reconfigurar_adiciona_job(make_scheduler):
    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()
    scheduler.reconfigurar(
        'tarefa',
        agendamento={'tipo': 'diario', 'parametros': {'hora': 9, 'minuto': 15}},
        activa=True,
    )

    job = scheduler.scheduler.get_job('task:tarefa')
    assert job is not None
    assert str(job.trigger.timezone) == 'Europe/Lisbon'
    assert _ids_jobs(scheduler) == ['task:tarefa']


def test_reconfigurar_substitui_job_existente(make_scheduler):
    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()
    scheduler.reconfigurar(
        'tarefa',
        agendamento={'tipo': 'diario', 'parametros': {'hora': 8, 'minuto': 0}},
    )
    primeiro = str(scheduler.scheduler.get_job('task:tarefa').trigger)

    scheduler.reconfigurar(
        'tarefa',
        agendamento={'tipo': 'diario', 'parametros': {'hora': 20, 'minuto': 30}},
    )

    assert _ids_jobs(scheduler) == ['task:tarefa']
    assert str(scheduler.scheduler.get_job('task:tarefa').trigger) != primeiro


def test_reconfigurar_remove_job_quando_inativa(make_scheduler):
    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()
    scheduler.reconfigurar('tarefa')
    assert scheduler.scheduler.get_job('task:tarefa') is not None

    scheduler.reconfigurar('tarefa', activa=False)

    assert scheduler.scheduler.get_job('task:tarefa') is None
    assert _ids_jobs(scheduler) == []


def test_reconfigurar_repoe_agendamento_original_do_registry(make_scheduler):
    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()
    scheduler.reconfigurar(
        'tarefa',
        agendamento={'tipo': 'diario', 'parametros': {'hora': 22, 'minuto': 45}},
    )

    scheduler.reconfigurar('tarefa', agendamento=None, activa=True)

    spec = registry.obter_task('tarefa')
    esperado = str(para_trigger(spec.agendamento, fuso=FUSO_PADRAO))
    assert str(scheduler.scheduler.get_job('task:tarefa').trigger) == esperado


# ── Próxima execução ──────────────────────────────────────────────────────

def test_obter_proxima_execucao(make_scheduler):
    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()

    assert scheduler.obter_proxima_execucao('tarefa') is not None
    assert scheduler.obter_proxima_execucao('desconhecida') is None


def test_obter_proxima_execucao_e_none_quando_job_removido(make_scheduler):
    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()
    scheduler.reconfigurar('tarefa', activa=False)

    assert scheduler.obter_proxima_execucao('tarefa') is None


# ── Validação e preservação ───────────────────────────────────────────────

def test_reconfigurar_agendamento_invalido_mantem_job_anterior(make_scheduler):
    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()
    scheduler.reconfigurar(
        'tarefa',
        agendamento={'tipo': 'diario', 'parametros': {'hora': 8, 'minuto': 0}},
    )
    antes = str(scheduler.scheduler.get_job('task:tarefa').trigger)

    with pytest.raises(ErroAgendamento):
        scheduler.reconfigurar(
            'tarefa',
            agendamento={'tipo': 'diario',
                         'parametros': {'hora': 99, 'minuto': 0}},
        )

    job = scheduler.scheduler.get_job('task:tarefa')
    assert job is not None
    assert str(job.trigger) == antes


def test_reconfigurar_preserva_opcoes_e_kwargs(make_scheduler):
    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()
    scheduler.reconfigurar('tarefa', timeout_s=12, tentativas_max=3)

    job = scheduler.scheduler.get_job('task:tarefa')
    assert job.coalesce is True
    assert job.max_instances == 1
    assert job.misfire_grace_time == 60
    assert job.kwargs['task_id'] == 'tarefa'
    assert job.kwargs['timeout_s'] == 12
    assert job.kwargs['tentativas_max'] == 3


# ── Execução em curso ─────────────────────────────────────────────────────

class _ExecutorBloqueado:
    """Executor cujo corpo bloqueia até ser libertado (teste de concorrência)."""

    def __init__(self):
        self.iniciou = threading.Event()
        self.libertar = threading.Event()
        self.concluiu = threading.Event()

    def executar(self, task_id, **kwargs):
        self.iniciou.set()
        self.libertar.wait(timeout=5)
        self.concluiu.set()
        return 'ok'


def test_reconfigurar_nao_cancela_execucao_em_curso(make_scheduler):
    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        return 'ok'

    executor = _ExecutorBloqueado()
    scheduler = make_scheduler(executor)

    execucao = threading.Thread(
        target=scheduler._executar, kwargs={'task_id': 'tarefa'})
    execucao.start()
    assert executor.iniciou.wait(timeout=2)

    # Remover o job não deve cancelar a execução já iniciada.
    scheduler.reconfigurar('tarefa', activa=False)
    assert scheduler.scheduler.get_job('task:tarefa') is None
    assert executor.concluiu.is_set() is False

    executor.libertar.set()
    execucao.join(timeout=2)

    assert executor.concluiu.is_set()
    assert not execucao.is_alive()


# ── Recarregamento ────────────────────────────────────────────────────────

def test_recarregar_tudo_nao_duplica_jobs(make_scheduler):
    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()
    assert len(_ids_jobs(scheduler)) == 1

    scheduler.recarregar_tudo()
    scheduler.recarregar_tudo()

    assert _ids_jobs(scheduler) == ['task:tarefa']


def test_recarregar_tudo_remove_jobs_nao_registados(make_scheduler):
    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()
    assert scheduler.scheduler.get_job('task:tarefa') is not None

    registry.limpar_registo()
    scheduler.recarregar_tudo()

    assert scheduler.scheduler.get_job('task:tarefa') is None
    assert _ids_jobs(scheduler) == []


def test_recarregar_tudo_aplica_override_persistido(make_scheduler, runtime):
    _, uri = runtime

    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    with models.obter_sessao(uri) as sessao:
        models.guardar_config(
            sessao, task_id='tarefa',
            agendamento='{"tipo": "diario", '
                        '"parametros": {"hora": 21, "minuto": 5}}')
        sessao.commit()

    scheduler = make_scheduler()
    scheduler.recarregar_tudo()

    job = scheduler.scheduler.get_job('task:tarefa')
    assert job is not None
    assert job.kwargs['timeout_s'] is None
    assert 'hour' in str(job.trigger)


# ── Fallback de override inválido ─────────────────────────────────────────

_OVERRIDE_INVALIDO = (
    '{"tipo": "diario", "parametros": {"hora": 99, "minuto": 0}}')


def _guardar_override(uri, task_id, agendamento, activa=None):
    with models.obter_sessao(uri) as sessao:
        models.guardar_config(sessao, task_id=task_id,
                              agendamento=agendamento, activa=activa)
        sessao.commit()


def test_fallback_override_invalido_no_arranque(make_scheduler, runtime):
    _, uri = runtime

    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    _guardar_override(uri, 'tarefa', _OVERRIDE_INVALIDO)

    scheduler = make_scheduler()

    job = scheduler.scheduler.get_job('task:tarefa')
    esperado = str(para_trigger(
        registry.obter_task('tarefa').agendamento, fuso=FUSO_PADRAO))
    assert job is not None
    assert str(job.trigger) == esperado


def test_fallback_override_invalido_em_runtime(make_scheduler, runtime):
    _, uri = runtime

    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    _guardar_override(
        uri, 'tarefa',
        '{"tipo": "diario", "parametros": {"hora": 21, "minuto": 5}}')

    scheduler = make_scheduler()
    personalizado = str(scheduler.scheduler.get_job('task:tarefa').trigger)

    _guardar_override(uri, 'tarefa', _OVERRIDE_INVALIDO)
    scheduler.recarregar_tudo()

    job = scheduler.scheduler.get_job('task:tarefa')
    esperado = str(para_trigger(
        registry.obter_task('tarefa').agendamento, fuso=FUSO_PADRAO))
    assert str(job.trigger) == esperado
    assert str(job.trigger) != personalizado


def test_desativada_com_override_invalido_continua_sem_job(
        make_scheduler, runtime):
    _, uri = runtime

    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    _guardar_override(uri, 'tarefa', _OVERRIDE_INVALIDO, activa=False)

    scheduler = make_scheduler()

    assert scheduler.scheduler.get_job('task:tarefa') is None


def test_override_valido_continua_a_funcionar(make_scheduler, runtime):
    _, uri = runtime

    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    _guardar_override(
        uri, 'tarefa',
        '{"tipo": "diario", "parametros": {"hora": 21, "minuto": 5}}')

    scheduler = make_scheduler()

    job = scheduler.scheduler.get_job('task:tarefa')
    esperado = str(para_trigger(
        agendamento_de_dict(
            {'tipo': 'diario', 'parametros': {'hora': 21, 'minuto': 5}}),
        fuso=FUSO_PADRAO))
    assert job is not None
    assert str(job.trigger) == esperado


def test_original_inexistente_nao_cria_job(make_scheduler, runtime):
    _, uri = runtime

    @task(id='tarefa', nome='Tarefa')
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    _guardar_override(uri, 'tarefa', _OVERRIDE_INVALIDO)

    scheduler = make_scheduler()

    assert scheduler.scheduler.get_job('task:tarefa') is None


def test_log_regista_tarefa_e_indicacao_de_fallback(
        make_scheduler, runtime, caplog):
    _, uri = runtime

    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    _guardar_override(uri, 'tarefa', _OVERRIDE_INVALIDO)

    with caplog.at_level(logging.ERROR, logger='app.tasks.scheduler'):
        make_scheduler()

    assert 'tarefa' in caplog.text
    assert 'override' in caplog.text.lower()
    assert 'original' in caplog.text.lower()