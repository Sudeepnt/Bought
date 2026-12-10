const zone = document.querySelector('form[action^="/confirm"] input[name="timezone"]');
if (zone) {
  try { zone.value = Intl.DateTimeFormat().resolvedOptions().timeZone || ''; } catch (_) {}
}
