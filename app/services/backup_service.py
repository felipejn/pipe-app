"""Serviço de backups consistentes da BD funcional do PIPE.

Decisões da Etapa 4:
- A cópia usa a API oficial `sqlite3.Connection.backup()`, com a origem aberta
  em modo só-leitura. Nunca se copia o ficheiro activo com `shutil.copy2`.
- A BD funcional não é alterada: sem WAL, sem `PRAGMA` persistentes, sem
  escrita. `journal_mode=delete` mantém-se.
- O ficheiro final só existe depois de a cópia passar `PRAGMA integrity_check`
  e ser calculado o SHA-256; um temporário nunca é promovido a backup válido.
- A retenção GFS (diária/semanal/mensal) é independente da criação e só
  considera ficheiros com registo próprio, nome estrito e SHA confirmado.
- Nada aqui depende do Gunicorn: pode ser chamado pelo worker ou por CLI.
"""
import fcntl
import hashlib
import hmac
import logging
import os
import re
import shutil
import sqlite3
import tempfile
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

FUSO = ZoneInfo('Europe/Lisbon')
PADRAO_FICHEIRO = re.compile(r'^pipe-\d{8}T\d{6}Z-[0-9a-f]{8}\.db$')
PADRAO_FICHEIRO_TASKS = re.compile(r'^tasks-\d{8}T\d{6}Z-[0-9a-f]{8}\.db$')
PADRAO_FICHEIRO_GENERICO = re.compile(r'^(?:pipe|tasks)-\d{8}T\d{6}Z-[0-9a-f]{8}\.db$')
PREFIXO_TEMPORARIO = '.pipe-'
SUFIXO_TEMPORARIO = '.tmp'
NOME_LOCK = '.pipe-backup.lock'

# Validade dos temporários: um resto de um processo morto só é removido
# depois de este tempo, para não interferir com um backup ainda em curso.
VALIDADE_TEMPORARIO_S = 6 * 3600


class ErroBackup(RuntimeError):
    """Falha controlada na criação, verificação ou retenção de backups."""


@dataclass
class LimitesRetencao:
    diarios: int = 14
    semanas: int = 8
    meses: int = 12


@dataclass(frozen=True)
class RegistoBackup:
    """Metadados mínimos de um backup já registado em `tasks.db`."""

    nome: str
    criado_em: datetime
    sha256: str
    valido: bool = True


@dataclass
class ResultadoRestauro:
    ok: bool
    detalhe: str
    tabelas: list = field(default_factory=list)


@dataclass
class ResultadoBackup:
    sucesso: bool
    nome: str = None
    caminho: str = None
    tamanho_bytes: int = 0
    sha256: str = None
    integridade: str = 'nao_verificada'
    integridade_detalhe: str = ''
    restauro: str = 'nao_testado'
    restauro_detalhe: str = ''
    tabelas: list = field(default_factory=list)
    erro: str = None
    duracao_ms: int = 0


@dataclass(frozen=True)
class MovimentoRetencao:
    nome: str
    motivo: str


@dataclass
class PlanoRetencao:
    manter: list = field(default_factory=list)
    eliminar: list = field(default_factory=list)
    ignorados: list = field(default_factory=list)
    erros: list = field(default_factory=list)
    eliminados: list = field(default_factory=list)
    dry_run: bool = False


# ── Configuração ───────────────────────────────────────────────────────────

def _config(chave, omissao=None, tipo=str):
    """Lê a configuração por app Flask > ambiente > Config; converte o tipo."""
    valor = None
    try:
        from flask import current_app, has_app_context
        if has_app_context():
            valor = current_app.config.get(chave)
    except (ImportError, RuntimeError):
        pass
    if valor is None or valor == '':
        valor = os.environ.get(chave)
    if valor is None or valor == '':
        try:
            from config import Config
            valor = getattr(Config, chave, None)
        except (ImportError, AttributeError):
            valor = None
    if valor is None or valor == '':
        valor = omissao
    if valor is None:
        return None
    try:
        return tipo(valor)
    except (TypeError, ValueError):
        return omissao


