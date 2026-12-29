"""Zero-config readers and framework adapters for benchmark evaluation logs.

Standard-library only. Supports plain CSV, JSONL/JSON records, Inspect AI logs,
lm-evaluation-harness sample logs, and SWE-bench evaluation reports.
Missing, error, or timeout outcomes are preserved as ungraded (score=None),
never silently converted to zero.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
from pathlib import Path
import re
import tempfile
from typing import Any
from urllib.parse import urlparse
from urllib.request import Request, urlopen
import zipfile


MISSING_TOKENS = {"", "none", "null", "na", "n/a", "nan", "missing", "ungraded", "error", "infra_error", "timeout"}
TRUE_TOKENS = {"1", "1.0", "true", "t", "yes", "y", "pass", "passed", "correct", "c", "resolved", "valid_pass"}
FALSE_TOKENS = {"0", "0.0", "false", "f", "no", "n", "fail", "failed", "incorrect", "i", "unresolved", "valid_fail"}

ALIASES = {
    "system": ("system", "system_id", "config_label", "agent_id", "model", "model_id", "model_name", "provider", "agent", "config", "config_id", "solver", "candidate", "run_name"),
    "item": ("item", "item_id", "capsule_id", "task", "task_id", "instance_id", "question_id", "problem_id", "doc_id", "sample_id", "trace_id", "id"),
    "score": ("score", "successful", "passed", "pass", "success", "resolved", "correct", "reward", "grade", "rating", "accuracy", "acc", "exact_match", "value"),
    "trial": ("trial", "trial_id", "rep_idx", "repeat", "repeat_id", "attempt", "attempt_id", "epoch", "run", "run_id", "seed", "sample"),
    "judge": ("judge", "grader", "evaluator", "rater", "judge_id", "grader_id", "scorer"),
    "output_sha256": ("output_sha256", "answer_sha256", "response_sha256", "completion_sha256", "hash", "digest"),
    "output_text": ("output", "answer", "response", "completion", "prediction", "model_output", "patch", "text"),
    "condition": ("condition", "split", "subset", "domain", "group", "category", "benchmark", "task_group"),
    "status": ("status", "state", "grade_status", "eval_status"),
    "submitted": ("submitted", "is_submitted", "delivered", "timely"),
    "steps": ("steps", "step", "turns", "num_steps", "iterations"),
    "cap": ("cap", "budget_cap", "max_steps", "limit"),
    "independent": ("independent", "launched_at_cap"),
    "cost_usd": ("cost_usd", "cost", "usd", "spend_usd", "price_usd"),
    "unresolved": ("unresolved", "is_unresolved"),
    "version": ("version", "release", "benchmark_version"),
    "wording_sha256": ("wording_sha256", "prompt_sha256", "question_sha256"),
    "reference_sha256": ("reference_sha256", "gold_sha256", "answer_key_sha256"),
    "options_sha256": ("options_sha256", "choices_sha256"),
    "environment_sha256": ("environment_sha256", "env_sha256", "docker_sha256"),
    "grader_sha256": ("grader_sha256", "rubric_sha256", "scorer_sha256"),
    "wording": ("wording", "prompt", "question", "problem_statement"),
    "reference": ("reference", "gold", "reference_answer", "target"),
    "options": ("options", "choices"),
    "environment": ("environment", "env", "image"),
    "grader": ("grader_spec", "rubric", "test_patch"),
}


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def parse_labeled_path(spec: str) -> tuple[str | None, str]:
    """Allow 'path', 'label=path', 'https://...', or 'label=https://...'."""
    if spec.startswith(("http://", "https://")):
        return None, spec
    if "=" in spec:
        label, raw_target = spec.split("=", 1)
        if raw_target.strip().startswith(("http://", "https://")):
            return (label.strip() or None), raw_target.strip()
        if not Path(spec).exists() and label.strip() and raw_target.strip():
            return label.strip(), raw_target.strip()
    return None, spec


def _fetch_if_url(target: str) -> tuple[Path, str]:
    """Download an explicit https:// URL to a temp file, or return local Path."""
    if target.startswith(("http://", "https://")):
        parsed = urlparse(target)
        suffix = Path(parsed.path).suffix or ".json"
        stem = Path(parsed.path).stem or "remote"
        req = Request(target, headers={"User-Agent": "EvalSkill/6.1"})
        with urlopen(req, timeout=30) as resp:
            data = resp.read()
        tmp = Path(tempfile.mkdtemp(prefix="evalskill-url-")) / f"{stem}{suffix}"
        tmp.write_bytes(data)
        return tmp, target
    p = Path(target)
    if not p.exists():
        raise FileNotFoundError(f"Input file not found: {p}")
    return p, p.name


