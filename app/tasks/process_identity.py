"""Utilitário de identidade de processos Linux para reservas de tarefas.

Fornece funções para obter a identidade do processo atual e classificar
uma identidade previamente guardada como ``mesmo_processo``,
``processo_terminado`` ou ``indeterminado``.

Não depende de Flask, nem de base de dados, nem de serviços externos.
Todas as leituras de ``/proc`` são tratadas conservadoramente: exceções não
são interpretadas como prova de término do processo.
"""

from __future__ import annotations

import errno
import os
import re
from dataclasses import dataclass
from typing import Optional

# Resultados de classificação
MESMO_PROCESSO = 'mesmo_processo'
PROCESSO_TERMINADO = 'processo_terminado'
INDETERMINADO = 'indeterminado'


@dataclass(frozen=True)
class IdentidadeProcesso:
    """Identidade de um processo Linux.

    ``pid`` é sempre preenchido. Os restantes campos são opcionais: a
    ausência de ``container_id`` ou ``pid_namespace`` não impede a
    obtenção da identidade essencial.
    """

    pid: int
    boot_id: Optional[str] = None
    starttime_ticks: Optional[int] = None
    starttime_hz: Optional[int] = None
    pid_namespace: Optional[str] = None
    container_id: Optional[str] = None


def _ler_primeira_linha(caminho: str) -> Optional[str]:
    """Lê a primeira linha de um ficheiro, devolvendo ``None`` em caso de erro."""
    try:
        with open(caminho, 'r') as ficheiro:
            linha = ficheiro.readline()
            return linha.strip() if linha else None
    except (OSError, IOError):
        return None


def _extrair_starttime_ticks(conteudo_stat: str) -> Optional[int]:
    """Extrai o campo ``starttime`` (22.º) de ``/proc/<pid>/stat``.

    O campo ``comm`` (2.º campo) está entre parênteses e pode conter espaços
    ou parênteses, pelo que não se pode usar ``split()`` simples desde o
    início da linha. Localiza-se o primeiro ``(`` e o último ``)`` para
    isolar o ``comm``, e divide-se o restante em campos.
    """
    try:
        idx_abre = conteudo_stat.index('(')
        idx_fecha = conteudo_stat.rindex(')')
        resto = conteudo_stat[idx_fecha + 1:].strip()
        campos = resto.split()
        # Após o comm, campos[0] é o estado (campo 3), campos[1] é ppid (4),
        # ..., campos[19] é starttime (campo 22 = 3 + 19).
        if len(campos) > 19:
            return int(campos[19])
        return None
    except (ValueError, IndexError):
        return None


def _obter_pid_namespace(pid: int) -> Optional[str]:
    """Obtém o identificador do namespace de PID do processo.

    Lê o link simbólico ``/proc/<pid>/ns/pid`` (formato ``pid:[inode]``)
    e devolve o inode entre colchetes.
    """
    try:
        destino = os.readlink(f'/proc/{pid}/ns/pid')
        correspondencia = re.search(r'\[(\d+)\]', destino)
        if correspondencia:
            return correspondencia.group(1)
        return destino
    except (OSError, IOError):
        return None


def _obter_container_id() -> Optional[str]:
    """Tenta obter o ID do contentor Docker a partir do próprio contentor.

    A informação é complementar: a sua ausência não impede a obtenção da
    identidade essencial.
    """
    for caminho in ('/proc/self/cgroup', '/proc/1/cgroup'):
        conteudo = _ler_primeira_linha(caminho)
        if conteudo is None:
            continue
        for parte in conteudo.split('/'):
            parte = parte.strip()
            if parte and len(parte) >= 12:
                if re.match(r'^[a-f0-9]{12,}$', parte):
                    return parte
                if parte.startswith('docker-') and len(parte) > 7:
                    return parte[7:]
    # Fallback: no Docker, HOSTNAME costuma ser o container ID truncado.
    hostname = os.environ.get('HOSTNAME')
    if hostname and len(hostname) >= 12:
        return hostname
    return None


def obter_identidade_processo() -> IdentidadeProcesso:
    """Obtém a identidade do processo atual.

    Recorre a ``/proc`` sempre que disponível. A ausência de
    ``container_id`` ou ``pid_namespace`` não impede a obtenção da
    identidade essencial (``pid``, ``boot_id``, ``starttime_ticks``,
    ``starttime_hz``).
    """
    pid = os.getpid()
    boot_id = _ler_primeira_linha('/proc/sys/kernel/random/boot_id')

    starttime_ticks: Optional[int] = None
    starttime_hz: Optional[int] = None
    pid_namespace: Optional[str] = None

    stat_path = f'/proc/{pid}/stat'
    conteudo_stat = _ler_primeira_linha(stat_path)
    if conteudo_stat is not None:
        starttime_ticks = _extrair_starttime_ticks(conteudo_stat)
        try:
            starttime_hz = os.sysconf('SC_CLK_TCK')
        except (ValueError, OSError):
            starttime_hz = None
        pid_namespace = _obter_pid_namespace(pid)

    container_id = _obter_container_id()

    return IdentidadeProcesso(
        pid=pid,
        boot_id=boot_id,
        starttime_ticks=starttime_ticks,
        starttime_hz=starttime_hz,
        pid_namespace=pid_namespace,
        container_id=container_id,
    )


def _ler_stat_do_pid(pid: int) -> Optional[str]:
    """Lê o conteúdo de ``/proc/<pid>/stat``.

    Devolve o conteúdo se bem-sucedido, ``None`` se o PID não existir ou
    o ficheiro não for acessível.
    """
    try:
        with open(f'/proc/{pid}/stat', 'r') as ficheiro:
            return ficheiro.readline()
    except (OSError, IOError):
        return None


