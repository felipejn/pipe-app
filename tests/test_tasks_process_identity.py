"""Testes isolados do utilitário de identidade de processo (Etapa 4.1.1).

Não acede à base de dados, não integra com o executor e não depende de
Flask. Utiliza mocks para simular ficheiros de /proc sempre que possível.
"""
import errno
import os
from typing import Optional
from unittest.mock import mock_open, patch

import pytest

from app.tasks.process_identity import (
    IdentidadeProcesso,
    INDETERMINADO,
    MESMO_PROCESSO,
    PROCESSO_TERMINADO,
    _extrair_starttime_ticks,
    classificar_identidade,
    obter_identidade_processo,
)


# ═════════════════════════════════════════════════════════════════════════════
# A. Obtenção da identidade do processo atual (sistema real)
# ═════════════════════════════════════════════════════════════════════════════

def test_obter_identidade_processo_retorna_identidade():
    """Obtenção da identidade do processo atual."""
    identidade = obter_identidade_processo()
    assert isinstance(identidade, IdentidadeProcesso)
    assert identidade.pid == os.getpid()


def test_pid_positivo():
    """O PID obtido deve ser um inteiro positivo."""
    identidade = obter_identidade_processo()
    assert isinstance(identidade.pid, int)
    assert identidade.pid > 0


def test_boot_id_valido():
    """O boot_id deve ser uma string não vazia (ou None se indisponível)."""
    identidade = obter_identidade_processo()
    if identidade.boot_id is not None:
        assert isinstance(identidade.boot_id, str)
        assert len(identidade.boot_id) > 0


def test_starttime_ticks_positivo():
    """O starttime_ticks deve ser um inteiro positivo (ou None)."""
    identidade = obter_identidade_processo()
    if identidade.starttime_ticks is not None:
        assert isinstance(identidade.starttime_ticks, int)
        assert identidade.starttime_ticks > 0


def test_starttime_hz_positivo():
    """O starttime_hz deve ser um inteiro positivo (ou None)."""
    identidade = obter_identidade_processo()
    if identidade.starttime_hz is not None:
        assert isinstance(identidade.starttime_hz, int)
        assert identidade.starttime_hz > 0


def test_identificacao_do_namespace():
    """O pid_namespace deve ser uma string (ou None se indisponível)."""
    identidade = obter_identidade_processo()
    if identidade.pid_namespace is not None:
        assert isinstance(identidade.pid_namespace, str)


def test_container_id_ausente_sem_falha_geral():
    """A ausência de container_id não deve impedir a obtenção da identidade."""
    identidade = obter_identidade_processo()
    # Não deve levantar exceção mesmo que container_id seja None.
    assert identidade.pid == os.getpid()


# ═════════════════════════════════════════════════════════════════════════════
# B. Leitura de /proc/<pid>/stat — parsing robusto do campo comm
# ═════════════════════════════════════════════════════════════════════════════

def test_ler_stat_nome_simples():
    """Parsing de /proc/<pid>/stat com nome simples (sem espaços)."""
    stat = '1234 (init) S 1 1 1 0 -1 4194304 4197 0 1 0 0 0 0 0 0 20 0 1 1767 68159488 3488'
    assert _extrair_starttime_ticks(stat) == 1767


def test_ler_stat_nome_com_espacos():
    """Parsing de /proc/<pid>/stat com nome contendo espaços."""
    stat = '1234 (my process name) S 1 1 1 0 -1 4194304 4197 0 1 0 0 0 0 0 0 20 0 1 1767 68159488 3488'
    assert _extrair_starttime_ticks(stat) == 1767


def test_ler_stat_nome_com_parenteses():
    """Parsing de /proc/<pid>/stat com nome contendo parênteses."""
    stat = '1234 (process (with) parens) S 1 1 1 0 -1 4194304 4197 0 1 0 0 0 0 0 0 20 0 1 1767 68159488 3488'
    assert _extrair_starttime_ticks(stat) == 1767