def origem_padrao() -> str:
    """Caminho da BD funcional a copiar (nunca uma BD em memória)."""
    caminho = _config('PIPE_BACKUP_DB_PATH', None)
    if caminho:
        return os.path.abspath(str(caminho))
    uri = _config('SQLALCHEMY_DATABASE_URI', None)
    if uri:
        try:
            from sqlalchemy.engine import make_url
            url = make_url(str(uri))
        except Exception as erro:
            raise ErroBackup(
                f'URI de BD inválida para backup: {erro}') from None
        if url.drivername.split('+', 1)[0] != 'sqlite':
            raise ErroBackup(
                f'Apenas BDs SQLite podem ser copiadas (URI: {uri!r}).')
        caminho_bd = url.database
        em_memoria = (not caminho_bd or caminho_bd == ':memory:'
                      or dict(url.query).get('mode') == 'memory')
        if em_memoria:
            raise ErroBackup(
                'A BD em memória não pode ser copiada para ficheiro.')
        return os.path.abspath(caminho_bd)
    from config import BASE_DIR
    return os.path.join(BASE_DIR, 'instance', 'pipe.db')


def destino_padrao() -> str:
    from config import BASE_DIR
    return str(_config(
        'PIPE_BACKUP_DIR', os.path.join(BASE_DIR, 'instance', 'backups')))


def limites_padrao() -> LimitesRetencao:
    def inteiro(chave, omissao):
        valor = _config(chave, omissao, int)
        return valor if isinstance(valor, int) and valor >= 1 else omissao

    return LimitesRetencao(
        diarios=inteiro('PIPE_BACKUP_DIARIOS', 14),
        semanas=inteiro('PIPE_BACKUP_SEMANAS', 8),
        meses=inteiro('PIPE_BACKUP_MESES', 12),
    )


def origem_tasks_padrao() -> str:
    """Caminho da BD de tarefas a copiar."""
    caminho = _config('PIPE_BACKUP_TASKS_DB_PATH', None)
    if caminho:
        return os.path.abspath(str(caminho))
    uri = _config('TASKS_DATABASE_URI', None)
    if uri:
        try:
            from sqlalchemy.engine import make_url
            url = make_url(str(uri))
        except Exception as erro:
            raise ErroBackup(f'URI de tasks.db inválida: {erro}') from None
        if url.drivername.split('+', 1)[0] != 'sqlite':
            raise ErroBackup(f'Apenas SQLite suportado (URI: {uri!r}).')
        caminho_bd = url.database
        em_memoria = (not caminho_bd or caminho_bd == ':memory:'
                      or dict(url.query).get('mode') == 'memory')
        if em_memoria:
            raise ErroBackup('tasks.db em memória não pode ser copiada.')
        return os.path.abspath(caminho_bd)
    from config import BASE_DIR
    return os.path.join(BASE_DIR, 'instance', 'tasks.db')


def destino_tasks_padrao() -> str:
    """Respeita PIPE_BACKUP_TASKS_DIR; fallback para destino_padrao()/tasks."""
    caminho = _config('PIPE_BACKUP_TASKS_DIR', None)
    if caminho:
        return os.path.abspath(str(caminho))
    base = destino_padrao()  # /app/backups (via PIPE_BACKUP_DIR)
    return os.path.join(base, 'tasks')


def limites_tasks_padrao() -> LimitesRetencao:
    def inteiro(chave, omissao):
        valor = _config(chave, omissao, int)
        return valor if isinstance(valor, int) and valor >= 1 else omissao
    return LimitesRetencao(
        diarios=inteiro('PIPE_BACKUP_TASKS_DIARIOS', 7),
        semanas=inteiro('PIPE_BACKUP_TASKS_SEMANAS', 4),
        meses=inteiro('PIPE_BACKUP_TASKS_MESES', 6),
    )


