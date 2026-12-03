# 🎃 Codeagotchi — Your Code Keeps Me Alive!

Codeagotchi est un compagnon virtuel (un sorcier citrouille) qui vit sur ton bureau Windows. Sa survie dépend de ton activité de programmation : si tu codes, il est heureux et plein d'énergie ; si tu t'arrêtes, il dépérit.

![État heureux](assets/happy.png)

---

## ✨ Fonctionnalités

- **Compagnon de bureau toujours visible** — fenêtre transparente sans bordure, positionnable librement.
- **4 états animés** : heureux, énergique, malade, mort.
- **Détection intelligente** — surveille l'éditeur actif et l'activité clavier pour savoir si tu codes.
- **Bulles de dialogue** — le compagnon te parle selon son humeur.
- **Barres d'état** — énergie et faim affichées sous le personnage.
- **Sauvegarde automatique** — l'état du compagnon est conservé entre les sessions.
- **Choix des éditeurs surveillés** — VS Code, Kiro, PyCharm, IntelliJ, Sublime Text, et plus encore.

---

## 🖥️ Prérequis

- **Windows** (la détection de fenêtre active utilise l'API Windows)
- **Python 3.8+**
- **tkinter** (inclus avec Python sur Windows)

---

## 📦 Installation

1. Clone le dépôt :
   ```bash
   git clone https://github.com/ton-pseudo/codeagotchi.git
   cd codeagotchi
   ```

2. Installe les dépendances :
   ```bash
   pip install -r requirements.txt
   ```

---

## 🚀 Lancement

```bash
python codeagotchi.py
```

Une fenêtre de lancement s'ouvre. Sélectionne les éditeurs que tu utilises, puis clique sur **Commencer** : la fenêtre disparaît et le compagnon apparaît sur ton bureau.

---

## 🎮 Comment ça marche

| Situation | Effet sur le compagnon |
|---|---|
| Tu codes (éditeur actif + frappe récente) | Énergie ↑, Faim ↓ |
| Tu t'arrêtes de coder | Énergie ↓, Faim ↑ |
| Énergie = 0 | Le compagnon **meurt** |
| Tu reprends le code après la mort | Il **ressuscite** à 10 % d'énergie |

---

## 📁 Structure du projet

```
codeagotchi/
├── codeagotchi.py      # Code source principal
├── requirements.txt    # Dépendances Python
└── assets/
    ├── background.png  # Fond de la fenêtre de lancement
    ├── happy.png       # Sprite état heureux
    ├── energetic.png   # Sprite état énergique
    ├── sick.png        # Sprite état malade
    └── dead.png        # Sprite état mort
```

---

## 🛠️ Dépendances

| Paquet | Rôle |
|---|---|
| `Pillow` | Chargement et redimensionnement des images |
| `psutil` | Détection des processus actifs |
| `pynput` | Écoute des frappes clavier (optionnel) |

---

## 📝 Licence

Ce projet est open source. Tu es libre de le modifier et de le distribuer.
