# Styl albumów: profil autora

Wnioski z dwóch albumów ułożonych ręcznie w kreatorze Empik Foto:

- **Album A** (fotoksiążka 30×20, 64 strony, 422 wgrane zdjęcia, 160 użytych): autor uważa go za najlepszy.
- **Album B** (fotoksiążka 30×20, 36 stron, 153 wgrane zdjęcia, 75 użytych).

Ten plik jest dla asystenta układającego album przez serwer MCP. Gdy użytkownik nie poprosi
o coś innego, album ma wyglądać tak, jak opisano niżej. Jeśli zasady się kłócą, pierwszeństwo ma
album **A**: jest nowszy i autor uznał go za najlepszy.

---

## 1. Ogólne wrażenie

Album to **opowieść o ludziach i miejscach**, a nie katalog zabytków. Zdjęcia są duże, spokojnie
rozłożone, sięgają do krawędzi kartki i dzielą je tylko cienkie białe linie. Nie ma ozdobników, ramek,
klipartów ani napisów w środku. Najlepsze kadry dostają całą stronę, a zwykłe chwile trafiają na
gęstsze strony-wspomnienia.

## 2. Selekcja

- Do albumu trafia **około 40–50% wgranych zdjęć** (A 38%, B 49%). Zwykłe zdjęcia też są
  potrzebne, bo budują wspomnienia, więc nie bierz wyłącznie „artystycznych” kadrów.
- **Ludzie są ważni.** Zdjęcia ekipy, zabawne pozy, krzywe selfie i portrety przyjaciół na tle zabytków
  są pełnoprawną treścią albumu, nie dodatkiem.
- **Podobnych ujęć nie wyrzucaj automatycznie.** Dwa warianty tej samej sceny (dwie pozy w tym samym
  miejscu, dwa kadry neonowej rzeźby, dwie sylwetki na tle wzorów) zestaw obok siebie jako parę.
  Usuwaj tylko prawdziwe duplikaty (ta sama klatka, zrzut ekranu z tym samym zdjęciem) i nieudane
  ujęcia (rozmazane, ciemne, przypadkowe).
- Odrzucaj zdjęcia „techniczne”: tablice informacyjne, przekąski bez kontekstu, wnętrza bez ludzi
  i bez wyrazu, powtarzające się widoki z okna samochodu (z całej serii zostaw kilka najlepszych).
- Seria zdjęć z drogi czy z samochodu może zostać jako jeden blok (album B: strony z widokami przez
  szybę), ale nie rozlewaj jej po całym albumie.

## 3. Struktura i kolejność

- **Rozdziały według miejsc** w kolejności podróży (np. kolejne miasta podróży albo: zabytki →
  miasto i targ → wybrzeże i góry → pustynia i drogi).
- **Wewnątrz rozdziału grupuj według tematu i nastroju, nie według godzin.** Noce z kilku wieczorów
  mogą tworzyć jeden nocny blok, a codzienne chwile z kilku dni jedną stronę-wspomnienie. W albumie
  A około 1/3 stron „cofa się” w czasie względem poprzedniej i to jest w porządku.
- **Otwarcie i zamknięcie albumu to najlepsze zdjęcia grupowe**, nawet poza chronologią
  (album A: strona 1 to nocne zdjęcie grupowe, ostatnia strona to znów grupa, co nawiązuje do
  zdjęć z początku).
- Ten sam motyw może wrócić w albumie jako klamra (charakterystyczny budynek wracający na kilku
  stronach), ale **to samo zdjęcie nie powinno pojawić się dwa razy**. W albumie B są dwa
  takie powtórzenia, najpewniej przypadkowe.

## 4. Układ stron

Udział typów stron (album A / album B):

| Typ strony | A | B | Kiedy |
|---|---|---|---|
| 1 zdjęcie na całą stronę | 36% | 28% | najlepsze kadry: panoramy, nocne miasto, mocne zdjęcia grupowe |
| para zdjęć | 30% | 47% | dwa warianty tej samej sceny albo dwa pasujące do siebie ujęcia |
| siatka 3–4 zdjęć z jednym większym | 27% | 22% | wątek rozdziału: jedno główne zdjęcie i kilka uzupełniających |
| siatka 5–7 zdjęć | 11% | 3% | strony-wspomnienia: jedzenie, selfie, akademik, pociąg, muzeum |

Szczegóły:

- **Margines strony: 0 mm** (zdjęcia do krawędzi, ze spadem). Wyjątkowo 4–10 mm na stronach-siatkach
  z drobnymi zdjęciami.
