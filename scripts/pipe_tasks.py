"""
pipe_tasks.py — Única scheduled task do PIPE no PythonAnywhere.

Corre 1x por dia. Cada módulo é independente — um erro não interrompe os restantes.

Configuração no PA:
  Comando: python /home/felipejn/pipe-app/scripts/pipe_tasks.py
  Hora:    07:00

Módulos activos:
  Euromilhões — verifica resultados às terças e sextas
  Combustíveis → Resumo Diário → Tarefas → Calendário
"""

import sys
import os
import argparse
import logging
from datetime import date, datetime, timedelta

# Consola Windows (cp1252) não suporta os caracteres de caixa ═/╔/╗/╚/╝
# nem emojis — força UTF-8 com substituição segura para não rebentar.
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    except Exception:
        pass
if hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    except Exception:
        pass

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app import create_app, db


def _descrever(resultado, canal='telegram'):
    """Traduz o resultado de um canal numa linha legível para o log da task.

    `None` e `False` não dizem o mesmo: None é canal não activo ou sem
    contacto; False é o canal a correr e a falhar — e nesse caso o motivo
    está no canal (ex.: «HTTP 502 — …», «Erro de rede: …timed out»). Sem
    isto, o log da scheduled task mostrava apenas `telegram=False` e não
    havia forma de distinguir um timeout de um token revogado.
    """
    if resultado is None:
        return 'não activo'
    if resultado is True:
        return 'ok'
    from app.notifications import notification_service
    motivo = notification_service.ultimo_erro(canal) or 'motivo não detalhado'
    return f'FALHOU ({motivo})'


# ══════════════════════════════════════════════════════════════════════════════
# MÓDULO 1 — Euromilhões
# ══════════════════════════════════════════════════════════════════════════════

def tarefa_euromilhoes(hoje):
    if hoje.weekday() not in (1, 4):
        print(f'  [Euromilhões] Não é dia de sorteio — ignorado.')
        return

    print(f'  [Euromilhões] Dia de sorteio — a verificar...')

    from app.auth.models import User
    from app.euromilhoes.models import Jogo
    from app.euromilhoes import api as euro_api
    from app.notifications import notification_service

    def formatar_premio(p):
        if p == 0:         return '0 €'
        if p >= 1_000_000: return f'{p / 1_000_000:.1f}M €'
        if p >= 1_000:     return f'{p / 1_000:.0f}K €'
        return f'{p} €'

    def construir_mensagem(sorteio, resultados):
        nums  = '  '.join(str(n).zfill(2) for n in sorteio.get('numbers', []))
        ests  = '  '.join(str(e).zfill(2) for e in sorteio.get('stars', []))
        linhas = [f'Sorteio de {sorteio["date"]}', f'Números: {nums}', f'Estrelas: {ests}', '']
        total = 0
        for r in resultados:
            n_fmt = '  '.join(str(n).zfill(2) for n in r['numeros'])
            e_fmt = '  '.join(str(e).zfill(2) for e in r['estrelas'])
            linhas += [f'Jogo: {n_fmt}  ★ {e_fmt}',
                       f'Acertos: {r["n_ac"]} números  {r["e_ac"]} estrelas  — {formatar_premio(r["premio"])}', '']
            total += r['premio']
        linhas.append(f'Total ganho: {formatar_premio(total)}' if total > 0
                      else 'Desta vez não foi. Boa sorte no próximo sorteio!')
        return '\n'.join(linhas)

    try:
        todos = euro_api.obter_todos_sorteios()
    except Exception as e:
        print(f'  [Euromilhões] Erro na API: {e}')
        return

    hoje_str = hoje.strftime('%Y-%m-%d')
    sorteio  = next((s for s in todos if s['date'] == hoje_str), None)
    if not sorteio:
        print(f'  [Euromilhões] Sorteio de {hoje_str} ainda não disponível.')
        return

    print(f'  [Euromilhões] Sorteio: {sorteio["numbers"]} | {sorteio["stars"]}')
    notificados = 0

    for user in User.query.filter_by(activo=True).all():
        prefs = user.notificacao_prefs
        if not prefs or not prefs.notificar_resultados:
            continue
        if not prefs.telegram_activo and not prefs.email_activo:
            continue

        jogos = Jogo.query.filter_by(user_id=user.id, data_sorteio=hoje).all()
        if not jogos:
            continue

        resultados = []
        for j in jogos:
            n_ac, e_ac, premio = euro_api.verificar_acertos(
                j.get_numeros(), j.get_estrelas(), sorteio)
            resultados.append(dict(numeros=j.get_numeros(), estrelas=j.get_estrelas(),
                                   n_ac=n_ac, e_ac=e_ac, premio=premio))

        corpo = construir_mensagem(sorteio, resultados)
        res   = notification_service.send(
            user=user, type='resultado_euromilhoes',
            subject=f'Resultados Euromilhões — {hoje_str}', body=corpo,
            email_template='resultados_euromilhoes',
            email_context={'nome': user.nome_apresentacao, 'data': hoje_str,
                           'resultados': resultados})
        print(f'  [Euromilhões] {user.username}: '
              f'telegram={_descrever(res.get("telegram"), "telegram")}  '
              f'email={_descrever(res.get("email"), "email")}')
        notificados += 1

    print(f'  [Euromilhões] {notificados} utilizador(es) notificado(s).')


# ══════════════════════════════════════════════════════════════════════════════
# MÓDULO 2 — Tarefas
# Notificações DIÁRIAS: envia todos os dias enquanto a tarefa estiver em atraso.
# Usa o campo notificada_em (Date) — se for diferente de hoje, volta a notificar.
# ══════════════════════════════════════════════════════════════════════════════

