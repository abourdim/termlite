"""
TermLite v4 — Collaborative Annotations
Sticky notes on scan results, timeline events, metrics.
"""
import time
from backend.store import JsonStore

_annotations = JsonStore("annotations")


def add_annotation(target_type: str, target_id: str, text: str,
                    author: str = "admin", tags: list[str] = None) -> dict:
    return _annotations.add({
        "target_type": target_type,  # scan, timeline, metric, host
        "target_id": target_id,
        "text": text,
        "author": author,
        "tags": tags or [],
        "pinned": False,
    })


def get_annotations(target_type: str = "", target_id: str = "", search: str = "") -> list[dict]:
    all_a = _annotations.all()
    if target_type:
        all_a = [a for a in all_a if a.get("target_type") == target_type]
    if target_id:
        all_a = [a for a in all_a if a.get("target_id") == target_id]
    if search:
        s = search.lower()
        all_a = [a for a in all_a if s in a.get("text", "").lower() or s in " ".join(a.get("tags", [])).lower()]
    return all_a


def update_annotation(ann_id: int, text: str = None, pinned: bool = None, tags: list[str] = None) -> bool:
    updates = {}
    if text is not None:
        updates["text"] = text
    if pinned is not None:
        updates["pinned"] = pinned
    if tags is not None:
        updates["tags"] = tags
    return _annotations.update(ann_id, updates)


def delete_annotation(ann_id: int) -> bool:
    return _annotations.delete(ann_id)
