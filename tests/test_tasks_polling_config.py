"""Polling dinâmico de `task_config` (Fase 2, Bloco 3).

Cobre `PollerConfig`: sincronização inicial, deteção de criação/atualização/
remoção/recriação por fingerprint, ciclo resiliente a erros e encerramento
controlado. O runtime é isolado da BD funcional, como no restante infraestrutura
de tarefas.
"""
import threading
import time
from unittest.mock import patch

import pytest

from app import create_app
from app.tasks import models, registry
from app.tasks.executor import Executor
from app.tasks.polling import PollerConfig
from app.tasks.registry import task
from app.tasks.schedules import FUSO_PADRAO, diario, para_trigger

_OVERRIDE_A = '{"tipo": "diario", "parametros": {"hora": 9, "minuto": 0}}'
_OVERRIDE_B = '{"tipo": "diario", "parametros": {"hora": 21, "minuto": 5}}'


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

    def _criar():
        from app.tasks.scheduler import SchedulerTarefas
        scheduler = SchedulerTarefas(app, Executor(uri))
        scheduler.iniciar()
        criados.append(scheduler)
        return scheduler

    yield _criar
    for scheduler in criados:
        scheduler.encerrar()


def _guardar_config(uri, task_id, agendamento=None, activa=None,
                    timeout_s=None, tentativas_max=None):
    with models.obter_sessao(uri) as sessao:
        models.guardar_config(sessao, task_id=task_id, agendamento=agendamento,
                              activa=activa, timeout_s=timeout_s,
                              tentativas_max=tentativas_max)
        sessao.commit()


def _eliminar_config(uri, task_id):
    with models.obter_sessao(uri) as sessao:
        sessao.query(models.TaskConfig).filter(
            models.TaskConfig.task_id == task_id).delete()
        sessao.commit()


def _trigger_original(task_id):
    spec = registry.obter_task(task_id)
    return str(para_trigger(spec.agendamento, fuso=FUSO_PADRAO))


def _trigger_override(agendamento_json):
    import json
    from app.tasks.schedules import agendamento_de_dict
    return str(para_trigger(
        agendamento_de_dict(json.loads(agendamento_json)), fuso=FUSO_PADRAO))


# ── Sincronização inicial ─────────────────────────────────────────────────

def test_sincronizacao_inicial_faz_reload(make_scheduler, runtime):
    app, uri = runtime

    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()
    poller = PollerConfig(app, scheduler, intervalo_s=0.01)

    chamadas = []
    original = scheduler.recarregar_tudo
    scheduler.recarregar_tudo = lambda: (chamadas.append(1), original())

    poller.sincronizar_inicial()

    assert len(chamadas) == 1
    assert poller._sincronizado is True


def test_sincronizacao_inicial_marca_snapshot_no_sucesso(make_scheduler, runtime):
    app, uri = runtime

    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()
    poller = PollerConfig(app, scheduler, intervalo_s=0.01)

    poller.sincronizar_inicial()

    assert poller._sincronizado is True
    assert poller._snapshot is not None


def test_falha_reload_inicial_nao_marca_e_retenta(make_scheduler, runtime):
    app, uri = runtime

    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()
    poller = PollerConfig(app, scheduler, intervalo_s=0.01)

    with patch.object(scheduler, 'recarregar_tudo',
                      side_effect=RuntimeError('falha')):
        with pytest.raises(RuntimeError):
            poller.sincronizar_inicial()
    assert poller._sincronizado is False
    assert poller._snapshot is None

    # Retenta com sucesso.
    poller.sincronizar_inicial()
    assert poller._sincronizado is True


def test_falha_leitura_inicial_nao_marca_e_retenta(make_scheduler, runtime):
    app, uri = runtime

    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()
    poller = PollerConfig(app, scheduler, intervalo_s=0.01)

    with patch.object(poller, '_ler_snapshot',
                      side_effect=RuntimeError('sem bd')):
        with pytest.raises(RuntimeError):
            poller.sincronizar_inicial()
    assert poller._sincronizado is False
    assert poller._snapshot is None

    poller.sincronizar_inicial()
    assert poller._sincronizado is True