def nome_valido(nome: str, padrao: re.Pattern = None) -> bool:
    """Só nomes gerados por este serviço pertencem ao sistema de backups.

    Usa PADRAO_FICHEIRO_GENERICO se nenhum padrão for fornecido, aceitando
    qualquer prefixo válido (ex: 'pipe-', 'tasks-').
    """
    padrao = padrao or PADRAO_FICHEIRO_GENERICO
    return bool(padrao.match(nome or ''))


def nome_valido_pipe(nome: str) -> bool:
    return nome_valido(nome, PADRAO_FICHEIRO)


def nome_valido_tasks(nome: str) -> bool:
    return nome_valido(nome, PADRAO_FICHEIRO_TASKS)


def _agora_utc(agora=None) -> datetime:
    if agora is None:
        return datetime.now(timezone.utc)
    if agora.tzinfo is None:
        return agora.replace(tzinfo=timezone.utc)
    return agora.astimezone(timezone.utc)


def _gerar_nome(agora=None, prefixo='pipe') -> str:
    stamp = _agora_utc(agora).strftime('%Y%m%dT%H%M%S')
    return f'{prefixo}-{stamp}Z-{uuid.uuid4().hex[:8]}.db'


# ── Preparação do destino ──────────────────────────────────────────────────

def _preparar_destino(destino_dir: str) -> None:
    existia = os.path.isdir(destino_dir)
    try:
        os.makedirs(destino_dir, mode=0o750, exist_ok=True)
    except OSError as erro:
        raise ErroBackup(
            f'Não foi possível criar o diretório de backups '
            f'{destino_dir!r}: {erro}') from None
    if not existia:
        try:
            os.chmod(destino_dir, 0o750)
        except OSError:
            pass
    if not os.access(destino_dir, os.W_OK):
        raise ErroBackup(
            f'Sem permissão de escrita no diretório de backups '
            f'{destino_dir!r}.')


def _verificar_espaco(destino_dir: str, tamanho_origem: int) -> None:
    reserva_mb = _config('PIPE_BACKUP_ESPACO_MINIMO_MB', 50, int)
    if not isinstance(reserva_mb, int) or reserva_mb < 0:
        reserva_mb = 50
    necessario = (tamanho_origem * 2) + (reserva_mb * 1024 * 1024)
    livre = shutil.disk_usage(destino_dir).free
    if livre < necessario:
        raise ErroBackup(
            f'Espaço insuficiente em {destino_dir!r}: '
            f'{livre} bytes livres, {necessario} necessários.')


@contextmanager
def _lock_exclusivo(destino_dir: str):
    """Impede dois backups concorrentes no mesmo diretório."""
    caminho = os.path.join(destino_dir, NOME_LOCK)
    fd = os.open(caminho, os.O_CREAT | os.O_RDWR, 0o640)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ErroBackup(
                'Já existe um backup em curso neste diretório.') from None
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _limpar_temporarios(destino_dir: str) -> None:
    agora = time.time()
    for nome in os.listdir(destino_dir):
        if not nome.startswith(PREFIXO_TEMPORARIO) or nome == NOME_LOCK:
            continue
        caminho = os.path.join(destino_dir, nome)
        try:
            if agora - os.path.getmtime(caminho) < VALIDADE_TEMPORARIO_S:
                continue
            if os.path.isdir(caminho):
                shutil.rmtree(caminho, ignore_errors=True)
            else:
                os.remove(caminho)
            logger.info('Temporário de backup removido: %s', nome)
        except FileNotFoundError:
            pass
        except OSError:
            logger.warning('Não foi possível remover temporário %s', caminho,
                           exc_info=True)


# ── SQLite ────────────────────────────────────────────────────────────────

def _uri_leitura(caminho: str) -> str:
    return Path(caminho).resolve().as_uri() + '?mode=ro'


