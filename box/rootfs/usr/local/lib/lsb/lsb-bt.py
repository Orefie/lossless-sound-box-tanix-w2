#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
"""LOSSLESS SOUND BOX — Bluetooth : la box en enceinte (bluez-alsa joue le son).

- Appairage : refusé, sauf pendant la fenêtre ouverte par lsb-bt-pair ou l'écran
  de façade (SIGUSR1 ; SIGUSR2 la ferme). Elle se referme dès qu'un appareil est
  appairé. /run/lsb-bt/pairing : heure de fin (horloge monotone), pour lsb-api.
- Le son sort sur la sortie en service (lsb_output), et la suit si elle change.
- Source choisie sur la box (écran, page web, Home Assistant) : SIGWINCH de lsb-api =
  Bluetooth, SIGHUP = LSB ; /run/lsb-bt/source présent = Bluetooth. Sur LSB, la radio
  Bluetooth est éteinte (sauf appairage) : le téléphone garde son propre son et ne peut
  pas couper LMS (pub, vidéo, notification). LSB au démarrage.
- Un seul appareil à la fois, celui choisi (/var/lib/lsb/bt-last) : les autres sont
  déconnectés. Un appareil qui vient d'être appairé est choisi d'office.
- Source Bluetooth et un appareil joue : LMS est mis en pause, et son lecteur éteint (Squeezelite
  libère aussitôt la carte son) ; le fichier /run/lsb-bt/playing donne la sortie,
  lsb-cec allume l'ampli si c'est le HDMI.
- Enceinte USB à volume matériel : elle suit le curseur de LMS, qui l'a mise à 0 en
  éteignant son lecteur.
- Lecture relancée dans LMS, sur n'importe quelle sortie : la source redevient LSB et
  l'appareil Bluetooth est mis en pause (AVRCP).
- LMS relancé, par n'importe quel moyen : le morceau reprend où le Bluetooth
  l'avait interrompu (éteindre le lecteur fait oublier la position à LMS).

Réglages : /etc/default/lsb-bt ; la page Paramètres (lsb_settings.py) peut couper le
Bluetooth et changer le nom affiché, pris en compte en une seconde.
"""
import os
import signal
import subprocess
import time

import dbus
import dbus.mainloop.glib
import dbus.service
from gi.repository import GLib

import lsb_output
import lsb_settings

NAME = os.environ.get('BT_NAME', 'LOSSLESS BOX')
PAIR_SECS = int(os.environ.get('BT_PAIR_SECS', '180'))
SAVED = lsb_settings.Watch('bluetooth')
FLAG = lsb_output.BT_FLAG
SOURCE = lsb_output.BT_SOURCE
LAST = lsb_output.BT_LAST
APLAY = 'bluealsa-aplay.service'
APLAY_ENV = '/run/lsb-bt/aplay.env'     # carte son de bluealsa-aplay
PAIRING = '/run/lsb-bt/pairing'
ADAPTER = '/org/bluez/hci0'
AGENT = '/lsb/agent'
PCM = 'org.bluealsa.PCM1'
DEVICE = 'org.bluez.Device1'
PROPS = 'org.freedesktop.DBus.Properties'
OM = 'org.freedesktop.DBus.ObjectManager'
DRAIN = 6              # s : attente de la fin du flux avant d'éteindre la radio
SETTLE_MS = 1000      # flux plus court (bip de connexion) : LMS pas interrompu


def log(*a):
    print(*a, flush=True)


def write(path, text):
    with open(path + '.tmp', 'w') as f:
        f.write(text)
    os.replace(path + '.tmp', path)


class Rejected(dbus.DBusException):
    _dbus_error_name = 'org.bluez.Error.Rejected'


class Agent(dbus.service.Object):
    I = 'org.bluez.Agent1'

    def __init__(self, bus, box):
        super().__init__(bus, AGENT)
        self.box = box

    def check(self, device):
        if not self.box.window:
            log('Appairage refusé (fenêtre fermée) :', device)
            raise Rejected('fenêtre fermée')

    @dbus.service.method(I, in_signature='', out_signature='')
    def Release(self):
        pass

    @dbus.service.method(I, in_signature='', out_signature='')
    def Cancel(self):
        pass

    @dbus.service.method(I, in_signature='ou', out_signature='')
    def RequestConfirmation(self, device, passkey):
        self.check(device)

    @dbus.service.method(I, in_signature='o', out_signature='')
    def RequestAuthorization(self, device):
        self.check(device)

    @dbus.service.method(I, in_signature='os', out_signature='')
    def AuthorizeService(self, device, uuid):
        if not self.box.prop(device, DEVICE, 'Paired'):
            raise Rejected('appareil non appairé')


