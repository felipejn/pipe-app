"""Scheduler autónomo para as tarefas registadas do PIPE."""
import json
import logging
import threading
from datetime import datetime

from apscheduler.events import EVENT_SCHEDULER_STARTED
from apscheduler.schedulers.blocking import BlockingScheduler

from app.tasks import models, registry
from app.tasks.schedules import FUSO_PADRAO, agendamento_de_dict, para_trigger

logger = logging.getLogger(__name__)


class SchedulerTarefas:
    """Carrega agendamentos e executa-os num BlockingScheduler dedicado."""

    def __init__(self, app, executor):
        self.app = app
        self.executor = executor
        self.scheduler = BlockingScheduler(
            timezone=FUSO_PADRAO,
            job_defaults={
                'coalesce': True,
                'max_instances': 1,
                'misfire_grace_time': 60,
            },
        )
        self._thread = None
        self._iniciado = threading.Event()
        self._erro_arranque = None
        self._carregado = False

    @property
    def ativo(self):
        return bool(self._thread and self._thread.is_alive())

    def carregar(self):
        """Regista os agendamentos do registry e os overrides persistidos."""
        if self._carregado:
            return
        with self.app.app_context():
            configs = {}
            with models.obter_sessao(self.app.config.get(
                    'TASKS_DATABASE_URI')) as sessao:
                configs = {
                    config.task_id: config
                    for config in sessao.query(models.TaskConfig).all()
                }

            for spec in registry.listar_tasks():
                config = configs.get(spec.id)
                activa = spec.activa if config is None else config.activa
                if not activa:
                    continue
                agendamento = spec.agendamento
                if config and config.agendamento:
                    try:
                        agendamento = agendamento_de_dict(
                            json.loads(config.agendamento))
                    except (TypeError, ValueError, json.JSONDecodeError):
                        logger.exception(
                            'Agendamento persistido inválido para %s', spec.id)
                        continue
                if agendamento is None:
                    continue
                self.scheduler.add_job(
                    self._executar,
                    trigger=para_trigger(agendamento, fuso=FUSO_PADRAO),
                    id=f'task:{spec.id}',
                    name=spec.nome,
                    kwargs={
                        'task_id': spec.id,
                        'timeout_s': config.timeout_s if config else None,
                        'tentativas_max': (
                            config.tentativas_max if config else None),
                    },
                    coalesce=True,
                    max_instances=1,
                    misfire_grace_time=60,
                    replace_existing=True,
                )
        self._carregado = True

    def _executar(self, task_id, timeout_s=None, tentativas_max=None):
        # Executor faz a verificação de armamento no próprio limite de execução.
        with self.app.app_context():
            chave = 'scheduler:{}:{}'.format(
                task_id, datetime.now(FUSO_PADRAO).isoformat(timespec='seconds'))
            return self.executor.executar(
                task_id, chave=chave, origem='auto',
                timeout_s=timeout_s, tentativas_max=tentativas_max)

    def iniciar(self):
        if self.ativo:
            return
        self.carregar()
        self._iniciado.clear()
        self._erro_arranque = None

        def executar_scheduler():
            self.scheduler.add_listener(
                lambda _evento: self._iniciado.set(), EVENT_SCHEDULER_STARTED)
            try:
                self.scheduler.start(paused=True)
            except Exception as erro:
                self._erro_arranque = erro
                logger.exception('Scheduler terminou com erro')
                self._iniciado.set()

        self._thread = threading.Thread(
            target=executar_scheduler, name='pipe-task-scheduler', daemon=True)
        self._thread.start()
        if not self._iniciado.wait(timeout=10):
            raise RuntimeError('Scheduler não iniciou no tempo esperado.')
        if not self.scheduler.running:
            self._thread.join()
            raise RuntimeError('Scheduler não iniciou.') from self._erro_arranque
        self.scheduler.resume()

    def encerrar(self):
        try:
            if self.scheduler.running:
                self.scheduler.shutdown(wait=True)
        finally:
            if (self._thread
                    and self._thread is not threading.current_thread()):
                self._thread.join()
