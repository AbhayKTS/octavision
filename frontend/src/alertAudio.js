// Return only newly observed alert IDs in chronological order. The first poll
// establishes a baseline so existing alerts are not announced after a reload.
export function newAlertsAfter(alerts, lastId) {
  if (lastId === null) return [];
  return alerts.filter(alert => Number.isSafeInteger(alert.id) && alert.id > lastId)
    .sort((a, b) => a.id - b.id);
}

export function speakAlert(alert) {
  if (!('speechSynthesis' in window) || !('SpeechSynthesisUtterance' in window)) return false;
  try {
    // Do not send worksite names to a remote text-to-speech provider.
    const voices = window.speechSynthesis.getVoices().filter(voice => voice.localService);
    const voice = voices.find(item => /^en(-|_)/i.test(item.lang)) || voices[0];
    if (!voice) return false;
    const site = typeof alert.site_name === 'string' ? alert.site_name.replace(/\s+/g, ' ').trim().slice(0, 100) : '';
    const utterance = new SpeechSynthesisUtterance(`There is a violation at ${site || 'the worksite'}.`);
    utterance.voice = voice;
    utterance.lang = voice.lang;
    window.speechSynthesis.speak(utterance);
    return true;
  } catch { return false; }
}
