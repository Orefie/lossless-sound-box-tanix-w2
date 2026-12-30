# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
package Plugins::LSBGarde::Plugin;

# LOSSLESS SOUND BOX — garde de la bibliothèque LMS quand le NAS est injoignable.
#
# Sous Linux, LMS ne sait pas distinguer « fichier supprimé » de « disque hors
# ligne » (Slim::Schema::_hasChanged, « XXX: Linux/Unix, not sure how to tell ») :
#  - en lecture, il efface la fiche du morceau puis la recrée vide ;
#  - pendant une analyse, il efface toutes les fiches du dossier.
# Ce plugin ajoute la vérification manquante, dans le serveur et dans l'analyse.
# Un fichier vraiment supprimé, NAS présent, est toujours retiré comme avant.

use strict;
use utf8;
use Errno qw(ENOENT ENOTDIR);

use Slim::Music::Import;
use Slim::Music::Info;
use Slim::Schema;
use Slim::Utils::Log;
use Slim::Utils::Misc;
use Slim::Utils::Scanner::Local;

use constant GARDE => 5;    # s : durée pendant laquelle « hors ligne » est retenu

my $log = Slim::Utils::Log->addLogCategory({
	category     => 'plugin.lsbgarde',
	defaultLevel => 'WARN',
	description  => 'PLUGIN_LSBGARDE',
});

my %horsLigne;    # dossier => heure du dernier constat
my @montages;     # points de montage déclarés dans /etc/fstab
my $pose;

sub getDisplayName { 'PLUGIN_LSBGARDE' }

sub initPlugin {
	return if $pose++;

	if (open my $fh, '<', '/etc/fstab') {
		while (<$fh>) {
			next if /^\s*(#|$)/;
			my $mp = (split ' ')[1];
			$mp =~ s/\\040/ /g;
			push @montages, $mp if $mp =~ m{^/.};
		}
	}

	no strict 'refs';
	no warnings 'redefine';

	# Lecture, affichage : la fiche est-elle encore bonne ?
	my $hasChanged = \&Slim::Schema::_hasChanged;
	*{'Slim::Schema::_hasChanged'} = sub {
		my ($self, $track, $url) = @_;
		return 0 if Slim::Music::Info::isFileURL($url)
			&& _fichierHorsLigne(Slim::Utils::Misc::pathFromFileURL($url));
		return $hasChanged->(@_);
	};

	# Analyse : ne pas parcourir un dossier hors ligne…
	my $rescan = \&Slim::Utils::Scanner::Local::rescan;
	*{'Slim::Utils::Scanner::Local::rescan'} = sub {
		my ($class, $paths, $args) = @_;
		$paths = [ $paths ] if ref $paths ne 'ARRAY';
		$paths = [ grep { !$_ || !_annonce($_, 'analyse ignorée') } @$paths ];
		return $rescan->($class, $paths, $args);
	};

	# … ni effacer ses fiches s'il a disparu en cours de route
	if (main::SCANNER) {
		my $deleteTracks = \&Slim::Utils::Scanner::Local::deleteTracks;
		*{'Slim::Utils::Scanner::Local::deleteTracks'} = sub {
			return if _annonce($_[4], 'aucune fiche effacée');
			return $deleteTracks->(@_);
		};
	}

	# Analyse complète : elle vide la base avant de commencer
	my $launchScan = \&Slim::Music::Import::launchScan;
	*{'Slim::Music::Import::launchScan'} = sub {
		my ($class, $args) = @_;
		if ($args->{wipe}) {
			for (@{ Slim::Utils::Misc::getMediaDirs() }) {
				return if $_ && _annonce($_, 'analyse complète refusée');
			}
		}
		return $launchScan->(@_);
	};
}

sub _annonce {
	my ($dossier, $suite) = @_;
	return 0 unless _dossierHorsLigne($dossier);
	$log->error("$dossier hors ligne : $suite");
	return 1;
}

# Dossier de musique (réglage LMS) qui contient ce chemin
sub _racine {
	my $chemin = shift;
	my ($racine) = sort { length $b <=> length $a }
		grep { $_ && ($chemin eq $_ || index($chemin, "$_/") == 0) }
		@{ Slim::Utils::Misc::getMediaDirs() };
	return $racine;
}

sub _fichierHorsLigne {
	my $chemin = shift;
	my $racine = _racine($chemin) || return 0;

	# Constat récent : ne pas refaire attendre LMS sur un NAS muet
	return 1 if time() - ($horsLigne{$racine} || 0) < GARDE;
	return 0 if -e $chemin;

	# « N'existe pas » se vérifie ; toute autre erreur vient du disque ou du réseau
	my $err = $! + 0;
	if (($err != ENOENT && $err != ENOTDIR) || _dossierHorsLigne($racine)) {
		$horsLigne{$racine} = time();
		$log->warn("$racine hors ligne, fiche gardée : $chemin");
		return 1;
	}
	return 0;
}

sub _dossierHorsLigne {
	my $dossier = shift;
	my $racine  = _racine($dossier) || return 0;

	opendir(my $dh, $racine) || return 1;
	$! = 0;
	my $plein;
	while (defined(my $e = readdir $dh)) {
		next if $e eq '.' || $e eq '..';
		$plein = 1;
		last;
	}
	my $err = $! + 0;
	closedir $dh;
	return 0 if $plein;
	return 1 if $err;

	# Vide sans erreur : normal pour les clés USB, pas pour un partage de fstab
	return scalar grep { $racine eq $_ || index($racine, "$_/") == 0 } @montages;
}

1;