def _verificar_namespace_compatível(
    identidade_guardada: IdentidadeProcesso,
    pid: Optional[int] = None,
) -> bool:
    """Verifica se o namespace de PID é compatível com a identidade guardada.

    Se a identidade guardada tem ``pid_namespace``, o namespace atual deve
    ser verificável e coincidir. Se ``pid_namespace_guardado`` é ``None``,
    não há contexto suficiente para provar compatibilidade, pelo que devolve
    ``False``.
    ``pid`` é opcional: se fornecido, consulta o namespace desse PID;
    caso contrário, consulta o namespace do processo atual.
    """
    pid_namespace_guardado = identidade_guardada.pid_namespace
    if pid_namespace_guardado is None:
        return False  # Sem namespace guardado: não há contexto comparável.
    alvo = pid if pid is not None else os.getpid()
    pid_namespace_atual = _obter_pid_namespace(alvo)
    if pid_namespace_atual is None:
        return False  # Não foi possível verificar.
    return pid_namespace_atual == pid_namespace_guardado


def _verificar_boot_id_compatível(identidade_guardada: IdentidadeProcesso) -> bool:
    """Verifica se o boot_id é compatível com a identidade guardada.

    Se a identidade guardada tem ``boot_id``, o boot_id atual deve ser
    verificável e coincidir. Se ``boot_id_guardado`` é ``None``, não há
    contexto suficiente para provar compatibilidade, pelo que devolve
    ``False``. Se a leitura falhar ou devolver None, devolve ``False``
    (nunca assume compatibilidade sem leitura).
    """
    boot_id_guardado = identidade_guardada.boot_id
    if boot_id_guardado is None:
        return False  # Sem boot_id guardado: não há contexto comparável.
    boot_id_atual = _ler_primeira_linha('/proc/sys/kernel/random/boot_id')
    if boot_id_atual is None:
        return False  # Leitura falhou: não assume compatibilidade.
    return boot_id_atual == boot_id_guardado


def _classificar_pid_inexistente(identidade_guardada: IdentidadeProcesso) -> str:
    """Classifica quando o PID não existe em /proc.

    Só classifica como ``processo_terminado`` quando consegue confirmar que
    o contexto de comparação é compatível (namespace e boot_id, quando
    guardados). Caso contrário, devolve ``indeterminado``.
    """
    if not _verificar_namespace_compatível(identidade_guardada):
        return INDETERMINADO
    if not _verificar_boot_id_compatível(identidade_guardada):
        return INDETERMINADO
    return PROCESSO_TERMINADO


def classificar_identidade(identidade_guardada: IdentidadeProcesso) -> str:
    """Classifica uma identidade previamente guardada face ao estado atual.

    Regras:
    - PID inexistente em ``/proc`` → ``processo_terminado`` apenas se o
      contexto (namespace e boot_id, quando guardados) for comparável.
    - PID existente e ``starttime`` diferente → ``processo_terminado`` apenas
      se o contexto de arranque for comprovadamente comparável.
    - PID e ``starttime`` coincidentes, contexto compatível →
      ``mesmo_processo``.
    - ``/proc`` inacessível, informação incompleta ou contexto impossível
      de comparar → ``indeterminado``.
    - Namespace ou ``container_id`` diferente, sem evidência adicional →
      ``indeterminado``.

    Nunca utiliza heartbeat nesta classificação.
    """
    pid = identidade_guardada.pid

    if pid is None:
        return INDETERMINADO

    # Verificar se o PID existe em /proc.
    try:
        os.stat(f'/proc/{pid}')
    except OSError as erro:
        if erro.errno == errno.ENOENT:
            # PID inexistente: confirmar comparabilidade do contexto antes
            # de classificar como terminado.
            return _classificar_pid_inexistente(identidade_guardada)
        # /proc inacessível ou sem permissão.
        return INDETERMINADO
    except Exception:
        # Exceção inesperada: comportamento conservador.
        return INDETERMINADO

    # O PID existe. Antes de comparar starttime, confirmar comparabilidade
    # do contexto de arranque e de namespace (H1).

    # 1. Namespace de PID (quando guardado).
    if not _verificar_namespace_compatível(identidade_guardada, pid):
        return INDETERMINADO

    # 2. boot_id (quando guardado). Leitura falhada ou None → indeterminado.
    if not _verificar_boot_id_compatível(identidade_guardada):
        return INDETERMINADO

    # 3. Só agora comparar starttime.
    conteudo_stat = _ler_stat_do_pid(pid)
    if conteudo_stat is None:
        return INDETERMINADO

    starttime_atual = _extrair_starttime_ticks(conteudo_stat)
    if starttime_atual is None:
        return INDETERMINADO

    starttime_guardado = identidade_guardada.starttime_ticks
    if starttime_guardado is None:
        return INDETERMINADO

    if starttime_atual != starttime_guardado:
        # Contexto compatível confirmado: starttime diferente significa
        # que o PID foi reutilizado por um processo diferente.
        return PROCESSO_TERMINADO

    # starttime coincide: o processo com esse PID é o mesmo que iniciou
    # naquele instante.

    # Verificar container_id (informação auxiliar, não prova de término).
    container_id_guardado = identidade_guardada.container_id
    if container_id_guardado is not None:
        container_id_atual = _obter_container_id()
        if container_id_atual is None or container_id_atual != container_id_guardado:
            return INDETERMINADO

    return MESMO_PROCESSO
