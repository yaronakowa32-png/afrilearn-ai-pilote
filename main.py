import json
import math
import os
import re
import time
import uuid
from collections import defaultdict, deque
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

APP_NAME = "AfriLearn AI API"
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
GEMINI_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"

app = FastAPI(title=APP_NAME, version="0.3.0", description="API pédagogique du pilote AfriLearn AI.")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # À restreindre au domaine final avant un lancement public.
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)

# Limitation simple en mémoire pour limiter les appels accidentels pendant le pilote.
# Ce mécanisme devra être remplacé par un rate-limit partagé avant un déploiement public.
REQUESTS: dict[str, deque] = defaultdict(deque)
CHALLENGES: dict[str, dict[str, Any]] = {}

TOPICS = {
        "kinematics": {
        "name": "Cinématique du point — mouvement rectiligne uniforme",
        "variables": ["d", "v", "t"],
        "units": {"d": "m", "v": "m/s", "t": "s"},
        "formula": "d = v × t",
        "rules": {
            "d": lambda g: g["v"] * g["t"],
            "v": lambda g: g["d"] / g["t"],
            "t": lambda g: g["d"] / g["v"]
        },
        "description": "la distance d, la vitesse v et la durée t",
    },
    "ohm": {
        "name": "Conducteurs ohmiques — loi d'Ohm",
        "variables": ["U", "R", "I"],
        "units": {"U": "V", "R": "Ω", "I": "A"},
        "formula": "U = R × I",
        "rules": {"U": lambda g: g["R"] * g["I"], "R": lambda g: g["U"] / g["I"], "I": lambda g: g["U"] / g["R"]},
        "description": "la tension U, la résistance R et l'intensité I",
    },
    "power": {
        "name": "Puissance électrique",
        "variables": ["P", "U", "I"],
        "units": {"P": "W", "U": "V", "I": "A"},
        "formula": "P = U × I",
        "rules": {"P": lambda g: g["U"] * g["I"], "U": lambda g: g["P"] / g["I"], "I": lambda g: g["P"] / g["U"]},
        "description": "la puissance P, la tension U et l'intensité I",
    },
    "energy": {
        "name": "Énergie électrique",
        "variables": ["E", "P", "t"],
        "units": {"E": "J", "P": "W", "t": "s"},
        "formula": "E = P × t",
        "rules": {"E": lambda g: g["P"] * g["t"], "P": lambda g: g["E"] / g["t"], "t": lambda g: g["E"] / g["P"]},
        "description": "l'énergie E, la puissance P et la durée t",
    },
}

class GenerateRequest(BaseModel):
    chapter: str = Field(pattern="^(ohm|power|energy|kinematics)$")
    difficulty: str = Field(pattern="^(easy|medium|hard)$")
    count: int = Field(ge=1, le=5)

class CheckRequest(BaseModel):
    exercise_id: str = Field(min_length=20, max_length=80)
    answer: float


def limit_request(request: Request, bucket: str, max_calls: int, seconds: int = 60) -> None:
    ip = request.client.host if request.client else "unknown"
    key = f"{ip}:{bucket}"
    now = time.time()
    q = REQUESTS[key]
    while q and now - q[0] > seconds:
        q.popleft()
    if len(q) >= max_calls:
        raise HTTPException(status_code=429, detail="Trop de requêtes rapprochées. Réessaie dans une minute.")
    q.append(now)


def number_text(n: float) -> str:
    if abs(n - round(n)) < 1e-9:
        return str(int(round(n)))
    return f"{n:.2f}".rstrip("0").rstrip(".").replace(".", ",")



