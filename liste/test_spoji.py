import datetime, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import spoji as s


class Testovi(unittest.TestCase):
    def spoji(self, stare=(), nove=(), poznato=None, suf=(), nikad=(), odobreno=()):
        return s.spoji(set(stare), set(nove), poznato or {}, set(suf), set(nikad), set(odobreno))

    def test_easylist_samo_cijele_adrese(self):
        redovi = ['! Last modified: 02 Jan 2027 15:15 UTC', '||ad.com^', '||pop.com^$popup', '||t.com^$third-party', '||put.com/ads^',
                  '||uslov.com^$domain=a.com', '||slika.com^$image', '||iz.com^', '@@||iz.com^', '||x.iz.com^', '@@||ad.com^$script', 'a.com##.oglas']
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, 'e.txt')
            open(p, 'w', encoding='utf-8').write('\n'.join(redovi))
            self.assertEqual(s.procitaj_easylist(p), {'ad.com', 'pop.com', 't.com'})
            self.assertEqual(s.starost(p, datetime.date(2027, 1, 4)), 2)

    def test_citanje_reda(self):
        self.assertEqual(s.adresa('0.0.0.0 Zlo.Com # x'), 'zlo.com')
        self.assertEqual(s.adresa('zlo.com.'), 'zlo.com')
        for r in ('# zlo.com', '', 'localhost', '1.2.3.4', '! x', 'zlo..com'):
            self.assertIsNone(s.adresa(r), r)

    def test_stara_lista_ostaje_i_kad_je_poznata(self):
        lista, _, stare = self.spoji(stare=['poznata.com', 'a.com'], poznato={'poznata.com': 5})
        self.assertEqual(lista, {'poznata.com', 'a.com'})
        self.assertEqual(stare, {'poznata.com': 5})

    def test_nova_poznata_ceka_pregled(self):
        lista, pregled, _ = self.spoji(nove=['skrill.com', 'zlo.com'], poznato={'skrill.com': 9})
        self.assertEqual((lista, pregled), ({'zlo.com'}, {'skrill.com': 9}))

    def test_odobrena_poznata_ulazi(self):
        lista, pregled, _ = self.spoji(nove=['zlo.com'], poznato={'zlo.com': 9}, odobreno=['zlo.com'])
        self.assertEqual((lista, pregled), ({'zlo.com'}, {}))

    def test_nikad_uklanja_i_iz_stare_i_nadredjenu(self):
        lista, _, _ = self.spoji(stare=['banka.ba'], nove=['banka.ba', 'zlo.com'], nikad=['moja.banka.ba'])
        self.assertEqual(lista, {'zlo.com'})

    def test_javni_sufiks_ne_ulazi_ali_poddomen_ulazi(self):
        lista, _, _ = self.spoji(nove=['github.io', 'zlo.github.io'], suf=['github.io'])
        self.assertEqual(lista, {'zlo.github.io'})

    def test_poddomen_uz_nadredjenu_je_suvisan(self):
        lista, _, _ = self.spoji(stare=['a.com', 'x.a.com'], nove=['y.a.com', 'www.b.com'])
        self.assertEqual(lista, {'a.com', 'www.b.com'})

    def test_www_se_ne_siri_i_prepoznaje_kao_poznata(self):
        lista, pregled, _ = self.spoji(stare=['www.a.com'], nove=['www.b.com', 'www.n.com'],
                                       poznato={'b.com': 3}, nikad=['n.com'])
        self.assertEqual((lista, pregled), ({'www.a.com'}, {'b.com': 3}))

    def test_stara_poznata_s_www_ide_na_pregled(self):
        _, _, stare = self.spoji(stare=['www.trustpilot.com'], poznato={'trustpilot.com': 3})
        self.assertEqual(stare, {'trustpilot.com': 3})

    def test_starost_izvora(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, 'x.txt')
            with open(p, 'w') as f:
                f.write('# List          : Phishing\n# Updated       : 2026-12-02T12:00:02+00:00\na.com\n')
            self.assertEqual(s.starost(p, datetime.date(2027, 1, 2)), 31)
            with open(p, 'w') as f:
                f.write('a.com\n')
            self.assertIsNone(s.starost(p, datetime.date(2027, 1, 2)))

    def test_sumnjiva_velicina_se_odbija(self):
        self.assertFalse(s.ispravna(0, 0, 10))
        self.assertFalse(s.ispravna(50, 100, 10))
        self.assertFalse(s.ispravna(200, 100, 10))
        self.assertTrue(s.ispravna(110, 100, 10))


if __name__ == '__main__':
    unittest.main()
