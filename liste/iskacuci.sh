#!/bin/sh
# Pravi blocklist_popups.txt, koji aplikacija skida jednom dnevno: nasi iskacuci prozori + blocklist_ads.txt.
# Upotreba: sh liste/iskacuci.sh <blocklist_ads.txt> <izlaz>
# VAZNO: aplikacija odbija listu koja ima manje od pola adresa prethodne. Zato se greska ispravlja
# izbacivanjem pojedinih adresa (pregled/preskoci-ads.txt), nikad povratkom na malu listu.
set -eu
n=$(grep -vc '^#' "$1")
[ "$n" -ge 30000 ] || { echo "::error::lista reklama ima samo $n adresa; ostaje prethodna"; exit 1; }
{
  echo '# BlockedAd ad and pop-up list. Blocking a domain also blocks all its subdomains.'
  echo '# License: CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/)'
  echo '# Sources: our own list of pop-up networks; domain rules from EasyList (https://easylist.to/),'
  echo '# (C) The EasyList authors, CC BY-SA 3.0, selected and filtered by BlockedAd.'
  echo '# Built once a day at https://github.com/BlockedAd/updates'
  cat "$(dirname "$0")/iskacuci.txt" "$1" | grep -vE '^#|^[[:space:]]*$' | awk '!v[$0]++'
} > "$2.novo"
mv "$2.novo" "$2"
