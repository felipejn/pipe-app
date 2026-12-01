"""Job agendado para actualização dos preços de combustíveis."""
from app.tasks import semanal, task


@task(id='combustiveis', nome='Combustíveis',
      descricao='Actualiza os preços às terças-feiras; preserva o estado e a deduplicação do serviço.',
      categoria='negocio', agendamento=semanal(['ter'], 7), timeout_s=600,
      tentativas_max=1)
def executar_combustiveis():
    from app.combustiveis.services import atualizar_precos_se_necessario
    resultado = atualizar_precos_se_necessario(forcar=False)
    if resultado.get('executado') and not resultado.get('sucesso'):
        raise RuntimeError(resultado.get('erro') or 'Falha na recolha de combustíveis.')
    return ('recolha concluída' if resultado.get('executado')
            else 'recolha ignorada pelas condições do serviço')
