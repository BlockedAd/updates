"""Spaja staru listu (The Block List Project) i IPFire u jednu listu po vrsti.

Upotreba:  python -I spoji.py <folder s izvorima> <izlazni folder> [--preuzmi]

Pravila:
 1. Stara lista ostaje cijela. Iz nje se uklanja samo ono sto je u pregled/nikad.txt.
 2. Nova adresa koja je poznata (Chrome UX Report ili Majestic, prvih 100.000) ne ulazi dok nije
    u pregled/blokiraj-<vrsta>.txt. Do tada se ispisuje u za-pregled-<vrsta>.txt.
 3. Adrese pod kojima svako moze otvoriti svoju stranicu (Public Suffix List) nikad ne ulaze same.
 4. Lista koja je premala, prevelika ili se naglo promijenila ne objavljuje se; ostaje prethodna.
 5. Stara lista je ugasena 2026. i cuva se ovdje, u folderu stara/. Nista se ne preuzima od nje.
Izlaz programa je 1 kad ima upozorenja, pa GitHub vlasniku posalje mail.
"""
import csv, datetime, gzip, os, re, shutil, sys, tempfile, time, urllib.request

IPF = 'https://dbl.ipfire.org/lists/%s/domains.txt'
# vrsta: (stare liste, nove liste, najmanji broj adresa)
VRSTE = {
    'phishing': (['phishing', 'scam', 'ransomware'], ['phishing'], 300_000),
    'porn': (['porn'], ['porn'], 700_000),
    'gambling': (['gambling'], ['gambling'], 200_000),
    'piracy': (['piracy'], ['piracy'], 2_000),
}
POZNATE = {
    'crux.csv.gz': 'https://raw.githubusercontent.com/zakird/crux-top-lists/main/data/global/current.csv.gz',
    'majestic.csv': 'https://downloads.majestic.com/majestic_million.csv',
    'psl.dat': 'https://publicsuffix.org/list/public_suffix_list.dat',
}
GRANICA = 100_000
NAJSTARIJE_DANA = 14  # IPFire se obnavlja svaki dan
DOMEN = re.compile(r'(?=.{4,253}$)(?:[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9_])?\.)+(?:[a-z][a-z0-9-]*[a-z0-9])$')


def adresa(red):
    """Adresa iz jednog reda liste ili None."""
    red = red.split('#', 1)[0].strip().lower()
    if not red or red[0] in '!@[':
        return None
    dio = red.split()
    d = dio[1] if len(dio) > 1 and dio[0] in ('0.0.0.0', '127.0.0.1') else dio[0]
    d = d.rstrip('.')
    return d if DOMEN.match(d) else None


def procitaj(put):
    otvori = gzip.open if put.endswith('.gz') else open
    with otvori(put, 'rt', encoding='utf-8', errors='replace') as f:
        return {d for d in map(adresa, f) if d}


def starost(put, danas):
    """Koliko dana je proslo od datuma u zaglavlju IPFire liste; None ako datuma nema."""
    with open(put, encoding='utf-8', errors='replace') as f:
        for _, red in zip(range(40), f):
            m = re.match(r'# Updated\s*: (\d{4}-\d\d-\d\d)', red)
            if m:
                return (danas - datetime.date.fromisoformat(m[1])).days


def bez_www(d):
    return d[4:] if d.startswith('www.') and d.count('.') > 1 else d


def nadredjene(d):
    """sama.adresa.com -> adresa.com (bez same adrese i bez zavrsetka)."""
    dijelovi = d.split('.')
    return ('.'.join(dijelovi[i:]) for i in range(1, len(dijelovi) - 1))


def sazmi(skup):
    """Aplikacija blokira i sve poddomene, pa poddomen uz nadredjenu adresu nije potreban."""
    return {d for d in skup if not any(n in skup for n in nadredjene(d))}


def poznate(folder):
    """{adresa: najbolje mjesto}. Blokada nadredjene adrese pogadja i poznatu poddomenu."""
    out = {}

    def dodaj(d, mjesto):
        for x in (bez_www(d), *nadredjene(d)):
            if mjesto < out.get(x, 10**9):
                out[x] = mjesto

    with gzip.open(os.path.join(folder, 'crux.csv.gz'), 'rt', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            if int(r['rank']) <= GRANICA:
                dodaj(r['origin'].split('://', 1)[1].split(':')[0], int(r['rank']))
    with open(os.path.join(folder, 'majestic.csv'), encoding='utf-8') as f:
        for r in csv.DictReader(f):
            if int(r['GlobalRank']) > GRANICA:
                break
            dodaj(r['Domain'], int(r['GlobalRank']))
    return out


def sufiksi(folder):
    with open(os.path.join(folder, 'psl.dat'), encoding='utf-8') as f:
        redovi = (r.strip() for r in f)
        return {r.lstrip('*.!').encode('idna').decode() if not r.isascii() else r.lstrip('*.!')
                for r in redovi if r and not r.startswith('//')}


def spoji(stare, nove, poznato, suf, nikad, odobreno):
    """Vraca (konacna lista, nove poznate za pregled, stare poznate za pregled)."""
    def pogadja_zasticenu(d):
        return d in zasticene or bez_www(d) in zasticene

    zasticene = set(nikad)
    for d in nikad:
        zasticene.update(nadredjene(d))
    stare, nove = set(stare), set(nove)
    osnova = {d for d in stare if not pogadja_zasticenu(d)}
    dodatno, pregled = set(), {}
    for d in nove - osnova:
        if pogadja_zasticenu(d) or bez_www(d) in suf:
            continue
        if any(n in osnova for n in nadredjene(d)):
            continue
        b = bez_www(d)
        if b in poznato and b not in odobreno:
            pregled[b] = poznato[b]
            continue
        dodatno.add(d)
    stare_poznate = {b: poznato[b] for b in map(bez_www, osnova) if b in poznato and b not in odobreno}
    return sazmi(osnova | dodatno), pregled, stare_poznate


def ispravna(nova, prethodna, najmanje):
    """Prazna, prepolovljena ili neobicno velika lista se ne objavljuje."""
    if nova < najmanje:
        return False
    return not prethodna or 0.7 * prethodna <= nova <= 1.5 * prethodna


def preuzmi(url, put):
    """Zamijeni staru kopiju tek kad je nova cijela i nije sumnjivo mala."""
    for pokusaj in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'list-builder'}), timeout=90) as r:
                podaci = r.read()
                ocekivano = r.headers.get('Content-Length')
            break
        except OSError:
            if pokusaj == 2:
                raise
            time.sleep(10)
    if ocekivano and int(ocekivano) != len(podaci):
        raise OSError('nepotpuno preuzimanje')
    if os.path.exists(put) and len(podaci) < 0.5 * os.path.getsize(put):
        raise OSError('sumnjivo mala datoteka')
    upisi(put, podaci)


