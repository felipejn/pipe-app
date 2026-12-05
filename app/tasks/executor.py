"""Executor das tarefas: tentativas, timeout sem sobreposição e histórico.

Regras centrais (Etapa 1 aprovada):
- A chave de idempotência é reservada (e commitada) ANTES do corpo correr.
- Um timeout NUNCA permite iniciar retry enquanto a thread da tentativa
  anterior ainda estiver activa — nesse caso a execução fica `bloqueada`.
- Falhas de uma tarefa nunca bloqueiam as restantes (lock por tarefa).
- Recuperação de pedidos manuais abandonados (lease expirada) e de
  execuções órfãs no arranque.

Etapa 3 (autorização individual):
- Após a barreira global PIPE_TASKS_ARMADO e o lock por tarefa, as tarefas
  cuja categoria não é 'sistema' consultam a autorização individual em
  tasks.db (TaskQueue.autorizacao). Só 'autorizada' permite avançar.
- Qualquer erro de consulta a tasks.db resulta em rejeição (fail-safe).
"""
import logging
import threading
import time
import traceback
from dataclasses import dataclass
from typing import Optional

from flask import current_app, has_app_context

from app.tasks import models, registry
from app.tasks.registry import TaskSpec
from app.tasks.reservation import (
    adquirir_reserva,
    finalizar_execucao_e_libertar_reserva,
    libertar_reserva,
)
from sqlalchemy import update

logger = logging.getLogger(__name__)

