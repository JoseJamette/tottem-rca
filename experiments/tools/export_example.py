"""Exporta un ejemplo real y completo de entrada y salida del LLM (para 4.2.5 de la memoria).

Uso:
    python experiments/tools/export_example.py E2-01 --rep 1 [--out experiments/examples]

Crea experiments/examples/<id>-rep<N>/ con:
  system_prompt.txt   mensaje de sistema exacto
  user_prompt.txt     arquitectura + línea temporal exactas enviadas al modelo
  output_schema.json  esquema JSON con el que Ollama restringe la decodificación
  request.json        cuerpo de la petición a /api/chat (reconstruido de los parámetros guardados)
  raw_output.json     salida bruta del modelo
  validation.json     resultado del validador, uso de tokens y duración
  timeline.json       línea temporal (contrato C4) de la que sale user_prompt.txt
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("incident")
    ap.add_argument("--rep", type=int, default=1)
    ap.add_argument("--group", default="ollama__qwen3-8b")
    ap.add_argument("--out", type=Path, default=REPO / "experiments" / "examples")
    args = ap.parse_args()

    run_dir = REPO / "experiments" / "runs" / args.incident
    [run_file] = sorted((run_dir / args.group).glob(f"rep-{args.rep:02d}-*.json"))
    run = json.loads(run_file.read_text(encoding="utf-8"))
    out = args.out / f"{args.incident}-rep{args.rep}"
    out.mkdir(parents=True, exist_ok=True)

    def write(name: str, text: str) -> None:
        (out / name).write_text(text, encoding="utf-8", newline="\n")

    p = run["provider_params"]
    request = {
        "model": p["model"],
        "messages": [{"role": "system", "content": "<system_prompt.txt>"},
                     {"role": "user", "content": "<user_prompt.txt>"}],
        "format": "<output_schema.json>",
        "stream": False,
        "think": p.get("think", False),
        "options": {"temperature": p["temperature"], "seed": p["seed"], "num_ctx": p["num_ctx"],
                    "num_predict": p["num_predict"]},
    }
    write("system_prompt.txt", run["system_prompt"])
    write("user_prompt.txt", run["user_prompt"])
    write("output_schema.json", json.dumps(run["output_schema"], indent=2, ensure_ascii=False))
    write("request.json", json.dumps(request, indent=2, ensure_ascii=False))
    raw = run["raw_output"] or ""
    try:
        raw = json.dumps(json.loads(raw), indent=2, ensure_ascii=False)
    except ValueError:
        pass
    write("raw_output.json", raw)
    write("validation.json", json.dumps({
        "run_id": run["run_id"], "source_file": str(run_file.relative_to(REPO)).replace("\\", "/"),
        "provider": run["provider"], "model": run["model"], "digest": p.get("digest"),
        "prompt_version": run["prompt_version"], "prompt_sha256": run["prompt_sha256"],
        "validation": run["validation"], "usage": run["usage"], "stop_reason": run["stop_reason"],
        "timeline_stats": run["timeline_stats"]}, indent=2, ensure_ascii=False))
    shutil.copy(run_dir / "timeline.json", out / "timeline.json")
    print("ejemplo exportado en", out)


if __name__ == "__main__":
    main()