def test_convergencia_alteracao_entre_carregar_e_snapshot(make_scheduler, runtime):
    app, uri = runtime

    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()  # carregar() já correu aqui
    _guardar_config(uri, 'tarefa', _OVERRIDE_A)  # alteração antes do snapshot

    poller = PollerConfig(app, scheduler, intervalo_s=0.01)
    poller.sincronizar_inicial()

    job = scheduler.scheduler.get_job('task:tarefa')
    assert job is not None
    assert str(job.trigger) == _trigger_override(_OVERRIDE_A)


# ── Deteção de alterações ─────────────────────────────────────────────────

def test_deteccao_criacao_de_config(make_scheduler, runtime):
    app, uri = runtime

    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()
    poller = PollerConfig(app, scheduler, intervalo_s=0.01)
    poller.sincronizar_inicial()
    assert scheduler.scheduler.get_job('task:tarefa') is not None

    _guardar_config(uri, 'tarefa', _OVERRIDE_A)
    poller.verificar()

    job = scheduler.scheduler.get_job('task:tarefa')
    assert str(job.trigger) == _trigger_override(_OVERRIDE_A)


def test_deteccao_atualizacao_de_versao(make_scheduler, runtime):
    app, uri = runtime

    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()
    _guardar_config(uri, 'tarefa', _OVERRIDE_A)
    poller = PollerConfig(app, scheduler, intervalo_s=0.01)
    poller.sincronizar_inicial()

    _guardar_config(uri, 'tarefa', _OVERRIDE_B)
    poller.verificar()

    job = scheduler.scheduler.get_job('task:tarefa')
    assert str(job.trigger) == _trigger_override(_OVERRIDE_B)


def test_deteccao_remocao_de_config(make_scheduler, runtime):
    app, uri = runtime

    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()
    _guardar_config(uri, 'tarefa', _OVERRIDE_A)
    poller = PollerConfig(app, scheduler, intervalo_s=0.01)
    poller.sincronizar_inicial()

    _eliminar_config(uri, 'tarefa')
    poller.verificar()

    job = scheduler.scheduler.get_job('task:tarefa')
    assert str(job.trigger) == _trigger_original('tarefa')


def test_sem_alteracoes_nao_chama_recarregar(make_scheduler, runtime):
    app, uri = runtime

    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()
    poller = PollerConfig(app, scheduler, intervalo_s=0.01)

    chamadas = []
    original = scheduler.recarregar_tudo
    scheduler.recarregar_tudo = lambda: (chamadas.append(1), original())

    poller.sincronizar_inicial()
    assert len(chamadas) == 1

    poller.verificar()  # sem alterações
    assert len(chamadas) == 1


def test_tabela_vazia_sem_alteracoes(make_scheduler, runtime):
    app, uri = runtime

    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()
    poller = PollerConfig(app, scheduler, intervalo_s=0.01)

    chamadas = []
    original = scheduler.recarregar_tudo
    scheduler.recarregar_tudo = lambda: (chamadas.append(1), original())

    poller.sincronizar_inicial()  # tabela vazia
    assert len(chamadas) == 1

    poller.verificar()  # continua vazia
    assert len(chamadas) == 1


# ── Resiliência e ciclo de vida ───────────────────────────────────────────

def test_erro_temporario_de_bd_nao_termina_worker(make_scheduler, runtime):
    app, uri = runtime

    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()
    poller = PollerConfig(app, scheduler, intervalo_s=0.01)

    with patch.object(scheduler, 'recarregar_tudo',
                      side_effect=RuntimeError('bd indisponível')):
        poller.iniciar()
        time.sleep(0.1)
        assert poller.ativo  # thread continua viva
        poller.encerrar()

    assert not poller.ativo


def test_encerramento_junta_thread(make_scheduler, runtime):
    app, uri = runtime

    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()
    poller = PollerConfig(app, scheduler, intervalo_s=0.01)
    poller.iniciar()
    assert poller.ativo

    poller.encerrar()

    assert not poller.ativo
    assert not poller._thread.is_alive()


