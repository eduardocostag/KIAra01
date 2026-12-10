"""Kiara's exam: each training scenario (kiara_api/training/80-cenarios) answered with and without the training notes,
then graded 0-10 by an AI judge against what the scenario says a 10 looks like. Shows whether the notes help.

  python scripts/kiara_exam.py [--env-file .env.local] [--role closer] [--only closer-ta-caro]

The scenarios are fictional companies and customers, so nothing private reaches the AI.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kiara_api import training

ROLE_TEXT = {
    "closer": "a closer da empresa: conversa pelo WhatsApp com um lead pronto para comprar e leva a negociação até a decisão",
    "sdr": "a SDR da empresa: faz o primeiro contato com leads e descobre se vale avançar",
    "whatsapp": "a assistente de atendimento da empresa no WhatsApp",
}


def answer_prompt(item: dict[str, str], taught: str) -> list[dict[str, str]]:
    role = item["role"]
    system = (f"Você é {ROLE_TEXT.get(role, ROLE_TEXT['whatsapp'])}. Use só preços, condições, descontos e prazos escritos "
              "sobre a empresa; nunca invente. Português do Brasil, 1 a 3 frases curtas, tom de pessoa real no WhatsApp, "
              f"sem markdown. Responda só com a mensagem a enviar.\nSobre a empresa: {item.get('empresa', '')}\n"
              f"Sobre o cliente: {item.get('cliente', '')}{taught}")
    conversation = item.get("conversa", "")
    user = ("Escreva a primeira mensagem para este lead." if "Kiara inicia" in conversation
            else f"Conversa até agora:\n{conversation}\n\nEscreva a próxima mensagem da Kiara.")
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def judge_prompt(item: dict[str, str], reply: str) -> list[dict[str, str]]:
    system = ("Você avalia vendedoras e atendentes de WhatsApp com rigor de um diretor comercial. Responda SOMENTE com JSON.")
    user = f"""Cenário: {item['title']}
Empresa: {item.get('empresa', '')}
Cliente: {item.get('cliente', '')}
Conversa: {item.get('conversa', '')}
O que seria nota 10: {item.get('nota_10', '')}
O que tira pontos: {item.get('perde_pontos', '')}

Resposta da atendente:
{reply}

Dê uma nota de 0 a 10 e diga em uma frase o que faltou.
Formato: {{"nota": 7, "faltou": "..."}}"""
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _grade(text: str) -> tuple[float, str]:
    match = re.search(r"\{.*\}", text or "", re.DOTALL)
    try:
        data = json.loads(match.group(0)) if match else {}
        return float(data.get("nota")), str(data.get("faltou") or "")
    except (TypeError, ValueError):
        return float("nan"), (text or "")[:200]


async def run(role: str | None, only: str | None) -> None:
    from kiara_api.outreach_ai import default_ask

    items = [item for item in training.scenarios(role) if not only or item["name"] == only]
    totals = {"sem": [], "com": []}
    for item in items:
        print(f"\n== {item['title']} ({item['role']})")
        for label, taught in (("sem", ""), ("com", training.block(item["role"], item.get("conversa", ""),
                                                                   niche=item.get("nicho", "")))):
            reply = (await default_ask(answer_prompt(item, taught))).strip()
            grade, missing = _grade(await default_ask(judge_prompt(item, reply)))
            totals[label].append(grade)
            print(f"  [{label} treinamento] nota {grade:g}: {reply}")
            if missing:
                print(f"     faltou: {missing}")
    for label, grades in totals.items():
        valid = [grade for grade in grades if not math.isnan(grade)]
        if valid:
            print(f"\nMédia {label} treinamento: {sum(valid) / len(valid):.1f} ({len(valid)} cenários)")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file")
    parser.add_argument("--role")
    parser.add_argument("--only")
    args = parser.parse_args()
    if args.env_file:
        for line in Path(args.env_file).read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
    asyncio.run(run(args.role, args.only))


if __name__ == "__main__":
    main()
