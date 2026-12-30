# D'où vient ce que nous avons repris

Relevé le 2026-12-30 dans l'historique des dépôts. Ophub et unifreq assemblent et diffusent ; les auteurs sont ci-dessous.

## Noyau (`noyau/correctifs/`)

| Partie | Auteur | Preuve | Dans le Linux en développement au 2026-12-30 ? |
|---|---|---|---|
| 0001 horloges vidéo du S4 | Chuan Liu | `unifreq/linux-6.18.y` `9039b1f1aa`, `c74235664d` | **oui** |
| 0002 affichage et HDMI du S4 | **Ao Xu** (Amlogic), série proposée en janvier 2025 | `devmfc/linux`, branche `meson64-6.14`, `776b235c6e`, `ac5908447b` : 1144 lignes sur 1164 identiques | non |
| 0002 portage sur 6.18, réglage de la PLL HDMI corrigé, son sans EDID | **w2xg2022** | `421f14c78f`, `ophub/linux-6.18.y` n° 37 | non |
| 0004 son HDMI et jack du S4 | w2xg2022 | `abdabca851` | jack : **oui**, autre version, de Jiebing Chen (`61802135f7`, 2026-11-10) ; HDMI : non |
| 0005 USB2, 0008 port Ethernet et nom de la puce, 0011 phases de l'eMMC | w2xg2022 | `cbc01dd71f` | non |
| 0006 température | Ronald Claveau | `3d92556ee9`, `6a5bf39a44` | **oui** |
| 0007 fréquence du processeur | w2xg2022 | `73e12306a6` | non |
| 0008 convertisseur analogique du S4 | Nick Xie | `66b5564586` | **oui** |
| 0014 Bluetooth de la W155S1 | w2xg2022 | `879b591c19` | non |
| `sdio_bt` (pris dans `Orefie/aml-w1-linux-6.x-mac80211`) | Amlogic, ajouté chez unifreq par w2xg2022 ; GPL v2 : `MODULE_LICENSE("GPL")` dans le code, `GPL-2.0` dans le `Makefile` et le `Kconfig` d'unifreq ; pas d'en-tête dans les sources | `879b591c19` | non |
| 0015 pilote W1 | Amlogic, porté sur `mac80211` par sotux | `sotux/aml_bt_modern` `8fa98d1e` | non |
| 0003, 0009, 0010, 0012, 0013, et nos retouches des autres | LSB | | non |

## Système

| Élément | Auteur |
|---|---|
| Branchement des sorties son (`lsb-audio.sh`) | w2xg2022 (`x98mini-audio`, dépôt d'Ophub, GPL-2.0), l'optique est de nous |
| Réglages radio de la W1 (téléchargés par `micrologiciels/fabriquer.sh`, pas dans ce dépôt) | **Amlogic** : les 19 fichiers ont le même contenu que chez Khadas (`…_wifi_amlogic_w1_wifi` `0abe915`), aux fins de ligne près |
| Micrologiciel Bluetooth `5a.30` | **Amlogic**, publié par Khadas (`…_bt_amlogic_sdio_driver_bt` `a8ee9c6`), puis corrigé par nous |
| Pilote S/PDIF (`box/kmod/axg-spdifout`) | Jerome Brunet (BayLibre), pilote de Linux ; adapté au S4 d'après `spdif_hw.c` d'Amlogic |
| Pilote CEC (`box/kmod/ao-cec-s4`) | Neil Armstrong (BayLibre) et Amlogic, pilote de Linux ; adapté au S4 d'après `hdmi_ao_cec.c` d'Amlogic |
| Description matérielle (`box/dts/`) | w2xg2022 (`meson-s4-s905w2-x98mini`, `7b4044c8c3`) et Amlogic (`meson-s4.dtsi`), GPL-2.0+ ou MIT ; puis nos ajouts ; disposition S/PDIF d'après devmfc |
| `s905_autoscript` | principe et premières versions : **balbes150** (150balbes), dès 2016, sous MIT en 2018 dans `meta-meson` ; le texte actuel est bien différent, son auteur exact n'est pas prouvé ; repris et complété par unifreq (`openwrt_packit`, 2021 et 2024, identique au nôtre), dont le dépôt n'affiche pas de licence ; version plus courte dans Armbian (GPL-2.0, 2022) ; pris chez Ophub, dépôt GPL-2.0 |
| `aml_autoscript` | **balbes150**, dès 2016 ; version de 2018 sous MIT dans `meta-meson`, même structure que la nôtre ; ajouté à Armbian (GPL-2.0) par SteeManMI (`8dcab2be64`, 2022), qui dit reprendre son travail ; trois lignes de commentaire en moins |
| Preuves pour ces deux scripts | [`superna9999/meta-meson`](https://github.com/superna9999/meta-meson/pull/45) (Neil Armstrong), licence MIT : les deux fichiers ajoutés par le compte 150balbes le 25 juin 2018 (`dedce42bbb`) ; forum Armbian, sujet 2419 : « balbes150's aml_autoscript.zip » (6 novembre 2016), renvoi vers `150balbes/Amlogic_s905` pour `s905_autoscript` (2 janvier 2017). Ce dépôt n'existe plus |
| Configuration du noyau (`noyau/config`) | part de celle d'Ophub |
| Noyau et correctifs repris d'unifreq (`linux-6.18.y`) | GPL-2.0, fichier `COPYING` du noyau Linux |
| Réveil par le câble et horloge des touches (`box/bl30/`, `lsb-bl30`) | nous ; du programme d'Amlogic, seulement les trois instructions de 4 octets remplacées en mémoire |
| `ampart` | 7Ji, fichier de sa version 1.4.1 ; GPL-3.0, sources : https://github.com/7Ji/ampart |
| Police Montserrat | The Montserrat Project Authors, licence OFL 1.1 (`OFL.txt` à côté des polices) |

## Installés dans l'image, sans modification de leur code

Rien de cela n'est dans ce dépôt : la fabrication les télécharge.

| Élément | Auteur |
|---|---|
| Lyrion Music Server 9.1.1 | communauté Lyrion (`LMS-Community/slimserver`), à partir du travail de Slim Devices et Logitech |
| Squeezelite, BlueZ, BlueALSA, libsamplerate (paquets Debian) | Adrian Smith puis Ralph Irving ; projet BlueZ ; arkq ; Erik de Castro Lopo |
| Extensions MaterialSkin | Craig Drummond |
| MusicArtistInfo, RadioParadise | Michael Herger |
| RadioFrance | Paul Webster |
| RadioBrowser | hjelev |
| ArchiveOrg, ArchiveLMA | bpa ; chad |
| YouTube | Philippe (philippe44) |
| UltralightSkin | Daniel Miller |

Noms relevés le 2026-12-30 dans le fichier `install.xml` de chaque extension. Leurs licences restent à relever avant de distribuer une image.

## Khadas, pour comparer

`khadas/common_drivers`, branche `khadas-vims-5.15.y` : pilotes d'Amlogic sous licence libre, dont la carte de référence du S905W2 (`s4_s905w2_ap201_1g.dts`).

Licence des micrologiciels de la W1 : **aucune** n'accompagne les fichiers dans les deux dépôts de Khadas. Seul le code des pilotes est déclaré GPL.

## À faire

En passant à un noyau qui les contient, retirer les correctifs marqués « oui ».
