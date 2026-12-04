# Glyph CPU

## Co vzniklo

GlyphCPU.ttf při sazbě vykoná instrukce čtyřbitového akumulátoru a za každou vykreslí stav. V lokální ukázce můžete program rovnou upravit. Přepínač `zobrazit bez tvarování` vypne OpenType `calt` a ukáže tytéž znaky bez stopy. Editor používá HTML, CSS a lokální font. [Otevřít laboratoř](../laborator.html) · [Stáhnout font](../glyphcpu.ttf)

```text
Vstup  =F    +1    ?      +7     ^3
Sazba  =F[F] +1[0] ?[0?]  +7[0-] ^3[3]
```

`=F` nastaví akumulátor na `F` a `+1` přeteče na nulu. `?` při nule přeskočí právě další instrukci. Značka `[0?]` označí čekající přeskočení a `[0-]` přeskočený krok. `^3` pak spočítá `0 XOR 3`.

## Proč font

Zajímalo mě, zda substituce glyfů mohou přenášet stav mezi několika instrukcemi a zároveň ukázat každý krok běhu. Fontemon už stejnou část OpenType využil pro logiku hry. Zvolil jsem malou instrukční sadu, která kromě aritmetiky potřebuje rozlišit nulový stav a jednorázové přeskočení. [Fontemon](https://github.com/mmulet/font-game-engine) · [Specifikace OpenType GSUB](https://learn.microsoft.com/en-us/typography/opentype/spec/gsub)

Font má v `calt` nejprve ligatury pro dvojice operátor a hexadecimální číslice. `?` je samostatný znak. Další průchod přidá ke každému takovému glyfu neviditelnou značku s identitou instrukce. Podle předchozího stavu vybere kontextové pravidlo jednu ze 17 tabulek, která tuto značku nahradí výslednou hodnotou. Výsledek je současně vstupem následujícího kroku. První značku bez předchůdce převádí závěrečný průchod podle výchozího stavu `0`. Shaper pracuje s glyfy a jejich pozicemi uvnitř společného bufferu. [HarfBuzz, Shaping and shape plans](https://harfbuzz.github.io/shaping-and-shape-plans.html)

## Co ukázalo ověření

- HarfBuzz 8.2.1 prošel **650 programy** proti nezávislému interpretu. Kontrola zahrnovala všech 256 dvojic stav–operand pro sčítání i XOR, oba výsledky podmínky, přeskočení podmínky samotné a 24 programů po 80 instrukcích.
- Chrome 158 vykreslil všech pět značek, přepnul stejný text do režimu bez `calt` a přepočítal stopu po změně `F` na `E`. Test kopírovací události zachytil přesný zdrojový text výběru a samotný zápis do systémové schránky zastavil. Ukázka se vešla na šířku 375 px.
- V jednom bufferu dává `=E +1 +1 ^3` stavy `E F 0 3`. Rozdělení před druhým `+1` dá `E F 1 2`, protože druhá sazba začne od nuly. Ukázka proto drží instrukce v jednom textovém úseku a požaduje jeden řádek, velké hexadecimální číslice a jednu ASCII mezeru mezi instrukcemi.
- Chrome při tisku vykreslil značky i do PDF. Z programového řádku pak `pdftotext -layout` získal původní `=F +1 ? +7 ^3`. Soubor obsahoval původní instrukce v položkách `ActualText`. `pypdf` u těchto skupin extrahoval převážně nulové znaky, takže výsledek závisí na čtečce.

## Velikost proti době sazby

| Varianta | TTF | `glyf` | `GSUB` |
| --- | ---: | ---: | ---: |
| Původní obrysy a výčet pravidel | 46 128 B | 24 316 B | 19 440 B |
| Sdílené obrysy instrukcí | 34 072 B | 12 260 B | 19 440 B |
| Sdílené obrysy a pravidla seskupená podle výstupu | 25 752 B | 12 260 B | 11 118 B |
| Sdílené obrysy a značky s identitou instrukce | **19 408 B** | 12 260 B | 3 650 B |

Sdílené obrysy odkazují na existující glyfy operátoru a číslice. V první menší tabulce kontextových pravidel jsme sloučili operace se stejnou výslednou hodnotou. FontTools tím nahradil jednu obsáhlou podtabulku 275 menšími. Při 100 000 instrukcích se medián času pro sazbu a získání jmen výstupních glyfů zvýšil ze 156 na 630 ms. Oba výstupy souhlasily s referenčním interpretem. Jde o mediány sedmi zahřátých běhů na tomto stroji. Čas neobsahuje vytvoření fontového objektu, běh reference ani kreslení.

Dodaná verze s neviditelnými značkami potřebuje 17 kontextových podtabulek. Proti základu ušetří 58 % velikosti fontu. Při 100 000 instrukcích s přesnou shodou všech stavů naměřily dvě série po sedmi bězích mediány 153 a 236 ms. V odpovídajících bězích původní verze dosáhla 188 a 205 ms. Na těchto datech tedy vychází obě provedení časově podobně.

## Co nefungovalo

První generátor čekal za `?` na operand. Test místo očekávaného výsledku `3` dostal `4` a z glyfů bylo vidět, že se `+7` vykonalo. Samostatný token problém odstranil. Jiný pokus o kompresi měnil a mazal části výstupu během vnořené substituce. Vynechal jednu správnou stopu a duplikoval jinou. Vyřadil jsem ho i proto, že OpenType zakazuje vymazání glyfu vícenásobnou substitucí. [OpenType GSUB, Multiple Substitution](https://learn.microsoft.com/en-us/typography/opentype/spec/gsub#lookup-type-2-multiple-substitution-subtable)

V jednom průběžném snímku Chromu chyběly dvě značky, i když se obrázek při vypnutí `calt` změnil. Zpřísnil jsem kontrolu na měření šířky celého očekávaného sledu a vizuální kontrolu snímku. Samostatná zkouška tří stabilních variant v Chromu dala u všech úplnou stopu.

## Sestavení a kontrola

Při stažení z webu uložte soubory `build_font.py`, `verify_font.py` a `verify_browser.py` vedle adresáře `docs`, ve kterém jsou `index.html` a `glyphcpu.ttf`. Příkazy spusťte z tohoto kořene.

```powershell
python -m pip install fonttools uharfbuzz
python build_font.py
python verify_font.py
```

Pro běh bez `uharfbuzz` použijte `python verify_font.py --harfbuzz-library <cesta>` s dostupnou sdílenou knihovnou HarfBuzz stejné architektury jako Python. Na tomto počítači fungovala 64bitová knihovna dodávaná s ImageMagickem. `SOURCE_DATE_EPOCH` určuje čas ve výsledném TTF při reprodukovatelném sestavení se stejnou verzí FontTools.

```powershell
$env:SOURCE_DATE_EPOCH = '1796406751'
python build_font.py
Get-FileHash docs/glyphcpu.ttf
```

Dvě sestavení ve FontTools 4.69.1 dala stejný SHA-256 `025c4fb653db12ba8320ff095f6f552caba05212e4ef48bfd2c73c1e05bddedb`. Pro automatickou zkoušku ukázky použijte `python verify_browser.py` s nainstalovaným Chromem a Python balíčkem `playwright`.

## Další hodina

Zkusil bych druhý registr. Přímý výčet už potřebuje 256 kombinací hodnot obou registrů. U stejné sady instrukcí bych porovnal velikost a dobu sazby s variantou, která nese každý registr v samostatném glyfu a vyhodnocuje je po částech.