class Box:
    def __init__(self, bus):
        self.bus = bus
        self.window = 0           # minuterie de la fenêtre d'appairage
        self.running = {}         # PCM bluealsa en cours -> appareil
        self.settle = 0
        self.active = False
        self.drain = 0            # heure limite de cette attente
        self.chosen = None        # source Bluetooth choisie
        self.lms_playing = True   # LMS jouait au dernier relevé
        self.resume = None        # (morceau, position) interrompu dans LMS
        self.out = None           # sortie du son Bluetooth
        self.level = None         # dernier volume demandé à l'enceinte USB
        self.applied = {}         # réglages en service
        self.unflag(FLAG)
        self.follow()
        self.bluealsa_owner(True)     # flux déjà en cours, si le service est relancé
        self.apply_source()
        self.agent = Agent(bus, self)
        m = dbus.Interface(bus.get_object('org.bluez', '/org/bluez'),
                           'org.bluez.AgentManager1')
        m.RegisterAgent(AGENT, 'NoInputNoOutput')
        m.RequestDefaultAgent(AGENT)
        self.close_window()
        bus.add_signal_receiver(self.changed, 'PropertiesChanged', PROPS,
                                path_keyword='path')
        bus.add_signal_receiver(self.added, 'InterfacesAdded', OM,
                                bus_name='org.bluealsa')
        bus.add_signal_receiver(self.removed, 'InterfacesRemoved', OM,
                                bus_name='org.bluealsa')
        bus.watch_name_owner('org.bluealsa', self.bluealsa_owner)
        GLib.timeout_add(1000, self.follow)
        GLib.timeout_add(1000, self.apply_source)
        GLib.timeout_add(1000, self.watch_lms)
        GLib.timeout_add(1000, self.watch_settings)

    # -- D-Bus -----------------------------------------------------------------
    def prop(self, path, iface, name, service='org.bluez'):
        try:
            return dbus.Interface(self.bus.get_object(service, path),
                                  PROPS).Get(iface, name)
        except dbus.DBusException:
            return None

    def adapter(self, name, value):
        dbus.Interface(self.bus.get_object('org.bluez', ADAPTER), PROPS).Set(
            'org.bluez.Adapter1', name, value)

    def apply(self):
        conf = SAVED.get()
        if not conf.get('enabled', True) and self.window:
            self.close_window()
        power = conf.get('enabled', True) and bool(
            self.chosen or self.window or (self.running and time.monotonic() < self.drain))
        for prop, value in (('Powered', power), ('Alias', conf.get('name', NAME))):
            if self.applied.get(prop) != value:
                self.adapter(prop, value)
                self.applied[prop] = value
                log(f'{prop} : {value}')

    def watch_settings(self):
        try:
            if self.chosen and not SAVED.get().get('enabled', True):
                self.choose(False)
            self.apply()
        except dbus.DBusException as e:       # nouvel essai dans une seconde
            log('réglage :', e)
        return True

    def bluealsa_owner(self, owner):
        """bluealsa (re)démarré ou arrêté : repartir de son état réel."""
        self.running.clear()
        if owner:
            try:
                objs = dbus.Interface(
                    self.bus.get_object('org.bluealsa', '/org/bluealsa'),
                    OM).GetManagedObjects()
                for path, ifaces in objs.items():
                    self.added(path, ifaces, update=False)
            except dbus.DBusException as e:
                log('bluealsa :', e)
        self.update()

    def added(self, path, ifaces, update=True):
        if PCM in ifaces:
            p = ifaces[PCM]
            self.set_running(path, p.get('Running'), p.get('Device'))
            if update:
                self.update()

    def removed(self, path, ifaces):
        if PCM in ifaces and self.running.pop(path, None):
            self.update()

    def set_running(self, path, running, device):
        if running:
            self.running[path] = device
        else:
            self.running.pop(path, None)

    def changed(self, iface, props, _inv, path=None):
        if iface == PCM and 'Running' in props:
            dev = self.prop(path, PCM, 'Device', 'org.bluealsa')
            self.set_running(path, props['Running'], dev)
            self.update()
        elif iface == DEVICE and props.get('Paired'):
            dbus.Interface(self.bus.get_object('org.bluez', path), PROPS).Set(
                DEVICE, 'Trusted', True)
            log('Appairé :', self.prop(path, DEVICE, 'Alias'))
            write(LAST, str(self.prop(path, DEVICE, 'Address')))
            self.choose(True)
            self.close_window()
        elif iface == DEVICE and 'Connected' in props:
            log('Connecté :' if props['Connected'] else 'Déconnecté :',
                self.prop(path, DEVICE, 'Alias'))
            if props['Connected'] and not self.window:
                self.only()

    def only(self):
        """Déconnecte les appareils qui ne sont pas celui choisi."""
        try:
            with open(LAST) as f:
                mac = f.read().strip()
        except OSError:
            return
        objs = dbus.Interface(self.bus.get_object('org.bluez', '/'), OM).GetManagedObjects()
        for path, ifaces in objs.items():
            dev = ifaces.get(DEVICE, {})
            if mac and dev.get('Connected') and dev['Address'] != mac:
                log('Pas l\'appareil choisi, déconnecté :', dev.get('Alias'))
                dbus.Interface(self.bus.get_object('org.bluez', path), DEVICE).Disconnect(
                    reply_handler=lambda: None, error_handler=lambda e: log('déconnexion :', e))

    # -- appairage ---------------------------------------------------------------
    def open_window(self):
        if not SAVED.get().get('enabled', True):
            log('Appairage impossible : Bluetooth coupé')
            return True
        if self.window:
            GLib.source_remove(self.window)
        self.window = GLib.timeout_add_seconds(PAIR_SECS, self.close_window)
        try:
            self.apply()                    # radio éteinte sur la source LSB
        except dbus.DBusException as e:
            log('appairage :', e)
            self.close_window()
            return True
        self.adapter('DiscoverableTimeout', dbus.UInt32(0))
        self.adapter('Pairable', True)
        self.adapter('Discoverable', True)
        with open(PAIRING, 'w') as f:
            f.write(str(time.monotonic() + PAIR_SECS))
        log(f'Appairage ouvert pour {PAIR_SECS} s')
        return True

    def close_window(self):
        if self.window:
            GLib.source_remove(self.window)
            self.window = 0
            log('Appairage fermé')
        self.unflag(PAIRING)
        # Délai à 0 d'abord : sinon (180 s sur une box neuve) BlueZ refuse, puce éteinte
        self.adapter('DiscoverableTimeout', dbus.UInt32(0))
        self.adapter('Discoverable', False)
        self.adapter('Pairable', False)
        return False

    def stop_window(self):
        self.close_window()
        return True               # garde le gestionnaire de signal

    # -- sortie du son -----------------------------------------------------------
    def follow(self):
        """bluealsa-aplay joue sur la sortie en service ; il ne lit sa carte qu'au départ."""
        try:
            out, old = lsb_output.bluetooth(), self.out
            if out != old:
                dev = lsb_output.card(out)[0]
                if self.active and not lsb_output.plugged(old):
                    self.pause()            # enceinte débranchée : ne pas repartir ailleurs
                write(APLAY_ENV, f'BT_PCM=plughw:{dev}\n')
                if self.chosen:
                    self.aplay('restart')
                self.out, self.level = out, None
                if self.active:
                    write(FLAG, out)
                log(f'Sortie du son Bluetooth : {dev}')
            if self.active:
                self.set_level()
        except Exception as e:              # nouvel essai dans une seconde
            log('sortie :', e)
        return True

    @staticmethod
    def aplay(action):
        subprocess.run(['systemctl', '--no-block', action, APLAY], check=True, timeout=5)

    def set_level(self):
        """Volume de LMS (0 à 100 : -50 à 0 dB) reporté dans l'enceinte USB."""
        dev, hardware = lsb_output.card(self.out)
        if not hardware:
            return
        vol = float(lsb_output.lms(self.out, 'mixer', 'volume', '?').get('_volume', 0))
        name = dev.split(',')[0].removeprefix('CARD=')
        # Relu à chaque fois : LMS éteint son lecteur après coup et remet l'enceinte à 0
        value = f'{(vol - 100) / 2:.1f}dB' if vol > 0 else '0'
        subprocess.run(['amixer', '-q', '-c', name, 'sset', 'PCM', '--', value],
                       check=True, timeout=3)
        if vol != self.level:
            self.level = vol
            log(f'Volume de l\'enceinte USB : {vol:.0f} ({value})')

    def pause(self):
        for dev in set(self.running.values()):
            try:
                dbus.Interface(self.bus.get_object('org.bluez', dev),
                               'org.bluez.MediaControl1').Pause()
            except dbus.DBusException as e:
                log('Pause refusée :', e)

    # -- partage de la sortie avec LMS ---------------------------------------------
    def apply_source(self):
        """Applique la source choisie (choose), revue chaque seconde."""
        chosen = os.path.exists(SOURCE)
        if chosen != self.chosen:
            try:
                self.aplay('restart' if chosen else 'stop')
            except Exception as e:          # nouvel essai dans une seconde
                log('source :', e)
                return True
            self.chosen = chosen
            self.lms_playing = True         # seul un nouveau départ de LMS compte
            log('Source :', 'Bluetooth' if chosen else 'LSB')
            if self.running and not chosen:
                # radio éteinte en plein flux : paquets orphelins, erreurs dans dmesg
                self.drain = time.monotonic() + DRAIN
                self.pause()
            try:
                self.apply()                # radio allumée ou éteinte
            except dbus.DBusException as e:
                log('réglage :', e)         # repris par watch_settings
            self.update()
        return True

    def choose(self, bt):
        if bt:
            write(SOURCE, '')
            self.only()
        else:
            self.unflag(SOURCE)
        return self.apply_source()          # vrai : garde le gestionnaire de signal

    def update(self):
        if self.running and self.chosen:
            if not self.active and not self.settle:
                self.settle = GLib.timeout_add(SETTLE_MS, self.start)
        else:
            if self.settle:
                GLib.source_remove(self.settle)
                self.settle = 0
            if self.active:
                self.active = False
                self.unflag(FLAG)
                log('Bluetooth : fin du flux')

    def start(self):
        self.settle = 0
        self.active = True
        log('Bluetooth : flux en cours, LMS libère la sortie')
        write(FLAG, self.out)
        try:
            track, pos, mode = self.lms_track()
            if mode in ('play', 'pause'):
                self.resume = (track, pos)
            if mode == 'play':
                lsb_output.lms(self.out, 'pause', '1')
            lsb_output.lms(self.out, 'power', '0')
            self.lms_playing = False
        except Exception as e:
            log('LMS injoignable :', e)
        self.follow()
        return False

    @staticmethod
    def unflag(path):
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass

    def lms_track(self):
        st = lsb_output.lms(self.out, 'status', '-', 1, 'tags:u')
        loop = st.get('playlist_loop') or [{}]
        return ((st.get('playlist_cur_index'), loop[0].get('url')),
                float(st.get('time') or 0), st.get('mode'))

    def resume_lms(self):
        """LMS rejoue après le Bluetooth : le remettre où il en était."""
        try:
            track, pos, mode = self.lms_track()
            if mode != 'play' or pos <= 0:
                return                      # pas encore de son
            old, at = self.resume
            self.resume = None
            if track == old and pos < at - 3:
                lsb_output.lms(self.out, 'time', at)
                log(f'LMS : reprise à {at:.0f} s')
        except Exception as e:
            log('LMS injoignable :', e)

    def watch_lms(self):
        """Lecture relancée dans LMS : la source redevient LSB."""
        if self.resume and not self.active:
            self.resume_lms()
        if self.chosen:
            try:
                playing = any(lsb_output.players().values())
            except Exception:
                return True
            # en attendant le son du téléphone, LMS peut finir de jouer
            if playing and (self.active or not self.lms_playing):
                log('Lecture LMS : la source redevient LSB')
                self.choose(False)
            self.lms_playing = playing
        return True


def wait_adapter(bus, delay=30):
    """bluetoothd est lancé avant d'avoir déclaré la puce : attendre qu'elle réponde."""
    end = time.monotonic() + delay
    while True:
        try:
            dbus.Interface(bus.get_object('org.bluez', ADAPTER), PROPS).Get('org.bluez.Adapter1', 'Address')
            return
        except dbus.DBusException:
            if time.monotonic() > end:
                raise
            time.sleep(0.2)


def main():
    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    bus = dbus.SystemBus()
    wait_adapter(bus)
    box = Box(bus)
    loop = GLib.MainLoop()
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, box.open_window)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR2, box.stop_window)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, loop.quit)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGHUP, box.choose, False)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGWINCH, box.choose, True)
    log('Prêt')
    loop.run()


if __name__ == '__main__':
    main()
