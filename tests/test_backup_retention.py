"""Política de retenção GFS — sem apagar nada fora do sistema de backups."""
import hashlib
import os
from datetime import datetime, timedelta, timezone

from app.services import backup_service

from tests.test_backup_service import _criar_bd

TZ = timezone.utc
LIMITES = backup_service.LimitesRetencao(diarios=14, semanas=8, meses=12)


def _sha(caminho):
    h = hashlib.sha256()
    with open(caminho, 'rb') as f:
        for bloco in iter(lambda: f.read(65536), b''):
            h.update(bloco)
    return h.hexdigest()


def _registo(pasta, quando, indice, valido=True, sha=None):
    nome = 'pipe-{}Z-{:08x}.db'.format(
        quando.strftime('%Y%m%dT%H%M%S'), indice)
    caminho = os.path.join(pasta, nome)
    _criar_bd(caminho)
    return backup_service.RegistoBackup(
        nome=nome, criado_em=quando, sha256=sha or _sha(caminho),
        valido=valido)


def _diarios(pasta, inicio, dias):
    return [_registo(pasta, inicio + timedelta(days=i), i)
            for i in range(dias)]


def test_dry_run_nao_apaga_e_explica_o_plano(tmp_path):
    pasta = str(tmp_path / 'backups')
    os.makedirs(pasta)
    inicio = datetime(2026, 11, 1, 3, 0, tzinfo=TZ)
    registos = _diarios(pasta, inicio, 20)
    agora = datetime(2026, 11, 20, 3, 0, tzinfo=TZ)
    antes = sorted(os.listdir(pasta))

    plano = backup_service.aplicar_retencao(
        pasta, registos, limites=LIMITES, dry_run=True, agora=agora)

    assert plano.dry_run is True
    assert len(plano.manter) == 15          # 14 dias + 1 semanal
    assert len(plano.eliminar) == 5         # 2 a 6 de Novembro
    assert plano.eliminados == []
    assert sorted(os.listdir(pasta)) == antes
    assert all(m.motivo for m in plano.eliminar)


def test_retencao_diaria_semanal_e_mensal(tmp_path):
    pasta = str(tmp_path / 'backups')
    os.makedirs(pasta)
    inicio = datetime(2026, 11, 1, 3, 0, tzinfo=TZ)
    registos = _diarios(pasta, inicio, 20)
    agora = datetime(2026, 11, 20, 3, 0, tzinfo=TZ)

    plano = backup_service.aplicar_retencao(
        pasta, registos, limites=LIMITES, agora=agora)
    eliminados = {m.nome for m in plano.eliminar}

    esperados = {
        'pipe-2026110{}T030000Z-{:08x}.db'.format(dia, dia - 1)
        for dia in range(2, 7)
    }
    assert eliminados == esperados
    assert len(plano.eliminados) == 5
    for nome in esperados:
        assert not os.path.exists(os.path.join(pasta, nome))
    # O backup mais recente continua sempre disponível.
    assert os.path.exists(
        os.path.join(pasta, 'pipe-20261120T030000Z-00000013.db'))


def test_backup_mais_recente_nunca_e_eliminado(tmp_path):
    pasta = str(tmp_path / 'backups')
    os.makedirs(pasta)
    inicio = datetime(2024, 1, 1, 3, 0, tzinfo=TZ)
    registos = _diarios(pasta, inicio, 10)
    agora = datetime(2026, 12, 1, 3, 0, tzinfo=TZ)

    plano = backup_service.aplicar_retencao(
        pasta, registos, limites=LIMITES, agora=agora)

    recente = max(registos, key=lambda r: r.criado_em)
    assert any(m.nome == recente.nome for m in plano.manter)
    assert os.path.exists(os.path.join(pasta, recente.nome))
    assert len(plano.eliminar) == 9


def test_unico_backup_valido_nunca_e_eliminado(tmp_path):
    pasta = str(tmp_path / 'backups')
    os.makedirs(pasta)
    registo = _registo(pasta, datetime(2024, 1, 1, 3, 0, tzinfo=TZ), 1)

    plano = backup_service.aplicar_retencao(
        pasta, [registo], limites=LIMITES,
        agora=datetime(2026, 12, 1, 3, 0, tzinfo=TZ))

    assert plano.eliminar == []
    assert os.path.exists(os.path.join(pasta, registo.nome))


