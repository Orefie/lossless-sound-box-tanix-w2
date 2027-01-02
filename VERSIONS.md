# Versions de l'image

## 1.4.1, en préparation : pas encore installée

Même noyau que la 1.4 (`LSB-1.4`).

- Page web : « l'ampli » au lieu de « Denon »
- Réglages radio de la W1 téléchargés à la fabrication, plus dans le dépôt
- Veille : horloge du convertisseur des touches à 94 kHz dans le BL30 (en RAM), contre le flot `key code 524` sur l'UART. Bon sur une nuit de veille de 10 h 15
- Veille : le bouton du jack réveille la box. Test OK
- Port réseau : horloge d'origine box éveillée, quartz pendant la veille seulement. Test OK
- DAC USB : fréquences et format lus au branchement. Reste à essayer : un DAC à 44,1 kHz
- Titre et pochette d'un Echo en Bluetooth, donnés par Home Assistant (intégration 1.1.4)
- Page web et appli du téléphone au nom de la box : deux box ne se confondent plus dans Chrome
- `lsb-veille` nomme le réveil par le bouton et par la puce radio

## LSB-1.4, 2026-12-30 : installée sur deux Tanix W2

Essayés : installation, démarrage, Lyrion en USB et HDMI, Bluetooth aptX HD, relais entre les deux, démarrage en Wi-Fi seul.

- Noyau 6.18.71 officiel et 15 correctifs (avant : arbre d'unifreq, 6.18.67)
- Choix « Système seul » : Debian sans service LSB, réglages audio de Debian
- Micrologiciels Wi-Fi et Bluetooth corrigés pour la veille ; réveil par paquet magique
- Conversion de cadence `samplerate_medium` (`libasound2-plugins`) : Bluetooth vers un DAC USB sans 44,1 kHz. Avant : -5 dB à 18 kHz. Essayé sur la box
- Base des pays Wi-Fi signée par Linux : celle de Debian était refusée, réglage « FR » ignoré. Essayé sur la box
- Paramètres : rubrique « Armbian » renommée « Système »
- Réglages de Lyrion sans l'adresse du PC de fabrication
- Garde-fou `lsb-bootguard` retiré : `lsb-maj` contrôle déjà le démarrage
- LMS 9.1.1, 370 paquets, 9 extensions : ArchiveLMA 1.38, ArchiveOrg 0.6, MaterialSkin 6.5.2, MusicArtistInfo 1.30.2, RadioBrowser 0.3.10, RadioFrance 0.4.22, RadioParadise 3.7.1, UltralightSkin 0.6.0, YouTube 0.410.0

Veille et réveil : essayés, par paquet magique en Wi-Fi et par minuterie.

À essayer avec cette version : optique, jack, commande de l'ampli (CEC), installation en « Lecteur » et « Système seul ».