# Motivo explícito de rejeição por falta de autorização individual.
# Usado no campo `erro` de ResultadoExecucao para que executar_pedido()
# possa detetar esta rejeição específica sem recorrer a condições genéricas.
_MOTIVO_NAO_AUTORIZADA = 'nao_autorizada'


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

    def _esta_autorizada(self, task_id: str) -> bool:
        """Consulta a autorização individual em tasks.db.

        Devolve True apenas se a tarefa estiver 'autorizada'. Registo
        inexistente ou qualquer erro de ligação/leitura/sessão resulta em
        False (fail-safe), com registo nos logs sem expor detalhes sensíveis.
        Não faz commit (apenas leitura).
        """
        try:
            with self._sessao() as sessao:
                linha = sessao.get(models.TaskQueue, task_id)
                return linha is not None and linha.autorizacao == 'autorizada'
        except Exception as erro:  # noqa: BLE001 — falha de consulta é rejeição segura
            logger.exception('Falha ao consultar autorização de %s', task_id)
            return False

    @staticmethod
    def _motivo_nao_autorizada(erro: Optional[str]) -> bool:
        """Deteta explicitamente uma rejeição por falta de autorização."""
        return erro is not None and erro.startswith(
            _MOTIVO_NAO_AUTORIZADA + ':')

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
            # Verificação de autorização individual (categorias não-sistema).
            # Consulta tasks.db com dados atuais (sem cache). Só 'autorizada'
            # permite avançar; qualquer erro de consulta resulta em rejeição.
            if spec.categoria != 'sistema' and not self._esta_autorizada(
                    task_id):
                return ResultadoExecucao(
                    estado='ignorada',
                    erro=f'{_MOTIVO_NAO_AUTORIZADA}: tarefa {task_id!r} '
                         'não tem autorização individual para executar.')

            # Aquisição atómica da reserva (depois da barreira global, do lock
            # local e da autorização; antes da idempotência/TaskRun/corpo).
            # A categoria é obtida internamente por adquirir_reserva() via
            # registry; tarefas 'sistema' dispensam autorização individual.
            reserva = adquirir_reserva(
                self.uri, task_id=task_id, responsavel=self.worker_id,
                origem=origem, motivo='execucao')
            if not reserva.adquirido:
                if reserva.motivo == 'tarefa não autorizada':
                    return ResultadoExecucao(
                        estado='ignorada',
                        erro=f'{_MOTIVO_NAO_AUTORIZADA}: tarefa {task_id!r} '
                             'sem autorização na fila para executar.')
                # 'reserva já existente' / 'tarefa em <estado>' /
                # 'bloqueado por concorrencia': não cria TaskRun, não corre
                # o corpo e não consome idempotência.
                return ResultadoExecucao(
                    estado='bloqueada',
                    erro=f'reserva indisponível para {task_id!r}: '
                         f'{reserva.motivo}')

            return self._executar_com_lock(
                spec, chave=chave, origem=origem, pedido_id=pedido_id,
                timeout=timeout, max_tentativas=max_tentativas,
                reserva_versao=reserva.reserva_versao,
                responsavel=self.worker_id)
        finally:
            lock.release()

    def _executar_com_lock(self, spec: TaskSpec, *, chave: str,
                           origem: str, pedido_id: int, timeout: float,
                           max_tentativas: int, reserva_versao: int,
                           responsavel: str) -> ResultadoExecucao:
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
                # Chave já reservada: o corpo nunca vai correr. Compensar a
                # reserva de tarefa (comprovado que o corpo não começou).
                self._compensar(spec.id, reserva_versao, responsavel)
                return ResultadoExecucao(
                    estado='ignorada',
                    erro=f'chave {chave!r} já reservada para {spec.id!r}; '
                         'execução ignorada.')
            execucao_id = run.id
        else:
            try:
                with self._sessao() as sessao:
                    run = models.criar_execucao(
                        sessao, task_id=spec.id, origem=origem,
                        estado='em_execucao', pedido_id=pedido_id,
                        agora=models.agora())
                    sessao.commit()
                    execucao_id = run.id
            except Exception:
                # Criação da TaskRun falhou: o corpo nunca começou.
                # Compensar a reserva e propagar.
                self._compensar(spec.id, reserva_versao, responsavel)
                raise

        tentativas = 0
        ultimo_erro: Optional[str] = None
        ultima_mensagem: Optional[str] = None
        thread = None
        resultado = {}

        while tentativas < max_tentativas:
            tentativas += 1
            estado_tentativa, mensagem, erro, thread, resultado = \
                self._correr_tentativa(spec, timeout)

            if estado_tentativa == 'sucesso':
                return self._finalizar_e_libertar(
                    spec.id, execucao_id, tentativas, estado='sucesso',
                    mensagem=mensagem, reserva_versao=reserva_versao,
                    responsavel=responsavel)

            ultimo_erro = erro
            ultima_mensagem = mensagem

            if estado_tentativa == 'timeout':
                # REGRA: nunca retry com a tentativa anterior activa.
                if thread is not None and thread.is_alive():
                    # Damos-lhe a janela de graça; se morrer, retry permitido.
                    thread.join(self.janela_espera)
                    if thread.is_alive():
                        # Thread ainda viva: NÃO finalizar a TaskRun (fica
                        # em_execucao, sem fim/duracao_ms) e NÃO libertar a
                        # reserva. A monitora (Bloco 2) tratará do desfecho.
                        return self._criar_monitora_e_bloquear(
                            spec.id, execucao_id, tentativas,
                            reserva_versao, responsavel, thread, resultado,
                            motivo=(
                                f'tentativa {tentativas} excedeu o timeout '
                                f'({timeout}s) e a thread ainda está '
                                'activa; retry NÃO iniciado.'))
                    # Thread terminou dentro da janela → retry permitido.

            # Última tentativa → falha
            if tentativas >= max_tentativas:
                break

        estado_final = 'falha'
        erro_final = ultimo_erro or ultima_mensagem or 'falha desconhecida'
        # Se a thread continua viva (timeout na última tentativa), NÃO
        # finalizar nem libertar: TaskRun fica em_execucao.
        if thread is not None and thread.is_alive():
            return self._criar_monitora_e_bloquear(
                spec.id, execucao_id, tentativas,
                reserva_versao, responsavel, thread, resultado,
                motivo=erro_final)
        return self._finalizar_e_libertar(
            spec.id, execucao_id, tentativas, estado=estado_final,
            erro=erro_final, reserva_versao=reserva_versao,
            responsavel=responsavel)

    # ── Monitorização de threads após timeout (Bloco 2) ───────────────────

    def _criar_monitora_e_bloquear(self, task_id: str, execucao_id: int,
                                   tentativas: int, reserva_versao: int,
                                   responsavel: str, thread,
                                   resultado: dict, motivo: str) -> ResultadoExecucao:
        """Cria uma thread monitora para acompanhar a thread original após
        timeout com thread activa.

        Devolve imediatamente ResultadoExecucao(estado='bloqueada').
        Não chama _finalizar() nem libertar_reserva(). A monitora tratará
        do desfecho quando a thread original terminar.
        """
        monitora = threading.Thread(
            target=self._monitorar_thread,
            args=(thread, resultado, task_id, execucao_id,
                  tentativas, reserva_versao, responsavel,
                  self.uri, time.monotonic()),
            daemon=True,
            name=f'monitor-{task_id}',
        )
        try:
            monitora.start()
        except Exception as erro:  # noqa: BLE001 — falha ao criar/iniciar monitora
            logger.exception(
                'Falha ao criar/iniciar monitora da tarefa %s '
                '(execucao=%s, versao=%s, responsavel=%s)',
                task_id, execucao_id, reserva_versao, responsavel)
            # Não libertar nem finalizar: a thread original pode estar activa.
            return ResultadoExecucao(
                estado='bloqueada', execucao_id=execucao_id,
                tentativas=tentativas, erro=motivo)

        return ResultadoExecucao(
            estado='bloqueada', execucao_id=execucao_id,
            tentativas=tentativas, erro=motivo)

    def _monitorar_thread(self, thread_original, resultado: dict,
                          task_id: str, execucao_id: int,
                          tentativas: int, reserva_versao: int,
                          responsavel: str, uri: str, inicio: float) -> None:
        """Acompanha a thread original até terminar e atualiza a TaskRun.

        Não inicia retries nem executa novamente o corpo. A libertação da
        reserva só ocorre depois de confirmado o término da thread original.
        """
        try:
            thread_original.join()  # espera sem timeout: só termina quando a thread original termina
        except Exception as erro_join:  # noqa: BLE001
            # Não foi possível confirmar o término da thread: não libertar,
            # não finalizar. Registar com contexto para diagnóstico.
            logger.exception(
                'Falha ao aguardar o término da thread da tarefa %s '
                '(execucao=%s, reserva_versao=%s, responsavel=%s)',
                task_id, execucao_id, reserva_versao, responsavel)
            return

        # A thread original terminou. Ler o resultado final (join estabelece
        # happens-before; leitura segura do resultado partilhado).
        estado_r = resultado.get('estado')
        duracao_ms = max(0, int((time.monotonic() - inicio) * 1000))

        if estado_r == 'sucesso':
            estado_final, mensagem, erro = 'sucesso', resultado.get('mensagem'), None
        elif estado_r == 'erro':
            estado_final, mensagem, erro = 'falha', None, (
                resultado.get('erro') or 'erro desconhecido')
        else:
            # Resultado ausente ou inválido: falha explícita, sem inventar sucesso.
            estado_final, mensagem, erro = 'falha', None, (
                'resultado da execução não disponível')

        # 1. Atualizar a TaskRun condicionalmente e libertar a reserva numa
        # única transação (BEGIN IMMEDIATE + um único commit). Não iniciar
        # nova execução nem repetir efeitos externos.
        try:
            resultado = finalizar_execucao_e_libertar_reserva(
                uri, task_id=task_id, execucao_id=execucao_id,
                tentativas=tentativas, estado=estado_final,
                reserva_versao=reserva_versao, responsavel=responsavel,
                mensagem=mensagem, erro=erro, motivo='fim de execução')
            if not resultado.sucesso:
                logger.error(
                    'Finalização e libertação da tarefa %s não concluídas '
                    '(execucao=%s, motivo=%s)',
                    task_id, execucao_id, resultado.motivo)
        except Exception:  # noqa: BLE001 — não simular sucesso
            logger.exception(
                'Falha na transação de finalização e libertação da tarefa %s '
                '(execucao=%s, reserva_versao=%s)',
                task_id, execucao_id, reserva_versao)

    def _finalizar_condicional(self, execucao_id: int, tentativas: int,
                               estado: str, *, mensagem: str = None,
                               erro: str = None, duracao_ms: int = None) -> None:
        """Atualiza a TaskRun apenas se ainda estiver em_execucao.

        Usa UPDATE condicional na base de dados (WHERE id = id AND estado =
        'em_execucao') para evitar sobrescrever um estado terminal definido por
        outro processo. Se nenhuma linha for atualizada, não sobrescreve o
        estado existente.
        """
        with self._sessao() as sessao:
            stmt = (
                update(models.TaskRun)
                .where(models.TaskRun.id == execucao_id,
                       models.TaskRun.estado == 'em_execucao')
                .values(estado=estado, tentativas=tentativas,
                        fim=models.agora(),
                        duracao_ms=duracao_ms,
                        mensagem=mensagem, erro=erro)
                .execution_options(synchronize_session=False)
            )
            sessao.execute(stmt)
            sessao.commit()

    def _correr_tentativa(self, spec: TaskSpec,
                          timeout: float) -> tuple:
        """Corre o corpo numa thread própria; devolve
        (estado, msg, erro, thread, resultado_compartilhado).

        O ``resultado_compartilhado`` é um dict mutável preenchido pelo
        corpo da tarefa; é partilhado com a thread monitora (Bloco 2) para
        que esta possa consultar o resultado final depois de a thread
        terminar.
        """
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
        try:
            thread.start()
        except Exception as erro:  # noqa: BLE001 — corpo nunca começou
            # Falha comprovada antes de o corpo começar: devolver erro com
            # thread=None (o chamador compensa a reserva).
            duracao_ms = int((time.monotonic() - inicio) * 1000)
            return ('erro', None,
                    f'falha ao iniciar a thread: {type(erro).__name__}: '
                    f'{erro}\n[duração {duracao_ms}ms]', None, resultado)
        thread.join(timeout)

        if thread.is_alive():
            # Timeout — a thread continua activa (nunca a matamos: pode estar
            # a escrever na BD; o chamador decide sobre retry).
            duracao_ms = int((time.monotonic() - inicio) * 1000)
            return ('timeout',
                    f'tentativa excedeu {timeout}s',
                    f'timeout de {timeout}s atingido '
                    f'(duração parcial {duracao_ms}ms)', thread, resultado)

        duracao_ms = int((time.monotonic() - inicio) * 1000)
        if resultado.get('estado') == 'sucesso':
            return ('sucesso', resultado.get('mensagem'), None, None,
                    resultado)
        return ('erro', None,
                (resultado.get('erro') or 'erro desconhecido')
                + f'\n[duração {duracao_ms}ms]', None, resultado)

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

    # ── Reserva: compensação e libertação ─────────────────────────────────

    def _compensar(self, task_id: str, reserva_versao: int,
                   responsavel: str) -> None:
        """Liberta a reserva quando o corpo comprovadamente nunca começou.

        Falha de libertação é registada mas não propaga (a reserva fica para
        reconciliação).
        """
        try:
            resultado = libertar_reserva(
                self.uri, task_id=task_id, reserva_versao=reserva_versao,
                responsavel=responsavel, motivo='compensacao')
            if not resultado.liberado:
                logger.error(
                    'Compensação de reserva de %s não libertou (motivo=%s)',
                    task_id, resultado.motivo)
        except Exception:  # noqa: BLE001 — não mascarar o fluxo principal
            logger.exception(
                'Falha ao compensar reserva de %s (versao=%s)',
                task_id, reserva_versao)

    def _finalizar_e_libertar(self, task_id: str, execucao_id: int,
                              tentativas: int, *, estado: str,
                              mensagem: str = None, erro: str = None,
                              reserva_versao: int = None,
                              responsavel: str = None) -> ResultadoExecucao:
        """Finaliza a TaskRun e liberta a reserva numa única transação.

        A finalização da TaskRun, a libertação da reserva e a respetiva
        auditoria ocorrem na mesma transação SQLite (BEGIN IMMEDIATE + um
        único commit). Se a finalização da TaskRun não for confirmada, a
        reserva não é libertada.

        Se a transação falhar, o resultado NÃO é apresentado como sucesso.
        """
        try:
            resultado = finalizar_execucao_e_libertar_reserva(
                self.uri, task_id=task_id, execucao_id=execucao_id,
                tentativas=tentativas, estado=estado,
                reserva_versao=reserva_versao, responsavel=responsavel,
                mensagem=mensagem, erro=erro, motivo='fim de execução')
        except Exception as erro_transacao:  # noqa: BLE001
            logger.exception(
                'Falha na transação de finalização e libertação da tarefa %s '
                '(execucao=%s, reserva_versao=%s)',
                task_id, execucao_id, reserva_versao)
            return ResultadoExecucao(
                estado='falha', execucao_id=execucao_id,
                tentativas=tentativas,
                erro=(erro or 'desfecho incerto')
                + f' | transação: {erro_transacao}')

        if not resultado.sucesso:
            # A transação foi revertida: a TaskRun não foi finalizada nem a
            # reserva libertada. Devolver falha sem mascarar como sucesso.
            return ResultadoExecucao(
                estado='falha', execucao_id=execucao_id,
                tentativas=tentativas,
                erro=(erro or 'desfecho incerto')
                + f' | {resultado.motivo}')

        return ResultadoExecucao(
            estado=estado, execucao_id=execucao_id, tentativas=tentativas,
            mensagem=mensagem, erro=erro)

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
                elif self._motivo_nao_autorizada(resultado.erro):
                    # Rejeição explícita por falta de autorização individual:
                    # estado terminal, não volta para polling. Não criar
                    # novos estados; reaproveita 'falhou' existente.
                    pedido.estado = 'falhou'
                    pedido.execucao_id = None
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
