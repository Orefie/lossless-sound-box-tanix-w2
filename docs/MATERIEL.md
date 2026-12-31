# Le matériel de la Tanix W2

Ce qu'il y a dans la box, et à quoi sert chaque broche du processeur (GPIO).

> ⚠️ **À vos risques.** Cette page n'est pas une documentation officielle : le fabricant n'en publie pas, à notre connaissance. Elle vient surtout de rétro-ingénierie : mesures, lecture des registres, déductions. Il peut rester des erreurs, et une autre version de la carte peut être différente. Vérifiez au multimètre avant de brancher ou de souder. Nous ne pouvons pas être tenus responsables d'une erreur, d'une panne ou d'une perte de données. Une erreur repérée ? Dites-le-nous.

**Allez droit au but :** [la carte](#la-carte) · [les composants](#les-composants) · [les prises](#les-prises) · [les broches qui servent](#les-broches-qui-servent) · [les broches libres](#les-broches-libres) · [l'afficheur](#lafficheur) · [la télécommande](#la-télécommande) · [le module Wi-Fi](#le-module-wi-fi-et-bluetooth) · [le port série](#le-port-série) · [secours](#secours--la-box-ne-démarre-plus) · [ce qui réveille la box](#ce-qui-réveille-la-box) · [lire une broche soi-même](#lire-une-broche-soi-même)

## La carte

![Dessous de la carte, composants numérotés](images/carte.jpg)

| N° | Composant | N° | Composant |
|:-:|---|:-:|---|
| **1** | Stockage interne (eMMC) | **6** | Soudures des deux antennes |
| **2** | Deux pastilles dorées : [secours](#secours--la-box-ne-démarre-plus) quand la box ne démarre plus | **7** | [Port série](#le-port-série) (UART), 4 trous |
| **3** | `FD650B` : [pilote de l'afficheur](#lafficheur) | **8** | Lecteur de carte SD |
| **4** | Mémoire vive | **9** | Quatre convertisseurs de tension |
| **5** | Module Wi-Fi et Bluetooth | | Le processeur est sur l'autre face |

Étiquette de la carte : `TX3MINI+LP 2B`, `PCBA0145`. Adresse MAC et numéro de série masqués.

## Les composants

| Composant | Modèle | À savoir |
|---|---|---|
| Processeur | Amlogic S905W2 (famille S4) | 4 cœurs Cortex-A35, 1,8 GHz au plus |
| Puce graphique | Mali-G31 | dans le processeur |
| Mémoire vive | 2 Go de LPDDR4, puce `RYP J256M32LM4 D2BDS-53HT` | 912 MHz sur 32 bits, 1,9 Go visibles sous Linux |
| Stockage | eMMC SK hynix `H26M52103FMR`, 16 Go | 14,7 Go visibles, 200 MHz sur 8 fils |
| Wi-Fi et Bluetooth | module Fn-Link `K255B-SR`, puce Amlogic W1 (`W155S1`) | Wi-Fi 5, relié en SDIO ; Bluetooth relié en série : [ses 50 pattes](#le-module-wi-fi-et-bluetooth) |
| Afficheur | 4 chiffres de 7 segments, et les deux-points | en façade |
| Pilote de l'afficheur | puce `FD650B` | allume les segments, reçoit ses ordres par deux broches : [détail](#lafficheur) |
| Réseau par câble | dans le processeur | 100 Mbit/s |
| Son du jack | convertisseur dans le processeur | |
| Processeur de veille | `BL30`, dans le processeur | reste éveillé quand la box dort |

## Les prises

| Prise | Passe par | À savoir |
|---|---|---|
| Alimentation | | **5 V** |
| HDMI | broches `GPIOH_0` à `GPIOH_3` pour le dialogue avec l'ampli | l'image et le son ont leurs propres fils |
| Optique (S/PDIF) | broche `GPIOH_4` | jusqu'à 192 kHz |
| Jack 3,5 mm | sortie analogique du processeur | **un bouton est caché au fond de la prise** |
| 2 ports USB | contrôleur USB du processeur | USB 2.0 tous les deux, même le bleu. Le bleu sert aussi au [secours](#secours--la-box-ne-démarre-plus) |
| Réseau (RJ45) | contrôleur réseau du processeur | 100 Mbit/s |
| Carte SD | broches `GPIOC_0` à `GPIOC_5` | |

## Les broches qui servent

Le sens est vu **du processeur** : **→ sortie**, il commande ; **← entrée**, il écoute ; **↔** les deux.
**N°** est le numéro de la broche sous Linux, sur `gpiochip0`.

### Façade et télécommande

| Broche | N° | Sens | À quoi elle sert |
|---|:-:|:-:|---|
| `GPIOD_5` | 29 | ← | Récepteur infrarouge de la [télécommande](#la-télécommande) |
| `GPIOD_6` | 30 | → | [Afficheur](#lafficheur) : données vers la puce `FD650B` |
| `GPIOD_7` | 31 | → | Afficheur : horloge de la puce `FD650B` |

Le bouton du jack n'est pas sur un GPIO : il est lu par l'entrée analogique n° 0 (`SARADC`), qui tombe à 0 V quand on appuie.

### Son et HDMI

| Broche | N° | Sens | À quoi elle sert |
|---|:-:|:-:|---|
| `GPIOH_0` | 36 | ↔ | HDMI : lecture de la fiche de l'ampli ou de la télé (EDID), données |
| `GPIOH_1` | 37 | → | HDMI : même liaison, horloge |
| `GPIOH_2` | 38 | ← | HDMI : câble branché ou non |
| `GPIOH_3` | 39 | ↔ | HDMI-CEC : volume et allumage de l'ampli |
| `GPIOH_4` | 40 | → | Sortie optique |
| `GPIOH_5` | 41 | → | Coupure du son du jack : **0 = son**, 1 = muet |

### Wi-Fi et Bluetooth

En face, côté module : [ses 50 pattes](#le-module-wi-fi-et-bluetooth).

⚠️ Broches en **1,8 V** : voir [les tensions](#les-tensions).

| Broche | N° | Sens | À quoi elle sert |
|---|:-:|:-:|---|
| `GPIOX_0` à `GPIOX_3` | 48 à 51 | ↔ | Wi-Fi : données (SDIO) |
| `GPIOX_4` | 52 | → | Wi-Fi : horloge du bus, 200 MHz |
| `GPIOX_5` | 53 | ↔ | Wi-Fi : commandes |
| `GPIOX_6` | 54 | → | Wi-Fi : marche (1) ou arrêt (0) |
| `GPIOX_7` | 55 | ← | Wi-Fi : la puce appelle le processeur, en passant à 0 |
| `GPIOX_12` | 60 | → | Bluetooth : données envoyées (série) |
| `GPIOX_13` | 61 | ← | Bluetooth : données reçues |
| `GPIOX_14` | 62 | ← | Bluetooth : « tu peux envoyer » (CTS) |
| `GPIOX_15` | 63 | → | Bluetooth : « je peux recevoir » (RTS) |
| `GPIOX_16` | 64 | → | Horloge de 32,768 kHz de la puce. **Si elle s'arrête en veille, la puce se fige** |
| `GPIOX_17` | 65 | → | *Bluetooth : marche (1) ou arrêt (0), selon Android.* Pas de patte en face dans la fiche du module |
| `GPIOX_18` | 66 | ← | **Réveil de la box** par le Wi-Fi ou le Bluetooth, en passant à 0. Ne pas y toucher |
| `GPIOX_19` | 67 | → | **Effet inconnu.** *Réveil du Bluetooth par la box, d'après la fiche du module.* Reliée à sa patte 49 (mesuré), mais la changer n'endort ni ne réveille la puce. À laisser à 1, comme Android |

### Stockage

| Broche | N° | Sens | À quoi elle sert |
|---|:-:|:-:|---|
| `GPIOB_0` à `GPIOB_7` | 0 à 7 | ↔ | eMMC : données |
| `GPIOB_8` | 8 | → | eMMC : horloge |
| `GPIOB_10` | 10 | ↔ | eMMC : commandes |
| `GPIOB_11` | 11 | ← | eMMC : repère de lecture (*data strobe*) |
| `GPIOC_0` à `GPIOC_3` | 14 à 17 | ↔ | Carte SD : données |
| `GPIOC_4` | 18 | → | Carte SD : horloge, arrêtée sans carte |
| `GPIOC_5` | 19 | ↔ | Carte SD : commandes |
| `GPIOC_6` | 20 | ← | Carte SD insérée ou non. Android s'en sert, pas notre système |

⚠️ Ne jamais toucher aux `GPIOB` : c'est le disque de la box.

### Service et alimentation

| Broche | N° | Sens | À quoi elle sert |
|---|:-:|:-:|---|
| `GPIOD_0` | 24 | → | Port série de secours : la box parle (921600 bauds, 8N1) |
| `GPIOD_1` | 25 | ← | Port série de secours : la box écoute |
| `GPIOE_0` | 22 | → | Signal réglé au démarrage, *sans doute une tension du processeur* |
| `GPIOE_1` | 23 | → | Tension des cœurs du processeur. **Ne pas y toucher** |

### Les tensions

⚠️ Une tension trop haute sur une broche peut détruire le processeur.

| Broches | Tension | D'où on le sait |
|---|:-:|---|
| `GPIOX` | **1,8 V** | mesuré sur `GPIOX_18`, et réglage du bus Wi-Fi |
| `GPIOB` | **1,8 V** | réglage de l'eMMC |
| `GPIOC` | **3,3 V** | réglage de la carte SD |
| `GPIOD` | **3,3 V** | port série ; *les autres broches du groupe, par déduction* |
| `GPIOE`, `GPIOH`, `GPIOZ` | inconnue | à mesurer avant de brancher quoi que ce soit |

L'entrée analogique du bouton du jack accepte 1,8 V au plus.

## Les broches libres

Rien ne s'en sert dans notre système. **« Libre » veut dire inutilisée par le logiciel :** nous n'avons pas cherché où elles arrivent sur la carte. Mesurer avant d'y souder quoi que ce soit.

| Broche | N° | État relevé | Remarque |
|---|:-:|---|---|
| `GPIOB_9` | 9 | sortie à 1 | réglée au démarrage, rôle inconnu : ne pas y toucher |
| `GPIOB_12`, `GPIOB_13` | 12, 13 | entrées | prévues pour un autre type de mémoire |
| `GPIOC_7` | 21 | entrée | |
| `GPIOD_2` | 26 | entrée | touche Bluetooth prévue par Android, désactivée |
| `GPIOD_3`, `GPIOD_4` | 27, 28 | entrées | |
| `GPIOD_8`, `GPIOD_9` | 32, 33 | fonction JTAG | outil de mise au point |
| `GPIOD_10` | 34 | entrée | voyant prévu par Android, absent de cette box |
| `GPIOD_11` | 35 | entrée | prévue pour un autre modèle d'afficheur |
| `GPIOH_6`, `GPIOH_7` | 42, 43 | sorties à 1 | réglées au démarrage, rôle inconnu : ne pas y toucher |
| `GPIOH_8` | 44 | entrée | coupure d'un haut-parleur prévue par Android |
| `GPIOH_9` à `GPIOH_11` | 45 à 47 | entrées | |
| `GPIOX_8` à `GPIOX_11` | 56 à 59 | entrées, 1,8 V | |
| `GPIOZ_0` à `GPIOZ_12` | 68 à 80 | entrées | |

Le processeur a une dernière broche, `GPIO_TEST_N` (n° 81), réservée aux essais d'usine : non relevée.

## L'afficheur

Le processeur n'allume pas les segments lui-même : il envoie des ordres à la puce `FD650B`, sur deux fils, à la manière de l'I²C (sans en être tout à fait).

```
processeur ── GPIOD_6 (données) ──▶ FD650B ──▶ 4 chiffres
           └─ GPIOD_7 (horloge) ──▶
```

| Octets envoyés | Effet |
|---|---|
| `0x48` puis `0x01` | allumer, luminosité maximale |
| `0x48` puis `0x11` à `0x71` | allumer, luminosité 1 à 7 |
| `0x48` puis `0x00` | éteindre |
| `0x68`, `0x6A`, `0x6C` ou `0x6E`, puis les segments | écrire le chiffre 1, 2, 3 ou 4 |

Pour former un caractère, additionner ses segments :

```
   ─ 01 ─
20 │    │ 02
   ─ 40 ─        point : 80 (sur le chiffre 2, il allume les deux-points)
10 │    │ 04
   ─ 08 ─        exemple : A = 01+02+04+10+20+40 = 77
```

**Aucun pilote dans le noyau :** tout se fait en Python. [`fd650.py`](../box/rootfs/usr/local/lib/lsb/fd650.py) parle à la puce et contient la police, [`lsb-display.py`](../box/rootfs/usr/local/lib/lsb/lsb-display.py) décide quoi afficher. Ne pas charger `openvfd` en même temps.

## La télécommande

Infrarouge, protocole **NEC étendu**, adresse **`0x4040`**. Linux reçoit l'adresse suivie du code de la touche : Marche/Arrêt donne `0x40404d`.

| Touche | Code | Fonction d'origine | | Touche | Code | Fonction d'origine |
|---|:-:|---|---|---|:-:|---|
| Marche/Arrêt | `4d` | endort et réveille la box | | 1 | `01` | favori 1 |
| Muet | `43` | coupe le son | | 2 | `02` | favori 2 |
| Volume + | `18` | volume | | 3 | `03` | favori 3 |
| Volume − | `17` | volume | | 4 | `04` | favori 4 |
| Haut | `0b` | favori suivant | | 5 | `05` | favori 5 |
| Bas | `0e` | favori précédent | | 6 | `06` | favori 6 |
| Gauche | `10` | morceau précédent | | 7 | `07` | favori 7 |
| Droite | `11` | morceau suivant | | 8 | `08` | favori 8 |
| OK | `0d` | lecture, pause | | 9 | `09` | favori 9 |
| Accueil | `1a` | sortie suivante | | 0 | `00` | lecture aléatoire |
| Menu | `45` | libre | | Souris | `47` | libre |
| Retour | `42` | libre | | Suppr. | `0c` | libre |

- **Changer une fonction** : page web, Paramètres, « Afficheur et télécommande ». Toutes les touches sauf Marche/Arrêt.
- **Box endormie** : seule Marche/Arrêt la réveille. C'est le BL30 qui l'écoute, sous la forme `0xb24d4040`.
- **Deux box dans la même pièce** obéissent toutes les deux : les codes sont les mêmes.
- **Autre système Linux** : les mêmes codes sont dans la table `rc-tanix-tx5max` du noyau.
- **Le programme** : [`lsb-ir.py`](../box/rootfs/usr/local/lib/lsb/lsb-ir.py).

## Le module Wi-Fi et Bluetooth

Module Fn-Link `K255B-SR`, 15 × 13 mm, 50 pattes. Ici, le sens est vu **du module** : **entrée**, il écoute ; **sortie**, il parle. La dernière colonne donne la broche du processeur en face.

```
              50 ◀──────────── 37
            ┌─────────────────────┐
          1 │ ◁ repère            │ 36
          │ │                     │ ▲
          ▼ │     vu de dessus    │ │
         11 │                     │ 26
            └─────────────────────┘
              12 ────────────▶ 25
```

| Patte | Nom | Sens | Tension | Rôle | Processeur |
|:-:|---|:-:|:-:|---|---|
| **Côté gauche** | | | | | |
| 1 | `GND` | | | masse | |
| 2 | `ANT0` | les deux | | antenne Bluetooth | |
| 3 à 8 | `GND` | | | masse | |
| 9 | `ANT1` | les deux | | antenne Wi-Fi, 2,4 et 5 GHz | |
| 10, 11 | `GND` | | | masse | |
| **Côté bas** | | | | | |
| 12 | `ANT2` | | | non connectée | |
| 13 | `GND` | | | masse | |
| 14 | `NC` | | | non connectée | |
| 15 | `CHIP_EN` | entrée | 1,8 V | marche (1) ou arrêt (0) du Wi-Fi | `GPIOX_6` |
| 16 | `WL_WAKE_HOST` | sortie | 1,8 V | le Wi-Fi appelle le processeur | `GPIOX_7` |
| 17 | `SDIO_CMD` | les deux | 1,8 V | Wi-Fi : commandes | `GPIOX_5` |
| 18 | `SDIO_CLK` | les deux | 1,8 V | Wi-Fi : horloge du bus | `GPIOX_4` |
| 19 | `SDIO_DATA_3` | les deux | 1,8 V | Wi-Fi : données 3 | `GPIOX_3` |
| 20 | `SDIO_DATA_2` | les deux | 1,8 V | Wi-Fi : données 2 | `GPIOX_2` |
| 21 | `SDIO_DATA_0` | les deux | 1,8 V | Wi-Fi : données 0 | `GPIOX_0` |
| 22 | `SDIO_DATA_1` | les deux | 1,8 V | Wi-Fi : données 1 | `GPIOX_1` |
| 23 | `GND` | | | masse | |
| 24, 25 | `NC` | | | non connectées | |
| **Côté droit** | | | | | |
| 26 | `NC` | | | non connectée | |
| 27 | `PCM_SYNC` | les deux | 1,8 V | son Bluetooth direct : synchronisation | pas utilisée |
| 28 | `PCM_IN` | entrée | 1,8 V | son Bluetooth direct : vers le module | pas utilisée |
| 29 | `PCM_OUT` | sortie | 1,8 V | son Bluetooth direct : depuis le module | pas utilisée |
| 30 | `PCM_CLK` | les deux | 1,8 V | son Bluetooth direct : horloge | pas utilisée |
| 31 | `RTC_CLK` | entrée | | horloge lente, 32,768 kHz | `GPIOX_16` |
| 32 | `GND` | | | masse | |
| 33 | `NC` | | | non connectée | |
| 34 | `VDDIO` | alimentation | 1,8 V | tension des signaux (1,62 à 1,98 V) | |
| 35 | `NC` | | | non connectée | |
| 36 | `VCC33` | alimentation | **3,3 V** | alimentation principale (3,15 à 3,45 V) | |
| **Côté haut** | | | | | |
| 37, 38 | `NC` | | | non connectées | |
| 39 | `GND` | | | masse | |
| 40 | `UART_TXD` | sortie | 1,8 V | Bluetooth : données vers le processeur | `GPIOX_13` |
| 41 | `UART_RXD` | entrée | 1,8 V | Bluetooth : données venant du processeur | `GPIOX_12` |
| 42 | `UART_RTS_N` | sortie | 1,8 V | Bluetooth : « je peux recevoir » | `GPIOX_14` |
| 43 | `UART_CTS_N` | entrée | 1,8 V | Bluetooth : « tu peux envoyer » | `GPIOX_15` |
| 44, 45 | `NC` | | | non connectées | |
| 46 | `GND` | | | masse | |
| 47 | `ANT_SEL` | sortie | | messages internes du Bluetooth ; à laisser en l'air | |
| 48 | `GND` | | | masse | |
| 49 | `HOST_WAKE_BT` | entrée | 1,8 V | le processeur réveille le Bluetooth ; aucun effet constaté | `GPIOX_19` |
| 50 | `BT_WAKE_HOST` | sortie | 1,8 V | le module réveille la box | `GPIOX_18` |

- **D'où ça vient** : pattes, sens et tensions sont ceux de la fiche du fabricant (V8.5). La liaison 49 ↔ `GPIOX_19` est mesurée au multimètre ; *les autres sont déduites du rôle des deux côtés, pas suivies sur la carte*.
- **Pattes 49 et 50** : la fiche prévient que leur rôle « sera mis à jour dans une prochaine version ».
- **`GPIOX_17`** (marche ou arrêt du Bluetooth selon Android) **n'a pas de patte en face** : la fiche n'en montre aucune pour ça. Où elle arrive reste inconnu.
- **Les noms se croisent** sur la liaison série : la sortie de l'un va sur l'entrée de l'autre.

## Le port série

Il montre le tout début du démarrage (U-Boot) et la veille (BL30), même quand l'écran reste noir. Linux n'y écrit rien avec notre image. C'est le n° 7 de la [carte](#la-carte).

<img src="images/uart.jpg" width="600" alt="Port série : VCC, RX, TX, GND">

| Trou | Broche | Fil de la photo | À relier à l'adaptateur USB-série |
|---|---|---|---|
| **GND**, le trou carré | masse | noir | GND |
| **TX** | `GPIOD_0` | orange | RX |
| **RX** | `GPIOD_1` | vert | TX, seulement pour écrire à la box |
| **VCC** | | aucun | **ne rien brancher** |

Réglage : 921600 bauds, 8N1, en **3,3 V**. ⚠️ Pas d'adaptateur en 5 V.

## Secours : la box ne démarre plus

Le processeur sait se laisser reprogrammer par USB, même quand le stockage ne contient plus rien de bon. Méthode réussie sur une de nos deux box, qui démarrait encore.

⚠️ **Tout est effacé** : la box revient sous Android. Il faut ensuite [réinstaller LOSSLESS SOUND BOX](installation/INSTALLATION.md).

⚠️ **Ne surtout pas brancher l'alimentation.** Le câble USB suffit.

**Il faut** : un PC sous Windows avec *USB Burning Tool* d'Amlogic, une image Android faite pour cette box, un câble USB mâle-mâle, une allumette et de quoi relier les deux pastilles (n° 2 de la [carte](#la-carte)).

1. Débrancher l'alimentation de la box et l'ouvrir.
2. Sur le PC : ouvrir USB Burning Tool, charger l'image, cliquer sur **Start**.
3. Relier les deux pastilles **et** tenir le bouton au fond de la prise jack avec l'allumette. Il faut les deux, sinon le PC ne voit pas la box.
4. Sans rien lâcher, brancher le port USB **bleu** de la box au PC.
5. Dès que l'écriture commence, lâcher les pastilles et le bouton.
6. Attendre la fin, débrancher l'USB, puis rebrancher l'alimentation.

**Pour comprendre une panne avant d'effacer :** le [port série](#le-port-série) dit où le démarrage s'arrête.

## Ce qui réveille la box

| Source | Passe par |
|---|---|
| Télécommande | `GPIOD_5` |
| Wi-Fi (paquet magique) | `GPIOX_18`, avec le micrologiciel modifié |
| Câble réseau (paquet magique) | contrôleur réseau, avec notre correction du BL30 |
| Minuterie | horloge du processeur |
| HDMI-CEC | `GPIOH_3`, prévu par le BL30, *pas essayé* |
| Bouton du jack | entrée analogique n° 0, prévu par le BL30, *pas essayé* |

## Lire une broche soi-même

En SSH, sans rien modifier :

```sh
cat /sys/kernel/debug/gpio                          # broches prises par un programme : sens et niveau
cat /sys/kernel/debug/pinctrl/*/pinmux-pins         # fonction de chaque broche
```

## D'où viennent ces informations

- **Relevé sur deux box** le 31 décembre 2026 : fonction, sens et niveau des broches, lus dans les registres du processeur. Même réglage sur les deux.
- **Notre [arbre matériel](../box/dts/meson-s4-s905w2-tanix_w2-lsb.dts)** et celui d'Android, pour le rôle de chaque broche. Noms et numéros : pilote `pinctrl-meson-s4` de Linux.
- **Photos** d'Orefie, pour les composants et le port série.
- **[devmfc](https://github.com/devmfc/debian-on-amlogic)**, pour les deux broches de l'afficheur.
- **Fiche du module** `K255B-SR` de Fn-Link, V8.5, pages 11 à 13.
- **Messages de démarrage** sur le port série, pour la mémoire vive.
- **Pas vérifié** : ce qui est en *italique*.
- **Rôle ou effet inconnu** : `GPIOX_17` (son arrivée), `GPIOX_19`, `GPIOB_9`, `GPIOH_6` et `GPIOH_7`. Si vous savez, dites-le-nous.
