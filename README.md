# LOSSLESS SOUND BOX pour Tanix W2

![LOSSLESS SOUND BOX : cinq écrans de l'interface](docs/images/banniere.png)

**Votre musique, intacte jusqu'à l'ampli.**

Transforme une box TV **Tanix W2** (Amlogic S905W2, 2 Go, Wi-Fi/Bluetooth W155S1) en lecteur et serveur de musique, sans perte en HDMI et en optique. Android est remplacé par Debian 13, un noyau Linux 6.18 et [Lyrion Music Server](https://lyrion.org).

- **Quatre sorties** : HDMI, optique, jack et DAC USB, plus la réception Bluetooth d'un téléphone
- **L'ampli obéit à la box** (HDMI-CEC) : allumage, choix de l'entrée, volume et mise en veille
- **Tout au téléphone** : installation, réglages, choix de la sortie, sans clavier ni écran
- **Une vraie veille** : la box dort profondément et se réveille par la télécommande ou par le réseau, Wi-Fi compris

## L'interface

La page web de la box, à ouvrir sur le téléphone et à installer comme une application.

| Lecture | Entrées et sorties | File d'attente |
|:---:|:---:|:---:|
| <img src="docs/images/lecture.png" width="260" alt="Lecture"> | <img src="docs/images/sorties.png" width="260" alt="Entrées et sorties"> | <img src="docs/images/file.png" width="260" alt="File d'attente"> |

| Bibliothèque | Albums d'un artiste | Lire, ajouter, garder |
|:---:|:---:|:---:|
| <img src="docs/images/bibliotheque.png" width="260" alt="Bibliothèque"> | <img src="docs/images/albums.png" width="260" alt="Albums d'un artiste"> | <img src="docs/images/album.png" width="260" alt="Lire, ajouter, garder"> |

| Radios | Favoris | Volume et veille de l'ampli |
|:---:|:---:|:---:|
| <img src="docs/images/radios.png" width="260" alt="Radios"> | <img src="docs/images/favoris.png" width="260" alt="Favoris"> | <img src="docs/images/ampli.png" width="260" alt="Volume et veille de l'ampli"> |

### Les Paramètres

Tout se règle depuis le téléphone, derrière un mot de passe : réseau, musique, ampli, afficheur, télécommande, mises à jour et sauvegarde.

| Accueil | Réseau | NAS et ampli |
|:---:|:---:|:---:|
| <img src="docs/images/parametres.png" width="260" alt="Accueil"> | <img src="docs/images/param-reseau.png" width="260" alt="Réseau"> | <img src="docs/images/param-musique.png" width="260" alt="NAS et ampli"> |

| Afficheur | Touches de la télécommande | Bluetooth et téléphones |
|:---:|:---:|:---:|
| <img src="docs/images/param-afficheur.png" width="260" alt="Afficheur"> | <img src="docs/images/param-touches.png" width="260" alt="Touches de la télécommande"> | <img src="docs/images/param-appareils.png" width="260" alt="Bluetooth et téléphones"> |

| État et mises à jour | Heure et accès SSH | Marche et sauvegarde |
|:---:|:---:|:---:|
| <img src="docs/images/param-systeme.png" width="260" alt="État et mises à jour"> | <img src="docs/images/param-acces.png" width="260" alt="Heure et accès SSH"> | <img src="docs/images/param-marche.png" width="260" alt="Marche et sauvegarde"> |

*Vraies pages de la box, remplies avec des données d'exemple : artistes, pochettes, radios, réseau et appareils inventés. Nous avons aussi un écran tactile de façade avec la même interface ; son programme n'est pas dans ce dépôt.*

## Lyrion Music Server, le cœur de la box

La bibliothèque, les radios, les favoris et la file d'attente sont gérés par [Lyrion Music Server](https://lyrion.org), l'ancien Logitech Media Server des Squeezebox, un logiciel libre entretenu par sa communauté. [Squeezelite](https://github.com/ralph-irving/squeezelite) joue la musique sur chaque sortie. Notre page web, la télécommande et l'afficheur commandent Lyrion sans le remplacer : son interface habituelle reste disponible.

- **Musique** : NAS (partage SMB), clé USB, Radio Paradise, Radio France, Radio Browser, Archive.org. YouTube demande une clé d'API personnelle
- **Commandes** : page web du téléphone, télécommande d'origine, interface de Lyrion, et Home Assistant avec [notre intégration](https://github.com/Orefie/ha-lossless-sound-box)
- **Façade** : l'afficheur d'origine montre l'état de lecture, puis l'heure
- **Bluetooth** : la box sert d'enceinte au téléphone, grâce à [BlueALSA](https://github.com/arkq/bluez-alsa)

## Sans perte, selon la sortie

| Liaison | Sans perte ? | Détail |
|---|---|---|
| HDMI | **oui** | stéréo de 44,1 à 192 kHz, 24 bits, si « L'ampli ou la télé » règle le volume (choix fait à l'installation) |
| Optique | **oui** | stéréo de 44,1 à 96 kHz, 24 bits ; au-delà, converti |
| USB | **selon le DAC** | ses fréquences et son format sont lus au branchement, le reste est converti. Edifier M60 : sans perte en 48 et 96 kHz. Autre appareil : sans perte avec le volume à 100 %. Réglage à la main possible dans `/etc/squeezelite/usb.d/` |
| Jack | non | sortie analogique du convertisseur de la box, 96 kHz au plus |
| Bluetooth (téléphone vers la box) | non | son compressé par le codec, aptX HD au mieux de nos essais |

« Sans perte » vaut pour des fichiers sans perte (FLAC, par exemple) : un MP3 ou une radio compressée le reste.

## L'ampli suit la musique (HDMI-CEC)

Branchée en HDMI sur un ampli compatible CEC, la box s'en occupe :

- **Lecture lancée** : l'ampli s'allume et passe sur l'entrée de la box
- **Volume** : le curseur du téléphone règle celui de l'ampli, avec un plafond de sécurité. Le son sort intact de la box. Un réglage fait sur l'ampli revient sur le curseur
- **Plus de musique** : l'ampli se met en veille après 15 minutes (réglable), seulement si la box l'avait allumé et que personne n'a changé d'entrée
- **Télécommande** : lecture, pause, stop, suivant et précédent, si l'ampli ou la télé transmet ces touches
- **Entrée trouvée toute seule** : la box lit son adresse dans la fiche HDMI de l'ampli

Mis au point et essayé sur un Denon AVR-1610 seulement. L'échelle du volume est réglée pour lui : sur un autre ampli, commencer à bas volume et vérifier `CEC_VOL_MIN` et `CEC_VOL_MAX` dans `/etc/default/lsb-cec`. Linux n'avait pas de pilote CEC pour cette puce : nous avons adapté [celui des puces voisines](box/kmod/ao-cec-s4/ao-cec-s4.c), veille comprise.

## Ce que nous avons corrigé

Sur cette box, Linux démarrait, mais il manquait l'essentiel pour en faire un appareil de tous les jours.

| Avant | Maintenant |
|---|---|
| Aucun réveil par le Wi-Fi | la box se réveille au paquet magique, en direct ou en diffusion |
| Puce Wi-Fi figée ou sourde après une veille | veille d'une nuit entière, réveil en 1,4 s |
| Wi-Fi qui se bloque sous la charge | jusqu'à 192 Mbit/s pendant une recherche de réseaux, sans blocage |
| Son Bluetooth haché dès que le Wi-Fi 2,4 GHz travaille | 0 paquet perdu dans les mêmes essais |
| Pas de sortie optique, pas de commande de l'ampli (CEC) | les deux marchent |
| Bouton du jack illisible | il réveille la box, et sert aux réglages et au mot de passe oublié |

**Le détail, correction par correction, avec la mesure et le fichier : [docs/CORRECTIONS.md](docs/CORRECTIONS.md).** Le pilote Wi-Fi a son propre dépôt : [aml-w1-linux-6.x-mac80211](https://github.com/Orefie/aml-w1-linux-6.x-mac80211).

## Installer

Marche à suivre illustrée : [docs/installation/INSTALLATION.md](docs/installation/INSTALLATION.md). **L'installation efface Android.**

Trois choix pendant l'installation :

| Choix | Ce que fait la box |
|---|---|
| Serveur | sa propre bibliothèque (NAS ou USB), et ses sorties |
| Lecteur | joue la musique d'une autre box |
| Système seul | Debian sans aucun service LSB, accès SSH |

Installée et essayée sur deux Tanix W2, en « Serveur ». L'installation en « Lecteur » et en « Système seul » n'a pas encore été essayée avec cette version. Aucune autre box n'a été essayée.

**Pas encore d'image à télécharger** : elle contiendrait des micrologiciels d'Amlogic publiés sans licence, et nous ne savons pas si nous avons le droit de la distribuer. Il faut donc la fabriquer.

## Fabriquer l'image

Sous Windows, dans une WSL Ubuntu 24.04 qui doit s'appeler `lsb-image`, en root :

```
bash noyau/compiler.sh
bash noyau/paquet.sh
bash box/installeur/fabriquer-image.sh
```

L'image sort dans `images/`. Ces scripts n'ont servi que sur notre PC : une première fabrication en partant de zéro n'a pas été rejouée, et `paquet.sh` a besoin du Debian de base que prépare `fabriquer-image.sh`.

Avant la première fois, créer `box/installeur/perso.txt` : une expression par ligne pour ce qui ne doit jamais sortir de chez toi (nom, adresses). La fabrication refuse l'image si l'une d'elles s'y trouve.

Un argument facultatif de la dernière commande, une clé SSH publique, ouvre un accès pour les essais : ne jamais distribuer une image faite ainsi.

## Dossiers

- [`docs/MATERIEL.md`](docs/MATERIEL.md) : le matériel de la box, et à quoi sert chaque broche (GPIO)
- `noyau/` : correctifs, configuration, compilation
- `box/` : services, page web, installateur, description matérielle, pilotes S/PDIF et CEC
- `micrologiciels/` : télécharge les fichiers d'Amlogic, applique nos modifications, contrôle les empreintes. Ces fichiers ne sont pas dans le dépôt
- `VERSIONS.md` : une entrée par image
- `ORIGINES.txt` et `verifier-amont.sh` : fichiers repris d'ailleurs, et ceux qui ont changé depuis

## Merci

**La musique**
- Toute la communauté de [Lyrion Music Server](https://github.com/LMS-Community/slimserver), sans qui cette box n'aurait rien à jouer, et **Ralph Irving** pour [Squeezelite](https://github.com/ralph-irving/squeezelite)
- Les auteurs des extensions installées : **Craig Drummond** (Material Skin), **Michael Herger** (Radio Paradise, Music Artist Info), **Paul Webster** (Radio France), **hjelev** (Radio Browser), **bpa** et **chad** (Archive.org), **Philippe** (YouTube), **Daniel Miller** (Ultralight)
- **arkq** pour [BlueALSA](https://github.com/arkq/bluez-alsa), l'équipe de [BlueZ](https://github.com/bluez/bluez), et **Erik de Castro Lopo** pour [libsamplerate](https://github.com/libsndfile/libsamplerate)

**Linux sur cette box**
- **sotux** : le pilote W1 sur `mac80211`, base du nôtre
- **w2xg2022** : le S905W2 sur Linux 6.18, du HDMI au Bluetooth
- **unifreq** et **ophub** : le noyau et l'image Armbian de nos débuts ; **balbes150** : le démarrage des box Amlogic
- **Ao Xu**, **Chuan Liu**, **Neil Armstrong**, **Jerome Brunet**, **Ronald Claveau** et **Nick Xie** : les puces Amlogic dans Linux
- **CoreELEC** et **Portisch**, **AmakerGame**, **leandroxse**, **Khadas**, **devmfc** : pilotes, corrections et documentation de la W1 et du S4
- **7Ji** pour `ampart`, et [Debian](https://www.debian.org), le système de la box

Qui a fait quoi, avec les preuves : [AUTEURS.md](AUTEURS.md). Un oubli ? Ouvrez un ticket, il sera corrigé.

## Licence

Nos programmes : GPL-2.0 ou plus récente ([LICENSE](LICENSE)), Copyright (C) 2026 Orefie. Les correctifs du noyau suivent sa licence, GPL-2.0. Le code repris garde ses auteurs et sa licence. Fourni sans aucune garantie.