def test_nao_duplica_threads(make_scheduler, runtime):
    app, uri = runtime

    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()
    poller = PollerConfig(app, scheduler, intervalo_s=0.01)
    poller.iniciar()
    primeira = poller._thread
    poller.iniciar()  # não deve criar segunda thread

    assert poller._thread is primeira
    nomes = [t.name for t in threading.enumerate()
             if t.name == 'pipe-task-config-polling']
    assert len(nomes) == 1

    poller.encerrar()


def test_nao_cancela_execucao_em_curso(make_scheduler, runtime):
    app, uri = runtime
    app.config['PIPE_TASKS_ARMADO'] = '1'
    iniciou = threading.Event()
    libertar = threading.Event()

    @task(id='tarefa', nome='Tarefa', categoria='sistema',
          agendamento=diario(7, 0))
    def executar():
        iniciou.set()
        libertar.wait(timeout=5)
        return 'ok'

    scheduler = make_scheduler()
    poller = PollerConfig(app, scheduler, intervalo_s=0.01)
    poller.sincronizar_inicial()

    executor = Executor(uri)
    resultado = {}

    def _correr():
        with app.app_context():
            resultado['r'] = executor.executar('tarefa')

    t = threading.Thread(target=_correr)
    t.start()
    assert iniciou.wait(timeout=2)

    _guardar_config(uri, 'tarefa', _OVERRIDE_A)
    poller.verificar()  # recarrega; não deve cancelar a execução em curso

    libertar.set()
    t.join(timeout=5)
    assert resultado['r'].estado == 'sucesso'


def test_recarregar_tudo_aplicado_com_scheduler_real(make_scheduler, runtime):
    app, uri = runtime

    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()
    _guardar_config(uri, 'tarefa', _OVERRIDE_A)
    poller = PollerConfig(app, scheduler, intervalo_s=0.01)

    poller.sincronizar_inicial()

    job = scheduler.scheduler.get_job('task:tarefa')
    assert job is not None
    assert str(job.trigger) == _trigger_override(_OVERRIDE_A)


def test_recriacao_mesma_versao_conteudo_diferente_detetada(
        make_scheduler, runtime):
    app, uri = runtime

    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()
    _guardar_config(uri, 'tarefa', _OVERRIDE_A)  # versao 0
    poller = PollerConfig(app, scheduler, intervalo_s=0.01)
    poller.sincronizar_inicial()

    # Elimina e recria com a mesma versao (0), mas conteúdo diferente.
    _eliminar_config(uri, 'tarefa')
    _guardar_config(uri, 'tarefa', _OVERRIDE_B)  # versao 0 novamente

    poller.verificar()

    job = scheduler.scheduler.get_job('task:tarefa')
    assert str(job.trigger) == _trigger_override(_OVERRIDE_B)


def test_encerramento_durante_reload_termina_antes_do_scheduler(
        make_scheduler, runtime):
    app, uri = runtime

    @task(id='tarefa', nome='Tarefa', agendamento=diario(7, 0))
    def executar():
        raise AssertionError('o callback não deve correr no arranque')

    scheduler = make_scheduler()
    poller = PollerConfig(app, scheduler, intervalo_s=0.01)

    iniciou = threading.Event()
    libertar = threading.Event()
    original = scheduler.recarregar_tudo

    def reload_bloqueado():
        iniciou.set()
        libertar.wait(timeout=5)
        original()

    scheduler.recarregar_tudo = reload_bloqueado

    poller.iniciar()
    assert iniciou.wait(timeout=2)

    concluiu = threading.Event()

    def _encerrar():
        poller.encerrar()
        concluiu.set()

    t = threading.Thread(target=_encerrar)
    t.start()
    time.sleep(0.05)

    # O encerramento não regressa enquanto o reload estiver em curso.
    assert not concluiu.is_set()
    assert poller.ativo
    assert scheduler.ativo  # scheduler ainda não encerrado

    libertar.set()
    t.join(timeout=5)

    assert concluiu.is_set()
    assert not poller.ativo
