"""将 knowledge_search_center_prod.kg_medicine_detail 向量化导入 Milvus。

策略：「一药一向量」（约 3.1 万条，非 106 万属性行全量向量化）。
- 语义文本：通用名 + 商品名/别名 + 药品分类 + 简介 + 适应病症 + 用法要点；
- 鉴别/检查/含量测定等药学检验段不入向量（患者咨询不查，只增噪声）；
- 回答内容仍以 MySQL 回表为准，向量只负责"找到是哪个药"。

流程（幂等，可重复执行）：
1. 分页扫描 kg_medicine_detail，按 entity_id 聚合药品档案；
2. bge-small-zh 批量嵌入（512 维，COSINE）；
3. upsert 到 Milvus 集合 medicine_kb（主键 entity_id，重复执行即覆盖）。

用法：backend/.venv/bin/python scripts/sync_medicine_kb.py
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.medicine.sync import get_sync_status, rebuild_medicine_vectors


async def main() -> None:
    result = await rebuild_medicine_vectors()
    print("-" * 60)
    if result.get("ok"):
        print(f"[完成] 写入 {result.get('written')} 条药品向量，"
              f"用时 {result.get('elapsed_seconds')}s")
    else:
        print(f"[失败] {result.get('error') or result.get('reason')}")
    status = get_sync_status()
    print(f"Milvus medicine_kb 当前实体数：{status['milvus_total']}")
    if not result.get("ok"):
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