def _abrir_leitura(caminho: str) -> sqlite3.Connection:
    timeout = _config('PIPE_BACKUP_TIMEOUT_S', 60, float)
    con = sqlite3.connect(
        _uri_leitura(caminho), uri=True, timeout=timeout,
        check_same_thread=False)
    try:
        con.execute(f'PRAGMA busy_timeout={int(timeout * 1000)}')
    except sqlite3.Error:
        pass
    return con


def _copiar_sqlite(origem: str, destino: str) -> None:
    try:
        con_origem = _abrir_leitura(origem)
    except sqlite3.Error as erro:
        raise ErroBackup(
            f'Não foi possível abrir a BD de origem {origem!r}: {erro}'
        ) from None
    try:
        con_destino = sqlite3.connect(destino)
        try:
            con_origem.backup(con_destino)
            con_destino.commit()
        finally:
            con_destino.close()
    except sqlite3.Error as erro:
        raise ErroBackup(
            f'Falha ao copiar a BD SQLite: {type(erro).__name__}: {erro}'
        ) from None
    finally:
        con_origem.close()


def _integridade(caminho: str) -> tuple:
    """Devolve (ok, detalhe, tabelas) sem escrever na BD."""
    try:
        con = _abrir_leitura(caminho)
    except sqlite3.Error as erro:
        return False, f'{type(erro).__name__}: {erro}', []
    try:
        linhas = [str(linha[0]) for linha in
                  con.execute('PRAGMA integrity_check').fetchall()]
        tabelas = [linha[0] for linha in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()]
    except sqlite3.Error as erro:
        return False, f'{type(erro).__name__}: {erro}', []
    finally:
        con.close()
    if linhas == ['ok']:
        return True, 'ok', tabelas
    return False, '; '.join(linhas) or 'integrity_check sem resultado', tabelas


def calcular_sha256(caminho: str) -> str:
    digest = hashlib.sha256()
    with open(caminho, 'rb') as ficheiro:
        for bloco in iter(lambda: ficheiro.read(1024 * 1024), b''):
            digest.update(bloco)
    return digest.hexdigest()


def verificar_sha256(caminho: str, esperado: str) -> bool:
    if not esperado:
        return False
    try:
        return hmac.compare_digest(calcular_sha256(caminho), esperado)
    except OSError:
        return False


def _fsync_ficheiro(caminho: str) -> None:
    fd = os.open(caminho, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _fsync_diretorio(caminho: str) -> None:
    flags = os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0)
    try:
        fd = os.open(caminho, flags)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _remover_silencioso(caminho: str) -> None:
    try:
        os.remove(caminho)
    except FileNotFoundError:
        pass
    except OSError:
        logger.warning('Não foi possível remover %s', caminho, exc_info=True)


# ── Criação ───────────────────────────────────────────────────────────────

