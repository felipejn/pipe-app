"""Executor das tarefas: tentativas, timeout sem sobreposição e histórico.

Regras centrais (Etapa 1 aprovada):
- A chave de idempotência é reservada (e commitada) ANTES do corpo correr.
- Um timeout NUNCA permite iniciar retry enquanto a thread da tentativa
  anterior ainda estiver activa — nesse caso a execução fica `bloqueada`.
- Falhas de uma tarefa nunca bloqueiam as restantes (lock por tarefa).
- Recuperação de pedidos manuais abandonados (lease expirada) e de
  execuções órfãs no arranque.
"""
import threading
import time
import traceback
from dataclasses import dataclass
from typing import Optional

from flask import current_app, has_app_context

from app.tasks import models, registry
from app.tasks.registry import TaskSpec


@dataclass
class ResultadoExecucao:
    """Resultado de uma chamada ao executor."""

    estado: str                       # sucesso | falha | bloqueada | ignorada
    execucao_id: Optional[int] = None
    tentativas: int = 0
    mensagem: Optional[str] = None
    erro: Optional[str] = None


class Executor:
    """Executa tarefas registadas, com isolamento por tarefa.

    Uma instância por processo (worker); `worker_id` identifica o heartbeat.
    """

    def __init__(self, uri: str = None, worker_id: str = None,
                 janela_espera: float = 5.0):
        self.uri = uri
        self.worker_id = worker_id or f'worker-{id(self):x}'
        # Janela de graça: tempo máximo a esperar a thread terminar antes de
        # decidir entre `bloqueada` (thread activa) e retry permitido.
        self.janela_espera = janela_espera
        self._locks: dict = {}
        self._locks_guarda = threading.Lock()

    # ── Utilitários ────────────────────────────────────────────────────────

    def _sessao(self):
        return models.obter_sessao(self.uri)

    @staticmethod
    def _armado() -> bool:
        """Só o valor literal ``1`` autoriza a execução de código de negócio."""
        if has_app_context():
            valor = current_app.config.get('PIPE_TASKS_ARMADO', '0')
        else:
            import os
            valor = os.environ.get('PIPE_TASKS_ARMADO', '0')
        return str(valor).strip() == '1'

    def _lock_da_tarefa(self, task_id: str) -> threading.Lock:
        with self._locks_guarda:
            lock = self._locks.get(task_id)
            if lock is None:
                lock = threading.Lock()
                self._locks[task_id] = lock
            return lock

    def reconciliar_orfaos(self) -> int:
        """No arranque: execuções `em_execucao` órfãs → `interrompida`."""
        with self._sessao() as sessao:
            total = models.reconciliar_execucoes(sessao, agora=models.agora())
            sessao.commit()
            return total

    def recuperar_pedidos(self, tentativas_max: int = 3) -> dict:
        """Recupera pedidos manuais com lease expirada (abandonados)."""
        with self._sessao() as sessao:
            resultado = models.recuperar_pedidos(
                sessao, agora=models.agora(),
                tentativas_max=tentativas_max)
            sessao.commit()
            return resultado

    # ── Execução ──────────────────────────────────────────────────────────

    def executar(self, task_id: str, *, chave: str = None,
                 origem: str = 'auto', pedido_id: int = None,
                 timeout_s: float = None,
                 tentativas_max: int = None) -> ResultadoExecucao:
        """Executa uma tarefa registada com as regras de retry/timeout.

        `chave` é a chave de idempotência; reservada (commit) ANTES do corpo.
        `pedido_id` liga a execução ao pedido manual que a originou.
        """
        spec = registry.obter_task(task_id)   # levanta ErroRegisto se desconhecida
        if not self._armado() and spec.categoria != 'sistema':
            return ResultadoExecucao(
                estado='ignorada',
                erro='execução bloqueada: PIPE_TASKS_ARMADO não está activo.')
        timeout = float(timeout_s or spec.timeout_s)
        max_tentativas = int(tentativas_max or spec.tentativas_max)

        # Só uma execução activa por tarefa nesta instância — mas se já houver
        # uma activa NÃO bloqueamos o chamador para sempre: devolvemos
        # `bloqueada` de imediato.
        lock = self._lock_da_tarefa(task_id)
        if not lock.acquire(blocking=False):
            return ResultadoExecucao(
                estado='bloqueada',
                erro=f'execução da tarefa {task_id!r} já está activa '
                     'nesta instância; retry adiado.')

        try:
            return self._executar_com_lock(
                spec, chave=chave, origem=origem, pedido_id=pedido_id,
                timeout=timeout, max_tentativas=max_tentativas)
        finally:
            lock.release()

    def _executar_com_lock(self, spec: TaskSpec, *, chave: str,
                           origem: str, pedido_id: int, timeout: float,
                           max_tentativas: int) -> ResultadoExecucao:
        # Reserva da chave de idempotência ANTES de qualquer execução.
        # (No caso do Euromilhões: a chave do sorteio é reservada antes de
        # qualquer notificação ser sequer possível.)
        if chave is not None:
            with self._sessao() as sessao:
                run = models.reservar_execucao(
                    sessao, task_id=spec.id, chave=chave, origem=origem,
                    pedido_id=pedido_id, agora=models.agora())
                sessao.commit()
            if run is None:
                return ResultadoExecucao(
                    estado='ignorada',
                    erro=f'chave {chave!r} já reservada para {spec.id!r}; '
                         'execução ignorada.')
            execucao_id = run.id
        else:
            with self._sessao() as sessao:
                run = models.criar_execucao(
                    sessao, task_id=spec.id, origem=origem,
                    estado='em_execucao', pedido_id=pedido_id,
                    agora=models.agora())
                sessao.commit()
                execucao_id = run.id

        tentativas = 0
        ultimo_erro: Optional[str] = None
        ultima_mensagem: Optional[str] = None

        while tentativas < max_tentativas:
            tentativas += 1
            estado_tentativa, mensagem, erro, thread = \
                self._correr_tentativa(spec, timeout)

            if estado_tentativa == 'sucesso':
                self._finalizar(execucao_id, tentativas, estado='sucesso',
                                mensagem=mensagem)
                return ResultadoExecucao(
                    estado='sucesso', execucao_id=execucao_id,
                    tentativas=tentativas, mensagem=mensagem)

            ultimo_erro = erro
            ultima_mensagem = mensagem

            if estado_tentativa == 'timeout':
                # REGRA: nunca retry com a tentativa anterior activa.
                if thread is not None and thread.is_alive():
                    # Damos-lhe a janela de graça; se morrer, retry permitido.
                    thread.join(self.janela_espera)
                    if thread.is_alive():
                        motivo = (f'tentativa {tentativas} excedeu o timeout '
                                  f'({timeout}s) e a thread ainda está '
                                  'activa; retry NÃO iniciado.')
                        if tentativas >= max_tentativas:
                            # Sem tentativas restantes: é uma falha simples
                            # (nada haveria a bloquear).
                            ultimo_erro = motivo
                            break
                        self._finalizar(execucao_id, tentativas,
                                        estado='bloqueada', erro=motivo)
                        return ResultadoExecucao(
                            estado='bloqueada', execucao_id=execucao_id,
                            tentativas=tentativas, erro=motivo)
                # Thread terminou dentro da janela → retry permitido.

            # Última tentativa → falha
            if tentativas >= max_tentativas:
                break

        estado_final = 'falha'
        erro_final = ultimo_erro or ultima_mensagem or 'falha desconhecida'
        self._finalizar(execucao_id, tentativas, estado=estado_final,
                        erro=erro_final)
        return ResultadoExecucao(estado=estado_final,
                                 execucao_id=execucao_id,
                                 tentativas=tentativas, erro=erro_final)

    def _correr_tentativa(self, spec: TaskSpec,
                          timeout: float) -> tuple:
        """Corre o corpo numa thread própria; devolve (estado, msg, erro, thr)."""
        resultado = {}
        app = current_app._get_current_object() if has_app_context() else None

        def corpo():
            try:
                if app is None:
                    valor = spec.funcao()
                else:
                    with app.app_context():
                        valor = spec.funcao()
                resultado['estado'] = 'sucesso'
                resultado['mensagem'] = (None if valor is None
                                         else str(valor)[:2000])
            except Exception as erro:  # noqa: BLE001 — capturado e registado
                resultado['estado'] = 'erro'
                resultado['erro'] = (
                    f'{type(erro).__name__}: {erro}\n'
                    + traceback.format_exc(limit=8))

        inicio = time.monotonic()
        thread = threading.Thread(target=corpo, daemon=True,
                                  name=f'task-{spec.id}')
        thread.start()
        thread.join(timeout)

        if thread.is_alive():
            # Timeout — a thread continua activa (nunca a matamos: pode estar
            # a escrever na BD; o chamador decide sobre retry).
            duracao_ms = int((time.monotonic() - inicio) * 1000)
            return ('timeout',
                    f'tentativa excedeu {timeout}s',
                    f'timeout de {timeout}s atingido '
                    f'(duração parcial {duracao_ms}ms)', thread)

        duracao_ms = int((time.monotonic() - inicio) * 1000)
        if resultado.get('estado') == 'sucesso':
            return ('sucesso', resultado.get('mensagem'), None, None)
        return ('erro', None,
                (resultado.get('erro') or 'erro desconhecido')
                + f'\n[duração {duracao_ms}ms]', None)

    def _finalizar(self, execucao_id: int, tentativas: int, *, estado: str,
                   mensagem: str = None, erro: str = None) -> None:
        with self._sessao() as sessao:
            run = sessao.get(models.TaskRun, execucao_id)
            if run is None:
                return
            run.estado = estado
            run.tentativas = tentativas
            run.fim = models.agora()
            if run.inicio:
                run.duracao_ms = max(
                    0, int((run.fim - run.inicio).total_seconds() * 1000))
            run.mensagem = mensagem
            run.erro = erro
            sessao.commit()

    # ── Pedidos manuais ───────────────────────────────────────────────────

    def executar_pedido(self, pedido_id: int) -> Optional[ResultadoExecucao]:
        """Reclama atomicamente um pedido e executa-o.

        Devolve `None` quando o pedido não está disponível (já reclamado,
        inexistente ou terminado).
        """
        # A protecção ocorre antes do claim: desarmado, o pedido continua
        # pendente e pode ser diagnosticado ou processado numa fase futura.
        if not self._armado():
            return None
        with self._sessao() as sessao:
            pedido = models.reclamar_pedido(
                sessao, pedido_id=pedido_id, worker_id=self.worker_id,
                lease_s=self._lease_s(), agora=models.agora())
            sessao.commit()
            if pedido is None:
                return None
            task_id = pedido.task_id
            tentativas_pedido = pedido.tentativas

        # Chave por tentativa: reexecução após recuperação não colide.
        chave = f'pedido:{pedido_id}:{tentativas_pedido}'

        try:
            resultado = self.executar(task_id, chave=chave, origem='manual',
                                      pedido_id=pedido_id)
        except registry.ErroRegisto as erro:
            resultado = ResultadoExecucao(estado='falha', erro=str(erro))

        with self._sessao() as sessao:
            pedido = sessao.get(models.TaskPedido, pedido_id)
            if pedido is not None:
                if (resultado.estado == 'bloqueada'
                        and resultado.execucao_id is None):
                    # A tarefa já estava bloqueada nesta instância; nenhuma
                    # tentativa de negócio começou. Repor o pedido na fila sem
                    # consumir o orçamento de recuperação.
                    pedido.estado = 'pendente'
                    pedido.tentativas = max(0, pedido.tentativas - 1)
                    pedido.worker_id = None
                    pedido.reclamado_em = None
                    pedido.lease_expira_em = None
                    pedido.erro = resultado.erro
                else:
                    pedido.estado = (
                        'processado' if resultado.estado == 'sucesso'
                        else 'falhou')
                    pedido.execucao_id = resultado.execucao_id
                    pedido.lease_expira_em = None
                    pedido.erro = resultado.erro
            sessao.commit()
        return resultado

    def _lease_s(self) -> int:
        """Lease generosa: cobre todas as tentativas + janela de recuperação."""
        return 3600