def test_ler_stat_malformado_sem_parenteses():
    """Parsing de /proc/<pid>/stat malformado (sem parênteses) → None."""
    stat = '1234 init S 1 1 1 0 -1 4194304 4197 0 1 0 0 0 0 0 0 20 0 1 1767 68159488 3488'
    assert _extrair_starttime_ticks(stat) is None


def test_ler_stat_campos_insuficientes():
    """Parsing de /proc/<pid>/stat com campos insuficientes → None."""
    stat = '1234 (init) S 1'
    assert _extrair_starttime_ticks(stat) is None


def test_ler_stat_starttime_nao_numerico():
    """Parsing de /proc/<pid>/stat com starttime não numérico → None."""
    stat = '1234 (init) S 1 1 1 0 -1 4194304 4197 0 1 0 0 0 0 0 0 20 0 1 abc 68159488 3488'
    assert _extrair_starttime_ticks(stat) is None


# ═════════════════════════════════════════════════════════════════════════════
# C. Classificação de identidade (mocked)
# ═════════════════════════════════════════════════════════════════════════════

_IDENTIDADE_BASE = IdentidadeProcesso(
    pid=1234,
    boot_id='boot-abc-123',
    starttime_ticks=1767,
    starttime_hz=100,
    pid_namespace='4026531836',
    container_id='abc123def456',
)

_IDENTIDADE_SEM_METADADOS = IdentidadeProcesso(
    pid=1234,
    boot_id='boot-abc-123',
    starttime_ticks=1767,
    starttime_hz=100,
    pid_namespace='4026531836',
)


def _mock_stat(
    conteudo_stat: Optional[str],
    conteudo_boot_id: Optional[str] = 'boot-abc-123',
):
    """Mock de open para /proc/<pid>/stat e /proc/sys/kernel/random/boot_id.

    ``conteudo_boot_id=None`` simula falha de leitura do boot_id
    (FileNotFoundError).
    """
    def _side_effect(caminho, modo='r', *args, **kwargs):
        caminho_str = str(caminho)
        if caminho_str == '/proc/1234/stat':
            if conteudo_stat is None:
                raise FileNotFoundError(errno.ENOENT, 'No such file', caminho_str)
            return mock_open(read_data=conteudo_stat).return_value
        if caminho_str == '/proc/sys/kernel/random/boot_id':
            if conteudo_boot_id is None:
                raise FileNotFoundError(errno.ENOENT, 'No such file', caminho_str)
            return mock_open(read_data=f'{conteudo_boot_id}\n').return_value
        raise FileNotFoundError(errno.ENOENT, 'No such file', caminho_str)
    return patch('builtins.open', side_effect=_side_effect)


def _mock_os_stat_existe():
    """Mock de os.stat para simular que o PID existe."""
    return patch.object(os, 'stat', return_value=None)


def _mock_os_stat_inexistente():
    """Mock de os.stat para simular que o PID não existe."""
    def _side_effect(caminho, *args, **kwargs):
        raise FileNotFoundError(errno.ENOENT, 'No such file', str(caminho))
    return patch.object(os, 'stat', side_effect=_side_effect)


def test_pid_inexistente_eh_processo_terminado():
    """PID inexistente em /proc → processo_terminado (contexto compatível)."""
    with _mock_os_stat_inexistente():
        with patch(
            'app.tasks.process_identity._obter_pid_namespace',
            return_value='4026531836',
        ):
            with patch(
                'app.tasks.process_identity._ler_primeira_linha',
                return_value='boot-abc-123',
            ):
                resultado = classificar_identidade(_IDENTIDADE_BASE)
    assert resultado == PROCESSO_TERMINADO


def test_pid_existente_starttime_coincidente_eh_mesmo_processo():
    """PID existente e starttime coincidente → mesmo_processo."""
    stat = (
        '1234 (init) S 1 1 1 0 -1 4194304 4197 0 1 0 0 0 0 0 0 20 0 1 '
        '1767 68159488 3488'
    )
    with _mock_os_stat_existe(), _mock_stat(stat):
        with patch(
            'app.tasks.process_identity._obter_pid_namespace',
            return_value='4026531836',
        ):
            resultado = classificar_identidade(_IDENTIDADE_SEM_METADADOS)
    assert resultado == MESMO_PROCESSO