def tarefa_tarefas(hoje, resumo_recebido=None):
    from app.tasks.jobs.notificacoes import tarefa_tarefas as executar
    return executar(hoje, resumo_recebido)



# ══════════════════════════════════════════════════════════════════════════════
# MÓDULO 3 — Combustíveis
# ══════════════════════════════════════════════════════════════════════════════

def tarefa_combustiveis(hoje):
    print(f'  [Combustíveis] A verificar necessidade de atualização...')

    from app.combustiveis import services

    resultado = services.atualizar_precos_se_necessario(forcar=False)

    if not resultado['executado']:
        motivo = ('já actualizado hoje' if hoje.weekday() == 1 else 'hoje não é terça-feira')
        print(f'  [Combustíveis] Actualização automática ignorada — {motivo}.')
        return

    if resultado['sucesso']:
        print(f'  [Combustíveis] {resultado["postos_verificados"]} posto(s) verificado(s), '
              f'{resultado["precos_novos"]} registo(s) novo(s); total na BD: {resultado["postos_na_bd"]}.')
    else:
        print(f'  [Combustíveis] Concluído com erros ({resultado["postos_verificados"]} postos '
              f'verificados): {resultado["erro"]}')


# ══════════════════════════════════════════════════════════════════════════════
# MÓDULO 4 — Calendário
# Lembretes de eventos: no dia ANTERIOR («Amanhã») e no PRÓPRIO DIA («Hoje»).
# O campo único notificado_em cobre os dois avisos: no dia D−1 grava D−1; no
# dia D (do evento), como notificado_em < D, volta a notificar e grava D.
# Eventos já iniciados à hora da task (não dia inteiro) são ignorados.
# ══════════════════════════════════════════════════════════════════════════════

def tarefa_calendario(hoje, resumo_recebido=None):
    from app.tasks.jobs.notificacoes import tarefa_calendario as executar
    return executar(hoje, resumo_recebido)



# ══════════════════════════════════════════════════════════════════════════════
# ADICIONAR NOVOS MÓDULOS AQUI
# ══════════════════════════════════════════════════════════════════════════════

def executar_tarefas_diarias(hoje, apenas_resumo=False, simular_resumo=False):
    """Executa módulos isoladamente e devolve quem recebeu o resumo hoje."""
    from app.resumo_diario.services import enviar_resumos_diarios
    if apenas_resumo or simular_resumo:
        return enviar_resumos_diarios(hoje, simular=simular_resumo)

    # O sorteio mantém-se fora da sequência de combustíveis/resumo/avisos.
    for tarefa in (tarefa_euromilhoes, tarefa_combustiveis):
        try:
            tarefa(hoje)
        except Exception:
            logging.exception('Falha na tarefa agendada %s',
                              getattr(tarefa, '__name__', repr(tarefa)))
    try:
        recebidos = enviar_resumos_diarios(hoje)
    except Exception:
        logging.exception('Falha na tarefa agendada Resumo Diário')
        recebidos = set()
    for tarefa in (tarefa_tarefas, tarefa_calendario):
        try:
            tarefa(hoje, recebidos)
        except Exception:
            logging.exception('Falha na tarefa agendada %s',
                              getattr(tarefa, '__name__', repr(tarefa)))
    return recebidos

def validar_argumentos(simular_resumo, data):
    """Valida a combinação dos argumentos da linha de comandos.

    A regra de segurança: ``--data`` só é aceite em simulação, nunca num
    envio real, para o resumo não sair com a data errada nem gravar
    ``ultimo_envio`` com ela.

    Args:
        simular_resumo: valor de ``--simular-resumo``.
        data: valor de ``--data`` (string ISO ``AAAA-MM-DD`` ou None).

    Returns:
        datetime.date quando ``--data`` foi indicado; None caso contrário.

    Raises:
        ValueError: ``--data`` sem ``--simular-resumo`` ou data inválida.
    """
    if data and not simular_resumo:
        raise ValueError('--data só é permitido com --simular-resumo '
                         '(nunca num envio real).')
    if not data:
        return None
    try:
        return date.fromisoformat(data)
    except ValueError:
        raise ValueError(
            '--data tem de ser AAAA-MM-DD (ex.: 2026-10-13).') from None


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--so-resumo', action='store_true')
    parser.add_argument('--simular-resumo', action='store_true')
    parser.add_argument('--data', default=None,
                        help='Força a data (AAAA-MM-DD) em vez da data local. '
                             'Só é aceite com --simular-resumo.')
    argumentos = parser.parse_args()
    try:
        data_forcada = validar_argumentos(argumentos.simular_resumo,
                                          argumentos.data)
    except ValueError as erro:
        parser.error(str(erro))
    # A origem do texto (LLM/determinístico + modelo) é registada em INFO
    # pelo logger do Resumo Diário; sem handler o root só emite WARNING+ e
    # o log da task no PA não serviria para calibrar a taxa de fallback.
    _logger_resumo = logging.getLogger('app.resumo_diario')
    if not _logger_resumo.handlers:
        _tratador = logging.StreamHandler()
        _tratador.setFormatter(logging.Formatter('%(levelname)s %(message)s'))
        _logger_resumo.addHandler(_tratador)
    _logger_resumo.setLevel(logging.INFO)
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.dirname(__file__)), '.env'))
    app = create_app()
    from app.resumo_diario.services import obter_data_local
    hoje = data_forcada or obter_data_local()
    print(f'╔══ PIPE Tasks — {hoje} ══╗')
    with app.app_context():
        executar_tarefas_diarias(hoje, apenas_resumo=argumentos.so_resumo,
                                 simular_resumo=argumentos.simular_resumo)
    print(f'╚══ Fim ══╝')
