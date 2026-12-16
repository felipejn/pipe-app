# Relatório da Etapa 3A — Construção de Imagens Docker (PIPE — Inventário)

**Data/hora da operação:** 2026-12-13T03:45:00Z (UTC) (aproximado)
**Nota:** Nenhum contentor foi iniciado nem recriado, nenhuma migration executada, nenhuma base de dados alterada, nenhuma imagem ou backup eliminado, nenhum commit ou push feito.

---

## 1. Confirmação do commit

| Item | Valor |
|------|-------|
| Repositório | `/home/felipejn/pipe` |
| Branch | `main` |
| Commit atual | `218c5d6 docs: atualiza documentação com a Etapa 6 do Inventário` |
| Hash completo | `218c5d680395e2e2c8ff27f9a60590a969fd4579` |
| Commit esperado | `218c5d680395e2e2c8ff27f9a60590a969fd4579` |
| Confirmação | ✅ Igual |

---

## 2. Construção da imagem web

Comando: `docker build -t pipe:web .`

Resultado: construída com sucesso.

| Campo | Valor |
|-------|-------|
| Tag | `pipe:web` |
| ID completo | `sha256:6502912a628c6d78fe4bf0fa59176e14d134a8b3b6198b13dce0643edc10971e` |

---

## 3. Construção da imagem worker

Comando: `docker build -t pipe:worker .`

Resultado: construída com sucesso.

| Campo | Valor |
|-------|-------|
| Tag | `pipe:worker` |
| ID completo | `sha256:e11f74d70aebb5f65d498707d37b96ed31d70303f5aecf0cadc3fcba89267fcf` |

---

## 4. Confirmação de ambas as imagens

| Imagem | Tag | ID completo | Estado |
|--------|-----|-------------|--------|
| Web | `pipe:web` | `sha256:6502912a628c6d78fe4bf0fa59176e14d134a8b3b6198b13dce0643edc10971e` | ✅ Construída |
| Worker | `pipe:worker` | `sha256:e11f74d70aebb5f65d498707d37b96ed31d70303f5aecf0cadc3fcba89267fcf` | ✅ Construída |

---

## 5. Confirmação das tags de preservação

| Tag | ID completo | ID esperado | Confirmação |
|-----|-------------|-------------|-------------|
| `pipe:web-pre-deploy-etapa6` | `sha256:ef365de7fd573bed7bd28cce0ebd1523b3e3c48f9a06b37eb1f13da08049e645` | `sha256:ef365de7fd573bed7bd28cce0ebd1523b3e3c48f9a06b37eb1f13da08049e645` | ✅ Mantida |
| `pipe:worker-pre-deploy-etapa6` | `sha256:d2d8e8913864423af0888fbacee92d2aa2700f2a6595161638fb349b2484a0a8` | `sha256:d2d8e8913864423af0888fbacee92d2aa2700f2a6595161638fb349b2484a0a8` | ✅ Mantida |

---

## Estado final da Etapa 3A

| Item | Estado |
|------|--------|
| Commit verificado | `218c5d680395e2e2c8ff27f9a60590a969fd4579` ✅ |
| Imagem `pipe:web` construída | `sha256:6502912a...` ✅ |
| Imagem `pipe:worker` construída | `sha256:e11f74d7...` ✅ |
| Tags de preservação intactas | ✅ |
| Contentores iniciados/recriados | Não |
| Migrations executadas | Não |
| Bases de dados alteradas | Não |
| Imagens ou backups eliminados | Não |
| Commit ou push feito | Não |

---

**Aguardo a sua aprovação para avançar para a próxima etapa (reativação dos contentores com as novas imagens, aplicação da migration e validações).**