def criar_backup(origem: str = None, destino_dir: str = None,
                 agora: datetime = None, prefixo: str = 'pipe') -> ResultadoBackup:
    """Cria uma cópia consistente, verificada e identificada por SHA-256."""
    inicio = time.monotonic()
    origem = os.path.abspath(origem or origem_padrao())
    destino_dir = os.path.abspath(destino_dir or destino_padrao())

    if not os.path.isfile(origem):
        raise ErroBackup(f'BD de origem não existe: {origem}')
    _preparar_destino(destino_dir)

    tamanho_origem = os.path.getsize(origem)
    with _lock_exclusivo(destino_dir):
        _limpar_temporarios(destino_dir)
        _verificar_espaco(destino_dir, tamanho_origem)

        nome = _gerar_nome(agora, prefixo)
        final = os.path.join(destino_dir, nome)
        if os.path.exists(final):
            raise ErroBackup(f'O destino já existe: {final}')

        temporario = os.path.join(
            destino_dir,
            f'{PREFIXO_TEMPORARIO}{uuid.uuid4().hex}{SUFIXO_TEMPORARIO}')
        try:
            fd = os.open(temporario,
                         os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o640)
            try:
                os.fchmod(fd, 0o640)
            finally:
                os.close(fd)

            _copiar_sqlite(origem, temporario)
            try:
                os.chmod(temporario, 0o640)
            except OSError:
                pass
            _fsync_ficheiro(temporario)

            ok, detalhe, tabelas = _integridade(temporario)
            if not ok:
                raise ErroBackup(
                    f'A cópia falhou a verificação de integridade: {detalhe}')
            sha256 = calcular_sha256(temporario)

            try:
                os.link(temporario, final)
            except FileExistsError:
                raise ErroBackup(
                    f'O destino já existe: {final}') from None
            except OSError as erro:
                raise ErroBackup(
                    f'Falha ao finalizar o backup {final!r}: {erro}'
                ) from None
            _remover_silencioso(temporario)
            _fsync_diretorio(destino_dir)
        except ErroBackup:
            _remover_silencioso(temporario)
            raise
        except OSError as erro:
            _remover_silencioso(temporario)
            if getattr(erro, 'errno', None) == 28:  # ENOSPC
                raise ErroBackup(
                    'Falta de espaço em disco durante o backup.') from None
            raise ErroBackup(
                f'Falha de escrita durante o backup: {erro}') from None
        except Exception as erro:
            _remover_silencioso(temporario)
            raise ErroBackup(
                f'Falha inesperada durante o backup: '
                f'{type(erro).__name__}: {erro}') from erro

        return ResultadoBackup(
            sucesso=True, nome=nome, caminho=final,
            tamanho_bytes=os.path.getsize(final), sha256=sha256,
            integridade='ok', integridade_detalhe='ok', tabelas=tabelas,
            duracao_ms=int((time.monotonic() - inicio) * 1000))


def testar_restauro(caminho: str, sha256: str = None,
                    tabelas_esperadas=None,
                    dir_temporario: str = None) -> ResultadoRestauro:
    """Abre uma cópia do backup numa BD temporária e valida-a.

    Nunca toca na BD funcional nem no backup original. O diretório temporário
    é sempre removido, mesmo em caso de falha.
    """
    if not os.path.isfile(caminho):
        return ResultadoRestauro(False, f'Backup não existe: {caminho}')
    if sha256 and not verificar_sha256(caminho, sha256):
        return ResultadoRestauro(False, 'SHA-256 do backup não corresponde.')

    try:
        base = tempfile.mkdtemp(prefix='pipe-restauro-',
                                dir=dir_temporario)
    except OSError as erro:
        return ResultadoRestauro(
            False, f'Não foi possível criar área temporária: {erro}')

    try:
        alvo = os.path.join(base, 'restaurado.db')
        shutil.copy2(caminho, alvo)
        ok, detalhe, tabelas = _integridade(alvo)
        if not ok:
            return ResultadoRestauro(
                False, f'Restauro inválido: {detalhe}', tabelas)
        if not tabelas:
            return ResultadoRestauro(
                False, 'Restauro sem tabelas de utilizador.', tabelas)
        if tabelas_esperadas:
            faltam = sorted(set(tabelas_esperadas) - set(tabelas))
            if faltam:
                return ResultadoRestauro(
                    False, 'Tabelas em falta no restauro: '
                    + ', '.join(faltam), tabelas)
        return ResultadoRestauro(
            True, f'Restauro verificado ({len(tabelas)} tabelas).', tabelas)
    except OSError as erro:
        return ResultadoRestauro(
            False, f'Falha no teste de restauro: {erro}')
    finally:
        shutil.rmtree(base, ignore_errors=True)


