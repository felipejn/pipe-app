#!/usr/bin/env python3
"""Backup consistente — falha se qualquer validação falhar."""
import sqlite3, hashlib, os, sys
from datetime import datetime

TS = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
DEST_DIR = "/opt/pipe/backups"
os.makedirs(DEST_DIR, exist_ok=True)

def backup_db(src_path, dst_name):
    if not os.path.exists(src_path):
        raise FileNotFoundError(f"Origem não existe: {src_path}")
    if os.path.getsize(src_path) == 0:
        raise ValueError(f"Origem vazia: {src_path}")
    dst_path = os.path.join(DEST_DIR, dst_name)
    src = sqlite3.connect(f"file:{src_path}?mode=ro", uri=True)
    dst = sqlite3.connect(dst_path)
    try:
        src.backup(dst)
    finally:
        dst.close(); src.close()
    if os.path.getsize(dst_path) == 0:
        raise ValueError(f"Backup vazio: {dst_path}")
    ro = sqlite3.connect(f"file:{dst_path}?mode=ro", uri=True)
    cur = ro.cursor()
    cur.execute("PRAGMA integrity_check")
    integrity = cur.fetchone()[0]
    ro.close()
    if integrity != "ok":
        raise RuntimeError(f"Integridade falhou: {integrity}")
    with open(dst_path, "rb") as f:
        sha256 = hashlib.sha256(f.read()).hexdigest()
    return {"file": dst_path, "size": os.path.getsize(dst_path), "integrity": integrity, "sha256": sha256}

def main():
    results = []
    for src, name in [
        ("/opt/pipe/instance/pipe.db", f"pipe-{TS}-pre-deploy.db"),
        ("/opt/pipe/instance/tasks.db", f"tasks-{TS}-pre-deploy.db"),
    ]:
        try:
            r = backup_db(src, name)
            results.append(r)
            print(f"✅ {r['file']}: {r['size']} bytes, integrity={r['integrity']}, sha256={r['sha256']}")
        except Exception as e:
            print(f"❌ FALHA em {src}: {e}", file=sys.stderr)
            return 1
    if len(results) != 2:
        print("❌ Nem todos os backups criados", file=sys.stderr)
        return 1
    print("=== BACKUP PRÉ-DEPLOY OK ===")
    return 0

if __name__ == "__main__":
    sys.exit(main())
