# Shelly Dashboard dla Home Assistant

[English](README.md) · [Konfiguracja i API](shelly-dashboard/DOCS.md) · [Historia zmian](shelly-dashboard/CHANGELOG.md) · [Licencja MIT](LICENSE)

Lokalny panel do monitorowania urządzeń Shelly Gen1 i Gen2–4. Wyświetla ostatnie odczyty, historię mocy i energii, wykryte restarty oraz dostępność aktualizacji. Pozwala grupować urządzenia w pokojach, wybierać ulubione i sterować przekaźnikami. Nie instaluje firmware. Nie wymaga dostępu do API Home Assistant.

![Przykładowy panel z sześcioma symulowanymi urządzeniami](dashboard.png)

## Instalacja

[![Dodaj repozytorium do Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FPabloKudlaty%2Fhome-assistant-shelly-dashboard-addon)

1. W Home Assistant z Supervisorem przejdź do **Ustawienia → Aplikacje (Dodatki) → Sklep → ⋮ → Repozytoria**.
2. Dodaj `https://github.com/PabloKudlaty/home-assistant-shelly-dashboard-addon`.
3. Zainstaluj **Shelly Dashboard**, sprawdź opcje, uruchom aplikację i wybierz **Otwórz interfejs WWW**.

**Domyślnie port 5000 pozwala na dostęp i sterowanie bez logowania do HA.** Nie wystawiaj go do Internetu. Przykład konfiguracji do monitorowania tylko przez Ingress:

```yaml
devices: "192.168.1.10,192.168.1.11"
use_mdns: false
direct_access: false
read_only: true
```

Przed aktualizacją z 1.x wpisz ręcznie dodane IP do `devices`, aby nie stracić ich po restarcie. Opis protokołów, ograniczeń, historii i rozwiązywania problemów znajdziesz w [dokumentacji](shelly-dashboard/DOCS.md).
