const labels = {
  fleet: ['Przegląd urządzeń', 'Fleet overview'],
  discover: ['Odkryj', 'Discover'], refresh: ['Odśwież', 'Refresh'],
  firmware: ['Firmware', 'Firmware'], add: ['＋ Dodaj', '＋ Add device'],
  total: ['Urządzenia', 'Devices'], online: ['Online', 'Online'], offline: ['Offline', 'Offline'],
  waiting: ['Oczekuje', 'Waiting'], degraded: ['Niepełne dane', 'Degraded'],
  power: ['Moc', 'Power'], updates: ['Aktualizacje', 'Updates'], issues: ['Diagnostyka', 'Diagnostics'],
  all: ['Wszystkie', 'All'], allStates: ['Każdy stan', 'All states'],
  favorite: ['Ulubione', 'Favorites'], events: ['Zdarzenia', 'Events'],
  group: ['Pokoje', 'Group rooms'], room: ['Pokój', 'Room'], unassigned: ['Bez pokoju', 'Unassigned'],
  name: ['Nazwa', 'Name'], search: ['Szukaj nazwy, pokoju, IP lub modelu…', 'Find a name, room, IP or model…'],
  large: ['Duże karty', 'Large cards'], small: ['Małe karty', 'Small cards'], list: ['Lista', 'List'],
  health: ['Kondycja', 'Health'], uptime: ['Czas pracy', 'Uptime'], energy: ['Energia', 'Energy'],
  seen: ['Ostatni odczyt', 'Last reading'], stamp: ['Odświeżono', 'Refreshed'],
  loading: ['Pobieranie…', 'Loading…'], pending: ['W toku…', 'In progress…'],
  empty: ['Brak wyników', 'No matches'], start: ['Dodaj urządzenie lub użyj funkcji Odkryj.', 'Add a device or choose Discover.'],
  details: ['Szczegóły', 'Details'], panel: ['Panel ↗', 'Web UI ↗'], channel: ['Kanał', 'Channel'],
  latest: ['Aktualne', 'Up to date'], update_available: ['Aktualizacja', 'Update available'],
  unknown: ['Nieznane', 'Unknown'], checking: ['Sprawdzanie…', 'Checking…'], error: ['Błąd', 'Error'],
  ok: ['OK', 'OK'], timeout: ['Brak odpowiedzi', 'Timeout'], auth: ['Wymaga logowania', 'Sign-in required'],
  web: ['Test Web', 'Test web UI'], web_error: ['Błąd Web UI', 'Web UI failure'], web_slow: ['Wolny Web UI', 'Slow web UI'],
  wifi_weak: ['Słabe Wi-Fi', 'Weak Wi-Fi'], api_error: ['Błąd API', 'API failure'],
  fw_update: ['Dostępna aktualizacja', 'Update available'], fw_check_error: ['Błąd sprawdzania firmware', 'Firmware check failed'],
  status: ['Stan', 'Status'], restart: ['Restart', 'Restart'], relay: ['Przekaźnik', 'Relay'],
  update: ['Aktualizacja', 'Update'], ip: ['Adres IP', 'IP address'], model: ['Model', 'Model'],
  availability: ['Dostępność', 'Availability'], connectivity: ['Łączność', 'Connectivity'],
  maintenance: ['Konserwacja', 'Maintenance'], completeness: ['Kompletność danych', 'Data completeness'],
  save: ['Zapisz', 'Save'], remove: ['Usuń', 'Delete'], ignore: ['Ignoruj', 'Ignore'],
  ignored: ['Ignorowane', 'Ignored'], restore: ['Przywróć', 'Restore'],
  confirm: ['Usunąć urządzenie i jego historię?', 'Delete device and its history?'],
  history: ['Historia • 30 dni', 'History • 30 days'], stale: ['Dane historyczne', 'Stale data'],
  readonly: ['Tylko odczyt', 'Read only'], failed: ['Operacja nieudana', 'Operation failed'],
  queued: ['Przyjęto do wykonania', 'Queued'], saved: ['Zapisano', 'Saved'],
  sampling: ['Pomiary mocy', 'Power readings'], notifications: ['Nowe zdarzenia', 'New events'],
  temperature: ['Temperatura', 'Temperature'], compare: ['Zainstalowane / dostępne', 'Installed / available'],
  restarts: ['Powtarzające się restarty', 'Repeated restarts'], outages: ['Powtarzające się przerwy', 'Repeated outages'],
  recent: ['Restarty / przerwy (24 h)', 'Restarts / outages (24 h)'],
  historyOnline: ['Odczyty online', 'Online samples'],
  noData: ['Brak pomiarów', 'No readings'], theme: ['Zmień motyw', 'Change theme'],
};

export let locale;
export function language(value) {
  locale = (value === 'auto' ? navigator.language : value).toLowerCase().startsWith('pl') ? 'pl' : 'en';
  document.documentElement.lang = locale;
}
export function t(key) {
  return Object.hasOwn(labels, key) ? labels[key][locale === 'pl' ? 0 : 1] : key;
}