def executar_backup(origem: str = None, destino_dir: str = None,
                    testar_restauro_: bool = True,
                    agora: datetime = None, prefixo: str = 'pipe') -> ResultadoBackup:
    """Cria o backup, verifica integridade/SHA e testa o restauro."""
    inicio = time.monotonic()
    resultado = criar_backup(origem=origem, destino_dir=destino_dir,
                             agora=agora, prefixo=prefixo)
    if testar_restauro_:
        restauro = testar_restauro(
            resultado.caminho, sha256=resultado.sha256,
            tabelas_esperadas=resultado.tabelas)
        resultado.restauro = 'ok' if restauro.ok else 'falha'
        resultado.restauro_detalhe = restauro.detalhe
        if not restauro.ok:
            resultado.sucesso = False
    resultado.duracao_ms = int((time.monotonic() - inicio) * 1000)
    return resultado


def verificar_existente(caminho: str, sha256: str = None,
                        tabelas_esperadas=None,
                        testar_restauro_: bool = False,
                        dir_temporario: str = None) -> ResultadoBackup:
    """Re-verifica um backup existente sem o alterar."""
    inicio = time.monotonic()
    nome = os.path.basename(caminho)
    if not os.path.isfile(caminho):
        return ResultadoBackup(
            sucesso=False, nome=nome, caminho=caminho,
            integridade='falha', integridade_detalhe='backup não existe',
            erro='backup não existe')

    resultado = ResultadoBackup(
        sucesso=True, nome=nome, caminho=caminho,
        tamanho_bytes=os.path.getsize(caminho), sha256=sha256)
    erros = []
    if sha256 and not verificar_sha256(caminho, sha256):
        erros.append('SHA-256 do backup não corresponde (ficheiro alterado)')
    ok, detalhe, tabelas = _integridade(caminho)
    resultado.integridade = 'ok' if ok else 'falha'
    resultado.integridade_detalhe = detalhe
    resultado.tabelas = tabelas
    if not ok:
        erros.append(detalhe)
    if erros:
        resultado.sucesso = False
        resultado.erro = '; '.join(erros)

    if testar_restauro_:
        restauro = testar_restauro(
            caminho, sha256=sha256,
            tabelas_esperadas=tabelas_esperadas or resultado.tabelas,
            dir_temporario=dir_temporario)
        resultado.restauro = 'ok' if restauro.ok else 'falha'
        resultado.restauro_detalhe = restauro.detalhe
        if not restauro.ok:
            resultado.sucesso = False
            resultado.erro = resultado.erro or restauro.detalhe

    resultado.duracao_ms = int((time.monotonic() - inicio) * 1000)
    return resultado


# ── Retenção ──────────────────────────────────────────────────────────────

def _mes_menos(ano: int, mes: int, quantidade: int) -> tuple:
    total = (ano * 12) + (mes - 1) - quantidade
    return total // 12, (total % 12) + 1


def _data_local(momento: datetime) -> date:
    return _agora_utc(momento).astimezone(FUSO).date()


def _janelas(agora, limites) -> tuple:
    hoje = _data_local(agora)
    corte_diario = hoje - timedelta(days=limites.diarios - 1)
    semana_atual = hoje - timedelta(days=hoje.weekday())
    corte_semanal = semana_atual - timedelta(weeks=limites.semanas - 1)
    corte_mensal = _mes_menos(hoje.year, hoje.month, limites.meses - 1)
    return corte_diario, corte_semanal, corte_mensal


def _seleccionar_manter(registos, agora, limites) -> set:
    """Um representante por dia/semana/mês, em janelas independentes."""
    corte_diario, corte_semanal, corte_mensal = _janelas(agora, limites)
    escolhidos = {}
    for registo in registos:          # ordenados do mais recente para o antigo
        local = _data_local(registo.criado_em)
        chaves = []
        if local >= corte_diario:
            chaves.append(('d', local))
        semana = local - timedelta(days=local.weekday())
        if semana >= corte_semanal:
            chaves.append(('s', semana))
        if (local.year, local.month) >= corte_mensal:
            chaves.append(('m', (local.year, local.month)))
        for chave in chaves:
            escolhidos.setdefault(chave, registo.nome)
    # O backup mais recente é sempre preservado, mesmo fora das janelas.
    escolhidos[('recente',)] = registos[0].nome
    return set(escolhidos.values())