def formula_explanation(chapter: str, unknown: str, givens: dict[str, float], answer: float) -> str:
    info = TOPICS[chapter]

    labels = {
        "U": "tension",
        "R": "résistance",
        "I": "intensité",
        "P": "puissance",
        "E": "énergie",
        "t": "durée",
        "d": "distance",
        "v": "vitesse"
    }

    if chapter == "kinematics":
        if unknown == "d":
            expr = f"d = v × t = {number_text(givens['v'])} × {number_text(givens['t'])}"
        elif unknown == "v":
            expr = f"v = d ÷ t = {number_text(givens['d'])} ÷ {number_text(givens['t'])}"
        else:
            expr = f"t = d ÷ v = {number_text(givens['d'])} ÷ {number_text(givens['v'])}"

    elif chapter == "ohm":
        if unknown == "U":
            expr = f"U = R × I = {number_text(givens['R'])} × {number_text(givens['I'])}"
        elif unknown == "R":
            expr = f"R = U ÷ I = {number_text(givens['U'])} ÷ {number_text(givens['I'])}"
        else:
            expr = f"I = U ÷ R = {number_text(givens['U'])} ÷ {number_text(givens['R'])}"

    elif chapter == "power":
        if unknown == "P":
            expr = f"P = U × I = {number_text(givens['U'])} × {number_text(givens['I'])}"
        elif unknown == "U":
            expr = f"U = P ÷ I = {number_text(givens['P'])} ÷ {number_text(givens['I'])}"
        else:
            expr = f"I = P ÷ U = {number_text(givens['P'])} ÷ {number_text(givens['U'])}"

    else:
        if unknown == "E":
            expr = f"E = P × t = {number_text(givens['P'])} × {number_text(givens['t'])}"
        elif unknown == "P":
            expr = f"P = E ÷ t = {number_text(givens['E'])} ÷ {number_text(givens['t'])}"
        else:
            expr = f"t = E ÷ P = {number_text(givens['E'])} ÷ {number_text(givens['P'])}"

    return f"Formule à utiliser : {info['formula']}.\nPour isoler {unknown} ({labels[unknown]}), on obtient : {expr}.\nRésultat : {unknown} = {number_text(answer)} {info['units'][unknown]}."
    

def parse_model_json(text: str) -> Any:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE)
    return json.loads(text)



async def call_gemini(chapter: str, difficulty: str, count: int) -> list[dict[str, Any]]:
    if not GEMINI_API_KEY:
        raise HTTPException(status_code=503, detail="Le serveur n'a pas encore reçu sa clé GEMINI_API_KEY.")

    info = TOPICS[chapter]
    class_name = "Terminale D" if chapter == "kinematics" else "Troisième"

    level = {
        "easy": "facile, nombres simples et consignes courtes",
        "medium": "moyen, application directe et petite mise en contexte",
        "hard": "avancé, plusieurs étapes de raisonnement adaptées à la classe"
    }[difficulty]

    prompt = f'''Tu es un professeur de physique-chimie qui prépare des exercices en français pour des élèves de classe de {class_name} au Niger.
Sujet : {info['name']}.
Niveau : {level}.
Génère exactement {count} exercices différents.

Réponds uniquement par un tableau JSON valide, sans Markdown.
Chaque objet doit contenir :
- "question" : une consigne claire en français.
- "unknown" : une seule variable inconnue parmi {info['variables']}.
-"givens" : un objet contenant exactement les deux autres variables avec des nombres positifs.
Pour kinematics, utilise exclusivement les unités m, m/s et s dans la question et dans les données.
Ne mélange jamais km/h avec m/s, ni heures avec secondes.
- "hint" : un indice pédagogique bref.

Relation physique à utiliser : {info['formula']}.
Respecte les unités du chapitre.

Si le sujet est la cinématique (kinematics), respecte obligatoirement :
- distance en mètres (m),
- vitesse en mètres par seconde (m/s),
- durée en secondes (s).
Les valeurs numériques dans la question doivent correspondre exactement aux valeurs de givens.
N'utilise jamais km/h ou heures dans la question pour ce chapitre.
Les résultats doivent être positifs, exacts ou avec au plus deux décimales.
Ne génère pas de données négatives, nulles ou absurdes.'''

    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.7, "responseMimeType": "application/json"},
    }

    try:
        async with httpx.AsyncClient(timeout=50) as client:
            response = await client.post(
                GEMINI_URL,
                headers={
                    "x-goog-api-key": GEMINI_API_KEY,
                    "Content-Type": "application/json"
                },
                json=payload
            )

        if response.status_code >= 400:
            raise HTTPException(
                status_code=502,
                detail=f"Le service Gemini a répondu avec le code {response.status_code}. Vérifie le modèle et les quotas API."
            )

        body = response.json()
        parts = body.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        text = "".join(part.get("text", "") for part in parts)
        data = parse_model_json(text)

        if not isinstance(data, list):
            raise ValueError("La réponse du modèle n'est pas une liste JSON.")

        return data

    except HTTPException:
        raise
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, json.JSONDecodeError):
        raise HTTPException(
            status_code=502,
            detail="La génération n'a pas abouti. Réessaie ; le service IA peut être temporairement indisponible."
        )
        