def upisi(put, podaci):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(put) or '.')
    with os.fdopen(fd, 'wb') as f:
        f.write(podaci)
    os.replace(tmp, put)


def glavni(izvori, izlaz, mreza):
    ovdje = os.path.dirname(os.path.abspath(__file__))
    os.makedirs(izvori, exist_ok=True)
    os.makedirs(izlaz, exist_ok=True)
    upozorenja = []
    if mreza:
        sve = dict(POZNATE)
        for _, n, _ in VRSTE.values():
            sve.update({f'ipf_{x}.txt': IPF % x for x in n})
        for ime, url in sve.items():
            try:
                preuzmi(url, os.path.join(izvori, ime))
            except Exception as e:
                upozorenja.append(f'{ime}: nije preuzeto ({e})')
    if not all(os.path.exists(os.path.join(izvori, x)) for x in POZNATE):
        print('UPOZORENJE nema spiska poznatih stranica; sve liste ostaju prethodne')
        return 1
    poz, suf = poznate(izvori), sufiksi(izvori)
    if len(poz) < GRANICA or len(suf) < 5_000:
        print('UPOZORENJE spisak poznatih stranica je nepotpun; sve liste ostaju prethodne')
        return 1

    def odluke(ime):
        p = os.path.join(ovdje, 'pregled', ime)
        return procitaj(p) if os.path.exists(p) else set()

    nikad = odluke('nikad.txt')
    shutil.copyfile(os.path.join(ovdje, 'pregled', 'nikad.txt'), os.path.join(izlaz, 'blocklist_exceptions.txt'))
    for vrsta, (s, n, najmanje) in VRSTE.items():
        putevi = [os.path.join(izvori, f'ipf_{x}.txt') for x in n]
        if not all(map(os.path.exists, putevi)):
            upozorenja.append(f'{vrsta}: nema nove liste; ostaje prethodna')
            continue
        for q in putevi:
            dana = starost(q, datetime.date.today())
            if dana is None or dana > NAJSTARIJE_DANA:
                upozorenja.append(f'{os.path.basename(q)}: izvor se ne obnavlja (dana: {dana})')
        stare = set().union(*(procitaj(os.path.join(ovdje, 'stara', f'{x}.txt.gz')) for x in s))
        nove = set().union(*(map(procitaj, putevi)))
        lista, pregled, stare_poz = spoji(stare, nove, poz, suf, nikad, odluke(f'blokiraj-{vrsta}.txt'))
        for ime, p in ((f'za-pregled-{vrsta}.txt', pregled), (f'stare-poznate-{vrsta}.txt', stare_poz)):
            upisi(os.path.join(izlaz, ime), ''.join(f'{d} # {m}\n' for d, m in sorted(p.items(), key=lambda x: (x[1], x[0]))).encode())
        put = os.path.join(izlaz, f'blocklist_{vrsta}.txt')
        prije = len(procitaj(put)) if os.path.exists(put) else 0
        if not ispravna(len(lista), prije, najmanje):
            upozorenja.append(f'{vrsta}: {len(lista)} adresa (prije {prije}) nije ispravno; ostaje prethodna lista')
            continue
        zaglavlje = (f'# BlockedAd list: {vrsta}\n# License: CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/)\n'
                     '# Merged and filtered from: IPFire DBL (https://dbl.ipfire.org/, CC BY-SA 4.0, (C) IPFire Team and its listed sources),\n'
                     '# The Block List Project (https://github.com/blocklistproject/Lists)\n')
        upisi(put, (zaglavlje + '\n'.join(sorted(lista)) + '\n').encode())
        print(f'{vrsta:9} stara {len(stare):7}  nova {len(nove):7}  spojeno {len(lista):7}  za pregled {len(pregled):4}  stare poznate {len(stare_poz)}')
    for u in upozorenja:
        print('::error::' + u if os.environ.get('GITHUB_ACTIONS') else 'UPOZORENJE ' + u)
    return 1 if upozorenja else 0


if __name__ == '__main__':
    sys.exit(glavni(sys.argv[1], sys.argv[2], '--preuzmi' in sys.argv))
