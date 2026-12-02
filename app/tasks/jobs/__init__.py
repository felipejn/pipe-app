"""Jobs de negócio registados no scheduler do PIPE."""
from app.tasks.jobs import (backup_bd, combustiveis, euromilhoes,
                            pipeline_manha)  # noqa: F401

TASK_MODULES = ('backup_bd', 'combustiveis', 'euromilhoes', 'pipeline_manha')
