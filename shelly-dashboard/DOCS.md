# Shelly Dashboard — instrukcja

Zainstaluj aplikację z repozytorium `https://github.com/PabloKudlaty/home-assistant-shelly-dashboard-addon`, zapisz opcje i kliknij **Uruchom → Otwórz interfejs WWW**. Włącz wyświetlanie w pasku bocznym, aby korzystać z Ingress.

**Aktualizacja z 1.x:** przed restartem zapisz w `devices` adresy dodane ręcznie. Stara wersja nie zapisywała ich na dysku. Nowa baza zostanie utworzona automatycznie.

## Konfiguracja

```yaml
devices: "192.168.1.10,192.168.1.11"
network: ""
refresh: 15
timeout: 3
mdns_timeout: 5
use_mdns: true
user: ""
password: ""
direct_access: false
read_only: true
log_level: info
```

| Opcja | Domyślnie | Znaczenie |
|---|---|---|
| `devices` | `""` | Adresy IPv4 po przecinku. Puste pole pozwala używać samego mDNS. |
| `network` | `""` | Opcjonalna prywatna podsieć IPv4, np. `192.168.1.0/24`, maks. 4096 adresów. Używaj wyłącznie we własnej sieci. |
| `refresh` | `15` | Odstęp między odczytami stanu, mocy i parametrów połączenia w sekundach (1–3600). |
| `timeout` | `3` | Limit czasu pojedynczego żądania HTTP w sekundach (1–60). |
| `mdns_timeout` | `5` | Czas nasłuchiwania mDNS w sekundach (1–60). |
| `use_mdns` | `true` | Wykrywanie przez multicast. |
| `user` | `""` | Użytkownik Basic Auth dla Gen1. |
| `password` | `""` | Wspólne hasło urządzeń; Gen2+ używa Digest Auth z użytkownikiem `admin`. |
| `direct_access` | `true` | Bezpośredni dostęp do panelu i API, również bez logowania do HA. Ustaw `false`, aby przyjmować tylko połączenia od proxy Supervisor. |
| `read_only` | `false` | Blokuje komendy przekaźników i edycję urządzeń. Nadal można wykonywać odczyty, odkrywanie i testy. |
| `log_level` | `info` | `debug`, `info`, `warning` lub `error`. |

Panel korzysta z sieci hosta dla mDNS. Serwer nasłuchuje na porcie 5000; `direct_access: false` odrzuca żądania spoza Ingress kodem 403, nie zamyka portu. Samo usunięcie mapowania portu nie izoluje usługi w trybie host network. Nie wystawiaj portu do Internetu. Panel nie jest ograniczony do administratorów HA. Opcje dostępu dotyczą całej aplikacji. Dane urządzeń przesyłane są w LAN przez HTTP.

## Odczyty i historia

- **Odkryj** aktualizuje listę, **Odśwież** pobiera stan, **Firmware** sprawdza aktualizacje stabilne. Konfiguracja i automatyczne odkrywanie: co 30 minut. Web UI: co 5 minut. Firmware: co 6 godzin. Po błędach odstęp odczytów rośnie do 5 minut lub dłuższego interwału użytkownika.
- **Szczegóły**: nazwa lokalna, pokój, testy, aktualna i dostępna wersja, wykresy. Gwiazdka dodaje do ulubionych. Nazwa lokalna nie zmienia ustawień urządzenia. MAC lub identyfikator urządzenia łączy odczyty po zmianie IP.
- **Ignoruj** ukrywa i zatrzymuje odpytywanie. Przywracanie: sekcja **Ignorowane**. **Usuń** kasuje wpis i historię. Urządzenie pozostawione w konfiguracji lub wykryte ponownie może wrócić. Usunięcie IP z opcji nie usuwa go z bazy.
- Baza `/data/shelly.sqlite3` przechowuje urządzenia, ostatnie zapisane odczyty i preferencje. Historia: pierwszy odczyt w każdym pięciominutowym przedziale, maksymalnie 30 dni. Przy dłuższym `refresh` lub niedostępności mogą wystąpić luki. Zdarzenia zapisywane są przy wykryciu zmiany. Spadek uptime oznacza wykryty restart, nie wszystkie restarty da się zauważyć między odczytami.
- Moc w W jest sumą dostępnych bieżących pomiarów. Brak pomiaru nie oznacza zera. Energia w Wh jest licznikiem urządzenia, a nie zużyciem dziennym. Gen1 `meters` podaje W·min (dzielone przez 60), `emeters` Wh. Gen2+ zależy od komponentów. Nie każdy model zgłasza temperaturę, energię, przekaźniki lub RSSI.
- Powiadomienia i **Zdarzenia** działają tylko w panelu. Nie jest wymagane uprawnienie do API Home Assistant. Lista pokazuje 50 ostatnich zdarzeń ogólnych i do 500 na urządzenie.