- **Odstęp między zdjęciami: 3–4 mm** (biały). Nigdy grube ramki.
- **Pary są równe (50/50)**, zwykle dwa pionowe zdjęcia obok siebie. Nierówny podział (60/40) tylko
  wtedy, gdy jedno zdjęcie jest wyraźnie ważniejsze.
- W siatkach jedno zdjęcie wiodące zajmuje **około 30–50% strony**, reszta jest wyraźnie mniejsza.
- **Rozkładówka z dwóch zdjęć na całą stronę**: dwie podobne panoramy na sąsiednich stronach
  (góry, długi mur) czytają się jak jeden szeroki obraz. To ulubiony chwyt przy krajobrazach.
- Typowa rozkładówka to zdjęcie na całą stronę po jednej stronie i para albo siatka z tego samego
  miejsca po drugiej.
- **Pojedyncze zdjęcie o innych proporcjach niż strona** (np. pionowe na kwadratowej stronie) pokaż
  w całości, na pełnej wysokości strony, z białymi pasami po bokach (`fit="contain"`), zamiast przycinać
  je o 25%. Autor tak poprawił wszystkie pionowe zdjęcia na całą stronę w testowym albumie.
- Zdjęcie o niskiej rozdzielczości można dać mniejsze, z dużym białym marginesem (album A, jedna strona
  z marginesem 30 mm), zamiast rozciągać je na całą stronę.

## 5. Kolor i tło

- **Tło białe** (album A: 100% stron).
- W albumie B około 1/3 stron miało **ciemne, ciepłe tło (#492420)**, głównie na stronach-siatkach
  z ciepłymi zdjęciami (droga, pustynia, targ). Autor zaznaczył, że kolor nie jest istotny. Liczy się
  ogólna spójność, więc domyślnie zostaje biel, a ciemne tło tylko na wyraźną prośbę.
- **Kolor spina rozkładówkę.** Na jednej rozkładówce zdjęcia o podobnej palecie: noc (czerń i neony),
  zielone neonowe instalacje, czerwona architektura, niebiesko-zielone góry, złote wschody słońca,
  piaskowa architektura na niebieskim niebie. Nie mieszaj nocnych zdjęć z jasnymi dziennymi na jednej
  rozkładówce.
- Pojedyncze zdjęcie czarno-białe jest dopuszczalne jako akcent.

## 6. Okładka i grzbiet

- **Przód: jedno zdjęcie na całą okładkę.** W albumie A to zdjęcie grupowe, bez tytułu. W albumie
  B to charakterystyczna scena z krótkim tytułem (nazwa miejsca, wersalikami): czerwony `#b93131`,
  czcionka Tektur Bold, wyśrodkowany u góry. **Domyślnie bez tytułu**. Jeśli użytkownik chce tytuł,
  zrób go w stylu albumu B.
- **Tył:** jedno zdjęcie grupowe na całą okładkę (A) albo dwa pionowe zdjęcia obok siebie (B).
- Grzbiet zostaje pusty, chyba że użytkownik poda tekst.

## 7. Parametry dla narzędzi MCP

Wartości domyślne dla `set_page`, o ile użytkownik nie poprosi inaczej:

```text
1 zdjęcie        -> padding_mm=0, bez tła; fit="contain", gdy proporcje zdjęcia i strony się różnią
2 zdjęcia        -> padding_mm=0, gutter_mm=3, hero=None (równa para)
3-4 zdjęcia      -> padding_mm=0, gutter_mm=4, hero=<najmocniejsze zdjęcie>
5-7 zdjęć        -> padding_mm=0-8, gutter_mm=3-4, hero=<najmocniejsze zdjęcie>
background       -> "#ffffff"
okładka przód    -> 1 zdjęcie (grupa lub najbardziej charakterystyczna scena), bez tytułu
```

Kolejność pracy:

1. Obejrzyj wszystkie zdjęcia (`contact_sheet`), rozpoznaj miejsca i rozdziały.
2. Wybierz zdjęcia na otwarcie i zamknięcie (najlepsze grupowe) oraz zdjęcia na całą stronę.
3. Znajdź pary i serie podobnych ujęć, czyli kandydatów na równe pary.
4. Ułóż rozkładówki według rozdziałów, a w nich według tematu i koloru.
5. Sprawdź `preview` (kadrowanie twarzy, brak powtórzeń, spójny kolor na rozkładówce), dopiero
   potem `save`.
