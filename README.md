# empik-album-mcp

Serwer [MCP](https://modelcontextprotocol.io), który pozwala asystentowi AI (np. Claude) układać
fotoksiążki w kreatorze **Empik Foto** (`creator.empikfoto.pl`, silnik Antigro).

Autouzupełnianie w kreatorze rozkłada zdjęcia po kolei albo według prostych filtrów. Ten serwer daje
asystentowi to, czego potrzebuje do prawdziwej selekcji i współpracy z Tobą:

- **widzi zdjęcia** (arkusze miniatur, pojedyncze zdjęcia) i ich metadane: lokalny czas, orientację,
  dominujący kolor, jasność, ostrość, duplikaty, serie ujęć i podział na wydarzenia,
- **układa strony**: dobiera kolaż tak, żeby jak najmniej przycinać zdjęcia, a zdjęciu wiodącemu dać
  najwięcej miejsca; zdjęcie może też pokazać w całości, bez przycinania,
- **pokazuje podgląd** rozkładówek przed zapisem,
- **pracuje razem z Tobą**: widzi, co zmieniłeś w kreatorze, nie cofa tego, przy zapisie podmienia tylko
  swoje strony i przed każdym zapisem robi kopię zapasową,
- **dodaje i usuwa strony** jak „Dodaj 4 strony” w kreatorze i podaje cenę przed i po zmianie.

Typowy podział pracy: asystent robi selekcję i pierwszą wersję albumu, a Ty dopracowujesz ją w kreatorze
i prosisz o kolejne poprawki („pokaż tę panoramę w całości”, „granatowe tło na nocnych stronach”).

Nie składa zamówień i niczego nie dodaje do koszyka. Zmiana liczby stron zmienia jednak cenę albumu.

> ⚠️ To nieoficjalne API, poznane przez analizę kreatora. Może przestać działać po zmianach po stronie
> Antigro/Empik. Do odczytu i zapisu projektu wystarczy sam link (`clientDesignId`), **traktuj link do
> projektu jak hasło**.
>
> Projekt nie jest powiązany z Empik Foto ani z Antigro i nie jest przez nie wspierany. Nazwy „Empik” i
> „Antigro” służą tu tylko do wskazania, z jakim kreatorem działa narzędzie.

## Instalacja

Wymagany Python 3.10+.

```bash
git clone https://github.com/kacper673/empikfoto-album-mcp.git
cd empikfoto-album-mcp
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .
```

### Claude Desktop

`claude_desktop_config.json` (Ustawienia → Developer → Edit Config):

```json
{
  "mcpServers": {
    "empik-album": {
      "command": "/pełna/ścieżka/do/empikfoto-album-mcp/.venv/bin/empik-album-mcp"
    }
  }
}
```

Na Windows: `...\\.venv\\Scripts\\empik-album-mcp.exe`.

### Claude Code

```bash
claude mcp add empik-album -- /pełna/ścieżka/do/.venv/bin/empik-album-mcp
```

Po aktualizacji kodu (`git pull`) uruchom serwer ponownie (nowa sesja albo restart aplikacji),
inaczej asystent dalej korzysta ze starej wersji.

## Jak używać

1. Utwórz fotoksiążkę na empikfoto.pl, wgraj zdjęcia w kreatorze i skopiuj link z paska adresu
   (`https://creator.empikfoto.pl/pl?clientDesignId=…`). Nowy projekt trzeba choć raz otworzyć
   w kreatorze, dopiero wtedy powstają w nim strony.
2. Poproś asystenta, np.:
   > Otwórz ten projekt: <link>. Zdjęcia są z Chin (UTC+8). Ułóż album według STYLE.md, najlepsze kadry
   > na całe strony, zwykłe zdjęcia w małych siatkach, nocne zdjęcia razem.
3. **Zanim asystent zapisze, zamknij kartę kreatora.** Po zapisie otwórz album w jednej, świeżej karcie.
4. Dopracuj album ręcznie, zamknij kartę i poproś o następne poprawki. Asystent sprawdzi (`diff`),
   co zmieniłeś, i zostawi to w spokoju.

Przykłady poprawek, które dobrze działają:

- „Zdjęcia na stronach 3, 5 i 16 pokaż w całości, bez przycinania.”
- „Na nocnych stronach daj ciemnogranatowe tło.”
- „Wszędzie, gdzie jest białe tło, daj jasnoszare.”
- „Wgrałem nowe zdjęcia, sprawdź, czy któregoś nie ma już w albumie, i zrób z nich stronę.”
- „Dodaj 4 strony za stroną 23.”

Bezpieczne eksperymenty: utwórz drugi, pusty projekt tego samego produktu (`create_design` albo ręcznie
na stronie produktu), a potem `copy_design` z oryginału do kopii. Oryginał zostaje nietknięty.
Przy zwykłej pracy kopia też nie jest konieczna: przed każdym zapisem serwer robi kopię zapasową
(`list_backups`, `restore_backup`).

## Na co uważać

Wnioski z pracy na prawdziwych albumach:

- **Otwarta karta kreatora nadpisuje zapis asystenta.** Kreator co chwilę zapisuje swoją kopię całego
  projektu, a serwer Antigro nie sprawdza wersji. Karta otwarta przed zapisem asystenta wgra z powrotem
  stary album. Zawsze zamykaj kartę przed zapisem, także na telefonie i w innych przeglądarkach.
- **„Do koszyka” blokuje projekt.** Po dodaniu do koszyka projekt jest tylko do odczytu (status
  `ACCEPTED`), a do koszyka trafia wersja z karty, w której kliknięto przycisk. Samo usunięcie z koszyka
  nie odblokowuje projektu: trzeba otworzyć go w kreatorze i wybrać edycję. `design_status` to pokazuje.
- **Strony dodane w kreatorze trzeba zapisać.** Kreator od razu zmienia liczbę stron produktu,
  a nowe strony zapisuje dopiero po chwili. Zamknięcie karty zbyt szybko zostawia niezgodność (produkt
  ma 32 strony, układ 28). Odczekaj kilka sekund albo użyj `set_page_count`. `design_status` wykrywa
  taką niezgodność.
- **Kreator dodaje strony po 4 i przenumerowuje wszystkie strony za nimi.** Po dodaniu stron w kreatorze
  asystent musi wczytać projekt od nowa, `save` sam tego pilnuje.
- **Nowe zdjęcia przesuwają numerację.** Zdjęcia są numerowane chronologicznie, więc po dograniu zdjęć
  numery się zmieniają. `diff` pokazuje, które zdjęcia są nowe.
- **Czas zdjęć jest w UTC.** Podaj asystentowi strefę czasową podróży. Zdjęcia przesłane przez znajomych
  często mają jedną wspólną albo błędną datę.
- **Analiza zdjęć to tylko pomoc.** Wykrywanie podobnych ujęć nie łapie wszystkiego, a w nocnych
  zdjęciach szum potrafi wyglądać jak ostrość. Asystent powinien oglądać zdjęcia, nie tylko liczby.
- **Cena:** kalkulator sklepu (`calc-price`) reaguje na liczbę stron, ale opis oferty w projekcie
  (np. „28 stron”) się nie zmienia. Przed zamówieniem sprawdź liczbę stron i cenę w koszyku.

## Styl albumów

Domyślny styl (selekcja, układ stron, okładka, kolory) jest opisany w [`STYLE.md`](STYLE.md). Serwer
stosuje go automatycznie: instrukcje dla asystenta streszczają ten plik, narzędzie `get_style_guide`
zwraca go w całości, a domyślne ustawienia `set_page` wynikają z niego. Zmiana stylu to edycja
`STYLE.md` (i w razie potrzeby wartości domyślnych w `album.py`).

W skrócie: zdjęcia do krawędzi strony, cienkie odstępy (3 mm w parach, 4 mm w siatkach), równe pary,
rozdziały według miejsc, a wewnątrz według tematu i koloru, najlepsze zdjęcia grupowe na początku
i na końcu. Sprawdziło się też:

- pojedyncze zdjęcie o innych proporcjach niż strona (pionowe na kwadratowej stronie, panorama)
  pokazuj w całości z pasami tła (`fit="contain"`), zamiast przycinać je o 25%,
- nocne strony na ciemnogranatowym tle `#1c2331`, zwłaszcza gdy zdjęcie jest pokazane w całości,
- jasnoszare tło `#eeeeee` zamiast białego daje mniejszy kontrast ze zdjęciami.

## Narzędzia

| Narzędzie | Co robi |
|---|---|
| `get_style_guide` | zwraca `STYLE.md`, czyli styl, którym asystent ma się kierować |
| `open_design` | wczytuje projekt, zwraca strony, rozkładówki i wykorzystanie zdjęć |
| `list_photos` | metadane wszystkich zdjęć (czas lokalny, kolor, jasność, ostrość, duplikaty, serie ujęć, wydarzenia) |
| `contact_sheet` | arkusz miniatur z numerami zdjęć |
| `view_photo` | pojedyncze zdjęcie (500 px) |
| `set_page` | układa stronę od nowa z 0–7 zdjęć (zdjęcie wiodące, tło, marginesy, punkt ostrości, `fit="contain"` pokazuje zdjęcie w całości) |
| `restyle_page` | zmienia marginesy, odstępy, tło albo `fit` strony i zachowuje zdjęcia, ich miejsca i Twoje kadry |
| `set_background` | kolor tła jednej lub wielu stron (`"8-11,21"`, `"inner"`, `"all"`), opcjonalnie tylko tam, gdzie jest dany kolor |
| `swap_photos` | zamienia dwa zdjęcia miejscami (też między stronami) bez zmiany układu |
| `move_photo` | przenosi zdjęcie na inną stronę, obie strony zachowują styl i zdjęcie wiodące |
| `set_text` | tytuł na okładce / tekst na grzbiecie |
| `preview` | podgląd rozkładówek z lokalnego szkicu |
| `design_status` | wersja i czas ostatniej zmiany, blokada po dodaniu do koszyka, zgodność liczby stron, niezapisane strony |
| `diff` | co zmieniłeś w kreatorze od ostatniego wczytania lub zapisu (zdjęcia, kadry, tła, teksty, nowe zdjęcia, dodane strony) |
| `save` | kopia zapasowa, potem zapis. Jeśli projekt zmienił się w przeglądarce, podmienia tylko strony zmienione przez asystenta |
| `set_page_count` | dodaje puste strony za wybraną stroną albo usuwa puste strony (w fotoksiążkach po 4), zapisuje od razu i podaje cenę przed i po |
| `list_backups` / `restore_backup` | lokalne kopie zapasowe sprzed każdego zapisu i ich przywracanie |
| `upload_photos` | wgrywa zdjęcia z dysku do projektu |
| `create_design` | tworzy nowy pusty projekt dla `productId` |
| `copy_design` | kopiuje strony i zdjęcia z projektu do innego projektu tego samego produktu |

Numeracja: zdjęcia mają numery 1…N w kolejności chronologicznej. Strony to `front`, `back`, `spine`
oraz numery stron wewnętrznych, tak jak w kreatorze („Strona N”). Strona 1 jest sama po prawej, potem
idą rozkładówki (2,3), (4,5)…

## Jak to działa

Wszystkie zapytania idą do `https://designer.antigro.com/api/puzzle-backend` i nie wymagają logowania.

- **Projekt** to jeden dokument JSON (`editorData`, gzip + base64), czytany przez `GET /designs/{id}`
  i zapisywany przez `PUT /designs/{id}`. Każda strona ma element `Collage` z drzewem podziałów
  (`ROW`/`COLUMN` + `ratio`) i elementy `ImageSlot` z położeniem w milimetrach oraz kadrem zdjęcia.
  Strony mają identyfikatory 1…N (okładka przód, tył, grzbiet, potem strony wewnętrzne).
- **Zdjęcia** są w rejestrze projektu (`GET /designs/{id}/assets`), wgrywa się je przez
  `POST /designs/{id}/assets`. Kreator pokazuje tylko zdjęcia z rejestru danego projektu.
- **Zapis:** serwer zmienia dokument lokalnie (szkic) i pamięta, które strony zmienił. Przed zapisem
  robi kopię wersji z serwera (`~/.cache/empik-album-mcp/<projekt>/backups/`). Jeśli projekt zmieniono
  w międzyczasie w kreatorze, bierze nowszą wersję i podmienia w niej tylko swoje strony. Strona
  zmieniona po obu stronach to konflikt: nic nie jest zapisywane, dopóki asystent nie zrobi zmian od
  nowa albo nie użyje `force`. Po dodaniu lub usunięciu stron w kreatorze nie scala niczego, bo numery
  stron się przesunęły.
- **Liczba stron** to parametr produktu (`customizedParameters.dynamicPages`, zmieniany przez
  `PATCH /designs/{id}`). Zakres i krok podaje `GET /design-types/{kod}` (fotoksiążka 20×20: 28–160
  stron co 4). `set_page_count` przy powiększaniu najpierw podnosi liczbę stron produktu, a potem zapisuje
  układ z nowymi stronami. Przy zmniejszaniu robi to odwrotnie, bo kreator obcina strony ponad liczbę
  z produktu, a brakujące dokleja na końcu. Usuwa tylko puste strony.
- **Cena** pochodzi z kalkulatora sklepu (`POST /designs/{id}/calc-price` z `{"dynamicPages": N}`).
  Fotoksiążka 20×20: 45,90 zł za 28 stron i 1 zł za każdą kolejną stronę.
- **Koszyk** blokuje projekt (`readOnly`, status `ACCEPTED`). Kopiowanie projektów przez API wymaga
  logowania, dlatego `copy_design` pobiera i wgrywa oryginały zdjęć.

Moduły: `api.py` (klient HTTP), `album.py` (model projektu i edycja stron), `layout.py` (geometria
i wybór układu), `analysis.py` (analiza zdjęć, arkusze), `render.py` (podgląd), `sync.py` (stan
projektu, porównanie zmian, scalanie, kopie zapasowe), `server.py` (narzędzia MCP).

## Testy

```bash
pip install -e ".[dev]"
pytest
```

## Licencja

MIT, zobacz [LICENSE](LICENSE).