def _motivo(registo, agora, limites) -> str:
    corte_diario, corte_semanal, corte_mensal = _janelas(agora, limites)
    local = _data_local(registo.criado_em)
    if local >= corte_diario:
        return f'backup diário de {local.isoformat()}'
    semana = local - timedelta(days=local.weekday())
    if semana >= corte_semanal:
        return f'backup semanal da semana de {semana.isoformat()}'
    if (local.year, local.month) >= corte_mensal:
        return f'backup mensal de {local.year}-{local.month:02d}'
    return 'fora das janelas de retenção'


def aplicar_retencao(destino_dir: str = None, registos=None,
                     limites: LimitesRetencao = None, dry_run: bool = False,
                     agora: datetime = None) -> PlanoRetencao:
    """Aplica a política GFS apenas a backups válidos e registados.

    `registos` são os metadados lidos de `tasks.db`; o serviço não acede à BD
    para se manter reutilizável e testável. Ficheiros sem registo, inválidos,
    com SHA divergente ou em falta nunca são eliminados.
    """
    destino_dir = os.path.abspath(destino_dir or destino_padrao())
    limites = limites or limites_padrao()
    agora = _agora_utc(agora)
    plano = PlanoRetencao(dry_run=dry_run)

    if not os.path.isdir(destino_dir):
        plano.erros.append(f'Diretório de backups não existe: {destino_dir}')
        return plano

    registos = list(registos or [])
    por_nome = {r.nome: r for r in registos}
    todos = set(os.listdir(destino_dir)) - {NOME_LOCK}
    presentes = {nome for nome in todos if nome_valido(nome)}
    externos = todos - presentes

    for nome in sorted(set(por_nome) - presentes):
        plano.ignorados.append(MovimentoRetencao(
            nome, 'registo sem ficheiro correspondente'))
    for nome in sorted(presentes - set(por_nome)):
        plano.ignorados.append(MovimentoRetencao(
            nome, 'ficheiro sem registo no sistema de backups'))
    for nome in sorted(externos):
        plano.ignorados.append(MovimentoRetencao(
            nome, 'ficheiro fora do padrão do sistema de backups'))

    validos = []
    for registo in registos:
        if registo.nome not in presentes:
            continue
        if not registo.valido:
            plano.ignorados.append(MovimentoRetencao(
                registo.nome, 'backup marcado como inválido'))
            continue
        validos.append(registo)

    if not validos:
        return plano
    if len(validos) == 1:
        plano.manter.append(MovimentoRetencao(
            validos[0].nome, 'único backup válido disponível'))
        return plano

    validos.sort(key=lambda r: _agora_utc(r.criado_em), reverse=True)
    manter = _seleccionar_manter(validos, agora, limites)

    for registo in validos:
        caminho = os.path.join(destino_dir, registo.nome)
        if registo.nome in manter:
            plano.manter.append(MovimentoRetencao(
                registo.nome, _motivo(registo, agora, limites)))
            continue

        if not verificar_sha256(caminho, registo.sha256):
            plano.ignorados.append(MovimentoRetencao(
                registo.nome, 'SHA-256 divergente; ficheiro preservado'))
            continue

        motivo = _motivo(registo, agora, limites)
        if dry_run:
            plano.eliminar.append(MovimentoRetencao(registo.nome, motivo))
            continue
        try:
            os.remove(caminho)
            plano.eliminar.append(MovimentoRetencao(registo.nome, motivo))
            plano.eliminados.append(registo.nome)
            logger.info('Backup eliminado pela retenção: %s (%s)',
                        registo.nome, motivo)
        except OSError as erro:
            plano.erros.append(
                f'{registo.nome}: {type(erro).__name__}: {erro}')
            logger.warning('Falha ao eliminar backup %s', registo.nome,
                           exc_info=True)

    return plano
