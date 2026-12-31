---
lang: fr
title: "Prérequis"
parent: Installer depuis les sources
nav_order: 1
translated_from: requirements.md
---

# Prérequis

| Quoi                                                | Pourquoi                                           | Installer                                               |
| --------------------------------------------------- | -------------------------------------------------- | ------------------------------------------------------- |
| **Wayland ou X11** (KDE, GNOME, Niri, Hyprland, …)  | les frappes sont injectées dans la fenêtre au focus | votre compositeur / gestionnaire de fenêtres — les deux fonctionnent |
| **GPU NVIDIA** _(optionnel, recommandé)_            | transcription rapide, faible empreinte CPU         | votre pilote — sinon elle tourne sur CPU (plus lent)    |
| **Python**                                          | le moteur                                          | Un interprèteur Python 3.11–3.14 existant               |
| **ffmpeg**                                          | capture du micro                                   | `apt install ffmpeg` / `dnf install ffmpeg-free`        |
| **PulseAudio/PipeWire** (`pactl`)                   | atténuer le volume de la sortie pendant que le micro est actif | `apt install pulseaudio-utils` / `dnf install pulseaudio-utils` |
| **ydotool compatible** + son démon                  | taper dans la fenêtre au focus                     | `dnf install ydotool` sur Fedora ; sur Debian/Ubuntu, voir la vérification de compatibilité ci-dessous |
| **Presse-papiers** (`wl-copy` sur Wayland, `xclip` sur X11) | repli presse-papiers si la frappe échoue   | `apt install wl-clipboard` / `apt install xclip`        |
| **libnotify** (`notify-send`)                       | notifications bureau                               | généralement présent                                    |

Exécutez `tays setup` pour vérifier le client de saisie et le démon séparément. Le client doit annoncer `--file`, `--escape`, `--key-delay` et `--key-hold`. La dictation fait passer la parole par stdin avec des barres obliques littérales.

La vérification du démon se connecte à `YDOTOOL_SOCKET` ou au socket par défaut de la session sans envoyer de frappes. Un socket accessible ne prouve pas que la frappe fonctionne dans votre session bureau.

[Le client de Debian 12](https://packages.debian.org/bookworm/ydotool) est trop ancien. Debian 13 propose [ydotool dans trixie-backports](https://packages.debian.org/trixie-backports/ydotool). [Les paquets Debian et Ubuntu](install-deb.md) incluent des outils de saisie privés. Sur les autres distributions, vérifiez le client et le démon disponibles avant d'activer un service utilisateur. Après avoir installé ces outils sur une nouvelle distribution, exécutez `tays setup` pour les vérifier. La configuration propose aussi le correctif sous consentement pour le reste de la pile de saisie — la règle udev `/dev/uinput` à portée étroite et le démon utilisateur — en affichant chaque commande d'abord et sans rien changer que vous refusiez.