def test_pid_existente_starttime_diferente_eh_processo_terminado():
    """PID existente e starttime diferente → processo_terminado."""
    stat = (
        '1234 (init) S 1 1 1 0 -1 4194304 4197 0 1 0 0 0 0 0 0 20 0 1 '
        '9999 68159488 3488'
    )
    with _mock_os_stat_existe(), _mock_stat(stat):
        with patch(
            'app.tasks.process_identity._obter_pid_namespace',
            return_value='4026531836',
        ):
            resultado = classificar_identidade(_IDENTIDADE_BASE)
    assert resultado == PROCESSO_TERMINADO


def test_boot_id_diferente_eh_indeterminado():
    """boot_id diferente → indeterminado."""
    stat = (
        '1234 (init) S 1 1 1 0 -1 4194304 4197 0 1 0 0 0 0 0 0 20 0 1 '
        '1767 68159488 3488'
    )
    with _mock_os_stat_existe(), _mock_stat(stat):
        identidade = IdentidadeProcesso(
            pid=1234,
            boot_id='boot-xyz-999',
            starttime_ticks=1767,
            starttime_hz=100,
            pid_namespace='4026531836',
            container_id='abc123def456',
        )
        resultado = classificar_identidade(identidade)
    assert resultado == INDETERMINADO


def test_namespace_diferente_sem_evidencia_eh_indeterminado():
    """Namespace diferente, sem evidência adicional → indeterminado."""
    stat = (
        '1234 (init) S 1 1 1 0 -1 4194304 4197 0 1 0 0 0 0 0 0 20 0 1 '
        '1767 68159488 3488'
    )
    with _mock_os_stat_existe(), _mock_stat(stat):
        identidade = IdentidadeProcesso(
            pid=1234,
            boot_id='boot-abc-123',
            starttime_ticks=1767,
            starttime_hz=100,
            pid_namespace='9999999999',  # diferente
            container_id='abc123def456',
        )
        resultado = classificar_identidade(identidade)
    assert resultado == INDETERMINADO


def test_proc_inacessivel_eh_indeterminado():
    """/proc inacessível → indeterminado."""
    def _side_effect(caminho, modo='r', *args, **kwargs):
        raise PermissionError(errno.EACCES, 'Permission denied', str(caminho))

    with patch.object(os, 'stat', side_effect=_side_effect):
        resultado = classificar_identidade(_IDENTIDADE_BASE)
    assert resultado == INDETERMINADO


def test_campos_incompletos_ou_invalidos_eh_indeterminado():
    """Campos incompletos ou inválidos → indeterminado."""
    identidade_sem_starttime = IdentidadeProcesso(
        pid=1234,
        boot_id='boot-abc-123',
        starttime_ticks=None,
        starttime_hz=100,
    )
    with _mock_os_stat_existe():
        assert classificar_identidade(identidade_sem_starttime) == INDETERMINADO

    identidade_sem_pid = IdentidadeProcesso(
        pid=None,
        boot_id='boot-abc-123',
        starttime_ticks=1767,
        starttime_hz=100,
    )
    assert classificar_identidade(identidade_sem_pid) == INDETERMINADO


def test_excecao_inesperada_durante_leitura_eh_indeterminado():
    """Exceções inesperadas durante a leitura → indeterminado."""
    def _side_effect(caminho, modo='r', *args, **kwargs):
        raise RuntimeError('erro inesperado')

    with patch.object(os, 'stat', side_effect=_side_effect):
        resultado = classificar_identidade(_IDENTIDADE_BASE)
    assert resultado == INDETERMINADO


# ═════════════════════════════════════════════════════════════════════════════
# D. Novos testes obrigatórios (Etapa 4.1.1 — correções H1, H2, B1)
# ═════════════════════════════════════════════════════════════════════════════

