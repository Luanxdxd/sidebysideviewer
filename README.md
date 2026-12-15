# Side by Side Viewer – RTI Compare

Vergelijk twee RTI-opnames (**.ptm** of **.rti**) van hetzelfde object. Zo zie je bijvoorbeeld
of glas in een maand verder is gedegradeerd. Je kunt ze **naast elkaar** bekijken of met een
**curtain** (een schuifbalk: links opname A, rechts opname B).

Begonnen als fork van [Butterfly Viewer](https://github.com/olive-groves/butterfly_viewer) (GPL-3.0).
De vergelijkfuncties komen uit onze webtool [rti-compare](https://github.com/Luanxdxd/rti-compare).

---

## Snel starten: kant-en-klare versie (geen Python nodig)

1. Ga naar **https://github.com/Luanxdxd/sidebysideviewer/releases** en open de bovenste (nieuwste) versie.
2. Download onder **Assets**:
   - **Windows:** `RTI-Compare-Windows.zip`. Pak uit en dubbelklik in de map op **RTI Compare.exe**.
     De eerste keer waarschuwt Windows misschien: klik **Meer info → Toch uitvoeren**.
   - **Mac (Apple-chip, M1 of nieuwer):** `RTI-Compare-Mac.zip`. Pak uit en sleep **RTI Compare** naar Programma's.
     De eerste keer: klik met rechts op de app → **Open** → **Open**. Lukt dat niet, ga dan naar
     Systeeminstellingen → Privacy en beveiliging en klik onderaan op **Open toch**.

De stappen hieronder zijn alleen nodig als je met de code zelf werkt.

---

## De app starten vanuit de code (stap voor stap)

### Eenmalig: Python installeren
1. Ga naar **https://www.python.org/downloads/** en klik op de gele knop **Download Python**.
2. Open het gedownloade bestand.
   - **Windows:** zet onderaan het vinkje bij **"Add python.exe to PATH"** en klik **Install Now**.
   - **Mac:** klik steeds op **Doorgaan** / **Installeer**.

### Eenmalig: de app downloaden
1. Ga naar **https://github.com/Luanxdxd/sidebysideviewer**.
2. Klik op de groene knop **Code** en daarna op **Download ZIP**.
3. Pak het ZIP-bestand uit: dubbelklik erop (Mac) of klik met rechts → **Alles uitpakken** (Windows).
   Zet de map op een handige plek, bijvoorbeeld in Documenten.

### Windows: starten
1. Open de map en dubbelklik op **`start-windows.bat`**.
   Waarschuwt Windows ("Windows heeft uw pc beschermd")? Klik op **Meer info** en dan op **Toch uitvoeren**.
2. **De eerste keer** installeert het zwarte venster een paar onderdelen. Dat duurt een paar minuten
   en heeft internet nodig. Daarna gaat het meteen.
3. De app opent. Laat het zwarte venster open zolang je werkt. Sluit de app om te stoppen.

### Mac: starten
Eenmalig, alleen de eerste keer:
1. Open **Terminal**: druk ⌘ + spatie, typ "Terminal" en druk op Enter.
2. Typ `chmod +x ` (met een spatie erachter), sleep het bestand **`start-mac.command`** in het
   Terminal-venster en druk op Enter.

Daarna elke keer:
1. Dubbelklik op **`start-mac.command`**. Geeft de Mac een waarschuwing over een onbekende
   ontwikkelaar? Klik met rechts op het bestand → **Open** → **Open**.
2. De eerste keer worden een paar onderdelen geïnstalleerd (een paar minuten). Daarna opent de app.

### Proberen zonder eigen bestanden
In de map **`voorbeelden`** staan twee kunstmatige test-PTM's. In opname B is een "kras" bijgekomen.

---

## Gebruik

1. Klik bij **A** op **Choose file…** en kies een .ptm- of .rti-bestand. Doe hetzelfde bij **B**.
   Je kunt een bestand ook op het linker of rechter beeld slepen.
   Vul eventueel een label in, bijvoorbeeld "Glas – 19 okt".
2. Kies **Side by side** (naast elkaar) of **Curtain**.

| Bediening | Doet |
|---|---|
| Slepen | pannen |
| Scrollwiel | zoomen rond de muis |
| Ctrl + klik/slepen (Mac: ⌘) | lichtrichting; midden = van boven, rand = strijklicht |
| Curtain-hendel slepen | curtain verschuiven (ook met de pijltjestoetsen ← →, met Shift grotere stappen) |

- **Link view / Link light**: A en B bewegen en worden belicht samen (standaard aan).
- **Raking light from Top/Right/Bottom/Left at …°**: vaste lichtrichtingen (strijklicht),
  zodat je steeds exact hetzelfde licht vergelijkt. **Overhead** = recht van boven.
- **Align B…**: verschuif, schaal of draai B als de opnames niet precies op elkaar liggen.
  Controleer dat met de curtain. De uitlijning wordt per paar bestanden onthouden.
  Heeft B een andere resolutie, dan wordt B automatisch even breed gemaakt als A.
- **Screenshot (PNG)**: A en B naast elkaar, met dezelfde uitsnede en hetzelfde licht,
  met labels, lichtrichting, uitlijning en datum.
- De app onthoudt je laatste bestanden, labels, curtain-positie en uitlijningen.
- **Staan je opnames op z'n kop?** Zet in het menu **View** het vinkje bij
  "Files are stored bottom-up" uit.

### Welke bestanden werken?
| Bestand | Ondersteund |
|---|---|
| `.ptm` LRGB, RGB, LUM (ongecomprimeerd, uit RTIBuilder / PTMfitter) | ja |
| `.rti` HSH met 4, 9 of 16 termen (uit RTIBuilder) | ja |
| `.ptm` met JPEG-compressie | nee. Exporteer die opnieuw zonder compressie. |
| OpenLIME-exportmappen (online, S3) | nee. Gebruik daarvoor de webtool rti-compare. |

---

## Voor ontwikkelaars

| Bestand | Rol |
|---|---|
| `app/rti_compare.py` | **startpunt**: hoofdvenster, knoppen, modi, laden, uitlijning, screenshot |
| `app/rti_canvas.py` | beeldvlak: pannen/zoomen, licht, curtain, lichtbol |
| `app/rti_gpu.py` | herbelichten op de videokaart (OpenGL) |
| `app/rti_formats.py` | inlezen en herbelichten van .ptm en .rti (HSH) met numpy |
| `start-windows.bat`, `start-mac.command`, `start-linux.sh` | maken de eerste keer `.venv` aan en starten de app |
| `.github/workflows/build.yml` | bouwt de kant-en-klare Windows- en Mac-versie (PyInstaller) |

### Een nieuwe kant-en-klare versie uitbrengen
Maak op GitHub een nieuwe release met een tag als `v0.2.0` (Releases → **Draft a new release** →
**Choose a tag** → typ de nieuwe versie → **Publish release**).
GitHub bouwt dan in ongeveer 10 minuten beide versies, test of ze opstarten
(`--selftest`) en zet ze bij de release. Alleen een testbouw zonder release: tabblad **Actions** →
**Build apps** → **Run workflow**; de bestanden staan dan onder **Artifacts**.

Handmatig starten:
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app/rti_compare.py [A.ptm] [B.rti]
```

Het licht wordt berekend door de videokaart, zodat het ook bij grote opnames vloeiend en scherp
meebeweegt. Rechtsonder in het venster staat dan **Graphics card**. Kan de videokaart niet gebruikt
worden, dan rekent de processor: dat werkt hetzelfde, maar het beeld is grover tijdens het slepen
van het licht. Problemen met de videokaart? Zet de omgevingsvariabele `RTI_COMPARE_CPU=1` om altijd
de processor te gebruiken.

### Weggelaten t.o.v. Butterfly Viewer
De hele originele fotoviewer (meerdere vensters, sliding overlays voor PNG/JPEG/TIFF, linialen,
opmerkingen), de Windows-installer en `environment.yml`. Alleen RTI Compare is over.
De geschiedenis van Butterfly Viewer staat nog in git.

## Licentie
GPL-3.0-or-later, net als Butterfly Viewer (zie `LICENSE.txt`).