## Diagnostyka

`waiting` oznacza oczekiwanie na pierwszy odczyt, `offline` brak odpowiedzi lub rozpoznania, `degraded` niepełną odpowiedź API albo problem konfiguracji. Ostatnie znane pomiary mają oznaczenie historyczne. Błąd sprawdzenia firmware nie oznacza aktualnej wersji.

Kondycja operacyjna łączy dostępność (100/50/0 dla online/degraded/offline) z łącznością w proporcji 2:1. Bez pomiaru łączności liczy się sama dostępność. Ethernet zastępuje ocenę RSSI. Web UI wymagające logowania nie oznacza awarii. Konserwacja pokazuje status firmware osobno. Kompletność to udział czterech dostępnych informacji: stan, konfiguracja, Web UI i wynik sprawdzenia firmware.

Panel oznacza również urządzenia, dla których w ciągu 24 godzin wykryto przynajmniej dwa restarty lub dwa przejścia w stan offline. To osobny sygnał diagnostyczny, a nie kara za pojedynczy restart. W historii liczba próbek online nie jest miarą dokładnego czasu dostępności.

## REST API

Ścieżki są względne wobec podstawowego adresu panelu. Dla dostępu bezpośredniego przykładem jest `http://homeassistant.local:5000/api/devices`.

| Metoda i ścieżka | Wynik / dane |
|---|---|
| `GET /api/devices` | `devices`, `summary`, `events`, status zadań i `read_only` |
| `GET /api/summary` | Statystyki; `power: null` przy braku danych |
| `GET /api/export.csv`, `GET /api/export.json` | Bieżąca lista poza ignorowanymi |
| `GET /api/device/<ip>/history` | `samples` (czas Unix w sekundach) i `events` (czas ISO UTC) |
| `POST /api/devices/add` | JSON `{"ip":"192.168.1.10"}` |
| `PATCH /api/device/<ip>` | Np. `{"alias":"Lampa","room":"Salon","favorite":true,"ignored":false}`; można wysłać pojedyncze pola |
| `DELETE /api/device/<ip>` | Usunięcie razem z historią |
| `POST /api/refresh`, `POST /api/discover`, `POST /api/firmware/check` | Zadania w tle |
| `POST /api/device/<ip>/firmware/check`, `POST /api/device/<ip>/web/check` | Wyniki testu urządzenia |
| `POST /api/device/<ip>/relay/<id>/<akcja>` | `on`, `off`, `toggle`; ponowny odczyt po komendzie |

Zadania w tle zwracają 202, nie potwierdzenie zakończenia. Monitoruj `job`, `job_error` i `pending` w `/api/devices`. Kody błędów: 400 — dane, 403 — dostęp, 404 — brak urządzenia, 409 — operacja kolidująca lub brak bieżącego odczytu, 502 — błąd urządzenia. Po timeoutach odśwież stan zamiast powtarzać `toggle`.

## Rozwiązywanie problemów

- Pusta lista: sprawdź dostęp do urządzeń z hosta HA i multicast między VLAN-ami lub wpisz IP ręcznie.
- Błąd 401: sprawdź login i hasło urządzeń. Modele bateryjne mogą spać między odczytami.
- Nieznany firmware: sprawdź dostęp urządzenia do serwera aktualizacji. Dodatek nie instaluje aktualizacji.
- Brak startu: upewnij się, że port 5000 jest wolny i opcje są prawidłowe. Dziennik jest dostępny w HA.

[Zgłoszenia](https://github.com/PabloKudlaty/home-assistant-shelly-dashboard-addon/issues) · [Licencja MIT](https://github.com/PabloKudlaty/home-assistant-shelly-dashboard-addon/blob/main/LICENSE)