def test_backup_invalido_nunca_e_eliminado(tmp_path):
    pasta = str(tmp_path / 'backups')
    os.makedirs(pasta)
    invalido = _registo(
        pasta, datetime(2024, 1, 1, 3, 0, tzinfo=TZ), 99, valido=False)
    validos = _diarios(pasta, datetime(2024, 2, 1, 3, 0, tzinfo=TZ), 5)

    plano = backup_service.aplicar_retencao(
        pasta, validos + [invalido], limites=LIMITES,
        agora=datetime(2026, 12, 1, 3, 0, tzinfo=TZ))

    assert os.path.exists(os.path.join(pasta, invalido.nome))
    assert any(m.nome == invalido.nome for m in plano.ignorados)


def test_sha_divergente_impede_eliminacao(tmp_path):
    pasta = str(tmp_path / 'backups')
    os.makedirs(pasta)
    registo = _registo(
        pasta, datetime(2024, 1, 1, 3, 0, tzinfo=TZ), 7,
        sha='0' * 64)
    validos = _diarios(pasta, datetime(2024, 2, 1, 3, 0, tzinfo=TZ), 5)

    plano = backup_service.aplicar_retencao(
        pasta, validos + [registo], limites=LIMITES,
        agora=datetime(2026, 12, 1, 3, 0, tzinfo=TZ))

    assert os.path.exists(os.path.join(pasta, registo.nome))
    assert any(m.nome == registo.nome for m in plano.ignorados)


def test_ficheiros_externos_ao_sistema_ficam_intactos(tmp_path):
    pasta = str(tmp_path / 'backups')
    os.makedirs(pasta)
    alheio = os.path.join(pasta, 'pipe-before-migrations-20260101.db')
    nota = os.path.join(pasta, 'nota.txt')
    with open(alheio, 'wb') as f:
        f.write(b'antigo')
    with open(nota, 'w') as f:
        f.write('manual')

    validos = _diarios(pasta, datetime(2024, 2, 1, 3, 0, tzinfo=TZ), 5)
    plano = backup_service.aplicar_retencao(
        pasta, validos, limites=LIMITES,
        agora=datetime(2026, 12, 1, 3, 0, tzinfo=TZ))

    assert os.path.exists(alheio)
    assert os.path.exists(nota)
    assert any(m.nome == os.path.basename(alheio) for m in plano.ignorados)
    assert any(m.nome == os.path.basename(nota) for m in plano.ignorados)


def test_ficheiro_em_falta_e_ignorado_sem_rebentar(tmp_path):
    pasta = str(tmp_path / 'backups')
    os.makedirs(pasta)
    em_falta = backup_service.RegistoBackup(
        nome='pipe-20240101T030000Z-00000063.db',
        criado_em=datetime(2024, 1, 1, 3, 0, tzinfo=TZ),
        sha256='a' * 64)
    validos = _diarios(pasta, datetime(2024, 2, 1, 3, 0, tzinfo=TZ), 5)

    plano = backup_service.aplicar_retencao(
        pasta, validos + [em_falta], limites=LIMITES,
        agora=datetime(2026, 12, 1, 3, 0, tzinfo=TZ))

    assert any(m.nome == em_falta.nome for m in plano.ignorados)


def test_falha_ao_apagar_nao_interrompe_as_restantes(tmp_path, monkeypatch):
    pasta = str(tmp_path / 'backups')
    os.makedirs(pasta)
    registos = _diarios(pasta, datetime(2026, 11, 1, 3, 0, tzinfo=TZ), 20)
    agenda = datetime(2026, 11, 20, 3, 0, tzinfo=TZ)
    plano_previo = backup_service.aplicar_retencao(
        pasta, registos, limites=LIMITES, dry_run=True, agora=agenda)
    alvo = plano_previo.eliminar[0].nome
    original = os.remove

    def remover(caminho):
        if os.path.basename(caminho) == alvo:
            raise OSError('falha simulada')
        return original(caminho)

    monkeypatch.setattr(backup_service.os, 'remove', remover)

    plano = backup_service.aplicar_retencao(
        pasta, registos, limites=LIMITES, agora=agenda)

    assert os.path.exists(os.path.join(pasta, alvo))
    assert plano.erros
    assert len(plano.eliminados) == len(plano_previo.eliminar) - 1


def test_limites_configuraveis(tmp_path):
    pasta = str(tmp_path / 'backups')
    os.makedirs(pasta)
    registos = _diarios(pasta, datetime(2026, 11, 1, 3, 0, tzinfo=TZ), 10)
    limites = backup_service.LimitesRetencao(diarios=2, semanas=1, meses=1)

    plano = backup_service.aplicar_retencao(
        pasta, registos, limites=limites,
        agora=datetime(2026, 11, 10, 3, 0, tzinfo=TZ))

    # 2 diários; o representante semanal e mensal coincide com o mais recente,
    # por isso não acrescenta cópias extra.
    assert len(plano.manter) == 2
    assert len(plano.eliminar) == 8
