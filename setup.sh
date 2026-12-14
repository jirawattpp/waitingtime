#!/bin/sh
set -eu
umask 077
set -C
{
  cat .env.example
  printf '\nCONFIG_KEY=%s\n' "$(openssl rand -hex 32)"
  printf '\nADMIN_PASSWORD=%s\nDB_PASSWORD=%s\nROOT_PASSWORD=%s\n' "$(openssl rand -hex 16)" "$(openssl rand -hex 24)" "$(openssl rand -hex 24)"
} > .env
echo 'Created .env'