def test_starttime_diferente_com_boot_id_diferente_eh_indeterminado():
    """starttime diferente com boot_id diferente → indeterminado (H1)."""
    stat = (
        '1234 (init) S 1 1 1 0 -1 4194304 4197 0 1 0 0 0 0 0 0 20 0 1 '
        '9999 68159488 3488'
    )
    with _mock_os_stat_existe(), _mock_stat(stat):
        identidade = IdentidadeProcesso(
            pid=1234,
            boot_id='boot-xyz-999',  # diferente do atual
            starttime_ticks=1767,
            starttime_hz=100,
            pid_namespace='4026531836',
            container_id='abc123def456',
        )
        resultado = classificar_identidade(identidade)
    assert resultado == INDETERMINADO


def test_starttime_diferente_com_namespace_diferente_eh_indeterminado():
    """starttime diferente com namespace diferente → indeterminado (H1)."""
    stat = (
        '1234 (init) S 1 1 1 0 -1 4194304 4197 0 1 0 0 0 0 0 0 20 0 1 '
        '9999 68159488 3488'
    )
    with _mock_os_stat_existe(), _mock_stat(stat):
        identidade = IdentidadeProcesso(
            pid=1234,
            boot_id='boot-abc-123',
            starttime_ticks=1767,
            starttime_hz=100,
            pid_namespace='9999999999',  # diferente
            container_id='abc123def456',
        )
        resultado = classificar_identidade(identidade)
    assert resultado == INDETERMINADO


def test_starttime_diferente_com_boot_id_inacessivel_eh_indeterminado():
    """starttime diferente com boot_id atual inacessível → indeterminado (H1)."""
    stat = (
        '1234 (init) S 1 1 1 0 -1 4194304 4197 0 1 0 0 0 0 0 0 20 0 1 '
        '9999 68159488 3488'
    )
    with _mock_os_stat_existe(), _mock_stat(stat, conteudo_boot_id=None):
        identidade = IdentidadeProcesso(
            pid=1234,
            boot_id='boot-abc-123',
            starttime_ticks=1767,
            starttime_hz=100,
            pid_namespace='4026531836',
            container_id='abc123def456',
        )
        resultado = classificar_identidade(identidade)
    assert resultado == INDETERMINADO


def test_boot_id_guardado_preenchido_e_atual_igual_comparacao_prossegue():
    """boot_id guardado preenchido e atual igual → comparação prossegue."""
    stat = (
        '1234 (init) S 1 1 1 0 -1 4194304 4197 0 1 0 0 0 0 0 0 20 0 1 '
        '1767 68159488 3488'
    )
    with _mock_os_stat_existe(), _mock_stat(stat):
        with patch(
            'app.tasks.process_identity._obter_pid_namespace',
            return_value='4026531836',
        ):
            identidade = IdentidadeProcesso(
                pid=1234,
                boot_id='boot-abc-123',  # igual ao atual
                starttime_ticks=1767,
                starttime_hz=100,
                pid_namespace='4026531836',
            )
            resultado = classificar_identidade(identidade)
    assert resultado == MESMO_PROCESSO


def test_boot_id_guardado_preenchido_e_atual_none_eh_indeterminado():
    """boot_id guardado preenchido e atual None → indeterminado (H2)."""
    stat = (
        '1234 (init) S 1 1 1 0 -1 4194304 4197 0 1 0 0 0 0 0 0 20 0 1 '
        '1767 68159488 3488'
    )
    with _mock_os_stat_existe(), _mock_stat(stat, conteudo_boot_id=None):
        identidade = IdentidadeProcesso(
            pid=1234,
            boot_id='boot-abc-123',  # guardado, mas atual não lê
            starttime_ticks=1767,
            starttime_hz=100,
        )
        resultado = classificar_identidade(identidade)
    assert resultado == INDETERMINADO