def validate_and_prepare(chapter: str, raw: dict[str, Any]) -> dict[str, Any]:
    info = TOPICS[chapter]
    unknown = raw.get("unknown")
    givens_raw = raw.get("givens")
    question = str(raw.get("question", "")).strip()
    hint = str(raw.get("hint", "")).strip()
    if unknown not in info["variables"] or not isinstance(givens_raw, dict):
        raise ValueError("Variables invalides")
    expected_keys = set(info["variables"]) - {unknown}
    if set(givens_raw.keys()) != expected_keys:
        raise ValueError("Données manquantes ou en trop")
    givens: dict[str, float] = {}
    for key, value in givens_raw.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("Valeur non numérique")
        value = float(value)
        if not math.isfinite(value) or value <= 0 or value > 100000:
            raise ValueError("Valeur hors limites")
        givens[key] = value
    answer = float(info["rules"][unknown](givens))
    if not math.isfinite(answer) or answer <= 0 or answer > 100000:
        raise ValueError("Résultat hors limites")
    if not question or len(question) > 500 or len(hint) > 250:
        raise ValueError("Texte invalide")
    # Calcul indépendant côté serveur : on n'utilise jamais une réponse numérique fournie par le modèle.
    exercise_id = str(uuid.uuid4())
    explanation = formula_explanation(chapter, unknown, givens, answer)
    CHALLENGES[exercise_id] = {"answer": answer, "unit": info["units"][unknown], "explanation": explanation, "created": time.time()}
    
    return {
        "id": exercise_id,
        "question": question,
        "hint": hint,
        "unknown": unknown,
        "unknown_label": {
            "U": "Tension",
            "R": "Résistance",
            "I": "Intensité",
            "P": "Puissance",
            "E": "Énergie",
            "t": "Durée",
            "d": "Distance",
            "v": "Vitesse"
        }[unknown],
        "unit": info["units"][unknown],
        "givens": [
            {
                    if chapter == "kinematics":
        if key == "v":
            value = value * 1000 / 3600
        elif key == "t":
            value = value * 3600
        givens[key] = value
                "label": {
                    "U": "Tension",
                    "R": "Résistance",
                    "I": "Intensité",
                    "P": "Puissance",
                    "E": "Énergie",
                    "t": "Durée",
                    "d": "Distance",
                    "v": "Vitesse"
                }[key],
                "value": number_text(value),
                "unit": info["units"][key]
            }
            for key, value in givens.items()
        ],
    }
    

@app.get("/")
def root():
    return {"service": APP_NAME, "status": "ok", "model": GEMINI_MODEL, "api_key_configured": bool(GEMINI_API_KEY)}

@app.get("/health")
def health():
    return {"ok": True, "model": GEMINI_MODEL, "api_key_configured": bool(GEMINI_API_KEY)}

@app.post("/api/generate")
async def generate(payload: GenerateRequest, request: Request):
    limit_request(request, "generate", 10)
    raw_items = await call_gemini(payload.chapter, payload.difficulty, payload.count)
    if len(raw_items) != payload.count:
        raise HTTPException(status_code=502, detail="Le modèle n'a pas fourni le nombre d'exercices demandé. Réessaie.")
    try:
        exercises = [validate_and_prepare(payload.chapter, item) for item in raw_items]
    except (ValueError, KeyError, TypeError, ZeroDivisionError):
        raise HTTPException(status_code=502, detail="Les données générées n'étaient pas cohérentes. Relance la génération.")
    return {"chapter": TOPICS[payload.chapter]["name"], "exercises": exercises}

@app.post("/api/check")
def check(payload: CheckRequest, request: Request):
    limit_request(request, "check", 60)
    item = CHALLENGES.get(payload.exercise_id)
    if not item or time.time() - item["created"] > 3600:
        CHALLENGES.pop(payload.exercise_id, None)
        raise HTTPException(status_code=404, detail="Cet exercice a expiré. Génère une nouvelle séance.")
    expected = item["answer"]
    ok = abs(float(payload.answer) - expected) <= max(0.01, abs(expected) * 0.001)
    return {"correct": ok, "expected_answer": number_text(expected), "unit": item["unit"], "explanation": item["explanation"]}
