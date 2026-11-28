# AfriLearn AI — Pilote V3 (prototype connecté à Gemini)

Cette version sépare l'application web et le serveur IA : le navigateur appelle FastAPI ; FastAPI appelle Gemini. **La clé Gemini reste uniquement dans les variables secrètes du serveur.**

## Fichiers
- `index.html` : application mobile (à ouvrir localement ou à héberger en site statique).
- `main.py` : API FastAPI ; génération et correction.
- `requirements.txt` : dépendances Python.
- `render.yaml` : configuration de déploiement Render.

## Déploiement rapide du serveur
1. Créer un dépôt GitHub et y téléverser `main.py`, `requirements.txt` et `render.yaml`.
2. Créer une clé Gemini dans Google AI Studio : https://aistudio.google.com/app/apikey
3. Sur Render, choisir **New > Blueprint** et relier le dépôt (ou créer un Web Service avec les commandes de `render.yaml`).
4. Dans les variables d'environnement Render, ajouter `GEMINI_API_KEY` avec la clé créée dans AI Studio. Ne jamais la mettre dans `index.html`, GitHub ou un message public.
5. Le modèle par défaut est `gemini-3.5-flash-lite`. Tu peux changer la variable `GEMINI_MODEL` pour un modèle autorisé sur ton compte.
6. Après le déploiement, ouvrir `https://NOM-DU-SERVICE.onrender.com/health`. Il faut voir `"ok": true` et `"api_key_configured": true`.

## Connexion de l'application
1. Ouvrir `index.html` dans Chrome.
2. Dans le champ « Adresse du serveur IA », saisir l'URL Render, sans `/` final, par exemple `https://afrilearn-ai-api.onrender.com`.
3. Appuyer sur « Tester la connexion », puis « Générer avec l'IA ».

## Tester localement
```bash
python -m venv .venv
source .venv/bin/activate  # Windows : .venv\\Scripts\\activate
pip install -r requirements.txt
export GEMINI_API_KEY="ta-cle"  # PowerShell : $env:GEMINI_API_KEY="ta-cle"
uvicorn main:app --reload --port 8000
```
Puis saisir `http://127.0.0.1:8000` dans l'application. Sur un téléphone, cette URL n'atteint pas automatiquement le serveur de ton ordinateur ; utiliser l'URL Render pour le test à distance.

## Fonctionnement pédagogique
Le modèle propose la consigne et les données. **Le serveur recalcule lui-même la valeur attendue** à partir des relations U=R×I, P=U×I ou E=P×t. La correction numérique ne se fie donc pas à un résultat mathématique inventé par le modèle.

## Limites du prototype
- Le programme doit encore être relu par des enseignants et rapproché des documents officiels détaillés du Niger.
- Les exercices actifs sont conservés en mémoire du serveur pendant une heure ; ce n'est pas un historique d'élève.
- La limitation de requêtes en mémoire est une protection légère pour le pilote, pas une sécurité suffisante pour une diffusion publique.
- CORS est ouvert pour faciliter le test ; avant un lancement public, il faut restreindre les origines, ajouter une authentification adaptée, des quotas et une politique de confidentialité.
- Ne collecte pas encore de noms, numéros de téléphone ou autres données personnelles d'élèves.
- Le niveau gratuit de Render s'endort après une période sans activité et peut demander un délai de réveil.
