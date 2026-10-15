"""将 MySQL clin_disease 疾病知识向量化导入 Milvus（clin_disease_kb）。

幂等：主键 disease_code upsert，疾病知识修订后直接重跑。
用法：backend/.venv/bin/python scripts/sync_clinical_disease.py
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.clinical.sync import get_sync_status, rebuild_disease_vectors


async def main() -> None:
    result = await rebuild_disease_vectors()
    print("-" * 60)
    if result.get("ok"):
        print(f"[完成] 写入 {result.get('written')} 条疾病向量，"
              f"用时 {result.get('elapsed_seconds')}s")
    else:
        print(f"[失败] {result.get('error') or result.get('reason')}")
    print(f"clin_disease_kb 当前实体数：{get_sync_status()['milvus_total']}")
    if not result.get("ok"):
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
