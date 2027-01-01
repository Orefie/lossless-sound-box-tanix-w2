# Ce que nous avons corrigé

État au 30 décembre 2026. Chaque ligne donne la panne, la correction et ce qui a été mesuré ou constaté. « Relu » : défaut trouvé dans le code, sans panne observée.

Beaucoup de ces corrections s'appuient sur le travail d'autres personnes : voir [AUTEURS.md](../AUTEURS.md).

## Veille et réveil

| Panne | Correction | Résultat | Où |
|---|---|---|---|
| Puce Wi-Fi figée en veille : son horloge de 32 kHz vient d'une PLL qui s'arrête | horloge tirée du quartz | puce vivante au réveil | [`0010-pwm`](../noyau/correctifs/0010-pwm-meson-32.768-kHz-Wi-Fi-clock-from-the-crystal.patch) |
| Aucun réveil par le Wi-Fi | micrologiciel modifié : reconnaît le paquet magique et réveille la box | nuit de 8 h 33, réveil en 1,4 s | [`fabriquer.sh`](../micrologiciels/fabriquer.sh), [explications](https://github.com/Orefie/aml-w1-linux-6.x-mac80211/blob/linux-6.18/docs/W1_WOWLAN_FIRMWARE.md) |
| Aucun réveil par le câble | port réseau mis sur le quartz le temps de la veille, et interruption écoutée par le BL30. Box éveillée, le port garde son horloge d'origine : sur le quartz, la liaison tombait environ 7 fois par heure, sur la seule box essayée au câble | réveil bon ; 0 coupure en 21 min depuis, à confirmer sur la durée | [`lsb_ethclk`](../noyau/ethclk/lsb_ethclk.c), [`ecoute_cable.py`](../box/bl30/ecoute_cable.py) |
| La borne renouvelle ses clés pendant la nuit : liaison perdue | la box se lève, répond, puis se rendort seule | liaison gardée | [`lsb-veille`](../box/rootfs/usr/local/sbin/lsb-veille) |
| Le Bluetooth ne dort jamais, même box endormie | deux défauts du micrologiciel `5a.30` corrigés | endormi 98 % du temps en veille | [`fabriquer.sh`](../micrologiciels/fabriquer.sh), [explications](https://github.com/Orefie/aml-w1-linux-6.x-mac80211/blob/linux-6.18/docs/W1_BT_FIRMWARE.md) |
| Contrôleur USB perdu au réveil | réinitialisé à chaque reprise | plus d'erreur | [`uEnv.txt`](../box/rootfs/boot/uEnv.txt) |
| Le BL30 croit voir une touche appuyée 12 fois par seconde | convertisseur ralenti de 1,2 MHz à 94 kHz | aucun message pendant une nuit de 10 h 15 | [`touches.py`](../box/bl30/touches.py) |
| Le bouton du jack ne réveille pas la box | appuyé, il donne presque 0 V, et le BL30 attendait plus : valeur attendue abaissée | réveil bon ; nuit de veille pas encore faite | [`touches.py`](../box/bl30/touches.py) |

Le BL30 est le petit processeur qui veille quand la box dort. Nos corrections s'écrivent seulement dans sa mémoire vive : couper le courant les efface, et le programme de démarrage n'est jamais modifié.

## Wi-Fi

Plus de trente corrections du pilote, chacune dans son commit : [tableau complet](https://github.com/Orefie/aml-w1-linux-6.x-mac80211/blob/linux-6.18/docs/LINUX_6.18.md#fixes), en anglais. Les plus visibles :

| Panne | Résultat après correction |
|---|---|
| Plantage de toute la box à la déconnexion | 28 déconnexions, aucun plantage |
| Puce muette après une recherche de réseaux | 192 Mbit/s pendant la recherche, aucun silence |
| Pertes de 49 et 69 % aux débits les plus lents | 0 % |
| Liaison perdue au deuxième renouvellement de clé | 4 renouvellements sans coupure |
| Puce bloquée alors que Linux se croit connecté | détectée et relancée toute seule |

Et dans le noyau :

| Panne | Correction | Résultat | Où |
|---|---|---|---|
| Lecture de la puce au bord de la zone fiable | réglage au milieu de cette zone ; vaut aussi pour l'eMMC | mesuré | [`0011-mmc`](../noyau/correctifs/0011-mmc-meson-gx-centred-tuning-and-SDIO-completion-in-t.patch) |
| Clés mal comptées par Linux après une relance de la puce | comptage corrigé | mesuré | [`0012-mac80211`](../noyau/correctifs/0012-wifi-mac80211-count-software-keys-again-after-a-resu.patch) |
| Réglage du pays ignoré : la base signée par Debian est refusée par notre noyau | base signée par Linux | pays appliqué | [`install.sh`](../box/install.sh) |

## Bluetooth

| Panne | Correction | Résultat | Où |
|---|---|---|---|
| Son haché dès que le Wi-Fi 2,4 GHz reçoit beaucoup | puissance du Wi-Fi réduite quand la borne est proche | 90 à 121 paquets perdus, puis 0 | [pilote](https://github.com/Orefie/aml-w1-linux-6.x-mac80211/blob/linux-6.18/docs/LINUX_6.18.md#sending-and-receiving) |
| Le Bluetooth se tasse sur 20 canaux et brouille le Wi-Fi 2,4 GHz | choix automatique des canaux coupé | mesuré | [`0014-hci_aml`](../noyau/correctifs/0014-Bluetooth-hci_aml-support-the-W155S1.patch) |
| La box ne répond plus au téléphone après une coupure | la coupure est signalée et l'écoute rallumée | vu à l'œuvre une fois | [`0013-Bluetooth`](../noyau/correctifs/0013-Bluetooth-report-the-disconnection-when-the-controll.patch) |
| DAC USB inconnu toujours converti en 48 kHz, 16 bits | fréquences et format lus au branchement | Edifier M60 et JBL Go 4 ; aucun DAC à 44,1 kHz essayé | [`lsb-usb-dac.py`](../box/rootfs/usr/local/lib/lsb/lsb-usb-dac.py) |
| Aigus étouffés vers un DAC USB sans 44,1 kHz | meilleur convertisseur de cadence | à 18 kHz : -5 dB, puis 0 dB | [`asound.conf`](../box/rootfs/etc/asound.conf) |

## Son, HDMI et ampli

| Panne | Correction | Résultat | Où |
|---|---|---|---|
| Pas de sortie optique | description matérielle et pilote S/PDIF adaptés au S4 | son bon | [`axg-spdifout`](../box/kmod/axg-spdifout/axg-spdifout.c) |
| Ampli impossible à commander | pilote CEC adapté au S4, veille comprise | allumage, entrée et volume | [`ao-cec-s4`](../box/kmod/ao-cec-s4/ao-cec-s4.c) |
| Fiche de l'ampli (EDID) illisible | lecture sans interruption | lue 10 fois sur 10 | [`0002-drm`](../noyau/correctifs/0002-drm-meson-add-the-S4-display-and-HDMI-output.patch) |
| L'ampli ne revient pas sur la box après une autre source | adresse lue dans sa fiche au lieu d'être fixée | l'entrée change | [`lsb_edid.py`](../box/rootfs/usr/local/lib/lsb/lsb_edid.py) |
| HDMI muet au réveil | la veille attend la fermeture de la carte son | son présent | [`lsb-veille`](../box/rootfs/usr/local/sbin/lsb-veille) |
| Lecteur HDMI perdu quand on débranche le câble | relancé au rebranchement | essai simulé | [`lsb-hdmi-hotplug.sh`](../box/rootfs/usr/local/sbin/lsb-hdmi-hotplug.sh) |

## Box et système

| Panne | Correction | Résultat | Où |
|---|---|---|---|
| Bouton du jack illisible : convertisseur trop rapide pour cette puce | 94 kHz au lieu de 1,2 MHz | appuis de 0,2 à 15 s reconnus | [`tanix_w2-lsb.dts`](../box/dts/meson-s4-s905w2-tanix_w2-lsb.dts) |
| NAS éteint : la bibliothèque se vide | extension `LSBGarde` pour Lyrion | fiches gardées ; une coupure en pleine lecture reste à essayer | [`LSBGarde`](../box/rootfs/var/lib/squeezeboxserver/Plugins/LSBGarde/Plugin.pm) |
| NAS abandonné s'il répond tard au démarrage | la box continue d'essayer | mesuré | [`lsb.conf`](../box/rootfs/etc/systemd/system/media-nas-musique.mount.d/lsb.conf) |
| Câble et Wi-Fi branchés ensemble : la box se croit en conflit d'adresse | chaque port n'annonce que la sienne | mesuré | [`90-lsb-reseau.conf`](../box/rootfs/etc/sysctl.d/90-lsb-reseau.conf) |
| Alertes sans raison au démarrage | causes corrigées, pas masquées dans le journal | 0 ligne rouge | [`0003-drm`](../noyau/correctifs/0003-drm-modes-do-not-keep-a-stale-user-defined-mode.patch), [`0009-arm64`](../noyau/correctifs/0009-arm64-rsi-stay-quiet-when-the-firmware-answers-an-un.patch) |

## Limites connues

- Puissance Wi-Fi à 20 dBm, probablement une limite du pilote.
- Câble débranché en pleine lecture : le NAS peut rester muet 3 minutes, puis revient seul.
- Optique, jack et commande de l'ampli : essayés avec nos versions précédentes, pas encore avec la 1.4.
