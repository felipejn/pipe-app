"""Scheduler autónomo para as tarefas registadas do PIPE."""
import json
import logging
import threading
from datetime import datetime

from apscheduler.events import EVENT_SCHEDULER_STARTED
from apscheduler.schedulers.blocking import BlockingScheduler

from app.tasks import models, registry
from app.tasks.schedules import (
    FUSO_PADRAO,
    Agendamento,
    agendamento_de_dict,
    para_trigger,
    validar_agendamento,
)

logger = logging.getLogger(__name__)

# Prefixo dos identificadores de job no APScheduler (`task:<task_id>`).
_PREFIXO_JOB = 'task:'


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

    # ── Registo de jobs ────────────────────────────────────────────────────

    def _carregar_configs(self) -> dict:
        """Lê os overrides persistidos de `task_config` (dict por task_id)."""
        with models.obter_sessao(self.app.config.get(
                'TASKS_DATABASE_URI')) as sessao:
            return {
                config.task_id: config
                for config in sessao.query(models.TaskConfig).all()
            }

    @staticmethod
    def _converter_agendamento(agendamento):
        """Normaliza um agendamento (dict ou `Agendamento`) e valida-o."""
        if agendamento is None:
            return None
        if isinstance(agendamento, Agendamento):
            validar_agendamento(agendamento)
            return agendamento
        return agendamento_de_dict(agendamento)

    def _remover_job(self, task_id: str) -> None:
        """Remove o job de uma tarefa, se existir."""
        job_id = '{}{}'.format(_PREFIXO_JOB, task_id)
        if self.scheduler.get_job(job_id) is not None:
            self.scheduler.remove_job(job_id)

    def _registar_job(self, spec, config) -> None:
        """Regista (ou remove) o job de uma tarefa de forma idempotente.

        A configuração efetiva é a de `task_config` quando existir override
        válido, caso contrário a do `TaskSpec`. Um override persistido
        inválido é registado e ignorado, repondo o agendamento original.
        """
        activa = spec.activa if config is None else config.activa
        if not activa:
            self._remover_job(spec.id)
            return

        agendamento = spec.agendamento
        if config is not None and config.agendamento:
            try:
                agendamento = agendamento_de_dict(
                    json.loads(config.agendamento))
            except (TypeError, ValueError):
                logger.exception(
                    'Agendamento persistido inválido para %s; override '
                    'ignorado, a usar o agendamento original (se existir)',
                    spec.id)
                agendamento = spec.agendamento

        if agendamento is None:
            self._remover_job(spec.id)
            return

        # `para_trigger()` valida o agendamento antes de qualquer alteração.
        trigger = para_trigger(agendamento, fuso=FUSO_PADRAO)
        self.scheduler.add_job(
            self._executar,
            trigger=trigger,
            id='{}{}'.format(_PREFIXO_JOB, spec.id),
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

    def carregar(self):
        """Regista os agendamentos do registry e os overrides persistidos."""
        if self._carregado:
            return
        with self.app.app_context():
            configs = self._carregar_configs()
            for spec in registry.listar_tasks():
                self._registar_job(spec, configs.get(spec.id))
        self._carregado = True

    # ── Reconfiguração dinâmica ────────────────────────────────────────────

    def reconfigurar(self, task_id, agendamento=None, activa=True,
                     timeout_s=None, tentativas_max=None):
        """Reconfigura em runtime o job de uma tarefa.

        - `activa=False`: remove o job, se existir.
        - `activa=True` e `agendamento` personalizado: substitui o job.
        - `activa=True` e `agendamento=None`: repõe o `TaskSpec.agendamento`
          do registry.

        O trigger é construído e validado antes de tocar no job existente,
        pelo que uma configuração inválida deixa o job anterior intacto.
        Não persiste em `task_config` — a persistência é responsabilidade do
        serviço `app.tasks.agendamento`.
        """
        spec = registry.obter_task(task_id)

        # Construir o trigger primeiro: qualquer erro aqui não altera o job.
        trigger = None
        if activa:
            agg = self._converter_agendamento(agendamento)
            if agg is None:
                agg = spec.agendamento
            if agg is not None:
                trigger = para_trigger(agg, fuso=FUSO_PADRAO)

        if not activa or trigger is None:
            self._remover_job(task_id)
            return

        self.scheduler.add_job(
            self._executar,
            trigger=trigger,
            id='{}{}'.format(_PREFIXO_JOB, task_id),
            name=spec.nome,
            kwargs={
                'task_id': task_id,
                'timeout_s': timeout_s,
                'tentativas_max': tentativas_max,
            },
            coalesce=True,
            max_instances=1,
            misfire_grace_time=60,
            replace_existing=True,
        )

    def obter_proxima_execucao(self, task_id):
        """Devolve o `next_run_time` do job ou `None` se não existir."""
        job = self.scheduler.get_job('{}{}'.format(_PREFIXO_JOB, task_id))
        if job is None:
            return None
        return job.next_run_time

    def recarregar_tudo(self):
        """Reaplica as configurações persistidas de todas as tarefas.

        Remove os jobs de tarefas que já não estejam registadas e volta a
        registar as restantes de forma idempotente (sem duplicar jobs).
        """
        with self.app.app_context():
            configs = self._carregar_configs()
            specs = registry.listar_tasks()
            ids_registry = {spec.id for spec in specs}

            for job in self.scheduler.get_jobs():
                if not job.id.startswith(_PREFIXO_JOB):
                    continue
                task_id = job.id[len(_PREFIXO_JOB):]
                if task_id not in ids_registry:
                    self.scheduler.remove_job(job.id)

            for spec in specs:
                self._registar_job(spec, configs.get(spec.id))

    # ── Ciclo de vida ──────────────────────────────────────────────────────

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