def test_pid_inexistente_namespace_coincidente_boot_id_coincidente_eh_terminado():
    """PID inexistente com namespace e boot_id coincidentes → processo terminado (B1)."""
    with _mock_os_stat_inexistente():
        with patch(
            'app.tasks.process_identity._obter_pid_namespace',
            return_value='4026531836',
        ):
            with patch(
                'app.tasks.process_identity._ler_primeira_linha',
                return_value='boot-abc-123',
            ):
                resultado = classificar_identidade(_IDENTIDADE_BASE)
    assert resultado == PROCESSO_TERMINADO


def test_pid_inexistente_namespace_nao_verificavel_eh_indeterminado():
    """PID inexistente com namespace não verificável → indeterminado (B1)."""
    def _side_effect(caminho, *args, **kwargs):
        raise FileNotFoundError(errno.ENOENT, 'No such file', str(caminho))

    with patch.object(os, 'stat', side_effect=_side_effect):
        with patch(
            'app.tasks.process_identity._obter_pid_namespace',
            return_value=None,
        ):
            resultado = classificar_identidade(_IDENTIDADE_BASE)
    assert resultado == INDETERMINADO


def test_pid_inexistente_namespace_diferente_eh_indeterminado():
    """PID inexistente com namespace diferente → indeterminado (B1)."""
    def _side_effect(caminho, *args, **kwargs):
        raise FileNotFoundError(errno.ENOENT, 'No such file', str(caminho))

    with patch.object(os, 'stat', side_effect=_side_effect):
        with patch(
            'app.tasks.process_identity._obter_pid_namespace',
            return_value='9999999999',  # diferente
        ):
            resultado = classificar_identidade(_IDENTIDADE_BASE)
    assert resultado == INDETERMINADO


def test_pid_inexistente_boot_id_nao_verificavel_eh_indeterminado():
    """PID inexistente com boot_id não verificável → indeterminado (B1)."""
    def _side_effect(caminho, *args, **kwargs):
        raise FileNotFoundError(errno.ENOENT, 'No such file', str(caminho))

    with patch.object(os, 'stat', side_effect=_side_effect):
        with patch(
            'app.tasks.process_identity._ler_primeira_linha',
            return_value=None,  # boot_id não lê
        ):
            resultado = classificar_identidade(_IDENTIDADE_BASE)
    assert resultado == INDETERMINADO


def test_identidade_sem_boot_id_eh_indeterminado():
    """Identidade guardada sem boot_id → indeterminado (sem contexto)."""
    stat = (
        '1234 (init) S 1 1 1 0 -1 4194304 4197 0 1 0 0 0 0 0 0 20 0 1 '
        '1767 68159488 3488'
    )
    with _mock_os_stat_existe(), _mock_stat(stat):
        identidade = IdentidadeProcesso(
            pid=1234,
            boot_id=None,  # sem boot_id
            starttime_ticks=1767,
            starttime_hz=100,
        )
        resultado = classificar_identidade(identidade)
    assert resultado == INDETERMINADO


def test_identidade_sem_namespace_eh_indeterminado():
    """Identidade guardada sem namespace → indeterminado (sem contexto)."""
    stat = (
        '1234 (init) S 1 1 1 0 -1 4194304 4197 0 1 0 0 0 0 0 0 20 0 1 '
        '1767 68159488 3488'
    )
    with _mock_os_stat_existe(), _mock_stat(stat):
        identidade = IdentidadeProcesso(
            pid=1234,
            boot_id='boot-abc-123',
            starttime_ticks=1767,
            starttime_hz=100,
            pid_namespace=None,  # sem namespace
        )
        resultado = classificar_identidade(identidade)
    assert resultado == INDETERMINADO


# ═════════════════════════════════════════════════════════════════════════════
# E. Novos testes obrigatórios (Etapa 4.1.2 — correção C1)
# ═════════════════════════════════════════════════════════════════════════════

