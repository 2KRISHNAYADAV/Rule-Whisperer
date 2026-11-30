import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database.session import SessionLocal
from app.services.rag_service import RagService


def evaluate_dataset(dataset_path: Path | None = None, top_k: int = 5) -> dict:
    ds_file = dataset_path or (Path(__file__).resolve().parent / "rag_eval_dataset.json")
    ds = json.loads(ds_file.read_text(encoding="utf-8"))
    db = SessionLocal()
    try:
        rag = RagService()
        h1 = h3 = h5 = 0
        rr_sum = 0.0
        details = []
        for item in ds:
            res = rag.search(db, item["query"], top_k=top_k, min_score=0.0)
            rank = None
            for i, h in enumerate(res.hits, 1):
                if h.document_name == item["expected_document"] and h.page_number in item["relevant_pages"]:
                    rank = i
                    break
            if rank == 1:
                h1 += 1
            if rank and rank <= 3:
                h3 += 1
            if rank and rank <= 5:
                h5 += 1
            if rank:
                rr_sum += 1.0 / rank

            top = res.hits[0] if res.hits else None
            details.append(
                {
                    "id": item["id"],
                    "rank": rank,
                    "top_doc": top.document_name if top else None,
                    "top_page": top.page_number if top else None,
                    "top_score": top.score if top else None,
                }
            )
            print(
                f"{item['id']} | expected={item['expected_document']} p.{item['relevant_pages']} | "
                f"rank={rank} | top={top.document_name if top else 'NONE'} p.{top.page_number if top else '-'} ({top.score if top else 0})"
            )

        n = len(ds)
        metrics = {
            "total": n,
            "hit_at_1": round(h1 / n, 4),
            "hit_at_3": round(h3 / n, 4),
            "hit_at_5": round(h5 / n, 4),
            "mrr": round(rr_sum / n, 4),
            "counts": {"hit_at_1": h1, "hit_at_3": h3, "hit_at_5": h5},
        }
        print("METRICS:", json.dumps(metrics))
        return metrics
    finally:
        db.close()


if __name__ == "__main__":
    evaluate_dataset()