def _norm_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")


def resolve_columns(headers: list[str], overrides: dict[str, str] | None = None) -> dict[str, str]:
    """Map canonical EvalSkill roles to actual column names."""
    overrides = overrides or {}
    exact = {h: h for h in headers}
    lowered = {h.strip().lower(): h for h in headers}
    normalized = {_norm_key(h): h for h in headers}
    mapping: dict[str, str] = {}
    for role, candidates in ALIASES.items():
        if role in overrides and overrides[role]:
            wanted = overrides[role]
            if wanted in exact:
                mapping[role] = wanted
                continue
            if wanted.lower() in lowered:
                mapping[role] = lowered[wanted.lower()]
                continue
            raise ValueError(f"Column override {role}={wanted!r} not found in headers: {headers}")
        for cand in candidates:
            if cand in lowered:
                mapping[role] = lowered[cand]
                break
            norm = _norm_key(cand)
            if norm in normalized:
                mapping[role] = normalized[norm]
                break
    return mapping


def parse_bool(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if value in (0, 1):
            return bool(value)
        return None
    token = str(value).strip().lower()
    if token in MISSING_TOKENS:
        return None
    if token in TRUE_TOKENS:
        return True
    if token in FALSE_TOKENS:
        return False
    raise ValueError(f"Cannot interpret {value!r} as boolean")


def parse_score(value: Any, status_raw: Any = None) -> tuple[float | int | None, str]:
    """Parse numeric or binary score while preserving explicit ungraded/error states."""
    status_token = "" if status_raw is None else str(status_raw).strip().lower()
    if status_token in {"ungraded", "error", "infra_error", "timeout", "missing", "skipped", "incomplete"}:
        return None, "ungraded"
    if value is None:
        return None, "ungraded"
    if isinstance(value, bool):
        return (1 if value else 0), "graded"
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            return None, "ungraded"
        if isinstance(value, float) and value.is_integer() and value in (0.0, 1.0):
            return int(value), "graded"
        return value, "graded"
    token = str(value).strip()
    low = token.lower()
    if low in MISSING_TOKENS:
        return None, "ungraded"
    if low in TRUE_TOKENS:
        return 1, "graded"
    if low in FALSE_TOKENS:
        return 0, "graded"
    try:
        num = float(token)
    except ValueError as exc:
        raise ValueError(f"Cannot parse score value {value!r}") from exc
    if not math.isfinite(num):
        return None, "ungraded"
    if num.is_integer() and num in (0.0, 1.0):
        return int(num), "graded"
    return num, "graded"


def _is_hex64(val: Any) -> bool:
    return isinstance(val, str) and bool(re.fullmatch(r"[0-9a-fA-F]{64}", val.strip()))


def _extract_output_hash(row: dict[str, Any], colmap: dict[str, str]) -> tuple[str | None, bool]:
    """Return (sha256_or_none, hashed_from_text)."""
    if "output_sha256" in colmap:
        raw = row.get(colmap["output_sha256"])
        if raw is not None and str(raw).strip().lower() not in MISSING_TOKENS:
            text = str(raw).strip()
            if _is_hex64(text):
                return text.lower(), False
            return sha256_text(text), True
    if "output_text" in colmap:
        raw = row.get(colmap["output_text"])
        if raw is not None and str(raw).strip() != "":
            return sha256_text(str(raw)), True
    return None, False


def detect_format(path: Path) -> str:
    """Detect evaluation log format from file extension and content."""
    suffix = path.suffix.lower()
    if suffix == ".eval" or (suffix == ".zip" and zipfile.is_zipfile(path)):
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as zf:
                names = set(zf.namelist())
                if "header.json" in names or any(n.startswith("samples/") and n.endswith(".json") for n in names):
                    return "inspect-eval"
    if suffix == ".csv":
        return "csv"
    if suffix == ".jsonl":
        first = _first_json_line(path)
        if isinstance(first, dict) and "doc_id" in first and any(k in first for k in ("resps", "filtered_resps", "exact_match", "acc", "acc_norm")):
            return "lm-eval"
        return "jsonl"
    if suffix == ".json":
        obj = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(obj, dict):
            if "samples" in obj and isinstance(obj["samples"], list) and ("eval" in obj or any(isinstance(s, dict) and "scores" in s for s in obj["samples"][:3])):
                return "inspect"
            if any(k in obj for k in ("resolved_ids", "unresolved_ids", "completed_ids", "error_ids")):
                return "swebench"
            if "resolved" in obj and isinstance(obj["resolved"], list) and any(k in obj for k in ("no_logs", "no_generation")):
                return "swebench-results"
            if _looks_like_promptfoo(obj):
                return "promptfoo"
            if "results" in obj and isinstance(obj["results"], dict) and "samples" in obj:
                return "lm-eval"
        if isinstance(obj, list):
            return "json"
    raise ValueError(f"Unsupported or unrecognized evaluation file format: {path}")


def _looks_like_promptfoo(obj: dict[str, Any]) -> bool:
    res = obj.get("results")
    items = None
    if isinstance(res, dict) and isinstance(res.get("results"), list):
        items = res["results"]
    elif isinstance(res, list):
        items = res
    elif isinstance(obj.get("outputs"), list):
        items = obj["outputs"]
    if not items:
        return False
    first = items[0]
    return isinstance(first, dict) and "provider" in first and any(
        k in first for k in ("promptIdx", "gradingResult", "success", "testIdx", "response")
    )


def _read_promptfoo(path: Path, label: str | None = None) -> list[dict[str, Any]]:
    """Read Promptfoo JSON output (results.results[] or flat results[]), preserving errors as ungraded."""
    obj = json.loads(path.read_text(encoding="utf-8"))
    res = obj.get("results")
    if isinstance(res, dict) and isinstance(res.get("results"), list):
        entries = res["results"]
    elif isinstance(res, list):
        entries = res
    else:
        entries = obj.get("outputs") or []

    condition = str((obj.get("config") or {}).get("description") or path.stem)
    seen: dict[tuple[str, str], int] = {}
    rows: list[dict[str, Any]] = []
    for idx, entry in enumerate(entries):
        prov = entry.get("provider")
        if isinstance(prov, dict):
            sys_name = label or str(prov.get("label") or prov.get("id") or "provider")
        else:
            sys_name = label or str(prov or "provider")
        tc = entry.get("testCase") if isinstance(entry.get("testCase"), dict) else {}
        if tc.get("description"):
            item = str(tc["description"])
        elif entry.get("testIdx") is not None:
            item = f"test_{entry['testIdx']}"
        elif entry.get("vars"):
            item = "vars_" + sha256_text(json.dumps(entry["vars"], sort_keys=True, ensure_ascii=False))[:10]
        else:
            item = f"case_{idx}"
        trial = str(seen.get((sys_name, item), 0))
        seen[(sys_name, item)] = seen.get((sys_name, item), 0) + 1

        resp_obj = entry.get("response")
        resp_text = ""
        if isinstance(resp_obj, dict) and resp_obj.get("output") is not None:
            resp_text = str(resp_obj["output"])
        elif isinstance(resp_obj, str):
            resp_text = resp_obj

        has_error = bool(entry.get("error")) or (isinstance(resp_obj, dict) and bool(resp_obj.get("error")))
        grading = entry.get("gradingResult") if isinstance(entry.get("gradingResult"), dict) else None
        if has_error:
            score_val, status = None, "ungraded"
        elif entry.get("success") is not None:
            score_val, status = (1 if bool(entry["success"]) else 0), "graded"
        elif grading is not None and grading.get("pass") is not None:
            score_val, status = (1 if bool(grading["pass"]) else 0), "graded"
        elif entry.get("score") is not None:
            score_val, status = parse_score(entry.get("score"))
        else:
            score_val, status = None, "ungraded"

        rows.append({
            "system": sys_name,
            "item": item,
            "trial": trial,
            "score": score_val,
            "status": status,
            "condition": condition,
            "output_sha256": sha256_text(resp_text) if resp_text else None,
        })
    return rows


def _read_inspect_eval_zip(path: Path, label: str | None = None, metric: str | None = None) -> list[dict[str, Any]]:
    """Read native Inspect AI .eval ZIP archives (header.json + samples/*.json)."""
    with zipfile.ZipFile(path) as zf:
        header = json.loads(zf.read("header.json").decode("utf-8")) if "header.json" in zf.namelist() else {}
        samples = []
        for name in sorted(zf.namelist()):
            if name.startswith("samples/") and name.endswith(".json"):
                samples.append(json.loads(zf.read(name).decode("utf-8")))
    return _extract_inspect_rows({"eval": header.get("eval") or {}, "samples": samples}, path.stem, label=label, metric=metric)


def _first_json_line(path: Path) -> Any:
    with path.open(encoding="utf-8-sig") as fh:
        for line in fh:
            line = line.strip()
            if line:
                return json.loads(line)
    return None


def _read_inspect_log(path: Path, label: str | None = None, metric: str | None = None) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return _extract_inspect_rows(data, path.stem, label=label, metric=metric)


def _extract_inspect_rows(data: dict[str, Any], stem: str, *, label: str | None = None, metric: str | None = None) -> list[dict[str, Any]]:
    eval_meta = data.get("eval") or {}
    system = label or str(eval_meta.get("model") or stem)
    condition = str(eval_meta.get("task") or "default")
    rows: list[dict[str, Any]] = []
    seen_counts: dict[str, int] = {}
    for idx, sample in enumerate(data.get("samples") or []):
        item = str(sample.get("id", idx))
        epoch = sample.get("epoch")
        if epoch is None:
            trial = str(seen_counts.get(item, 0))
            seen_counts[item] = seen_counts.get(item, 0) + 1
        else:
            trial = str(epoch)
        scores = sample.get("scores") or {}
        score_val: Any = None
        status = "graded"
        judge_name: str | None = None
        if sample.get("error"):
            score_val, status = None, "ungraded"
        elif isinstance(scores, dict) and scores:
            chosen_key = metric if (metric and metric in scores) else next(iter(scores))
            judge_name = str(chosen_key)
            entry = scores[chosen_key]
            raw_val = entry.get("value") if isinstance(entry, dict) else entry
            score_val, status = parse_score(raw_val)
        else:
            score_val, status = None, "ungraded"
        output_text = ""
        output_obj = sample.get("output")
        if isinstance(output_obj, dict) and output_obj.get("completion") is not None:
            output_text = str(output_obj["completion"])
        elif isinstance(sample.get("messages"), list) and sample["messages"]:
            last = sample["messages"][-1]
            if isinstance(last, dict) and last.get("content") is not None:
                output_text = str(last["content"])
        row: dict[str, Any] = {
            "system": system,
            "item": item,
            "trial": trial,
            "score": score_val,
            "status": status,
            "condition": condition,
            "output_sha256": sha256_text(output_text) if output_text else None,
        }
        if judge_name:
            row["judge"] = judge_name
        rows.append(row)
    return rows


def _read_swebench_report(path: Path, label: str | None = None) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    system = label or str(data.get("model_name_or_path") or data.get("run_id") or path.stem)
    condition = str(data.get("dataset_name") or data.get("split") or "swebench")
    resolved = {str(x) for x in data.get("resolved_ids", [])}
    unresolved = {str(x) for x in data.get("unresolved_ids", [])}
    empty_patch = {str(x) for x in data.get("empty_patch_ids", [])}
    error_ids = {str(x) for x in data.get("error_ids", [])}
    incomplete = {str(x) for x in data.get("incomplete_ids", [])} | {str(x) for x in data.get("timeout_ids", [])}
    submitted = {str(x) for x in data.get("submitted_ids", [])}
    all_ids = sorted(resolved | unresolved | empty_patch | error_ids | incomplete | submitted)
    rows: list[dict[str, Any]] = []
    for item in all_ids:
        if item in resolved:
            score, status = 1, "graded"
        elif item in error_ids or item in incomplete:
            score, status = None, "ungraded"
        elif item in unresolved or item in empty_patch:
            score, status = 0, "graded"
        else:
            score, status = None, "ungraded"
        rows.append({
            "system": system,
            "item": item,
            "trial": "0",
            "score": score,
            "status": status,
            "condition": condition,
        })
    return rows


def _read_lm_eval(path: Path, label: str | None = None, metric: str | None = None) -> list[dict[str, Any]]:
    system = label or path.stem
    raw_rows: list[dict[str, Any]] = []
    if path.suffix.lower() == ".jsonl":
        with path.open(encoding="utf-8-sig") as fh:
            for line in fh:
                if line.strip():
                    raw_rows.append(json.loads(line))
    else:
        obj = json.loads(path.read_text(encoding="utf-8"))
        samples = obj.get("samples", {})
        if isinstance(samples, dict):
            for task_name, entries in samples.items():
                for entry in entries:
                    raw_rows.append({**entry, "_task": task_name})
        elif isinstance(samples, list):
            raw_rows = samples

    metric_candidates = [metric] if metric else ["exact_match", "acc_norm", "acc", "pass@1", "score", "f1"]
    rows: list[dict[str, Any]] = []
    seen_counts: dict[str, int] = {}
    for idx, entry in enumerate(raw_rows):
        item = str(entry.get("doc_id", entry.get("id", idx)))
        condition = str(entry.get("_task") or entry.get("task") or "lm_eval")
        trial = str(seen_counts.get(item, 0))
        seen_counts[item] = seen_counts.get(item, 0) + 1
        chosen_metric = next((m for m in metric_candidates if m and m in entry), None)
        score_val, status = parse_score(entry.get(chosen_metric)) if chosen_metric else (None, "ungraded")
        resp = entry.get("filtered_resps") if "filtered_resps" in entry else entry.get("resps")
        resp_hash = sha256_text(json.dumps(resp, sort_keys=True, ensure_ascii=False)) if resp is not None else None
        rows.append({
            "system": str(entry.get("model") or entry.get("system") or system),
            "item": item,
            "trial": trial,
            "score": score_val,
            "status": status,
            "condition": condition,
            "output_sha256": resp_hash,
        })
    return rows


def _read_tabular(path: Path, fmt: str, label: str | None = None, overrides: dict[str, str] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if fmt == "csv":
        with path.open(newline="", encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            headers = list(reader.fieldnames or [])
            raw_rows = list(reader)
    elif fmt == "jsonl":
        raw_rows = []
        with path.open(encoding="utf-8-sig") as fh:
            for line in fh:
                if line.strip():
                    raw_rows.append(json.loads(line))
        headers = sorted({k for r in raw_rows if isinstance(r, dict) for k in r.keys()})
    else:
        raw_rows = json.loads(path.read_text(encoding="utf-8"))
        headers = sorted({k for r in raw_rows if isinstance(r, dict) for k in r.keys()})
    if not raw_rows:
        raise ValueError(f"Input file contains no rows: {path}")

    colmap = resolve_columns(headers, overrides)
    hashed_from_text = False
    rows: list[dict[str, Any]] = []
    for raw in raw_rows:
        rec: dict[str, Any] = dict(raw)
        if label:
            rec["_label"] = label
        if "system" in colmap and raw.get(colmap["system"]) not in (None, ""):
            rec["system"] = str(raw[colmap["system"]]).strip()
        elif label:
            rec["system"] = label
        if "item" in colmap and raw.get(colmap["item"]) not in (None, ""):
            rec["item"] = str(raw[colmap["item"]]).strip()
        if "judge" in colmap and raw.get(colmap["judge"]) not in (None, ""):
            rec["judge"] = str(raw[colmap["judge"]]).strip()
        if "trial" in colmap and raw.get(colmap["trial"]) not in (None, ""):
            rec["trial"] = str(raw[colmap["trial"]]).strip()
        if "condition" in colmap and raw.get(colmap["condition"]) not in (None, ""):
            rec["condition"] = str(raw[colmap["condition"]]).strip()
        if "version" in colmap and raw.get(colmap["version"]) not in (None, ""):
            rec["version"] = str(raw[colmap["version"]]).strip()
        if "score" in colmap:
            status_raw = raw.get(colmap["status"]) if "status" in colmap else None
            score_val, status = parse_score(raw.get(colmap["score"]), status_raw)
            rec["score"] = score_val
            rec["status"] = status
        out_hash, from_text = _extract_output_hash(raw, colmap)
        if out_hash is not None or "output_sha256" in colmap or "output_text" in colmap:
            rec["output_sha256"] = out_hash
            hashed_from_text = hashed_from_text or from_text
        if "submitted" in colmap:
            rec["submitted"] = parse_bool(raw.get(colmap["submitted"]))
        if "steps" in colmap:
            v = raw.get(colmap["steps"])
            rec["steps"] = None if (v is None or str(v).strip().lower() in MISSING_TOKENS) else int(float(v))
        if "cap" in colmap and raw.get(colmap["cap"]) not in (None, ""):
            rec["cap"] = int(float(raw[colmap["cap"]]))
        if "independent" in colmap:
            rec["independent"] = parse_bool(raw.get(colmap["independent"]))
        if "cost_usd" in colmap and raw.get(colmap["cost_usd"]) not in (None, ""):
            rec["cost_usd"] = float(raw[colmap["cost_usd"]])
        if "unresolved" in colmap:
            rec["unresolved"] = parse_bool(raw.get(colmap["unresolved"]))
        for field in ("wording", "reference", "options", "environment", "grader"):
            hash_role = f"{field}_sha256"
            if hash_role in colmap:
                raw_h = raw.get(colmap[hash_role])
                if raw_h is None or str(raw_h).strip().lower() in MISSING_TOKENS:
                    rec[hash_role] = None
                elif _is_hex64(raw_h):
                    rec[hash_role] = str(raw_h).strip().lower()
                else:
                    rec[hash_role] = sha256_text(str(raw_h))
            elif field in colmap:
                raw_v = raw.get(colmap[field])
                rec[hash_role] = None if raw_v is None else sha256_text(str(raw_v))
        rows.append(rec)
    meta = {
        "format": fmt,
        "columns": colmap,
        "hashed_from_text": hashed_from_text,
        "has_explicit_trial": "trial" in colmap,
    }
    return rows, meta


def _read_swebench_results_raw(path: Path, label: str | None = None, source_name: str = "") -> dict[str, Any]:
    """Read official SWE-bench/experiments results.json ({resolved, no_logs, no_generation})."""
    data = json.loads(path.read_text(encoding="utf-8"))
    inferred = label
    if not inferred:
        # Handle .../evaluation/lite/<submission_name>/results/results.json
        parts = [p for p in source_name.replace("\\", "/").split("/") if p]
        if len(parts) >= 3 and parts[-1] == "results.json" and parts[-2] == "results":
            inferred = parts[-3]
        else:
            inferred = path.stem
    condition = "swebench_lite" if "/lite/" in source_name.lower() else (
        "swebench_verified" if "/verified/" in source_name.lower() else "swebench"
    )
    return {
        "system": inferred,
        "condition": condition,
        "resolved": {str(x) for x in data.get("resolved", [])},
        "no_logs": {str(x) for x in data.get("no_logs", [])},
        "no_generation": {str(x) for x in data.get("no_generation", [])},
    }


def _materialize_swebench_results(entries: list[dict[str, Any]], total_tasks: int | None) -> list[dict[str, Any]]:
    union_ids = sorted(set().union(*(e["resolved"] | e["no_logs"] | e["no_generation"] for e in entries)))
    inferred_total = total_tasks
    if inferred_total is None:
        if any(e["condition"] == "swebench_lite" for e in entries):
            inferred_total = max(300, len(union_ids))
        elif any(e["condition"] == "swebench_verified" for e in entries):
            inferred_total = max(500, len(union_ids))
        else:
            inferred_total = len(union_ids)
    if inferred_total < len(union_ids):
        raise ValueError(f"--total-tasks ({inferred_total}) is smaller than observed unique tasks ({len(union_ids)}).")
    all_ids = list(union_ids) + [f"unresolved_shared_{i:04d}" for i in range(1, inferred_total - len(union_ids) + 1)]
    rows: list[dict[str, Any]] = []
    for e in entries:
        for item in all_ids:
            if item in e["resolved"]:
                score, status, note = 1, "graded", "resolved"
            elif item in e["no_logs"]:
                score, status, note = None, "ungraded", "no_logs"
            elif item in e["no_generation"]:
                score, status, note = 0, "graded", "no_generation"
            else:
                score, status, note = 0, "graded", "unresolved"
            rows.append({
                "system": e["system"],
                "item": item,
                "trial": "0",
                "score": score,
                "status": status,
                "condition": e["condition"],
                "_swebench_state": note,
            })
    return rows


def load_records(
    inputs: list[str | Path],
    *,
    fmt: str = "auto",
    metric: str | None = None,
    column_overrides: dict[str, str] | None = None,
    total_tasks: int | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Load one or more evaluation files (or explicit https:// URLs) into normalized records."""
    all_rows: list[dict[str, Any]] = []
    swebench_results_entries: list[dict[str, Any]] = []
    formats: list[str] = []
    hashed_from_text = False
    has_explicit_trial = False
    sources: list[str] = []
    raw_headers: list[str] = []
    for raw_spec in inputs:
        label, target = parse_labeled_path(str(raw_spec))
        path, source_name = _fetch_if_url(target)
        detected = detect_format(path) if fmt == "auto" else fmt
        formats.append(detected)
        sources.append(source_name)
        if detected == "inspect":
            rows = _read_inspect_log(path, label=label, metric=metric)
            has_explicit_trial = True
            hashed_from_text = True
            all_rows.extend(rows)
        elif detected == "inspect-eval":
            rows = _read_inspect_eval_zip(path, label=label, metric=metric)
            has_explicit_trial = True
            hashed_from_text = True
            all_rows.extend(rows)
        elif detected == "promptfoo":
            rows = _read_promptfoo(path, label=label)
            has_explicit_trial = True
            hashed_from_text = True
            all_rows.extend(rows)
        elif detected == "swebench":
            rows = _read_swebench_report(path, label=label)
            has_explicit_trial = True
            all_rows.extend(rows)
        elif detected == "swebench-results":
            swebench_results_entries.append(_read_swebench_results_raw(path, label=label, source_name=source_name))
            has_explicit_trial = True
        elif detected == "lm-eval":
            rows = _read_lm_eval(path, label=label, metric=metric)
            has_explicit_trial = True
            hashed_from_text = True
            all_rows.extend(rows)
        else:
            rows, meta = _read_tabular(path, detected, label=label, overrides=column_overrides)
            hashed_from_text = hashed_from_text or meta["hashed_from_text"]
            has_explicit_trial = has_explicit_trial or meta["has_explicit_trial"]
            if rows:
                raw_headers = sorted(set(raw_headers) | set(rows[0].keys()))
            all_rows.extend(rows)
    if swebench_results_entries:
        all_rows.extend(_materialize_swebench_results(swebench_results_entries, total_tasks))
    return all_rows, {
        "formats": sorted(set(formats)),
        "sources": sources,
        "hashed_from_text": hashed_from_text,
        "has_explicit_trial": has_explicit_trial,
        "raw_headers": raw_headers,
    }


def export_standard_csv(rows: list[dict[str, Any]], output_path: Path) -> Path:
    """Write normalized rows as a clean EvalSkill observations CSV."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["system", "item", "trial", "score", "status", "condition"]
    if any(r.get("judge") is not None for r in rows):
        fields.append("judge")
    if any(r.get("output_sha256") is not None for r in rows):
        fields.append("output_sha256")
    with output_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            out = {k: "" if row.get(k) is None else row.get(k) for k in fields}
            writer.writerow(out)
    return output_path