def test_boot_id_none_starttime_diferente_eh_indeterminado():
    """boot_id=None e starttime diferente → indeterminado (C1)."""
    stat = (
        '1234 (init) S 1 1 1 0 -1 4194304 4197 0 1 0 0 0 0 0 0 20 0 1 '
        '9999 68159488 3488'
    )
    with _mock_os_stat_existe(), _mock_stat(stat):
        identidade = IdentidadeProcesso(
            pid=1234,
            boot_id=None,
            starttime_ticks=1767,
            starttime_hz=100,
            pid_namespace='4026531836',
        )
        resultado = classificar_identidade(identidade)
    assert resultado == INDETERMINADO


def test_boot_id_none_pid_inexistente_eh_indeterminado():
    """boot_id=None e PID inexistente → indeterminado (C1)."""
    def _side_effect(caminho, *args, **kwargs):
        raise FileNotFoundError(errno.ENOENT, 'No such file', str(caminho))

    with patch.object(os, 'stat', side_effect=_side_effect):
        with patch(
            'app.tasks.process_identity._obter_pid_namespace',
            return_value='4026531836',
        ):
            identidade = IdentidadeProcesso(
                pid=1234,
                boot_id=None,
                starttime_ticks=1767,
                starttime_hz=100,
                pid_namespace='4026531836',
            )
            resultado = classificar_identidade(identidade)
    assert resultado == INDETERMINADO


def test_pid_namespace_none_starttime_diferente_eh_indeterminado():
    """pid_namespace=None e starttime diferente → indeterminado (C1)."""
    stat = (
        '1234 (init) S 1 1 1 0 -1 4194304 4197 0 1 0 0 0 0 0 0 20 0 1 '
        '9999 68159488 3488'
    )
    with _mock_os_stat_existe(), _mock_stat(stat):
        identidade = IdentidadeProcesso(
            pid=1234,
            boot_id='boot-abc-123',
            starttime_ticks=1767,
            starttime_hz=100,
            pid_namespace=None,
        )
        resultado = classificar_identidade(identidade)
    assert resultado == INDETERMINADO


def test_pid_namespace_none_pid_inexistente_eh_indeterminado():
    """pid_namespace=None e PID inexistente → indeterminado (C1)."""
    def _side_effect(caminho, *args, **kwargs):
        raise FileNotFoundError(errno.ENOENT, 'No such file', str(caminho))

    with patch.object(os, 'stat', side_effect=_side_effect):
        with patch(
            'app.tasks.process_identity._ler_primeira_linha',
            return_value='boot-abc-123',
        ):
            identidade = IdentidadeProcesso(
                pid=1234,
                boot_id='boot-abc-123',
                starttime_ticks=1767,
                starttime_hz=100,
                pid_namespace=None,
            )
            resultado = classificar_identidade(identidade)
    assert resultado == INDETERMINADO


def test_ambos_none_pid_inexistente_eh_indeterminado():
    """boot_id=None e pid_namespace=None, PID inexistente → indeterminado (C1)."""
    def _side_effect(caminho, *args, **kwargs):
        raise FileNotFoundError(errno.ENOENT, 'No such file', str(caminho))

    with patch.object(os, 'stat', side_effect=_side_effect):
        identidade = IdentidadeProcesso(
            pid=1234,
            boot_id=None,
            starttime_ticks=1767,
            starttime_hz=100,
            pid_namespace=None,
        )
        resultado = classificar_identidade(identidade)
    assert resultado == INDETERMINADO


def test_ambos_none_starttime_diferente_eh_indeterminado():
    """boot_id=None e pid_namespace=None, starttime diferente → indeterminado (C1)."""
    stat = (
        '1234 (init) S 1 1 1 0 -1 4194304 4197 0 1 0 0 0 0 0 0 20 0 1 '
        '9999 68159488 3488'
    )
    with _mock_os_stat_existe(), _mock_stat(stat):
        identidade = IdentidadeProcesso(
            pid=1234,
            boot_id=None,
            starttime_ticks=1767,
            starttime_hz=100,
            pid_namespace=None,
        )
        resultado = classificar_identidade(identidade)
    assert resultado == INDETERMINADO
