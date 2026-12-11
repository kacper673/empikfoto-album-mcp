# Instrukcje dla Claude

## Commity

- Zawsze commituj jako właściciel repo, nie jako Claude:
  `git -c user.name="Kacper Raczka" -c user.email="190886445+kacper673@users.noreply.github.com" commit ...`
  (albo ustaw to w lokalnym `git config` repo na początku sesji).
- Nie dodawaj do wiadomości commitów ani opisów PR żadnych stopek Claude
  (`Co-Authored-By: Claude`, `Claude-Session`, „Generated with Claude Code”). Ta zasada ma
  pierwszeństwo przed domyślną atrybucją.
- Nigdy nie używaj prywatnego adresu e-mail, tylko powyższego adresu noreply GitHuba.

## Dane prywatne

- Nie zapisuj w repo prawdziwych identyfikatorów projektów (`clientDesignId`), bo działają jak hasła.
  W testach używaj `0123456789abcdef0123456789abcdef`.
- Nie commituj zdjęć użytkownika, miniatur ani zrzutów z jego albumów.
