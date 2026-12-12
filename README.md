# empik-album-mcp

Serwer [MCP](https://modelcontextprotocol.io), który pozwala asystentowi AI (np. Claude) układać
fotoksiążki w kreatorze **Empik Foto** (`creator.empikfoto.pl`, silnik Antigro).

Autouzupełnianie w kreatorze rozkłada zdjęcia po kolei albo według prostych filtrów. Ten serwer daje
asystentowi to, czego potrzebuje do prawdziwej selekcji:

- **widzi zdjęcia** (arkusze miniatur, pojedyncze zdjęcia) i ich metadane: lokalny czas, orientację,
  dominujący kolor, jasność, ostrość, duplikaty i podział na wydarzenia,
- **układa strony**: dobiera kolaż tak, żeby jak najmniej przycinać zdjęcia, a zdjęciu wiodącemu dać
  najwięcej miejsca; najlepsze kadry idą na całą stronę bez marginesu,
- **pokazuje podgląd** rozkładówek przed zapisem,
- **zapisuje** projekt tak, że po odświeżeniu kreatora można go dalej ręcznie poprawiać.

Nie składa zamówień i niczego nie dodaje do koszyka.

> ⚠️ To nieoficjalne API, poznane przez analizę kreatora. Może przestać działać po zmianach po stronie
> Antigro/Empik. Do odczytu i zapisu projektu wystarczy sam link (`clientDesignId`), **traktuj link do
> projektu jak hasło**.
>
> Projekt nie jest powiązany z Empik Foto ani z Antigro i nie jest przez nie wspierany. Nazwy „Empik” i
> „Antigro” służą tu tylko do wskazania, z jakim kreatorem działa narzędzie.

## Instalacja

Wymagany Python 3.10+.

```bash
git clone https://github.com/<twoje-konto>/empikfoto-album-mcp.git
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

## Jak używać

1. Utwórz fotoksiążkę na empikfoto.pl, wgraj zdjęcia w kreatorze i skopiuj link z paska adresu
   (`https://creator.empikfoto.pl/pl?clientDesignId=…`).
2. **Zamknij kartę kreatora** (albo nic w niej nie zmieniaj), żeby przeglądarka nie nadpisała zmian.
3. Poproś asystenta, np.:
   > Otwórz ten projekt: <link>. Zdjęcia są z Chin (UTC+8). Ułóż album chronologicznie, najlepsze kadry
   > na całe strony, zwykłe zdjęcia w małych siatkach, nocne zdjęcia razem. Najpierw zrób kopię.
4. Po zapisie odśwież kartę kreatora i dopracuj album ręcznie.

Bezpieczne eksperymenty: utwórz drugi, pusty projekt tego samego produktu (`create_design` albo ręcznie
na stronie produktu), a potem `copy_design` z oryginału do kopii. Oryginał zostaje nietknięty.

## Styl albumów

Domyślny styl (jak ma wyglądać album: selekcja, układ stron, okładka, kolory) jest opisany
w [`STYLE.md`](STYLE.md). Serwer stosuje go automatycznie: instrukcje dla asystenta streszczają
ten plik, narzędzie `get_style_guide` zwraca go w całości, a domyślne ustawienia `set_page`
wynikają z niego. Strony mają domyślnie zdjęcia do krawędzi, odstępy 3 mm w parach i 4 mm
w siatkach, białe tło i równe pary. Zmiana stylu to edycja `STYLE.md` (i w razie potrzeby
wartości domyślnych w `album.py`).

## Narzędzia

| Narzędzie | Co robi |
|---|---|
| `get_style_guide` | zwraca `STYLE.md`, czyli styl, którym asystent ma się kierować |
| `open_design` | wczytuje projekt, zwraca strony, rozkładówki i wykorzystanie zdjęć |
| `list_photos` | metadane wszystkich zdjęć (czas lokalny, kolor, jasność, ostrość, duplikaty, serie ujęć, wydarzenia) |
| `contact_sheet` | arkusz miniatur z numerami zdjęć |
| `view_photo` | pojedyncze zdjęcie (500 px) |
| `set_page` | układa stronę z 0–7 zdjęć (zdjęcie wiodące, tło, marginesy, punkt ostrości, `fit="contain"` pokazuje zdjęcie w całości bez przycinania) |
| `set_text` | tytuł na okładce / tekst na grzbiecie |
| `set_background` | kolor tła jednej lub wielu stron (`"8-11,21"`, `"inner"`, `"all"`), opcjonalnie tylko tam, gdzie jest dany kolor |
| `restyle_page` | zmienia marginesy, odstępy, tło albo `fit` strony i zachowuje zdjęcia, ich miejsca i kadry |
| `swap_photos` | zamienia dwa zdjęcia miejscami (też między stronami) bez zmiany układu |
| `move_photo` | przenosi zdjęcie na inną stronę, obie strony zachowują styl i zdjęcie wiodące |
| `preview` | podgląd rozkładówek z lokalnego szkicu |
| `design_status` | wersja i czas ostatniej zmiany, blokada po dodaniu do koszyka, zgodność liczby stron, niezapisane strony |
| `diff` | co zmieniłeś w kreatorze od ostatniego wczytania lub zapisu (zdjęcia, kadry, tła, teksty, nowe zdjęcia) |
| `save` | kopia zapasowa, potem zapis. Jeśli projekt zmienił się w przeglądarce, nakłada na niego tylko strony zmienione przez asystenta |
| `set_page_count` | dodaje puste strony za wybraną stroną albo usuwa puste strony (krokiem produktu, w fotoksiążkach po 4), zapisuje od razu i podaje cenę przed i po |
| `list_backups` / `restore_backup` | lokalne kopie zapasowe sprzed każdego zapisu i ich przywracanie |
| `upload_photos` | wgrywa zdjęcia z dysku do projektu |
| `create_design` | tworzy nowy pusty projekt dla `productId` |
| `copy_design` | kopiuje strony i zdjęcia z projektu do innego projektu tego samego produktu |

Numeracja: zdjęcia mają numery 1…N w kolejności chronologicznej. Strony to `front`, `back`, `spine`
oraz numery stron wewnętrznych, tak jak w kreatorze („Strona N”). Strona 1 jest sama po prawej, potem
idą rozkładówki (2,3), (4,5)…

## Jak to działa

Kreator trzyma cały projekt jako jeden dokument JSON (`editorData`, gzip) zapisywany przez
`PUT /api/puzzle-backend/designs/{id}`. Każda strona ma element `Collage` z drzewem podziałów
(`ROW`/`COLUMN` + `ratio`) i elementy `ImageSlot` z położeniem w milimetrach oraz kadrem zdjęcia.
Serwer modyfikuje ten dokument lokalnie (szkic) i zapamiętuje, które strony zmienił. Przy zapisie
najpierw robi kopię zapasową wersji z serwera (`~/.cache/empik-album-mcp/<projekt>/backups/`).
Jeśli w międzyczasie projekt zmieniono w kreatorze, bierze tę nowszą wersję i podmienia w niej tylko
swoje strony. Strona zmieniona po obu stronach to konflikt: nic nie jest zapisywane, dopóki asystent
nie zrobi zmian od nowa albo nie użyje `force`. Serwer Antigro sam wersji nie sprawdza.

> ⚠️ Otwarta karta kreatora sama zapisuje swoją (starszą) kopię całego projektu i nadpisze zapis
> asystenta. Zamknij kartę przed zapisem i otwórz ją ponownie po nim.

Liczba stron to parametr produktu (`customizedParameters.dynamicPages`, zmieniany przez
`PATCH /designs/{id}`), a strony w dokumencie mają numery 1…N. `set_page_count` robi to samo co
„Dodaj 4 strony” w kreatorze: przy powiększaniu najpierw podnosi liczbę stron produktu, potem zapisuje
układ z nowymi pustymi stronami i przenumerowanymi stronami za nimi. Przy zmniejszaniu robi to w odwrotnej
kolejności, bo kreator obcina strony ponad liczbę z produktu. Usuwa tylko puste strony. Cenę bierze
z kalkulatora sklepu (`POST /designs/{id}/calc-price`). W fotoksiążce 20×20 każde 4 strony to +4 zł.

Moduły: `api.py` (klient HTTP), `album.py` (model projektu i edycja stron), `layout.py` (geometria
i wybór układu), `analysis.py` (analiza zdjęć, arkusze), `render.py` (podgląd), `sync.py` (stan projektu, porównanie
zmian, scalanie, kopie zapasowe), `server.py` (narzędzia MCP).

## Testy

```bash
pip install -e ".[dev]"
pytest
```

## Licencja

MIT, zobacz [LICENSE](LICENSE).
