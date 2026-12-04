# Deník experimentu

## 4. prosince 2026, 18:52 SEČ

Po schválení jsem vybral čtyřbitový akumulátor se čtyřmi instrukcemi. Text `=F +1 ? +7 ^3` má po jednotlivých instrukcích ukázat `F, 0, 0, 0, 3`. Poslední nula patří přeskočenému `+7`. Pravidla poběží při sazbě v tabulce OpenType GSUB.

- [x] Postavit generátor `build_font.py` a vytvořit `docs/glyphcpu.ttf`. První kontrola je živá stopa ukázkového programu v HarfBuzzu.
- [x] Napsat nezávislý interpret do `verify_font.py`. Porovnat očekávané stavy a příznaky přeskočení s výstupem z fontu pro všechny kombinace akumulátoru a čtyřbitového operandu.
- [x] Připravit `docs/index.html`. V editovatelném políčku se stejný text při změně přesází. V prohlížeči ověřit vykreslenou stopu i obsah textu.
- [x] Měřit velikost fontu a meze sazby. Zaznamenat výsledky, slepé uličky a námět na další hodinu do `REPORT.md`.

Kód píšou subagenti s menším modelem. Test a generátor sdílejí jen formát instrukcí a jména výstupních glyfů. Důkaz má poskytnout skutečný shaper a prohlížeč.

## 18:55 SEČ

- Běžný Python obsahoval FontTools 4.69.1. Chyběl `uharfbuzz` a proxy nepovolila připojení k PyPI. FontForge má 32bitové DLL, které tento Python nenačte. V instalaci ImageMagicku jde z 64bitového Pythonu načíst HarfBuzz 8.2.1, proto jsme verifikátoru zadali druhý backend přes jeho C API.
- Verifikátor samostatně prošel syntaktickou kontrolou a první akceptační běh skončil očekávaným `font not found`. Podklady k interpretaci jsou nezávislé na implementaci generátoru.
- Chrome ani Playwright v omezeném procesu neotevřely pojmenovanou rouru. Pro jednorázový headless Chrome bez přístupu stránky k síti prošlo spuštění přes schválenou výjimku. Použiji ho k porovnání sazby před vypnutím `calt` a po něm.
- Dvě editovatelná pole v první verzi stránky budila dojem synchronizace. Jedno pole s CSS přepínačem umožní přepnout zdroj a stopu beze změny textu. Zároveň vyřadíme mezery mezi glyfy přidané CSS, protože mohou ovlivnit ligatury a hranice sazby.

## 18:56 SEČ

První skutečný výstup fontu měl stopu `F, 0, 7, 4`. HarfBuzz ponechal `question` bez stavu, takže `+7` následoval běžnou cestu. Generátor pro podmínku omylem vyžadoval hex operand. Oprava zastoupí `?` přímo existujícím glyfem a odstraní šestnáct nadbytečných tokenů `?H`. Přesuneme tokenizaci i stavová pravidla do jediného příznaku `calt`, aby šel výpočet jako celek vypnout.

## 18:57 SEČ

- [x] Funkční základ. HarfBuzz 8.2.1 prošel 650 případy proti referenčnímu interpretu. Při vypnutém `calt` se ve stejném fontu použijí nominální glyfy zdrojového textu. Font má 46 128 bajtů, z toho GSUB 19 440 a glyfové obrysy 24 316.
- Jako další krok zkusíme dvě nezávislé úspory. Ligatury mohou sdílet obrysy jednotlivých znaků. Přechody mohou vybírat tabulku podle předchozího stavu a teprve v ní vybrat operaci. Uložil jsem binární základ pro přímé porovnání.
- Čas a správnost ověříme i na dlouhých bufferových vstupech. Zvlášť ověřím, co se stane, když se program přeruší hranicí sazby.

## 19:03 SEČ

- Kompozitní obrysy zmenšily font z 46 128 na 34 072 bajtů. Seskupení kontextových pravidel podle hodnoty stavu a výstupu ho zmenšilo na 25 752 bajtů. Všechny tři varianty mají stejné metriky. Pokus s vícenásobnou substitucí a vymazáním počáteční značky vytvářel duplicitní a chybějící značky. Vymazání tímto typem substituce navíc specifikace OpenType nepovoluje.
- Menší kontextová tabulka má 275 podtabulek místo jedné. Na 100 000 instrukcích v jednom bufferu byl medián sedmi běhů 630 ms oproti 156 ms u původního fontu. Čas zahrnuje načtení jmen výstupních glyfů v Pythonu. Ověřená stopa byla stejná. Zkoušíme ještě variantu, která nejdřív vloží značku identifikující instrukci a následně mění každý takový glyf jedinou substitucí.
- Při samostatné sazbě `=E +1` a `+1 ^3` vyšla stopa `E F 1 2`. Jeden společný buffer se stejnými znaky vyšel `E F 0 3`. Stav je přenášen sousedstvím glyfů uvnitř jedné sazby.
- První test Chromu ověřoval jen změnu obrázku. Průběžný snímek ze souběhu s přestavbou fontu měl dvě chybějící značky. Zpřísnili jsme test o výpočet šířky ze všech očekávaných glyfů. Po ustálení fontu měla sazba 253,72 px při očekávaných 253,71 px. Vizuální kontrola potvrdila všech pět značek. Pro mobil bylo potřeba zalomit popisek ukázkového výsledku. Šířka 375 px pak prošla bez horizontálního přetečení stránky.
- Výtisk z Chromu kreslí značky, zatímco `pdftotext -layout` získal ze stejného řádku `=F +1 ? +7 ^3`. Obsah PDF má u pěti skupin přímo `ActualText` se zdrojovými instrukcemi. V prvním výtisku `pypdf` při extrakci těchto skupin vracel nulové znaky, proto závěr omezuji na pozorování ve výstupu Poppleru a na strukturu PDF.

## 19:06 SEČ

- Značka s identitou instrukce umožnila použít malou záměnu glyfu pro konkrétní stav. Stav `0` a stav po přeskočení mají stejná pravidla. První značku bez předchůdce poslední průchod převede podle výchozího akumulátoru. Tato varianta má 19 408 bajtů, z toho GSUB 3 650, a prošla všemi 650 případy.
- První měření třetí varianty dalo při 100 000 instrukcích 163 ms oproti 153 ms u původního fontu, tedy přibližně stejný řád času jako základ. Vybral jsem ji k dodání a zopakuji testy na sestaveném souboru vedle lokální ukázky.

## 19:08 SEČ

- Dodaný font má jediný uživatelsky ovládaný příznak `calt` a 17 kontextových podtabulek. Opakované sestavení se stejným `SOURCE_DATE_EPOCH` dalo stejný otisk SHA-256. HarfBuzz prošel 650 případy i po vypnutí samotného `calt` v kontrolním kroku.
- Chrome 158 naměřil 270,62 px pro původní stopu a 256,23 px po změně `F` na `E`. Metriky z očekávaných glyfů předpovídají 270,62 a 256,22 px. Zkontroloval jsem všechny značky na desktopovém a mobilním snímku. Kontrolu lze zopakovat samostatným `verify_browser.py`.
- Poslední dva srovnávací běhy na 100 000 instrukcích měnily pořadí fontů. Výsledný font měl medián 153 a 236 ms. Původní verze 188 a 205 ms. Oba časy kolísají dost na to, aby měření nedokládalo stabilní zrychlení. Při stejné stopě a podobném čase jsem ponechal menší variantu.
