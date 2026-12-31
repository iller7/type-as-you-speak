---
lang: fr
title: "Alternative : pipx ou pip"
parent: Installer depuis les sources
nav_order: 4
translated_from: pipx-or-pip.md
---

# Alternative : pipx ou pip

```bash
pipx install "tays[gui] @ git+https://github.com/iller7/type-as-you-speak.git"
# ou, dans votre propre venv :
python3 -m venv .venv
. .venv/bin/activate
python -m pip install "tays[gui] @ git+https://github.com/iller7/type-as-you-speak.git"
```

Ces exemples incluent l'extra de l'interface de paramètres. La voie venv exige d'activer cet environnement dans chaque nouveau terminal pour utiliser `tays`. Vous avez encore besoin des prérequis système ci-dessus (surtout **ydotool + son démon**) — `pip` ne peut pas les mettre en place, mais `tays setup` propose ensuite le correctif de saisie sous consentement ; la vérification de l'installation/mise à jour depuis les sources reste dans [#18](https://github.com/iller7/type-as-you-speak/issues/18).
